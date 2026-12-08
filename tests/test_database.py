import unittest

from db import get_connection, init_db
from pipeline.run import run_pipeline
from pipeline.store import StoreStage
from seed import seed


def new_db():
    conn = get_connection(":memory:")
    init_db(conn)
    return conn


def count(conn, sql, *params):
    return conn.execute(sql, params).fetchone()[0]


def record(date="2026-11-01", odometer=1000.0):
    return {"plate": "ABC123", "date": date, "odometer_km": odometer,
            "liters": 30.0, "cost": 1800.0}


class TestSeed(unittest.TestCase):
    def test_sample_data_counts(self):
        conn = new_db()
        self.assertTrue(seed(conn))
        for role, expected in (("owner", 5), ("driver", 20), ("mechanic", 5)):
            self.assertEqual(count(conn, "SELECT COUNT(*) FROM users WHERE role = ?", role), expected)
        for table in ("vehicles", "fuel_logs", "maintenance_tasks", "services", "entries"):
            self.assertGreaterEqual(count(conn, f"SELECT COUNT(*) FROM {table}"), 20)

    def test_seeding_twice_changes_nothing(self):
        conn = new_db()
        seed(conn)
        self.assertFalse(seed(conn))
        self.assertEqual(count(conn, "SELECT COUNT(*) FROM users"), 30)


class TestStore(unittest.TestCase):
    def test_saves_a_record(self):
        conn = new_db()
        output, _ = StoreStage(conn).execute([record()])
        self.assertEqual(len(output), 1)
        self.assertEqual(count(conn, "SELECT COUNT(*) FROM fuel_logs"), 1)

    def test_same_record_twice_is_stored_once(self):
        conn = new_db()
        stage = StoreStage(conn)
        stage.execute([record()])
        output, report = stage.execute([record()])
        self.assertEqual(output, [])
        self.assertEqual(len(report["errors"]), 1)
        self.assertEqual(count(conn, "SELECT COUNT(*) FROM fuel_logs"), 1)

    def test_empty_input(self):
        output, report = StoreStage(new_db()).execute([])
        self.assertEqual(output, [])
        self.assertEqual(report["status"], "done")


class TestRunPipeline(unittest.TestCase):
    def test_full_run_saves_data_and_logs_every_stage(self):
        conn = new_db()
        records, _ = run_pipeline("data/raw/fuel_logs.csv", conn)
        self.assertEqual(len(records), 5)
        self.assertEqual(count(conn, "SELECT COUNT(*) FROM fuel_logs"), 5)
        self.assertEqual(count(conn, "SELECT COUNT(*) FROM pipeline_runs"), 5)


if __name__ == "__main__":
    unittest.main()