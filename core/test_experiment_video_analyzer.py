"""Exercise the local video-analyzer process with offline Command Code responses."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import threading

from PIL import Image
import pytest

from ai.providers.experiment_generation import ExperimentGenerator
from core.test_experiment_imports import generated


def test_command_code_writeup_timeout_and_cancellation_have_distinct_messages(tmp_path, monkeypatch):
    generator = ExperimentGenerator()
    worker = tmp_path / "worker.py"
    worker.write_text("import sys, time\nsys.stdin.read()\ntime.sleep(60)\n")
    monkeypatch.setattr(generator, "analyzer", tmp_path)
    monkeypatch.setattr(generator, "analyzer_python", Path(sys.executable))
    monkeypatch.setattr(generator, "analyzer_script", worker)

    cancelled = threading.Event()
    with pytest.raises(ValueError, match="writeup exceeded its 0.1-second time limit"):
        generator._run_command_code({"write": True}, timeout=0.1, cancelled=cancelled)

    timer = threading.Timer(0.1, cancelled.set)
    timer.start()
    try:
        with pytest.raises(ValueError, match="writeup was cancelled"):
            generator._run_command_code({"write": True}, timeout=5, cancelled=cancelled)
    finally:
        timer.cancel()
        timer.join()


@pytest.mark.parametrize("fail_chapter_once", [False, True])
def test_video_analyzer_summarizes_saved_frames_and_transcript(tmp_path, monkeypatch, fail_chapter_once):
    from config import settings

    checkout = Path(__file__).resolve().parents[2] / "video-analyzer"
    if not (checkout / ".venv/bin/python").is_file():
        pytest.skip("Sibling video-analyzer virtual environment is unavailable")
    monkeypatch.setattr("config.settings", settings.model_copy(update={"experiments_video_analyzer_dir": checkout,
                                                         "experiments_generation_provider": "command_code"}))

    calls = tmp_path / "command-code.jsonl"
    command = tmp_path / "commandcode"
    command.write_text(f"""#!/usr/bin/env python3
import json
from pathlib import Path
import sys

prompt = sys.stdin.read()
frames = {{frame.name: frame.read_bytes()[:2].hex() for frame in sorted(Path.cwd().glob("frame_*.jpg"))}}
chapter = "Synthesize the following extracted notes" in prompt
with Path({str(calls)!r}).open("a") as log:
    log.write(json.dumps({{"prompt": prompt, "frames": frames}}) + "\\n")

if {fail_chapter_once!r} and chapter:
    marker = Path({str(tmp_path / "chapter-failed")!r})
    if not marker.exists():
        marker.touch()
        print("Error: Unable to connect to the API. Please check your network connection.", file=sys.stderr)
        sys.exit(6)

if "response_schema" in prompt:
    print({json.dumps({"source": {"title": "Daily crossover"}, **generated().model_dump()})!r})
elif frames:
    print("Observed crossover frame evidence")
elif "You are writing the final summary of a video." in prompt:
    if "Observed crossover frame evidence" not in prompt:
        sys.exit("The visual evidence did not reach the final summary")
    print("## Observed crossover frame evidence")
elif "Observed crossover frame evidence" in prompt:
    print("Chapter notes: Observed crossover frame evidence")
else:
    print("Daily crossover chart")
""")
    command.chmod(0o755)
    monkeypatch.setenv("COMMAND_CODE_BIN", str(command))

    source = tmp_path / "source"
    source.mkdir()
    Image.new("RGB", (16, 16), "blue").save(source / "first.jpg")
    Image.new("RGB", (16, 16), "red").save(source / "second.jpg")
    evidence = {
        "title": "Daily crossover",
        "duration": 10.0,
        "description": "Caption names the daily chart.",
        "transcript": {"segments": [
            {"start": 2.1, "end": 3.0, "text": "Narration defines the fast average."},
            {"start": 7.6, "end": 9.0, "text": "Narration shows the cross."},
        ]},
        "frames": [
            {"seconds": 2.0, "review_file": "first.jpg"},
            {"seconds": 7.5, "review_file": "second.jpg"},
        ],
    }

    generator = ExperimentGenerator()
    assert generator.analyzer_ready()
    result = generator.draft_writeup(source, evidence, threading.Event())

    assert result["draft"] == "## Observed crossover frame evidence"
    assert result["backend"] == "command_code"
    assert result["version"]
    invocations = [json.loads(line) for line in calls.read_text().splitlines()]
    assert sum(bool(call["frames"]) for call in invocations) == 1
    assert sum("Synthesize the following extracted notes" in call["prompt"]
               for call in invocations) == (2 if fail_chapter_once else 1)
    visual = next(call for call in invocations if call["frames"])
    assert visual["frames"] == {"frame_0000.jpg": "ffd8", "frame_0001.jpg": "ffd8"}
    prompt = visual["prompt"]
    assert evidence["description"] in prompt
    assert "Frame at 2.0s: frame_0000.jpg" in prompt
    assert "Frame at 7.5s: frame_0001.jpg" in prompt
    assert prompt.index("[2.0s]") < prompt.index("Narration defines the fast average.") < prompt.index("[7.5s]")
    assert prompt.index("[7.5s]") < prompt.index("Narration shows the cross.")


    written, provenance = generator.generate(source, evidence, draft=result["draft"])
    assert written.writeup == generated().writeup
    assert provenance["provider"] == "command_code"
    writing_call = json.loads(calls.read_text().splitlines()[-1])
    assert result["draft"] in writing_call["prompt"]
    assert writing_call["frames"] == visual["frames"]


    recorded_calls = calls.read_bytes()
    assert generator.draft_writeup(source, evidence, threading.Event()) == result
    assert calls.read_bytes() == recorded_calls
