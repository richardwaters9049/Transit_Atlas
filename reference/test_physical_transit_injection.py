import unittest

import numpy as np

from physical_transit_injection import (
    generate_transit_model,
    inject_into_flux,
    validate_parameters,
)


class PhysicalInjectionTests(unittest.TestCase):
    def setUp(self):
        self.params = dict(period_days=5.0, epoch_bkjd=100.0, duration_hours=3.0,
                           rp_rs=0.05, a_rs=12.0, impact_parameter=0.4,
                           u1=0.4, u2=0.2, exp_time_days=0.0204336)

    def test_rejects_impossible_geometry_and_limb_darkening(self):
        with self.assertRaisesRegex(ValueError, "impact parameter"):
            validate_parameters(**(self.params | {"impact_parameter": 1.1}))
        with self.assertRaisesRegex(ValueError, "limb-darkening"):
            validate_parameters(**(self.params | {"u1": 1.2, "u2": 0.2}))

    def test_exposure_integration_and_repeatability(self):
        time = np.linspace(99.9, 100.1, 1001)
        a = generate_transit_model(time, **self.params)
        b = generate_transit_model(time.copy(), **self.params)
        np.testing.assert_array_equal(a, b)
        instantaneous = generate_transit_model(time, **self.params, supersample_factor=1)
        self.assertLess(a.min(), 1.0)
        self.assertFalse(np.array_equal(a, instantaneous))

    def test_paired_output_is_deterministic_and_does_not_mutate_inputs(self):
        time = np.linspace(99.9, 100.1, 301)
        flux = np.ones_like(time)
        before_time, before_flux = time.copy(), flux.copy()
        args = self.params | dict(source_sha256="a" * 64, koi_id="K00001.01",
                                  kic_id=123, quarter=4)
        first = inject_into_flux(time, flux, **args)
        second = inject_into_flux(time, flux, **args)
        np.testing.assert_array_equal(time, before_time)
        np.testing.assert_array_equal(flux, before_flux)
        np.testing.assert_array_equal(first["injected_flux"], second["injected_flux"])
        self.assertEqual(first["injection_id"], second["injection_id"])
        self.assertTrue(np.all(first["injected_flux"] <= first["original_flux"]))


if __name__ == "__main__":
    unittest.main()
