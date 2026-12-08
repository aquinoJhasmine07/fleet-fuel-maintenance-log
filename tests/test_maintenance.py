import unittest
from datetime import date

from models.exceptions import InvalidTaskError
from models.maintenance import MaintenanceTask
from services.maintenance import attention_alerts, check_task


class TestMaintenance(unittest.TestCase):
    def test_mileage_ok(self):
        task = MaintenanceTask("Oil change", due_km=10000)
        self.assertEqual(check_task(task, 9000, date(2026, 12, 5)), "ok")

    def test_mileage_due_soon(self):
        task = MaintenanceTask("Oil change", due_km=10000)
        self.assertEqual(check_task(task, 9600, date(2026, 12, 5)), "due soon")

    def test_mileage_overdue(self):
        task = MaintenanceTask("Oil change", due_km=10000)
        self.assertEqual(check_task(task, 10000, date(2026, 12, 5)), "overdue")

    def test_date_rules(self):
        task = MaintenanceTask("Registration", due_date=date(2026, 12, 10))
        self.assertEqual(check_task(task, 0, date(2026, 12, 1)), "ok")
        self.assertEqual(check_task(task, 0, date(2026, 12, 5)), "due soon")
        self.assertEqual(check_task(task, 0, date(2026, 12, 11)), "overdue")

    def test_overdue_wins_when_both_rules_set(self):
        task = MaintenanceTask(
            "Brake check",
            due_km=10000,
            due_date=date(2026, 12, 1)
        )
        self.assertEqual(check_task(task, 5000, date(2026, 12, 5)), "overdue")

    def test_task_needs_a_due_rule(self):
        with self.assertRaises(InvalidTaskError):
            MaintenanceTask("Tune-up")

    def test_negative_current_mileage(self):
        task = MaintenanceTask("Oil change", due_km=10000)
        with self.assertRaisesRegex(ValueError, "Current mileage cannot be negative"):
            check_task(task, -100, date(2026, 12, 5))

    def test_negative_mileage_warning(self):
        task = MaintenanceTask("Oil change", due_km=10000)
        with self.assertRaisesRegex(ValueError, "Mileage warning cannot be negative"):
            check_task(task, 9000, date(2026, 12, 5), km_warning=-500)

    def test_negative_days_warning(self):
        task = MaintenanceTask("Registration", due_date=date(2026, 12, 10))
        with self.assertRaisesRegex(ValueError, "Days warning cannot be negative"):
            check_task(task, 0, date(2026, 12, 5), days_warning=-7)


class TestAttentionAlerts(unittest.TestCase):
    def test_keeps_only_urgent_tasks_overdue_first(self):
        tasks = [
            {"status": "ok"},
            {"status": "due soon"},
            {"status": "done"},
            {"status": "overdue"},
            {"status": "due soon"}
        ]
        statuses = [task["status"] for task in attention_alerts(tasks)]
        self.assertEqual(statuses, ["overdue", "due soon", "due soon"])

    def test_no_tasks_gives_no_alerts(self):
        self.assertEqual(attention_alerts([]), [])

    def test_nothing_urgent_gives_no_alerts(self):
        self.assertEqual(
            attention_alerts([{"status": "ok"}, {"status": "done"}]),
            []
        )


if __name__ == "__main__":
    unittest.main()
