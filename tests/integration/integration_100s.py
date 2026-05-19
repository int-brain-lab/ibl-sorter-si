import shutil
from importlib.metadata import version

from iblsorter.params import load_integration_config
from iblutil.util import setup_logger
from ks4_cbin_saturation_pipeline import run_pipeline

__version__ = version('ibl-sorter-si')
config = load_integration_config()
_logger = setup_logger('iblsorter', level=config.log_level)
_logger.info(config)
override_params = {}
label = ''


def run_integration_test(bin_file):
    """
    The folder architecture is as follows
    /mnt/s1/spikesorting/integration_tests1.6a.dev0/imec_385_100s  output_dir
    ---- pykilosort  ks_output_dir
    ---- alf_path  alf_path

    :param bin_file:
    """
    output_dir = config.integration_data_path.joinpath(
        'testing_output', 'integration_100s', f'{__version__}' + label, bin_file.name.split('.')[0]
    )
    ks_output_dir = output_dir.joinpath('iblsorter-si')
    shutil.rmtree(config.scratch_dir, ignore_errors=True)
    config.scratch_dir.mkdir(exist_ok=True)
    ks_output_dir.mkdir(parents=True, exist_ok=True)

    _logger.info(f'Running Integration test for {bin_file}')

    # Run the full pipeline, single-threaded for determinism.
    run_pipeline(
        cbin_file=bin_file,
        output_root=ks_output_dir,
        start_from='preprocess',
        analyzer_n_jobs=8,
        analyzer_chunk_duration='1s',
        export_n_jobs=8,
        export_chunk_duration='1s',
        job_n_jobs=8,
        job_chunk_duration='1s',
    )

    _logger.info('Pipeline did complete')


if __name__ == '__main__':
    run_integration_test(config.integration_data_path.joinpath('stand-alone', 'imec_385_100s.ap.bin'))
