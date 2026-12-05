from models.exceptions import FleetError
from models.vehicle import FuelLog, Vehicle
from pipeline.base import PipelineStage
from services.fuel import cost_per_km, km_per_liter


class ProcessStage(PipelineStage):
    name = "process"

    def run(self, records):
        vehicles = {}
        results = []
        for row in records:
            plate = row["plate"]
            if plate not in vehicles:
                vehicles[plate] = Vehicle(plate)
            vehicle = vehicles[plate]
            previous = vehicle.fuel_logs[-1] if vehicle.fuel_logs else None
            log = FuelLog(row["date"], row["odometer_km"], row["liters"], row["cost"])
            try:
                vehicle.add_fuel_log(log)
            except FleetError as error:
                self.errors.append(f"{plate} {row['date']}: {error}")
                continue
            result = dict(row)
            if previous is None:
                result["km_per_liter"] = None
                result["cost_per_km"] = None
            else:
                result["km_per_liter"] = round(km_per_liter(previous, log), 2)
                result["cost_per_km"] = round(cost_per_km(previous, log), 2)
            results.append(result)
        return results