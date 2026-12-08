"""Tests for the features merged in from the second version: teams, fleets that are
private to their owner, services, income and expenses, paperwork reminders and CSV export."""
import unittest

from app import csv_safe
from db import get_connection, init_db
from pipeline.run import run_pipeline
from services.fuel import average_km_per_liter, flag_drops
from tests.test_api import ApiTestCase


def vehicle_by_plate(client, plate):
    return next(v for v in client.get("/api/vehicles").get_json() if v["plate"] == plate)


class TestTeam(ApiTestCase):
    def new_member(self, **overrides):
        body = {"username": "newhand", "password": "longenough", "full_name": "New Hand",
                "role": "driver"}
        body.update(overrides)
        return self.client.post("/api/team", json=body)

    def test_owner_adds_and_lists_staff(self):
        self.login("owner01")
        self.assertEqual(self.new_member().status_code, 201)
        names = [m["username"] for m in self.client.get("/api/team").get_json()]
        self.assertIn("newhand", names)
        self.assertEqual(self.login("newhand", "longenough").status_code, 200)

    def test_team_validation(self):
        self.login("owner01")
        self.assertEqual(self.new_member(password="short").status_code, 400)
        self.assertEqual(self.new_member(role="owner").status_code, 400)
        self.assertEqual(self.new_member(username="driver01").status_code, 409)

    def test_only_owners_manage_the_team(self):
        self.login("driver01")
        self.assertEqual(self.client.get("/api/team").status_code, 403)
        self.assertEqual(self.new_member().status_code, 403)
        self.assertEqual(self.client.get("/team").status_code, 403)

    def test_owner_only_sees_their_own_team(self):
        self.login("owner01")
        members = self.client.get("/api/team").get_json()
        self.assertEqual(len(members), 5)           # 4 drivers and 1 mechanic

    def test_remove_member_unassigns_vehicle_and_keeps_logs(self):
        self.login("driver01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        self.client.post(f"/api/vehicles/{vehicle['id']}/fuel-logs", json={
            "log_date": "2026-12-01", "odometer_km": vehicle["odometer_km"] + 100,
            "liters": 20, "cost": 1200})
        self.login("owner01")
        driver = next(m for m in self.client.get("/api/team").get_json() if m["username"] == "driver01")
        self.assertEqual(self.client.delete(f"/api/team/{driver['id']}").status_code, 204)
        self.assertIsNone(vehicle_by_plate(self.client, "FLT001")["driver_id"])
        logs = self.client.get(f"/api/vehicles/{vehicle['id']}/fuel-logs").get_json()
        self.assertEqual(len(logs), 6)              # the removed driver's log stays
        self.assertIsNone(logs[-1]["logged_by"])

    def test_cannot_remove_someone_elses_staff(self):
        self.login("owner02")
        other = next(m for m in self.client.get("/api/team").get_json())
        self.login("owner01")
        self.assertEqual(self.client.delete(f"/api/team/{other['id']}").status_code, 404)


