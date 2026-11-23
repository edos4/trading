"""Freeze, capture or score Experiment 5. Run capture after each market close."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.kronos_weekly import exclusive_lock


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'capture', 'score'))
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--market', choices=('us', 'ph', 'both'), default='both')
    args = parser.parse_args()
    os.environ['CUDA_VISIBLE_DEVICES'] = ''
    from core.kronos_study_forward import capture, freeze, score
    if not (args.output/'experiment.json').is_file():
        parser.error('First generate the retrospective study in --output')
    with exclusive_lock(args.output/'forward.lock'):
        if args.action == 'freeze':
            freeze(args.output)
        elif args.action == 'capture':
            capture(args.output, ['us', 'ph'] if args.market == 'both' else [args.market])
        report = score(args.output)
        for mode in ('live', 'pinned'):
            print(mode, {k:report[mode][k] for k in ('rows', 'pending', 'unavailable', 'scored', 'accuracy')})


if __name__ == '__main__':
    main()
