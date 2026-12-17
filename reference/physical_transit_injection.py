"""Deterministic physical transit injections on copied Kepler cadences.

This module generates controlled model signals only. It never reads or writes
FITS files and never modifies its input arrays.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import math
import sys
from typing import Any, Sequence

# batman 2.5.2 imports distutils at runtime; Python 3.12+ removed it. Use the
# maintained setuptools compatibility copy rather than changing the model code.
try:
    import distutils.ccompiler  # type: ignore[import-not-found]
except ModuleNotFoundError:
    try:
        from setuptools._distutils import ccompiler as _ccompiler
    except ImportError as error:
        raise RuntimeError("batman-package 2.5.2 needs setuptools distutils compatibility") from error
    sys.modules["distutils"] = sys.modules["setuptools._distutils"]
    sys.modules["distutils.ccompiler"] = _ccompiler

import batman
import numpy as np

MODEL_VERSION = importlib.metadata.version("batman-package")
SUPERSAMPLE_FACTOR = 2047
MAX_ERR = 1e-3
MODEL_NAME = "batman-package:quadratic-limb-darkening"
PHASE_GRID_SIZE = 48
PHASE_GRID_LIMIT = 12
DEPTH_MULTIPLIERS = (0.5, 1.0, 2.0)
A_RS_GRID = (8.0, 12.0, 20.0)
IMPACT_GRID = (0.0, 0.5, 0.9, 1.0)


def _finite(name: str, value: float) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return value


def validate_parameters(*, period_days: float, epoch_bkjd: float,
                        duration_hours: float, rp_rs: float, a_rs: float,
                        impact_parameter: float, u1: float, u2: float,
                        exp_time_days: float) -> None:
    period_days = _finite("period_days", period_days)
    epoch_bkjd = _finite("epoch_bkjd", epoch_bkjd)
    duration_hours = _finite("duration_hours", duration_hours)
    rp_rs = _finite("rp_rs", rp_rs)
    a_rs = _finite("a_rs", a_rs)
    impact_parameter = _finite("impact_parameter", impact_parameter)
    u1, u2 = _finite("u1", u1), _finite("u2", u2)
    exp_time_days = _finite("exp_time_days", exp_time_days)
    if period_days <= 0 or duration_hours <= 0 or rp_rs <= 0 or a_rs <= 0 or exp_time_days <= 0:
        raise ValueError("period, duration, radius ratio, a/R* and exposure must be positive")
    if duration_hours >= period_days * 24:
        raise ValueError("duration must be shorter than period")
    if impact_parameter < 0 or impact_parameter >= 1 + rp_rs:
        raise ValueError("impact parameter is outside transit geometry")
    if impact_parameter >= a_rs:
        raise ValueError("impact parameter must be smaller than a/R*")
    if not (0 <= u1 <= 1 and 0 <= u1 + u2 <= 1 and u1 + 2 * u2 >= 0):
        raise ValueError("quadratic limb-darkening coefficients are outside physical bounds")


def duration_from_geometry_hours(*, period_days: float, rp_rs: float,
                                 a_rs: float, impact_parameter: float) -> float:
    """Circular-orbit first-to-fourth contact duration from Batman geometry."""
    period_days = _finite("period_days", period_days)
    rp_rs = _finite("rp_rs", rp_rs)
    a_rs = _finite("a_rs", a_rs)
    b = _finite("impact_parameter", impact_parameter)
    if period_days <= 0 or rp_rs <= 0 or a_rs <= 0 or b < 0 or b >= min(a_rs, 1 + rp_rs):
        raise ValueError("geometry does not produce a transit")
    sine = math.sqrt(((1 + rp_rs) ** 2 - b ** 2) / (a_rs ** 2 - b ** 2))
    if not math.isfinite(sine) or not 0 < sine <= 1:
        raise ValueError("geometry produces an invalid transit duration")
    return period_days * 24 / math.pi * math.asin(sine)


def scaled_semimajor_axis_for_duration(*, period_days: float, duration_hours: float,
                                       rp_rs: float, impact_parameter: float) -> float:
    """Solve circular geometry for a/R* at a requested first-to-fourth duration."""
    period_days = _finite("period_days", period_days)
    duration_hours = _finite("duration_hours", duration_hours)
    rp_rs = _finite("rp_rs", rp_rs)
    b = _finite("impact_parameter", impact_parameter)
    if period_days <= 0 or duration_hours <= 0 or duration_hours >= period_days * 24:
        raise ValueError("requested duration must be positive and shorter than period")
    chord2 = (1 + rp_rs) ** 2 - b ** 2
    if rp_rs <= 0 or chord2 <= 0:
        raise ValueError("requested geometry has no transit chord")
    sine = math.sin(math.pi * duration_hours / (24 * period_days))
    a2 = b * b + chord2 / (sine * sine)
    if not math.isfinite(a2) or a2 <= b * b:
        raise ValueError("requested duration cannot be represented by a physical a/R*")
    return math.sqrt(a2)


def parameter_grid(*, period_days: float | None, catalogue_depth_ppm: float | None,
                   koi_id: str, kic_id: int) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Create the frozen synthetic geometry grid; missing catalogue inputs fail closed."""
    if period_days is None or catalogue_depth_ppm is None:
        raise ValueError("catalogue period and depth are required; no defaults are inferred")
    period = _finite("period_days", period_days)
    depth = _finite("catalogue_depth_ppm", catalogue_depth_ppm)
    if period <= 0 or depth <= 0 or not koi_id or int(kic_id) <= 0:
        raise ValueError("invalid KOI/KIC identity or non-positive period/depth")
    valid, skipped = [], []
    for multiplier in DEPTH_MULTIPLIERS:
        depth_fraction = depth * multiplier / 1_000_000
        if not 0 < depth_fraction < 1:
            skipped.append({"reason": "depth fraction is outside (0, 1)", "detail": str(multiplier)})
            continue
        radius = math.sqrt(depth_fraction)
        for a_rs in A_RS_GRID:
            for impact in IMPACT_GRID:
                try:
                    duration = duration_from_geometry_hours(period_days=period, rp_rs=radius,
                                                            a_rs=a_rs, impact_parameter=impact)
                except ValueError as error:
                    skipped.append({"reason": str(error), "detail": f"multiplier={multiplier},a_rs={a_rs},b={impact}"})
                    continue
                valid.append({"koi_id": koi_id, "kic_id": int(kic_id),
                    "catalogue_period_days": period, "catalogue_depth_ppm": depth,
                    "catalogue_depth_provenance": "pinned cumulative catalogue",
                    "depth_multiplier": multiplier, "synthetic_depth_ppm": depth * multiplier,
                    "rp_rs": radius, "rp_rs_provenance": "synthetic small-planet conversion sqrt(depth fraction)",
                    "a_rs": a_rs, "impact_parameter": impact,
                    "u1": 0.4, "u2": 0.2, "limb_darkening_provenance": "synthetic fixed quadratic coefficients",
                    "eccentricity": 0.0, "orbit_provenance": "assumed circular controlled grid",
                    "duration_hours": duration, "duration_definition": "circular first-to-fourth contact derived from model geometry"})
    return valid, skipped


