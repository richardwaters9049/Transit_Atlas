# MAST archive eligibility audit

**Status: complete. All 36 provisional targets pass the predeclared archive eligibility gate. The balanced sample is locked without replacements.**

## Scope and provenance

- The sample frame was selected from the pinned 14 November 2026 NASA Exoplanet Archive cumulative snapshot. It contains 36 KOIs on 36 distinct KIC hosts: 12 confirmed, 12 false positives and 12 candidates, with four targets in each within-disposition model-SNR tertile.
- The signal ephemerides and quoted uncertainties were retrieved for all 36 KOIs from the NASA Exoplanet Archive TAP cumulative table on 1 December 2026 and saved in data/raw/kepler-population-ephemerides-2026-12-01.json.
- MAST public AWS inventory located 565 DR25 long-cadence FITS products (244,235,520 bytes; 232.92 MiB). Original FITS bytes are retained under data/raw/kepler-population-lightcurves/<KOI>/.
- Every downloaded file matches its MAST S3 ETag MD5 (565/565) and has a recorded local SHA-256, byte count, source URI, product filename, quarter and pipeline version.
- All products contain the expected host ID, quarter, DR25 release, BKJD time reference and TDB time scale. The original FITS cadence table was read directly with Astropy so invalid and quality-flagged rows are not silently dropped.

Machine-readable evidence: data/studies/kepler-population-archive-audit-2026-12-01.json.

## Eligibility method

- Required FITS columns: TIME, PDCSAP_FLUX, PDCSAP_FLUX_ERR, SAP_QUALITY and CADENCENO. Cadence numbers must be finite and unique within each product.
- Primary science cadences require finite time, PDCSAP flux and non-negative finite flux uncertainty, and pass the existing quality rule (SAP_QUALITY & 1130799) == 0.
- A predicted transit event counts as observed when at least two accepted cadences fall within half the catalogue duration and their cadence coverage represents at least 50% of that duration. This is an archive-coverage screen, not a transit detection or shape-recovery result.
- Out-of-transit baseline is estimated from accepted cadences outside predicted transit windows, multiplied by the median cadence spacing for each product. The gate requires at least five transit durations in aggregate.
- Propagated timing uncertainty is sqrt(sigma_epoch^2 + (cycle * sigma_period)^2), using the larger absolute quoted asymmetric uncertainty for each parameter. The maximum across observed events must not exceed half the transit duration.
- Quarter gap structure is recorded using gaps greater than five times the median accepted cadence spacing. Each quarter is assessed independently; no stitching or detrending is introduced.

## Results

- Eligible: 36/36, with 12 confirmed, 12 false positives and 12 candidates.
- Products: 565 downloaded and validated; zero product failures.
- Cadences: 2,273,185 original cadence rows across the sample.
- Quality flags: 141,442 rows carry a flag covered by the declared bitmask. All of these also have at least one invalid time/flux/uncertainty value; no additional finite cadence is excluded solely by the bitmask.
- Invalid rows: 149,304 rows have a non-finite time/flux/uncertainty or invalid uncertainty. 2,123,881 rows remain usable after both checks.
- Observed events: minimum 3 (K08033.01); every target meets the three-event requirement.
- Out-of-transit baseline: minimum 4,148.8 hours (K06038.01), above its target-specific five-duration minimum.
- Ephemeris precision: the closest target to the limit is K05627.01 at 90.4% of half-duration (69.48 minutes versus 76.86 minutes). It passes, but should be treated as a boundary case in later plots.

