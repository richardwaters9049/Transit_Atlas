# Python reference environment and Kepler replay

Transit Atlas reference analyses and FITS replay tests use Python 3.14.5 and the exact direct dependency pins in [`reference/requirements.txt`](../reference/requirements.txt). The complete suite has been verified with this interpreter and those pins. The dependency set includes NumPy, SciPy, scikit-learn, joblib, threadpoolctl, Lightkurve, Astropy and Matplotlib. Lightkurve brings additional transitive packages; use pip's resolver from the pinned requirements file rather than installing individual packages ad hoc.

From the repository root on macOS:

```sh
python3.14 --version
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r reference/requirements.txt
python -m unittest discover -s reference -v
```

If the `python3.14` executable is unavailable, install a Python 3.14 interpreter through the local machine's chosen Python distribution and use its absolute executable path in the first two commands. Do not install these requirements globally. The runtime app consumes generated catalogue/light-curve documents and does not need Python.

## Pinned FITS replay

The offline replay test is `reference/test_kepler_lightcurve_archive.py`. It reads each saved JSON document under `data/generated/lightcurves/`, resolves `source.local_file` relative to the repository root, checks the source SHA-256, re-reads the local FITS product with Lightkurve, and recomputes the phase-folded series from the stored signal-specific ephemeris and processing configuration. It compares cadence counts, normalisation, point values, quality flags, cadence numbers and optional flux errors. It does not download replacement archive data.

The two required source assets are:

| Document | FITS path | SHA-256 |
|---|---|---|
| `K00115.03-q04.json` | `data/raw/kepler-lightcurves/K00115.03-q04.fits` | `ec65ca837736b99719c92ac064c5f1618f0715ac9258921bc18330b9e783fe3a` |
| `K02961.01-q04.json` | `data/raw/kepler-lightcurves/K02961.01-q04.fits` | `a0bf92fa73c90f42e3927e315410fe72dc85a701d26e15a183685a494e9587e5` |

The JSON documents are the replay manifests: they declare product identity, time system, flux column, quality bitmask, normalisation, ephemeris, local source path, source URI and checksum. The FITS bytes are pinned in the repository. Confirm an asset independently with `shasum -a 256 <path>` and compare it to the JSON `source.sha256` value. A missing file or checksum mismatch is a hard failure and must not be repaired by substituting synthetic data or a newer archive download. Archived products and the manifest provenance are described in [Kepler light curves](light-curves.md).

Run only the replay test with:

```sh
python -m unittest discover -s reference -p 'test_kepler_lightcurve_archive.py' -v
```

## Observed verification

On macOS with Python 3.14.5, installing the pinned requirements into `.venv` completed. The replay test passed for both Q4 products (2 tests). The full reference suite passed (61 tests). `lightkurve` emitted an optional `oktopus`/`tpfmodel` warning; the tests use light-curve FITS reading and replay successfully without that optional submodule. Rust and desktop regression results are recorded in the milestone review/branch history, not implied by this environment guide.