def deterministic_phase_ledger(time_bkjd: Sequence[float], *, period_days: float,
                               reference_epoch_bkjd: float, duration_hours: float,
                               real_transit_mask: Sequence[bool], accepted_mask: Sequence[bool],
                               phase_grid_size: int = PHASE_GRID_SIZE,
                               limit: int = PHASE_GRID_LIMIT) -> list[dict[str, Any]]:
    """Ledger all phase candidates; accepted offsets avoid real masks and cadence gaps."""
    time = np.asarray(time_bkjd, dtype=float)
    real = np.asarray(real_transit_mask, dtype=bool)
    accepted = np.asarray(accepted_mask, dtype=bool)
    if time.ndim != 1 or real.shape != time.shape or accepted.shape != time.shape:
        raise ValueError("times and masks must be equal-length vectors")
    if not np.all(np.isfinite(time)) or period_days <= 0 or duration_hours <= 0:
        raise ValueError("invalid time or ephemeris input")
    diffs = np.diff(time[accepted])
    cadence = float(np.median(diffs[diffs > 0])) if np.any(diffs > 0) else math.nan
    if not math.isfinite(cadence):
        raise ValueError("no positive accepted cadence spacing")
    gaps = np.diff(time) > 5 * cadence
    gap_edges = [(time[i], time[i + 1]) for i in np.flatnonzero(gaps)]
    ledger, kept = [], 0
    half = duration_hours / 48
    for j in range(phase_grid_size):
        fraction = j / phase_grid_size
        epoch = reference_epoch_bkjd + fraction * period_days
        centers = np.arange(math.floor((time.min() - epoch) / period_days),
                             math.ceil((time.max() - epoch) / period_days) + 1)
        events = [epoch + n * period_days for n in centers]
        reason = None
        for event in events:
            lo, hi = event - half / 24, event + half / 24
            if np.any(real & (np.abs(time - event) <= half / 24)):
                reason = "overlaps_real_transit"
                break
            if any(lo < right and hi > left for left, right in gap_edges):
                reason = "crosses_major_gap"
                break
            if not np.any(accepted & (np.abs(time - event) <= half / 24)):
                reason = "no_usable_event_cadence"
                break
        status = "accepted" if reason is None and kept < limit else "skipped"
        if reason is None and kept >= limit:
            reason = "phase_limit_reached"
        if status == "accepted":
            kept += 1
        ledger.append({"grid_index": j, "phase_offset_fraction": fraction,
                       "status": status, "reason": reason, "event_centres_bkjd": events})
    return ledger