| KOI | Disposition | SNR band | Quarters | Events | OOT baseline (h) | Max timing uncertainty / half-duration (min) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| K00117.04 | Confirmed | low | 15 | 136 | 25,007.5 | 22.85 / 131.31 |
| K02195.03 | Confirmed | low | 17 | 193 | 30,831.9 | 19.29 / 147.57 |
| K02289.02 | Confirmed | low | 15 | 54 | 25,366.3 | 13.95 / 156.21 |
| K02936.01 | Confirmed | low | 14 | 160 | 24,853.0 | 15.43 / 98.10 |
| K00784.02 | Confirmed | middle | 17 | 130 | 31,598.9 | 3.51 / 41.07 |
| K01432.01 | Confirmed | middle | 17 | 197 | 30,960.8 | 7.92 / 124.44 |
| K01581.01 | Confirmed | middle | 17 | 44 | 31,163.4 | 23.99 / 417.06 |
| K01602.01 | Confirmed | middle | 17 | 135 | 30,980.9 | 18.40 / 177.24 |
| K00351.02 | Confirmed | high | 14 | 6 | 25,187.2 | 2.40 / 359.77 |
| K00409.01 | Confirmed | high | 17 | 98 | 31,340.4 | 3.26 / 134.58 |
| K01576.02 | Confirmed | high | 17 | 102 | 31,470.9 | 4.71 / 91.20 |
| K01822.01 | Confirmed | high | 18 | 9 | 31,929.4 | 7.20 / 260.39 |
| K04767.01 | False Positive | low | 11 | 716 | 19,643.7 | 12.24 / 40.08 |
| K05627.01 | False Positive | low | 17 | 6 | 31,762.6 | 69.48 / 76.86 |
| K07658.01 | False Positive | low | 17 | 380 | 30,020.2 | 56.80 / 140.37 |
| K08114.01 | False Positive | low | 18 | 4 | 31,989.7 | 35.48 / 135.60 |
| K02233.01 | False Positive | middle | 17 | 736 | 28,095.9 | 5.40 / 151.95 |
| K02823.01 | False Positive | middle | 14 | 1217 | 19,314.7 | 9.94 / 190.56 |
| K02891.01 | False Positive | middle | 17 | 649 | 30,940.7 | 7.19 / 38.31 |
| K07025.01 | False Positive | middle | 17 | 266 | 19,185.2 | 84.66 / 1460.70 |
| K03491.01 | False Positive | high | 17 | 16 | 31,588.1 | 4.70 / 357.57 |
| K04279.01 | False Positive | high | 8 | 595 | 13,805.9 | 2.28 / 50.36 |
| K06038.01 | False Positive | high | 2 | 10 | 4,148.8 | 2.52 / 258.37 |
| K06879.01 | False Positive | high | 17 | 408 | 30,716.6 | 0.94 / 79.07 |
| K05638.01 | Candidate | low | 17 | 6 | 31,632.2 | 163.90 / 716.10 |
| K07673.01 | Candidate | low | 18 | 16 | 31,941.2 | 81.64 / 126.00 |
| K08033.01 | Candidate | low | 17 | 3 | 31,758.7 | 65.46 / 167.70 |
| K08055.01 | Candidate | low | 17 | 303 | 31,143.8 | 22.54 / 63.21 |
| K02756.02 | Candidate | middle | 17 | 265 | 30,921.6 | 35.80 / 97.23 |
| K04999.01 | Candidate | middle | 17 | 20 | 31,641.5 | 68.60 / 205.62 |
| K05816.01 | Candidate | middle | 18 | 17 | 31,942.1 | 37.30 / 114.18 |
| K06672.01 | Candidate | middle | 13 | 444 | 24,156.2 | 10.50 / 30.30 |
| K00935.04 | Candidate | high | 17 | 144 | 31,232.0 | 8.27 / 116.08 |
| K02900.01 | Candidate | high | 12 | 18 | 21,100.6 | 20.44 / 160.38 |
| K03339.01 | Candidate | high | 17 | 60 | 31,560.1 | 11.19 / 108.06 |
| K04575.01 | Candidate | high | 18 | 7 | 31,906.8 | 54.23 / 432.00 |

## FITS checksum-card observation

Astropy reports the primary-HDU CHECKSUM as valid for all 565 products, but reports the CHECKSUM cards in cadence-table HDU 1 and auxiliary HDU 2 as invalid for all 565. The same pattern is present in the previously pinned Q4 products. This is recorded rather than silently ignored. It is not treated as evidence of transfer corruption because every downloaded file matches the MAST S3 ETag MD5 and has a pinned SHA-256. The checksum-card status remains in the machine-readable audit for independent review.

## Decision and safeguards

- All 36 targets meet the predeclared gate; no same-stratum replacements were needed. The locked manifest is data/studies/kepler-population-sample-locked-2026-12-01.json.
- The sample remains balanced at 12/12/12 and 36 unique hosts. Archive dispositions are stratification labels, not event-level astrophysical ground truth.
- This audit establishes product identity, archive coverage, cadence integrity and ephemeris precision. It does not establish that every event is astrophysical, assess transit morphology, or validate a detrending method.
- Unflattened PDCSAP remains the application baseline. The next phase is to freeze the physical transit model, parameter grid and numerical outcome thresholds before generating any injection outcomes. Then implement paired no-injection/injection series, inverted and phase-scrambled controls, and separate instrumental quality-event diagnostics.

## Reproduction

From the repository root, run:

```bash
.venv/bin/python reference/audit_kepler_population_archive.py --download --workers 6
.venv/bin/python -m unittest discover -s reference -p 'test_kepler_population_archive.py' -v
```

The audit reuses the pinned ephemeris and MAST inventory snapshots by default. Use --refresh-ephemerides and/or --refresh-inventory only when intentionally creating a new archive snapshot. Existing FITS downloads are reused when their byte counts match, then checked against the S3 ETag MD5 and pinned by SHA-256.

Audit report SHA-256: 8f937886dcaca19fb040105f9793ec0e9d3fe3dae5c711753d7b9d88e759a4b4
Ephemeris snapshot SHA-256: 651067d5d5383c2f65805b71b3a8c32228976a237b3f019fd19b3a3cc9bef527
