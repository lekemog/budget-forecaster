const $ = (id) => document.getElementById(id);
const eur = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const pct = (x) => `${Math.round(x * 100)}%`;
const C = { ink: "#1B2A3A", soft: "#5A6B7C", teal: "#2B7A78", tealSoft: "#9CC9C4", plum: "#7A3E65", line: "#CCD6DF", red: "#A8322D" };

const state = { csv: null, fileName: null, oneOffs: [], catChanges: {}, categories: [] };
let fanChart, flowChart, timer;

Chart.defaults.font.family = "Figtree, system-ui, sans-serif";
Chart.defaults.color = C.soft;

function payload() {
  const goal = parseFloat($("goal").value);
  return {
    csv: state.csv,
    horizon: parseInt($("horizon").value, 10),
    starting_balance: parseFloat($("balance").value) || 0,
    income_change_pct: parseFloat($("income").value),
    inflation_pct: parseFloat($("infl").value),
    savings_goal: Number.isFinite(goal) ? goal : null,
    category_changes: state.catChanges,
    one_offs: state.oneOffs.map((o) => ({ month: o.month, amount: -Math.abs(o.amount), label: o.label })),
  };
}

function schedule() { clearTimeout(timer); timer = setTimeout(analyse, 250); }

async function analyse() {
  const results = document.querySelector(".results");
  results.classList.add("loading");
  $("error").hidden = true;
  try {
    const r = await fetch("/api/analyse", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload()) });
    const body = await r.json();
    if (!r.ok) throw new Error(body.detail?.[0]?.msg || body.detail || "The forecast couldn't be calculated.");
    render(body);
  } catch (e) {
    $("error").textContent = `${e.message} Check the file has date and amount columns, then try again.`;
    $("error").hidden = false;
  } finally {
    results.classList.remove("loading");
  }
}

function render(d) {
  const s = d.summary, n = d.months.length, ds = d.dataset;
  $("dataset").textContent = `${ds.source === "sample" ? "Sample data" : state.fileName} · ${ds.transactions.toLocaleString()} transactions · ${ds.first} to ${ds.last}`;

  $("answer-lead").textContent = `By ${monthName(d.months[n - 1])}, you'll most likely have`;
  const fig = $("answer-figure");
  fig.textContent = eur.format(s.expected_end_balance);
  fig.classList.toggle("neg", s.expected_end_balance < 0);
  $("answer-range").textContent = `In 9 out of 10 simulations you end between ${eur.format(s.end_balance_p5)} and ${eur.format(s.end_balance_p95)}.` +
    (s.median_first_overdrawn_month ? ` Most simulations go overdrawn by ${monthName(s.median_first_overdrawn_month)}.` : "");

  setFact("f-over", pct(s.prob_overdrawn), s.prob_overdrawn > 0.2 ? "warn" : s.prob_overdrawn < 0.05 ? "good" : "");
  setFact("f-goal", s.prob_goal == null ? "–" : pct(s.prob_goal), s.prob_goal >= 0.7 ? "good" : s.prob_goal < 0.3 ? "warn" : "");
  setFact("f-net", eur.format(s.avg_monthly_net), s.avg_monthly_net < 0 ? "warn" : "good");

  drawFan(d);
  drawFlows(d);
  drawTable(d);
  buildCategoryInputs(d.categories);
  fillMonthSelect(d.months);
}

function setFact(id, text, cls) { const el = $(id); el.textContent = text; el.className = cls; }
function monthName(p) { const [y, m] = p.split("-"); return new Date(+y, +m - 1).toLocaleString("en-IE", { month: "long", year: "numeric" }); }
function shortMonth(p) { const [y, m] = p.split("-"); return new Date(+y, +m - 1).toLocaleString("en-IE", { month: "short", year: "2-digit" }); }

