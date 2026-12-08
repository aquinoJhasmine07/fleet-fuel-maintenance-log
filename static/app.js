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

function money(value) {
  return value === null || value === undefined ? "—" : peso.format(value);
}

function emptyRow(columns, message) {
  return el("tr", {}, el("td", { colspan: String(columns), class: "muted" }, message));
}

function kindBadge(kind) {
  return el("span", { class: `badge kind ${kind}` }, kind);
}

/* Fill a select with options, keeping the first (blank) option. */
function fillSelect(select, items, label) {
  const first = select.options[0];
  select.replaceChildren(first);
  for (const item of items) select.append(el("option", { value: item.id }, label(item)));
}

const today = () => new Date().toISOString().slice(0, 10);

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
      json: { ...credentials, full_name: data.get("full_name") },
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
  const role = document.body.dataset.role;
  const isOwner = role === "owner";
  const status = document.getElementById("dashboard-status");
  const [summary, monthly] = await Promise.all([api("/api/summary"), api("/api/reports/monthly")]);
  if (!summary.ok) {
    say(status, errorText(summary, "Could not load fleet data."));
    return;
  }
  const data = summary.data;
  text("stat-vehicles", data.vehicle_count);
  text("stat-spend", peso.format(data.all_expenses));
  text("stat-efficiency", data.fleet_km_per_liter === null ? "—" : `${num(data.fleet_km_per_liter)} km/L`);
  text("stat-alerts", `${data.overdue} overdue · ${data.due_soon} due soon`);
  if (isOwner) {
    text("stat-income", peso.format(data.income));
    text("stat-balance", peso.format(data.balance));
  }

  const rows = document.getElementById("vehicle-rows");
  rows.replaceChildren();
  if (data.vehicles.length === 0) {
    rows.append(emptyRow(8, isOwner ? "No vehicles yet. Add your first one below." : "No vehicles assigned to you yet."));
  }
  for (const vehicle of data.vehicles) {
    rows.append(el("tr", {},
      el("td", {}, el("a", { href: `/vehicles/${vehicle.id}` }, vehicle.plate)),
      el("td", { class: "hide-sm" }, vehicle.vehicle_type),
      el("td", { class: "hide-sm" }, vehicle.driver_name || "—"),
      el("td", { class: "num" }, num(vehicle.odometer_km, 0)),
      el("td", { class: "num" }, num(vehicle.km_per_liter)),
      el("td", { class: "num" }, money(vehicle.cost_per_km)),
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
    monthlyRows.append(emptyRow(isOwner ? 5 : 4, "No expenses yet."));
  }
  for (const item of months) {
    monthlyRows.append(el("tr", {},
      el("td", {}, item.month),
      el("td", { class: "num" }, peso.format(item.cost)),
      el("td", { class: "num" }, peso.format(item.service)),
      el("td", { class: "num" }, peso.format(item.expense)),
      isOwner ? el("td", { class: "num" }, peso.format(item.income)) : null,
    ));
  }
  say(status, "");

  const form = document.getElementById("vehicle-form");
  if (form) {
    const team = await api("/api/team");
    if (team.ok) {
      fillSelect(document.getElementById("vehicle-driver"),
        team.data.filter((member) => member.role === "driver"), (member) => member.full_name);
    }
    const message = document.getElementById("vehicle-message");
    onSubmit(form, message, async (formData) => {
      const body = {
        plate: formData.get("plate"),
        vehicle_type: formData.get("vehicle_type"),
        odometer_km: formData.get("odometer_km") || 0,
      };
      if (formData.get("driver_id")) body.driver_id = Number(formData.get("driver_id"));
      const result = await api("/api/vehicles", { json: body });
      if (result.ok) window.location.reload();
      else say(message, errorText(result, "Could not add the vehicle."));
    });
  }
}

/* ---------- vehicle page ---------- */

async function initVehicle() {
  const vehicleId = document.body.dataset.vehicleId;
  const role = document.body.dataset.role;
  const isOwner = role === "owner";
  const base = `/api/vehicles/${vehicleId}`;
  const status = document.getElementById("vehicle-status");
  const logForm = document.getElementById("log-form");

  function resetDate(form) {
    if (form) form.elements.log_date.value = today();
  }

  async function loadSummary() {
    const result = await api(`${base}/summary`);
    if (!result.ok) return;
    const data = result.data;
    text("v-odometer", `${num(data.odometer_km, 0)} km`);
    text("v-efficiency", data.avg_km_per_liter === null ? "—" : `${num(data.avg_km_per_liter)} km/L`);
    text("v-cost", peso.format(data.total_cost));
    text("v-costkm", money(data.all_in_cost_per_km));
    if (isOwner) {
      text("v-income", peso.format(data.income));
      text("v-balance", peso.format(data.balance));
    }
    const drops = document.getElementById("v-drops");
    say(drops, data.efficiency_drops > 0
      ? `Fuel economy dropped on ${data.efficiency_drops} fill-up${data.efficiency_drops > 1 ? "s" : ""} (more than 15% below average). Check tires, air filter and driving habits.`
      : "");
  }

  async function loadLogs() {
    const rows = document.getElementById("log-rows");
    const result = await api(`${base}/fuel-logs`);
    if (!result.ok) {
      say(status, errorText(result, "Could not load fuel logs."));
      return;
    }
    say(status, "");
    rows.replaceChildren();
    if (result.data.length === 0) {
      rows.append(emptyRow(10, "No fuel logs yet. Add the first one below."));
    }
    for (const log of result.data) {
      const remove = isOwner
        ? el("button", {
            type: "button",
            class: "small",
            "aria-label": `Delete the fuel log from ${log.log_date}`,
            onclick: async () => {
              if (!window.confirm(`Delete the fuel log from ${log.log_date}?`)) return;
              const removed = await api(`/api/fuel-logs/${log.id}`, { method: "DELETE" });
              if (removed.ok) refresh();
              else say(status, errorText(removed, "Could not delete the log."));
            },
          }, "Delete")
        : null;
      const economy = el("td", { class: "num" }, num(log.km_per_liter),
        log.dropped ? el("span", { class: "badge overdue low", title: "More than 15% below the average" }, "low") : null);
      rows.append(el("tr", {},
        el("td", {}, log.log_date),
        el("td", { class: "hide-sm" }, log.station || "—"),
        el("td", { class: "num" }, num(log.odometer_km, 0)),
        el("td", { class: "num" }, num(log.liters, 1)),
        el("td", { class: "num hide-sm" }, money(log.price_per_l)),
        el("td", { class: "num" }, peso.format(log.cost)),
        economy,
        el("td", { class: "num hide-sm" }, money(log.cost_per_km)),
        el("td", { class: "hide-sm" }, log.logged_by || "—"),
        el("td", {}, remove),
      ));
    }
    if (logForm && result.data.length > 0) {
      const last = result.data[result.data.length - 1].odometer_km;
      logForm.elements.odometer_km.placeholder = `More than ${num(last, 0)}`;
    }
  }

  async function loadServices() {
    const rows = document.getElementById("service-rows");
    const result = await api(`${base}/services`);
    rows.replaceChildren();
    if (!result.ok || result.data.length === 0) {
      rows.append(emptyRow(6, "No services logged yet."));
      return;
    }
    for (const item of result.data) {
      rows.append(el("tr", {},
        el("td", {}, item.log_date),
        el("td", {}, item.description),
        el("td", { class: "hide-sm" }, item.place || "—"),
        el("td", { class: "num" }, num(item.odometer_km, 0)),
        el("td", { class: "num" }, peso.format(item.cost)),
        el("td", { class: "hide-sm" }, item.logged_by || "—"),
      ));
    }
  }

  async function loadReminders() {
    const list = document.getElementById("reminder-list");
    const result = await api(`/api/maintenance?vehicle_id=${vehicleId}`);
    list.replaceChildren();
    if (!result.ok || result.data.length === 0) {
      list.append(el("li", { class: "muted" }, "No reminders for this vehicle."));
      return;
    }
    for (const task of result.data) {
      list.append(el("li", {},
        badge(task.status),
        kindBadge(task.kind),
        el("span", {}, `${task.name} · due ${dueText(task)}`),
      ));
    }
  }

  async function loadEntries() {
    const rows = document.getElementById("entry-rows");
    const result = await api(`${base}/entries`);
    rows.replaceChildren();
    if (!result.ok || result.data.length === 0) {
      rows.append(emptyRow(5, "No income or other expenses yet."));
      return;
    }
    for (const item of result.data) {
      rows.append(el("tr", {},
        el("td", {}, item.log_date),
        el("td", {}, item.entry_type),
        el("td", {}, item.category),
        el("td", { class: "hide-sm" }, item.note || "—"),
        el("td", { class: "num" }, peso.format(item.amount)),
      ));
    }
  }

  async function loadTimeline() {
    const list = document.getElementById("timeline");
    const result = await api(`${base}/timeline`);
    list.replaceChildren();
    if (!result.ok || result.data.length === 0) {
      list.append(el("li", { class: "muted" }, "Nothing logged yet."));
      return;
    }
    for (const item of result.data) {
      const who = item.logged_by ? ` (by ${item.logged_by})` : "";
      list.append(el("li", {},
        el("span", { class: "when" }, item.date),
        el("span", { class: "what" }, `${item.kind}: ${item.text}${who}`),
        el("span", { class: `amount ${item.amount < 0 ? "out" : "in"}` }, peso.format(item.amount)),
      ));
    }
  }

  function refresh() {
    const jobs = [loadSummary(), loadLogs(), loadServices(), loadReminders()];
    if (isOwner) jobs.push(loadEntries(), loadTimeline());
    return Promise.all(jobs);
  }

  /* A form that posts JSON to the API, then reloads everything on the page. */
  function wireForm(formId, messageId, path, toBody, savedText) {
    const form = document.getElementById(formId);
    if (!form) return;
    resetDate(form);
    const message = document.getElementById(messageId);
    onSubmit(form, message, async (data) => {
      const result = await api(`${base}/${path}`, { json: toBody(data) });
      if (result.ok) {
        form.reset();
        resetDate(form);
        say(message, savedText, "success");
        refresh();
      } else {
        say(message, errorText(result, "Could not save. Check the form and try again."));
      }
    });
  }

  wireForm("log-form", "log-message", "fuel-logs", (data) => ({
    log_date: data.get("log_date"),
    odometer_km: data.get("odometer_km"),
    liters: data.get("liters"),
    cost: data.get("cost"),
    station: data.get("station"),
  }), "Fuel log saved.");

  wireForm("service-form", "service-message", "services", (data) => ({
    log_date: data.get("log_date"),
    odometer_km: data.get("odometer_km"),
    description: data.get("description"),
    cost: data.get("cost"),
    place: data.get("place"),
  }), "Service saved.");

  wireForm("entry-form", "entry-message", "entries", (data) => ({
    log_date: data.get("log_date"),
    entry_type: data.get("entry_type"),
    category: data.get("category"),
    amount: data.get("amount"),
    note: data.get("note"),
  }), "Entry saved.");

  const assign = document.getElementById("assign-form");
  if (assign) {
    const select = document.getElementById("assign-driver");
    const [team, vehicle] = await Promise.all([api("/api/team"), api("/api/vehicles")]);
    if (team.ok) {
      fillSelect(select, team.data.filter((member) => member.role === "driver"), (member) => member.full_name);
    }
    const mine = vehicle.ok ? vehicle.data.find((item) => String(item.id) === vehicleId) : null;
    if (mine && mine.driver_id) select.value = String(mine.driver_id);
    const message = document.getElementById("assign-message");
    onSubmit(assign, message, async (data) => {
      const driver = data.get("driver_id");
      const result = await api(base, { method: "PUT", json: { driver_id: driver ? Number(driver) : null } });
      say(message, result.ok ? "Driver saved." : errorText(result, "Could not save the driver."),
        result.ok ? "success" : "error");
    });
  }

  refresh();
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
      rows.append(emptyRow(7, "No tasks match this filter."));
    }
    for (const task of shown) {
      // Only the owner closes out paperwork such as LTO registration and insurance.
      const mayClose = canManage && task.status !== "done" && (role === "owner" || task.kind !== "paperwork");
      const done = mayClose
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
        el("td", { class: "hide-sm" }, kindBadge(task.kind)),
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
      const body = {
        vehicle_id: Number(data.get("vehicle_id")),
        name: data.get("name"),
        kind: data.get("kind") || "maintenance",
      };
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

/* ---------- team ---------- */

async function initTeam() {
  const status = document.getElementById("team-status");
  const rows = document.getElementById("team-rows");

  async function load() {
    const result = await api("/api/team");
    if (!result.ok) {
      say(status, errorText(result, "Could not load your team."));
      return;
    }
    say(status, "");
    rows.replaceChildren();
    if (result.data.length === 0) {
      rows.append(emptyRow(5, "No team members yet. Add a driver or mechanic below."));
    }
    for (const member of result.data) {
      rows.append(el("tr", {},
        el("td", {}, member.full_name),
        el("td", {}, member.username),
        el("td", {}, member.role),
        el("td", { class: "num" }, member.role === "driver" ? member.vehicle_count : "—"),
        el("td", {}, el("button", {
          type: "button",
          class: "small",
          "aria-label": `Remove ${member.full_name}`,
          onclick: async () => {
            if (!window.confirm(`Remove ${member.full_name}? Their past logs stay.`)) return;
            const removed = await api(`/api/team/${member.id}`, { method: "DELETE" });
            if (removed.ok) load();
            else say(status, errorText(removed, "Could not remove this person."));
          },
        }, "Remove")),
      ));
    }
  }

  const form = document.getElementById("team-form");
  const message = document.getElementById("team-message");
  onSubmit(form, message, async (data) => {
    const result = await api("/api/team", {
      json: {
        full_name: data.get("full_name"),
        username: data.get("username"),
        password: data.get("password"),
        role: data.get("role"),
      },
    });
    if (result.ok) {
      form.reset();
      say(message, "Team member added.", "success");
      load();
    } else {
      say(message, errorText(result, "Could not add this person."));
    }
  });
  load();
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
  dashboard: initDashboard,
  vehicle: initVehicle,
  maintenance: initMaintenance,
  team: initTeam,
};
const start = starters[document.body.dataset.page];
if (start) start();
