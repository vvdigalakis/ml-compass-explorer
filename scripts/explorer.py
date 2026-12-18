"""Launch from the checkout with python scripts/run_explorer.py."""

import json
import sys
from dataclasses import asdict
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

src = str(Path(__file__).resolve().parents[1] / "src")
if src not in sys.path:
    sys.path.insert(0, src)

import explorer_charts as charts
import explorer_controls as ui

from mlc.explorer import evaluate, export_frame, inspect_catalogue, run_sweep
from mlc.explorer_sources import TARGETS, held_out

HEADER = """
<style>
[data-testid="stMainBlockContainer"] {max-width:1180px;padding:3rem 3.2vw 4rem}
.section {font-size:1rem;font-weight:650;line-height:1.3;margin-top:.5rem}
[data-testid="stMain"] .section {margin-top:0}
[data-testid="stMain"] [data-testid="stVerticalBlock"] {gap:.8rem}
.readout {color:#506a7e;font-size:.88rem;overflow-wrap:anywhere}
.mast {display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:.6rem}
.compass {display:inline-grid;place-items:center;width:40px;height:40px;border-radius:50%;
border:2px solid #007668;background:#e6f4f1}
.compass:before {content:"";width:12px;height:32px;transform:rotate(45deg);
clip-path:polygon(50% 0,100% 50%,50% 100%,0 50%);background:linear-gradient(#007668 50%,#244e85 50%)}
.mast h1 {letter-spacing:-.045em;font-size:clamp(1.48rem,3vw,2rem);padding:0;margin:0;line-height:1.2}
.mast a {margin-left:auto;font-weight:600;color:#007668;font-size:.9rem;text-decoration:none}
.kpis {display:grid;grid-template-columns:1.4fr repeat(3,1fr);gap:.9rem;align-items:start}
.kpis div {display:flex;flex-direction:column;gap:.35rem;overflow-wrap:anywhere}
.kpis span {font-size:.83rem;color:#536975}
.kpis b {font-size:1.36rem;font-weight:600;line-height:1.2;font-variant-numeric:tabular-nums}
.kpis div:first-child b {color:#007668}
.st-key-inspector {background:#f4faf9;border:1px solid #cde5df;border-radius:14px;padding:1.1rem}
.st-key-inspector input {font-weight:600;color:#007668}
.strip {display:flex;gap:1.25rem;flex-wrap:wrap;line-height:1.4;font-size:.9rem;font-weight:600}
@media(max-width:800px){
  .compass {width:30px;height:30px} .compass:before {height:23px}
  .mast a {margin-left:0}
  .kpis {grid-template-columns:1fr 1fr}
  .kpis b {font-size:1.1rem}
  .strip {gap:.5rem;font-size:.82rem}
  [data-testid="stMainBlockContainer"] {padding-left:1rem;padding-right:1rem}
}
.step {display:flex;gap:.62rem;align-items:center;margin:.62rem 0 .1rem!important;
padding:0!important;font-size:1.32rem!important;letter-spacing:-.025em}
.step span {background:#e3f4ef;color:#066754;font-size:.92rem;line-height:1.8rem;
min-width:1.8rem;text-align:center;border-radius:50%}
.intro,.definitions {font-size:.98rem;line-height:1.45;color:#3c586d}
.definitions,.tier-pair {display:grid;grid-template-columns:1fr 1fr;gap:1rem}
.definitions {margin-top:.9rem}
.definitions strong{display:block;color:#17344b;font-size:.94rem}
.menu {border:1px solid #dbe5ea;border-radius:12px;overflow:hidden}
.tier {display:flex;justify-content:space-between;align-items:center;padding:.65rem .95rem;
background:#eff7f6;color:#126657;font-weight:650}
.tier span {font-size:.88rem;font-weight:550}
.menu table {width:100%;border-collapse:collapse;line-height:1.4;font-size:.9rem;
font-variant-numeric:tabular-nums;color:#425e72}
.menu th,.menu td {padding:.48rem .8rem;text-align:right;border:0;border-top:1px solid #e6edf1}
.menu th:first-child {text-align:left;color:#16344b;font-weight:600}
.menu thead th {font-size:.8rem;font-weight:500}
.menu .lead {color:#006756;font-weight:750}
.meter {display:inline-block;width:3.1vw;max-width:46px;height:6px;background:#e9eff3;
margin-right:.4rem;vertical-align:middle;border-radius:4px;overflow:hidden}
.meter i {display:block;height:100%;background:#95afc2}
.lead .meter i {background:#08806b}
.empirical {max-height:265px;overflow:auto}
.empirical thead {position:sticky;top:0;background:#eff7f6;z-index:1}
.empirical td {white-space:nowrap}
.empirical tr:hover {background:#f6f9fb}
@media(max-width:1050px) {.meter {display:none}.menu td,.menu th{padding:.5rem .55rem}}
@media(max-width:760px) {
.definitions,.tier-pair{grid-template-columns:1fr;gap:.65rem}
.menu td,.menu th{font-size:.84rem;padding:.43rem .35rem}
.menu thead th {font-size:.76rem}
.empirical th:first-child {overflow-wrap:anywhere;max-width:28vw}
.empirical td,.empirical th {font-size:.74rem;padding:.42rem .22rem}
.step {font-size:1.13rem!important}
}
</style>
<div class="mast">
<span class="compass" aria-hidden="true"></span>
<h1>ML Compass Explorer</h1>
<a href="https://arxiv.org/abs/2512.23487" target="_blank" rel="noopener noreferrer">Read the paper ↗</a>
</div>

"""


