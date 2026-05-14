# Bug Report: testprobe IMRO parsing failure due to `~` prefix handling

## Symptom

The integration test `test_np24_testprobe` (in `tests/test_pipeline.py:94`) fails
with a `ValueError` when parsing the IMRO table from the `testprobe_d05899a` meta
file:

```
ValueError: invalid literal for int() with base 10: '24,384'
```

The error originates in probeinterface's `_parse_imro_string`
(`.venv/lib/python3.11/site-packages/probeinterface/neuropixels_tools.py:489`),
at the line:

```python
header_values = tuple(map(int, header_str[1:].split(",")))
```

The function expects `header_str` to look like `(24,384` (i.e. the opening `(`
followed by a header like `24,384`), so `header_str[1:]` should be `24,384` and
`split(",")` gives `["24", "384"]`, each of which can be converted to `int`.

Instead, `header_str` is `(24,384` **with an extra leading `(`**, making
`header_str[1:]` equal to `24,384)(...` — or more precisely, the entire string
already contains `)(` separators that the `split(")")` call fails to separate
cleanly because the IMRO string has a double `((` at the start.

---

## The three code locations involved

### 1. neo's `read_meta_file` — the `~` stripping logic

**File:** `.venv/lib/python3.11/site-packages/neo/rawio/spikeglxrawio.py:567-586`

```python
def read_meta_file(meta_file):
    """parse the meta file"""
    with open(meta_file, mode="r") as f:
        lines = f.read().splitlines()

    meta = {}
    for line in lines:
        split_lines = line.split("=")
        if len(split_lines) != 2:
            continue
        k, v = split_lines
        if k.startswith("~"):
            # replace by the list
            k = k[1:]
            v = v[1:-1].split(")(")[1:]   # <-- line 583: strips outer parens, splits, drops header
        meta[k] = v

    return meta
```

When a key starts with `~`, neo:
1. Strips the `~` from the key name.
2. Processes the value: `v[1:-1]` removes the outer `(` and `)`, then
   `.split(")(")` splits on `)(`, and `[1:]` **drops the first element**
   (the IMRO header).

So for `~`-prefixed fields, `meta["imroTbl"]` is a **list of strings** (the
per-channel entries), with the header removed.

When a key does NOT start with `~`, the value is stored as-is — a raw string
including the outer parentheses.

### 2. cbin_ibl.py's `_read_cbin_probe` — the branching condition

**File:** `spikeinterface/src/spikeinterface/extractors/cbin_ibl.py:43-70`

```python
def _read_cbin_probe(meta_file, meta):
    """Build a Probe for a SpikeGLX meta, honoring IBL shank-split subsets."""
    if "snsSaveChanSubset_orig" not in meta:         # line 47
        return probeinterface.read_spikeglx(meta_file)  # line 48

    # ... otherwise, manual IMRO parsing path ...
    imro_table_string = meta["imroTbl"]              # line 65
    if isinstance(imro_table_string, list):           # line 66
        imro_table_string = "(" + ")(".join(imro_table_string) + ")"  # line 67

    full_probe = build_neuropixels_probe(probe_part_number=imDatPrb_pn)
    imro_per_channel = _parse_imro_string(imro_table_string, imDatPrb_pn)  # line 70
```

There are two code paths:
- **Path A (line 48):** When `snsSaveChanSubset_orig` is absent, delegate entirely
  to `probeinterface.read_spikeglx(meta_file)`, which re-reads the meta file from
  disk and handles IMRO parsing internally. This path does not use `meta["imroTbl"]`
  from neo at all.
- **Path B (lines 65-70):** When `snsSaveChanSubset_orig` IS present, read
  `meta["imroTbl"]` from neo's parsed dict. If it's a list (i.e., neo split it),
  reconstruct a string. Then pass it to `_parse_imro_string`.

### 3. probeinterface's `_parse_imro_string` — the failing `int()` call

**File:** `.venv/lib/python3.11/site-packages/probeinterface/neuropixels_tools.py:475-499`

```python
def _parse_imro_string(imro_table_string, probe_part_number):
    # ...
    header_str, *imro_table_values_list, _ = imro_table_string.strip().split(")")  # line 484
    # ...
    header_values = tuple(map(int, header_str[1:].split(",")))  # line 489  <-- FAILS
```

