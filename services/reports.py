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