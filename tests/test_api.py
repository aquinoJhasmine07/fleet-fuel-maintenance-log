import os
import tempfile
import unittest

from app import create_app


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        app = create_app(os.path.join(self.folder.name, "test.db"))
        app.config["TESTING"] = True
        self.client = app.test_client()

    def tearDown(self):
        self.folder.cleanup()

    def login(self, username, password="demo1234"):
        return self.client.post("/api/login",
                                json={"username": username, "password": password})

    def first_vehicle(self):
        return self.client.get("/api/vehicles").get_json()[0]


class TestAuth(ApiTestCase):
    def test_login_success(self):
        response = self.login("owner01")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["role"], "owner")

    def test_login_wrong_password(self):
        response = self.login("owner01", "wrong")
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.get_json())

    def test_register_then_login(self):
        user = {"username": "newowner", "password": "secret12", "full_name": "New Owner"}
        self.assertEqual(self.client.post("/api/register", json=user).status_code, 201)
        response = self.login("newowner", "secret12")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["role"], "owner")

    def test_only_owners_can_sign_up(self):
        user = {"username": "newdriver", "password": "secret12",
                "full_name": "New Driver", "role": "driver"}
        self.assertEqual(self.client.post("/api/register", json=user).status_code, 400)

    def test_register_duplicate_username(self):
        user = {"username": "newowner", "password": "secret12", "full_name": "New Owner"}
        self.client.post("/api/register", json=user)
        self.assertEqual(self.client.post("/api/register", json=user).status_code, 409)

    def test_register_validation(self):
        bad = {"username": "ab", "password": "123", "full_name": "", "role": "king"}
        self.assertEqual(self.client.post("/api/register", json=bad).status_code, 400)

    def test_protected_route_needs_login(self):
        self.assertEqual(self.client.get("/api/vehicles").status_code, 401)

    def test_logout_ends_session(self):
        self.login("owner01")
        self.assertEqual(self.client.post("/api/logout").status_code, 204)
        self.assertEqual(self.client.get("/api/vehicles").status_code, 401)


class TestVehicles(ApiTestCase):
    def test_driver_sees_only_the_assigned_vehicle(self):
        self.login("driver01")
        response = self.client.get("/api/vehicles")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([v["plate"] for v in response.get_json()], ["FLT001"])

    def test_owner_and_mechanic_see_the_whole_fleet(self):
        for username in ("owner01", "mechanic01"):
            self.login(username)
            self.assertEqual(len(self.client.get("/api/vehicles").get_json()), 4)

    def test_driver_cannot_create_vehicle(self):
        self.login("driver01")
        response = self.client.post("/api/vehicles",
                                    json={"plate": "NEW001", "vehicle_type": "van"})
        self.assertEqual(response.status_code, 403)

    def test_owner_creates_vehicle_and_duplicate_conflicts(self):
        self.login("owner01")
        body = {"plate": "new001", "vehicle_type": "van"}
        first = self.client.post("/api/vehicles", json=body)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.get_json()["plate"], "NEW001")
        self.assertEqual(self.client.post("/api/vehicles", json=body).status_code, 409)

    def test_bad_vehicle_type(self):
        self.login("owner01")
        response = self.client.post("/api/vehicles",
                                    json={"plate": "X1", "vehicle_type": "rocket"})
        self.assertEqual(response.status_code, 400)

    def test_unknown_vehicle_returns_404(self):
        self.login("driver01")
        self.assertEqual(self.client.get("/api/vehicles/9999/fuel-logs").status_code, 404)


