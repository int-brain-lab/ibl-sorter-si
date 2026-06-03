from pathlib import Path
import spikeinterface.preprocessing as spre

import numpy as np
import spikeinterface.extractors as se
from viewephys.gui import viewephys
import spikeinterface.full as si
import spikeinterface.preprocessing as spre
import ibldsp.voltage
import spikeglx
import pandas as pd
# 1) Load your recording

# NB: use this branch of spike interface
# https://github.com/int-brain-lab/spikeinterface/tree/olive-saturation


cbin_file = Path("/datadisk/Data/2026/Fedora/mnt/recordings/11a5a93e-58a9-4ed0-995e-52279ec16b98/_spikeglx_ephysData_g0_t0.imec.ap.cbin")
# cbin_file = Path('/Users/olivier/Documents/datadisk/sample-ap/_spikeglx_ephysData_g0_t0.imec0.ap.cbin')
file_saturation = cbin_file.parent.joinpath("_iblqc_ephysSaturation.samples.pqt")

sr = spikeglx.Reader(cbin_file)
recording = se.CompressedBinaryIblExtractor(cbin_file.parent)
channel_labels = ibldsp.voltage.detect_bad_channels_cbin(bin_file=cbin_file, display=True)


# TODO do this with spikeinterface to leverage the multiprocessing part spre.detect_saturation_periods()
if not file_saturation.exists():
    ibldsp.voltage.saturation_cbin(bin_file_path=cbin_file, file_saturation=file_saturation)
df_saturation = pd.read_parquet(file_saturation)


# Array
# with dtype ``artifact_dtype`` describing each saturation period.
# Fields: ``"start_sample_index"``, ``"end_sample_index"``,
# ``"segment_index"``.
# TODO add parallelization
# artifact_periods = spre.detect_saturation_periods(
#     recording,
#     saturation_threshold_uV=sr.range_volts[1] * 0.98 / sr.sample2volts[0],
#     diff_threshold_uV=300 * 1e-6 / sr.sample2volts[0] * sr.fs,
#     job_kwargs=dict(n_jobs=12),
# )


artifact_periods = np.empty(
    df_saturation.shape[0],
    dtype=[
        ("segment_index", "<i8"),
        ("start_sample_index", "<i8"),
        ("end_sample_index", "<i8"),
    ],
)

artifact_periods["segment_index"] = 0  # or whatever segment index you want
artifact_periods["start_sample_index"] = df_saturation["start_sample"].to_numpy(dtype=np.int64)
artifact_periods["end_sample_index"] = df_saturation["stop_sample"].to_numpy(dtype=np.int64)
# %%
recording_preprocessed = spre.phase_shift(recording)

recording_preprocessed = spre.highpass_filter(
    recording_preprocessed,
    freq_min=300,
)

bad_channel_ids = recording.get_channel_ids()[np.where(np.logical_and(channel_labels > 0, channel_labels < 3))[0]]

print(f"    bad channels: {bad_channel_ids}")

if len(bad_channel_ids) > 0:
    recording_preprocessed = spre.interpolate_bad_channels(
        recording_preprocessed,
        bad_channel_ids=bad_channel_ids,
    )

recording_preprocessed = spre.common_reference(
    recording_preprocessed,
    operator="median",
    reference="global",
)

recording_preprocessed = spre.detect_and_remove_artifacts(
    recording_preprocessed,
    recording_to_detect=recording,
    method="saturation",
    mode='apodization',
    artifact_periods=artifact_periods,
    apodization=7,
    method_kwargs=dict(saturation_threshold_uV=sr.range_volts[1] * 0.98 / sr.sample2volts[0]),
)

# %%
t0 = 27
s0, s1 = (int(t0 * recording.get_sampling_frequency()), int((t0 + 0.5) * recording.get_sampling_frequency()))
si_raw = recording.get_traces(start_frame=s0, end_frame=s1)
si_proc = recording_preprocessed.get_traces(start_frame=s0, end_frame=s1)

ibl_proc = ibldsp.voltage.destripe(sr[s0:s1, :-1].T, fs=sr.fs, k_filter=False, channel_labels=channel_labels)

eqcs = {}
eqcs['si_proc'] = viewephys(si_proc.T, recording.get_sampling_frequency(), title='si_proc')
eqcs['destripe'] = viewephys(ibl_proc / sr.channel_conversion_sample2v['ap'][0], sr.fs, title='destripe')
eqcs['diff'] = viewephys(si_proc.T - ibl_proc / sr.channel_conversion_sample2v['ap'][0], sr.fs, title='diff')
