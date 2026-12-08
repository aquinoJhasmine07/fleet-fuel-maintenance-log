from services.vehicles import ODOMETER_SQL, placeholders


def _fuel_by_vehicle(conn, vehicle_ids):
    logs = {}
    for row in conn.execute(
            f"SELECT vehicle_id, odometer_km, liters, cost FROM fuel_logs "
            f"WHERE vehicle_id IN {placeholders(vehicle_ids)} ORDER BY vehicle_id, odometer_km",
            vehicle_ids):
        logs.setdefault(row["vehicle_id"], []).append(row)
    return logs


def vehicle_summaries(conn, vehicle_ids):
    """One summary per vehicle: odometer, km per liter, cost per km, fill-ups, total fuel cost."""
    logs_by_vehicle = _fuel_by_vehicle(conn, vehicle_ids)

    summaries = []
    for vehicle in conn.execute(
            f"SELECT v.id, v.plate, v.vehicle_type, v.driver_id, d.full_name AS driver_name, "
            f"{ODOMETER_SQL} AS odometer_km FROM vehicles v "
            f"LEFT JOIN users d ON d.id = v.driver_id "
            f"WHERE v.id IN {placeholders(vehicle_ids)} ORDER BY v.plate", vehicle_ids):
        logs = logs_by_vehicle.get(vehicle["id"], [])
        km_per_liter = None
        cost_per_km = None
        distance = 0.0
        liters = 0.0
        if len(logs) >= 2:
            # The first fill-up's fuel was burned before the log started, so skip it.
            distance = logs[-1]["odometer_km"] - logs[0]["odometer_km"]
            liters = sum(log["liters"] for log in logs[1:])
            cost = sum(log["cost"] for log in logs[1:])
            if distance > 0 and liters > 0:
                km_per_liter = round(distance / liters, 2)
                cost_per_km = round(cost / distance, 2)
            else:
                distance, liters = 0.0, 0.0
        summaries.append({
            "id": vehicle["id"],
            "plate": vehicle["plate"],
            "vehicle_type": vehicle["vehicle_type"],
            "driver_id": vehicle["driver_id"],
            "driver_name": vehicle["driver_name"],
            "odometer_km": vehicle["odometer_km"],
            "km_per_liter": km_per_liter,
            "cost_per_km": cost_per_km,
            "fill_ups": len(logs),
            "total_cost": round(sum(log["cost"] for log in logs), 2),
            "_distance": distance,
            "_liters": liters,
        })
    return summaries


def _sum(conn, sql, vehicle_ids):
    return conn.execute(sql.format(ids=placeholders(vehicle_ids)), vehicle_ids).fetchone()[0]


def fleet_summary(conn, vehicle_ids, include_income=False):
    """Numbers for the dashboard cards. Income and balance are for owners only."""
    vehicles = vehicle_summaries(conn, vehicle_ids)
    fuel = round(sum(v["total_cost"] for v in vehicles), 2)
    service = _sum(conn, "SELECT COALESCE(SUM(cost), 0) FROM services WHERE vehicle_id IN {ids}", vehicle_ids)
    other = _sum(conn, "SELECT COALESCE(SUM(amount), 0) FROM entries "
                       "WHERE entry_type = 'expense' AND vehicle_id IN {ids}", vehicle_ids)
    # Fleet km per liter = all distance driven / all liters used (first fill-ups skipped).
    distance = sum(v["_distance"] for v in vehicles)
    liters = sum(v["_liters"] for v in vehicles)
    data = {
        "vehicle_count": len(vehicles),
        "total_cost": fuel,                       # fuel spend (kept for the dashboard card)
        "service_cost": round(service, 2),
        "other_expenses": round(other, 2),
        "all_expenses": round(fuel + service + other, 2),
        "fleet_km_per_liter": round(distance / liters, 2) if liters > 0 else None,
        "vehicles": [{k: v for k, v in item.items() if not k.startswith("_")} for item in vehicles],
    }
    if include_income:
        income = _sum(conn, "SELECT COALESCE(SUM(amount), 0) FROM entries "
                            "WHERE entry_type = 'income' AND vehicle_id IN {ids}", vehicle_ids)
        data["income"] = round(income, 2)
        data["balance"] = round(income - data["all_expenses"], 2)
    return data


def vehicle_finance(conn, vehicle_id, include_income=False):
    """Everything one vehicle cost: fuel, services and other expenses, plus cost per km.

    Cost per km uses all spending over the distance between the first and last fuel log."""
    fuel = conn.execute("SELECT COALESCE(SUM(cost), 0), MIN(odometer_km), MAX(odometer_km) "
                        "FROM fuel_logs WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
    service = conn.execute("SELECT COALESCE(SUM(cost), 0) FROM services WHERE vehicle_id = ?",
                           (vehicle_id,)).fetchone()[0]
    other = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM entries "
                         "WHERE vehicle_id = ? AND entry_type = 'expense'", (vehicle_id,)).fetchone()[0]
    total = fuel[0] + service + other
    km = (fuel[2] - fuel[1]) if fuel[1] is not None else 0
    data = {
        "fuel_cost": round(fuel[0], 2),
        "service_cost": round(service, 2),
        "other_expenses": round(other, 2),
        "total_cost": round(total, 2),
        "distance_km": km,
        "all_in_cost_per_km": round(total / km, 2) if km > 0 else None,
    }
    if include_income:
        income = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM entries "
                              "WHERE vehicle_id = ? AND entry_type = 'income'", (vehicle_id,)).fetchone()[0]
        data["income"] = round(income, 2)
        data["balance"] = round(income - total, 2)
    return data


