"use strict";
const esc = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const fmt = (n, d = 5) => (Number.isFinite(n) ? Number(n.toPrecision(d)).toString() : "—");
const Charts = (() => {
  const colors = ["#007669", "#31598e", "#b65f19", "#84509f", "#ae4166"],
    gray = "#587084";
  const tooltip = document.createElement("div");
  tooltip.id = "tooltip";
  tooltip.hidden = true;
  document.body.appendChild(tooltip);
  function hover(e, text) {
    tooltip.textContent = text;
    tooltip.hidden = false;
    tooltip.style.left =
      Math.max(6, Math.min(innerWidth - tooltip.offsetWidth - 8, e.clientX + 12)) + "px";
    tooltip.style.top =
      Math.max(6, Math.min(innerHeight - tooltip.offsetHeight - 8, e.clientY + 16)) + "px";
  }
  function legend(entries) {
    return (
      '<div class="legend">' +
      entries
        .map(
          ([c, label, mark]) =>
            '<span style="color:' + c + '">' + (mark || "●") + " " + esc(label) + "</span>",
        )
        .join("") +
      "</div>"
    );
  }
  function plot(title, label, domain, range, current = null) {
    const width = innerWidth < 500 ? 320 : 462,
      height = 240,
      L = 49,
      R = width - 19,
      T = 17,
      B = 191;
    const x = (n) => L + ((R - L) * (n - domain[0])) / (domain[1] - domain[0]);
    const y = (n) => B - ((B - T) * (n - range[0])) / (range[1] - range[0]);
    const nodes = [];
    const text = (a, b, s, anchor = "middle", attrs = "") =>
      nodes.push(
        '<text x="' +
          a +
          '" y="' +
          b +
          '" text-anchor="' +
          anchor +
          '" ' +
          attrs +
          ">" +
          esc(s) +
          "</text>",
      );
    const line = (a, b, c, d, stroke = "#e0e8ed", dash = "") =>
      nodes.push(
        '<path d="M' +
          a +
          " " +
          b +
          "L" +
          c +
          " " +
          d +
          '" stroke="' +
          stroke +
          '" stroke-dasharray="' +
          dash +
          '"/>',
      );
    for (const v of Compass.span(...domain, 5)) {
      line(x(v), T, x(v), B);
      text(x(v), B + 19, fmt(v, 3));
    }
    for (const v of Compass.span(...range, 5)) {
      line(L, y(v), R, y(v));
      text(L - 7, y(v) + 4, fmt(v, 3), "end");
    }
    text((L + R) / 2, height - 6, label);
    if (current !== null) line(x(current), T, x(current), B, "#687d90", "4 3");
    function path(pairs, c, dash = "", thick = 2.3) {
      let data = "",
        move = true;
      for (const [a, b] of pairs) {
        if (!Number.isFinite(b)) {
          move = true;
          continue;
        }
        data += (move ? "M" : "L") + x(a).toFixed(3) + " " + y(b).toFixed(3);
        move = false;
      }
      if (data)
        nodes.push(
          '<path d="' +
            data +
            '" stroke="' +
            c +
            '" fill="none" stroke-width="' +
            thick +
            '" stroke-linejoin="round" stroke-dasharray="' +
            dash +
            '"/>',
        );
    }
    function mark(a, b, c, hint, kind = "circle", r = 5) {
      const attrs = 'fill="' + c + '" stroke="white" stroke-width="1.4"';
      const tip = hint ? ' data-hint="' + esc(hint) + '"' : "";
      const point =
        kind === "diamond"
          ? '<path d="M0 -7 L7 0 0 7 -7 0Z" ' + attrs + "/>"
          : kind === "square"
            ? '<rect x="-6" y="-6" width="12" height="12" ' + attrs + "/>"
            : '<circle r="' + r + '" ' + attrs + "/>";
      nodes.push(
        '<g transform="translate(' +
          x(a) +
          " " +
          y(b) +
          ')"' +
          tip +
          ">" +
          point +
          (kind === "ring" ? '<circle r="8" fill="none" stroke="#162e48" stroke-width="1.5"/>' : "") +
          "</g>",
      );
    }
    function render(note = "", index = "") {
      const action =
        current !== null
          ? ' class="interactive" data-curve="' +
            index +
            '" data-left="' +
            L +
            '" data-right="' +
            R +
            '"'
          : "";
      return (
        '<div class="plot"><h3>' +
        esc(title) +
        '</h3><svg role="img" aria-label="' +
        esc(title + " by " + label) +
        '" viewBox="0 0 ' +
        width +
        " " +
        height +
        '"' +
        action +
        ">" +
        nodes.join("") +
        "</svg>" +
        (note ? "<small>" + esc(note) + "</small>" : "") +
        "</div>"
      );
    }
    return { path, mark, text, x, y, render };
  }
  function pointHint(m, i = 0, j = 1) {
    return (
      m.id +
      "\nC" +
      (i + 1) +
      " " +
      fmt(m.x[i]) +
      " · C" +
      (j + 1) +
      " " +
      fmt(m.x[j]) +
      "\nCost " +
      fmt(m.cost) +
      (m.utility == null ? "" : " · V " + fmt(m.value))
    );
  }
  function frontier(models, s, names, filter) {
    const d = compassData,
      h = s.mode === "health";
    const prices = h ? d.prices : [...new Set(models.map((m) => m.cost))].sort((a, b) => a - b);
    const scale = h ? d.scale : 1,
      a = h ? d.a : [s.a, 1 - s.a],
      b = h ? d.b : s.b;
    const levels = h ? d.levels : prices.map((c) => Compass.power(s, c));
    const costs = h
      ? prices
      : Compass.span(0, prices.at(-1) * 1.1, 181).map((x) => x ** 3 / (prices.at(-1) * 1.1) ** 2);
    const envelope = h ? d.envelope : costs.map((c) => Compass.power(s, c));
    const left = plot("Capability trade-off", "C1 · " + names[0], [0, 1], [0, 1]);
    const right = plot(
      "Cost frontier",
      h ? "USD per 10,000 queries" : "Credits per request",
      [0, scale * costs.at(-1) * 1.04],
      [0, Math.ceil(envelope.at(-1) * 5.01) / 5],
    );
    const items = [],
      notes = [];
    right.path(
      costs.map((v, i) => [v * scale, envelope[i]]),
      gray,
    );
    for (let i = 0; i < prices.length; i++) {
      if (filter >= 0 && filter !== i) continue;
      const cost = prices[i] * scale,
        level = levels[i],
        color = colors[i];
      const label = h
        ? "USD " + cost.toFixed(2)
        : "Tier " + "AB"[i] + " · " + cost.toFixed(2) + " credits";
      items.push([color, label]);
      if (level < 1) left.path(Compass.contour(level, a, b), color);
      else {
        left.mark(1, 1, color, label + " · Both maxima attainable", "diamond");
        notes.push(label + " allows both scores to reach 1.");
      }
      if (h && envelope[i] - level > 1e-8) {
        right.path(
          [
            [cost, level],
            [cost, envelope[i]],
          ],
          color,
          "3 3",
        );
        notes.push(
          "At " +
            label +
            ", the observed maximum is " +
            fmt(level, 3) +
            " and the envelope allows " +
            fmt(envelope[i], 3) +
            ".",
        );
      }
      right.mark(
        cost,
        level,
        color,
        label + "\nTier index " + fmt(level) + " · Limit " + fmt(h ? envelope[i] : level),
      );
    }
    for (const m of models) {
      const i = prices.indexOf(m.cost);
      if (filter >= 0 && filter !== i) continue;
      const [x, y] = m.x;
      left.mark(x, y, colors[i], pointHint(m), h && d.setters.includes(m.id) ? "ring" : "circle");
      if (!h)
        left.text(
          left.x(x) + (i ? 7 : -7),
          left.y(y) + (i ? -7 : 15),
          m.id,
          i ? "start" : "end",
          'class="label"',
        );
    }
    return (
      legend(items) +
      '<div class="charts">' +
      left.render(
        "Vertical axis · C2 " +
          names[1] +
          ". Each curve shows one price. " +
          (h ? "Rings identify the models setting the observed levels." : "Dots show the six models."),
      ) +
      right.render(
        "The line bounds the combined capability index before budget and minimum scores. " +
          notes.join(" "),
      ) +
      "</div>"
    );
  }
  function map(r, names, i, j) {
    const p = plot("Model profiles · C" + (j + 1) + " vs C" + (i + 1), names[i], [0, 1], [0, 1]);
    for (const m of r.rows)
      p.mark(
        m.x[i],
        m.x[j],
        m.excluded.length ? "#d1dade" : "#829aaf",
        pointHint(m, i, j),
        "circle",
        4.5,
      );
    for (const [m, c, k] of [
      [r.baseline, colors[2], "square"],
      [r.ideal, colors[1], "diamond"],
      [r.best, colors[0], "circle"],
    ]) {
      if (m) p.mark(m.x[i], m.x[j], c, pointHint(m, i, j), k, 5.5);
    }
    return p.render("Vertical axis · " + names[j] + ". Faint dots are excluded.");
  }
  const style = {
    best: [colors[0], "Best eligible", "", "circle"],
    ideal: [colors[1], "Continuous ideal", "7 4", "diamond"],
    baseline: [colors[2], "Comparison", "2 4", "square"],
    catalog: [colors[1], "Catalogue regret", "7 4", "diamond"],
    rule: [colors[2], "Rule regret", "2 4", "square"],
    total: [colors[0], "Total regret", "", "circle"],
  };
  function curves(div, sweep, s, names, axis, label, unit, onPick) {
    const { points, bands } = sweep,
      current = Compass.position(s, axis);
    const keys = ["best", ...(s.mode === "csv" ? [] : ["ideal"]), ...(s.compare ? ["baseline"] : [])];
    const fields = [
      ["Net value V", "value"],
      ["Utility U", "utility"],
      ["Spending · " + unit, "cost"],
      ...names.map((v, i) => ["C" + (i + 1) + " · " + v, i]),
    ];
    const gaps = (s.mode !== "csv" ? ["catalog"] : []).concat(
      s.compare ? (s.mode === "csv" ? ["rule"] : ["rule", "total"]) : [],
    );
    if (gaps.length) fields.push(["Regret · absolute value", "gap"]);
    const graphs = fields.map(([title, f], i) => {
      const lines = (f === "gap" ? gaps : keys).map((key) => {
        const val = (p) => (f === "gap" ? p[key] : typeof f === "number" ? p[key]?.x[f] : p[key]?.[f]);
        const pairs = [];
        let prev;
        for (const p of points) {
          const v = val(p);
          if (prev && (typeof f !== "string" || f === "cost")) {
            if (key !== "ideal" && Number.isFinite(v) && Number.isFinite(val(prev))) {
              const stepAt = axis.startsWith("R") ? prev.x : p.x;
              pairs.push([stepAt, val(prev)], [stepAt, v]);
            }
          }
          pairs.push([p.x, v]);
          prev = p;
        }
        return { key, pairs, val };
      });
      let lo = Infinity,
        hi = -Infinity;
      for (const { pairs } of lines)
        for (const [, v] of pairs)
          if (Number.isFinite(v)) {
            lo = Math.min(lo, v);
            hi = Math.max(hi, v);
          }
      if (lo === Infinity)
        return (
          '<div class="tile"><h3>' + esc(title) + "</h3><p>No comparable values in this range.</p></div>"
        );
      const pad = (hi - lo || Math.abs(hi) || 1) * 0.08;
      const plotter = plot(title, label, [points[0].x, points.at(-1).x], [lo - pad, hi + pad], current);
      for (const { key, pairs, val } of [...lines].reverse()) {
        const [c, , dash, marker] = style[key];
        plotter.path(pairs, c, dash);
        for (let j = 0; j < points.length; j++) {
          const p = points[j],
            v = val(p);
          if (
            Number.isFinite(v) &&
            (p.x === current ||
              (!Number.isFinite(val(points[j - 1] || {})) && !Number.isFinite(val(points[j + 1] || {}))))
          )
            plotter.mark(p.x, v, c, null, marker);
        }
      }
      return plotter.render(
        f === "gap"
          ? gaps
              .map((k) => style[k][1] + " " + { catalog: "◆", rule: "■", total: "●" }[k])
              .join("   ·   ")
          : "",
        i,
      );
    });
    const key = keys.map((k) => [style[k][0], style[k][1], { best: "●", ideal: "◆", baseline: "■" }[k]]);
    const warning = points.filter((p) => p.outside.length || p.status === "unresolved").length;
    div.innerHTML =
      '<h3>Which model wins?</h3><div class="band">' +
      bands
        .map(
          (b, i) =>
            '<button data-band="' +
            i +
            '" style="flex-grow:' +
            (b.high - b.low) +
            '" aria-current="' +
            (current >= b.low && current <= b.high) +
            '" title="' +
            esc((b.id || "None") + " · " + fmt(b.low) + " to " + fmt(b.high)) +
            '">' +
            esc(b.id || "None") +
            "</button>",
        )
        .join("") +
      '</div><div id="switches">' +
      bands
        .map(
          (b, i) =>
            '<button data-band="' +
            i +
            '">' +
            esc(b.id || "None") +
            " · " +
            fmt(b.low, 4) +
            " – " +
            fmt(b.high, 4) +
            "</button>",
        )
        .join("") +
      "</div><small>Select an interval or a plotted point. The guide marks your current setting. Exact ties favor lower cost, then model ID.</small>" +
      legend(key) +
      (warning
        ? '<p class="notice">Some settings exceed the assumed frontier or lack a verified target. Gaps are omitted there.</p>'
        : "") +
      '<div class="charts">' +
      graphs.join("") +
      "</div>";
    div.querySelectorAll("[data-band]").forEach(
      (btn) =>
        (btn.onclick = () => {
          const b = bands[+btn.dataset.band];
          onPick((b.low + b.high) / 2);
        }),
    );
    div.querySelectorAll(".interactive").forEach((svg) => {
      const f = fields[+svg.dataset.curve][1];
      function nearest(e) {
        const a = svg.getBoundingClientRect(),
          t =
            (((e.clientX - a.left) / a.width) * svg.viewBox.baseVal.width - svg.dataset.left) /
            (svg.dataset.right - svg.dataset.left);
        const x = points[0].x + t * (points.at(-1).x - points[0].x);
        return points.reduce((p, q) => (Math.abs(p.x - x) <= Math.abs(q.x - x) ? p : q));
      }
      svg.onpointermove = (e) => {
        const p = nearest(e);
        const lines = (f === "gap" ? gaps : keys).map(
          (k) =>
            style[k][1] +
            "  " +
            fmt(f === "gap" ? p[k] : typeof f === "number" ? p[k]?.x[f] : p[k]?.[f]),
        );
        hover(e, [label + "  " + fmt(p.x), p.best?.id || "No eligible model", ...lines].join("\n"));
      };
      svg.onpointerleave = () => (tooltip.hidden = true);
      svg.onclick = (e) => {
        tooltip.hidden = true;
        onPick(nearest(e).x);
      };
    });
  }
  document.addEventListener("pointerover", (e) => {
    const m = e.target.closest("[data-hint]");
    if (m) hover(e, m.dataset.hint);
  });
  document.addEventListener("pointerout", (e) => {
    if (e.target.closest("[data-hint]")) tooltip.hidden = true;
  });
  return { curves, frontier, map, legend };
})();