class TestFuelLogs(ApiTestCase):
    def new_log(self, odometer, liters=30, cost=1800):
        return {"log_date": "2026-12-01", "odometer_km": odometer,
                "liters": liters, "cost": cost}

    def test_add_log_and_efficiency(self):
        self.login("driver01")
        vehicle = self.first_vehicle()
        url = f"/api/vehicles/{vehicle['id']}/fuel-logs"
        response = self.client.post(
            url, json=self.new_log(vehicle["odometer_km"] + 300, 25, 1500))
        self.assertEqual(response.status_code, 201)
        logs = self.client.get(url).get_json()
        self.assertEqual(len(logs), 6)
        self.assertEqual(logs[-1]["km_per_liter"], 12.0)
        self.assertEqual(logs[-1]["cost_per_km"], 5.0)

    def test_lower_odometer_rejected(self):
        self.login("driver01")
        vehicle = self.first_vehicle()
        response = self.client.post(f"/api/vehicles/{vehicle['id']}/fuel-logs",
                                    json=self.new_log(vehicle["odometer_km"] - 1))
        self.assertEqual(response.status_code, 400)

    def test_zero_liters_rejected(self):
        self.login("driver01")
        vehicle = self.first_vehicle()
        response = self.client.post(
            f"/api/vehicles/{vehicle['id']}/fuel-logs",
            json=self.new_log(vehicle["odometer_km"] + 100, liters=0))
        self.assertEqual(response.status_code, 400)

    def test_mechanic_cannot_add_log(self):
        self.login("mechanic01")
        vehicle = self.first_vehicle()
        response = self.client.post(
            f"/api/vehicles/{vehicle['id']}/fuel-logs",
            json=self.new_log(vehicle["odometer_km"] + 100))
        self.assertEqual(response.status_code, 403)

    def test_only_owner_can_delete_log(self):
        self.login("owner01")
        vehicle = self.first_vehicle()
        created = self.client.post(
            f"/api/vehicles/{vehicle['id']}/fuel-logs",
            json=self.new_log(vehicle["odometer_km"] + 100))
        log_url = f"/api/fuel-logs/{created.get_json()['id']}"
        self.login("driver01")
        self.assertEqual(self.client.delete(log_url).status_code, 403)
        self.login("owner01")
        self.assertEqual(self.client.delete(log_url).status_code, 204)
        self.assertEqual(self.client.delete(log_url).status_code, 404)


class TestMaintenance(ApiTestCase):
    def test_list_has_valid_statuses(self):
        self.login("mechanic01")
        tasks = self.client.get("/api/maintenance").get_json()
        self.assertEqual(len(tasks), 4)             # the four vehicles of mechanic01's owner
        for task in tasks:
            self.assertIn(task["status"], ("ok", "due soon", "overdue", "done"))

    def test_task_needs_a_due_rule(self):
        self.login("owner01")
        response = self.client.post("/api/maintenance",
                                    json={"vehicle_id": 1, "name": "Tune-up"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    def test_mechanic_can_create_but_driver_cannot(self):
        body = {"vehicle_id": 1, "name": "Tune-up", "due_km": 99999}
        self.login("mechanic01")
        self.assertEqual(self.client.post("/api/maintenance", json=body).status_code, 201)
        self.login("driver01")
        self.assertEqual(self.client.post("/api/maintenance", json=body).status_code, 403)

    def test_mark_task_done(self):
        self.login("mechanic01")
        response = self.client.put("/api/maintenance/1", json={"done": True})
        self.assertEqual(response.status_code, 200)
        tasks = self.client.get("/api/maintenance").get_json()
        self.assertEqual(tasks[0]["status"], "done")

class TestDashboardPage(ApiTestCase):
    def test_dashboard_has_the_vehicle_table(self):
        self.login("owner01")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="vehicle-rows"', html)
        self.assertIn('id="alerts"', html)

    def test_summary_lists_every_vehicle_with_the_table_fields(self):
        self.login("driver01")
        data = self.client.get("/api/summary").get_json()
        self.assertEqual(len(data["vehicles"]), data["vehicle_count"])
        for vehicle in data["vehicles"]:
            for field in ("plate", "vehicle_type", "odometer_km", "km_per_liter",
                          "cost_per_km", "fill_ups", "total_cost"):
                self.assertIn(field, vehicle)
                
class TestSummaryAlerts(ApiTestCase):
    def test_summary_counts_match_alert_list(self):
        self.login("owner01")
        data = self.client.get("/api/summary").get_json()
        statuses = [task["status"] for task in data["alerts"]]
        self.assertEqual(data["overdue"], statuses.count("overdue"))
        self.assertEqual(data["due_soon"], statuses.count("due soon"))
        self.assertEqual(len(data["alerts"]), data["overdue"] + data["due_soon"])
        self.assertTrue(set(statuses) <= {"overdue", "due soon"})
        self.assertEqual(statuses, sorted(statuses, key=lambda s: s != "overdue"))

    def test_marking_a_task_done_removes_it_from_alerts(self):
        self.login("owner01")
        before = self.client.get("/api/summary").get_json()["alerts"]
        self.assertTrue(before)
        task_id = before[0]["id"]
        self.client.put(f"/api/maintenance/{task_id}", json={"done": True})
        after = self.client.get("/api/summary").get_json()["alerts"]
        self.assertNotIn(task_id, [task["id"] for task in after])

if __name__ == "__main__":
    unittest.main()