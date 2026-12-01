#!/usr/bin/env python3
"""Inventory, download and audit the provisional Kepler population sample."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import astropy
import numpy as np
from astropy.io import fits

from kepler_lightcurve import DEFAULT_QUALITY_BITMASK, validate_fits_product_identity

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data/studies/kepler-population-sample-2026-11-17.json"
EPHEMERIS_OUTPUT = ROOT / "data/raw/kepler-population-ephemerides-2026-12-01.json"
AUDIT_OUTPUT = ROOT / "data/studies/kepler-population-archive-audit-2026-12-01.json"
RAW_ROOT = ROOT / "data/raw/kepler-population-lightcurves"
TAP_ENDPOINT = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
S3_ENDPOINT = "https://stpubdata.s3.amazonaws.com/"
QUARTER_STOP_TIMES = {
    "2009131105131": 0, "2009166043257": 1, "2009259160929": 2,
    "2009350155506": 3, "2010078095331": 4, "2010174085026": 5,
    "2010265121752": 6, "2010355172524": 7, "2011073133259": 8,
    "2011177032512": 9, "2011271113734": 10, "2012004120508": 11,
    "2012088054726": 12, "2012179063303": 13, "2012277125453": 14,
    "2013011073258": 15, "2013098041711": 16, "2013131215648": 17,
}
TAP_FIELDS = (
    "kepoi_name,kepid,koi_disposition,koi_period,koi_period_err1,koi_period_err2,"
    "koi_time0bk,koi_time0bk_err1,koi_time0bk_err2,koi_duration,koi_duration_err1,"
    "koi_duration_err2,koi_depth,koi_model_snr,koi_impact,koi_steff,koi_slogg,koi_srad"
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_population_fits(path: Path) -> dict[str, Any]:
    """Read the original FITS table without dropping flagged or invalid cadences."""
    with fits.open(path, memmap=True) as hdus:
        if len(hdus) < 2 or hdus[1].data is None:
            raise ValueError("FITS product has no cadence table in extension 1")
        primary = hdus[0].header
        table_hdu = hdus[1]
        header = table_hdu.header
        names = set(table_hdu.columns.names or ())
        required = {"TIME", "PDCSAP_FLUX", "PDCSAP_FLUX_ERR", "SAP_QUALITY", "CADENCENO"}
        missing = sorted(required - names)
        if missing:
            raise ValueError(f"FITS cadence table is missing columns: {missing}")

        def metadata_value(key: str) -> Any:
            return primary.get(key, header.get(key))

        metadata = {
            key: metadata_value(key)
            for key in (
                "TELESCOP", "INSTRUME", "OBJECT", "KEPLERID", "QUARTER",
                "CHANNEL", "MODULE", "OUTPUT", "DATA_REL", "CREATOR",
                "PROCVER", "DATE", "TIMESYS", "TIMEUNIT", "BJDREFI", "BJDREFF",
            )
            if metadata_value(key) is not None
        }
        bjd_reference = float(metadata.get("BJDREFI", 0.0)) + float(
            metadata.get("BJDREFF", 0.0)
        )
        if not math.isclose(bjd_reference, 2454833.0, abs_tol=1e-8):
            raise ValueError(f"Expected BKJD reference 2454833.0, received {bjd_reference}")
        if str(metadata.get("TIMESYS", "")).upper() != "TDB":
            raise ValueError(f"Expected TDB timestamps, received {metadata.get('TIMESYS')!r}")
        if str(metadata.get("TIMEUNIT", "")).lower() not in {"d", "day", "days"}:
            raise ValueError(f"Expected day-valued timestamps, received {metadata.get('TIMEUNIT')!r}")

        data = table_hdu.data
        result = {
            "time_bkjd": np.asarray(data["TIME"], dtype=float).copy(),
            "flux": np.asarray(data["PDCSAP_FLUX"], dtype=float).copy(),
            "flux_err": np.asarray(data["PDCSAP_FLUX_ERR"], dtype=float).copy(),
            "quality": np.asarray(data["SAP_QUALITY"], dtype=np.int64).copy(),
            "cadenceno": np.asarray(data["CADENCENO"], dtype=float).copy(),
            "time_format": "bkjd",
            "time_scale": "tdb",
            "metadata": metadata,
            "fits_checksum_status": [
                {"hdu": index, "status": int(hdu.verify_checksum())}
                for index, hdu in enumerate(hdus)
            ],
            "astropy_version": astropy.__version__,
        }
    result["source_sha256"] = _sha256(path)
    result["source_bytes"] = path.stat().st_size
    return result


def fetch_ephemerides(targets: list[dict[str, Any]]) -> dict[str, Any]:
    ids = [row["koi_id"] for row in targets]
    where = ",".join("'" + value.replace("'", "''") + "'" for value in ids)
    query = f"select {TAP_FIELDS} from cumulative where kepoi_name in ({where})"
    url = TAP_ENDPOINT + "?" + urllib.parse.urlencode({"query": query, "format": "json"})
    request = urllib.request.Request(url, headers={"User-Agent": "TransitAtlas/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        rows = json.load(response)
    by_id = {row["kepoi_name"]: row for row in rows}
    if len(rows) != len(ids) or set(by_id) != set(ids):
        missing = sorted(set(ids) - set(by_id))
        duplicates = sorted(k for k in by_id if sum(r["kepoi_name"] == k for r in rows) > 1)
        raise ValueError(f"TAP target mismatch: {len(rows)} rows; missing={missing}; duplicates={duplicates}")
    for target in targets:
        row = by_id[target["koi_id"]]
        if int(row["kepid"]) != int(target["host_id"]):
            raise ValueError(f"{target['koi_id']} KIC mismatch: sample={target['host_id']} TAP={row['kepid']}")
        if row["koi_disposition"] != target["disposition"]:
            raise ValueError(
                f"{target['koi_id']} disposition mismatch: sample={target['disposition']} "
                f"TAP={row['koi_disposition']}"
            )
        for key in ("koi_period", "koi_time0bk", "koi_duration"):
            value = row.get(key)
            if value is None or not math.isfinite(float(value)) or float(value) <= 0:
                if key == "koi_time0bk":
                    raise ValueError(f"{target['koi_id']} has no finite pinned BKJD epoch")
                raise ValueError(f"{target['koi_id']} has invalid {key}")
    ordered = [by_id[koi] for koi in ids]
    return {
        "schema": "transit-atlas.kepler-population-ephemerides",
        "schema_version": 1,
        "archive": "NASA Exoplanet Archive",
        "table": "cumulative",
        "endpoint": TAP_ENDPOINT,
        "query": query,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "time_system": "BKJD = BJD - 2454833.0; TDB",
        "rows": ordered,
    }


def validate_ephemeris_snapshot(
    targets: list[dict[str, Any]], snapshot: dict[str, Any]
) -> None:
    if snapshot.get("schema") != "transit-atlas.kepler-population-ephemerides":
        raise ValueError("Unsupported or missing ephemeris snapshot schema")
    rows = snapshot.get("rows", [])
    by_id = {row.get("kepoi_name"): row for row in rows}
    expected_ids = {target["koi_id"] for target in targets}
    if len(rows) != len(expected_ids) or set(by_id) != expected_ids:
        raise ValueError("Pinned ephemeris snapshot does not contain the exact 36-target sample")
    for target in targets:
        row = by_id[target["koi_id"]]
        if int(row["kepid"]) != int(target["host_id"]):
            raise ValueError(f"{target['koi_id']} KIC mismatch in pinned ephemeris snapshot")
        if row["koi_disposition"] != target["disposition"]:
            raise ValueError(f"{target['koi_id']} disposition mismatch in pinned ephemeris snapshot")
        for key in ("koi_period", "koi_time0bk", "koi_duration"):
            value = row.get(key)
            if value is None or not math.isfinite(float(value)) or float(value) <= 0:
                raise ValueError(f"{target['koi_id']} has invalid pinned {key}")


def list_host_products(target: dict[str, Any]) -> list[dict[str, Any]]:
    host = f"{int(target['host_id']):09d}"
    prefix = f"kepler/public/lightcurves/{host[:4]}/{host}/"
    token: str | None = None
    products: list[dict[str, Any]] = []
    while True:
        params = {"list-type": "2", "prefix": prefix}
        if token:
            params["continuation-token"] = token
        url = S3_ENDPOINT + "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"User-Agent": "TransitAtlas/1.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            root = ET.fromstring(response.read())
        ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
        for item in root.findall("s3:Contents", ns):
            key = item.findtext("s3:Key", namespaces=ns)
            if not key or not key.endswith("_llc.fits"):
                continue
            filename = key.rsplit("/", 1)[-1]
            stop_token = filename.rsplit("-", 1)[-1].removesuffix("_llc.fits")
            products.append({
                "key": key,
                "filename": filename,
                "uri": f"s3://stpubdata/{key}",
                "bytes": int(item.findtext("s3:Size", default="0", namespaces=ns)),
                "etag": (item.findtext("s3:ETag", namespaces=ns) or "").strip('"'),
                "last_modified": item.findtext("s3:LastModified", namespaces=ns),
                "quarter_from_filename": QUARTER_STOP_TIMES.get(stop_token),
            })
        truncated = root.findtext("s3:IsTruncated", default="false", namespaces=ns) == "true"
        token = root.findtext("s3:NextContinuationToken", namespaces=ns)
        if not truncated or not token:
            break
    return sorted(products, key=lambda item: (item["quarter_from_filename"] is None,
                                               item["quarter_from_filename"] or 0,
                                               item["filename"]))


def download_product(product: dict[str, Any], koi_id: str) -> Path:
    destination = RAW_ROOT / koi_id / product["filename"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size == product["bytes"]:
        return destination
    destination.unlink(missing_ok=True)
    request = urllib.request.Request(
        S3_ENDPOINT + product["key"],
        headers={"User-Agent": "TransitAtlas/1.0"},
    )
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
    if destination.stat().st_size != product["bytes"]:
        destination.unlink(missing_ok=True)
        raise IOError(f"Downloaded size mismatch for {product['filename']}")
    return destination


def _float_or_none(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def audit_target(
    target: dict[str, Any],
    ephemeris: dict[str, Any],
    products: list[dict[str, Any]],
    *,
    download: bool,
    quality_bitmask: int = DEFAULT_QUALITY_BITMASK,
) -> dict[str, Any]:
    koi_id = target["koi_id"]
    period = float(ephemeris["koi_period"])
    epoch = float(ephemeris["koi_time0bk"])
    duration_hours = float(ephemeris["koi_duration"])
    half_duration_days = duration_hours / 48.0
    epoch_error = max(
        (abs(v) for v in (_float_or_none(ephemeris, "koi_time0bk_err1"),
                          _float_or_none(ephemeris, "koi_time0bk_err2")) if v is not None),
        default=None,
    )
    period_error = max(
        (abs(v) for v in (_float_or_none(ephemeris, "koi_period_err1"),
                          _float_or_none(ephemeris, "koi_period_err2")) if v is not None),
        default=None,
    )

    product_results: list[dict[str, Any]] = []
    usable_total = 0
    raw_total = 0
    quality_flagged_total = 0
    quality_only_rejected_total = 0
    quality_invalid_overlap_total = 0
    invalid_rejected_total = 0
    oot_cadences = 0
    oot_baseline_hours = 0.0
    gap_count = 0
    failures: list[str] = []

    for product in products:
        record = dict(product)
        if not download:
            product_results.append(record)
            continue
        try:
            path = download_product(product, koi_id)
            etag = str(product.get("etag") or "").lower()
            etag_md5_match = None
            if re.fullmatch(r"[0-9a-f]{32}", etag):
                etag_md5_match = _md5(path) == etag
                if not etag_md5_match:
                    raise ValueError("Downloaded FITS bytes do not match the MAST S3 ETag MD5")
            raw = read_population_fits(path)
            quarter = raw["metadata"].get("QUARTER")
            validate_fits_product_identity(
                raw, host_id=int(target["host_id"]), quarter=int(quarter), data_release=25
            )
            if raw["time_format"] != "bkjd" or raw["time_scale"] != "tdb":
                raise ValueError(
                    f"Expected BKJD/TDB; got {raw['time_format']}/{raw['time_scale']}"
                )
            times = np.asarray(raw["time_bkjd"], dtype=float)
            flux = np.asarray(raw["flux"], dtype=float)
            errors = np.asarray(raw["flux_err"], dtype=float)
            quality = np.asarray(raw["quality"], dtype=np.int64)
            cadence_numbers = np.asarray(raw["cadenceno"], dtype=float)
            if cadence_numbers.size != times.size or not np.all(np.isfinite(cadence_numbers)):
                raise ValueError("Cadence numbers are missing or non-finite")
            if np.unique(cadence_numbers).size != cadence_numbers.size:
                raise ValueError("Duplicate cadence numbers in FITS product")
            finite = np.isfinite(times) & np.isfinite(flux) & np.isfinite(errors) & (errors >= 0)
            quality_good = (quality & quality_bitmask) == 0
            accepted = finite & quality_good
            quality_flagged = int(np.count_nonzero(~quality_good))
            quality_only_rejected = int(np.count_nonzero(finite & ~quality_good))
            quality_invalid_overlap = int(np.count_nonzero(~finite & ~quality_good))
            invalid_rejected = int(np.count_nonzero(~finite))
            selected = np.sort(times[accepted])
            if selected.size < 2:
                raise ValueError("Fewer than two finite, quality-accepted PDCSAP cadences")
            differences = np.diff(selected)
            positive = differences[differences > 0]
            if positive.size == 0:
                raise ValueError("No positive cadence spacing")
            cadence_days = float(np.median(positive))
            gaps = int(np.count_nonzero(differences > 5 * cadence_days))
            product_start = float(np.min(times[np.isfinite(times)]))
            product_end = float(np.max(times[np.isfinite(times)]))
            n_start = math.ceil((product_start - epoch) / period)
            n_end = math.floor((product_end - epoch) / period)
            product_events = []
            for cycle in range(n_start, n_end + 1):
                centre = epoch + cycle * period
                left = int(np.searchsorted(selected, centre - half_duration_days, side="left"))
                right = int(np.searchsorted(selected, centre + half_duration_days, side="right"))
                count = right - left
                coverage = min(1.0, count * cadence_days / (duration_hours / 24.0))
                if count >= 2 and coverage >= 0.5:
                    product_events.append({
                        "cycle": cycle,
                        "centre_bkjd": centre,
                        "usable_in_transit_cadences": count,
                        "estimated_duration_coverage": coverage,
                    })
            oot_count = int(np.count_nonzero(
                np.min(np.abs(selected[:, None] - np.asarray(
                    [epoch + cycle * period for cycle in range(n_start, n_end + 1)]
                )[None, :]), axis=1) > half_duration_days
            )) if n_end >= n_start else int(selected.size)
            raw_total += int(times.size)
            usable_total += int(np.count_nonzero(accepted))
            quality_flagged_total += quality_flagged
            quality_only_rejected_total += quality_only_rejected
            quality_invalid_overlap_total += quality_invalid_overlap
            invalid_rejected_total += invalid_rejected
            oot_cadences += oot_count
            oot_baseline_hours += oot_count * cadence_days * 24.0
            gap_count += gaps
            record.update({
                "downloaded": True,
                "local_path": str(path.relative_to(ROOT)),
                "sha256": raw["source_sha256"],
                "s3_etag_md5_match": etag_md5_match,
                "bytes": raw["source_bytes"],
                "quarter": int(quarter),
                "pipeline_version": raw["metadata"].get("PROCVER"),
                "data_release": int(raw["metadata"]["DATA_REL"]),
                "time_format": raw["time_format"],
                "time_scale": raw["time_scale"],
                "raw_cadences": int(times.size),
                "quality_accepted_finite_cadences": int(np.count_nonzero(accepted)),
                "quality_flagged_cadences": quality_flagged,
                "quality_only_rejected_cadences": quality_only_rejected,
                "quality_invalid_overlap_cadences": quality_invalid_overlap,
                "invalid_rejected_cadences": invalid_rejected,
                "quality_or_invalid_rejected_cadences": int(times.size - np.count_nonzero(accepted)),
                "fits_checksum_status": raw["fits_checksum_status"],
                "astropy_version": raw["astropy_version"],
                "unique_cadence_numbers": int(np.unique(cadence_numbers).size),
                "first_cadence_number": int(np.min(cadence_numbers)),
                "last_cadence_number": int(np.max(cadence_numbers)),
                "time_start_bkjd": product_start,
                "time_end_bkjd": product_end,
                "cadence_days_median": cadence_days,
                "gap_count_over_five_cadences": gaps,
                "observed_events": product_events,
            })
            product_results.append(record)
        except Exception as error:  # retain failures in the audit ledger
            record.update({"downloaded": False, "validation_error": f"{type(error).__name__}: {error}"})
            product_results.append(record)
            failures.append(f"{product['filename']}: {type(error).__name__}: {error}")

    observed_events = sorted(
        {event["cycle"] for product in product_results for event in product.get("observed_events", [])}
    )
    max_epoch_uncertainty = None
    if epoch_error is not None and period_error is not None and observed_events:
        max_epoch_uncertainty = max(
            math.sqrt(epoch_error ** 2 + (cycle * period_error) ** 2)
            for cycle in observed_events
        )
    ephemeris_uncertainty_pass = (
        max_epoch_uncertainty is not None and max_epoch_uncertainty <= half_duration_days
    )
    product_validation_pass = bool(product_results) and not failures and all(
        product.get("downloaded") for product in product_results
    )
    event_pass = len(observed_events) >= 3
    baseline_minimum_hours = 5.0 * duration_hours
    baseline_pass = oot_baseline_hours >= baseline_minimum_hours
    passed = product_validation_pass and event_pass and baseline_pass and ephemeris_uncertainty_pass
    return {
        "koi_id": koi_id,
        "host_id": int(target["host_id"]),
        "disposition": target["disposition"],
        "snr_stratum": target["snr_stratum"],
        "ephemeris": {
            "period_days": period,
            "epoch_bkjd": epoch,
            "duration_hours": duration_hours,
            "period_uncertainty_days_max_abs": period_error,
            "epoch_uncertainty_days_max_abs": epoch_error,
            "max_propagated_epoch_uncertainty_days": max_epoch_uncertainty,
            "half_duration_days": half_duration_days,
            "uncertainty_pass": ephemeris_uncertainty_pass,
        },
        "product_count": len(products),
        "available_quarters_from_filename": sorted(
            p["quarter_from_filename"] for p in products if p["quarter_from_filename"] is not None
        ),
        "validated_quarters": sorted(
            p["quarter"] for p in product_results if p.get("downloaded") and "quarter" in p
        ),
        "raw_cadences": raw_total,
        "quality_accepted_finite_cadences": usable_total,
        "quality_flagged_cadences": quality_flagged_total,
        "quality_only_rejected_cadences": quality_only_rejected_total,
        "quality_invalid_overlap_cadences": quality_invalid_overlap_total,
        "invalid_rejected_cadences": invalid_rejected_total,
        "quality_or_invalid_rejected_cadences": raw_total - usable_total,
        "observed_transit_event_count": len(observed_events),
        "observed_transit_cycles": observed_events,
        "out_of_transit_cadences": oot_cadences,
        "estimated_out_of_transit_baseline_hours": oot_baseline_hours,
        "minimum_out_of_transit_baseline_hours": baseline_minimum_hours,
        "gap_count_over_five_cadences": gap_count,
        "product_validation_pass": product_validation_pass,
        "event_count_pass": event_pass,
        "baseline_pass": baseline_pass,
        "ephemeris_uncertainty_pass": ephemeris_uncertainty_pass,
        "eligible": passed,
        "validation_failures": failures,
        "products": product_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download and inspect every pinned DR25 long-cadence FITS product")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--refresh-ephemerides", action="store_true", help="Re-query and replace the pinned NASA ephemeris snapshot")
    parser.add_argument("--refresh-inventory", action="store_true", help="Re-query the live MAST S3 product inventory")
    args = parser.parse_args()
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    targets = sample["targets"]

    if EPHEMERIS_OUTPUT.exists() and not args.refresh_ephemerides:
        ephemerides = json.loads(EPHEMERIS_OUTPUT.read_text(encoding="utf-8"))
        validate_ephemeris_snapshot(targets, ephemerides)
        print(f"Using pinned ephemerides: {EPHEMERIS_OUTPUT.relative_to(ROOT)}")
    else:
        ephemerides = fetch_ephemerides(targets)
        validate_ephemeris_snapshot(targets, ephemerides)
        EPHEMERIS_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        EPHEMERIS_OUTPUT.write_text(json.dumps(ephemerides, indent=2) + "\n", encoding="utf-8")
        print(f"Saved ephemeris snapshot: {EPHEMERIS_OUTPUT.relative_to(ROOT)}")
    ephemeris_by_id = {row["kepoi_name"]: row for row in ephemerides["rows"]}

    inventories: dict[str, list[dict[str, Any]]] = {}
    inventory_source = "live MAST S3 inventory"
    inventory_retrieved_at = datetime.now(timezone.utc).isoformat()
    inventory_snapshot_source_audit_created_at = None
    if AUDIT_OUTPUT.exists() and not args.refresh_inventory:
        previous = json.loads(AUDIT_OUTPUT.read_text(encoding="utf-8"))
        previous_targets = {row.get("koi_id"): row for row in previous.get("targets", [])}
        if (
            previous.get("schema") == "transit-atlas.kepler-population-archive-audit"
            and set(previous_targets) == {target["koi_id"] for target in targets}
        ):
            required_product_fields = ("key", "filename", "uri", "bytes", "etag", "last_modified", "quarter_from_filename")
            for target in targets:
                previous_row = previous_targets[target["koi_id"]]
                products = previous_row.get("products", [])
                if len(products) != previous_row.get("product_count"):
                    raise ValueError(f"Pinned MAST inventory is incomplete for {target['koi_id']}")
                inventories[target["koi_id"]] = [
                    {key: product.get(key) for key in required_product_fields}
                    for product in products
                ]
            inventory_source = "pinned inventory from the previous audit report"
            inventory_retrieved_at = previous.get("inventory_retrieved_at_utc")
            inventory_snapshot_source_audit_created_at = previous.get("created_at_utc")
            print("Using the pinned MAST inventory from the existing audit report.")
    if not inventories:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(list_host_products, target): target for target in targets}
            for future in concurrent.futures.as_completed(futures):
                target = futures[future]
                inventories[target["koi_id"]] = future.result()

    total_products = sum(len(rows) for rows in inventories.values())
    total_bytes = sum(p["bytes"] for rows in inventories.values() for p in rows)
    print(f"MAST inventory: {total_products} long-cadence FITS products; {total_bytes / 1024**2:.1f} MiB")
    if not args.download:
        print("Inventory only. Re-run with --download to preserve and validate the original FITS products.")
        return 0

    results = []
    for target in targets:
        print(f"Auditing {target['koi_id']} ({len(inventories[target['koi_id']])} products)...", flush=True)
        results.append(audit_target(
            target, ephemeris_by_id[target["koi_id"]], inventories[target["koi_id"]], download=True
        ))
    eligible = sum(row["eligible"] for row in results)
    eligible_by_disposition = {
        disposition: sum(
            row["eligible"] for row in results if row["disposition"] == disposition
        )
        for disposition in ("CONFIRMED", "FALSE POSITIVE", "CANDIDATE")
    }
    sample_gate_pass = eligible >= 30 and all(
        count >= 8 for count in eligible_by_disposition.values()
    )
    output = {
        "schema": "transit-atlas.kepler-population-archive-audit",
        "schema_version": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "sample_manifest": str(SAMPLE.relative_to(ROOT)),
        "ephemeris_snapshot": str(EPHEMERIS_OUTPUT.relative_to(ROOT)),
        "ephemeris_snapshot_sha256": _sha256(EPHEMERIS_OUTPUT),
        "archive_inventory": "MAST public AWS S3 mirror; Kepler long-cadence *_llc.fits products",
        "inventory_source": inventory_source,
        "inventory_retrieved_at_utc": inventory_retrieved_at,
        "inventory_snapshot_source_audit_created_at_utc": inventory_snapshot_source_audit_created_at,
        "ephemeris_retrieved_at_utc": ephemerides["retrieved_at_utc"],
        "data_release_required": 25,
        "flux_column": "PDCSAP_FLUX",
        "quality_bitmask": DEFAULT_QUALITY_BITMASK,
        "quality_rule": "(SAP_QUALITY & 1130799) == 0, with finite TIME/PDCSAP_FLUX/PDCSAP_FLUX_ERR",
        "eligibility_criteria": {
            "minimum_observed_events": 3,
            "minimum_out_of_transit_baseline": "5 transit durations",
            "maximum_propagated_ephemeris_uncertainty": "half transit duration",
            "all_listed_products_must_validate": True,
        },
        "inventory_product_count": total_products,
        "inventory_bytes": total_bytes,
        "eligible_target_count": eligible,
        "eligible_by_disposition": eligible_by_disposition,
        "target_count": len(results),
        "minimum_total_targets_for_sample_lock": 30,
        "minimum_targets_per_disposition_for_sample_lock": 8,
        "sample_lock_decision": (
            "eligible_for_lock_pending_manual_review"
            if sample_gate_pass else "pause_and_revise_design"
        ),
        "targets": results,
    }
    AUDIT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_OUTPUT.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"Audit complete: {eligible}/{len(results)} targets pass. Report: {AUDIT_OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
