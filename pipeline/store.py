from pipeline.base import PipelineStage


class StoreStage(PipelineStage):
    name = "store"

    def __init__(self, conn, owner_id=None):
        super().__init__()
        self.conn = conn
        self.owner_id = owner_id    # new vehicles join this owner's fleet; None = unowned

    def _vehicle_id(self, plate):
        found = self.conn.execute(
            "SELECT id FROM vehicles WHERE plate = ?", (plate,)
        ).fetchone()
        if found:
            return found["id"]
        cursor = self.conn.execute(
            "INSERT INTO vehicles (plate, vehicle_type, owner_id) VALUES (?, 'unknown', ?)",
            (plate, self.owner_id),
        )
        return cursor.lastrowid

    def run(self, records):
        saved = []
        for row in records:
            vehicle_id = self._vehicle_id(row["plate"])
            cursor = self.conn.execute(
                "INSERT OR IGNORE INTO fuel_logs "
                "(vehicle_id, log_date, odometer_km, liters, cost) VALUES (?, ?, ?, ?, ?)",
                (vehicle_id, row["date"], row["odometer_km"], row["liters"], row["cost"]),
            )
            if cursor.rowcount == 0:
                self.errors.append(f"Already stored: {row['plate']} {row['date']}")
                continue
            saved.append(row)
        self.conn.commit()
        return saved
