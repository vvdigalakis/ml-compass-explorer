"""Plotly views of one linked sweep. No app state or scientific fitting."""

from __future__ import annotations

from html import escape
from itertools import pairwise

import plotly.graph_objects as go

from mlc.explorer import frontier_contour, frontier_profile

NAVY = "#244e85"
GREEN = "#007668"
ORANGE = "#b45b1d"
MUTED = "#5a7182"
GRID = "#e6edf1"
SERIES = {
    "ideal": ("Continuous ideal", NAVY, "dash", "diamond"),
    "best": ("Best eligible", GREEN, "solid", "circle"),
    "baseline": ("Comparison", ORANGE, "dot", "triangle-up"),
}
CONFIG = {"displayModeBar": False, "scrollZoom": False, "responsive": True}


def _base(height, label, lo, hi, current):
    fig = go.Figure()
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=12, t=12, b=6),
        paper_bgcolor="white",
        plot_bgcolor="white",
        showlegend=False,
        font=dict(family="Arial, sans-serif", size=12, color=MUTED),
        hoverlabel=dict(bgcolor="white", font_size=13, font_color="#19344b"),
        hovermode="closest",
        dragmode=False,
    )
    fig.update_xaxes(
        title_text=escape(label),
        title_standoff=8,
        title_font_size=12,
        nticks=5,
        range=[lo, hi],
        gridcolor=GRID,
        zeroline=False,
        automargin=True,
        fixedrange=True,
    )
    fig.update_yaxes(
        gridcolor=GRID, zerolinecolor="#c3d3dd", nticks=5, automargin=True, fixedrange=True
    )
    if current is not None:
        fig.add_vline(
            x=current, line_color="#798f9d", line_dash="dot", line_width=1.5, layer="above"
        )
    return fig


def intervals(rows, axis):
    """Condense the event-augmented grid. A floor is inclusive at a model's last point."""
    bands = []
    for a, b in pairwise(rows):
        ref = b if axis.startswith("R") else a
        if axis == "weight" and a.ties and b.best and b.best.model_id in a.ties:
            ref = b
        name = ref.best.model_id if ref.best else None
        if bands and bands[-1][2] == name:
            bands[-1] = (bands[-1][0], b.x, name)
        else:
            bands.append((a.x, b.x, name))
    return bands


def choice_band(rows, settings, current):
    sw = settings.sweep
    fig = _base(116, settings.label, sw.low, sw.high, current.x)
    fig.update_layout(barmode="overlay")
    fig.update_yaxes(visible=False, range=[-0.51, 0.51])
    fig.update_xaxes(showgrid=False)
    for i, (lo, hi, name) in enumerate(intervals(rows, sw.axis)):
        selected = lo <= current.x <= hi and current.best and current.best.model_id == name
        color = GREEN if selected else ("#bcded9", "#daeeea")[i % 2]
        label = escape(name or "No eligible model")
        fig.add_bar(
            x=[hi - lo],
            base=[lo],
            y=[0],
            width=0.85,
            orientation="h",
            marker=dict(color=color if name else "#e1e7ea", line=dict(width=2, color="white")),
            text=[label],
            textposition="inside",
            insidetextanchor="middle",
            textfont=dict(size=14, color="white" if selected else "#184a48"),
            hovertemplate=f"<b>{label}</b><br>{lo:.8g} – {hi:.8g}<extra></extra>",
        )
    fig.update_layout(uniformtext=dict(minsize=10, mode="hide"))
    for pt in rows:
        if pt.ties:
            fig.add_scatter(
                x=[pt.x],
                y=[-0.36],
                mode="markers",
                marker=dict(
                    symbol="diamond", color=NAVY, size=8, line=dict(color="white", width=1)
                ),
                hovertemplate="Tie at %{x:.8g}<br>"
                + escape(" · ".join((pt.best.model_id, *pt.ties)))
                + "<extra></extra>",
            )
    return fig


def _metric(sol, key):
    if sol is None:
        return None
    return sol.capabilities[key] if isinstance(key, int) else getattr(sol, key)


