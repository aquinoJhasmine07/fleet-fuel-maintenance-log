import os
import sqlite3
from datetime import date, datetime
from functools import wraps

from flask import (Flask, Response, abort, g, jsonify, redirect, render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from db import DB_PATH, get_connection, init_db
from models.exceptions import InvalidTaskError
from models.maintenance import MaintenanceTask
from models.vehicle import FuelLog
from pipeline.run import run_pipeline
from seed import seed
from services.fuel import cost_per_km, km_per_liter
from services.maintenance import attention_alerts, list_tasks
from services.reports import fleet_summary, monthly_chart_png, monthly_totals

CSV_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "data", "raw", "fuel_logs.csv"
)
ROLES = ("owner", "driver", "mechanic")
VEHICLE_TYPES = ("jeepney", "van")


def error(message, status):
    """One consistent error format for the whole API."""
    return jsonify({"error": message}), status

def page_login_required(view):
    """Like login_required, but send people to the login page instead of returning JSON."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login_page"))
        return view(*args, **kwargs)
    return wrapper

def login_required(*roles):
    """Require a logged-in user; if roles are given, the user must have one of them."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return error("Please log in.", 401)
            if roles and session.get("role") not in roles:
                return error("You do not have permission for this action.", 403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def add_efficiency(rows):
    """Add km_per_liter and cost_per_km to fuel log rows ordered by odometer."""
    logs = [FuelLog(r["log_date"], r["odometer_km"], r["liters"], r["cost"]) for r in rows]
    results = []
    for index, row in enumerate(rows):
        item = dict(row)
        if index == 0:
            item["km_per_liter"] = None
            item["cost_per_km"] = None
        else:
            item["km_per_liter"] = round(km_per_liter(logs[index - 1], logs[index]), 2)
            item["cost_per_km"] = round(cost_per_km(logs[index - 1], logs[index]), 2)
        results.append(item)
    return results


def create_app(db_path=DB_PATH):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
    app.config["DB_PATH"] = db_path

    setup = get_connection(db_path)
    init_db(setup)
    seed(setup)
    setup.close()

    def get_db():
        if "db" not in g:
            g.db = get_connection(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exception):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def find_vehicle(vehicle_id):
        return get_db().execute(
            "SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)
        ).fetchone()

    @app.context_processor
    def inject_user():
        if "user_id" in session:
            return {"current_user": {"username": session.get("username"),
                                     "role": session.get("role")}}
        return {"current_user": None}

    @app.get("/login")
    def login_page():
        if "user_id" in session:
            return redirect(url_for("dashboard_page"))
        return render_template("login.html")

    @app.get("/")
    @page_login_required
    def dashboard_page():
        return render_template("dashboard.html")

    @app.get("/pipeline")
    @page_login_required
    def pipeline_page():
        return render_template("pipeline.html")

    @app.get("/maintenance")
    @page_login_required
    def maintenance_page():
        return render_template("maintenance.html")
    
    # ---------- health and auth ----------

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok"})

    @app.post("/api/register")
    def register():
        data = request.get_json(silent=True) or {}
        username = str(data.get("username", "")).strip().lower()
        password = str(data.get("password", ""))
        full_name = str(data.get("full_name", "")).strip()
        role = data.get("role")
        if len(username) < 3 or len(password) < 6 or not full_name:
            return error("Username (3+ characters), password (6+ characters) "
                         "and full name are required.", 400)
        if role not in ROLES:
            return error("Role must be owner, driver or mechanic.", 400)
        try:
            cursor = get_db().execute(
                "INSERT INTO users (username, password_hash, role, full_name) "
                "VALUES (?, ?, ?, ?)",
                (username, generate_password_hash(password), role, full_name),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            return error("Username already taken.", 409)
        return jsonify({"id": cursor.lastrowid, "username": username, "role": role}), 201

    @app.post("/api/login")
    def login():
        data = request.get_json(silent=True) or {}
        username = str(data.get("username", "")).strip().lower()
        user = get_db().execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        if user is None or not check_password_hash(user["password_hash"],
                                                   str(data.get("password", ""))):
            return error("Wrong username or password.", 401)
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        return jsonify({"username": user["username"], "role": user["role"],
                        "full_name": user["full_name"]})

    @app.post("/api/logout")
    def logout():
        session.clear()
        return "", 204

    @app.get("/api/summary")
    @login_required()
    def summary():
        data = fleet_summary(get_db())
        alerts = attention_alerts(list_tasks(get_db()))
        data.update({
            "overdue": sum(1 for task in alerts if task["status"] == "overdue"),
            "due_soon": sum(1 for task in alerts if task["status"] == "due soon"),
            "alerts": alerts,
        })
        return jsonify(data)

    @app.get("/api/reports/monthly")
    @login_required()
    def monthly_report():
        return jsonify(monthly_totals(get_db()))

    @app.get("/charts/monthly.png")
    @page_login_required
    def monthly_chart():
        png = monthly_chart_png(monthly_totals(get_db()))
        return Response(png, mimetype="image/png")
    
    # ---------- pipeline ----------

    def last_run():
        """The stages of the most recent pipeline run, in order."""
        rows = get_db().execute(
            "SELECT run_at, stage, status, records_in, records_out, error_count, seconds "
            "FROM pipeline_runs WHERE id >= "
            "(SELECT COALESCE(MAX(id), 0) FROM pipeline_runs WHERE stage = 'acquire') "
            "ORDER BY id"
        ).fetchall()

        return {
            "run_at": rows[0]["run_at"] if rows else None,
            "stages": [dict(row) for row in rows]
        }

    @app.get("/api/pipeline/last-run")
    @login_required()
    def pipeline_last_run():
        return jsonify(last_run())

    @app.post("/api/pipeline/run")
    @login_required("owner")
    def pipeline_run():
        _records, reports = run_pipeline(CSV_PATH, get_db())

        result = last_run()
        result["errors"] = {
            report["stage"]: report["errors"]
            for report in reports if report["errors"]
        }

        return jsonify(result)


    # ---------- vehicles ----------

    @app.get("/api/vehicles")
    @login_required()
    def list_vehicles():
        rows = get_db().execute(
            "SELECT v.id, v.plate, v.vehicle_type, MAX(f.odometer_km) AS odometer_km "
            "FROM vehicles v LEFT JOIN fuel_logs f ON f.vehicle_id = v.id "
            "GROUP BY v.id ORDER BY v.plate"
        ).fetchall()
        return jsonify([dict(row) for row in rows])

    @app.post("/api/vehicles")
    @login_required("owner")
    def create_vehicle():
        data = request.get_json(silent=True) or {}
        plate = str(data.get("plate", "")).strip().upper()
        vehicle_type = data.get("vehicle_type")
        if not plate:
            return error("Plate is required.", 400)
        if vehicle_type not in VEHICLE_TYPES:
            return error("vehicle_type must be jeepney or van.", 400)
        try:
            cursor = get_db().execute(
                "INSERT INTO vehicles (plate, vehicle_type, owner_id) VALUES (?, ?, ?)",
                (plate, vehicle_type, session["user_id"]),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            return error("A vehicle with this plate already exists.", 409)
        return jsonify({"id": cursor.lastrowid, "plate": plate,
                        "vehicle_type": vehicle_type}), 201

    # ---------- fuel logs ----------

    @app.get("/api/vehicles/<int:vehicle_id>/fuel-logs")
    @login_required()
    def list_fuel_logs(vehicle_id):
        if find_vehicle(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        rows = get_db().execute(
            "SELECT id, log_date, odometer_km, liters, cost FROM fuel_logs "
            "WHERE vehicle_id = ? ORDER BY odometer_km", (vehicle_id,)
        ).fetchall()
        return jsonify(add_efficiency(rows))

    @app.post("/api/vehicles/<int:vehicle_id>/fuel-logs")
    @login_required("owner", "driver")
    def add_fuel_log(vehicle_id):
        if find_vehicle(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        data = request.get_json(silent=True) or {}
        try:
            log_date = str(data.get("log_date", ""))
            datetime.strptime(log_date, "%Y-%m-%d")
            odometer = float(data["odometer_km"])
            liters = float(data["liters"])
            cost = float(data["cost"])
        except (KeyError, ValueError, TypeError):
            return error("log_date (YYYY-MM-DD), odometer_km, liters and cost "
                         "are required.", 400)
        if liters <= 0 or cost <= 0:
            return error("Liters and cost must be positive.", 400)
        last = get_db().execute(
            "SELECT MAX(odometer_km) FROM fuel_logs WHERE vehicle_id = ?", (vehicle_id,)
        ).fetchone()[0]
        if last is not None and odometer <= last:
            return error(f"Odometer must be higher than the last reading ({last:g}).", 400)
        cursor = get_db().execute(
            "INSERT INTO fuel_logs (vehicle_id, log_date, odometer_km, liters, cost) "
            "VALUES (?, ?, ?, ?, ?)",
            (vehicle_id, log_date, odometer, liters, cost),
        )
        get_db().commit()
        return jsonify({"id": cursor.lastrowid}), 201

    @app.delete("/api/fuel-logs/<int:log_id>")
    @login_required("owner")
    def delete_fuel_log(log_id):
        cursor = get_db().execute("DELETE FROM fuel_logs WHERE id = ?", (log_id,))
        get_db().commit()
        if cursor.rowcount == 0:
            return error("Fuel log not found.", 404)
        return "", 204

    @app.get("/vehicles/<int:vehicle_id>")
    @page_login_required
    def vehicle_page(vehicle_id):
        vehicle = find_vehicle(vehicle_id)
        if vehicle is None:
            abort(404)
        return render_template("vehicle.html", vehicle=vehicle)

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return error("Not found.", 404)
        return render_template("404.html"), 404
    
    # ---------- maintenance ----------

    @app.get("/api/maintenance")
    @login_required()
    def list_maintenance():
        return jsonify(list_tasks(get_db()))

    @app.post("/api/maintenance")
    @login_required("owner", "mechanic")
    def create_task():
        data = request.get_json(silent=True) or {}
        vehicle_id = data.get("vehicle_id")
        name = str(data.get("name", "")).strip()
        if not isinstance(vehicle_id, int) or not name:
            return error("vehicle_id (number) and name are required.", 400)
        if find_vehicle(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        due_km = data.get("due_km")
        due_date = data.get("due_date")
        try:
            parsed_date = date.fromisoformat(due_date) if due_date else None
            if due_km is not None:
                due_km = float(due_km)
            MaintenanceTask(name, due_km, parsed_date)
        except InvalidTaskError as problem:
            return error(str(problem), 400)
        except (ValueError, TypeError):
            return error("due_km must be a number and due_date must be YYYY-MM-DD.", 400)
        cursor = get_db().execute(
            "INSERT INTO maintenance_tasks (vehicle_id, name, due_km, due_date) "
            "VALUES (?, ?, ?, ?)",
            (vehicle_id, name, due_km, due_date or None),
        )
        get_db().commit()
        return jsonify({"id": cursor.lastrowid}), 201

    @app.put("/api/maintenance/<int:task_id>")
    @login_required("owner", "mechanic")
    def update_task(task_id):
        data = request.get_json(silent=True) or {}
        if not isinstance(data.get("done"), bool):
            return error('"done" must be true or false.', 400)
        cursor = get_db().execute(
            "UPDATE maintenance_tasks SET done = ? WHERE id = ?",
            (int(data["done"]), task_id),
        )
        get_db().commit()
        if cursor.rowcount == 0:
            return error("Task not found.", 404)
        return jsonify({"id": task_id, "done": data["done"]})

    return app


if __name__ == "__main__":
    create_app().run(debug=True)