def exposure_convergence_case(*, period_days: float, rp_rs: float, a_rs: float,
                              impact_parameter: float, u1: float = .4, u2: float = .2,
                              exp_time_days: float = .0204336) -> dict[str, float]:
    """Compare frozen 15-point exposure integration with 31-point reference."""
    duration = duration_from_geometry_hours(period_days=period_days, rp_rs=rp_rs,
                                            a_rs=a_rs, impact_parameter=impact_parameter)
    epoch = 100.0
    cadence = min(exp_time_days / 5, duration / 24 / 40)
    times = np.arange(epoch - duration / 24, epoch + duration / 24 + cadence / 2, cadence)
    common = dict(period_days=period_days, epoch_bkjd=epoch, duration_hours=duration,
                  rp_rs=rp_rs, a_rs=a_rs, impact_parameter=impact_parameter,
                  u1=u1, u2=u2, exp_time_days=exp_time_days)
    model1023 = generate_transit_model(times, **common, supersample_factor=1023)
    model2047 = generate_transit_model(times, **common, supersample_factor=2047)
    depth1023, depth2047 = float(np.max(1 - model1023)), float(np.max(1 - model2047))
    depth_error = abs(depth1023 - depth2047) / depth2047
    def measured_duration(model: np.ndarray) -> float:
        drop = 1 - model
        inside = np.flatnonzero(drop >= .01 * float(drop.max()))
        if len(inside) < 2:
            raise ValueError("sample grid cannot resolve model duration")
        return float((times[inside[-1]] - times[inside[0]]) * 24)
    duration1023, duration2047 = measured_duration(model1023), measured_duration(model2047)
    return {"depth_relative_difference": depth_error,
            "duration_relative_difference": abs(duration1023 - duration2047) / duration2047,
            "duration_hours": duration}


def generate_transit_model(time_bkjd: Sequence[float], *, period_days: float,
                           epoch_bkjd: float, duration_hours: float, rp_rs: float,
                           a_rs: float, impact_parameter: float, u1: float, u2: float,
                           exp_time_days: float, supersample_factor: int = SUPERSAMPLE_FACTOR,
                           max_err: float = MAX_ERR) -> np.ndarray:
    """Return unit-baseline limb-darkened flux at observed BKJD/TDB cadences."""
    validate_parameters(period_days=period_days, epoch_bkjd=epoch_bkjd,
                        duration_hours=duration_hours, rp_rs=rp_rs, a_rs=a_rs,
                        impact_parameter=impact_parameter, u1=u1, u2=u2,
                        exp_time_days=exp_time_days)
    times = np.asarray(time_bkjd, dtype=np.float64)
    if times.ndim != 1 or not np.all(np.isfinite(times)):
        raise ValueError("BKJD timestamps must be a finite one-dimensional array")
    if isinstance(supersample_factor, bool) or int(supersample_factor) != supersample_factor or supersample_factor < 1:
        raise ValueError("supersample_factor must be a positive integer")
    max_err = _finite("max_err", max_err)
    if max_err < 1e-3:
        raise ValueError("batman-package 2.5.2 requires max_err >= 1e-3")
    derived_duration = duration_from_geometry_hours(period_days=period_days, rp_rs=rp_rs,
                                                    a_rs=a_rs, impact_parameter=impact_parameter)
    if not math.isclose(derived_duration, duration_hours, rel_tol=1e-6, abs_tol=1e-8):
        raise ValueError(f"duration_hours={duration_hours} conflicts with geometry-derived duration {derived_duration:.8f}")
    params = batman.TransitParams()
    params.t0, params.per, params.rp = float(epoch_bkjd), float(period_days), float(rp_rs)
    params.a, params.inc = float(a_rs), math.degrees(math.acos(impact_parameter / a_rs))
    params.ecc, params.w = 0.0, 90.0
    params.u, params.limb_dark = [float(u1), float(u2)], "quadratic"
    model = batman.TransitModel(params, times, supersample_factor=int(supersample_factor),
                                exp_time=float(exp_time_days), max_err=float(max_err))
    flux = np.asarray(model.light_curve(params), dtype=np.float64)
    if flux.shape != times.shape or not np.all(np.isfinite(flux)):
        raise ArithmeticError("transit model returned invalid cadence fluxes")
    return flux


