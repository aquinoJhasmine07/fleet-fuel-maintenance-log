"use strict";

const peso = new Intl.NumberFormat("en-PH", { style: "currency", currency: "PHP" });

function num(value, digits = 2) {
  if (value === null || value === undefined) return "—";
  return Number(value).toLocaleString("en-PH", { maximumFractionDigits: digits });
}

/* Build DOM nodes with textContent only, so server data can never inject HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

function text(id, value) {
  document.getElementById(id).textContent = value;
}

function say(target, message, kind = "error") {
  target.textContent = message;
  target.className = `message ${kind}`;
  target.hidden = !message;
}

async function api(url, options = {}) {
  const { json, ...rest } = options;
  const init = { credentials: "same-origin", headers: {}, ...rest };
  if (json !== undefined) {
    init.method = options.method || "POST";
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(json);
  }
  try {
    const response = await fetch(url, init);
    const data = response.status === 204 ? null : await response.json().catch(() => null);
    if (response.status === 401 && !url.startsWith("/api/login")) {
      window.location.href = "/login";
    }
    return { ok: response.ok, status: response.status, data };
  } catch (networkError) {
    return { ok: false, status: 0, data: { error: "Cannot reach the server. Check your connection and try again." } };
  }
}

function errorText(result, fallback) {
  return (result.data && result.data.error) || fallback;
}

function onSubmit(form, messageEl, work) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    say(messageEl, "");
    if (!form.checkValidity()) {
      form.reportValidity();
      return;
    }
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await work(new FormData(form));
    } finally {
      button.disabled = false;
    }
  });
}

function badge(status) {
  return el("span", { class: `badge ${status.replace(" ", "-")}` }, status);
}

function dueText(task) {
  const parts = [];
  if (task.due_km !== null && task.due_km !== undefined) parts.push(`${num(task.due_km, 0)} km`);
  if (task.due_date) parts.push(task.due_date);
  return parts.join(" or by ");
}

/* ---------- login ---------- */

function initLogin() {
  const loginMessage = document.getElementById("login-message");
  onSubmit(document.getElementById("login-form"), loginMessage, async (data) => {
    const result = await api("/api/login", {
      json: { username: data.get("username"), password: data.get("password") },
    });
    if (result.ok) window.location.href = "/";
    else say(loginMessage, errorText(result, "Login failed."));
  });

  const registerMessage = document.getElementById("register-message");
  onSubmit(document.getElementById("register-form"), registerMessage, async (data) => {
    const credentials = { username: data.get("username"), password: data.get("password") };
    const created = await api("/api/register", {
      json: { ...credentials, full_name: data.get("full_name"), role: data.get("role") },
    });
    if (!created.ok) {
      say(registerMessage, errorText(created, "Could not create the account."));
      return;
    }
    const session = await api("/api/login", { json: credentials });
    if (session.ok) window.location.href = "/";
    else say(registerMessage, "Account created. Please log in.", "success");
  });
}

/* ---------- dashboard ---------- */

async function initDashboard() {
  const status = document.getElementById("dashboard-status");
  const [summary, monthly] = await Promise.all([api("/api/summary"), api("/api/reports/monthly")]);
  if (!summary.ok) {
    say(status, errorText(summary, "Could not load fleet data."));
    return;
  }
  const data = summary.data;
  text("stat-vehicles", data.vehicle_count);
  text("stat-spend", peso.format(data.total_cost));
  text("stat-efficiency", data.fleet_km_per_liter === null ? "—" : `${num(data.fleet_km_per_liter)} km/L`);
  text("stat-alerts", `${data.overdue} overdue · ${data.due_soon} due soon`);

  const rows = document.getElementById("vehicle-rows");
  rows.replaceChildren();
  if (data.vehicles.length === 0) {
    rows.append(el("tr", {}, el("td", { colspan: "7", class: "muted" }, "No vehicles yet.")));
  }
  for (const vehicle of data.vehicles) {
    rows.append(el("tr", {},
      el("td", {}, el("a", { href: `/vehicles/${vehicle.id}` }, vehicle.plate)),
      el("td", { class: "hide-sm" }, vehicle.vehicle_type),
      el("td", { class: "num" }, num(vehicle.odometer_km, 0)),
      el("td", { class: "num" }, num(vehicle.km_per_liter)),
      el("td", { class: "num" }, vehicle.cost_per_km === null ? "—" : peso.format(vehicle.cost_per_km)),
      el("td", { class: "num hide-sm" }, vehicle.fill_ups),
      el("td", { class: "num hide-sm" }, peso.format(vehicle.total_cost)),
    ));
  }

  const alerts = document.getElementById("alerts");
  alerts.replaceChildren();
  if (data.alerts.length === 0) {
    alerts.append(el("li", { class: "muted" }, "Nothing is due. Good job."));
  }
  for (const task of data.alerts) {
    alerts.append(el("li", {},
      badge(task.status),
      el("strong", {}, task.plate),
      el("span", {}, `${task.name} · due ${dueText(task)}`),
    ));
  }

  const monthlyRows = document.getElementById("monthly-rows");
  monthlyRows.replaceChildren();
  const months = monthly.ok ? monthly.data : [];
  if (months.length === 0) {
    monthlyRows.append(el("tr", {}, el("td", { colspan: "4", class: "muted" }, "No fuel logs yet.")));
  }
  for (const month of months) {
    monthlyRows.append(el("tr", {},
      el("td", {}, month.month),
      el("td", { class: "num" }, month.fill_ups),
      el("td", { class: "num" }, num(month.total_liters, 1)),
      el("td", { class: "num" }, peso.format(month.total_cost)),
    ));
  }
  say(status, "");

  const form = document.getElementById("vehicle-form");
  if (form) {
    const message = document.getElementById("vehicle-message");
    onSubmit(form, message, async (formData) => {
      const result = await api("/api/vehicles", {
        json: { plate: formData.get("plate"), vehicle_type: formData.get("vehicle_type") },
      });
      if (result.ok) window.location.reload();
      else say(message, errorText(result, "Could not add the vehicle."));
    });
  }
}