def curve(rows, settings, current, key, title, *, show_ideal=True):
    sw = settings.sweep
    fig = _base(216, settings.label, sw.low, sw.high, current.x)
    points = sorted([r for r in rows if r.x != current.x] + [current], key=lambda r: r.x)
    xs = [r.x for r in points]
    if key == "count":
        shape = "vh" if sw.axis.startswith("R") else "hv"
        fig.add_scatter(
            x=xs,
            y=[r.eligible for r in points],
            mode="lines+markers",
            line=dict(color=GREEN, width=2.5, shape=shape),
            marker=dict(size=[9 if x == current.x else 4 for x in xs]),
            hovertemplate="Eligible %{y}<br>At %{x:.7g}<extra></extra>",
        )
        fig.update_yaxes(
            rangemode="tozero",
            tickformat="d",
            dtick=1 if max(r.eligible for r in points) <= 5 else None,
        )
        return fig
    if key == "cost" and min(r.scenario.budget for r in points) <= 1.5 * max(
        (sol.cost for r in points for sol in (r.ideal, r.best, r.baseline) if sol), default=0
    ):
        fig.add_scatter(
            x=xs,
            y=[r.scenario.budget for r in points],
            mode="lines",
            name="Budget",
            line=dict(color="#929eab", dash="dot", width=1.5),
            hovertemplate="Budget %{y:.6g}<extra></extra>",
        )
    for attr, (name, color, dash, marker) in SERIES.items():
        if (attr == "ideal" and not show_ideal) or (
            attr == "baseline" and not (current.scenario.pin or current.scenario.rule)
        ):
            continue
        sols = [getattr(r, attr) for r in points]
        ys = [_metric(sol, key) for sol in sols]
        shape = "linear"
        if attr != "ideal":
            shape = "vh" if sw.axis.startswith("R") else "hv"
            if (key == "value" and sw.axis in ("lam", "weight")) or (
                key == "utility" and sw.axis == "weight"
            ):
                shape = "linear"
        trace_x, trace_y, labels = [], [], []
        for i, (x, y, sol) in enumerate(zip(xs, ys, sols, strict=True)):
            # At a weight switch both choices have the same value but may have different U.
            # Extend each side to that exact point using U = V + lambda * cost.
            if (
                sw.axis == "weight"
                and attr == "best"
                and i
                and sol
                and sols[i - 1]
                and key != "value"
                and sol.model_id != sols[i - 1].model_id
            ):
                left_tie = sol.model_id in points[i - 1].ties
                j = i - 1 if left_tie else i
                side = i if left_tie else i - 1
                trace_x.append(xs[j])
                trace_y.append(
                    sols[j].value + points[j].scenario.lam * sols[side].cost
                    if key == "utility"
                    else ys[side]
                )
                labels.append(escape(sols[side].model_id))
            trace_x.append(x)
            trace_y.append(y)
            labels.append(escape(sol.model_id) if sol else "")
        fig.add_scatter(
            x=trace_x,
            y=trace_y,
            customdata=labels,
            name=name,
            mode="lines+markers",
            connectgaps=False,
            line=dict(color=color, width=2.4, dash=dash, shape=shape, simplify=False),
            marker=dict(
                color=color,
                symbol=marker,
                size=[9 if x == current.x else 4 for x in trace_x],
                line=dict(color="white", width=0.5),
            ),
            hovertemplate=f"<b>{name} · %{{customdata}}</b><br>{escape(settings.label)} %{{x:.7g}}"
            f"<br>{escape(title)} %{{y:.7g}}<extra></extra>",
        )
    return fig


def scatter(data, frame, current, axes):
    x, y = axes
    cx, cy = (data.capabilities[i] for i in axes)
    fig = _base(338, f"C{x + 1}", -0.055, 1.055, current.scenario.floors[x])
    fig.update_yaxes(title=f"C{y + 1}", range=[-0.055, 1.055])
    fig.add_hline(
        y=current.scenario.floors[y], line_color="#798f9d", line_dash="dot", line_width=1.5
    )
    hover = (
        f"<b>%{{customdata[0]}}</b><br>C{x + 1} %{{x:.5f}} · C{y + 1} %{{y:.5f}}"
        "<br>Cost %{customdata[1]:.6g}<br>Utility %{customdata[2]:.6g}"
        "<br>Value %{customdata[3]:.6g}<br>%{customdata[4]}<extra></extra>"
    )
    fig.add_scatter(
        x=list(frame[cx]),
        y=list(frame[cy]),
        mode="markers",
        marker=dict(
            size=10,
            color=["#879fad" if ok else "#d6dfe4" for ok in frame.eligible],
            line=dict(color="white", width=1),
        ),
        customdata=[
            [escape(row.model_id), row.cost, row.utility, row.value, row.eligibility]
            for row in frame.itertuples()
        ],
        hovertemplate=hover,
    )
    for attr in ("baseline", "best", "ideal"):
        sol = getattr(current, attr)
        if sol:
            label, color, _, symbol = SERIES[attr]
            fig.add_scatter(
                x=[sol.capabilities[x]],
                y=[sol.capabilities[y]],
                mode="markers",
                marker=dict(
                    size={"ideal": 13, "baseline": 24, "best": 18}[attr],
                    symbol=symbol,
                    color=color,
                    line=dict(color="white", width=2),
                ),
                customdata=[[escape(sol.model_id), sol.cost, sol.utility, sol.value, label]],
                hovertemplate=hover,
            )
    return fig


