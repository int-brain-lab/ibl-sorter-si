"""Integration tests for the KS4 spike-sorting pipeline.

Each test method runs :func:`run_pipeline` on one of the fixture datasets
stored under ``tests/fixtures/``.  The fixtures are large binary recordings
(~GB each) that are **gitignored** — generate them locally with
``tests/fixtures/create_sample_datasets.py`` before running these tests.

Run with::

    python -m unittest tests.test_pipeline -v
"""

#%% Imports
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Ensure the repo root is on sys.path so the pipeline's flat imports
# (``from ks4_cbin_utils import ...``, ``from utils import ...``) resolve.
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# ---------------------------------------------------------------------------
# Fixture paths — one .ap.cbin per dataset
# ---------------------------------------------------------------------------
_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

_NP1_CBIN = (
    _FIXTURES_DIR
    / "1a276285-8b0e-4cc9-9f0a-a3a002978724"
    / "_spikeglx_ephysData_g0_t0.imec0.ap.cbin"
)

_NP24_CBIN = (
    _FIXTURES_DIR
    / "d05899aa-7df1-4143-bdbc-3cab0b13ae4a"
    / "_spikeglx_ephysData_g0_t0.imec0.ap.cbin"
)

_NP24_TEST_CBIN = (
    _FIXTURES_DIR
    / "testprobe_d05899a"
    / "_spikeglx_ephysData_g0_t0.imec0.ap.cbin"
)


def _has_fixture(cbin_path: Path) -> bool:
    """Return True if the fixture .ap.cbin file exists on disk."""
    return cbin_path.is_file()


#%% Test class
class TestPipeline(unittest.TestCase):
    """End-to-end integration tests for ``run_pipeline``."""

    # ------------------------------------------------------------------
    # NP1 dataset (1a276285)
    # ------------------------------------------------------------------
    @unittest.skipUnless(
        _has_fixture(_NP1_CBIN),
        f"Fixture missing: {_NP1_CBIN}",
    )
    def test_np1_1a276285(self):
        """Run full pipeline on the NP1 benchmark dataset (1a276285)."""
        self._run_and_verify(_NP1_CBIN)

    # ------------------------------------------------------------------
    # NP2.4 dataset (d05899aa)
    # ------------------------------------------------------------------
    @unittest.skipUnless(
        _has_fixture(_NP24_CBIN),
        f"Fixture missing: {_NP24_CBIN}",
    )
    def test_np24_d05899aa(self):
        """Run full pipeline on the NP2.4 dataset (d05899aa)."""
        self._run_and_verify(_NP24_CBIN)

    # ------------------------------------------------------------------
    # NP2.4 test-probe dataset (testprobe_d05899a)
    # ------------------------------------------------------------------
    @unittest.skipUnless(
        _has_fixture(_NP24_TEST_CBIN),
        f"Fixture missing: {_NP24_TEST_CBIN}",
    )
    def test_np24_testprobe(self):
        """Run full pipeline on the NP2.4 test-probe dataset (testprobe_d05899a)."""
        self._run_and_verify(_NP24_TEST_CBIN)

    # ------------------------------------------------------------------
    # Shared helper
    # ------------------------------------------------------------------
    def _run_and_verify(self, cbin_path: Path):
        """Run the pipeline on *cbin_path* in a temp dir and check outputs.

        Parameters
        ----------
        cbin_path : Path
            Absolute path to the ``.ap.cbin`` fixture file.
        """
        # Import here so the skip decorators work even when deps are missing.
        from ks4_cbin_saturation_pipeline import run_pipeline

        with tempfile.TemporaryDirectory() as tmpdir:
            logger.info("Running pipeline for %s -> %s", cbin_path.name, tmpdir)

            # Run the full pipeline, single-threaded for determinism.
            sess = run_pipeline(
                cbin_file=cbin_path,
                output_root=tmpdir,
                start_from="preprocess",
                analyzer_n_jobs=8,
                analyzer_chunk_duration="1s",
                export_n_jobs=8,
                export_chunk_duration="1s",
                job_n_jobs=8,
                job_chunk_duration="1s",
            )

            # --- Assertions ------------------------------------------------
            probe_key = sess["present_probes"][0]
            P = sess["probes"][probe_key]

            # KS4 output: spikeinterface_log.json must exist
            ks_log = Path(P["ks_folder"]) / "spikeinterface_log.json"
            self.assertTrue(
                ks_log.is_file(),
                f"KS4 log missing: {ks_log}",
            )

            # Bombcell: bombcell_labels.csv must exist
            bc_labels = Path(P["bombcell_folder"]) / "bombcell_labels.csv"
            self.assertTrue(
                bc_labels.is_file(),
                f"Bombcell labels missing: {bc_labels}",
            )

            # ALF folder should be non-empty
            alf_folder = Path(P["alf_folder"])
            self.assertTrue(
                alf_folder.is_dir(),
                f"ALF folder missing: {alf_folder}",
            )
            alf_files = list(alf_folder.iterdir())
            self.assertGreater(
                len(alf_files),
                0,
                f"ALF folder is empty: {alf_folder}",
            )

            logger.info(
                "Pipeline OK — KS4 log, bombcell labels, and %d ALF files present.",
                len(alf_files),
            )


if __name__ == "__main__":
    unittest.main()