/* ---------- vehicle page ---------- */

async function initVehicle() {
  const vehicleId = document.body.dataset.vehicleId;
  const role = document.body.dataset.role;
  const status = document.getElementById("vehicle-status");
  const rows = document.getElementById("log-rows");
  const form = document.getElementById("log-form");

  async function loadLogs() {
    const result = await api(`/api/vehicles/${vehicleId}/fuel-logs`);
    if (!result.ok) {
      say(status, errorText(result, "Could not load fuel logs."));
      return;
    }
    say(status, "");
    rows.replaceChildren();
    if (result.data.length === 0) {
      rows.append(el("tr", {}, el("td", { colspan: "7", class: "muted" }, "No fuel logs yet. Add the first one below.")));
    }
    for (const log of result.data) {
      const remove = role === "owner"
        ? el("button", {
            type: "button",
            class: "small",
            "aria-label": `Delete the fuel log from ${log.log_date}`,
            onclick: async () => {
              if (!window.confirm(`Delete the fuel log from ${log.log_date}?`)) return;
              const removed = await api(`/api/fuel-logs/${log.id}`, { method: "DELETE" });
              if (removed.ok) loadLogs();
              else say(status, errorText(removed, "Could not delete the log."));
            },
          }, "Delete")
        : null;
      rows.append(el("tr", {},
        el("td", {}, log.log_date),
        el("td", { class: "num" }, num(log.odometer_km, 0)),
        el("td", { class: "num" }, num(log.liters, 1)),
        el("td", { class: "num" }, peso.format(log.cost)),
        el("td", { class: "num" }, num(log.km_per_liter)),
        el("td", { class: "num" }, log.cost_per_km === null ? "—" : peso.format(log.cost_per_km)),
        el("td", {}, remove),
      ));
    }
    if (form && result.data.length > 0) {
      const last = result.data[result.data.length - 1].odometer_km;
      form.elements.odometer_km.placeholder = `More than ${num(last, 0)}`;
    }
  }

  if (form) {
    form.elements.log_date.value = new Date().toISOString().slice(0, 10);
    const message = document.getElementById("log-message");
    onSubmit(form, message, async (data) => {
      const result = await api(`/api/vehicles/${vehicleId}/fuel-logs`, {
        json: {
          log_date: data.get("log_date"),
          odometer_km: data.get("odometer_km"),
          liters: data.get("liters"),
          cost: data.get("cost"),
        },
      });
      if (result.ok) {
        form.reset();
        form.elements.log_date.value = new Date().toISOString().slice(0, 10);
        say(message, "Fuel log saved.", "success");
        loadLogs();
      } else {
        say(message, errorText(result, "Could not save the fuel log."));
      }
    });
  }
  loadLogs();
}

/* ---------- maintenance ---------- */

