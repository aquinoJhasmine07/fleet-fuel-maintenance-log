import unittest

from models.exceptions import InvalidOdometerError
from models.vehicle import FuelLog, Vehicle


class TestVehicleValidation(unittest.TestCase):

    def test_negative_odometer(self):
        vehicle = Vehicle("ABC123")
        log = FuelLog("2026-12-08", -100, 25, 1500)

        with self.assertRaises(InvalidOdometerError):
            vehicle.add_fuel_log(log)

    def test_lower_initial_odometer(self):
        vehicle = Vehicle("ABC123", 1000)
        log = FuelLog("2026-12-08", 900, 25, 1500)

        with self.assertRaises(InvalidOdometerError):
            vehicle.add_fuel_log(log)

    def test_duplicate_odometer(self):
        vehicle = Vehicle("ABC123")
        vehicle.add_fuel_log(
            FuelLog("2026-12-07", 1000, 25, 1500)
        )

        with self.assertRaises(InvalidOdometerError):
            vehicle.add_fuel_log(
                FuelLog("2026-12-08", 1000, 25, 1500)
            )

    def test_valid_fuel_log(self):
        vehicle = Vehicle("ABC123", 1000)
        log = FuelLog("2026-12-08", 1500, 25, 1500)

        vehicle.add_fuel_log(log)

        self.assertEqual(vehicle.odometer_km, 1500)
        self.assertEqual(len(vehicle.fuel_logs), 1)

    def test_equal_initial_odometer_allowed(self):
        vehicle = Vehicle("ABC123", 1000)
        log = FuelLog("2026-12-08", 1000, 25, 1500)

        vehicle.add_fuel_log(log)

        self.assertEqual(len(vehicle.fuel_logs), 1)


if __name__ == "__main__":
    unittest.main()
