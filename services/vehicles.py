"""Who may see which vehicle, and what a vehicle's current odometer is."""

# Current odometer = the highest reading from the start value, fuel logs or services.
ODOMETER_SQL = (
    "MAX(v.start_odometer_km, "
    "COALESCE((SELECT MAX(odometer_km) FROM fuel_logs WHERE vehicle_id = v.id), 0), "
    "COALESCE((SELECT MAX(odometer_km) FROM services WHERE vehicle_id = v.id), 0))"
)


def placeholders(values):
    return "(" + ",".join("?" for _ in values) + ")"


def scope_sql(user, alias="v"):
    """SQL condition (and parameters) limiting vehicles to the ones this user may see.

    Owners see their own fleet, mechanics see the fleet of the owner who added them,
    and drivers only see the vehicles assigned to them.
    """
    if user["role"] == "driver":
        return f"{alias}.driver_id = ?", [user["id"]]
    owner_id = user["id"] if user["role"] == "owner" else user["owner_id"]
    return f"{alias}.owner_id = ?", [owner_id]


def list_vehicles(conn, user):
    clause, params = scope_sql(user)
    rows = conn.execute(
        f"SELECT v.id, v.plate, v.vehicle_type, v.driver_id, d.full_name AS driver_name, "
        f"{ODOMETER_SQL} AS odometer_km "
        f"FROM vehicles v LEFT JOIN users d ON d.id = v.driver_id "
        f"WHERE {clause} ORDER BY v.plate", params
    ).fetchall()
    return [dict(row) for row in rows]


def find_vehicle(conn, user, vehicle_id):
    """The vehicle if this user may see it, otherwise None (so others' vehicles look missing)."""
    clause, params = scope_sql(user)
    row = conn.execute(
        f"SELECT v.id, v.plate, v.vehicle_type, v.owner_id, v.driver_id, "
        f"{ODOMETER_SQL} AS odometer_km FROM vehicles v WHERE v.id = ? AND {clause}",
        [vehicle_id, *params]
    ).fetchone()
    return dict(row) if row else None


def visible_ids(conn, user):
    clause, params = scope_sql(user)
    return [row["id"] for row in conn.execute(f"SELECT v.id FROM vehicles v WHERE {clause}", params)]
