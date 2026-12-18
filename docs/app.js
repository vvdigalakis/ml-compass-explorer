"use strict";
const $ = (id) => document.getElementById(id);
const D = compassData;
const lessons = {
  basic: "Cost and model switches",
  figure: "Figure 1 weights",
  limit: "When the budget stops helping",
  floors: "Tighter capability floors",
  regret: "Catalogue and rule regret",
  technology: "A different frontier",
};
const paper = {
  S2: "High cost sensitivity",
  S0: "Utility only",
  S1: "Low cost sensitivity",
  S3: "C1 floor",
  S4: "C1 floor and budget",
  S3_other: "C2 floor",
  S3_both: "Both floors",
};
const theory = {
  a: "Frontier weight a₁",
  b: "Curvature b",
  c0: "Frontier level c₀",
  d: "Cost exponent d",
};
const limits = { a: [0.01, 0.99], b: [1.1, 8], c0: [0.1, 3], d: [0.1, 0.9] };
const state = {};
let models = [],
  names = [],
  contexts = [],
  unit = "",
  s,
  mode,
  preset,
  filter,
  axis,
  range,
  labels,
  scheduled,
  quantity,
  latest,
  context,
  mapAxes,
  loadId = 0;
const el = (tag, body, attributes = "") => "<" + tag + " " + attributes + ">" + body + "</" + tag + ">";
const num = (x, n = 4) => (Number.isFinite(x) ? x.toFixed(n) : "—");
const opts = (entries, v) =>
  entries
    .map(
      ([key, text]) =>
        '<option value="' +
        esc(key) +
        '" ' +
        (key === v ? "selected" : "") +
        ">" +
        esc(text) +
        "</option>",
    )
    .join("");