def inject_into_flux(time_bkjd: Sequence[float], observed_flux: Sequence[float], *,
                     period_days: float, epoch_bkjd: float, duration_hours: float,
                     rp_rs: float, a_rs: float, impact_parameter: float, u1: float,
                     u2: float, exp_time_days: float, source_sha256: str,
                     source_product: str, exposure_source: str,
                     koi_id: str, kic_id: int, quarter: int,
                     phase_offset_fraction: float = 0.0,
                     supersample_factor: int = SUPERSAMPLE_FACTOR) -> dict[str, Any]:
    """Multiply the observed series by the transit model on an analysis copy."""
    time = np.asarray(time_bkjd, dtype=np.float64)
    observed = np.asarray(observed_flux, dtype=np.float64)
    if time.ndim != 1 or observed.shape != time.shape:
        raise ValueError("time and observed flux must be equal-length one-dimensional arrays")
    if not np.all(np.isfinite(time)) or not np.all(np.isfinite(observed)):
        raise ValueError("input timestamps and flux must be finite")
    if len(source_sha256) != 64 or any(c not in "0123456789abcdef" for c in source_sha256.lower()):
        raise ValueError("source_sha256 must be a hexadecimal SHA-256")
    if not source_product or not exposure_source:
        raise ValueError("source product identity and exposure-time provenance are required")
    phase_offset_fraction = _finite("phase_offset_fraction", phase_offset_fraction)
    if not 0 <= phase_offset_fraction < 1:
        raise ValueError("phase_offset_fraction must be in [0, 1)")
    injection_epoch = epoch_bkjd + phase_offset_fraction * period_days
    model_flux = generate_transit_model(
        time, period_days=period_days, epoch_bkjd=injection_epoch,
        duration_hours=duration_hours, rp_rs=rp_rs, a_rs=a_rs,
        impact_parameter=impact_parameter, u1=u1, u2=u2,
        exp_time_days=exp_time_days, supersample_factor=supersample_factor)
    injected = observed.copy() * model_flux
    config = {"model": MODEL_NAME, "model_version": MODEL_VERSION,
              "supersample_factor": supersample_factor, "max_err": MAX_ERR,
              "period_days": period_days, "reference_epoch_bkjd": epoch_bkjd,
              "injection_epoch_bkjd": injection_epoch,
              "duration_hours": duration_hours, "rp_rs": rp_rs,
              "a_rs": a_rs, "impact_parameter": impact_parameter,
              "limb_darkening": {"law": "quadratic", "u1": u1, "u2": u2},
              "exp_time_days": exp_time_days, "exposure_source": exposure_source,
              "source_product": source_product, "time_system": "BKJD/TDB",
              "seed": None, "phase_offset_fraction": phase_offset_fraction,
              "parameter_provenance": "synthetic controlled grid; not target measurement"}
    identity = f"{source_sha256}:{koi_id}:{quarter}:" + repr(sorted(config.items()))
    return {"injection_id": hashlib.sha256(identity.encode()).hexdigest(),
            "koi_id": koi_id, "kic_id": int(kic_id), "quarter": int(quarter),
            "source_sha256": source_sha256, "config": config,
            "model_flux": model_flux, "original_flux": observed.copy(),
            "injected_flux": injected}


