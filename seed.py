import random
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from db import get_connection, init_db

ROLES = ("owner", "driver", "mechanic")
TASKS = ("Oil change", "Brake check", "Tire rotation", "Registration renewal")


def seed(conn):
    """Fill an empty database with demo data. Return False if data already exists."""
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return False

    random.seed(7)
    password_hash = generate_password_hash("demo1234")
    for role in ROLES:
        for number in range(1, 21):
            conn.execute(
                "INSERT INTO users (username, password_hash, role, full_name) VALUES (?, ?, ?, ?)",
                (f"{role}{number:02d}", password_hash, role, f"{role.title()} {number}"),
            )

    owners = [row["id"] for row in conn.execute("SELECT id FROM users WHERE role = 'owner'")]
    for number in range(20):
        kind = "jeepney" if number % 2 == 0 else "van"
        cursor = conn.execute(
            "INSERT INTO vehicles (plate, vehicle_type, owner_id) VALUES (?, ?, ?)",
            (f"FLT{number + 1:03d}", kind, owners[number]),
        )
        vehicle_id = cursor.lastrowid

        odometer = random.randint(5000, 40000)
        day = date(2026, 10, 1)
        for _ in range(5):
            odometer += random.randint(250, 450)
            liters = round(random.uniform(20, 40), 1)
            cost = round(liters * random.uniform(55, 65), 2)
            conn.execute(
                "INSERT INTO fuel_logs (vehicle_id, log_date, odometer_km, liters, cost) VALUES (?, ?, ?, ?, ?)",
                (vehicle_id, day.isoformat(), odometer, liters, cost),
            )
            day += timedelta(days=random.randint(3, 7))

        due_km = odometer + random.randint(-200, 2000)
        due_date = date(2026, 12, 5) + timedelta(days=random.randint(-5, 30))
        conn.execute(
            "INSERT INTO maintenance_tasks (vehicle_id, name, due_km, due_date) VALUES (?, ?, ?, ?)",
            (vehicle_id, TASKS[number % 4], due_km, due_date.isoformat()),
        )

    conn.commit()
    return True


if __name__ == "__main__":
    connection = get_connection()
    init_db(connection)
    print("Seeded demo data." if seed(connection) else "Database already has data.")