function select(id, label, entries, v, inline = false) {
  return (
    '<label class="' +
    (inline ? "inline" : "") +
    '">' +
    esc(label) +
    '<select id="' +
    id +
    '">' +
    opts(entries, v) +
    "</select></label>"
  );
}
function table(headers, rows, cls = "scroll") {
  return (
    '<div class="' +
    cls +
    '" tabindex="0"><table><thead><tr>' +
    headers.map((h) => el("th", esc(h))).join("") +
    "</tr></thead><tbody>" +
    rows.join("") +
    "</tbody></table></div>"
  );
}
function row(cells, cls = "") {
  return '<tr class="' + cls + '">' + cells.map((x) => el("td", esc(x))).join("") + "</tr>";
}
function meter(x, best = false) {
  return (
    '<td class="' +
    (best ? "winner" : "") +
    '"><span class="meter"><i style="width:' +
    x * 100 +
    '%"></i></span>' +
    num(x, 2) +
    "</td>"
  );
}
function menu() {
  if (mode === "demo") {
    $("catalogue").innerHTML =
      el(
        "div",
        ["A", "B"]
          .map((tier) => {
            const group = models.filter((m) => m.id.startsWith(tier));
            const values = group.map((m) => [...m.x, (m.x[0] + m.x[1]) / 2]);
            return (
              '<div class="menu"><h3>Tier ' +
              tier +
              "<span>" +
              num(group[0].cost, 2) +
              " credits per request</span></h3>" +
              table(
                ["Model", ...names, "Average"],
                group.map(
                  (m, i) =>
                    "<tr><td>" +
                    m.id +
                    "</td>" +
                    values[i]
                      .map((v, j) => meter(v, v === Math.max(...values.map((q) => q[j]))))
                      .join("") +
                    "</tr>",
                ),
                "",
              ) +
              "</div>"
            );
          })
          .join(""),
        'class="grid"',
      ) +
      '<small style="margin-top:10px">Each tier has two specialists and a balanced model. Bold scores lead their column within the tier.</small>';
  } else {
    const group = models
      .filter((m) => filter < 0 || D.prices[filter] === m.cost)
      .sort((a, b) => a.cost - b.cost || b.x[0] - a.x[0]);
    $("catalogue").innerHTML =
      select(
        "price",
        "Browse by price",
        [
          ["-1", "All " + models.length + " models"],
          ...D.prices.map((c, i) => [String(i), "USD " + num(c * D.scale, 2) + " / 10,000 queries"]),
        ],
        String(filter),
        true,
      ) +
      table(
        ["Model", "C1", "C2", "Normalized cost", "USD / 10k"],
        group.map(
          (m) =>
            "<tr><td>" +
            esc(m.id) +
            "</td>" +
            meter(m.x[0]) +
            meter(m.x[1]) +
            "<td>" +
            num(m.cost, 5) +
            "</td><td>" +
            num(m.cost * D.scale, 2) +
            "</td></tr>",
        ),
      ) +
      "<small>Prices use the paper’s reference costs. Browsing a tier filters this table and the frontier view only.</small>";
    $("price").onchange = (e) => {
      filter = Number(e.target.value);
      menu();
      frontier();
    };
  }
}
function frontier() {
  const panel = $("frontier");
  if (panel.hidden) return;
  panel.querySelector("summary").textContent = panel.open ? "Hide frontier" : "Show frontier";
  if (panel.open) $("frontPlots").innerHTML = Charts.frontier(models, s, names, filter);
}
$("frontier").ontoggle = frontier;
function chooseSource(key) {
  ++loadId;
  clearTimeout(scheduled);
  mode = key;
  filter = -1;
  latest = null;
  $("frontier").open = false;
  $("frontier").hidden = mode === "csv";
  $("frontPlots").replaceChildren();
  $("analysis").hidden = mode === "csv";
  $("catalogue").replaceChildren();
  $("evidence").replaceChildren();
  document
    .querySelectorAll("[data-mode]")
    .forEach((btn) => btn.setAttribute("aria-pressed", btn.dataset.mode === mode));
  if (mode === "csv") {
    upload();
    return;
  }
  const health = mode === "health";
  models = health ? D.models : D.demo;
  unit = health ? "normalized cost" : "credits per request";
  names = health ? ["Benchmark performance", "Language"] : ["Accuracy", "Clarity"];
  contexts = health ? D.contexts : [];
  const intro = health
    ? "Choose a model for a healthcare chat service. HealthBench evaluates how well answers meet each question’s requirements."
    : "Your support team needs one model to answer customer questions. Compare the six fictional models on two scores from 0 to 1.";
  const defs = health
    ? [
        "Following instructions, using tools and reasoning.",
        "Reading complexity and vocabulary variety. Higher means more complex.",
      ]
    : ["Does the response solve the customer’s problem?", "Can the customer follow the explanation?"];
  $("intro").innerHTML =
    el("p", intro) +
    el(
      "div",
      names.map((n, j) => el("div", el("strong", "C" + (j + 1) + " · " + n) + defs[j])).join(""),
      'class="defs"',
    );
  menu();
  applyPreset(health ? "S2" : "basic");
  if (health) evidence();
}
function applyPreset(key) {
  preset = key;
  axis = "lam";
  mapAxes = [0, 1];
  context = "equal";
  s = Compass.initial(mode, mode === "health" ? key : undefined);
  if (mode === "demo") {
    if (key === "figure") s.weights = [8 / 15, 7 / 15];
    if (key === "limit") {
      s.budget = 0.3;
      axis = "budget";
    }
    if (key === "floors") {
      s.floors = [0.5, 0.1];
      axis = "R1";
    }
    if (key === "regret") s.compare = "pin:B2";
    if (key === "technology") axis = "c0";
  }
  quantity = mode === "health" ? 15 : 41;
  controls(true);
}
function weightNames() {
  return mode === "health" || s.supplied ? contexts : names;
}
function bounds(key) {
  if (key === "lam") return [0, 3];
  if (key === "budget")
    return [0, mode === "demo" ? 1 : models.reduce((v, m) => Math.max(m.cost, v), 0) || 1];
  if (key === "weight" && mode === "demo") return [0.01, 0.99];
  return limits[key] || [0, 1];
}
function defaultRange() {
  range = bounds(axis);
  if (axis === "c0") range = [0.75, 2.25];
  range[0] = Math.min(range[0], Compass.position(s, axis));
  range[1] = Math.max(range[1], Compass.position(s, axis));
}
function control(key, label, step = 0.01) {
  const value = Compass.position(s, key),
    [lo, hi] = bounds(key);
  const unlimited = key === "lam" || (key === "budget" && mode !== "demo");
  return (
    '<div class="control" data-key="' +
    key +
    '"><div class="bar"><label for="n-' +
    key +
    '">' +
    esc(label) +
    '</label><input id="n-' +
    key +
    '" type="number" min="' +
    lo +
    '" ' +
    (unlimited ? "" : 'max="' + hi + '"') +
    ' step="any" value="' +
    fmt(value, 10) +
    '"></div><input type="range" aria-label="' +
    esc(label) +
    ' slider" min="' +
    lo +
    '" max="' +
    Math.max(hi, value) +
    '" step="' +
    step +
    '" value="' +
    value +
    '"></div>'
  );
}
function controls(resetRange = false) {
  const hb = mode === "health",
    demo = mode === "demo",
    weighted = hb || s.supplied,
    adjustable = !weighted || context === "custom";
  const components = weightNames();
  labels = { lam: "Cost sensitivity λ", budget: "Budget B" };
  names.forEach((v, i) => (labels["R" + (i + 1)] = "C" + (i + 1) + " floor"));
  if (adjustable && components.length > 1) labels.weight = "Weight · " + components[s.focus];
  if (demo) Object.assign(labels, theory);
  if (!labels[axis]) {
    axis = "lam";
    resetRange = true;
  }
  if (resetRange) defaultRange();
  $("presets").innerHTML =
    mode === "csv"
      ? ""
      : select(
          "preset",
          hb ? "Paper settings" : "Illustration",
          Object.entries(hb ? paper : lessons).map(([k, v]) => [k, hb ? k + " · " + v : v]),
          preset,
          true,
        );
  if ($("preset")) $("preset").onchange = (e) => applyPreset(e.target.value);
  let pri = "";
  if (weighted) {
    pri =
      select(
        "context",
        "Context",
        [
          ["equal", "Equal weights"],
          ...(hb ? [["empirical", "Empirical frequencies"]] : []),
          ...(components.length > 1 ? [["custom", "Custom mixture"]] : []),
          ...components.map((c, i) => [String(i), c]),
        ],
        context,
      ) +
      el(
        "p",
        hb
          ? "Weight fitted success probabilities by the questions your organization expects."
          : "Weights apply to your supplied utility columns.",
      );
  }
  if (adjustable) {
    if (components.length > 2) {
      pri += select(
        "focus",
        "Independent weight",
        components.map((v, i) => [String(i), v]),
        String(s.focus),
      );
      const ratios = s.ratios || s.weights;
      pri +=
        "<details><summary>Other weights · relative</summary><small>Remaining weight is split in proportion to these values.</small>" +
        components
          .map((n, j) =>
            j === s.focus
              ? ""
              : "<label>" +
                esc(n) +
                '<input data-ratio="' +
                j +
                '" type="number" min="0" step="any" value="' +
                fmt(ratios[j], 8) +
                '"></label>',
          )
          .join("") +
        '<small id="ratioError"></small></details>';
    }
    pri += control("weight", demo ? "Accuracy weight β₁" : labels.weight) + '<small id="mix"></small>';
  } else pri += '<details><summary>Context weights</summary><small id="mix"></small></details>';
  const budget =
    control("lam", labels.lam, 0.01) +
    control("budget", labels.budget, hb ? 0.0001 : 0.01) +
    '<small id="units"></small>';
  const floors =
    names.map((v, i) => control("R" + (i + 1), (demo ? v : "C" + (i + 1)) + " minimum")).join("") +
    "<small>Every minimum must be met. Set zero to remove a requirement.</small>";
  $("preferences").innerHTML =
    '<div class="choices">' +
    [
      ["Priorities", pri],
      ["Cost and budget", budget],
      ["Regulatory requirements", floors],
    ]
      .map(([title, body]) => "<div><h3>" + title + "</h3>" + body + "</div>")
      .join("") +
    "</div>";
  $("advanced").innerHTML = demo
    ? "<details " +
      (limits[axis] ? "open" : "") +
      '><summary>Advanced theory</summary><p>Capability index = [a₁ C1ᵇ + (1 − a₁) C2ᵇ]¹ᐟᵇ. At price c, the upper limit is c₀ cᵈ. The catalogue stays fixed.</p><div class="sliders">' +
      Object.entries(theory)
        .map(([k, v]) => control(k, v))
        .join("") +
      '</div><small id="complement"></small></details>'
    : hb
      ? '<label><input type="checkbox" id="hull" ' +
        (s.hull ? "checked" : "") +
        "> Restrict the ideal to the joint hull of observed capabilities and costs</label>"
      : "";
  if ($("hull"))
    $("hull").onchange = (e) => {
      s.hull = e.target.checked;
      update();
    };
  if ($("context"))
    $("context").onchange = (e) => {
      context = e.target.value;
      s.focus = 0;
      s.ratios = null;
      if (context === "empirical") s.weights = [...D.empirical];
      else if (context === "custom" || context === "equal")
        s.weights = components.map(() => 1 / components.length);
      else s.weights = components.map((v, i) => Number(i === +context));
      controls(true);
    };
  if ($("focus"))
    $("focus").onchange = (e) => {
      s.focus = +e.target.value;
      s.ratios = null;
      controls(true);
    };
  document.querySelectorAll("[data-ratio]").forEach(
    (input) =>
      (input.onchange = () => {
        const ratios = components.map(() => 0);
        let valid = true;
        for (const el of document.querySelectorAll("[data-ratio]")) {
          const v = el.valueAsNumber;
          if (!Number.isFinite(v) || v < 0) valid = false;
          ratios[+el.dataset.ratio] = v;
        }
        if (!valid || !ratios.some(Boolean)) {
          $("ratioError").textContent =
            "Use nonnegative values with a positive sum. Previous weights retained.";
          return;
        }
        $("ratioError").textContent = "";
        s.ratios = ratios;
        s = Compass.at(s, "weight", s.weights[s.focus]);
        update();
      }),
  );
  const compareOptions = [
    ["", "None"],
    ...(hb
      ? [
          ["benchmark_rank", "Benchmark-Only"],
          ["benchmark_per_cost", "Benchmark per Dollar"],
        ]
      : []),
    ...models.map((m) => ["pin:" + m.id, "Pin · " + m.id]),
  ];
  $("settings").innerHTML =
    '<div class="grid">' +
    select("axis", "Vary one parameter", Object.entries(labels), axis) +
    select("comparison", "Compare with", compareOptions, s.compare) +
    '</div><details><summary>Plot range and resolution</summary><div class="sliders">' +
    ["Minimum", "Maximum", "Grid points"]
      .map(
        (label, i) =>
          "<label>" +
          label +
          '<input type="number" id="range' +
          i +
          '" step="any" value="' +
          [...range, quantity][i] +
          '"></label>',
      )
      .join("") +
    "</div><small>Exact catalogue thresholds are added to the grid. The current setting must lie in the range.</small></details>";
  $("axis").onchange = (e) => {
    axis = e.target.value;
    controls(true);
  };
  $("comparison").onchange = (e) => {
    s.compare = e.target.value;
    update();
  };
  for (let i = 0; i < 3; i++) $("range" + i).onchange = () => update();
  document.querySelectorAll(".control").forEach((div) => {
    const key = div.dataset.key;
    const input = div.querySelector("input[type=number]"),
      slider = div.querySelector("input[type=range]");
    input.onchange = () => {
      if (input.value === "" || !input.validity.valid) {
        input.value = fmt(Compass.position(s, key), 10);
        return;
      }
      change(key, input.valueAsNumber);
    };
    slider.oninput = () => change(key, slider.valueAsNumber, true);
  });
  update();
}
function change(key, x, sliding = false) {
  s = Compass.at(s, key, x);
  const field = $("n-" + key);
  field.value = fmt(x, 10);
  const slider = field.closest(".control").querySelector("input[type=range]");
  slider.max = Math.max(bounds(key)[1], x);
  slider.value = x;
  if (key === axis) {
    if (x < +$("range0").value) $("range0").value = x;
    if (x > +$("range1").value) $("range1").value = x;
  }
  update(sliding);
}
function update(sliding = false) {
  clearTimeout(scheduled);
  const components = weightNames();
  $("mix").textContent =
    mode === "demo"
      ? "Clarity weight β₂ = " + fmt(s.weights[1]) + ". The two weights sum to 1."
      : components.map((v, i) => v + " " + fmt(100 * s.weights[i], 4) + "%").join(" · ");
  $("units").textContent =
    "A higher λ penalizes cost more. Budget in " +
    unit +
    (mode === "health" ? " (USD " + num(s.budget * D.scale, 2) + " per 10,000 queries)." : ".");
  if ($("complement")) $("complement").textContent = "Complementary weight a₂ = " + fmt(1 - s.a);
  for (const c of document.querySelectorAll(".control"))
    c.classList.toggle("active", c.dataset.key === axis);
  frontier();
  const [l, h, q] = [0, 1, 2].map((i) => $("range" + i).valueAsNumber);
  const [lo, hi] = bounds(axis),
    now = Compass.position(s, axis);
  const open = axis === "lam" || (axis === "budget" && mode !== "demo");
  $("output").style.visibility = "hidden";
  $("progress").hidden = false;
  latest = null;
  const cap = mode === "health" ? 51 : 201;
  if (
    !(
      l >= lo &&
      l < h &&
      (open || h <= hi) &&
      now >= l &&
      now <= h &&
      Number.isInteger(q) &&
      q >= 2 &&
      q <= cap
    )
  ) {
    $("output").hidden = true;
    $("progress").textContent =
      "Choose an increasing range containing " +
      fmt(now) +
      " within " +
      lo +
      "–" +
      (open ? "∞" : hi) +
      ", and 2–" +
      cap +
      " grid points.";
    return;
  }
  range = [l, h];
  quantity = q;
  $("progress").textContent = "Updating model choices…";
  scheduled = setTimeout(
    () => {
      try {
        const r = Compass.evaluate(models, s);
        const sweep = Compass.sweep(models, s, axis, l, h, q);
        latest = { r, sweep };
        $("progress").hidden = true;
        $("output").hidden = false;
        $("output").style.visibility = "visible";
        result(r);
        Charts.curves($("curves"), sweep, s, names, axis, labels[axis], unit, (x) => change(axis, x));
      } catch (e) {
        $("progress").hidden = false;
        $("progress").textContent = e.message;
        $("output").hidden = true;
        console.error(e);
      }
    },
    sliding ? 110 : 0,
  );
}

