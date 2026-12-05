import time

from models.exceptions import FleetError


class PipelineStage:
    name = "stage"

    def __init__(self):
        self.errors = []

    def run(self, records):
        raise NotImplementedError("Each stage must override run().")

    def execute(self, records):
        """Run the stage and return (output, report)."""
        self.errors = []
        output = []
        status = "done"
        start = time.perf_counter()
        try:
            output = self.run(records)
        except FleetError as error:
            status = "failed"
            self.errors.append(str(error))
        finally:
            seconds = round(time.perf_counter() - start, 4)
        report = {
            "stage": self.name,
            "status": status,
            "records_in": len(records),
            "records_out": len(output),
            "errors": list(self.errors),
            "seconds": seconds,
        }
        return output, report