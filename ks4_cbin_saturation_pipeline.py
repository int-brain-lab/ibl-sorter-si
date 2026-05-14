"""Run KS4 + analyzer + Bombcell + ALF on a single .ap.cbin recording, using
the saturation-aware preprocessing from preprocessing_steps.py.

Requires the `olive-saturation` branch of int-brain-lab/spikeinterface, which
adds `spre.detect_and_remove_artifacts` with `method="saturation"`.

Usage as a library:
    from ks4_cbin_saturation_pipeline import run_pipeline
    sess = run_pipeline(cbin_file, output_root)

Usage as a CLI:
    python ks4_cbin_saturation_pipeline.py \\
        --cbin /path/to/_spikeglx_ephysData_g0_t0.imec.ap.cbin \\
        --output-root /path/to/output_root
"""
from pathlib import Path
import argparse
import json

import numpy as np
import pandas as pd
import spikeglx
import ibldsp.voltage
import spikeinterface as si
import spikeinterface.preprocessing as spre
from spikeinterface.sorters import get_default_sorter_params, read_sorter_folder

from ks4_cbin_utils import load_recordings_cbin
from utils import (
    run_kilosort4,
    build_sorting_analyzers,
    run_bombcell,
    export_alf,
)


_PROBE_KEY = "probe00"

PIPELINE_STAGES = ("preprocess", "kilosort4", "sorting_analyzer", "bombcell", "export_alf")


def build_paths_from_cbin(cbin_file: Path, output_root: Path) -> dict:
    """Build a sess dict from a direct .ap.cbin path.

    Outputs go to `output_root / <cbin_parent_dir_name> / {ks, sorting_analyzer,
    bombcell, alf}/`. Shape matches `ks4_cbin_utils.build_paths_cbin` so the
    downstream utilities work without modification.
    """
    cbin_file = Path(cbin_file)
    output_root = Path(output_root)

    if not cbin_file.is_file():
        raise FileNotFoundError(f"cbin file not found: {cbin_file}")
    if not cbin_file.name.endswith(".ap.cbin"):
        raise ValueError(f"Expected an .ap.cbin file, got: {cbin_file.name}")

    rec_folder = cbin_file.parent
    session_id = rec_folder.name

    base_folder = output_root / session_id
    ks_folder = base_folder / "ks"
    analyzer_folder = base_folder / "sorting_analyzer"
    bombcell_folder = base_folder / "bombcell"
    alf_folder = base_folder / "alf"

    for d in (ks_folder, analyzer_folder, bombcell_folder, alf_folder):
        d.mkdir(parents=True, exist_ok=True)

    P = {
        "probe": _PROBE_KEY,
        "rec_folder": rec_folder,
        "ap_cbin_path": cbin_file,
        "ks_folder": ks_folder,
        "alf_folder": alf_folder,
        "analyzer_folder": analyzer_folder,
        "bombcell_folder": bombcell_folder,
        "recording_json": ks_folder / "recording.json",
        "sorting_json": ks_folder / "sorting.json",
        "output_folder": ks_folder,
    }

    return {
        "session_name": session_id,
        "session_uuid": session_id,
        "base_folder": base_folder,
        "rec_folder": rec_folder,
        "ks_folder": ks_folder,
        "alf_folder": alf_folder,
        "analyzer_folder": analyzer_folder,
        "bombcell_folder": bombcell_folder,
        "recording_json": P["recording_json"],
        "sorting_json": P["sorting_json"],
        "output_folder": ks_folder,
        "present_probes": [_PROBE_KEY],
        "multi_probe": False,
        "probes": {_PROBE_KEY: P},
    }


def _build_artifact_periods(df_saturation: pd.DataFrame) -> np.ndarray:
    artifact_periods = np.empty(
        df_saturation.shape[0],
        dtype=[
            ("segment_index", "<i8"),
            ("start_sample_index", "<i8"),
            ("end_sample_index", "<i8"),
        ],
    )
    artifact_periods["segment_index"] = 0
    artifact_periods["start_sample_index"] = df_saturation["start_sample"].to_numpy(dtype=np.int64)
    artifact_periods["end_sample_index"] = df_saturation["stop_sample"].to_numpy(dtype=np.int64)
    return artifact_periods