def control_series(kind: str, time_bkjd: Sequence[float], observed_flux: Sequence[float],
                   injection_model_flux: Sequence[float], usable_mask: Sequence[bool], *,
                   phase_fraction: float = 0.0,
                   diagnostic_mask: Sequence[bool] | None = None) -> dict[str, Any]:
    """Return one separately labeled control; flagged cadences stay diagnostic-only."""
    allowed = {"no_injection", "inverted_flux", "phase_scrambled", "transit_free_window",
               "quality_flag_diagnostic", "gap_boundary_diagnostic"}
    if kind not in allowed:
        raise ValueError(f"unknown control category: {kind}")
    t, flux, model = (np.asarray(x, dtype=float) for x in
                      (time_bkjd, observed_flux, injection_model_flux))
    usable = np.asarray(usable_mask, dtype=bool)
    diagnostic = np.zeros(len(t), dtype=bool) if diagnostic_mask is None else np.asarray(diagnostic_mask, dtype=bool)
    if any(x.ndim != 1 or x.shape != t.shape for x in (flux, model, usable)):
        raise ValueError("control arrays must have equal one-dimensional shapes")
    if diagnostic.shape != t.shape:
        raise ValueError("diagnostic mask must match cadence shape")
    if not all(np.all(np.isfinite(x)) for x in (t, flux, model)):
        raise ValueError("control inputs must be finite")
    if not 0 <= phase_fraction < 1:
        raise ValueError("phase_fraction must be in [0, 1)")
    delta = flux * (model - 1)
    output = flux.copy()
    mask = usable.copy()
    if kind == "inverted_flux":
        output = flux - delta
    elif kind == "phase_scrambled":
        shift = int(round(phase_fraction * len(t)))
        output = flux * (1 + np.roll(model - 1, shift))
    elif kind in {"quality_flag_diagnostic", "gap_boundary_diagnostic"}:
        if not np.any(diagnostic):
            raise ValueError(f"{kind} requires an explicit diagnostic mask")
        mask = diagnostic.copy()
    elif kind == "transit_free_window":
        output = flux.copy()
    return {"category": kind, "flux": output, "usable_mask": mask,
            "diagnostic_only": kind in {"quality_flag_diagnostic", "gap_boundary_diagnostic"},
            "phase_fraction": phase_fraction if kind == "phase_scrambled" else None}


def paired_recovery(time_bkjd: Sequence[float], original_flux: Sequence[float],
                    injected_flux: Sequence[float], expected_model_flux: Sequence[float],
                    usable_mask: Sequence[bool], *, epoch_bkjd: float,
                    expected_duration_hours: float, exposure_days: float) -> dict[str, Any]:
    """Descriptive paired recovery of the injected-minus-original signal."""
    time, original, injected, expected = map(lambda x: np.asarray(x, dtype=float),
                                              (time_bkjd, original_flux, injected_flux, expected_model_flux))
    usable = np.asarray(usable_mask, dtype=bool)
    if any(x.ndim != 1 or x.shape != time.shape for x in (original, injected, expected, usable)):
        raise ValueError("paired recovery arrays must have equal one-dimensional shapes")
    if not all(np.all(np.isfinite(x)) for x in (time, original, injected, expected)):
        raise ValueError("paired recovery inputs must be finite")
    if not np.any(usable) or expected_duration_hours <= 0 or exposure_days <= 0:
        raise ValueError("recovery requires usable cadences and positive duration/exposure")
    delta = original - injected
    expected_depth = float(np.max(1 - expected))
    event = usable & (np.abs(time - epoch_bkjd) <= expected_duration_hours / 48)
    outside = usable & ~event
    if not np.any(event) or not np.any(outside):
        raise ValueError("insufficient in-event or out-of-event cadences")
    recovered_depth = float(np.max(delta[event]))
    event_indices = np.flatnonzero(event)
    # Estimate contact duration from 1%-of-depth crossings; a half-depth
    # width would be a different observable and systematically understate T14.
    above = event_indices[delta[event_indices] >= 0.01 * recovered_depth]
    if len(above) >= 2:
        left, right = int(above[0]), int(above[-1])
        threshold = 0.01 * recovered_depth
        if left > 0 and delta[left] != delta[left - 1]:
            left_cross = time[left - 1] + (threshold - delta[left - 1]) * (time[left] - time[left - 1]) / (delta[left] - delta[left - 1])
        else:
            left_cross = time[left]
        if right + 1 < len(time) and delta[right] != delta[right + 1]:
            right_cross = time[right] + (threshold - delta[right]) * (time[right + 1] - time[right]) / (delta[right + 1] - delta[right])
        else:
            right_cross = time[right]
        recovered_duration = float((right_cross - left_cross) * 24)
    else:
        recovered_duration = 0.0
    # Depth-normalized residual in the ingress/egress band (between 10% and 90% model depth).
    model_drop = 1 - expected
    shape = usable & (model_drop >= .1 * expected_depth) & (model_drop <= .9 * expected_depth)
    profile_residual = float(np.mean(np.abs(delta[shape] - model_drop[shape])) / expected_depth) if np.any(shape) else None
    peak_time = float(time[usable][np.argmax(delta[usable])])
    scatter = float(1.4826 * np.median(np.abs(delta[outside] - np.median(delta[outside]))))
    return {"expected_depth_fraction": expected_depth,
            "recovered_depth_fraction": recovered_depth,
            "depth_ratio": recovered_depth / expected_depth if expected_depth else None,
            "expected_duration_hours": expected_duration_hours,
            "recovered_duration_hours": recovered_duration,
            "duration_ratio": recovered_duration / expected_duration_hours,
            "localization_offset_days": abs(peak_time - epoch_bkjd),
            "localized_within_exposure": abs(peak_time - epoch_bkjd) <= exposure_days,
            "ingress_egress_normalized_residual": profile_residual,
            "retained_usable_cadences": int(usable.sum()),
            "retained_fraction": float(usable.mean()),
            "out_of_transit_robust_scatter": scatter,
            "recovery_gate": bool(.9 <= recovered_depth / expected_depth <= 1.1
                 and .9 <= recovered_duration / expected_duration_hours <= 1.1
                 and abs(peak_time - epoch_bkjd) <= exposure_days
                 and profile_residual is not None and profile_residual <= .1)}


