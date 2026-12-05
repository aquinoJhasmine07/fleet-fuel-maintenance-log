from models.exceptions import InvalidTaskError


class MaintenanceTask:
    def __init__(self, name, due_km=None, due_date=None):
        if due_km is None and due_date is None:
            raise InvalidTaskError("Give a due_km, a due_date, or both.")
        self.name = name
        self.due_km = due_km
        self.due_date = due_date