function drawFan(d) {
  const b = d.balance, labels = ["Now", ...d.months.map(shortMonth)], start = payload().starting_balance;
  const w = (arr) => [start, ...arr];
  const goal = payload().savings_goal;
  const data = {
    labels,
    datasets: [
      { label: "95th percentile", data: w(b.p95), borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: "rgba(156,201,196,.45)" },
      { label: "75th", data: w(b.p75), borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: "rgba(43,122,120,.38)" },
      { label: "25th", data: w(b.p25), borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: "rgba(156,201,196,.45)" },
      { label: "5th percentile", data: w(b.p5), borderWidth: 0, pointRadius: 0, fill: false },
      { label: "Median", data: w(b.p50), borderColor: C.ink, borderWidth: 2.5, pointRadius: 0, fill: false, tension: .25 },
      ...(goal != null ? [{ label: "Goal", data: labels.map(() => goal), borderColor: C.plum, borderDash: [6, 5], borderWidth: 1.5, pointRadius: 0, fill: false }] : []),
    ],
  };
  const opts = baseOpts();
  opts.plugins.tooltip = { mode: "index", intersect: false, filter: (i) => ["Median", "5th percentile", "95th percentile", "Goal"].includes(i.dataset.label),
    callbacks: { label: (c) => `${c.dataset.label}: ${eur.format(c.parsed.y)}` } };
  opts.scales.y.grid = { color: (ctx) => (ctx.tick.value === 0 ? C.red : "#EEF2F5"), lineWidth: (ctx) => (ctx.tick.value === 0 ? 1.5 : 1) };
  fanChart = upsert(fanChart, "fan", "line", data, opts);
}

function drawFlows(d) {
  const h = d.history, inc = d.categories.find((c) => c.is_income);
  const spendF = d.months.map((_, i) => d.categories.filter((c) => !c.is_income).reduce((a, c) => a + c.forecast[i], 0));
  const labels = [...h.months, ...d.months].map(shortMonth);
  const pad = (arr, before) => [...Array(before).fill(null), ...arr];
  const nh = h.months.length;
  const data = {
    labels,
    datasets: [
      { label: "Income", data: [...h.income, ...Array(d.months.length).fill(null)], borderColor: C.teal, pointRadius: 0, borderWidth: 2 },
      { label: "Income (forecast)", data: pad([h.income[nh - 1], ...(inc ? inc.forecast : [])], nh - 1), borderColor: C.teal, borderDash: [5, 4], pointRadius: 0, borderWidth: 2 },
      { label: "Spending", data: [...h.spending, ...Array(d.months.length).fill(null)], borderColor: C.plum, pointRadius: 0, borderWidth: 2 },
      { label: "Spending (forecast)", data: pad([h.spending[nh - 1], ...spendF], nh - 1), borderColor: C.plum, borderDash: [5, 4], pointRadius: 0, borderWidth: 2 },
    ],
  };
  const opts = baseOpts();
  opts.plugins.legend = { display: true, position: "bottom", labels: { boxWidth: 18, boxHeight: 2 } };
  opts.plugins.tooltip = { mode: "index", intersect: false, callbacks: { label: (c) => c.parsed.y == null ? null : `${c.dataset.label}: ${eur.format(c.parsed.y)}` } };
  flowChart = upsert(flowChart, "flows", "line", data, opts);
}

function baseOpts() {
  return {
    responsive: true, maintainAspectRatio: false, animation: matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 300 },
    interaction: { mode: "index", intersect: false },
    plugins: { legend: { display: false } },
    scales: {
      x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 14 } },
      y: { grid: { color: "#EEF2F5" }, ticks: { callback: (v) => eur.format(v) } },
    },
  };
}

function upsert(chart, id, type, data, options) {
  if (chart) { chart.data = data; chart.options = options; chart.update(); return chart; }
  return new Chart($(id), { type, data, options });
}

function sparkline(values, color) {
  const w = 90, h = 26, min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * w},${h - 2 - ((v - min) / span) * (h - 4)}`).join(" ");
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline fill="none" stroke="${color}" stroke-width="1.6" points="${pts}"/></svg>`;
}