function result(r) {
  const best = r.best,
    hb = mode === "health";
  const currency = hb && best ? " · USD " + num(best.cost * D.scale, 2) + " per 10,000" : "";
  $("current").innerHTML =
    '<div class="kpis">' +
    [
      ["Selected model", best?.id ?? "None"],
      ["Utility U", fmt(best?.utility, 6)],
      ["Spending", fmt(best?.cost, 6)],
      ["Net value V", fmt(best?.value, 6)],
    ]
      .map(([t, v]) => "<div><small>" + esc(t) + "</small><b>" + esc(v) + "</b></div>")
      .join("") +
    "</div>";
  const message = [
    r.eligible.length + " of " + models.length + " models qualify" + currency + ".",
    best ? "Net value = utility − λ × cost." : "No model meets all requirements.",
  ];
  if (r.ties.length) message.push("Tied with " + r.ties.join(", ") + ".");
  if (r.binding.length) message.push("Binding for the ideal · " + r.binding.join(", ") + ".");
  if (hb && r.ideal && s.weights.every((w, i) => !w || D.beta[i][1] === 0))
    message.push(
      "Utility is independent of C2 here. The ideal shows the highest feasible C2 at this cost and C1. Other C2 values may tie.",
    );
  if (r.status === "unavailable")
    message.push("CSV results use your declared objective. No validated frontier is available.");
  if (r.status === "unresolved")
    message.push("No verified continuous solution. This does not establish infeasibility.");
  if (r.status === "infeasible")
    message.push("The budget and minimum scores exclude the continuous ideal.");
  if (s.compare && !r.baseline) message.push("The pinned model is ineligible.");
  $("current").innerHTML += el("p", esc(message.join(" ")));
  if (r.outside.length)
    $("current").innerHTML += el(
      "p",
      esc(
        r.outside.join(", ") +
          " exceed the assumed frontier. Catalogue and total regret are unavailable.",
      ),
      'class="notice"',
    );
  const summary = [
    ["Best eligible", best],
    ["Continuous ideal", r.ideal],
    ["Comparison", r.baseline],
  ].filter((q) => q[1]);
  const gapText = [
    ["Catalogue", r.catalog],
    ["Rule", r.rule],
    ["Total", r.total],
  ]
    .filter((q) => q[1] != null)
    .map(([t, v]) => t + " regret " + fmt(v, 6))
    .join(" · ");
  if (gapText) $("current").innerHTML += el("p", el("strong", gapText));
  const results = summary.length
    ? table(
        ["Solution", "Model", ...names, "Cost", "U", "V"],
        summary.map(([t, m]) =>
          row([t, m.id, ...m.x.map((x) => fmt(x)), fmt(m.cost), fmt(m.utility), fmt(m.value)]),
        ),
      )
    : "";
  const links = names.map((v, i) => [String(i), "C" + (i + 1) + " · " + v]);
  const details = [...r.rows].sort(
    (a, b) =>
      Number(!!a.excluded.length) - Number(!!b.excluded.length) || b.value - a.value || a.cost - b.cost,
  );
  $("inspection").innerHTML =
    "<h3>Inspect this setting</h3>" +
    results +
    '<div class="grid"><div id="profiles"></div><div class="tile"><h3>Eligibility and exclusions</h3>' +
    (names.length > 2
      ? '<div class="grid">' +
        select("xAxis", "Horizontal", links, String(mapAxes[0])) +
        select("yAxis", "Vertical", links, String(mapAxes[1])) +
        "</div>"
      : "") +
    table(
      ["Model", "Status", "Cost", "U", "V", ...names],
      details.map((m) =>
        row(
          [
            m.id,
            m.excluded.join(", ") || "Eligible",
            fmt(m.cost),
            fmt(m.utility),
            fmt(m.value),
            ...m.x.map((x) => fmt(x)),
          ],
          m === best ? "selected" : "",
        ),
      ),
    ) +
    "</div></div>";
  function map() {
    $("profiles").innerHTML = Charts.map(r, names, ...mapAxes);
  }
  map();
  for (const [i, id] of ["xAxis", "yAxis"].entries())
    if ($(id))
      $(id).onchange = (e) => {
        const idx = +e.target.value;
        if (mapAxes[1 - i] === idx) {
          mapAxes.reverse();
          $("xAxis").value = mapAxes[0];
          $("yAxis").value = mapAxes[1];
        } else mapAxes[i] = idx;
        map();
      };
}
function evidence() {
  const fields = [
    [
      "study",
      "Study",
      [
        ["known_catalog", "Existing models"],
        ["new_candidate", "New model"],
      ],
    ],
    [
      "menu",
      "Published menu",
      [
        ["unconstrained", "Unrestricted"],
        ["capability_floor", "C1 floor"],
        ["budget_cap", "Budget cap"],
      ],
    ],
    [
      "place",
      "Cost condition",
      [
        ["path", "Path average"],
        ["zero", "Zero"],
        ["maximum", "Maximum"],
      ],
    ],
  ];
  $("evidence").innerHTML =
    "<details><summary>Saved targets · HealthBench paper settings</summary><p>Equal contexts. Values below are archived results for the paper’s seven scenarios. They remain fixed as you explore.</p>" +
    table(
      ["Setting", "Joint hull", "Model", "Model value", "Ideal value", "Ideal cost", "C1", "C2"],
      D.saved.map((r) =>
        row([
          r.scenario,
          r.joint_hull ? "Yes" : "No",
          r.catalog_model,
          fmt(r.catalog_value, 7),
          fmt(r.value, 7),
          fmt(r.cost),
          fmt(r.C1),
          fmt(r.C2),
        ]),
      ),
    ) +
    "</details>" +
    '<details><summary>Held-out evidence · Table 2 and EC decision tables</summary><p>Training-based choices evaluated on held-out outcomes against a context-specific hindsight oracle. These archived estimates exclude the continuous ideal.</p><div class="sliders">' +
    fields.map(([id, label, items]) => select(id, label, items, items[0][0])).join("") +
    '</div><div id="savedRows"></div><small>Regret divides pooled loss by pooled oracle value. Equal contexts and folds for existing models. Draws averaged within candidate before pooling new models (50-prompt pilot). Paths integrate over each fold’s normalized λ range. Successes and USD savings are the oracle advantage per 10,000 queries.</small></details>';
  const method = {
    benchmark_rank: "Benchmark-Only",
    benchmark_per_cost: "Benchmark per Dollar",
    capability_logit: "Capability",
    direct_pilot: "Direct Evidence",
    capability_pilot_logit: "Capability + Evidence",
  };
  function display() {
    const values = D.evidence.filter(
      (m) =>
        m.evaluation === $("study").value &&
        m.panel === $("menu").value &&
        m.position === $("place").value,
    );
    $("savedRows").innerHTML = table(
      ["Rule", "Regret (%)", "Oracle V", "Chosen V", "Extra successes", "Savings (USD)"],
      values.map((m) =>
        row([
          method[m.method],
          num(m.regret_pct, 6),
          num(m.oracle_value),
          num(m.chosen_value),
          num(m.extra_successes, 1),
          num(m.cost_savings, 2),
        ]),
      ),
    );
  }
  fields.forEach(([id]) => ($(id).onchange = display));
  display();
}
function download(name, body, mime = "text/csv") {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([body], { type: mime }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 2000);
}
function csvField(x) {
  if (x == null) return "";
  if (typeof x === "number") return x;
  const text = String(x);
  return '"' + (/^[=+@\-\t\r]/.test(text) ? "'" : "") + text.replaceAll('"', '""') + '"';
}
$("csv").onclick = () => {
  const rows = latest.sweep.points.map((p) => {
    const record = {
      x: p.x,
      cost_sensitivity: p.s.lam,
      budget: p.s.budget,
      eligible_count: p.eligible,
      target_status: p.status,
      tied_alternatives: p.ties.join(" | "),
      binding: p.binding.join(" | "),
      outside_frontier: p.outside.join(" | "),
      catalog_regret: p.catalog,
      rule_regret: p.rule,
      total_regret: p.total,
    };
    p.s.weights.forEach((w, i) => (record["weight_" + (i + 1)] = w));
    p.s.floors.forEach((f, i) => (record["R" + (i + 1)] = f));
    if (mode === "demo") for (const k of Object.keys(theory)) record[k] = p.s[k];
    for (const key of ["ideal", "best", "baseline"]) {
      const m = p[key];
      record[key + "_feasible"] = m
        ? true
        : (key === "ideal" && p.status !== "infeasible") || (key === "baseline" && !s.compare)
          ? null
          : false;
      record[key + "_model_id"] = m?.id;
      for (const k of ["cost", "utility", "value"]) record[key + "_" + k] = m?.[k];
      names.forEach((_, i) => (record[key + "_C" + (i + 1)] = m?.x[i]));
    }
    return record;
  });
  download(
    "ml-compass.csv",
    [Object.keys(rows[0]).join(","), ...rows.map((r) => Object.values(r).map(csvField).join(","))].join(
      "\r\n",
    ),
  );
};
$("json").onclick = () => {
  const { rows, eligible, ...r } = latest.r;
  download(
    "scenario.json",
    JSON.stringify(
      {
        source: mode,
        version: mode === "health" ? D.version : mode === "csv" ? state.hash : "A1–B3 v2",
        unit,
        capabilities: names,
        contexts,
        context,
        scenario: s,
        sweep: { axis, range, quantity },
        current: { ...r, eligible: eligible.length },
      },
      null,
      2,
    ),
    "application/json",
  );
};
function parseCsv(text) {
  const lines = [];
  let field = "",
    parts = [],
    quote = false,
    closed = false,
    line = 1,
    start = 1;
  text = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  for (let i = 0; i <= text.length; i++) {
    const ch = text[i] ?? "\n";
    if (quote) {
      if (ch === '"' && text[i + 1] === '"') {
        field += '"';
        i++;
      } else if (ch === '"') {
        quote = false;
        closed = true;
      } else {
        field += ch;
        if (ch === "\n") line++;
      }
    } else if (ch === "," || ch === "\n") {
      parts.push(field.trim());
      field = "";
      closed = false;
      if (ch === "\n") {
        if (parts.length > 1 || parts[0] || i < text.length) lines.push({ parts, start });
        parts = [];
        start = ++line;
      }
    } else if (ch === '"' && !field && !closed) quote = true;
    else if (ch === '"' || closed) throw Error("Invalid quotation on line " + line + ".");
    else field += ch;
  }
  if (quote) throw Error("Unclosed quotation at line " + start + ".");
  const header = lines.shift()?.parts || [],
    count = header.filter((k) => k.startsWith("capability_")).length;
  const caps = Array.from({ length: count }, (_, i) => "capability_" + (i + 1));
  const utilities = header.filter((k) => k.startsWith("utility_") && k.length > 8);
  const expected = ["model_id", "cost", ...caps, ...utilities];
  if (
    count < 2 ||
    header.length !== expected.length ||
    new Set(header).size !== header.length ||
    expected.some((k) => !header.includes(k))
  )
    throw Error(
      "Include unique headers model_id, cost, capability_1, capability_2, then consecutive capabilities and optional utility_ columns.",
    );
  if (!lines.length) throw Error("Include at least one model.");
  const ids = new Set();
  const data = lines.map(({ parts, start }) => {
    const error = (msg) => {
      throw Error("CSV line " + start + " · " + msg);
    };
    if (parts.length !== header.length) error("Expected " + header.length + " fields.");
    const id = parts[header.indexOf("model_id")];
    if (!id || ids.has(id)) error("Use a nonempty, unique model_id.");
    ids.add(id);
    function number(k) {
      const v = parts[header.indexOf(k)];
      if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(v) || !Number.isFinite(+v))
        error("Enter a finite number for " + k + ".");
      return Number(v);
    }
    const cost = number("cost"),
      x = caps.map(number);
    if (cost < 0) error("Cost must be nonnegative.");
    if (x.some((v) => v < 0 || v > 1)) error("Capabilities must be on the 0–1 scale.");
    return { id, cost, x, u: utilities.map(number) };
  });
  return { data, utilities, caps };
}
function upload() {
  $("intro").innerHTML =
    '<p>Compare your own models. Your CSV stays in this browser tab. Use one cost unit and two or more capability scores between 0 and 1, with higher scores preferred.</p><div class="actions"><button id="example">Example CSV ↓</button><button id="template">Template with utilities ↓</button><input type="file" id="file" aria-label="Choose CSV" accept=".csv,text/csv"></div><p role="alert" id="fileError"></p>';
  $("example").onclick = () => download("example.csv", D.example);
  $("template").onclick = () => download("template.csv", D.template);
  $("file").onchange = async (e) => {
    const id = ++loadId;
    clearTimeout(scheduled);
    latest = null;
    $("analysis").hidden = true;
    $("catalogue").replaceChildren();
    $("fileError").textContent = "";
    const file = e.target.files[0];
    if (!file) return;
    try {
      const bytes = await file.arrayBuffer();
      const parsed = parseCsv(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
      const hash = crypto.subtle ? await crypto.subtle.digest("SHA-256", bytes) : null;
      if (id !== loadId) return;
      state.hash = hash
        ? Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("")
        : null;
      models = parsed.data;
      contexts = parsed.utilities;
      $("catalogue").innerHTML =
        table(
          ["Model", "Cost", ...parsed.caps, ...contexts],
          models.slice(0, 10).map((m) => row([m.id, m.cost, ...m.x, ...m.u])),
        ) +
        "<small>Preview · first " +
        Math.min(10, models.length) +
        " of " +
        models.length +
        ' models</small><div class="sliders"><label>Cost unit<input id="unit" placeholder="e.g. credits per request"></label>' +
        select(
          "utility",
          "Utility mode",
          [
            ["", "Choose a utility"],
            ["linear", "Declared capability utility"],
            ...(contexts.length ? [["supplied", "Supplied context utility"]] : []),
          ],
          "",
        ) +
        '</div><details><summary>Capability labels</summary><div class="sliders">' +
        parsed.caps
          .map(
            (v, j) =>
              "<label>C" +
              (j + 1) +
              ' · higher is better<input id="desc' +
              j +
              '" value="' +
              v +
              '"></label>',
          )
          .join("") +
        '</div></details><label><input id="confirm" type="checkbox"> I confirm that costs use this unit and scores are comparable.</label>';
      function setup() {
        clearTimeout(scheduled);
        unit = $("unit").value.trim();
        names = parsed.caps.map((_, i) => $("desc" + i).value.trim());
        $("analysis").hidden = true;
        if (!unit || !$("confirm").checked || !$("utility").value || names.some((v) => !v)) return;
        s = Compass.initial("csv");
        s.supplied = $("utility").value === "supplied";
        s.weights = weightNames().map(() => 1 / weightNames().length);
        s.floors = names.map(() => 0);
        s.budget = models.reduce((n, m) => Math.max(n, m.cost), 0);
        axis = "lam";
        context = "equal";
        quantity = 41;
        mapAxes = [0, 1];
        $("analysis").hidden = false;
        controls(true);
      }
      $("catalogue")
        .querySelectorAll("input,select")
        .forEach((n) => (n.onchange = setup));
    } catch (error) {
      if (id === loadId) $("fileError").textContent = error.message;
    }
  };
}
$("scale").textContent = fmt(D.scale, 9);
$("reset").onclick = () => chooseSource(mode);
document
  .querySelectorAll("[data-mode]")
  .forEach((btn) => (btn.onclick = () => chooseSource(btn.dataset.mode)));
chooseSource("demo");
