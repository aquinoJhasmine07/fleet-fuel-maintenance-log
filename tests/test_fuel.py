import unittest

from models.exceptions import InvalidOdometerError
from models.vehicle import FuelLog, Jeepney, DeliveryVan
from services.fuel import km_per_liter, cost_per_km


class TestFuel(unittest.TestCase):
    def setUp(self):
        self.a = FuelLog("2026-12-01", 1000, 30, 1800)
        self.b = FuelLog("2026-12-05", 1300, 25, 1500)

    def test_km_per_liter(self):
        self.assertEqual(km_per_liter(self.a, self.b), 12.0)

    def test_cost_per_km(self):
        self.assertEqual(cost_per_km(self.a, self.b), 5.0)

    def test_lower_odometer_raises(self):
        with self.assertRaises(InvalidOdometerError):
            km_per_liter(self.b, self.a)

    def test_polymorphic_service_interval(self):
        self.assertEqual(Jeepney("ABC123").service_interval_km(), 4000)
        self.assertEqual(DeliveryVan("XYZ789").service_interval_km(), 6000)


if __name__ == "__main__":
    unittest.main()