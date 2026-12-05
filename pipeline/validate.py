from datetime import datetime

from pipeline.base import PipelineStage


class ValidateStage(PipelineStage):
    name = "validate"

    def run(self, records):
        valid = []
        for number, row in enumerate(records, start=2):
            plate = (row.get("plate") or "").strip().upper()
            date = (row.get("date") or "").strip()
            if not plate or not date:
                self.errors.append(f"Row {number}: missing plate or date")
                continue
            try:
                datetime.strptime(date, "%Y-%m-%d")
                odometer = float(row["odometer_km"])
                liters = float(row["liters"])
                cost = float(row["cost"])
            except (ValueError, KeyError, TypeError):
                self.errors.append(f"Row {number}: invalid date or number")
                continue
            if odometer < 0 or liters <= 0 or cost <= 0:
                self.errors.append(f"Row {number}: value out of range")
                continue
            valid.append({"plate": plate, "date": date,
                          "odometer_km": odometer, "liters": liters, "cost": cost})
        return valid