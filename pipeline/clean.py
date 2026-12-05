from pipeline.base import PipelineStage


class CleanStage(PipelineStage):
    name = "clean"

    def run(self, records):
        seen = set()
        unique = []
        for row in records:
            key = (row["plate"], row["date"], row["odometer_km"])
            if key in seen:
                self.errors.append(f"Duplicate dropped: {key}")
                continue
            seen.add(key)
            unique.append(row)
        return sorted(unique, key=lambda r: (r["plate"], r["odometer_km"]))