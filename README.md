# fleet-fuel-maintenance-log
Fuel and maintenance log for small jeepney and delivery van fleets (ELEC4 Python case study)

### Pipeline Diagram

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

For detailed pipeline documentation, see [Processing Pipeline](docs/pipeline.md).