def monthly_totals(conn, vehicle_ids, include_income=False):
    """Spending per month, oldest first.

    [{"month": "2026-10", "cost": fuel, "service": ..., "expense": ..., "income": ...}, ...]
    "cost" is the fuel spend. "income" is only filled in for owners."""
    months = {}

    def bucket(month):
        return months.setdefault(month, {"month": month, "cost": 0.0, "service": 0.0,
                                         "expense": 0.0, "income": 0.0})

    ids = placeholders(vehicle_ids)
    for row in conn.execute(f"SELECT substr(log_date, 1, 7) AS month, SUM(cost) AS total "
                            f"FROM fuel_logs WHERE vehicle_id IN {ids} GROUP BY month", vehicle_ids):
        bucket(row["month"])["cost"] += row["total"]
    for row in conn.execute(f"SELECT substr(log_date, 1, 7) AS month, SUM(cost) AS total "
                            f"FROM services WHERE vehicle_id IN {ids} GROUP BY month", vehicle_ids):
        bucket(row["month"])["service"] += row["total"]
    for row in conn.execute(f"SELECT substr(log_date, 1, 7) AS month, entry_type, SUM(amount) AS total "
                            f"FROM entries WHERE vehicle_id IN {ids} GROUP BY month, entry_type", vehicle_ids):
        if row["entry_type"] == "expense":
            bucket(row["month"])["expense"] += row["total"]
        elif include_income:
            bucket(row["month"])["income"] += row["total"]

    result = []
    for month in sorted(months):
        item = {key: (round(value, 2) if key != "month" else value) for key, value in months[month].items()}
        if not include_income:
            del item["income"]
        result.append(item)
    return result


def vehicle_timeline(conn, vehicle_id):
    """Fuel, service, income and expense entries for one vehicle, newest first."""
    items = []
    for row in conn.execute(
            "SELECT f.log_date, f.liters, f.cost, f.station, u.full_name AS logged_by "
            "FROM fuel_logs f LEFT JOIN users u ON u.id = f.user_id WHERE f.vehicle_id = ?", (vehicle_id,)):
        items.append({"date": row["log_date"], "kind": "Fuel", "amount": -row["cost"],
                      "text": f"{row['liters']:.1f} L at {row['station'] or 'station'}",
                      "logged_by": row["logged_by"]})
    for row in conn.execute(
            "SELECT s.log_date, s.description, s.cost, u.full_name AS logged_by "
            "FROM services s LEFT JOIN users u ON u.id = s.user_id WHERE s.vehicle_id = ?", (vehicle_id,)):
        items.append({"date": row["log_date"], "kind": "Service", "amount": -row["cost"],
                      "text": row["description"], "logged_by": row["logged_by"]})
    for row in conn.execute("SELECT log_date, entry_type, category, amount FROM entries WHERE vehicle_id = ?",
                            (vehicle_id,)):
        sign = 1 if row["entry_type"] == "income" else -1
        items.append({"date": row["log_date"], "kind": row["entry_type"].title(),
                      "amount": sign * row["amount"], "text": row["category"], "logged_by": None})
    return sorted(items, key=lambda item: item["date"], reverse=True)


def monthly_chart_png(totals):
    """Draw the monthly expense bar chart (fuel, services, other) and return it as PNG bytes."""
    from io import BytesIO

    from matplotlib.figure import Figure

    figure = Figure(figsize=(7, 3.2), dpi=120)  # Figure, not pyplot: safe on a web server
    axes = figure.subplots()
    if totals:
        months = [t["month"] for t in totals]
        bottoms = [0.0] * len(totals)
        for key, label, color in (("cost", "Fuel", "#1f6f5c"),
                                  ("service", "Service", "#c9822b"),
                                  ("expense", "Other", "#7a8a96")):
            values = [t.get(key, 0) for t in totals]
            axes.bar(months, values, bottom=bottoms, color=color, label=label, width=0.5)
            bottoms = [b + v for b, v in zip(bottoms, values)]
        axes.set_ylim(top=max(bottoms) * 1.3 or 1)      # headroom so the legend never covers a bar
        axes.legend(frameon=False, fontsize=8, ncol=3, loc="upper left")
    else:
        axes.text(0.5, 0.5, "No expenses yet", ha="center", va="center",
                  transform=axes.transAxes)
    axes.set_title("Monthly expenses")
    axes.set_ylabel("PHP")
    axes.spines[["top", "right"]].set_visible(False)
    figure.tight_layout()
    buffer = BytesIO()
    figure.savefig(buffer, format="png")
    return buffer.getvalue()
