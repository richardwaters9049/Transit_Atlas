"""Deterministic physical transit injections on copied Kepler cadences.

This module generates controlled model signals only. It never reads or writes
FITS files and never modifies its input arrays.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import math
from typing import Any, Sequence

import batman
import numpy as np

MODEL_VERSION = importlib.metadata.version("batman-package")
SUPERSAMPLE_FACTOR = 15
MAX_ERR = 1e-8
MODEL_NAME = "batman-package:quadratic-limb-darkening"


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
    if not (0 <= u1 <= 1 and 0 <= u1 + u2 <= 1 and -1 <= u1 - u2 <= 1):
        raise ValueError("quadratic limb-darkening coefficients are outside physical bounds")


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
    if supersample_factor < 1 or max_err <= 0:
        raise ValueError("supersampling factor and model precision must be positive")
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
                     koi_id: str, kic_id: int, quarter: int,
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
    model_flux = generate_transit_model(
        time, period_days=period_days, epoch_bkjd=epoch_bkjd,
        duration_hours=duration_hours, rp_rs=rp_rs, a_rs=a_rs,
        impact_parameter=impact_parameter, u1=u1, u2=u2,
        exp_time_days=exp_time_days, supersample_factor=supersample_factor)
    injected = observed.copy() * model_flux
    config = {"model": MODEL_NAME, "model_version": MODEL_VERSION,
              "supersample_factor": supersample_factor, "max_err": MAX_ERR,
              "period_days": period_days, "epoch_bkjd": epoch_bkjd,
              "duration_hours": duration_hours, "rp_rs": rp_rs,
              "a_rs": a_rs, "impact_parameter": impact_parameter,
              "limb_darkening": {"law": "quadratic", "u1": u1, "u2": u2},
              "exp_time_days": exp_time_days, "time_system": "BKJD/TDB",
              "seed": None, "phase_offset_fraction": 0.0,
              "parameter_provenance": "synthetic controlled grid; not target measurement"}
    identity = f"{source_sha256}:{koi_id}:{quarter}:" + repr(sorted(config.items()))
    return {"injection_id": hashlib.sha256(identity.encode()).hexdigest(),
            "koi_id": koi_id, "kic_id": int(kic_id), "quarter": int(quarter),
            "source_sha256": source_sha256, "config": config,
            "model_flux": model_flux, "original_flux": observed.copy(),
            "injected_flux": injected}
