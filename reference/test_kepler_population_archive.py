import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from astropy.io import fits

import audit_kepler_population_archive as audit


class PopulationArchiveAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "sample_llc.fits"
        self.path.write_bytes(b"fixture")
        self.target = {
            "koi_id": "K00001.01",
            "host_id": 123456789,
            "disposition": "CONFIRMED",
            "snr_stratum": "middle",
        }
        self.ephemeris = {
            "koi_period": 2.0,
            "koi_period_err1": 0.00001,
            "koi_period_err2": -0.00001,
            "koi_time0bk": 0.5,
            "koi_time0bk_err1": 0.0001,
            "koi_time0bk_err2": -0.0001,
            "koi_duration": 2.0,
        }
        self.times = np.arange(0.0, 10.0, 1.0 / 48.0)
        self.raw = {
            "time_bkjd": self.times.tolist(),
            "flux": np.ones(self.times.size).tolist(),
            "flux_err": np.full(self.times.size, 0.01).tolist(),
            "quality": np.zeros(self.times.size, dtype=int).tolist(),
            "cadenceno": np.arange(self.times.size, dtype=int).tolist(),
            "time_format": "bkjd",
            "time_scale": "tdb",
            "metadata": {"QUARTER": 1, "DATA_REL": 25, "PROCVER": "fixture"},
            "fits_checksum_status": [{"hdu": 0, "status": 2}],
            "astropy_version": "8.0.2",
            "source_sha256": "fixture-sha256",
            "source_bytes": self.path.stat().st_size,
        }
        self.product = {
            "key": "fixture/sample_llc.fits",
            "filename": "sample_llc.fits",
            "uri": "s3://fixture/sample_llc.fits",
            "bytes": self.path.stat().st_size,
            "etag": "fixture",
            "last_modified": "2026-12-01T00:00:00.000Z",
            "quarter_from_filename": 1,
        }

    def tearDown(self):
        self.temp.cleanup()

    def run_audit(self, raw=None, ephemeris=None):
        with (
            patch.object(audit, "download_product", return_value=self.path),
            patch.object(audit, "read_population_fits", return_value=raw or self.raw),
            patch.object(audit, "validate_fits_product_identity"),
            patch.object(audit, "_sha256", return_value="fixture-sha256"),
            patch.object(audit, "ROOT", Path(self.temp.name)),
        ):
            return audit.audit_target(
                self.target,
                ephemeris or self.ephemeris,
                [self.product],
                download=True,
            )

    def test_pinned_ephemeris_snapshot_rejects_host_mismatch(self):
        snapshot = {
            "schema": "transit-atlas.kepler-population-ephemerides",
            "rows": [{
                "kepoi_name": self.target["koi_id"],
                "kepid": 987654321,
                "koi_disposition": self.target["disposition"],
                "koi_period": 2.0,
                "koi_time0bk": 0.5,
                "koi_duration": 2.0,
            }],
        }
        with self.assertRaisesRegex(ValueError, "KIC mismatch"):
            audit.validate_ephemeris_snapshot([self.target], snapshot)

    def test_raw_fits_reader_preserves_invalid_rows_and_quality_flags(self):
        path = Path(self.temp.name) / "raw-cadences.fits"
        primary = fits.PrimaryHDU()
        primary.header["KEPLERID"] = 123456789
        primary.header["QUARTER"] = 1
        primary.header["DATA_REL"] = 25
        primary.header["PROCVER"] = "fixture"
        columns = [
            fits.Column(name="TIME", format="D", array=[0.0, 0.02, 0.04]),
            fits.Column(name="PDCSAP_FLUX", format="D", array=[1.0, np.nan, 1.0]),
            fits.Column(name="PDCSAP_FLUX_ERR", format="D", array=[0.01, 0.01, 0.01]),
            fits.Column(name="SAP_QUALITY", format="J", array=[0, 1, 0]),
            fits.Column(name="CADENCENO", format="J", array=[100, 101, 102]),
        ]
        table = fits.BinTableHDU.from_columns(columns)
        table.header["TIMESYS"] = "TDB"
        table.header["TIMEUNIT"] = "d"
        table.header["BJDREFI"] = 2454833
        table.header["BJDREFF"] = 0.0
        fits.HDUList([primary, table]).writeto(path)

        raw = audit.read_population_fits(path)
        self.assertEqual(len(raw["time_bkjd"]), 3)
        self.assertTrue(np.isnan(raw["flux"][1]))
        self.assertEqual(list(raw["quality"]), [0, 1, 0])
        self.assertEqual(list(raw["cadenceno"]), [100, 101, 102])
        self.assertEqual(raw["time_format"], "bkjd")
        self.assertEqual(raw["time_scale"], "tdb")

    def test_complete_product_with_five_observed_events_passes(self):
        result = self.run_audit()
        self.assertTrue(result["eligible"])
        self.assertEqual(result["observed_transit_event_count"], 5)
        self.assertEqual(result["validated_quarters"], [1])
        self.assertGreaterEqual(
            result["estimated_out_of_transit_baseline_hours"],
            result["minimum_out_of_transit_baseline_hours"],
        )

    def test_short_observing_window_fails_event_count(self):
        raw = dict(self.raw)
        short_times = np.arange(0.0, 3.0, 1.0 / 48.0)
        raw.update({
            "time_bkjd": short_times.tolist(),
            "flux": np.ones(short_times.size).tolist(),
            "flux_err": np.full(short_times.size, 0.01).tolist(),
            "quality": np.zeros(short_times.size, dtype=int).tolist(),
            "cadenceno": np.arange(short_times.size, dtype=int).tolist(),
        })
        result = self.run_audit(raw=raw)
        self.assertFalse(result["event_count_pass"])
        self.assertEqual(result["observed_transit_event_count"], 2)
        self.assertFalse(result["eligible"])

    def test_quality_and_invalid_cadences_are_reported_separately(self):
        raw = dict(self.raw)
        raw["quality"] = list(self.raw["quality"])
        raw["flux"] = list(self.raw["flux"])
        raw["quality"][0] = 1
        raw["flux"][1] = float("nan")
        result = self.run_audit(raw=raw)
        self.assertEqual(result["quality_flagged_cadences"], 1)
        self.assertEqual(result["quality_only_rejected_cadences"], 1)
        self.assertEqual(result["invalid_rejected_cadences"], 1)
        self.assertEqual(result["quality_or_invalid_rejected_cadences"], 2)

    def test_duplicate_cadence_identity_fails_product_validation(self):
        raw = dict(self.raw)
        raw["cadenceno"] = list(self.raw["cadenceno"])
        raw["cadenceno"][1] = raw["cadenceno"][0]
        result = self.run_audit(raw=raw)
        self.assertFalse(result["product_validation_pass"])
        self.assertIn("Duplicate cadence numbers", result["validation_failures"][0])

    def test_s3_etag_md5_mismatch_fails_product_validation(self):
        product = dict(self.product)
        product["etag"] = "a" * 32
        with (
            patch.object(audit, "download_product", return_value=self.path),
            patch.object(audit, "_md5", return_value="b" * 32),
            patch.object(audit, "ROOT", Path(self.temp.name)),
        ):
            result = audit.audit_target(
                self.target, self.ephemeris, [product], download=True
            )
        self.assertFalse(result["product_validation_pass"])
        self.assertIn("S3 ETag MD5", result["validation_failures"][0])

    def test_missing_ephemeris_uncertainty_fails_conservative_gate(self):
        ephemeris = dict(self.ephemeris)
        ephemeris["koi_period_err1"] = None
        ephemeris["koi_period_err2"] = None
        result = self.run_audit(ephemeris=ephemeris)
        self.assertFalse(result["ephemeris_uncertainty_pass"])
        self.assertFalse(result["eligible"])


if __name__ == "__main__":
    unittest.main()
