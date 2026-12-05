class FleetError(Exception):
    """Base class for all fleet log errors."""


class InvalidOdometerError(FleetError):
    """Odometer reading is not higher than the previous one."""


class InvalidFuelEntryError(FleetError):
    """Liters or cost is zero or negative."""

class InvalidTaskError(FleetError):
    """A maintenance task needs a due mileage or a due date."""

class DataSourceError(FleetError):
    """The input file or API could not be read."""