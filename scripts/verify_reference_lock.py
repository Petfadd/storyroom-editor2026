"""Verify the locked motion-graphics reference collection.

Exit code 1 if anything is missing, resized or changed. Suitable for CI and for a
pre-merge check before any motion-graphics change is approved.

    python scripts/verify_reference_lock.py [--verbose]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    import reference_lock
    import reference_restore

    result = reference_restore.status()
    if args.json:
        print(json.dumps(result, indent=1))
    else:
        print(f"locked      : {result['locked']}")
        print(f"references  : {result['checked']} registered")
        print(f"archive     : {', '.join(result.get('archive_paths') or ['none found'])}")
        if result['ok']:
            print('result      : OK, every reference is the original')
        else:
            print(f"result      : FAIL, {len(result['problems'])} problem(s)")
            for problem in result['problems']:
                line = f"  - {problem['file']}: {problem['problem']}"
                if args.verbose and problem.get('expected'):
                    line += f" (expected {problem['expected']}, found {problem['actual']})"
                print(line)
            print('  Run `python reference_restore.py` to put the originals back.')
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
