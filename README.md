# ibl-sorter-si

KS4 (Kilosort 4) spike-sorting pipeline for the International Brain Laboratory (IBL), built on [SpikeInterface](https://github.com/SpikeInterface/spikeinterface).

Uses a saturation-aware preprocessing chain (phase shift, highpass filter, bad-channel interpolation, common reference, artifact removal) followed by Kilosort 4 sorting, quality metrics via Bombcell, and export to ALF format.

Requires the [`olive-saturation-with-cbin-fix`](https://github.com/int-brain-lab/spikeinterface/tree/olive-saturation-with-cbin-fix) branch of int-brain-lab/spikeinterface.

## Installation

```bash
pip install -e .
```

This installs all dependencies listed in `pyproject.toml`, including the custom SpikeInterface branch.

## Usage

### As a CLI

```bash
python ks4_cbin_saturation_pipeline.py \
    --cbin /path/to/_spikeglx_ephysData_g0_t0.imec.ap.cbin \
    --output-root /path/to/output_root
```

Key options:

| Flag | Default | Description |
|------|---------|-------------|
| `--cbin` | *(required)* | Path to `.ap.cbin` file |
| `--output-root` | *(required)* | Output root directory |
| `--start-from` | `auto` | Pipeline stage to resume from (`auto`, `preprocess`, `kilosort4`, `sorting_analyzer`, `bombcell`, `export_alf`) |
| `--job-n-jobs` | `8` | Global worker count for SpikeInterface parallel steps |
| `--keep-existing-ks-folder` | `False` | Do not delete existing KS output before re-running |

### As a library

```python
from ks4_cbin_saturation_pipeline import run_pipeline

sess = run_pipeline(
    cbin_file="/path/to/file.ap.cbin",
    output_root="/path/to/output",
)
```

## Pipeline stages

1. **preprocess** — Load `.ap.cbin`, detect bad channels and saturation periods, apply phase shift + highpass filter + interpolation + common reference + artifact removal.
2. **kilosort4** — Run Kilosort 4 spike sorting (GPU).
3. **sorting_analyzer** — Build a SpikeInterface `SortingAnalyzer` with quality metrics and waveform extensions.
4. **bombcell** — Run Bombcell quality-control labelling.
5. **export_alf** — Export results to IBL ALF format.

The `--start-from auto` mode (default) detects which stages have completed outputs on disk and resumes from the first missing one.

## Linting

Install dev dependencies and run ruff:

```bash
uv sync --group dev
ruff check .       # lint
ruff format .      # format
```

## Versioning

The version is defined in `pyproject.toml` under `[project] version`. To release a new version:

1. Bump the version in `pyproject.toml`:
   ```toml
   version = "X.Y.Z"
   ```
2. Commit and tag:
   ```bash
   git commit -m "Release vX.Y.Z"
   git tag vX.Y.Z
   git push origin main --tags
   ```

This project follows [semantic versioning](https://semver.org): `MAJOR.MINOR.PATCH`.

## Tests

Integration tests live in `tests/test_pipeline.py`. They run the full pipeline on fixture datasets.

### Setting up fixtures

Fixtures are ~9 GB of compressed SpikeGLX recordings and are **gitignored**. Generate them locally:

```bash
python tests/fixtures/create_sample_datasets.py
```

This downloads 10-minute subsets for two probe insertions from the IBL public archive via ONE.

### Running tests

```bash
python -m unittest tests.test_pipeline -v
```

Tests that cannot find their fixture `.ap.cbin` file are **skipped** automatically — no error is raised. A full run with all three fixtures requires a GPU and takes roughly 20-40 minutes depending on hardware.

## Project structure

```
ks4_cbin_saturation_pipeline.py  # Main pipeline entry point
ks4_cbin_utils.py                # Recording loading helpers
utils.py                         # KS4, analyzer, bombcell, ALF utilities
batch_run_pipeline.py            # Batch runner for multiple sessions
tests/
  test_pipeline.py               # Integration tests
  fixtures/
    create_sample_datasets.py    # Script to generate fixture data
    1a276285-.../                 # NP1 fixture (gitignored binaries)
    d05899aa-.../                 # NP2.4 fixture (gitignored binaries)
    testprobe_d05899a/           # NP2.4 test-probe fixture (gitignored binaries)
```
