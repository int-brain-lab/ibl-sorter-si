import logging
import shutil
from pathlib import Path

import numpy as np
import spikeglx
from brainbox.io.one import SpikeSortingLoader

from one.api import ONE

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')

one = ONE()

pids = [
    '1a276285-8b0e-4cc9-9f0a-a3a002978724',  # Benchmark PIDS start
    'd05899aa-7df1-4143-bdbc-3cab0b13ae4a',  # NP2.4 start probe00abcd a133a416-bb0a-406a-9a30-97516dd5d8cd KM_043/2025-04-17/001
]

BATCHSIZE = 60000
OUT_PATH = Path('.')
TIME_SEL = [500, 1100]  # extracts 20 mins between 500 and 1700 seconds


def write_subset(sr, out_file, compress=True):
    """
    Write a time-window subset of a SpikeGLX recording to disk.

    The subset is defined by `TIME_SEL`, converted from seconds to sample
    indices using `sr.fs`. Data are written in batches from `sr._raw` to the
    output binary file, and the corresponding `.meta` file is copied alongside
    it.

    If `compress` is True, the written file is reopened and compressed in
    place using SpikeGLX's compression routine.

    Parameters
    ----------
    sr : spikeglx.Reader
        Source recording reader.
    out_file : pathlib.Path
        Destination `.bin` file path for the extracted subset.
    compress : bool, optional
        Whether to compress the output file after writing, by default True.
    """

    first_last = (np.array(TIME_SEL) * sr.fs).astype(np.int64)
    print('writing ', out_file)
    if out_file.exists() and out_file.stat().st_size == np.diff(first_last)[0] * sr.nc * 2:
        return

    with open(out_file, 'bw+') as fid:
        first = first_last[0]

        while True:
            last = first + BATCHSIZE
            last = np.minimum(first_last[1], last)
            sr._raw[first:last, :].tofile(fid)
            first += BATCHSIZE
            if first_last[1] == last:
                break
    shutil.copy(sr.file_meta_data, out_file.with_suffix('.meta'))

    if compress:
        sr_out = spikeglx.Reader(out_file)
        sr_out.compress_file(keep_original=False)


for pid in pids:
    out_probe_path = OUT_PATH.joinpath(pid)
    if out_probe_path.exists():
        print('SKIP:', pid)

    ssl = SpikeSortingLoader(one=one, pid=pid)
    sr_ap = ssl.raw_electrophysiology(band='ap', stream=False)
    sr_lf = ssl.raw_electrophysiology(band='lf', stream=False)
    out_probe_path.mkdir(exist_ok=True, parents=True)

    out_file_ap = out_probe_path.joinpath(sr_ap.file_bin.name).with_suffix('.bin')
    write_subset(sr_ap, out_file_ap)
    out_file_lf = out_probe_path.joinpath(sr_lf.file_bin.name).with_suffix('.bin')
    write_subset(sr_lf, out_file_lf)
