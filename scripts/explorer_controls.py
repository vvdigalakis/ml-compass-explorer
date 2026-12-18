"""Streamlit input widgets. Only public immutable inputs may enter shared caches."""

from __future__ import annotations

from dataclasses import dataclass, replace

import streamlit as st

from mlc.explorer import THEORY_LIMITS, Scenario, Sweep, redistribute
from mlc.explorer_sources import (
    EXAMPLE,
    TEMPLATE,
    Catalogue,
    health_version,
    healthbench,
    paper_scenarios,
    parse_csv,
    synthetic,
)

SOURCES = ["Synthetic example", "HealthBench", "Upload my catalogue"]
PAPER = {
    "S2": "High cost sensitivity",
    "S0": "Utility only",
    "S1": "Low cost sensitivity",
    "S3": "C1 floor",
    "S4": "C1 floor and budget",
    "S3_other": "C2 floor",
    "S3_both": "Both floors",
}
BALANCED = Scenario(weights=(0.5, 0.5))
LESSONS = {
    "Cost and model switches": ("lam", BALANCED),
    "Figure 1 weights": ("lam", Scenario()),
    "When the budget stops helping": ("budget", replace(BALANCED, budget=0.3)),
    "Tighter capability floors": ("R1", replace(BALANCED, floors=(0.5, 0.1))),
    "Catalogue and rule regret": ("lam", replace(BALANCED, pin="B2")),
    "A different frontier": ("c0", BALANCED),
}
AXES = {
    "lam": "Cost sensitivity λ",
    "budget": "Budget B",
    "a": "Frontier weight a₁",
    "b": "Curvature b",
    "c0": "Frontier level c₀",
    "d": "Cost exponent d",
}
RULES = {"benchmark_rank": "Benchmark-Only", "benchmark_per_cost": "Benchmark per Dollar"}


@dataclass(frozen=True)
class Settings:
    scenario: Scenario
    sweep: Sweep
    label: str
    unit: str
    descriptions: tuple[str, ...]
    context: str
    current: float


def widget_id(name, *, upload=False):
    # A fresh widget identity prevents old browser values from overriding a preset
    # after Streamlit has removed its Python-side state.
    epoch = st.session_state.get("source_epoch" if upload else "settings_epoch", 0)
    return f"{name}_{epoch}"


def reset():
    st.session_state.settings_epoch = st.session_state.get("settings_epoch", 0) + 1
    st.session_state.values_by_axis = {}


def reset_all():
    reset()
    st.session_state.source_epoch = st.session_state.get("source_epoch", 0) + 1
    st.session_state.pop("computed", None)


@st.cache_data(show_spinner=False)
def _health(version):
    return healthbench()


def upload():
    st.caption(
        "Streamlit processes this CSV on the Python server. It stays in this session. "
        "Use non-sensitive data."
    )
    left, right = st.columns(2)
    left.download_button("Template", TEMPLATE, "template.csv", "text/csv", on_click="ignore")
    right.download_button("Example", EXAMPLE, "example.csv", "text/csv", on_click="ignore")
    file = st.file_uploader("Catalogue CSV", type="csv", on_change=reset_all)
    if file is None:
        return None
    return parse_csv(file.getvalue())


def source(*, allow_uploads: bool):
    mode = st.radio(
        "Data source",
        SOURCES if allow_uploads else SOURCES[:2],
        horizontal=True,
        label_visibility="collapsed",
        on_change=reset_all,
    )
    if allow_uploads and mode == SOURCES[2]:
        return upload()
    if mode == SOURCES[1]:
        return _health(health_version())
    return synthetic()


