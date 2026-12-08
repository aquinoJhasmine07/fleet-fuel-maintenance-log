def vehicle_summaries(conn):
    """One summary per vehicle: odometer, km per liter, cost per km, fill-ups, total cost."""
    logs_by_vehicle = {}
    for row in conn.execute("SELECT vehicle_id, odometer_km, liters, cost "
                            "FROM fuel_logs ORDER BY vehicle_id, odometer_km"):
        logs_by_vehicle.setdefault(row["vehicle_id"], []).append(row)

    summaries = []
    for vehicle in conn.execute("SELECT id, plate, vehicle_type FROM vehicles ORDER BY plate"):
        logs = logs_by_vehicle.get(vehicle["id"], [])
        km_per_liter = None
        cost_per_km = None
        if len(logs) >= 2:
            # The first fill-up's fuel was burned before the log started, so skip it.
            distance = logs[-1]["odometer_km"] - logs[0]["odometer_km"]
            liters = sum(log["liters"] for log in logs[1:])
            cost = sum(log["cost"] for log in logs[1:])
            if distance > 0 and liters > 0:
                km_per_liter = round(distance / liters, 2)
                cost_per_km = round(cost / distance, 2)
        summaries.append({
            "id": vehicle["id"],
            "plate": vehicle["plate"],
            "vehicle_type": vehicle["vehicle_type"],
            "odometer_km": logs[-1]["odometer_km"] if logs else None,
            "km_per_liter": km_per_liter,
            "cost_per_km": cost_per_km,
            "fill_ups": len(logs),
            "total_cost": round(sum(log["cost"] for log in logs), 2),
        })
    return summaries


def fleet_summary(conn):
    """Numbers for the dashboard cards."""
    vehicles = vehicle_summaries(conn)
    total = conn.execute(
        "SELECT COALESCE(SUM(cost), 0) FROM fuel_logs").fetchone()[0]
    # Fleet km per liter = all distance driven / all liters used (first fill-ups skipped).
    distance = 0.0
    liters = 0.0
    for vehicle in vehicles:
        if vehicle["km_per_liter"] is not None:
            logs = conn.execute(
                "SELECT odometer_km, liters FROM fuel_logs WHERE vehicle_id = ? "
                "ORDER BY odometer_km", (vehicle["id"],)).fetchall()
            distance += logs[-1]["odometer_km"] - logs[0]["odometer_km"]
            liters += sum(log["liters"] for log in logs[1:])
    return {
        "vehicle_count": len(vehicles),
        "total_cost": round(total, 2),
        "fleet_km_per_liter": round(distance / liters, 2) if liters > 0 else None,
        "vehicles": vehicles,
    }

def monthly_totals(conn):
    """Fuel spend per month, oldest first: [{"month": "2026-10", "cost": 1234.5}, ...]."""
    rows = conn.execute(
        "SELECT substr(log_date, 1, 7) AS month, SUM(cost) AS cost "
        "FROM fuel_logs GROUP BY month ORDER BY month"
    ).fetchall()
    return [{"month": row["month"], "cost": round(row["cost"], 2)} for row in rows]


def monthly_chart_png(totals):
    """Draw the monthly expense bar chart and return it as PNG bytes."""
    from io import BytesIO

    from matplotlib.figure import Figure

    figure = Figure(figsize=(7, 3.2), dpi=120)  # Figure, not pyplot: safe on a web server
    axes = figure.subplots()
    if totals:
        axes.bar([t["month"] for t in totals], [t["cost"] for t in totals], color="#1f6f5c")
    else:
        axes.text(0.5, 0.5, "No fuel logs yet", ha="center", va="center",
                  transform=axes.transAxes)
    axes.set_title("Monthly fuel expense")
    axes.set_ylabel("PHP")
    axes.spines[["top", "right"]].set_visible(False)
    figure.tight_layout()
    buffer = BytesIO()
    figure.savefig(buffer, format="png")
    return buffer.getvalue()