import os
import tempfile
import unittest

from pipeline.acquire import AcquireStage
from pipeline.base import PipelineStage
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.validate import ValidateStage


def raw_row(liters="30", plate="abc123"):
    return {"plate": plate, "date": "2026-11-01", "odometer_km": "1000",
            "liters": liters, "cost": "1800"}


def num_row(odometer, liters=30.0, cost=1800.0, date="2026-11-01"):
    return {"plate": "ABC123", "date": date, "odometer_km": float(odometer),
            "liters": liters, "cost": cost}


class TestBaseStage(unittest.TestCase):
    def test_run_must_be_overridden(self):
        with self.assertRaises(NotImplementedError):
            PipelineStage().run([])


class TestAcquire(unittest.TestCase):
    def test_reads_csv_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "logs.csv")
            with open(path, "w", encoding="utf-8") as file:
                file.write("plate,date,odometer_km,liters,cost\nA,2026-11-01,1,1,1\n")
            output, report = AcquireStage(path).execute([])
        self.assertEqual(len(output), 1)
        self.assertEqual(report["status"], "done")

    def test_missing_file_fails(self):
        output, report = AcquireStage("no_such_file.csv").execute([])
        self.assertEqual(output, [])
        self.assertEqual(report["status"], "failed")

    def test_header_only_file_gives_no_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "empty.csv")
            with open(path, "w", encoding="utf-8") as file:
                file.write("plate,date,odometer_km,liters,cost\n")
            output, _ = AcquireStage(path).execute([])
        self.assertEqual(output, [])


class TestValidate(unittest.TestCase):
    def test_valid_row_is_cleaned_and_kept(self):
        output, _ = ValidateStage().execute([raw_row()])
        self.assertEqual(output[0]["plate"], "ABC123")
        self.assertEqual(output[0]["liters"], 30.0)

    def test_text_instead_of_number_is_rejected(self):
        output, report = ValidateStage().execute([raw_row(liters="abc")])
        self.assertEqual(output, [])
        self.assertEqual(len(report["errors"]), 1)

    def test_zero_liters_rejected_but_tiny_amount_accepted(self):
        output, _ = ValidateStage().execute([raw_row(liters="0")])
        self.assertEqual(output, [])
        output, _ = ValidateStage().execute([raw_row(liters="0.1")])
        self.assertEqual(len(output), 1)


class TestClean(unittest.TestCase):
    def test_duplicates_removed_and_sorted(self):
        rows = [num_row(1300), num_row(1000), num_row(1300)]
        output, _ = CleanStage().execute(rows)
        self.assertEqual([r["odometer_km"] for r in output], [1000.0, 1300.0])

    def test_same_odometer_on_another_date_is_not_a_duplicate(self):
        rows = [num_row(1000), num_row(1000, date="2026-11-02")]
        output, _ = CleanStage().execute(rows)
        self.assertEqual(len(output), 2)

    def test_empty_input(self):
        output, _ = CleanStage().execute([])
        self.assertEqual(output, [])


class TestProcess(unittest.TestCase):
    def test_efficiency_and_cost_per_km(self):
        rows = [num_row(1000), num_row(1300, 25.0, 1500.0, "2026-11-05")]
        output, _ = ProcessStage().execute(rows)
        self.assertIsNone(output[0]["km_per_liter"])
        self.assertEqual(output[1]["km_per_liter"], 12.0)
        self.assertEqual(output[1]["cost_per_km"], 5.0)

    def test_lower_odometer_is_skipped_and_logged(self):
        rows = [num_row(1300), num_row(1000, date="2026-11-05")]
        output, report = ProcessStage().execute(rows)
        self.assertEqual(len(output), 1)
        self.assertEqual(len(report["errors"]), 1)

    def test_single_record_has_no_efficiency_yet(self):
        output, _ = ProcessStage().execute([num_row(1000)])
        self.assertEqual(len(output), 1)
        self.assertIsNone(output[0]["cost_per_km"])


if __name__ == "__main__":
    unittest.main()