import unittest

import numpy as np

from physical_transit_injection import (
    aggregate_host_bootstrap,
    control_series,
    deterministic_phase_ledger,
    parameter_grid,
    paired_recovery,
    generate_transit_model,
    inject_into_flux,
    duration_from_geometry_hours,
    exposure_convergence_case,
    scaled_semimajor_axis_for_duration,
    validate_injection_records,
    validate_parameters,
)


class PhysicalInjectionTests(unittest.TestCase):
    def setUp(self):
        duration = duration_from_geometry_hours(period_days=5.0, rp_rs=0.05,
                                                a_rs=12.0, impact_parameter=0.4)
        self.params = dict(period_days=5.0, epoch_bkjd=100.0, duration_hours=duration,
                           rp_rs=0.05, a_rs=12.0, impact_parameter=0.4,
                           u1=0.4, u2=0.2, exp_time_days=0.0204336)

    def test_rejects_impossible_geometry_and_limb_darkening(self):
        with self.assertRaisesRegex(ValueError, "impact parameter"):
            validate_parameters(**(self.params | {"impact_parameter": 1.1}))
        with self.assertRaisesRegex(ValueError, "limb-darkening"):
            validate_parameters(**(self.params | {"u1": 1.2, "u2": 0.2}))

    def test_duration_geometry_round_trip_and_conflicts_rejected(self):
        a_rs = scaled_semimajor_axis_for_duration(period_days=5, duration_hours=3,
                                                  rp_rs=.05, impact_parameter=.4)
        duration = duration_from_geometry_hours(period_days=5, rp_rs=.05,
                                                a_rs=a_rs, impact_parameter=.4)
        self.assertAlmostEqual(duration, 3.0, places=10)
        with self.assertRaisesRegex(ValueError, "conflicts with geometry"):
            generate_transit_model(np.array([100.]), **(self.params | {"duration_hours": 3.0}))

    def test_exposure_integration_and_repeatability(self):
        time = np.linspace(99.9, 100.1, 1001)
        a = generate_transit_model(time, **self.params)
        b = generate_transit_model(time.copy(), **self.params)
        np.testing.assert_array_equal(a, b)
        instantaneous = generate_transit_model(time, **self.params, supersample_factor=1)
        self.assertLess(a.min(), 1.0)
        self.assertFalse(np.array_equal(a, instantaneous))

    def test_convergence_grid_meets_protocol_tolerance(self):
        cases = [(100, 8, 0, .0204336), (100, 12, .5, .0204336),
                 (100, 20, .9, .0204336), (400, 12, 1.0, .0204336),
                 (400, 20, .9, .01), (2000, 8, .5, .04)]
        for depth_ppm, a_rs, impact, exposure in cases:
            with self.subTest(depth=depth_ppm, a_rs=a_rs, impact=impact, exposure=exposure):
                result = exposure_convergence_case(period_days=5, rp_rs=(depth_ppm / 1e6) ** .5,
                    a_rs=a_rs, impact_parameter=impact, exp_time_days=exposure)
                self.assertLessEqual(result["depth_relative_difference"], .001)
                self.assertLessEqual(result["duration_relative_difference"], .001)

    def test_paired_output_is_deterministic_and_does_not_mutate_inputs(self):
        time = np.linspace(99.9, 100.1, 301)
        flux = np.ones_like(time)
        before_time, before_flux = time.copy(), flux.copy()
        args = self.params | dict(source_sha256="a" * 64, koi_id="K00001.01",
                                  kic_id=123, quarter=4, source_product="pinned-test.fits",
                                  exposure_source="synthetic test exposure")
        first = inject_into_flux(time, flux, **args)
        second = inject_into_flux(time, flux, **args)
        np.testing.assert_array_equal(time, before_time)
        np.testing.assert_array_equal(flux, before_flux)
        np.testing.assert_array_equal(first["injected_flux"], second["injected_flux"])
        self.assertEqual(first["injection_id"], second["injection_id"])
        self.assertTrue(np.all(first["injected_flux"] <= first["original_flux"]))
        validate_injection_records([first])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_injection_records([first, first])

    def test_control_categories_remain_separate_and_flagged_data_diagnostic_only(self):
        time = np.arange(100.)
        flux = np.ones(100)
        model = np.ones(100)
        model[45:55] = .99
        usable = np.ones(100, dtype=bool)
        flagged = np.zeros(100, dtype=bool)
        flagged[4:7] = True
        flagged_control = control_series("quality_flag_diagnostic", time, flux,
            model, usable, diagnostic_mask=flagged)
        self.assertTrue(flagged_control["diagnostic_only"])
        np.testing.assert_array_equal(flagged_control["usable_mask"], flagged)
        with self.assertRaisesRegex(ValueError, "explicit diagnostic mask"):
            control_series("gap_boundary_diagnostic", time, flux, model, usable)
        kinds = [control_series(k, time, flux, model, usable, phase_fraction=.25)["category"]
                 for k in ("no_injection", "inverted_flux", "phase_scrambled", "transit_free_window")]
        self.assertEqual(len(set(kinds)), 4)

    def test_grid_is_complete_ordered_unique_and_provenanced(self):
        rows, skipped = parameter_grid(period_days=5, catalogue_depth_ppm=100,
                                       koi_id="K00001.01", kic_id=123)
        self.assertGreater(len(rows), 0)
        self.assertEqual(len({(r["depth_multiplier"], r["a_rs"], r["impact_parameter"]) for r in rows}), len(rows))
        self.assertEqual(rows, sorted(rows, key=lambda r: (r["depth_multiplier"], r["a_rs"], r["impact_parameter"])))
        self.assertTrue(all(r["duration_hours"] > 0 and r["rp_rs_provenance"].startswith("synthetic") for r in rows))
        self.assertEqual(skipped, [])
        with self.assertRaisesRegex(ValueError, "required"):
            parameter_grid(period_days=None, catalogue_depth_ppm=100, koi_id="K1", kic_id=1)

    def test_phase_ledger_is_deterministic_and_limits_eligible_offsets(self):
        time = np.arange(0, 20, .02)
        masks = np.zeros(len(time), dtype=bool)
        accepted = np.ones(len(time), dtype=bool)
        first = deterministic_phase_ledger(time, period_days=4, reference_epoch_bkjd=1,
            duration_hours=2, real_transit_mask=masks, accepted_mask=accepted)
        self.assertEqual(first, deterministic_phase_ledger(time, period_days=4,
            reference_epoch_bkjd=1, duration_hours=2, real_transit_mask=masks,
            accepted_mask=accepted))
        self.assertLessEqual(sum(r["status"] == "accepted" for r in first), 12)
        self.assertEqual(len(first), 48)

    def test_synthetic_paired_recovery_and_host_cluster_bootstrap(self):
        time = np.linspace(99.8, 100.2, 401)
        model = generate_transit_model(time, **self.params)
        original = np.ones_like(time)
        injected = original * model
        usable = np.ones(len(time), dtype=bool)
        result = paired_recovery(time, original, injected, model, usable,
            epoch_bkjd=100, expected_duration_hours=self.params["duration_hours"],
            exposure_days=self.params["exp_time_days"])
        self.assertAlmostEqual(result["depth_ratio"], 1.0, places=10)
        self.assertTrue(result["recovery_gate"])
        rows = [{"kic_id": i, "value": float(i)} for i in range(4)]
        boot = aggregate_host_bootstrap(rows, "value", replicates=100)
        self.assertEqual(boot, aggregate_host_bootstrap(rows, "value", replicates=100))
        self.assertEqual(boot["hosts"], 4)


if __name__ == "__main__":
    unittest.main()