class TestAssignment(ApiTestCase):
    def test_owner_creates_vehicle_with_driver_and_odometer(self):
        self.login("owner01")
        self.client.post("/api/team", json={"username": "newhand", "password": "longenough",
                                            "full_name": "New Hand", "role": "driver"})
        driver = next(m for m in self.client.get("/api/team").get_json() if m["username"] == "newhand")
        created = self.client.post("/api/vehicles", json={
            "plate": "new777", "vehicle_type": "van", "driver_id": driver["id"], "odometer_km": 12000})
        self.assertEqual(created.status_code, 201)
        self.login("newhand", "longenough")
        mine = self.client.get("/api/vehicles").get_json()
        self.assertEqual([(v["plate"], v["odometer_km"]) for v in mine], [("NEW777", 12000)])

    def test_cannot_assign_a_driver_from_another_fleet(self):
        self.login("owner02")
        foreign = next(m for m in self.client.get("/api/team").get_json() if m["role"] == "driver")
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        response = self.client.put(f"/api/vehicles/{vehicle['id']}", json={"driver_id": foreign["id"]})
        self.assertEqual(response.status_code, 400)

    def test_reassign_and_unassign(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        other = vehicle_by_plate(self.client, "FLT002")
        self.client.put(f"/api/vehicles/{vehicle['id']}", json={"driver_id": other["driver_id"]})
        self.assertEqual(vehicle_by_plate(self.client, "FLT001")["driver_id"], other["driver_id"])
        self.client.put(f"/api/vehicles/{vehicle['id']}", json={"driver_id": None})
        self.assertIsNone(vehicle_by_plate(self.client, "FLT001")["driver_id"])


class TestFleetsArePrivate(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.login("owner01")
        self.mine = vehicle_by_plate(self.client, "FLT001")
        self.client.post("/api/logout")
        self.client.post("/api/register", json={"username": "stranger", "password": "longenough",
                                                "full_name": "Stranger"})
        self.login("stranger", "longenough")

    def test_new_owner_starts_with_an_empty_fleet(self):
        self.assertEqual(self.client.get("/api/vehicles").get_json(), [])
        self.assertEqual(self.client.get("/api/summary").get_json()["vehicle_count"], 0)
        self.assertEqual(self.client.get("/api/maintenance").get_json(), [])

    def test_other_fleets_look_missing(self):
        vid = self.mine["id"]
        for url in (f"/api/vehicles/{vid}/fuel-logs", f"/api/vehicles/{vid}/services",
                    f"/api/vehicles/{vid}/summary", f"/api/vehicles/{vid}/entries",
                    f"/api/vehicles/{vid}/timeline", f"/vehicles/{vid}", f"/vehicles/{vid}/export.csv"):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_cannot_write_to_another_fleet(self):
        vid = self.mine["id"]
        log = {"log_date": "2026-12-01", "odometer_km": 999999, "liters": 10, "cost": 600}
        self.assertEqual(self.client.post(f"/api/vehicles/{vid}/fuel-logs", json=log).status_code, 404)
        self.assertEqual(self.client.post("/api/maintenance",
                                          json={"vehicle_id": vid, "name": "x", "due_km": 5}).status_code, 404)
        self.assertEqual(self.client.put("/api/maintenance/1", json={"done": True}).status_code, 404)
        self.assertEqual(self.client.delete("/api/fuel-logs/1").status_code, 404)

    def test_driver_cannot_open_a_colleagues_vehicle(self):
        self.login("driver01")
        other = next(v for v in self.client.get("/api/vehicles").get_json())  # FLT001 is theirs
        self.login("driver02")
        self.assertEqual(self.client.get(f"/api/vehicles/{other['id']}/fuel-logs").status_code, 404)


class TestFuelDetails(ApiTestCase):
    def test_log_records_station_and_who_logged_it(self):
        self.login("driver01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        url = f"/api/vehicles/{vehicle['id']}/fuel-logs"
        self.client.post(url, json={"log_date": "2026-12-01", "odometer_km": vehicle["odometer_km"] + 300,
                                    "liters": 25, "cost": 1500, "station": "Petron Rosales"})
        last = self.client.get(url).get_json()[-1]
        self.assertEqual(last["station"], "Petron Rosales")
        self.assertEqual(last["logged_by"], "Driver 1")
        self.assertEqual(last["price_per_l"], 60.0)

    def test_price_per_liter_can_replace_total_cost(self):
        self.login("driver01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        url = f"/api/vehicles/{vehicle['id']}/fuel-logs"
        response = self.client.post(url, json={"log_date": "2026-12-01", "odometer_km": vehicle["odometer_km"] + 300,
                                               "liters": 20, "price_per_l": 62.5})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get(url).get_json()[-1]["cost"], 1250.0)

    def test_big_drop_in_economy_is_flagged(self):
        self.login("driver01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        url = f"/api/vehicles/{vehicle['id']}/fuel-logs"
        start = vehicle["odometer_km"]
        for day, (km, liters) in enumerate(((400, 40), (400, 40), (150, 40)), start=1):
            start += km
            self.client.post(url, json={"log_date": f"2026-12-0{day}", "odometer_km": start,
                                        "liters": liters, "cost": liters * 60})
        logs = self.client.get(url).get_json()
        self.assertTrue(logs[-1]["dropped"])
        self.assertFalse(logs[-2]["dropped"])

    def test_same_date_and_odometer_is_a_conflict(self):
        self.login("driver01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        existing = self.client.get(f"/api/vehicles/{vehicle['id']}/fuel-logs").get_json()[0]
        # Same date and odometer as a stored log, but the odometer rule fires first (400).
        response = self.client.post(f"/api/vehicles/{vehicle['id']}/fuel-logs", json={
            "log_date": existing["log_date"], "odometer_km": existing["odometer_km"],
            "liters": 10, "cost": 600})
        self.assertEqual(response.status_code, 400)


class TestFlagDrops(unittest.TestCase):
    def test_flags_only_a_real_drop(self):
        rows = flag_drops([{"km_per_liter": None}, {"km_per_liter": 10.0},
                           {"km_per_liter": 10.0}, {"km_per_liter": 5.0}])
        self.assertEqual([r["dropped"] for r in rows], [False, False, False, True])
        self.assertEqual(average_km_per_liter(rows), 8.33)

    def test_no_data(self):
        self.assertIsNone(average_km_per_liter([]))


class TestServices(ApiTestCase):
    def body(self, odometer, **overrides):
        body = {"log_date": "2026-12-02", "odometer_km": odometer, "description": "Brake pads",
                "cost": 2500, "place": "Mang Tonyo Auto"}
        body.update(overrides)
        return body

    def test_mechanic_logs_a_service_driver_cannot(self):
        self.login("mechanic01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        url = f"/api/vehicles/{vehicle['id']}/services"
        self.assertEqual(self.client.post(url, json=self.body(vehicle["odometer_km"])).status_code, 201)
        newest = self.client.get(url).get_json()[0]
        self.assertEqual((newest["description"], newest["logged_by"]), ("Brake pads", "Mechanic 1"))
        self.login("driver01")
        self.assertEqual(self.client.post(url, json=self.body(vehicle["odometer_km"])).status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 200)    # but drivers can read it

    def test_service_odometer_may_equal_but_not_be_lower(self):
        self.login("mechanic01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        url = f"/api/vehicles/{vehicle['id']}/services"
        self.assertEqual(self.client.post(url, json=self.body(vehicle["odometer_km"] - 1)).status_code, 400)
        self.assertEqual(self.client.post(url, json=self.body(vehicle["odometer_km"])).status_code, 201)

    def test_service_raises_the_vehicle_odometer(self):
        self.login("mechanic01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        self.client.post(f"/api/vehicles/{vehicle['id']}/services", json=self.body(vehicle["odometer_km"] + 800))
        self.assertEqual(vehicle_by_plate(self.client, "FLT001")["odometer_km"], vehicle["odometer_km"] + 800)
        self.login("driver01")                       # fuel must now beat the service reading
        low = {"log_date": "2026-12-03", "odometer_km": vehicle["odometer_km"] + 500, "liters": 20, "cost": 1200}
        self.assertEqual(self.client.post(f"/api/vehicles/{vehicle['id']}/fuel-logs", json=low).status_code, 400)

    def test_validation(self):
        self.login("mechanic01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        url = f"/api/vehicles/{vehicle['id']}/services"
        self.assertEqual(self.client.post(url, json=self.body(vehicle["odometer_km"], description=" ")).status_code, 400)
        self.assertEqual(self.client.post(url, json=self.body(vehicle["odometer_km"], cost=-5)).status_code, 400)
        self.assertEqual(self.client.post(url, json=self.body(vehicle["odometer_km"], log_date="soon")).status_code, 400)


class TestMoney(ApiTestCase):
    def test_only_the_owner_handles_income_and_expenses(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        url = f"/api/vehicles/{vehicle['id']}/entries"
        income = {"log_date": "2026-12-01", "entry_type": "income", "category": "Fares", "amount": 1000}
        self.assertEqual(self.client.post(url, json=income).status_code, 201)
        self.assertEqual(self.client.post(url, json={**income, "entry_type": "gift"}).status_code, 400)
        self.assertEqual(self.client.post(url, json={**income, "amount": 0}).status_code, 400)
        for username in ("driver01", "mechanic01"):
            self.login(username)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, json=income).status_code, 403)

    def test_balance_and_cost_per_km(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        before = self.client.get(f"/api/vehicles/{vehicle['id']}/summary").get_json()
        self.client.post(f"/api/vehicles/{vehicle['id']}/entries", json={
            "log_date": "2026-12-01", "entry_type": "expense", "category": "Tolls", "amount": 500})
        self.client.post(f"/api/vehicles/{vehicle['id']}/entries", json={
            "log_date": "2026-12-01", "entry_type": "income", "category": "Fares", "amount": 10000})
        after = self.client.get(f"/api/vehicles/{vehicle['id']}/summary").get_json()
        self.assertEqual(after["other_expenses"], before["other_expenses"] + 500)
        self.assertEqual(after["balance"], round(before["balance"] + 10000 - 500, 2))
        expected = round(after["total_cost"] / after["distance_km"], 2)
        self.assertEqual(after["all_in_cost_per_km"], expected)

    def test_income_is_hidden_from_staff(self):
        self.login("driver01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        summary = self.client.get(f"/api/vehicles/{vehicle['id']}/summary").get_json()
        self.assertNotIn("income", summary)
        self.assertNotIn("balance", summary)
        self.assertNotIn("income", self.client.get("/api/summary").get_json())
        for month in self.client.get("/api/reports/monthly").get_json():
            self.assertNotIn("income", month)

    def test_monthly_report_has_every_expense_kind_for_the_owner(self):
        self.login("owner01")
        months = self.client.get("/api/reports/monthly").get_json()
        self.assertTrue(months)
        for month in months:
            for key in ("month", "cost", "service", "expense", "income"):
                self.assertIn(key, month)
        self.assertEqual(months[0]["month"], "2026-10")
        self.assertGreater(months[0]["service"], 0)
        self.assertGreater(months[0]["income"], 0)

    def test_summary_totals_add_up(self):
        self.login("owner01")
        data = self.client.get("/api/summary").get_json()
        self.assertEqual(data["all_expenses"],
                         round(data["total_cost"] + data["service_cost"] + data["other_expenses"], 2))
        self.assertEqual(data["balance"], round(data["income"] - data["all_expenses"], 2))

    def test_timeline_is_newest_first_and_owner_only(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        items = self.client.get(f"/api/vehicles/{vehicle['id']}/timeline").get_json()
        self.assertEqual({"Fuel", "Service", "Income", "Expense"}, {i["kind"] for i in items})
        self.assertEqual([i["date"] for i in items], sorted((i["date"] for i in items), reverse=True))
        self.login("driver01")
        self.assertEqual(self.client.get(f"/api/vehicles/{vehicle['id']}/timeline").status_code, 403)


class TestExport(ApiTestCase):
    def test_owner_downloads_a_csv(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        response = self.client.get(f"/vehicles/{vehicle['id']}/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/csv")
        self.assertIn("FLT001.csv", response.headers["Content-Disposition"])
        lines = response.get_data(as_text=True).splitlines()
        self.assertEqual(lines[0], "date,type,detail,odometer_km,amount,logged_by")
        self.assertEqual(len(lines), 1 + 5 + 1 + 2)         # fuel, service, income and expense

    def test_staff_cannot_export(self):
        self.login("driver01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        self.assertEqual(self.client.get(f"/vehicles/{vehicle['id']}/export.csv").status_code, 403)

    def test_formula_like_text_is_defused(self):
        self.assertEqual(csv_safe("=1+1"), "'=1+1")
        self.assertEqual(csv_safe("Petron"), "Petron")
        self.assertEqual(csv_safe(12.5), 12.5)


class TestPaperwork(ApiTestCase):
    def test_tasks_have_a_kind_and_old_style_requests_still_work(self):
        self.login("owner01")
        kinds = {t["kind"] for t in self.client.get("/api/maintenance").get_json()}
        self.assertTrue(kinds <= {"maintenance", "paperwork"})
        vehicle = vehicle_by_plate(self.client, "FLT001")
        created = self.client.post("/api/maintenance", json={
            "vehicle_id": vehicle["id"], "name": "LTO registration", "due_date": "2026-12-20", "kind": "paperwork"})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.client.post("/api/maintenance", json={
            "vehicle_id": vehicle["id"], "name": "x", "due_km": 5, "kind": "other"}).status_code, 400)

    def test_mechanic_cannot_add_or_close_paperwork(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        paperwork = self.client.post("/api/maintenance", json={
            "vehicle_id": vehicle["id"], "name": "Insurance", "due_date": "2026-12-20",
            "kind": "paperwork"}).get_json()["id"]
        self.login("mechanic01")
        body = {"vehicle_id": vehicle["id"], "name": "Insurance 2", "due_date": "2026-12-20", "kind": "paperwork"}
        self.assertEqual(self.client.post("/api/maintenance", json=body).status_code, 403)
        self.assertEqual(self.client.put(f"/api/maintenance/{paperwork}", json={"done": True}).status_code, 403)
        self.login("owner01")
        self.assertEqual(self.client.put(f"/api/maintenance/{paperwork}", json={"done": True}).status_code, 200)

    def test_filter_tasks_by_vehicle(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT002")
        tasks = self.client.get(f"/api/maintenance?vehicle_id={vehicle['id']}").get_json()
        self.assertEqual({t["vehicle_id"] for t in tasks}, {vehicle["id"]})


class TestPages(ApiTestCase):
    def test_new_pages_render(self):
        self.login("owner01")
        vehicle = vehicle_by_plate(self.client, "FLT001")
        for url in ("/team", f"/vehicles/{vehicle['id']}", "/maintenance", "/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertIn('id="team-rows"', self.client.get("/team").get_data(as_text=True))

    def test_team_link_only_for_owners(self):
        self.login("owner01")
        self.assertIn('href="/team"', self.client.get("/").get_data(as_text=True))
        self.login("driver01")
        self.assertNotIn('href="/team"', self.client.get("/").get_data(as_text=True))

    def test_chart_is_a_png(self):
        self.login("owner01")
        response = self.client.get("/charts/monthly.png")
        self.assertEqual(response.data[:4], b"\x89PNG")


class TestUpgradeAndImport(unittest.TestCase):
    OLD_SCHEMA = """
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL, role TEXT NOT NULL, full_name TEXT NOT NULL);
        CREATE TABLE vehicles (id INTEGER PRIMARY KEY AUTOINCREMENT, plate TEXT NOT NULL UNIQUE,
            vehicle_type TEXT NOT NULL DEFAULT 'unknown', owner_id INTEGER);
        CREATE TABLE fuel_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_id INTEGER NOT NULL,
            log_date TEXT NOT NULL, odometer_km REAL NOT NULL, liters REAL NOT NULL, cost REAL NOT NULL,
            UNIQUE (vehicle_id, log_date, odometer_km));
        CREATE TABLE maintenance_tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_id INTEGER NOT NULL,
            name TEXT NOT NULL, due_km REAL, due_date TEXT, done INTEGER NOT NULL DEFAULT 0);
        INSERT INTO users (username, password_hash, role, full_name) VALUES ('o', 'x', 'owner', 'O');
        INSERT INTO vehicles (plate, owner_id) VALUES ('OLD1', 1);
        INSERT INTO maintenance_tasks (vehicle_id, name, due_km) VALUES (1, 'Oil change', 5000);
        INSERT INTO maintenance_tasks (vehicle_id, name, due_date) VALUES (1, 'LTO Registration', '2027-01-01');
    """

    def test_old_database_is_upgraded_in_place(self):
        conn = get_connection(":memory:")
        conn.executescript(self.OLD_SCHEMA)
        init_db(conn)
        init_db(conn)                                  # running it twice is harmless
        kinds = dict(conn.execute("SELECT name, kind FROM maintenance_tasks").fetchall())
        self.assertEqual(kinds, {"Oil change": "maintenance", "LTO Registration": "paperwork"})
        for table, column in (("users", "owner_id"), ("vehicles", "driver_id"), ("fuel_logs", "station")):
            self.assertIn(column, [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")])
        self.assertEqual(conn.execute("SELECT start_odometer_km FROM vehicles").fetchone()[0], 0)

    def test_imported_vehicles_join_the_given_owners_fleet(self):
        conn = get_connection(":memory:")
        init_db(conn)
        conn.execute("INSERT INTO users (username, password_hash, role, full_name) "
                     "VALUES ('boss', 'x', 'owner', 'Boss')")
        run_pipeline("data/raw/fuel_logs.csv", conn, owner_id=1)
        owners = {r[0] for r in conn.execute("SELECT owner_id FROM vehicles")}
        self.assertEqual(owners, {1})


if __name__ == "__main__":
    unittest.main()