This function expects a complete, well-formed IMRO string like:
```
(24,384)(0 0 0 1 0)(1 0 0 1 1)...(383 3 0 1 95)
```

It splits on `)` and expects the first element (`header_str`) to be `(24,384`.
Then `header_str[1:]` → `24,384` → `split(",")` → `["24", "384"]` → `int()` works.

---

## Why each of the 3 fixtures behaves differently

| Fixture | `~` prefix on `imroTbl`? | `snsSaveChanSubset_orig`? | Code path | Outcome |
|---------|--------------------------|---------------------------|-----------|---------|
| **1a276285** (NP1) | YES (`~imroTbl`) | NO | Path A (line 48): `read_spikeglx` | **PASSES** — delegates to probeinterface which re-reads the file and handles `~` itself |
| **d05899aa** (NP2.4) | NO (`imroTbl`) | YES | Path B (lines 65-67) | **PASSES** — neo stores value as a raw string (no `~` → no list split), `isinstance(str)` so no reconstruction; the string is already correct |
| **testprobe_d05899a** (NP2.4) | YES (`~imroTbl`) | YES | Path B (lines 65-67) | **FAILS** — neo splits the value into a list with the header dropped, reconstruction omits the header |

### Detailed explanation per fixture

**1a276285 (NP1):**
- Meta file has `~imroTbl=...` (line 49) and `snsSaveChanSubset=0:383,768` (line 40)
  but NO `snsSaveChanSubset_orig`.
- `_read_cbin_probe` hits the early return at line 48 → `probeinterface.read_spikeglx(meta_file)`.
- probeinterface reads the file independently, handles `~` correctly. No issue.

**d05899aa (NP2.4):**
- Meta file has `imroTbl=...` (line 69, **no** `~` prefix) and
  `snsSaveChanSubset_orig=240:287,336:384` (line 75).
- neo's `read_meta_file` sees no `~`, stores `meta["imroTbl"]` as a **raw string**:
  `(24,384)(0 0 0 1 0)...(383 3 0 1 95)`.
- `_read_cbin_probe` enters Path B. `isinstance(imro_table_string, list)` is `False`,
  so the string passes through unchanged. `_parse_imro_string` receives a valid IMRO
  string. No issue.

**testprobe_d05899a (NP2.4) — THE FAILING CASE:**
- Meta file has `~imroTbl=...` (line 69, **with** `~` prefix) and
  `snsSaveChanSubset_orig=240:287,336:384` (line 75).
- neo's `read_meta_file` sees `~imroTbl`, processes the value:
  1. `v[1:-1]` strips the outer `(` and final `)`.
  2. `.split(")(")` splits into per-entry strings.
  3. `[1:]` drops the first element (the IMRO header `24,384`).
  4. `meta["imroTbl"]` = `["0 0 0 1 0", "1 0 0 1 1", ..., "383 3 0 1 95"]` — a
     **list** with **no header**.
- `_read_cbin_probe` enters Path B (because `snsSaveChanSubset_orig` exists).
- `isinstance(imro_table_string, list)` is `True`, so it reconstructs:
  ```python
  "(" + ")(".join(entries) + ")"
  # → "(0 0 0 1 0)(1 0 0 1 1)...(383 3 0 1 95)"
  ```
  The header `(24,384)` is **missing** because neo already dropped it.
- `_parse_imro_string` receives `(0 0 0 1 0)(1 0 0 1 1)...`.
- It splits on `)`, gets `header_str = "(0 0 0 1 0"`.
- `header_str[1:]` → `"0 0 0 1 0"`, `split(",")` → `["0 0 0 1 0"]`, then
  `int("0 0 0 1 0")` raises `ValueError`.

---

## Step-by-step trace of the failing case

1. **Meta file on disk** (line 69):
   ```
   ~imroTbl=(24,384)(0 0 0 1 0)(1 0 0 1 1)...(383 3 0 1 95)
   ```

