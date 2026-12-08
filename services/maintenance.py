from datetime import date

from models.maintenance import MaintenanceTask
from services.vehicles import ODOMETER_SQL, scope_sql


def check_task(task, current_km, today, km_warning=500, days_warning=7):
    """Return 'ok', 'due soon' or 'overdue'. Overdue wins if either rule is overdue."""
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


def list_tasks(conn, user=None, today=None, vehicle_id=None):
    """Maintenance tasks and paperwork reminders with their current status.

    With a user, only tasks for vehicles that user may see are returned."""
    today = today or date.today()
    where, params = "1 = 1", []
    if user is not None:
        where, params = scope_sql(user)
    if vehicle_id is not None:
        where += " AND m.vehicle_id = ?"
        params = [*params, vehicle_id]
    rows = conn.execute(
        f"SELECT m.id, m.vehicle_id, v.plate, m.name, m.kind, m.due_km, m.due_date, m.done, "
        f"{ODOMETER_SQL} AS current_km "
        f"FROM maintenance_tasks m JOIN vehicles v ON v.id = m.vehicle_id "
        f"WHERE {where} ORDER BY m.id", params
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
