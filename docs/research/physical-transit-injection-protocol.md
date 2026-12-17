# Physical transit injection protocol amendment

**Status: frozen protocol; no 36-target injection outcomes generated.** This amendment precedes implementation and outcome generation. It is a controlled pipeline-validation protocol, not a model of the full astrophysical population.

## Transit model and numerical configuration

Use `batman-package==2.5.2` (Python import `batman`) with quadratic limb darkening and package supersampling. Batman 2.5.2 requires `max_err >= 1e-3`; pin `max_err=1e-3`. Pin `setuptools==80.9.0` for the `distutils` compatibility module required on Python 3.12+. Freeze `supersample_factor=2047` and use the actual cadence exposure (FITS `TIMEDEL`; otherwise 0.0204336 days, recorded as fallback). Evaluate at observed BKJD/TDB timestamps.

Numerical acceptance requires synthetic noiseless convergence within 0.1% of depth and duration. The original factors 15 and 31 fail for grazing/high-impact cases (up to 2.4% depth difference in the tested 400-ppm, `a/R*=12`, `b=1` case). The amended factor 2047 passes against 1023 in six synthetic cases covering 100–2000 ppm, central/high-impact/grazing geometry and 29.4-minute exposure: maximum depth difference 0.0307%; duration difference 0.0% at the protocol's 1%-depth crossing resolution. This high computational cost is accepted for controlled generation; any optimization requires equivalent convergence evidence before use.

## Geometry correction (amendment)

The initial amendment incorrectly combined catalogue duration with an independent `a/R*` grid and also recorded duration without deriving it from the model. Batman's geometry determines first-to-fourth-contact duration. For a circular orbit, define `k=Rp/R*`, `cos(i)=b/(a/R*)`, and `s=sin(pi*T14/P)`. Then

`T14 = (P/pi) asin(sqrt((1+k)^2-b^2) / sqrt((a/R*)^2-b^2))`.

The initial orbital grid takes precedence for controlled geometry. Catalogue duration is retained as source metadata and is not claimed to be reproduced. Every model duration is derived from the stated geometry and reported alongside the catalogued duration. Exclude combinations where `b >= 1+k`, `b >= a/R*`, or the arcsine argument is outside `(0,1]`. This avoids inventing stellar density to force agreement with measured duration. The amendment is committed before the corrected generator; the original history remains in Git.

## Declared injection grid

Use the pinned catalogue period and depth; catalogue duration remains metadata only. Three depth levels are 0.5, 1.0 and 2.0 times catalogue depth; map each to `Rp/R*=sqrt(depth_fraction)` as an explicitly approximate small-planet conversion, labeled **synthetic**, not measured. Use `a/R*=8, 12, 20` and `b=0, 0.5, 0.9`, plus `b=1.0` when valid. Derive `T14` from the formula above for every configuration and record it in hours. Fixed quadratic limb-darkening coefficients are `u1=0.4, u2=0.2`, explicitly synthetic. Do not infer missing stellar radius, mass, density, limb darkening or eccentricity; assume circular geometry for the controlled grid and record every assumption.

Offsets use the deterministic 48-point phase grid (`phase_fraction = j/48`, j=0…47), retaining at most the first 12 eligible offsets in ascending j. No random numbers are used (seed is null). Inject only into a copy of the quarter's original PDCSAP flux. Preserve cadence identity, quality, error, source arrays and FITS bytes. Process quarter/gap segments independently; never stitch or fill gaps. Skip each event intersecting the real-transit mask or a gap wider than five times median accepted cadence spacing; ledger every skip and reason.

## Outcomes and decision thresholds

Primary outcomes are paired injected-minus-original flux, recovered depth ratio, duration ratio, ingress/egress shape-profile difference, expected-phase localization, and retained usable cadence fraction. Secondary outcomes are uncertainty calibration, no-injection false response, transit significance change and diagnostic classification. Depth and duration recovery are descriptive window/profile measurements, not a transit fit. The per-target result is the unit for summaries; quarters and events are nested.

In synthetic recovery, depth is the maximum paired decrement within the expected event window; duration is the interpolated width at 1% of peak decrement (a sampled first-to-fourth-contact proxy); shape residual is the mean absolute residual over 10–90% of model depth normalized by injected depth. Localization uses the time of maximum paired decrement. These are descriptive, cadence-limited measurements, not a fitting or detection pipeline.

For a configuration to meet the engineering recovery gate, target-median recovered/injected depth must be 0.90–1.10, target-median duration ratio 0.90–1.10, and at least 90% of supported target-event recoveries must localize within one long-cadence exposure of the expected event center. The absolute normalized ingress/egress profile residual must be at most 0.10 of injected depth. These tolerances inherit the prior two-target/multi-quarter study's explicitly engineering-only ±10% depth and shape preservation rules; the added localization tolerance is one sampling interval, set by the instrument cadence. They are pipeline diagnostics, not universal astrophysical cutoffs. Report continuous metrics and clustered uncertainty regardless of gate status. Do not claim a configuration scientifically validated solely from a pass.

Aggregate first within each target, then by disposition and SNR stratum. Report all 36 target counts and use host-cluster bootstrap resampling (10,000 replicates, deterministic seed `TransitAtlas-physical-injection-v1`) for 95% percentile intervals; targets, not events/cadences, are resampled. With 12 hosts per disposition these intervals are descriptive and limited.

## Controls and missing data

Keep inverted-flux events, phase-scrambled event times, transit-free windows, flagged-cadence diagnostics, and discontinuity/gap-boundary diagnostics as separate result classes. Flagged cadences are never part of primary science inputs. No control is merged into a generic false-positive score. Unsupported geometry/quarter/segment and missing cadence exposure or invalid ephemeris are explicit exclusions. No fabricated observed parameters or implicit defaults are permitted. Archive disposition is only a sample stratum, never event-level truth.

## Freeze boundary

The protocol and dependency pin must be committed before generating any injection outcomes from the locked 36-target sample. Unit tests may use synthetic arrays and analytic invariants. Do not run the full population outcome generator as part of this implementation milestone.