def preprocess_recordings_saturation(sess: dict) -> dict:
    """Saturation-aware preprocessing matching preprocessing_steps.py.

    Per probe:
      phase_shift -> highpass_filter(300) -> interpolate_bad_channels
      -> common_reference(median, global) -> detect_and_remove_artifacts(saturation, apodization)
    """
    print(f"\nPreprocess (saturation): {sess['session_name']}")

    recordings = sess["recordings"]
    recordings_pp = {}
    preprocess_info = {}

    for probe_name, recording in recordings.items():
        P = sess["probes"][probe_name]
        cbin_file = Path(P["ap_cbin_path"])
        print(f"  {probe_name}: {cbin_file.name}")

        sr = spikeglx.Reader(cbin_file)

        channel_labels = ibldsp.voltage.detect_bad_channels_cbin(
            bin_file=cbin_file,
            display=False,
        )

        file_saturation = cbin_file.parent / "_iblqc_ephysSaturation.samples.pqt"
        if not file_saturation.exists():
            print(f"    detecting saturation -> {file_saturation.name}")
            ibldsp.voltage.saturation_cbin(
                bin_file_path=cbin_file,
                file_saturation=file_saturation,
            )
        df_saturation = pd.read_parquet(file_saturation)
        artifact_periods = _build_artifact_periods(df_saturation)
        print(f"    saturation periods: {len(artifact_periods)}")

        rec_pp = spre.phase_shift(recording)
        rec_pp = spre.highpass_filter(rec_pp, freq_min=300)

        bad_channel_ids = recording.get_channel_ids()[
            np.where(np.logical_and(channel_labels > 0, channel_labels < 3))[0]
        ]
        print(f"    bad channels: {len(bad_channel_ids)}")

        if len(bad_channel_ids) > 0:
            rec_pp = spre.interpolate_bad_channels(
                rec_pp,
                bad_channel_ids=bad_channel_ids,
            )

        rec_pp = spre.common_reference(
            rec_pp,
            operator="median",
            reference="global",
        )

        if len(artifact_periods) > 0:
            rec_pp = spre.detect_and_remove_artifacts(
                rec_pp,
                recording_to_detect=recording,
                method="saturation",
                mode="apodization",
                artifact_periods=artifact_periods,
                apodization=7,
                method_kwargs=dict(
                    saturation_threshold_uV=sr.range_volts[1] * 0.98 / sr.sample2volts[0],
                ),
            )

        recordings_pp[probe_name] = rec_pp
        preprocess_info[probe_name] = {
            "bad_channel_ids": list(bad_channel_ids),
            "channel_labels": list(channel_labels),
            "n_bad_channels": int(len(bad_channel_ids)),
            "n_saturation_periods": int(len(artifact_periods)),
            "file_saturation": str(file_saturation),
        }

    sess["recordings"] = recordings_pp
    sess["preprocess_info"] = preprocess_info
    return sess


def _ks4_done(P: dict) -> bool:
    log = Path(P["ks_folder"]) / "spikeinterface_log.json"
    if not log.is_file():
        return False
    try:
        with log.open() as f:
            return json.load(f).get("run_time") is not None
    except Exception:
        return False


def _analyzer_done(P: dict) -> bool:
    try:
        si.load_sorting_analyzer(P["analyzer_folder"])
        return True
    except Exception:
        return False


def _bombcell_done(P: dict) -> bool:
    return (Path(P["bombcell_folder"]) / "bombcell_labels.csv").is_file()


def _alf_done(P: dict) -> bool:
    alf_folder = Path(P["alf_folder"])
    return alf_folder.is_dir() and any(alf_folder.iterdir())


def _detect_first_missing_stage(sess: dict) -> str | None:
    """Return the name of the earliest stage with missing/incomplete output across all probes.

    Returns None if every stage is complete for every probe.
    """
    for P in sess["probes"].values():
        if not _ks4_done(P):
            return "kilosort4"
        if not _analyzer_done(P):
            return "sorting_analyzer"
        if not _bombcell_done(P):
            return "bombcell"
        if not _alf_done(P):
            return "export_alf"
    return None


def _load_existing_sortings(sess: dict) -> None:
    """Populate sess['sortings'] by loading from each probe's KS4 output folder."""
    print("Loading existing sortings from KS4 output folders.")
    sess["sortings"] = {}
    for probe, P in sess["probes"].items():
        sess["sortings"][probe] = read_sorter_folder(P["ks_folder"])


def _populate_analyzer_folders(sess: dict) -> None:
    """Populate sess['analyzer_folders'] from existing analyzer dirs (no load)."""
    sess["analyzer_folders"] = {probe: P["analyzer_folder"] for probe, P in sess["probes"].items()}


