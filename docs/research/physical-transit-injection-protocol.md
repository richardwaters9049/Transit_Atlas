# Physical transit injection protocol amendment

**Status: frozen protocol; no 36-target injection outcomes generated.** This amendment precedes implementation and outcome generation. It is a controlled pipeline-validation protocol, not a model of the full astrophysical population.

## Transit model and numerical configuration

Use `batman-package==2.5.2` (Python import `batman`) with quadratic limb darkening and the package's supersampling exposure integration. The integration exposure is the actual cadence exposure recorded by the Kepler product (long cadence is approximately 29.4 minutes; use the FITS `TIMEDEL` metadata when present, otherwise 0.0204336 days and record that fallback). Freeze `supersample_factor=15`, `exp_time_days` per product, `max_err=1e-8`, and batman's default analytic quadratic limb-darkening model. The transit model is evaluated at observed BKJD/TDB timestamps. No timestamp shifting or phase randomization changes the declared time system.

The dependency pin must be added to `reference/requirements.txt`; record the resolved version in each output. Numerical acceptance requires synthetic noiseless integration convergence: factors 15 and 31 must differ by at most 0.1% of injected depth and 0.1% of duration at the cadence samples used for recovery. If this criterion fails for any supported geometry, increase and freeze a factor that passes before real-sample outcomes.

## Geometry correction (amendment)

The initial amendment incorrectly combined catalogue duration with an independent `a/R*` grid and also recorded duration without deriving it from the model. Batman's geometry determines first-to-fourth-contact duration. For a circular orbit, define `k=Rp/R*`, `cos(i)=b/(a/R*)`, and `s=sin(pi*T14/P)`. Then

`T14 = (P/pi) asin(sqrt((1+k)^2-b^2) / sqrt((a/R*)^2-b^2))`.

The initial orbital grid takes precedence for controlled geometry. Catalogue duration is retained as source metadata and is not claimed to be reproduced. Every model duration is derived from the stated geometry and reported alongside the catalogued duration. Exclude combinations where `b >= 1+k`, `b >= a/R*`, or the arcsine argument is outside `(0,1]`. This avoids inventing stellar density to force agreement with measured duration. The amendment is committed before the corrected generator; the original history remains in Git.

## Declared injection grid

Use the pinned catalogue period and depth; catalogue duration remains metadata only. Three depth levels are 0.5, 1.0 and 2.0 times catalogue depth; map each to `Rp/R*=sqrt(depth_fraction)` as an explicitly approximate small-planet conversion, labeled **synthetic**, not measured. Use `a/R*=8, 12, 20` and `b=0, 0.5, 0.9`, plus `b=1.0` when valid. Derive `T14` from the formula above for every configuration and record it in hours. Fixed quadratic limb-darkening coefficients are `u1=0.4, u2=0.2`, explicitly synthetic. Do not infer missing stellar radius, mass, density, limb darkening or eccentricity; assume circular geometry for the controlled grid and record every assumption.

Offsets use the existing deterministic 48-point phase grid (`phase_fraction = j/48`, j=0…47), retaining at most the first 12 eligible offsets per configuration in ascending j. No random numbers are used (seed is null). Inject only into a copy of the quarter's original PDCSAP flux. Preserve cadence identity, quality, error, source arrays and FITS bytes. Process quarter/gap segments independently; never stitch or fill gaps. Skip each event that intersects the real ephemeris transit mask or a gap wider than five times the median accepted cadence spacing; ledger every skip and reason.

## Outcomes and decision thresholds

Primary outcomes are paired injected-minus-original flux, recovered depth ratio, duration ratio, ingress/egress shape-profile difference, expected-phase localization, and retained usable cadence fraction. Secondary outcomes are uncertainty calibration, no-injection false response, transit significance change and diagnostic classification. Depth and duration recovery are descriptive window/profile measurements, not a transit fit. The per-target result is the unit for summaries; quarters and events are nested.

For a configuration to meet the engineering recovery gate, target-median recovered/injected depth must be 0.90–1.10, target-median duration ratio 0.90–1.10, and at least 90% of supported target-event recoveries must localize within one long-cadence exposure of the expected event center. The absolute normalized ingress/egress profile residual must be at most 0.10 of injected depth. These tolerances inherit the prior two-target/multi-quarter study's explicitly engineering-only ±10% depth and shape preservation rules; the added localization tolerance is one sampling interval, set by the instrument cadence. They are pipeline diagnostics, not universal astrophysical cutoffs. Report continuous metrics and clustered uncertainty regardless of gate status. Do not claim a configuration scientifically validated solely from a pass.

Aggregate first within each target, then by disposition and SNR stratum. Report all 36 target counts and use host-cluster bootstrap resampling (10,000 replicates, deterministic seed `TransitAtlas-physical-injection-v1`) for 95% percentile intervals; targets, not events/cadences, are resampled. With 12 hosts per disposition these intervals are descriptive and limited.

## Controls and missing data

Keep inverted-flux events, phase-scrambled event times, transit-free windows, flagged-cadence diagnostics, and discontinuity/gap-boundary diagnostics as separate result classes. Flagged cadences are never part of primary science inputs. No control is merged into a generic false-positive score. Unsupported geometry/quarter/segment and missing cadence exposure or invalid ephemeris are explicit exclusions. No fabricated observed parameters or implicit defaults are permitted. Archive disposition is only a sample stratum, never event-level truth.

## Freeze boundary

The protocol and dependency pin must be committed before generating any injection outcomes from the locked 36-target sample. Unit tests may use synthetic arrays and analytic invariants. Do not run the full population outcome generator as part of this implementation milestone.
