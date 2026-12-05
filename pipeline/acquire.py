import csv

from models.exceptions import DataSourceError
from pipeline.base import PipelineStage


class AcquireStage(PipelineStage):
    name = "acquire"

    def __init__(self, path):
        super().__init__()
        self.path = path

    def run(self, records):
        try:
            with open(self.path, newline="", encoding="utf-8") as file:
                return list(csv.DictReader(file))
        except FileNotFoundError:
            raise DataSourceError(f"File not found: {self.path}")