def upload_settings(data):
    unit = st.text_input(
        "Cost unit", "USD per query", key=widget_id("opt_unit", upload=True)
    ).strip()
    with st.expander("Capability descriptions"):
        descriptions = tuple(
            st.text_input(
                f"C{i + 1} · higher is better", c, key=widget_id(f"opt_desc{i}", upload=True)
            ).strip()
            for i, c in enumerate(data.capabilities)
        )
    confirmed = st.checkbox(
        "Costs use this unit. Capabilities share a 0–1 scale, higher is better.",
        key=widget_id("opt_confirm", upload=True),
    )
    modes = ["Declared capability utility"]
    if data.contexts:
        modes.append("Supplied context utility")
    mode = st.selectbox(
        "Utility mode",
        modes,
        index=None,
        placeholder="Choose a utility",
        key=widget_id("opt_mode", upload=True),
        on_change=reset,
    )
    if not (mode and confirmed and unit and all(descriptions)):
        return None
    return unit, descriptions, mode == modes[-1] and len(modes) > 1


def preset(data, supplied):
    if data.domain:
        fit = data.domain
        case = st.selectbox(
            "Paper settings",
            list(PAPER),
            key=widget_id("preset", upload=True),
            on_change=reset,
            format_func=lambda k: f"{k} · {PAPER[k]}",
        )
        p = paper_scenarios(fit)[case]
        floors = tuple(p.compliance_floors.get(c, 0.0) for c in data.capabilities)
        base = Scenario(
            p.cost_sensitivity,
            p.budget_cap or fit.cmax,
            floors,
            tuple(fit.weight("ALL_equal_context")),
            rule="benchmark_rank",
        )
    elif data.source == "synthetic":
        name = st.selectbox(
            "Illustration",
            list(LESSONS),
            key=widget_id("preset", upload=True),
            on_change=reset,
        )
        axis, base = LESSONS[name]
        return base, axis
    else:
        n = len(data.contexts if supplied else data.capabilities)
        weights = (1.0 / n,) * n
        base = Scenario(
            1.1 if not supplied else 0.0,
            float(data.models.cost.max()),
            (0.0,) * len(data.capabilities),
            weights,
            supplied=supplied,
        )
    return base, "lam"


def context_options(data, s):
    if data.domain or s.supplied:
        mixtures = ["Equal weights", "Custom mixture"] if len(data.contexts) > 1 else []
        if data.domain:
            mixtures.insert(1, "Empirical frequencies")
        choices = mixtures + list(data.contexts)
        context = st.selectbox("Context", choices, key=widget_id("opt_context"))
        if context in data.contexts:
            w = tuple(float(name == context) for name in data.contexts)
        elif context == "Empirical frequencies":
            w = tuple(data.domain.weight("ALL_empirical_frequency"))
        else:
            w = s.weights
        return replace(s, weights=w), context, context == "Custom mixture"
    return s, "Linear utility", True


def independent_share(names, s):
    if len(names) == 2:
        return 0, s.weights
    focus = st.selectbox(
        "Independent weight",
        range(len(names)),
        format_func=names.__getitem__,
        key=widget_id("opt_focus"),
    )
    st.caption("The remaining weight follows the ratios below. All other shares change together.")
    with st.expander("Relative weights"):
        ratios = tuple(
            st.number_input(name, 0.0, value=1.0, key=widget_id(f"opt_share{i}"))
            if i != focus
            else 0.0
            for i, name in enumerate(names)
        )
    if not any(ratios):
        raise ValueError("Give at least one other component a positive relative weight.")
    return focus, redistribute(ratios, focus, s.weights[focus])


def heading(number, title):
    st.html(f'<h2 class="step"><span>{number}</span>{title}</h2>')