def aggregate_host_bootstrap(rows: Sequence[dict[str, Any]], metric: str, *,
                             replicates: int = 10_000,
                             seed: str = "TransitAtlas-physical-injection-v1") -> dict[str, Any]:
    """Host-cluster bootstrap over already target-aggregated records."""
    if replicates < 1:
        raise ValueError("replicates must be positive")
    by_host: dict[str, list[float]] = {}
    for row in rows:
        host = str(row.get("kic_id", ""))
        value = row.get(metric)
        if not host or value is None or not math.isfinite(float(value)):
            continue
        by_host.setdefault(host, []).append(float(value))
    hosts = sorted(by_host)
    if not hosts:
        return {"metric": metric, "hosts": 0, "excluded_rows": len(rows), "mean": None, "ci95": None}
    host_means = np.array([np.mean(by_host[h]) for h in hosts])
    rng_seed = int.from_bytes(hashlib.sha256(seed.encode()).digest()[:8], "big")
    rng = np.random.default_rng(rng_seed)
    draws = rng.integers(0, len(hosts), size=(replicates, len(hosts)))
    means = host_means[draws].mean(axis=1)
    return {"metric": metric, "hosts": len(hosts),
            "excluded_rows": len(rows) - sum(len(v) for v in by_host.values()),
            "mean": float(host_means.mean()),
            "ci95": [float(x) for x in np.quantile(means, [.025, .975])],
            "replicates": replicates, "seed": seed}


def validate_injection_records(rows: Sequence[dict[str, Any]]) -> None:
    """Fail closed on duplicate IDs, missing identities or malformed cadence outputs."""
    seen: set[str] = set()
    for row in rows:
        injection_id = row.get("injection_id")
        if not isinstance(injection_id, str) or len(injection_id) != 64:
            raise ValueError("injection record has invalid identifier")
        if injection_id in seen:
            raise ValueError(f"duplicate injection identifier: {injection_id}")
        seen.add(injection_id)
        if not row.get("koi_id") or int(row.get("kic_id", 0)) <= 0 or int(row.get("quarter", 0)) < 0:
            raise ValueError("injection record is missing signal, host or quarter identity")
        sha = row.get("source_sha256", "")
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in str(sha).lower()):
            raise ValueError("injection record has invalid source SHA-256")
        cfg = row.get("config")
        if not isinstance(cfg, dict) or cfg.get("time_system") != "BKJD/TDB" or cfg.get("model_version") != MODEL_VERSION or not cfg.get("exposure_source") or not cfg.get("source_product"):
            raise ValueError("injection record has incomplete model provenance")
        arrays = [np.asarray(row.get(name), dtype=float) for name in
                  ("model_flux", "original_flux", "injected_flux")]
        if any(a.ndim != 1 or a.shape != arrays[0].shape for a in arrays):
            raise ValueError("injection cadence arrays have inconsistent lengths")
        if not all(np.all(np.isfinite(a)) for a in arrays):
            raise ValueError("injection cadence array contains non-finite values")
