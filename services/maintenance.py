from datetime import date

from models.maintenance import MaintenanceTask

def check_task(task, current_km, today, km_warning=500, days_warning=7):
    """Return 'ok', 'due soon' or 'overdue'. Overdue wins if either rule is overdue."""

    if current_km < 0:
        raise ValueError("Current mileage cannot be negative.")

    if km_warning < 0:
        raise ValueError("Mileage warning cannot be negative.")

    if days_warning < 0:
        raise ValueError("Days warning cannot be negative.")

    status = "ok"


    if task.due_km is not None:
        remaining_km = task.due_km - current_km
        if remaining_km <= 0:
            return "overdue"
        elif remaining_km <= km_warning:
            status = "due soon"

    if task.due_date is not None:
        days_left = (task.due_date - today).days
        if days_left < 0:
            return "overdue"
        elif days_left <= days_warning:
            status = "due soon"

    return status

def list_tasks(conn, today=None):
    """Every maintenance task with its current status."""
    today = today or date.today()
    rows = conn.execute(
        "SELECT m.id, m.vehicle_id, v.plate, m.name, m.due_km, m.due_date, m.done, "
        "COALESCE((SELECT MAX(odometer_km) FROM fuel_logs "
        "WHERE vehicle_id = m.vehicle_id), 0) AS current_km "
        "FROM maintenance_tasks m JOIN vehicles v ON v.id = m.vehicle_id "
        "ORDER BY m.id"
    ).fetchall()
    tasks = []
    for row in rows:
        item = dict(row)
        if row["done"]:
            item["status"] = "done"
        else:
            due_date = date.fromisoformat(row["due_date"]) if row["due_date"] else None
            task = MaintenanceTask(row["name"], row["due_km"], due_date)
            item["status"] = check_task(task, row["current_km"], today)
        tasks.append(item)
    return tasks


def attention_alerts(tasks):
    """Keep only overdue and due-soon tasks, overdue first."""
    urgent = [task for task in tasks if task["status"] in ("overdue", "due soon")]
    return sorted(urgent, key=lambda task: task["status"] != "overdue")