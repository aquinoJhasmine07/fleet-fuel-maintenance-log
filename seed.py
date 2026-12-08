import random
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from db import get_connection, init_db

TASKS = ("Oil change", "Brake check", "Tire rotation", "Registration renewal")
STATIONS = ("Petron Rosales", "Shell Urdaneta", "Caltex Alaminos")
OWNERS = 5               # each owner runs a fleet of 4 vehicles
VEHICLES_PER_OWNER = 4


def seed(conn):
    """Fill an empty database with demo data. Return False if data already exists.

    Demo fleets: owner01..owner05 each own 4 vehicles, have 4 drivers (one per vehicle)
    and 1 mechanic. Every account's password is demo1234."""
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return False

    random.seed(7)
    password_hash = generate_password_hash("demo1234")

    def add_user(role, number, owner_id=None):
        return conn.execute(
            "INSERT INTO users (username, password_hash, role, full_name, owner_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (f"{role}{number:02d}", password_hash, role, f"{role.title()} {number}", owner_id),
        ).lastrowid

    owners = [add_user("owner", number) for number in range(1, OWNERS + 1)]
    mechanics = {owner_id: add_user("mechanic", number, owner_id)
                 for number, owner_id in enumerate(owners, start=1)}

    for number in range(20):
        owner_id = owners[number // VEHICLES_PER_OWNER]
        driver_id = add_user("driver", number + 1, owner_id)
        kind = "jeepney" if number % 2 == 0 else "van"
        vehicle_id = conn.execute(
            "INSERT INTO vehicles (plate, vehicle_type, owner_id, driver_id) VALUES (?, ?, ?, ?)",
            (f"FLT{number + 1:03d}", kind, owner_id, driver_id),
        ).lastrowid

        odometer = random.randint(5000, 40000)
        day = date(2026, 10, 1)
        readings = []
        for _ in range(5):
            odometer += random.randint(250, 450)
            readings.append((day, odometer))
            liters = round(random.uniform(20, 40), 1)
            cost = round(liters * random.uniform(55, 65), 2)
            conn.execute(
                "INSERT INTO fuel_logs (vehicle_id, log_date, odometer_km, liters, cost, station, user_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (vehicle_id, day.isoformat(), odometer, liters, cost,
                 random.choice(STATIONS), driver_id),
            )
            day += timedelta(days=random.randint(3, 7))

        service_day, service_km = readings[2]
        conn.execute(
            "INSERT INTO services (vehicle_id, log_date, odometer_km, description, cost, place, user_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (vehicle_id, service_day.isoformat(), service_km, "Oil change",
             random.choice((1500, 1800, 2200)), "Mang Tonyo Auto", mechanics[owner_id]),
        )
        income_category = "Fares" if kind == "jeepney" else "Deliveries"
        conn.executemany(
            "INSERT INTO entries (vehicle_id, log_date, entry_type, category, amount) VALUES (?, ?, ?, ?, ?)",
            [(vehicle_id, "2026-10-31", "income", income_category, random.randint(25000, 40000)),
             (vehicle_id, "2026-10-20", "expense", "Parking & tolls", random.randint(400, 900))],
        )

        name = TASKS[number % 4]
        due_km = odometer + random.randint(-200, 2000)
        due_date = date(2026, 12, 5) + timedelta(days=random.randint(-5, 30))
        conn.execute(
            "INSERT INTO maintenance_tasks (vehicle_id, name, due_km, due_date, kind) VALUES (?, ?, ?, ?, ?)",
            (vehicle_id, name, due_km, due_date.isoformat(),
             "paperwork" if name == "Registration renewal" else "maintenance"),
        )

    conn.commit()
    return True


if __name__ == "__main__":
    connection = get_connection()
    init_db(connection)
    print("Seeded demo data." if seed(connection) else "Database already has data.")
