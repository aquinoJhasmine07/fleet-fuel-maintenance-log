from models.exceptions import InvalidOdometerError, InvalidFuelEntryError


def km_per_liter(previous, current):
    distance = current.odometer_km - previous.odometer_km

    if distance <= 0:
        raise InvalidOdometerError("Distance must be positive.")

    if current.liters <= 0:
        raise InvalidFuelEntryError("Liters must be positive.")

    return distance / current.liters


def cost_per_km(previous, current):
    distance = current.odometer_km - previous.odometer_km

    if distance <= 0:
        raise InvalidOdometerError("Distance must be positive.")

    if current.cost <= 0:
        raise InvalidFuelEntryError("Fuel cost must be positive.")

    return current.cost / distance
