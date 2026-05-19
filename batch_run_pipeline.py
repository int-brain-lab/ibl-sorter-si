"""Batch driver: discover .ap.cbin files under a recordings root and run
ks4_cbin_saturation_pipeline.py on each, sequentially.

Each session runs in its own subprocess so a failure in one session (including
hard crashes like segfaults or OOM kills) doesn't stop the batch. Per-session
stdout/stderr are captured to <output_root>/<UUID>/<UUID>.{out,err}.

Usage:
    python batch_run_pipeline.py --output-root /path/to/output_root
    python batch_run_pipeline.py --output-root /path/to/out --recordings-root /custom/recordings
    python batch_run_pipeline.py --output-root /path/to/out --start-from sorting_analyzer
    python batch_run_pipeline.py --output-root /path/to/out --dry-run

Any extra flags are forwarded verbatim to ks4_cbin_saturation_pipeline.py:
    python batch_run_pipeline.py --output-root /path/to/out --job-n-jobs 16
"""
# TODO: What was the actual command that was launched for a particular cbin file -I should print it in the log.

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from ks4_cbin_saturation_pipeline import PIPELINE_STAGES

DEFAULT_RECORDINGS_ROOT = Path('/mnt/s0/Data/2026_spike_sorting_benchmarks/recordings')
PIPELINE_SCRIPT = Path(__file__).resolve().parent / 'ks4_cbin_saturation_pipeline.py'


def find_cbin_files(recordings_root: Path) -> list[Path]:
    return sorted(recordings_root.rglob('*.ap.cbin'))


def run_one(cbin: Path, output_root: Path, extra_args: list[str]) -> tuple[int, float]:
    """Run the pipeline as a subprocess on a single cbin.

    Returns (returncode, elapsed_seconds). stdout/stderr go to per-session log files.
    """
    session_id = cbin.parent.name
    base_folder = output_root / session_id
    base_folder.mkdir(parents=True, exist_ok=True)
    out_file = base_folder / f'{session_id}.out'
    err_file = base_folder / f'{session_id}.err'

    cmd = [
        sys.executable,
        str(PIPELINE_SCRIPT),
        '--cbin',
        str(cbin),
        '--output-root',
        str(output_root),
        *extra_args,
    ]
    env = {**os.environ, 'PYTHONUNBUFFERED': '1'}

    start = time.monotonic()
    with out_file.open('w', buffering=1) as fout, err_file.open('w', buffering=1) as ferr:
        proc = subprocess.run(cmd, stdout=fout, stderr=ferr, env=env, check=False)
    elapsed = time.monotonic() - start
    return proc.returncode, elapsed


def main():
    parser = argparse.ArgumentParser(
        description='Run the saturation KS4 pipeline on every .ap.cbin under a recordings root.',
        epilog='Any unrecognized arguments are forwarded to ks4_cbin_saturation_pipeline.py.',
    )
    parser.add_argument(
        '--recordings-root',
        type=Path,
        default=DEFAULT_RECORDINGS_ROOT,
        help=f'Root containing per-session UUID dirs with .ap.cbin files. Default: {DEFAULT_RECORDINGS_ROOT}',
    )
    parser.add_argument(
        '--output-root',
        type=Path,
        required=True,
        help='Root under which per-session output dirs are created.',
    )
    parser.add_argument(
        '--start-from',
        choices=('auto',) + PIPELINE_STAGES,
        default='auto',
        help="Forwarded to the pipeline. 'auto' (default) resumes per session.",
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='List discovered .ap.cbin files and exit without running the pipeline.',
    )
    args, passthrough = parser.parse_known_args()

    cbin_files = find_cbin_files(args.recordings_root)
    print(f'Found {len(cbin_files)} .ap.cbin file(s) under {args.recordings_root}')
    for c in cbin_files:
        print(f'  {c}')

    if args.dry_run:
        return
    if not cbin_files:
        print('Nothing to do.')
        return

    extra = ['--start-from', args.start_from, *passthrough]
    print(f'\nForwarding to pipeline: {" ".join(extra)}\n')

    succeeded: list[tuple[str, float]] = []
    failed: list[tuple[str, float, int, str]] = []
    overall_start = time.monotonic()
    total = len(cbin_files)

    for i, cbin in enumerate(cbin_files, 1):
        session_id = cbin.parent.name
        print(f'[{i}/{total}] {session_id}')
        try:
            rc, elapsed = run_one(cbin, args.output_root, extra)
        except Exception as e:
            failed.append((session_id, 0.0, -1, repr(e)))
            print(f'  EXCEPTION: {e}')
            continue
        if rc == 0:
            succeeded.append((session_id, elapsed))
            print(f'  ok    ({elapsed / 60:.1f} min)')
        else:
            log_dir = args.output_root / session_id
            failed.append((session_id, elapsed, rc, str(log_dir)))
            print(f'  FAILED rc={rc} ({elapsed / 60:.1f} min) — see {log_dir}/{session_id}.err')

    overall_elapsed = time.monotonic() - overall_start
    print('\n=== Summary ===')
    print(f'Total: {total} | succeeded: {len(succeeded)} | failed: {len(failed)}')
    print(f'Wall time: {overall_elapsed / 60:.1f} min')
    if failed:
        print('\nFailed sessions:')
        for session_id, elapsed, rc, info in failed:
            print(f'  {session_id}  rc={rc}  ({elapsed / 60:.1f} min)  {info}')


if __name__ == '__main__':
    main()