def catalogue(data):
    """Show fixed inputs before introducing any preferences or recommendations."""
    ui.heading(1, "Compare the models")
    if data.domain:
        intro = (
            f"Choose one of {len(data.models)} models for a healthcare chat service. "
            "HealthBench scores how well answers meet the requirements for each question."
        )
        definitions = (
            ("Benchmark performance", "Following instructions, using tools and reasoning."),
            (
                "Language",
                "Reading complexity and vocabulary variety. A higher score means more complex language.",
            ),
        )
    else:
        intro = (
            "Your support team needs one model to answer customer questions. "
            "Each price tier offers an accuracy specialist, a clarity specialist and a balanced model."
        )
        definitions = (
            ("Accuracy", "Does the answer solve the customer’s problem?"),
            ("Clarity", "Can the customer follow the explanation?"),
        )
    st.html(
        f'<div class="intro">{intro}</div><div class="definitions">'
        + "".join(
            f"<div><strong>C{i} · {title}</strong>{desc}</div>"
            for i, (title, desc) in enumerate(definitions, 1)
        )
        + "</div>"
    )

    def score(value, lead=False):
        cls = ' class="lead"' if lead else ""
        return (
            f'<td{cls}><span class="meter"><i style="width:{value:.2%}"></i></span>{value:.2f}</td>'
        )

    c1, c2 = data.capabilities
    if data.domain:
        rows = []
        prices = sorted(data.models.cost.unique())
        tier = st.pills(
            "Browse by reference price · USD per 10,000 queries",
            range(len(prices) + 1),
            default=0,
            required=True,
            format_func=lambda i: f"{prices[i - 1] * data.domain.scale:.2f}" if i else "All tiers",
            key=ui.widget_id("browse_tier", upload=True),
        )
        menu = data.models if not tier else data.models[data.models.cost == prices[tier - 1]]
        for _, row in menu.sort_values(["cost", "C1"], ascending=[True, False]).iterrows():
            rows.append(
                f"<tr><th>{escape(row.model_id)}</th>{score(row.C1)}{score(row.C2)}"
                f"<td>{row.cost:.5f}</td><td>{row.cost * data.domain.scale:.2f}</td></tr>"
            )
        st.html(
            '<div class="menu empirical" tabindex="0"><table><thead><tr>'
            "<th>Model</th><th>C1</th><th>C2</th><th>Cost</th><th>USD / 10k</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>"
        )
        st.caption(
            "C1 and C2 range from 0 to 1. Cost uses the paper’s normalized scale. Browsing a tier changes only this table and the frontier view."
        )
    else:
        menu = data.models
        panels = []
        for cost, group in data.models.groupby("cost"):
            tier = group.iloc[0].model_id[0]
            scores = group[[c1, c2]].copy()
            scores["mean"] = scores.mean(axis=1)
            maxima = scores.max()
            rows = []
            for i, values in scores.iterrows():
                cells = "".join(score(v, v == maxima[k]) for k, v in values.items())
                rows.append(f"<tr><th>{escape(group.loc[i, 'model_id'])}</th>{cells}</tr>")
            panels.append(
                f'<div class="menu"><div class="tier">Tier {tier}'
                f"<span>{cost:.2f} credits per request</span></div>"
                "<table><thead><tr><th>Model</th><th>Accuracy</th><th>Clarity</th>"
                f"<th>Average</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            )
        st.html('<div class="tier-pair">' + "".join(panels) + "</div>")
        st.caption(
            "All six models are fictional. Scores range from 0 to 1. Bold numbers show the highest score in each tier."
        )
    return menu


def show_frontier(data, menu, scenario):
    profiles, prices, legend, note = charts.frontiers(data, menu, scenario)
    st.html(
        '<div class="strip">'
        + "".join(f'<span style="color:{color}">● {label}</span>' for color, label in legend)
        + "</div>"
    )
    left, right = st.columns(2)
    with left:
        st.html('<div class="section">Capability trade-off</div>')
        chart(profiles, "tier_frontier")
        st.caption(
            "Each curve shows the trade-off at one price. Dots are models. "
            + (
                "Rings mark the models that set each tier’s level."
                if data.domain
                else "A model above its curve exceeds the assumed limit."
            )
        )
    with right:
        st.html('<div class="section">Cost frontier</div>')
        chart(prices, "cost_frontier")
        st.caption(
            "The line shows the upper limit on the combined capability index. "
            + (
                "Dots show the highest index in each tier. "
                if data.domain
                else "Dots mark the two catalogue prices. "
            )
            + note
        )
    st.caption(
        "The frontier shows what is possible before applying budgets and minimum scores."
        + (
            " HealthBench targets also respect tier ranges and the optional joint hull."
            if data.domain
            else ""
        )
    )


@st.cache_data(show_spinner=False, max_entries=1024)
def public_point(version, s, x, _data):
    return evaluate(_data, s, x)


def compute(data, settings):
    key = data.version, settings.scenario, settings.sweep
    cached = st.session_state.get("computed")
    if data.domain and cached and cached[0] != key:
        st.info("Settings changed. Plots are hidden until the new targets have been solved.")
        if not st.button("Update plots", type="primary", icon=":material/refresh:"):
            st.stop()
    if cached and cached[0] == key:
        return cached[1]
    bar = st.progress(0, text="Solving the fitted targets…") if data.domain else None

    def progress(i, n):
        bar.progress(i / n, text=f"Checking fitted target {i} of {n}")

    try:
        rows = run_sweep(
            data,
            settings.scenario,
            settings.sweep,
            solve=solve,
            progress=progress if data.domain else None,
        )
    finally:
        if bar is not None:
            bar.empty()
    st.session_state.computed = key, rows
    return rows


def solve(data, s, x):
    if data.source == "upload":
        return evaluate(data, s, x)
    return public_point(data.version, s, x, data)


def display(v):
    return "—" if v is None else f"{v:.5g}"


def facts(r, data, settings):
    s = r.scenario
    facts = [f"{r.eligible} of {len(data.models)} models meet the budget and all floors."]
    if r.best and data.source == "synthetic":
        b = r.best
        facts.append(
            f"{b.model_id} scores {b.utility:.4g} on your priorities. "
            f"Subtracting the cost penalty of {s.lam * b.cost:.4g} gives {b.value:.4g} in net value."
        )
    if r.ties:
        facts.append("Tied with " + ", ".join(r.ties) + ". Lower cost, then model ID, breaks ties.")
    if "budget" in r.binding and "maximum tier cost" not in r.binding:
        facts.append("The ideal allocation uses the full budget.")
    if data.domain and r.best:
        facts.append(
            f"The selection costs USD {data.domain.scale * r.best.cost:.2f} per 10,000 queries."
        )
    if s.pin and not r.baseline:
        facts.append(f"{s.pin} is ineligible. Its loss is unavailable.")
    if settings.sweep.axis == "a":
        facts.append(f"The complementary frontier weight is {1 - s.a:.4f}.")
    st.text(" ".join(facts))
    if r.status in ("infeasible", "unresolved"):
        label = "Continuous problem infeasible" if r.status == "infeasible" else "Target unresolved"
        st.warning(f"{label}. {r.detail}")
    if r.outside:
        st.warning(
            "Eligible models outside this frontier preclude a bound or catalogue regret. "
            + ", ".join(r.outside)
        )
    if settings.sweep.axis == "weight":
        names = data.contexts if data.domain or s.supplied else settings.descriptions
        st.caption(
            "Current weights · "
            + " · ".join(f"{k} {v:.4g}" for k, v in zip(names, s.weights, strict=True))
        )


def inspector(data, settings, rows):
    sw = settings.sweep
    with st.container(key="inspector"):
        x = settings.current
        st.caption(
            f"{settings.label} = {x:.8g}   ·   Net value = utility − cost sensitivity × spending"
        )
        current = next((r for r in rows if r.x == x), None)
        if current is None:
            current = solve(data, sw.at(settings.scenario, x), x)
        b = current.best
        values = [
            ("Selected model", b.model_id if b else "None eligible"),
            ("Utility U", display(b.utility if b else None)),
            ("Spending", display(b.cost if b else None)),
            ("Net value V", display(b.value if b else None)),
        ]
        st.html(
            '<div class="kpis">'
            + "".join(f"<div><span>{k}</span><b>{escape(v)}</b></div>" for k, v in values)
            + "</div>"
        )
        facts(current, data, settings)
    return current


def legend(data, s):
    items = []
    if data.source != "upload":
        items.append((charts.NAVY, "┄ ◆ ┄  Continuous ideal"))
    items.append((charts.GREEN, "━ ● ━  Best eligible"))
    if s.pin or s.rule:
        items.append((charts.ORANGE, "··· ▲ ···  " + (ui.RULES.get(s.rule) or "Pinned model")))
    st.html(
        '<div class="strip">'
        + "".join(f'<span style="color:{color}">{label}</span>' for color, label in items)
        + "</div>"
    )


def chart(fig, key):
    st.plotly_chart(fig, theme=None, config=charts.CONFIG, key=key)


def plots(data, settings, rows, current):
    axis = settings.sweep.axis
    with st.container(border=True):
        st.html('<div class="section">Model choice</div>')
        chart(charts.choice_band(rows, settings, current), "choice")
        bands = charts.intervals(rows, axis)
        names = " · ".join(
            f"{name or 'None'} {'above' if axis.startswith('R') and i else 'from'} {lo:.6g}"
            for i, (lo, _, name) in enumerate(bands)
        )
        st.html(f'<div class="readout">{escape(names)}</div>')
        if axis == "lam":
            st.caption(
                "Exact catalogue intervals. Diamonds mark ties. A falling value can reflect "
                "a higher cost penalty even if the model stays the same."
            )
        elif axis.startswith("R"):
            st.caption(
                "A model remains eligible at its floor threshold and drops out just above it."
            )
    issues = sum(r.status == "unresolved" for r in rows)
    infeasible = sum(r.status == "infeasible" for r in rows)
    outside = sum(bool(r.outside) for r in rows)
    if issues or infeasible or outside:
        st.warning(
            f"Across the grid, {issues} targets unresolved, {infeasible} infeasible, "
            f"and {outside} points outside the common frontier. Gaps are omitted there."
        )
    legend(data, current.scenario)
    if data.source == "upload":
        st.caption(
            "Catalogue only. An ideal and catalogue regret require a validated frontier. "
            "These estimates have no independent statistical evaluation."
        )
    else:
        st.caption(
            "The vertical line marks your setting. Ideal curves join numerical solutions "
            "at the grid and catalogue events. The spending chart adds a dotted budget when in range."
        )
    metrics = [
        ("value", "Deployment value · V"),
        ("utility", "Raw utility · U"),
        ("cost", f"Spending · {settings.unit}"),
        ("count", "Eligible models"),
    ]
    metrics.extend((i, f"C{i + 1} · {name}") for i, name in enumerate(settings.descriptions))
    for i, (key, title) in enumerate(metrics):
        if i % 2 == 0:
            cols = st.columns(2)
        with cols[i % 2].container(border=True):
            st.html(f'<div class="section">{escape(title)}</div>')
            fig = charts.curve(
                rows, settings, current, key, title, show_ideal=data.source != "upload"
            )
            chart(fig, f"curve{key}")


def detail(data, settings, r):
    st.html('<div class="section" style="font-size:1.3rem">Current scenario</div>')
    s = r.scenario
    st.caption(
        f"λ {s.lam:.8g}   ·   Budget {s.budget:.8g} {settings.unit}   ·   "
        + "   ·   ".join(f"R{i + 1} {v:.5g}" for i, v in enumerate(s.floors))
    )
    solutions = []
    for label, sol in [
        ("Ideal", r.ideal),
        ("Best eligible", r.best),
        (ui.RULES.get(s.rule, "Pinned"), r.baseline),
    ]:
        if sol:
            solutions.append(
                {
                    "Choice": label,
                    "Model": sol.model_id,
                    "Value": sol.value,
                    "Utility": sol.utility,
                    "Cost": sol.cost,
                    **{f"C{i + 1}": v for i, v in enumerate(sol.capabilities)},
                }
            )
    if solutions:
        st.dataframe(pd.DataFrame(solutions), hide_index=True)
    if r.ideal:
        st.caption("Active ideal constraints within 10⁻⁸ · " + (", ".join(r.binding) or "None"))
    gaps = [
        ("Catalogue regret", r.catalog_gap),
        ("Rule regret", r.rule_gap),
        ("Total regret", r.total_gap),
    ]
    if any(v is not None for _, v in gaps):
        st.markdown("   ·   ".join(f"**{k}** {v:.6g}" for k, v in gaps if v is not None))
    elif data.source == "upload" and not s.pin:
        st.caption("Pin a model to measure its loss relative to the best eligible model.")
    frame = inspect_catalogue(data, s)
    with st.container(border=True):
        st.html('<div class="section">Capability map</div>')
        axes = (0, 1)
        if len(data.capabilities) > 2:
            left, right = st.columns(2)
            idx = list(range(len(data.capabilities)))
            fmt = lambda i: f"C{i + 1} · {settings.descriptions[i]}"
            x = left.selectbox("Horizontal capability", idx, format_func=fmt)
            y = right.selectbox("Vertical capability", [i for i in idx if i != x], format_func=fmt)
            axes = x, y
        st.caption(
            "Dotted lines mark the floors. Pale points are excluded. Every capability "
            "still enters eligibility. Hover for model details."
        )
        chart(charts.scatter(data, frame, r, axes), "map")
    st.html('<div class="section">Eligibility and net value by model</div>')
    st.caption("The eligibility column lists any failed requirements.")
    st.dataframe(
        frame[["model_id", "eligibility", "value", "utility", "cost", *data.capabilities]],
        hide_index=True,
    )
    with st.expander("Assumptions and provenance"):
        st.write(
            "Each eligible model meets every floor and costs at most B. "
            "One model maximizes V = U − λ × cost across the selected contexts. "
            "We resolve ties by lower cost and then model ID."
        )
        if data.source == "synthetic":
            st.write(
                "A1–B3 are fictional and fit the reference frontier. "
                "The default gives accuracy and clarity equal weight. The Figure 1 preset renormalizes the first two utility weights."
            )
            st.latex(r"U=\sum_i\beta_i x_i,\quad (\sum_i a_i x_i^b)^{1/b}\le c_0 c^d")
            st.write(
                f"β = {s.weights}, a = ({s.a:.6g}, {1 - s.a:.6g}), b = {s.b:g}, "
                f"c₀ = {s.c0:g}, d = {s.d:g}. At λ = 0 we break ideal ties by minimum cost. "
                "At the feasibility boundary the floors exhaust the budget."
            )
        elif data.domain:
            st.write(
                f"HealthBench · {data.version}. Utility is fitted rubric success probability. "
                f"One normalized cost unit is USD {data.domain.scale:.6f} per 10,000 queries. "
                "The ideal uses the tight concave cost envelope and interpolated within-tier bounds. "
                "The benchmark rules rank by benchmark score or score per cost. "
                "All choices use the same fitted utility for evaluation."
            )
            st.write(dict(zip(data.contexts, s.weights, strict=True)))
        else:
            st.write(
                "The CSV is used as supplied, with no scaling or imputation. "
                "Capabilities have a common 0–1 scale, higher is better."
            )
            st.write(
                dict(
                    zip(data.contexts if s.supplied else data.capabilities, s.weights, strict=True)
                )
            )
        st.write(
            "Budget checks allow 10⁻¹² for roundoff. Ties allow eight floating-point epsilons "
            "at the scale of the best value. Ideal feasibility and active constraints use 10⁻⁸."
        )
        st.write(
            "All displayed losses use absolute net value. Catalogue regret compares ideal "
            "with best eligible. Rule regret compares best eligible with the comparison model. "
            "Their sum gives total regret when both are available."
        )


def evidence(r):
    with st.expander("Paper settings · saved fitted targets and choices"):
        st.caption(
            "EC scenario and eligibility tables · primary HealthBench, equal contexts. "
            "The September 23 target bundle supplies the numerical ideal."
        )
        saved = pd.read_csv(TARGETS, float_precision="round_trip")
        saved = saved.loc[
            (saved.setting == "healthbench")
            & (saved.context == "ALL_equal_context")
            & (saved.joint_hull == r.scenario.hull)
        ]
        st.dataframe(
            saved[
                [
                    "scenario",
                    "lambda_value",
                    "R1",
                    "R2",
                    "budget_cap",
                    "catalog_model",
                    "catalog_value",
                    "value",
                    "cost",
                    "C1",
                    "C2",
                ]
            ].rename(columns={"value": "ideal_value", "cost": "ideal_cost"}),
            hide_index=True,
        )
        st.caption(
            "Blank caps allow the full observed cost range. The sensitivity option "
            "also constrains the target to the joint hull."
        )
    with st.expander("Held-out evidence · Table 2 and EC decision tables"):
        st.write(
            "Archived single-model choices use training fits. The table evaluates them on "
            "held-out outcomes against a context-specific hindsight oracle. These estimates "
            "stay fixed as you change the explorer. They exclude the continuous ideal."
        )
        a, b, c = st.columns(3)
        study = a.selectbox("Study", ["Existing models", "New model"])
        menu = b.selectbox("Published menu", ["Unrestricted", "C1 floor", "Budget cap"])
        position = c.selectbox("Cost condition", ["Path average", "Zero", "Maximum"])
        table = held_out()
        table = table.loc[
            (
                table.evaluation
                == ("known_catalog" if study == "Existing models" else "new_candidate")
            )
            & (
                table.panel
                == {
                    "Unrestricted": "unconstrained",
                    "C1 floor": "capability_floor",
                    "Budget cap": "budget_cap",
                }[menu]
            )
            & (
                table.position
                == {"Path average": "path", "Zero": "zero", "Maximum": "maximum"}[position]
            )
        ]
        table["Rule"] = table.method.map(
            {
                **ui.RULES,
                "capability_logit": "Capability",
                "direct_pilot": "Direct Evidence",
                "capability_pilot_logit": "Capability + Evidence",
            }
        )
        st.dataframe(
            table[
                [
                    "Rule",
                    "regret_pct",
                    "oracle_value",
                    "chosen_value",
                    "extra_successes",
                    "cost_savings",
                ]
            ],
            hide_index=True,
        )
        st.caption(
            "Equal contexts. Equal folds for existing models. For new models, draws are "
            "averaged within candidate before pooling candidates (50-prompt pilot). "
            "Regret divides pooled loss by pooled oracle value. Paths integrate over each "
            "fold’s normalized λ range. Successes and USD savings give the oracle advantage "
            "per 10,000 queries. Source · decision_tables_20260923/table_values.csv."
        )


def downloads(data, settings, rows, r):
    config = {
        "source": data.source,
        "version": data.version,
        "capabilities": data.capabilities,
        "contexts": data.contexts,
        "units": settings.unit,
        "utility": "fitted probability"
        if data.domain
        else "supplied"
        if r.scenario.supplied
        else "linear",
        **asdict(settings),
        "current": asdict(r),
    }
    for scenario in (config["scenario"], config["current"]["scenario"]):
        if data.source != "synthetic":
            for field in ("a", "b", "c0", "d"):
                scenario.pop(field)
        if not data.domain:
            scenario.pop("hull")
    if data.domain:
        config["usd_per_10000_per_unit"] = data.domain.scale
    plotted = sorted([pt for pt in rows if pt.x != r.x] + [r], key=lambda pt: pt.x)
    left, right = st.columns(2)
    left.download_button(
        "Sweep CSV",
        export_frame(plotted).to_csv(index=False),
        "ml-compass.csv",
        "text/csv",
        on_click="ignore",
        icon=":material/download:",
        width="stretch",
    )
    right.download_button(
        "Scenario JSON",
        json.dumps(config, indent=2, ensure_ascii=False, allow_nan=False),
        "scenario.json",
        "application/json",
        on_click="ignore",
        icon=":material/download:",
        width="stretch",
    )


def main(*, allow_uploads: bool):
    st.html(HEADER)
    data = ui.source(allow_uploads=allow_uploads)
    frontier_slot = None
    if data and data.source != "upload":
        menu = catalogue(data)
        if st.toggle("Show frontier", key=ui.widget_id("frontier", upload=True)):
            frontier_slot = st.container(key="frontier_panel", border=True)
    else:
        ui.heading(1, "Upload your catalogue")
        if data:
            st.dataframe(data.models.head(10), hide_index=True)
    settings = ui.controls(data) if data else None
    if not data or not settings:
        st.html('<div class="section" style="font-size:1.3rem">Bring your own catalogue</div>')
        st.write(
            "Upload one row per model. Use unique IDs, nonnegative costs in the same unit, "
            "and two or more numbered capability columns. Include optional utility columns "
            "for context-specific estimates. Confirm the scale and choose a utility."
        )
        if not data:
            st.code(ui.TEMPLATE.decode(), language="csv")
        return
    if data.source == "upload":
        st.caption(
            "Catalogue values are conditional on "
            + (
                "supplied context utility."
                if settings.scenario.supplied
                else "declared capability utility."
            )
        )
    elif data.domain:
        st.caption(
            "These choices use fitted HealthBench estimates. See the saved paper results below."
        )
    if frontier_slot is not None:
        with frontier_slot:
            show_frontier(data, menu, settings.sweep.at(settings.scenario, settings.current))
    rows = compute(data, settings)
    current = inspector(data, settings, rows)
    plots(data, settings, rows, current)
    detail(data, settings, current)
    downloads(data, settings, rows, current)
    if data.domain:
        evidence(current)


def run(*, allow_uploads: bool):
    st.set_page_config(
        page_title="ML Compass Explorer", page_icon=":material/explore:", layout="wide"
    )
    try:
        main(allow_uploads=allow_uploads)
    except FileNotFoundError as error:
        path = Path(error.filename).relative_to(Path(__file__).resolve().parents[1])
        st.error(
            f"Missing input {path}. Restore from the repository with git restore --source=HEAD -- {path}"
        )
    except ValueError as error:
        st.error(str(error))


if __name__ == "__main__":
    run(allow_uploads=True)