TIER_COLORS = (GREEN, NAVY, ORANGE, "#8752a4", "#ae4166")


def frontiers(data, menu, scenario):
    """Pair each displayed isoquant with its level on the full cost envelope."""
    d = data.domain
    prices, levels, costs, envelope = frontier_profile(data, scenario)
    scale = d.scale if d else 1
    unit = "USD per 10,000 queries" if d else "Credits per request"
    x_label, y_label = ("Benchmark performance", "Language") if d else ("Accuracy", "Clarity")
    profiles = _base(300, f"C1 · {x_label}", -0.04, 1.05, None)
    profiles.update_yaxes(title_text=f"C2 · {y_label}", range=[-0.04, 1.06], title_standoff=8)
    price = _base(300, unit, 0, costs[-1] * scale * 1.06, None)
    price.update_yaxes(title_text="Capability index", title_standoff=8, rangemode="tozero")
    price.add_scatter(
        x=(costs * scale).tolist(),
        y=envelope.tolist(),
        mode="lines",
        line=dict(color="#465c71", width=2.5),
        hovertemplate="Cost %{x:.3f}<br>Frontier %{y:.4f}<extra></extra>",
    )
    setters = set(d.cat.loc[d.cat.level_setting_model, "model_id"]) if d else set()
    legend = []
    markers = []
    notes = []
    c1, c2 = data.capabilities
    for i, (cost, level) in enumerate(zip(prices, levels, strict=True)):
        group = menu[menu.cost == cost]
        if group.empty:
            continue
        color = TIER_COLORS[i]
        label = (
            f"USD {cost * scale:.2f}"
            if d
            else f"Tier {group.model_id.iloc[0][0]} · {cost:.2f} credits"
        )
        legend.append((color, label))
        points = frontier_contour(data, scenario, level)
        profiles.add_scatter(
            x=points[:, 0].tolist(),
            y=points[:, 1].tolist(),
            mode="lines" if level < 1 else "markers",
            line=dict(color=color, width=2),
            marker=dict(color=color, symbol="star", size=14),
            hovertemplate=label + "<br>C1 %{x:.3f} · C2 %{y:.3f}<extra></extra>",
        )
        if d and envelope[i] > level + 1e-8:
            price.add_shape(
                type="line",
                x0=cost * scale,
                x1=cost * scale,
                y0=level,
                y1=envelope[i],
                line=dict(color=color, width=2, dash="dot"),
                layer="below",
            )
            notes.append(
                f"At {label}, the highest observed index is {level:.3f}. The frontier allows {envelope[i]:.3f}."
            )
        elif level >= 1:
            notes.append(f"At {label}, both scores can reach 1 (★).")
        price.add_scatter(
            x=[cost * scale],
            y=[level],
            mode="markers",
            marker=dict(color=color, size=11, line=dict(width=1.5, color="white")),
            hovertemplate=label + "<br>Tier level %{y:.4f}<extra></extra>",
        )
        markers.append(
            go.Scatter(
                x=group[c1].tolist(),
                y=group[c2].tolist(),
                text=group.model_id.tolist(),
                mode="markers" if d else "markers+text",
                textposition="bottom left" if i == 0 else "top right",
                textfont=dict(color=color, size=13),
                marker=dict(color=color, size=10, line=dict(width=1.2, color="white")),
                hovertemplate="<b>%{text}</b><br>"
                + label
                + "<br>C1 %{x:.3f} · C2 %{y:.3f}<extra></extra>",
            )
        )
    profiles.add_traces(markers)
    highlight = menu[menu.model_id.isin(setters)]
    if not highlight.empty:
        profiles.add_scatter(
            x=highlight[c1].tolist(),
            y=highlight[c2].tolist(),
            mode="markers",
            marker=dict(symbol="circle-open", color="#19344b", size=16, line_width=1.5),
            hoverinfo="skip",
        )
    return profiles, price, legend, " ".join(notes)
