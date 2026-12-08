import csv
import io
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
from seed import seed
from services.fuel import average_km_per_liter, cost_per_km, flag_drops, km_per_liter
from services.maintenance import attention_alerts, list_tasks
from services.reports import (fleet_summary, monthly_chart_png, monthly_totals, vehicle_finance,
                              vehicle_timeline)
from services.vehicles import find_vehicle, list_vehicles, visible_ids

ROLES = ("owner", "driver", "mechanic")
STAFF_ROLES = ("driver", "mechanic")      # added by an owner; owners sign themselves up
VEHICLE_TYPES = ("jeepney", "van")
TASK_KINDS = ("maintenance", "paperwork")
ENTRY_TYPES = ("income", "expense")
MIN_PASSWORD = 8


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


def current_user():
    return {"id": session["user_id"], "role": session["role"], "owner_id": session.get("owner_id")}


def add_efficiency(rows):
    """Add km_per_liter, cost_per_km, price_per_l and a 'dropped' flag to fuel rows ordered by odometer."""
    logs = [FuelLog(r["log_date"], r["odometer_km"], r["liters"], r["cost"]) for r in rows]
    results = []
    for index, row in enumerate(rows):
        item = dict(row)
        item["price_per_l"] = round(row["cost"] / row["liters"], 2)
        if index == 0:
            item["km_per_liter"] = None
            item["cost_per_km"] = None
        else:
            item["km_per_liter"] = round(km_per_liter(logs[index - 1], logs[index]), 2)
            item["cost_per_km"] = round(cost_per_km(logs[index - 1], logs[index]), 2)
        results.append(item)
    return flag_drops(results)


def parse_date(value):
    """Return the text of a YYYY-MM-DD date, or raise ValueError."""
    text = str(value or "")
    datetime.strptime(text, "%Y-%m-%d")
    return text