2. **neo `read_meta_file`** (spikeglxrawio.py:575-584):
   - `k = "~imroTbl"`, `v = "(24,384)(0 0 0 1 0)...(383 3 0 1 95)"`
   - `k.startswith("~")` → True
   - `k = "imroTbl"` (strip `~`)
   - `v[1:-1]` → `"24,384)(0 0 0 1 0)...(383 3 0 1 95"` (strip outer parens)
   - `.split(")(")` → `["24,384", "0 0 0 1 0", "1 0 0 1 1", ..., "383 3 0 1 95"]`
   - `[1:]` → `["0 0 0 1 0", "1 0 0 1 1", ..., "383 3 0 1 95"]` (header `"24,384"` dropped)
   - `meta["imroTbl"]` = that list (384 entries, no header)

3. **`_read_cbin_probe`** (cbin_ibl.py:47):
   - `"snsSaveChanSubset_orig" in meta` → `True` → enters Path B
   - `imro_table_string = meta["imroTbl"]` → the list from step 2
   - `isinstance(imro_table_string, list)` → `True`
   - Reconstruction: `"(" + ")(".join(list) + ")"` →
     `"(0 0 0 1 0)(1 0 0 1 1)...(383 3 0 1 95)"` — **no header**

4. **`_parse_imro_string`** (neuropixels_tools.py:484):
   - `imro_table_string.strip().split(")")` → `["(0 0 0 1 0", "(1 0 0 1 1", ..., ""]`
   - `header_str = "(0 0 0 1 0"` (first element — should be the header but is actually the first channel entry)
   - Line 489: `header_str[1:]` → `"0 0 0 1 0"`, `split(",")` → `["0 0 0 1 0"]`
   - `int("0 0 0 1 0")` → **`ValueError: invalid literal for int() with base 10: '0 0 0 1 0'`**

---

## Where the fix should go

The bug is in the **reconstruction logic** in `cbin_ibl.py:65-67`. When
`meta["imroTbl"]` is a list (i.e., neo processed a `~`-prefixed field), the header
has been stripped by neo's `[1:]` slice. The `join` reconstruction does not restore
it.

**Fix location:** `spikeinterface/src/spikeinterface/extractors/cbin_ibl.py`, lines
65-67, inside `_read_cbin_probe`.

**What needs to happen:** When the IMRO value is a list (neo already stripped the
header), the code must either:

1. **Restore the header before joining.** This requires knowing what the header was.
   Since neo discards it, the code would need to re-read it from the raw meta file,
   or infer it from the probe type and channel count (e.g., `(24,384)` for NP2.4
   with 384 channels). The `imDatPrb_type` or `imDatPrb_pn` field in the meta dict
   can provide the IMRO type number, and `nSavedChans` minus the sync channel gives
   the channel count.

2. **Bypass neo's parsed value entirely.** Re-read the raw `~imroTbl` line from the
   meta file on disk, similar to what `probeinterface.read_spikeglx` does internally.

3. **Handle the headerless list in `_parse_imro_string`.** This would require
   changing probeinterface code, which is a third-party dependency — less desirable.

Option 1 is the most contained fix. The header for NP2.4 IMRO tables is
`(type,num_channels)` where `type` can be read from `meta["imDatPrb_type"]` (value
`24` for NP2.4) and `num_channels` = `int(meta["nSavedChans"]) - 1` (subtract the
sync channel). The fix at lines 65-67 would look something like:

```python
imro_table_string = meta["imroTbl"]
if isinstance(imro_table_string, list):
    # neo's read_meta_file drops the IMRO header when the key has a ~ prefix.
    # Reconstruct the header from probe metadata.
    imro_type = meta.get("imDatPrb_type", "0")
    n_chan = int(meta["nSavedChans"]) - 1
    header = f"({imro_type},{n_chan})"
    imro_table_string = header + "(" + ")(".join(imro_table_string) + ")"
```

---

## Summary table

| Component | File | Lines | Role |
|-----------|------|-------|------|
| Meta parser | `neo/rawio/spikeglxrawio.py` | 567-586 | Strips `~`, drops IMRO header via `[1:]` |
| Probe builder | `spikeinterface/extractors/cbin_ibl.py` | 43-70 | Branches on `snsSaveChanSubset_orig`; reconstructs IMRO string **without header** |
| IMRO parser | `probeinterface/neuropixels_tools.py` | 475-499 | Expects well-formed IMRO string with header; crashes on headerless input |
| Failing fixture | `tests/fixtures/testprobe_d05899a/...ap.meta` | 69, 75 | Has both `~imroTbl` AND `snsSaveChanSubset_orig` — triggers the bug |
