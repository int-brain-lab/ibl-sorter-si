import logging
from pathlib import Path

from spikeinterface.extractors import SpikeGLXRecordingExtractor, read_cbin_ibl, read_spikeglx

logger = logging.getLogger(__name__)


_PROBE_KEY = 'probe00'


def _find_ap_file(rec_folder: Path) -> Path:
    """Return the single .ap.cbin or .ap.bin file inside rec_folder."""
    matches = sorted(rec_folder.glob('*.ap.cbin')) or sorted(rec_folder.glob('*.ap.bin'))
    if not matches:
        listing = '\n  '.join(sorted(p.name for p in rec_folder.iterdir()))
        raise FileNotFoundError(f'No .ap.cbin or .ap.bin file in {rec_folder}.\nFolder contents:\n  {listing}')
    if len(matches) > 1:
        names = ', '.join(p.name for p in matches)
        raise RuntimeError(f'Expected exactly one AP file in {rec_folder}, found {len(matches)}: {names}')
    return matches[0]


def build_paths_cbin(
    session_uuid: str,
    recordings_root: Path,
    output_root: Path,
) -> dict:
    """Build a sess dict for a single session UUID on flat .cbin layout.

    Outputs go to `output_root / session_uuid / {ks, sorting_analyzer, bombcell, alf}/`,
    parallel to existing sorter output trees (iblsorter, allen).

    The returned dict is shaped to be consumed by `preprocess_recordings`,
    `run_kilosort4`, `build_sorting_analyzers`, `run_bombcell`, and `export_alf`
    from utils.py without modification.
    """
    recordings_root = Path(recordings_root)
    output_root = Path(output_root)

    rec_folder = recordings_root / session_uuid
    if not rec_folder.is_dir():
        raise FileNotFoundError(f'Session folder not found: {rec_folder}')

    ap_cbin_path = _find_ap_file(rec_folder)

    base_folder = output_root / session_uuid
    ks_folder = base_folder / 'ks'
    analyzer_folder = base_folder / 'sorting_analyzer'
    bombcell_folder = base_folder / 'bombcell'
    alf_folder = base_folder / 'alf'

    for d in (ks_folder, analyzer_folder, bombcell_folder, alf_folder):
        d.mkdir(parents=True, exist_ok=True)

    p = {
        'probe': _PROBE_KEY,
        'rec_folder': rec_folder,
        'ap_cbin_path': ap_cbin_path,
        'ks_folder': ks_folder,
        'alf_folder': alf_folder,
        'analyzer_folder': analyzer_folder,
        'bombcell_folder': bombcell_folder,
        'recording_json': ks_folder / 'recording.json',
        'sorting_json': ks_folder / 'sorting.json',
        'output_folder': ks_folder,
    }

    return {
        'session_name': session_uuid,
        'session_uuid': session_uuid,
        'base_folder': base_folder,
        'rec_folder': rec_folder,
        'ks_folder': ks_folder,
        'alf_folder': alf_folder,
        'analyzer_folder': analyzer_folder,
        'bombcell_folder': bombcell_folder,
        'recording_json': p['recording_json'],
        'sorting_json': p['sorting_json'],
        'output_folder': ks_folder,
        'present_probes': [_PROBE_KEY],
        'multi_probe': False,
        'probes': {_PROBE_KEY: p},
    }


def load_recordings_cbin(sess: dict) -> dict:
    """Load the AP .cbin recording for the session."""
    logger.info(f'Loading: {sess["session_name"]}')

    sess['recordings'] = {}

    for probe, p in sess['probes'].items():
        logger.info(f'  {p["ap_cbin_path"].name}')
        if p['ap_cbin_path'].suffix == '.cbin':
            rec = read_cbin_ibl(
                folder_path=p['rec_folder'],
                cbin_file_path=p['ap_cbin_path'],
                stream_name='ap',
            )
        else:
            stream_names, _ = SpikeGLXRecordingExtractor.get_streams(folder_path=p['rec_folder'])
            ap_stream = next(s for s in stream_names if s.endswith('.ap'))
            rec = read_spikeglx(folder_path=p['rec_folder'], stream_name=ap_stream)
        sess['recordings'][probe] = rec

    return sess