def csv_safe(value):
    """Stop spreadsheet programs from running user-typed text that starts like a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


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

    def vehicle_for_user(vehicle_id):
        """The vehicle if the logged-in user may see it, else None."""
        return find_vehicle(get_db(), current_user(), vehicle_id)

    def my_team_member(user_id):
        return get_db().execute(
            "SELECT * FROM users WHERE id = ? AND owner_id = ?", (user_id, session["user_id"])
        ).fetchone()

    @app.context_processor
    def inject_user():
        if "user_id" in session:
            return {"current_user": {"username": session.get("username"),
                                     "role": session.get("role")}}
        return {"current_user": None}

    # ---------- pages ----------

    @app.get("/login")
    def login_page():
        if "user_id" in session:
            return redirect(url_for("dashboard_page"))
        return render_template("login.html")

    @app.get("/")
    @page_login_required
    def dashboard_page():
        return render_template("dashboard.html")

    @app.get("/maintenance")
    @page_login_required
    def maintenance_page():
        return render_template("maintenance.html")

    @app.get("/team")
    @page_login_required
    def team_page():
        if session["role"] != "owner":
            abort(403)
        return render_template("team.html")

    @app.get("/vehicles/<int:vehicle_id>")
    @page_login_required
    def vehicle_page(vehicle_id):
        vehicle = vehicle_for_user(vehicle_id)
        if vehicle is None:
            abort(404)
        return render_template("vehicle.html", vehicle=vehicle)

    @app.get("/charts/monthly.png")
    @page_login_required
    def monthly_chart():
        totals = monthly_totals(get_db(), visible_ids(get_db(), current_user()))
        return Response(monthly_chart_png(totals), mimetype="image/png")

    @app.get("/vehicles/<int:vehicle_id>/export.csv")
    @page_login_required
    def export_csv(vehicle_id):
        if session["role"] != "owner":
            abort(403)
        vehicle = vehicle_for_user(vehicle_id)
        if vehicle is None:
            abort(404)
        db = get_db()
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["date", "type", "detail", "odometer_km", "amount", "logged_by"])
        for row in db.execute(
                "SELECT f.log_date, f.station, f.odometer_km, f.cost, u.full_name AS who "
                "FROM fuel_logs f LEFT JOIN users u ON u.id = f.user_id WHERE f.vehicle_id = ? "
                "ORDER BY f.log_date", (vehicle_id,)):
            writer.writerow([row["log_date"], "fuel", csv_safe(row["station"] or ""),
                             row["odometer_km"], row["cost"], csv_safe(row["who"] or "")])
        for row in db.execute(
                "SELECT s.log_date, s.description, s.odometer_km, s.cost, u.full_name AS who "
                "FROM services s LEFT JOIN users u ON u.id = s.user_id WHERE s.vehicle_id = ? "
                "ORDER BY s.log_date", (vehicle_id,)):
            writer.writerow([row["log_date"], "service", csv_safe(row["description"]),
                             row["odometer_km"], row["cost"], csv_safe(row["who"] or "")])
        for row in db.execute("SELECT log_date, entry_type, category, amount FROM entries "
                              "WHERE vehicle_id = ? ORDER BY log_date", (vehicle_id,)):
            writer.writerow([row["log_date"], row["entry_type"], csv_safe(row["category"]), "",
                             row["amount"], ""])
        return Response(buffer.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename={vehicle['plate']}.csv"})

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return error("Not found.", 404)
        return render_template("404.html"), 404

    @app.errorhandler(403)
    def forbidden(_error):
        if request.path.startswith("/api/"):
            return error("You do not have permission for this action.", 403)
        return "You do not have permission to open this page.", 403

    # ---------- health and auth ----------

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok"})

    @app.post("/api/register")
    def register():
        """Fleet owners sign themselves up. Drivers and mechanics are added by an owner."""
        data = request.get_json(silent=True) or {}
        username = str(data.get("username", "")).strip().lower()
        password = str(data.get("password", ""))
        full_name = str(data.get("full_name", "")).strip()
        if len(username) < 3 or len(password) < MIN_PASSWORD or not full_name:
            return error(f"Username (3+ characters), password ({MIN_PASSWORD}+ characters) "
                         "and full name are required.", 400)
        if data.get("role", "owner") != "owner":
            return error("Only fleet owners can sign up. Ask your owner to add you to the team.", 400)
        try:
            cursor = get_db().execute(
                "INSERT INTO users (username, password_hash, role, full_name) "
                "VALUES (?, ?, 'owner', ?)",
                (username, generate_password_hash(password), full_name),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            return error("Username already taken.", 409)
        return jsonify({"id": cursor.lastrowid, "username": username, "role": "owner"}), 201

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
        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        session["owner_id"] = user["owner_id"]
        return jsonify({"username": user["username"], "role": user["role"],
                        "full_name": user["full_name"]})

    @app.post("/api/logout")
    def logout():
        session.clear()
        return "", 204

    # ---------- team (owner manages drivers and mechanics) ----------

    @app.get("/api/team")
    @login_required("owner")
    def list_team():
        rows = get_db().execute(
            "SELECT u.id, u.username, u.full_name, u.role, "
            "(SELECT COUNT(*) FROM vehicles v WHERE v.driver_id = u.id) AS vehicle_count "
            "FROM users u WHERE u.owner_id = ? ORDER BY u.role, u.full_name", (session["user_id"],)
        ).fetchall()
        return jsonify([dict(row) for row in rows])

    @app.post("/api/team")
    @login_required("owner")
    def add_team_member():
        data = request.get_json(silent=True) or {}
        username = str(data.get("username", "")).strip().lower()
        password = str(data.get("password", ""))
        full_name = str(data.get("full_name", "")).strip()
        role = data.get("role")
        if len(username) < 3 or len(password) < MIN_PASSWORD or not full_name:
            return error(f"Username (3+ characters), password ({MIN_PASSWORD}+ characters) "
                         "and full name are required.", 400)
        if role not in STAFF_ROLES:
            return error("Role must be driver or mechanic.", 400)
        try:
            cursor = get_db().execute(
                "INSERT INTO users (username, password_hash, role, full_name, owner_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (username, generate_password_hash(password), role, full_name, session["user_id"]),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            return error("Username already taken.", 409)
        return jsonify({"id": cursor.lastrowid, "username": username, "role": role}), 201

    @app.delete("/api/team/<int:user_id>")
    @login_required("owner")
    def remove_team_member(user_id):
        if my_team_member(user_id) is None:
            return error("Team member not found.", 404)
        db = get_db()
        db.execute("UPDATE vehicles SET driver_id = NULL WHERE driver_id = ?", (user_id,))
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))   # their past logs stay
        db.commit()
        return "", 204

    # ---------- reports ----------

    @app.get("/api/summary")
    @login_required()
    def summary():
        ids = visible_ids(get_db(), current_user())
        data = fleet_summary(get_db(), ids, include_income=session["role"] == "owner")
        alerts = attention_alerts(list_tasks(get_db(), current_user()))
        data.update({
            "overdue": sum(1 for task in alerts if task["status"] == "overdue"),
            "due_soon": sum(1 for task in alerts if task["status"] == "due soon"),
            "alerts": alerts,
        })
        return jsonify(data)

    @app.get("/api/reports/monthly")
    @login_required()
    def monthly_report():
        ids = visible_ids(get_db(), current_user())
        return jsonify(monthly_totals(get_db(), ids, include_income=session["role"] == "owner"))

    # ---------- vehicles ----------

    def valid_driver(driver_id):
        """True if driver_id is None or one of this owner's drivers."""
        if driver_id is None:
            return True
        return isinstance(driver_id, int) and get_db().execute(
            "SELECT 1 FROM users WHERE id = ? AND owner_id = ? AND role = 'driver'",
            (driver_id, session["user_id"])).fetchone() is not None

    @app.get("/api/vehicles")
    @login_required()
    def vehicles_list():
        return jsonify(list_vehicles(get_db(), current_user()))

    @app.post("/api/vehicles")
    @login_required("owner")
    def create_vehicle():
        data = request.get_json(silent=True) or {}
        plate = str(data.get("plate", "")).strip().upper()
        vehicle_type = data.get("vehicle_type")
        driver_id = data.get("driver_id")
        if not plate:
            return error("Plate is required.", 400)
        if vehicle_type not in VEHICLE_TYPES:
            return error("vehicle_type must be jeepney or van.", 400)
        if not valid_driver(driver_id):
            return error("driver_id must be one of your drivers.", 400)
        try:
            start = float(data.get("odometer_km") or 0)
        except (ValueError, TypeError):
            return error("odometer_km must be a number.", 400)
        if start < 0:
            return error("odometer_km cannot be negative.", 400)
        try:
            cursor = get_db().execute(
                "INSERT INTO vehicles (plate, vehicle_type, owner_id, driver_id, start_odometer_km) "
                "VALUES (?, ?, ?, ?, ?)",
                (plate, vehicle_type, session["user_id"], driver_id, start),
            )
            get_db().commit()
        except sqlite3.IntegrityError:
            return error("A vehicle with this plate already exists.", 409)
        return jsonify({"id": cursor.lastrowid, "plate": plate,
                        "vehicle_type": vehicle_type}), 201

    @app.put("/api/vehicles/<int:vehicle_id>")
    @login_required("owner")
    def assign_driver(vehicle_id):
        if vehicle_for_user(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        data = request.get_json(silent=True) or {}
        if "driver_id" not in data:
            return error("driver_id is required (use null to unassign).", 400)
        if not valid_driver(data["driver_id"]):
            return error("driver_id must be one of your drivers.", 400)
        get_db().execute("UPDATE vehicles SET driver_id = ? WHERE id = ?",
                         (data["driver_id"], vehicle_id))
        get_db().commit()
        return jsonify({"id": vehicle_id, "driver_id": data["driver_id"]})

    @app.get("/api/vehicles/<int:vehicle_id>/summary")
    @login_required()
    def vehicle_summary(vehicle_id):
        vehicle = vehicle_for_user(vehicle_id)
        if vehicle is None:
            return error("Vehicle not found.", 404)
        is_owner = session["role"] == "owner"
        rows = get_db().execute(
            "SELECT odometer_km, liters, cost FROM fuel_logs WHERE vehicle_id = ? ORDER BY odometer_km",
            (vehicle_id,)).fetchall()
        # add_efficiency needs log_date; the summary only uses the efficiency numbers
        efficiency = add_efficiency([{"log_date": "", **dict(row)} for row in rows])
        data = vehicle_finance(get_db(), vehicle_id, include_income=is_owner)
        data.update({
            "id": vehicle["id"],
            "plate": vehicle["plate"],
            "vehicle_type": vehicle["vehicle_type"],
            "odometer_km": vehicle["odometer_km"],
            "driver_id": vehicle["driver_id"],
            "avg_km_per_liter": average_km_per_liter(efficiency),
            "efficiency_drops": sum(1 for row in efficiency if row["dropped"]),
        })
        return jsonify(data)

    @app.get("/api/vehicles/<int:vehicle_id>/timeline")
    @login_required("owner")
    def timeline(vehicle_id):
        if vehicle_for_user(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        return jsonify(vehicle_timeline(get_db(), vehicle_id))

    # ---------- fuel logs ----------

    @app.get("/api/vehicles/<int:vehicle_id>/fuel-logs")
    @login_required()
    def list_fuel_logs(vehicle_id):
        if vehicle_for_user(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        rows = get_db().execute(
            "SELECT f.id, f.log_date, f.odometer_km, f.liters, f.cost, f.station, "
            "u.full_name AS logged_by FROM fuel_logs f LEFT JOIN users u ON u.id = f.user_id "
            "WHERE f.vehicle_id = ? ORDER BY f.odometer_km", (vehicle_id,)
        ).fetchall()
        return jsonify(add_efficiency(rows))

    @app.post("/api/vehicles/<int:vehicle_id>/fuel-logs")
    @login_required("owner", "driver")
    def add_fuel_log(vehicle_id):
        vehicle = vehicle_for_user(vehicle_id)
        if vehicle is None:
            return error("Vehicle not found.", 404)
        data = request.get_json(silent=True) or {}
        try:
            log_date = parse_date(data.get("log_date"))
            odometer = float(data["odometer_km"])
            liters = float(data["liters"])
            if data.get("cost") not in (None, ""):
                cost = float(data["cost"])
            else:                                   # price per liter instead of a total
                cost = round(liters * float(data["price_per_l"]), 2)
        except (KeyError, ValueError, TypeError):
            return error("log_date (YYYY-MM-DD), odometer_km, liters and cost "
                         "(or price_per_l) are required.", 400)
        if liters <= 0 or cost <= 0:
            return error("Liters and cost must be positive.", 400)
        last = vehicle["odometer_km"]
        if odometer < 0 or (last > 0 and odometer <= last):
            return error(f"Odometer must be higher than the last reading ({last:g}).", 400)
        try:
            cursor = get_db().execute(
                "INSERT INTO fuel_logs (vehicle_id, log_date, odometer_km, liters, cost, station, user_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (vehicle_id, log_date, odometer, liters, cost,
                 str(data.get("station") or "").strip()[:60], session["user_id"]),
            )
        except sqlite3.IntegrityError:
            return error("A fuel log with this date and odometer already exists.", 409)
        get_db().commit()
        return jsonify({"id": cursor.lastrowid}), 201

    @app.delete("/api/fuel-logs/<int:log_id>")
    @login_required("owner")
    def delete_fuel_log(log_id):
        row = get_db().execute("SELECT vehicle_id FROM fuel_logs WHERE id = ?", (log_id,)).fetchone()
        if row is None or vehicle_for_user(row["vehicle_id"]) is None:
            return error("Fuel log not found.", 404)
        get_db().execute("DELETE FROM fuel_logs WHERE id = ?", (log_id,))
        get_db().commit()
        return "", 204

    # ---------- services (mechanics log repairs) ----------

    @app.get("/api/vehicles/<int:vehicle_id>/services")
    @login_required()
    def list_services(vehicle_id):
        if vehicle_for_user(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        rows = get_db().execute(
            "SELECT s.id, s.log_date, s.odometer_km, s.description, s.cost, s.place, "
            "u.full_name AS logged_by FROM services s LEFT JOIN users u ON u.id = s.user_id "
            "WHERE s.vehicle_id = ? ORDER BY s.log_date DESC, s.id DESC", (vehicle_id,)
        ).fetchall()
        return jsonify([dict(row) for row in rows])

    @app.post("/api/vehicles/<int:vehicle_id>/services")
    @login_required("owner", "mechanic")
    def add_service(vehicle_id):
        vehicle = vehicle_for_user(vehicle_id)
        if vehicle is None:
            return error("Vehicle not found.", 404)
        data = request.get_json(silent=True) or {}
        description = str(data.get("description", "")).strip()
        try:
            log_date = parse_date(data.get("log_date"))
            odometer = float(data["odometer_km"])
            cost = float(data["cost"])
        except (KeyError, ValueError, TypeError):
            return error("log_date (YYYY-MM-DD), odometer_km, description and cost are required.", 400)
        if not description:
            return error("Describe the service that was done.", 400)
        if cost < 0:
            return error("Cost cannot be negative.", 400)
        if odometer < vehicle["odometer_km"]:       # a service may equal the current reading
            return error(f"Odometer must be at least the last reading ({vehicle['odometer_km']:g}).", 400)
        cursor = get_db().execute(
            "INSERT INTO services (vehicle_id, log_date, odometer_km, description, cost, place, user_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (vehicle_id, log_date, odometer, description, cost,
             str(data.get("place") or "").strip()[:60], session["user_id"]),
        )
        get_db().commit()
        return jsonify({"id": cursor.lastrowid}), 201

    # ---------- income and other expenses (owner only) ----------

    @app.get("/api/vehicles/<int:vehicle_id>/entries")
    @login_required("owner")
    def list_entries(vehicle_id):
        if vehicle_for_user(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        rows = get_db().execute(
            "SELECT id, log_date, entry_type, category, amount, note FROM entries "
            "WHERE vehicle_id = ? ORDER BY log_date DESC, id DESC", (vehicle_id,)
        ).fetchall()
        return jsonify([dict(row) for row in rows])

    @app.post("/api/vehicles/<int:vehicle_id>/entries")
    @login_required("owner")
    def add_entry(vehicle_id):
        if vehicle_for_user(vehicle_id) is None:
            return error("Vehicle not found.", 404)
        data = request.get_json(silent=True) or {}
        category = str(data.get("category", "")).strip()
        try:
            log_date = parse_date(data.get("log_date"))
            amount = float(data["amount"])
        except (KeyError, ValueError, TypeError):
            return error("log_date (YYYY-MM-DD), entry_type, category and amount are required.", 400)
        if data.get("entry_type") not in ENTRY_TYPES:
            return error("entry_type must be income or expense.", 400)
        if not category or amount <= 0:
            return error("Give a category and an amount above zero.", 400)
        cursor = get_db().execute(
            "INSERT INTO entries (vehicle_id, log_date, entry_type, category, amount, note) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (vehicle_id, log_date, data["entry_type"], category, amount,
             str(data.get("note") or "").strip()[:120]),
        )
        get_db().commit()
        return jsonify({"id": cursor.lastrowid}), 201

    # ---------- maintenance tasks and paperwork reminders ----------

    @app.get("/api/maintenance")
    @login_required()
    def list_maintenance():
        vehicle_id = request.args.get("vehicle_id", type=int)
        return jsonify(list_tasks(get_db(), current_user(), vehicle_id=vehicle_id))

    @app.post("/api/maintenance")
    @login_required("owner", "mechanic")
    def create_task():
        data = request.get_json(silent=True) or {}
        vehicle_id = data.get("vehicle_id")
        name = str(data.get("name", "")).strip()
        kind = data.get("kind", "maintenance")
        if not isinstance(vehicle_id, int) or not name:
            return error("vehicle_id (number) and name are required.", 400)
        if kind not in TASK_KINDS:
            return error("kind must be maintenance or paperwork.", 400)
        if kind == "paperwork" and session["role"] != "owner":
            return error("Only the owner can add paperwork reminders (LTO, insurance).", 403)
        if vehicle_for_user(vehicle_id) is None:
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
            "INSERT INTO maintenance_tasks (vehicle_id, name, due_km, due_date, kind) "
            "VALUES (?, ?, ?, ?, ?)",
            (vehicle_id, name, due_km, due_date or None, kind),
        )
        get_db().commit()
        return jsonify({"id": cursor.lastrowid}), 201

    @app.put("/api/maintenance/<int:task_id>")
    @login_required("owner", "mechanic")
    def update_task(task_id):
        data = request.get_json(silent=True) or {}
        if not isinstance(data.get("done"), bool):
            return error('"done" must be true or false.', 400)
        task = get_db().execute(
            "SELECT vehicle_id, kind FROM maintenance_tasks WHERE id = ?", (task_id,)).fetchone()
        if task is None or vehicle_for_user(task["vehicle_id"]) is None:
            return error("Task not found.", 404)
        if task["kind"] == "paperwork" and session["role"] != "owner":
            return error("Only the owner can close paperwork reminders.", 403)
        get_db().execute("UPDATE maintenance_tasks SET done = ? WHERE id = ?",
                         (int(data["done"]), task_id))
        get_db().commit()
        return jsonify({"id": task_id, "done": data["done"]})

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
