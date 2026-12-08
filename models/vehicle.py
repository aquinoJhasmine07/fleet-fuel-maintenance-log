from models.exceptions import InvalidOdometerError, InvalidFuelEntryError


class FuelLog:
    def __init__(self, date, odometer_km, liters, cost):
        self.date = date
        self.odometer_km = odometer_km
        self.liters = liters
        self.cost = cost


class Vehicle:
    def __init__(self, plate, odometer_km=0):
        self.plate = plate                  # public
        self._odometer_km = odometer_km     # protected
        self.__fuel_logs = []               # private

    @property
    def odometer_km(self):
        return self._odometer_km

    @property
    def fuel_logs(self):
        return list(self.__fuel_logs)

    def add_fuel_log(self, log):
        if log.liters <= 0 or log.cost <= 0:
            raise InvalidFuelEntryError("Liters and cost must be positive.")

        if log.odometer_km < 0:
            raise InvalidOdometerError("Odometer cannot be negative.")

        if log.odometer_km < self._odometer_km:
            raise InvalidOdometerError("Odometer cannot be lower than the current reading.")

        if log.odometer_km == self._odometer_km and self.__fuel_logs:
            raise InvalidOdometerError("Odometer must be higher than the last reading.")

        self.__fuel_logs.append(log)
        self._odometer_km = log.odometer_km

    def service_interval_km(self):
        return 5000


class Jeepney(Vehicle):
    def service_interval_km(self):      # polymorphism: overrides the base method
        return 4000


class DeliveryVan(Vehicle):
    def service_interval_km(self):
        return 6000