function drawTable(d) {
  const rows = [...d.categories].sort((a, b) => (b.is_income - a.is_income) || b.monthly_avg_forecast - a.monthly_avg_forecast);
  $("cat-rows").innerHTML = rows.map((c) => {
    const delta = c.monthly_avg_forecast - c.monthly_avg_last6;
    const rel = c.monthly_avg_last6 ? delta / c.monthly_avg_last6 : 0;
    const cls = Math.abs(rel) < 0.03 ? "" : (delta > 0) !== c.is_income ? "up" : "down";
    const series = [...c.history.slice(-18), ...c.forecast];
    return `<tr class="${c.is_income ? "income" : ""}">
      <td>${esc(c.name)}</td>
      <td class="num">${eur.format(c.monthly_avg_last6)}</td>
      <td class="num ${cls}">${eur.format(c.monthly_avg_forecast)}</td>
      <td>${sparkline(series, c.is_income ? C.teal : C.plum)}</td>
      <td>${esc(c.model)}</td>
      <td class="num">${eur.format(c.mae)}</td></tr>`;
  }).join("");
}

function buildCategoryInputs(cats) {
  const names = cats.filter((c) => !c.is_income).map((c) => c.name);
  if (names.join() === state.categories.join()) return;
  state.categories = names;
  state.catChanges = {};
  $("cat-adjust").innerHTML = names.map((n) => `<label>${esc(n)} <input type="number" step="5" value="0" data-cat="${esc(n)}" aria-label="${esc(n)} change in percent"></label>`).join("") +
    `<p class="hint">Percent change, e.g. −20 to cut a fifth.</p>`;
  $("cat-adjust").querySelectorAll("input").forEach((el) => el.addEventListener("input", () => {
    const v = parseFloat(el.value);
    if (Number.isFinite(v) && v !== 0) state.catChanges[el.dataset.cat] = v; else delete state.catChanges[el.dataset.cat];
    schedule();
  }));
}

function fillMonthSelect(months) {
  const sel = $("oo-month"), cur = sel.value;
  sel.innerHTML = months.map((m, i) => `<option value="${i + 1}">${shortMonth(m)}</option>`).join("");
  if (cur && cur <= months.length) sel.value = cur;
  renderOneOffs(months);
}

function renderOneOffs(months) {
  $("oneoffs").innerHTML = state.oneOffs.map((o, i) => `<li><span>${esc(o.label || "One-off")} · ${eur.format(o.amount)} in ${months[o.month - 1] ? shortMonth(months[o.month - 1]) : "month " + o.month}</span>
    <button type="button" data-i="${i}" aria-label="Remove ${esc(o.label || "one-off")}">Remove</button></li>`).join("");
  $("oneoffs").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => { state.oneOffs.splice(+b.dataset.i, 1); schedule(); }));
}

function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

$("oneoff-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const amount = parseFloat($("oo-amount").value);
  if (!Number.isFinite(amount) || amount === 0) { $("oo-amount").focus(); return; }
  state.oneOffs.push({ label: $("oo-label").value.trim(), amount: Math.abs(amount), month: parseInt($("oo-month").value, 10) || 1 });
  $("oo-label").value = ""; $("oo-amount").value = "";
  schedule();
});

$("file").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  state.csv = await f.text();
  state.fileName = f.name;
  state.categories = [];
  analyse();
});
$("use-sample").addEventListener("click", () => { state.csv = null; state.fileName = null; state.categories = []; $("file").value = ""; analyse(); });

$("income").addEventListener("input", (e) => { $("income-out").textContent = `${e.target.value > 0 ? "+" : ""}${e.target.value}%`; schedule(); });
$("infl").addEventListener("input", (e) => { $("infl-out").textContent = `${e.target.value}%`; schedule(); });
["balance", "goal", "horizon"].forEach((id) => $(id).addEventListener("input", schedule));

analyse();
