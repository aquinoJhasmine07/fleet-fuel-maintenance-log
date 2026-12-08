from models.exceptions import InvalidOdometerError, InvalidFuelEntryError

DROP_RATIO = 0.85   # a fill-up this far below the running average is flagged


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
    return current.cost / distance


def flag_drops(rows):
    """Add a 'dropped' flag to fuel rows (oldest first) whose km_per_liter fell more than
    15% below the average of the earlier fill-ups. Assumes every fill-up is a full tank."""
    seen = []
    for row in rows:
        row["dropped"] = False
        value = row.get("km_per_liter")
        if value is None:
            continue
        if seen and value < DROP_RATIO * (sum(seen) / len(seen)):
            row["dropped"] = True
        seen.append(value)
    return rows


def average_km_per_liter(rows):
    values = [row["km_per_liter"] for row in rows if row.get("km_per_liter")]
    return round(sum(values) / len(values), 2) if values else None
