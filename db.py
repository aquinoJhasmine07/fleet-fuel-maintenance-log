import sqlite3

DB_PATH = "fleet.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('owner', 'driver', 'mechanic')),
    full_name TEXT NOT NULL,
    owner_id INTEGER REFERENCES users(id)            -- NULL for owners
);
CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plate TEXT NOT NULL UNIQUE,
    vehicle_type TEXT NOT NULL DEFAULT 'unknown',
    owner_id INTEGER REFERENCES users(id),
    driver_id INTEGER REFERENCES users(id),
    start_odometer_km REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS fuel_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    log_date TEXT NOT NULL,
    odometer_km REAL NOT NULL,
    liters REAL NOT NULL CHECK (liters > 0),
    cost REAL NOT NULL CHECK (cost > 0),
    station TEXT,
    user_id INTEGER,                                 -- who logged it; kept after the user is removed
    UNIQUE (vehicle_id, log_date, odometer_km)
);
CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    log_date TEXT NOT NULL,
    odometer_km REAL NOT NULL,
    description TEXT NOT NULL,
    cost REAL NOT NULL CHECK (cost >= 0),
    place TEXT,
    user_id INTEGER
);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    log_date TEXT NOT NULL,
    entry_type TEXT NOT NULL CHECK (entry_type IN ('income', 'expense')),
    category TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    note TEXT
);
CREATE TABLE IF NOT EXISTS maintenance_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
    name TEXT NOT NULL,
    due_km REAL,
    due_date TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'maintenance' CHECK (kind IN ('maintenance', 'paperwork'))
);
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    stage TEXT NOT NULL,
    status TEXT NOT NULL,
    records_in INTEGER NOT NULL,
    records_out INTEGER NOT NULL,
    error_count INTEGER NOT NULL,
    seconds REAL NOT NULL
);
"""

# Columns added after the first release. A database created by an older version
# gets them through init_db(); the CREATE TABLE statements above already have them.
MIGRATIONS = (
    ("users", "owner_id", "INTEGER REFERENCES users(id)"),
    ("vehicles", "driver_id", "INTEGER REFERENCES users(id)"),
    ("vehicles", "start_odometer_km", "REAL NOT NULL DEFAULT 0"),
    ("fuel_logs", "station", "TEXT"),
    ("fuel_logs", "user_id", "INTEGER"),
    ("maintenance_tasks", "kind", "TEXT NOT NULL DEFAULT 'maintenance'"),
)

PAPERWORK_WORDS = ("registration", "insurance", "franchise", "lto")


def get_connection(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    for table, column, definition in MIGRATIONS:
        existing = [row["name"] for row in conn.execute(f"PRAGMA table_info({table})")]
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            if (table, column) == ("maintenance_tasks", "kind"):
                # Old tasks for LTO registration, insurance etc. are paperwork, not repairs.
                clauses = " OR ".join("lower(name) LIKE ?" for _ in PAPERWORK_WORDS)
                conn.execute(f"UPDATE maintenance_tasks SET kind = 'paperwork' WHERE {clauses}",
                             [f"%{word}%" for word in PAPERWORK_WORDS])
    conn.commit()
