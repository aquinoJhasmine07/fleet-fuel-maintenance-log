# fleet-fuel-maintenance-log
Fuel and maintenance log for small jeepney and delivery van fleets (ELEC4 Python case study)

This version combines the original app (API, pipeline, models, tests) with the features of the
second prototype (teams, services, income and expenses, paperwork reminders, CSV export).

## Features
- **Fleets per owner.** Owners sign themselves up and add their own drivers and mechanics on the
  Team page. Owners see their fleet, mechanics see the fleet of the owner who added them, and a driver
  sees only the vehicle assigned to them. Other fleets look like they do not exist (404).
- **Fuel log** with station and who logged it. Cost per km and km/L per fill-up, and a warning when
  economy falls more than 15% below the average. Fill the tank every time so the numbers are accurate.
  You can enter the total cost or a price per liter.
- **Service history** logged by mechanics. A service raises the vehicle's odometer.
- **Income and other expenses** (owner only), balance, all-in cost per km, a history timeline and a CSV
  export per vehicle.
- **Maintenance tasks and paperwork reminders** (overdue / due soon, by mileage or date). LTO
  registration and insurance are *paperwork*: only the owner can add or close them.
- **Dashboard** with fleet totals, a stacked monthly expense chart (fuel, service, other) and a table.
- **Fuel-log import pipeline** (acquire, validate, clean, process, store) that records every run.

| Role     | Can do |
|----------|--------|
| owner    | Everything for their fleet: vehicles, team, fuel, services, money, paperwork, CSV export |
| driver   | See the assigned vehicle, add fuel logs |
| mechanic | See the owner's fleet, add services and maintenance tasks |

## Run
    pip install -r requirements.txt
    python app.py       # http://127.0.0.1:5000

The first start creates `fleet.db` with demo data: `owner01`..`owner05` (4 vehicles, 4 drivers and
1 mechanic each), `driver01`..`driver20` and `mechanic01`..`mechanic05`. Every password is `demo1234`.
Set `SECRET_KEY` before putting the app on a real server.

## Import fuel logs from a CSV
    python -m pipeline.run                                  # data/raw/fuel_logs.csv, vehicles unowned
    python -m pipeline.run path/to/logs.csv owner01         # new vehicles join owner01's fleet

Vehicles without an owner are not visible to anyone, so pass an owner when importing.

## Test
    python -m unittest discover -s tests -t .

## Upgrading an existing `fleet.db`
Starting the app adds the new columns and tables to an old database. Old drivers and mechanics were
never linked to an owner, so they will not see any vehicles until an owner re-adds them on the Team
page. For a clean demo, delete `fleet.db` and start the app again.

## Notes on the merge
The second prototype's server-rendered pages were folded into this app's JSON API and JavaScript pages.
`fuel_logs.cost` stays the stored value (a total); the second version's `price_per_l` is derived from it
(or accepted as input). Reminders became `maintenance_tasks.kind`. Registration is owner-only and
passwords need 8 or more characters, as in the second version.