def controls(data: Catalogue) -> Settings | None:
    synthetic_mode = data.source == "synthetic"
    supplied = False
    descriptions = ("Accuracy", "Clarity")
    unit = "credits per request"
    if data.domain:
        descriptions = ("Benchmark performance", "Language complexity and variety")
        unit = "normalized cost"
    if data.source == "upload":
        setup = upload_settings(data)
        if setup is None:
            return None
        unit, descriptions, supplied = setup

    heading(2, "Set your organization’s priorities and limits")
    if data.source == "upload":
        base, default_axis = preset(data, supplied)
        st.button("Reset", on_click=reset)
    else:
        preset_col, reset_col = st.columns([5, 1], vertical_alignment="bottom")
        with preset_col:
            base, default_axis = preset(data, supplied)
        reset_col.button("Reset", icon=":material/restart_alt:", on_click=reset, width="stretch")

    priority, price, regulation = st.columns(3, gap="medium")
    with priority:
        st.html('<div class="section">Priorities</div>')
        base, context, adjust = context_options(data, base)
        names = data.contexts if supplied or data.domain else descriptions
        focus = 0
        if adjust:
            focus, weights = independent_share(names, base)
            base = replace(base, weights=weights)
        weight_slot = st.container()
        if data.domain:
            st.caption(
                "Choose which questions matter most. The paper estimates success for each "
                "context. Your mix determines how much each estimate counts."
            )
        elif supplied:
            st.caption("The chosen mix weights your supplied utility estimates.")

    # Reserve space for the controls above the plots. The axis and range below
    # set the limits of exactly one of these controls, including the inspector.
    theory = st.container()
    heading(3, "Explore the model choice")
    labels = {"lam": AXES["lam"], "budget": AXES["budget"]}
    labels.update({f"R{i + 1}": f"C{i + 1} floor R{i + 1}" for i in range(len(descriptions))})
    if adjust:
        labels["weight"] = f"Weight · {names[focus]}"
    if synthetic_mode:
        labels.update({k: AXES[k] for k in THEORY_LIMITS})
    axis_col, comp_col = st.columns(2)
    axis = axis_col.selectbox(
        "Horizontal axis",
        list(labels),
        list(labels).index(default_axis),
        format_func=labels.get,
        key=widget_id("opt_axis"),
    )
    options = ["None", "Pin a model"] + (list(RULES) if data.domain else [])
    comp = comp_col.selectbox(
        "Baseline",
        options,
        index=options.index(base.rule) if base.rule else int(bool(base.pin)),
        format_func=lambda k: RULES.get(k, k),
        key=widget_id("opt_comparison"),
    )
    pin = None
    if comp == "Pin a model":
        ids = list(data.models.model_id)
        pin = comp_col.selectbox(
            "Fixed model",
            ids,
            index=ids.index(base.pin) if base.pin else 0,
            key=widget_id("opt_pin"),
        )
    limits = {
        "lam": (0.0, None),
        "budget": (0.0, 1.0 if synthetic_mode else None),
        "weight": (0.01, 0.99) if synthetic_mode else (0.0, 1.0),
        **THEORY_LIMITS,
    }
    step = {"lam": 0.05, "budget": 0.005 if data.domain else 0.01, "b": 0.1}
    budget_top = 1.0 if synthetic_mode else float(data.models.cost.max())
    default_low, default_high = {
        "lam": (0.0, data.domain.sc["high"] if data.domain else 3.0),
        "budget": (0.0, budget_top or 1.0),
        "c0": (0.75, 2.25),
    }.get(axis, limits.get(axis, (0.0, 1.0)))
    lower, upper = limits.get(axis, (0.0, 1.0))
    with st.expander("Plot range and resolution"):
        unit_help = {
            "lam": f"Utility forgone per unit of cost ({unit}).",
            "budget": f"Maximum {unit}.",
            "weight": "Share of utility, with other shares adjusted.",
            "a": "C1 share of the frontier index.",
            "b": "Shape of the capability frontier.",
            "c0": "Frontier level at unit spending.",
            "d": "Elasticity of frontier level to cost.",
        }
        st.caption(unit_help.get(axis, "Minimum normalized capability, on a 0–1 scale."))
        cols = st.columns(3)
        low, high = [
            col.number_input(
                name,
                lower,
                upper,
                float(default),
                step.get(axis, 0.01),
                format="%.8f" if data.domain else "%.4f",
                key=widget_id(f"opt_range{axis}{name}"),
            )
            for col, name, default in zip(
                cols[:2], ["Minimum", "Maximum"], [default_low, default_high], strict=True
            )
        ]
        count = cols[2].number_input(
            "Grid points",
            2,
            51 if data.domain else 201,
            5 if data.domain else 41,
            key=widget_id("opt_count"),
        )
    if high <= low:
        raise ValueError("Set the sweep maximum above its minimum.")

    saved = st.session_state.setdefault("values_by_axis", {})

    def number(key, default, label=None):
        swept = key == axis
        lo, hi = (low, high) if swept else limits.get(key, (0.0, 1.0))
        value = float(saved.get(key, default))
        if swept and not low <= value <= high:
            value = (low + high) / 2
        widget = widget_id(f"opt_{key}" + (f"_{lo}_{hi}" if swept else ""))
        title = label or labels[key]
        if key == "weight" and synthetic_mode:
            v = st.slider(
                title, lo, hi, value, min(0.01, (hi - lo) / 10), format="%.2f", key=widget
            )
        else:
            v = st.number_input(
                title,
                lo,
                hi,
                value,
                step.get(key, 0.05 if key.startswith("R") else 0.01),
                format="%.8f" if data.domain and key in ("lam", "budget") else "%.4f",
                key=widget,
            )
        saved[key] = v
        # The sweep is independent of the inspected point. Keep the unswept
        # reference here so changing that point only computes one new solution.
        return float(default) if swept else v

    with weight_slot:
        weights = base.weights
        if adjust:
            share = number(
                "weight", weights[focus], "Accuracy weight β₁" if synthetic_mode else None
            )
            weights = redistribute(weights, focus, share)
            shown = saved["weight"]
            if synthetic_mode:
                st.caption(f"Accuracy {shown:.0%} · Clarity {1 - shown:.0%} (β₂)")
                st.caption("Equal weights give the average. Move right to favor accuracy.")
            elif len(names) == 2:
                st.caption(f"{names[1]} gets the remaining {1 - shown:.4f}.")
            else:
                with st.expander("Normalized shares"):
                    st.write(dict(zip(names, redistribute(weights, focus, shown), strict=True)))
    with price:
        st.html('<div class="section">Cost and budget</div>')
        lam = number("lam", base.lam)
        budget = number("budget", base.budget)
        st.caption("A higher λ penalizes expensive models more.")
        if data.domain:
            st.caption(f"At most USD {saved['budget'] * data.domain.scale:.2f} per 10,000 queries.")
        else:
            st.caption(f"Maximum price in {unit}.")
    with regulation:
        st.html('<div class="section">Regulatory requirements</div>')
        floors = tuple(
            number(f"R{i + 1}", val, f"{name} minimum" if synthetic_mode else f"C{i + 1} floor")
            for i, (name, val) in enumerate(zip(descriptions, base.floors, strict=True))
        )
        st.caption("A model must meet every minimum. Set a minimum to zero to remove it.")
        if data.domain:
            st.caption("These examples have no clinical interpretation.")
    extra = {}
    if synthetic_mode:
        with theory.expander("Advanced theory", expanded=axis in THEORY_LIMITS):
            st.caption(
                "The catalogue stays fixed. Use shares 0.01–0.99, b 1.1–8, c₀ 0.1–3, and d 0.1–0.9."
            )
            for col, key in zip(st.columns(len(THEORY_LIMITS)), THEORY_LIMITS, strict=True):
                with col:
                    extra[key] = number(key, getattr(base, key))
            st.caption(f"a₂ = {1 - saved['a']:.4f}")
    if data.domain:
        extra["hull"] = theory.checkbox(
            "Add joint hull restriction",
            key=widget_id("opt_hull"),
            help="Sensitivity analysis using the observed joint hull.",
        )
    s = replace(
        base,
        lam=lam,
        budget=budget,
        floors=floors,
        weights=weights,
        pin=pin,
        rule=comp if comp in RULES else None,
        **extra,
    )
    return Settings(
        s,
        Sweep(axis, low, high, count, focus),
        labels[axis],
        unit,
        descriptions,
        context,
        float(saved[axis]),
    )
