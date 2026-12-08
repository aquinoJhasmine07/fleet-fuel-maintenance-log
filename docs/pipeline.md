# Processing pipeline

Raw fuel logs go through five stages. Each stage is its own class
in `pipeline/` (a subclass of `PipelineStage` that overrides `run()`),
and `pipeline/run.py` runs them in order.

Every stage reports how many records came in, how many went out,
its errors and its run time. The reports are saved in the
`pipeline_runs` table and shown on the `/pipeline` page.

```mermaid
flowchart LR
    A["Acquire: read data/raw/fuel_logs.csv"] --> B["Validate"]
    B -->|valid rows| C["Clean"]
    B -->|invalid rows| X["Error log"]
    C -->|duplicates dropped| D["Process: km per liter and cost per km"]
    D --> E["Store"]
    E --> F[("SQLite: fuel_logs and pipeline_runs")]
    F --> G["REST API: /api/summary"]
    G --> H["Dashboard and Pipeline page"]
```

| Stage | File | Input | Output |
| --- | --- | --- | --- |
| Acquire | `pipeline/acquire.py` | Path of the CSV file | A list of raw rows (dictionaries). Raises `DataSourceError` if the file is missing. |
| Validate | `pipeline/validate.py` | Raw rows | Rows with a valid plate, date and positive numbers. Each rejected row is logged with a reason (for example "Row 8: value out of range"). |
| Clean | `pipeline/clean.py` | Valid rows | Rows without duplicates (a set of keys detects them). |
| Process | `pipeline/process.py` | Clean rows | Records with km per liter and cost per km. |
| Store | `pipeline/store.py` | Processed records | Fuel logs saved in SQLite. Records that are already stored are skipped and reported. |

Run it from the command line with `python -m pipeline.run`.
The owner can also click **Run pipeline now** on the `/pipeline` page.
