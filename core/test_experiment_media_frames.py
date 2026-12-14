"""Frame index/contact-sheet refresh and requested-vs-decoded tracking."""
from __future__ import annotations

import json

import pytest
from PIL import Image

from scripts.experiment_media import refresh_frames


def samples(root):
    values = []
    for index, (requested, decoded) in enumerate([(2.0, 2.0), (3.0, 3.04)]):
        name = f"{index:02d}-{requested:07.2f}s.jpg"
        Image.new("RGB", (12, 12), "blue" if index == 0 else "red").save(root / "frames" / name)
        values.append({"frame_id": name[:-4], "file": "frames/" + name,
                       "review_file": "frames/" + name, "seconds": decoded,
                       "requested_seconds": requested, "decoded_seconds": decoded})
    return values


def test_refresh_frames_rebuilds_index_and_contact_sheet(tmp_path):
    root = tmp_path / "evidence"
    (root / "frames").mkdir(parents=True)
    frames = samples(root)
    refresh_frames(root, frames)
    index = json.loads((root / "frames/index.json").read_text())
    assert [item["frame_id"] for item in index] == [item["frame_id"] for item in frames]
    assert [item["decoded_seconds"] for item in index] == [2.0, 3.04]
    assert (root / "frames/contact-sheet.jpg").is_file()
    (root / frames[0]["file"]).unlink()
    with pytest.raises(ValueError, match="missing"):
        refresh_frames(root, frames)