def run_pipeline(
    cbin_file,
    output_root,
    ks_params: dict | None = None,
    ks_remove_existing_folder: bool = True,
    analyzer_n_jobs: int = 8,
    analyzer_chunk_duration: str = "1s",
    export_n_jobs: int = 8,
    export_chunk_duration: str = "1s",
    job_n_jobs: int = 8,
    job_chunk_duration: str = "1s",
    start_from: str = "auto",
) -> dict:
    """End-to-end: paths -> load -> preprocess -> KS4 -> analyzer -> bombcell -> ALF.

    `start_from` controls resumption:
      - "auto": skip stages whose outputs already exist on disk.
      - "preprocess": full rerun.
      - "kilosort4" / "sorting_analyzer" / "bombcell" / "export_alf":
        run the named stage and everything after, overwriting their outputs.
    """
    if start_from != "auto" and start_from not in PIPELINE_STAGES:
        raise ValueError(
            f"start_from={start_from!r} is invalid. "
            f"Must be 'auto' or one of {PIPELINE_STAGES}."
        )

    si.set_global_job_kwargs(n_jobs=job_n_jobs, chunk_duration=job_chunk_duration)

    sess = build_paths_from_cbin(cbin_file, output_root)

    probe_key = sess["present_probes"][0]
    print(f"Session: {sess['session_name']}")
    print(f"  rec_folder:  {sess['rec_folder']}")
    print(f"  ap.cbin:     {sess['probes'][probe_key]['ap_cbin_path'].name}")
    print(f"  output base: {sess['base_folder']}")

    # Setup the inputs for the relevant stage to run.
    if start_from == "auto":
        first_missing = _detect_first_missing_stage(sess)
        if first_missing is None:
            print("All pipeline outputs present. Nothing to do.")
            return sess
        print(f"[auto-resume] starting from: {first_missing}")
        start_from = first_missing
    else:
        print(f"[start-from] {start_from}")

    stages_to_run = set(PIPELINE_STAGES[PIPELINE_STAGES.index(start_from):])

    if stages_to_run & {"preprocess", "kilosort4", "sorting_analyzer"}:
        load_recordings_cbin(sess)
        preprocess_recordings_saturation(sess)

    if "sorting_analyzer" in stages_to_run and "kilosort4" not in stages_to_run:
        _load_existing_sortings(sess)

    if "export_alf" in stages_to_run and "sorting_analyzer" not in stages_to_run:
        _populate_analyzer_folders(sess)


    # Do the actual computations or skip it, if needed.
    if "kilosort4" in stages_to_run:
        run_kilosort4(
            sess,
            params=ks_params if ks_params is not None else get_default_sorter_params("kilosort4"),
            remove_existing_folder=ks_remove_existing_folder,
        )

    if "sorting_analyzer" in stages_to_run:
        build_sorting_analyzers(
            sess,
            n_jobs=analyzer_n_jobs,
            chunk_duration=analyzer_chunk_duration,
        )

    if "bombcell" in stages_to_run:
        run_bombcell(sess)

    if "export_alf" in stages_to_run:
        export_alf(
            sess,
            n_jobs=export_n_jobs,
            chunk_duration=export_chunk_duration,
        )

    print("\nDone.")
    return sess


def main():
    parser = argparse.ArgumentParser(
        description="Run KS4 pipeline with saturation-aware preprocessing on a single .ap.cbin file.",
    )
    parser.add_argument("--cbin", type=Path, required=True, help="Path to .ap.cbin file")
    parser.add_argument("--output-root", type=Path, required=True, help="Output root directory")
    parser.add_argument("--analyzer-n-jobs", type=int, default=8)
    parser.add_argument("--analyzer-chunk-duration", type=str, default="1s")
    parser.add_argument("--export-n-jobs", type=int, default=8)
    parser.add_argument("--export-chunk-duration", type=str, default="1s")
    parser.add_argument(
        "--job-n-jobs",
        type=int,
        default=8,
        help="Global n_jobs for any spikeinterface step that doesn't take its own (e.g. KS4 write_binary, estimate_sparsity).",
    )
    parser.add_argument(
        "--job-chunk-duration",
        type=str,
        default="1s",
        help="Global chunk_duration paired with --job-n-jobs.",
    )
    parser.add_argument(
        "--keep-existing-ks-folder",
        action="store_true",
        help="If set, do not remove an existing kilosort output folder before running.",
    )
    parser.add_argument(
        "--start-from",
        choices=("auto",) + PIPELINE_STAGES,
        default="auto",
        help=(
            "Stage to start from. 'auto' (default) skips stages whose outputs are "
            "already present on disk and runs only what's missing; if everything is "
            "present, exits immediately. 'preprocess' forces a full rerun. Any other "
            "value runs that stage and everything after, overwriting their outputs."
        ),
    )
    args = parser.parse_args()

    run_pipeline(
        cbin_file=args.cbin,
        output_root=args.output_root,
        ks_remove_existing_folder=not args.keep_existing_ks_folder,
        analyzer_n_jobs=args.analyzer_n_jobs,
        analyzer_chunk_duration=args.analyzer_chunk_duration,
        export_n_jobs=args.export_n_jobs,
        export_chunk_duration=args.export_chunk_duration,
        job_n_jobs=args.job_n_jobs,
        job_chunk_duration=args.job_chunk_duration,
        start_from=args.start_from,
    )


if __name__ == "__main__":
    main()
