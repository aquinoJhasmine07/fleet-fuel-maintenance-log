from pipeline.acquire import AcquireStage
from pipeline.clean import CleanStage
from pipeline.process import ProcessStage
from pipeline.validate import ValidateStage


def run_pipeline(path="data/raw/fuel_logs.csv"):
    stages = [AcquireStage(path), ValidateStage(), CleanStage(), ProcessStage()]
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
    return records, reports


if __name__ == "__main__":
    run_pipeline()