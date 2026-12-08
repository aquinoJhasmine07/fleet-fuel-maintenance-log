from datetime import datetime

from db import get_connection, init_db
from pipeline.acquire import AcquireStage
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.store import StoreStage
from pipeline.validate import ValidateStage


def run_pipeline(path="data/raw/fuel_logs.csv", conn=None, owner_id=None):
    """Import a fuel-log CSV. New vehicles are added to owner_id's fleet (if given)."""
    own_connection = conn is None
    if own_connection:
        conn = get_connection()
    init_db(conn)

    stages = [AcquireStage(path), ValidateStage(), CleanStage(),
              ProcessStage(), StoreStage(conn, owner_id)]
    records = []
    reports = []
    for stage in stages:
        records, report = stage.execute(records)
        reports.append(report)
        print(f"[{report['stage']}] {report['status']}: "
              f"{report['records_in']} in, {report['records_out']} out, "
              f"{len(report['errors'])} errors")
        if report["status"] == "failed":
            break

    run_at = datetime.now().isoformat(timespec="seconds")
    for report in reports:
        conn.execute(
            "INSERT INTO pipeline_runs "
            "(run_at, stage, status, records_in, records_out, error_count, seconds) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_at, report["stage"], report["status"], report["records_in"],
             report["records_out"], len(report["errors"]), report["seconds"]),
        )
    conn.commit()
    if own_connection:
        conn.close()
    return records, reports


if __name__ == "__main__":
    import sys

    # python -m pipeline.run [csv_path] [owner_username]
    csv_path = sys.argv[1] if len(sys.argv) > 1 else "data/raw/fuel_logs.csv"
    owner = None
    if len(sys.argv) > 2:
        connection = get_connection()
        init_db(connection)
        row = connection.execute(
            "SELECT id FROM users WHERE username = ? AND role = 'owner'", (sys.argv[2],)).fetchone()
        connection.close()
        if row is None:
            sys.exit(f"No owner named {sys.argv[2]!r}.")
        owner = row["id"]
    run_pipeline(csv_path, owner_id=owner)