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