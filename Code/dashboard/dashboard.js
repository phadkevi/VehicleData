const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
const decimalFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
const $ = (selector) => document.querySelector(selector);
let refreshInProgress = false;
let toastTimer;

function formatCount(value) {
  return value == null ? "--" : numberFormat.format(value);
}

function formatMetric(value, digits = 1) {
  if (value == null || !Number.isFinite(Number(value))) return "--";
  return (digits === 0 ? numberFormat : decimalFormat).format(Number(value));
}

function formatTime(value) {
  if (!value) return "--";
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? "--"
    : new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(date);
}

function timeAgo(value) {
  if (!value) return "NO EVENTS YET";
  const seconds = Math.max(0, Math.floor((Date.now() - new Date(value).valueOf()) / 1000));
  if (seconds < 5) return "JUST NOW";
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m ago`;
}

function setError(message) {
  const toast = $("#error-toast");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 7000);
}

function setConnection(connected, label) {
  const state = $("#connection-state");
  state.classList.toggle("is-error", !connected);
  $("#connection-label").textContent = label;
}

function appendCell(row, value, className = "") {
  const cell = document.createElement("td");
  if (className) cell.className = className;
  cell.textContent = value == null || value === "" ? "--" : String(value);
  row.append(cell);
  return cell;
}

function renderTelemetry(rows) {
  const body = $("#telemetry-rows");
  body.replaceChildren();
  $("#recent-count").textContent = `${rows.length} EVENTS`;
  if (!rows.length) {
    const row = body.insertRow();
    const cell = row.insertCell();
    cell.className = "empty-state";
    cell.colSpan = 6;
    cell.textContent = "Waiting for telemetry records…";
    $("#latest-offset").textContent = "No source offset yet";
    return;
  }

  for (const event of rows) {
    const row = body.insertRow();
    appendCell(row, formatTime(event.ingested_at), "time-cell");
    appendCell(row, event.device_id, "device-cell");
    appendCell(row, formatMetric(event.rpm));
    appendCell(row, `${formatMetric(event.temp_c)}°`);
    appendCell(row, formatMetric(event.vibration, 2));
    const status = appendCell(row, event.status, "event-state");
    status.title = `${event.source_topic}[${event.source_partition}] @ ${event.source_offset}`;
  }
  const latest = rows[0];
  $("#latest-offset").textContent = `${latest.source_topic}[${latest.source_partition}] · offset ${latest.source_offset}`;
}

function renderActivity(points) {
  const totals = new Array(60).fill(0);
  const now = new Date();
  const minuteStart = new Date(now);
  minuteStart.setSeconds(0, 0);
  for (const point of points) {
    const bucket = new Date(point.bucket);
    const age = Math.floor((minuteStart.valueOf() - bucket.valueOf()) / 60000);
    if (age >= 0 && age < 60) totals[59 - age] += Number(point.events);
  }

  const max = Math.max(1, ...totals);
  const mid = Math.ceil(max / 2);
  $("#chart-max").textContent = formatCount(max);
  $("#chart-mid").textContent = formatCount(mid);
  const width = 900;
  const height = 138;
  const coords = totals.map((total, index) => {
    const x = (index / (totals.length - 1)) * width;
    const y = height - (total / max) * (height - 12) - 3;
    return [x, y];
  });
  const line = coords.map(([x, y], index) => `${index ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const area = `${line} L${width} ${height} L0 ${height} Z`;
  $("#chart-line").setAttribute("d", line);
  $("#chart-area").setAttribute("d", area);
}

function renderOverview(data) {
  const telemetry = data.telemetry;
  const observations = data.observations;
  $("#telemetry-count").textContent = telemetry.available ? formatCount(telemetry.estimated_rows) : "NOT SET UP";
  $("#observation-count").textContent = observations.available ? formatCount(observations.estimated_rows) : "NOT LOADED";
  $("#vehicle-trip-count").textContent = observations.available ? "VEHICLE / TRIP FILTERS" : "--";

  const recentEvents = telemetry.recent_events || [];
  const latest = recentEvents[0];
  $("#last-event-age").textContent = latest ? timeAgo(latest.ingested_at) : "NO EVENTS YET";
  $("#last-device").textContent = latest ? latest.device_id : "Waiting for first event";
  const ageSeconds = latest ? (Date.now() - new Date(latest.ingested_at).valueOf()) / 1000 : Infinity;
  const active = ageSeconds < 30;
  const flow = $("#flow-status");
  flow.textContent = active ? "RECEIVING" : "QUIET";
  flow.classList.toggle("is-live", active);
  $("#updated-at").textContent = `UPDATED ${formatTime(data.checked_at)}`;
  $("#footer-time").textContent = formatTime(data.checked_at);
  renderTelemetry(recentEvents);
  renderActivity(telemetry.minute_activity || []);
}

function renderObservations(data) {
  const body = $("#observation-rows");
  body.replaceChildren();
  if (!data.available) {
    const row = body.insertRow();
    const cell = row.insertCell();
    cell.className = "empty-state";
    cell.colSpan = 6;
    cell.textContent = "CSV observations have not been loaded yet.";
    $("#archive-result-count").textContent = "NO TABLE";
    return;
  }
  if (!data.rows.length) {
    const row = body.insertRow();
    const cell = row.insertCell();
    cell.className = "empty-state";
    cell.colSpan = 6;
    cell.textContent = "No CSV rows match these filters.";
    $("#archive-result-count").textContent = "0 ROWS";
    return;
  }

  for (const record of data.rows) {
    const row = body.insertRow();
    appendCell(row, formatCount(record.source_row_number), "offset-cell");
    appendCell(row, `${record.vehicle_id} / ${record.trip_id}`, "device-cell");
    appendCell(row, formatCount(record.timestamp_ms), "time-cell");
    appendCell(row, record.speed_limit_label || (record.vehicle_speed_kmh == null ? "--" : `${formatMetric(record.vehicle_speed_kmh)} km/h`));
    appendCell(row, formatMetric(record.engine_rpm, 0));
    const tags = appendCell(row, "");
    if (record.focus_point_types?.length) {
      const list = document.createElement("span");
      list.className = "tag-list";
      for (const tag of record.focus_point_types.slice(0, 3)) {
        const item = document.createElement("span");
        item.textContent = tag;
        list.append(item);
      }
      tags.replaceChildren(list);
    } else {
      tags.textContent = "--";
    }
  }
  $("#archive-result-count").textContent = `${data.rows.length} ROWS SHOWN`;
}

function filterQuery() {
  const params = new URLSearchParams({ limit: "30" });
  const vehicle = $("#vehicle-filter").value.trim();
  const trip = $("#trip-filter").value.trim();
  if (vehicle) params.set("vehicle_id", vehicle);
  if (trip) params.set("trip_id", trip);
  return params;
}

async function refreshDashboard() {
  if (refreshInProgress) return;
  refreshInProgress = true;
  const button = $("#refresh-button");
  button.classList.add("is-loading");
  try {
    const [overviewResponse, observationResponse] = await Promise.all([
      fetch("/api/overview", { cache: "no-store" }),
      fetch(`/api/observations?${filterQuery()}`, { cache: "no-store" }),
    ]);
    if (!overviewResponse.ok) throw new Error("PostgreSQL is unavailable. Check that the database is running.");
    if (!observationResponse.ok) throw new Error("Could not load CSV observation samples.");
    const [overview, observations] = await Promise.all([overviewResponse.json(), observationResponse.json()]);
    renderOverview(overview);
    renderObservations(observations);
    setConnection(true, "PostgreSQL connected");
  } catch (error) {
    setConnection(false, "Database offline");
    setError(error.message || "Dashboard refresh failed.");
  } finally {
    refreshInProgress = false;
    button.classList.remove("is-loading");
  }
}

$("#refresh-button").addEventListener("click", refreshDashboard);
$("#observation-filter").addEventListener("submit", (event) => {
  event.preventDefault();
  refreshDashboard();
});
$("#clear-filter").addEventListener("click", () => {
  $("#vehicle-filter").value = "";
  $("#trip-filter").value = "";
  refreshDashboard();
});

refreshDashboard();
setInterval(refreshDashboard, 5000);