async function initMaintenance() {
  const role = document.body.dataset.role;
  const canManage = role === "owner" || role === "mechanic";
  const status = document.getElementById("maintenance-status");
  const rows = document.getElementById("task-rows");
  const filter = document.getElementById("status-filter");
  let tasks = [];

  function render() {
    rows.replaceChildren();
    const shown = tasks.filter((task) => filter.value === "all" || task.status === filter.value);
    if (shown.length === 0) {
      rows.append(el("tr", {}, el("td", { colspan: "6", class: "muted" }, "No tasks match this filter.")));
    }
    for (const task of shown) {
      const done = canManage && task.status !== "done"
        ? el("button", {
            type: "button",
            class: "small",
            "aria-label": `Mark ${task.name} for ${task.plate} as done`,
            onclick: async () => {
              const result = await api(`/api/maintenance/${task.id}`, { method: "PUT", json: { done: true } });
              if (result.ok) load();
              else say(status, errorText(result, "Could not update the task."));
            },
          }, "Mark done")
        : null;
      rows.append(el("tr", {},
        el("td", {}, el("a", { href: `/vehicles/${task.vehicle_id}` }, task.plate)),
        el("td", {}, task.name),
        el("td", {}, dueText(task)),
        el("td", { class: "num" }, num(task.current_km, 0)),
        el("td", {}, badge(task.status)),
        el("td", {}, done),
      ));
    }
  }

  async function load() {
    const result = await api("/api/maintenance");
    if (!result.ok) {
      say(status, errorText(result, "Could not load maintenance tasks."));
      return;
    }
    say(status, "");
    tasks = result.data;
    render();
  }

  filter.addEventListener("change", render);

  const form = document.getElementById("task-form");
  if (form) {
    const select = document.getElementById("task-vehicle");
    const vehicles = await api("/api/vehicles");
    select.replaceChildren(el("option", { value: "" }, "Choose a vehicle"));
    if (vehicles.ok) {
      for (const vehicle of vehicles.data) {
        select.append(el("option", { value: vehicle.id }, `${vehicle.plate} (${vehicle.vehicle_type})`));
      }
    }
    const message = document.getElementById("task-message");
    onSubmit(form, message, async (data) => {
      const body = { vehicle_id: Number(data.get("vehicle_id")), name: data.get("name") };
      if (data.get("due_km")) body.due_km = data.get("due_km");
      if (data.get("due_date")) body.due_date = data.get("due_date");
      const result = await api("/api/maintenance", { json: body });
      if (result.ok) {
        form.reset();
        say(message, "Task added.", "success");
        load();
      } else {
        say(message, errorText(result, "Could not add the task."));
      }
    });
  }
  load();
}

async function initDashboardCards() {
  const status = document.getElementById("dashboard-status");
  const summary = await api("/api/summary");
  if (!summary.ok) {
    say(status, errorText(summary, "Could not load fleet data."));
    return;
  }
  const data = summary.data;
  text("stat-vehicles", data.vehicle_count);
  text("stat-spend", peso.format(data.total_cost));
  text("stat-efficiency", data.fleet_km_per_liter === null ? "—" : `${num(data.fleet_km_per_liter)} km/L`);
  text("stat-alerts", `${data.overdue} overdue · ${data.due_soon} due soon`);

  const alerts = document.getElementById("alerts");
  alerts.replaceChildren();
  if (data.alerts.length === 0) {
    alerts.append(el("li", { class: "muted" }, "Nothing is due. Good job."));
  }
  for (const task of data.alerts) {
    alerts.append(el("li", {},
      badge(task.status),
      el("strong", {}, task.plate),
      el("span", {}, `${task.name} · due ${dueText(task)}`),
    ));
  }
  const rows = document.getElementById("vehicle-rows");
  rows.replaceChildren();
  if (data.vehicles.length === 0) {
    rows.append(el("tr", {}, el("td", { colspan: "7", class: "muted" }, "No vehicles yet.")));
  }
  for (const vehicle of data.vehicles) {
    rows.append(el("tr", {},
      el("td", {}, el("a", { href: `/vehicles/${vehicle.id}` }, vehicle.plate)),
      el("td", { class: "hide-sm" }, vehicle.vehicle_type),
      el("td", { class: "num" }, num(vehicle.odometer_km, 0)),
      el("td", { class: "num" }, num(vehicle.km_per_liter)),
      el("td", { class: "num" }, vehicle.cost_per_km === null ? "—" : peso.format(vehicle.cost_per_km)),
      el("td", { class: "num hide-sm" }, vehicle.fill_ups),
      el("td", { class: "num hide-sm" }, peso.format(vehicle.total_cost)),
    ));
  }


  const monthly = await api("/api/reports/monthly");
  const monthlyRows = document.getElementById("monthly-rows");
  monthlyRows.replaceChildren();
  if (monthly.ok && monthly.data.length === 0) {
    monthlyRows.append(el("tr", {}, el("td", { colspan: "2", class: "muted" }, "No fuel logs yet.")));
  }
  for (const item of monthly.ok ? monthly.data : []) {
    monthlyRows.append(el("tr", {},
      el("td", {}, item.month),
      el("td", { class: "num" }, peso.format(item.cost)),
    ));
  }
}

/* ---------- start ---------- */

const logout = document.getElementById("logout");
if (logout) {
  logout.addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" });
    window.location.href = "/login";
  });
}

const starters = {
  login: initLogin,
  dashboard: initDashboardCards,
  vehicle: initVehicle,
  maintenance: initMaintenance,
};
const start = starters[document.body.dataset.page];
if (start) start();