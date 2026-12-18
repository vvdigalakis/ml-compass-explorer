// Browser version of src/mlc/explorer.py. No network access or session state.
"use strict";
const Compass = (() => {
  const D = compassData,
    { min, max, abs, exp, log, pow } = Math;
  const last = (a) => a[a.length - 1];
  const span = (a, b, n) =>
    Array.from({ length: n }, (_, i) => (i === n - 1 ? b : a + ((b - a) * i) / (n - 1)));
  const clamp = (x, l, h) => min(h, max(l, x));
  const dot = (a, b) => a.reduce((sum, x, i) => sum + x * b[i], 0);
  const mix = (a, b, t) => a + (b - a) * t;
  const tol = 1e-8;
  const cmax = last(D.prices);
  const rankByCost = (a, b) => a.cost - b.cost || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  function shares(w, i, x) {
    const rest = w.reduce((n, v, j) => (j === i ? n : n + v), 0);
    return w.map((v, j) => (j === i ? x : (1 - x) * (rest ? v / rest : 1 / (w.length - 1))));
  }
  function initial(mode, preset) {
    const hb = mode === "health";
    const p = hb ? D.presets[preset || "S2"] : { lam: 1.1, budget: 1, floors: [0.1, 0.1] };
    return {
      ...p,
      floors: [...p.floors],
      weights: hb ? [...D.equal] : [0.5, 0.5],
      mode,
      a: 0.5,
      b: 2.5,
      c0: 1,
      d: 0.3,
      hull: false,
      compare: hb ? "benchmark_rank" : "",
      focus: 0,
    };
  }
  function at(s, key, x) {
    if (key === "weight") return { ...s, weights: shares(s.ratios || s.weights, s.focus, x) };
    if (key.startsWith("R"))
      return { ...s, floors: s.floors.map((v, i) => (key === "R" + (i + 1) ? x : v)) };
    return { ...s, [key]: x };
  }
  const position = (s, key) =>
    key === "weight"
      ? s.weights[s.focus]
      : key.startsWith("R")
        ? s.floors[Number(key.slice(1)) - 1]
        : s[key];
  function fitted(x, y, w) {
    let u = 0;
    for (let i = 0; i < w.length; ++i)
      if (w[i]) u += w[i] / (1 + exp(-(D.alpha[i] + D.beta[i][0] * x + D.beta[i][1] * y)));
    return u;
  }
  function score(m, s) {
    const utility =
      s.mode === "health" ? fitted(...m.x, s.weights) : dot(s.supplied ? m.u : m.x, s.weights);
    const excluded = [];
    if (m.cost > s.budget + 1e-12) excluded.push("Budget");
    m.x.forEach((v, i) => {
      if (v < s.floors[i]) excluded.push("C" + (i + 1) + " floor");
    });
    const value = utility - s.lam * m.cost;
    if (!Number.isFinite(value)) throw Error("The value overflowed. Check your units.");
    return { ...m, utility, value, excluded };
  }
  function choose(models, s) {
    const rows = models.map((m) => score(m, s));
    const eligible = rows.filter((m) => !m.excluded.length);
    let best = null,
      baseline = null,
      ties = [];
    if (eligible.length) {
      const top = eligible.reduce((v, m) => max(v, m.value), -Infinity);
      [best, ...ties] = eligible
        .filter((m) => m.value >= top - 8 * Number.EPSILON * max(1, abs(top)))
        .sort(rankByCost);
      if (s.compare?.startsWith("pin:"))
        baseline = eligible.find((m) => m.id === s.compare.slice(4)) || null;
      else if (s.compare) {
        const rule = (m) => (s.compare === "benchmark_rank" ? m.benchmark : m.benchmark / m.cost);
        baseline = [...eligible].sort((a, b) => rule(b) - rule(a) || rankByCost(a, b))[0];
      }
    }
    return { rows, eligible, best, ties: ties.map((m) => m.id), baseline };
  }

  // Theorem 1. Solve the multiplier equations in log space, including zero floors.
  function bisect(lo, hi, below) {
    for (let k = 0; k < 72; k++) {
      const m = (lo + hi) / 2;
      if (below(m)) lo = m;
      else hi = m;
    }
    return (lo + hi) / 2;
  }
  const ces = (x, a, b) => pow(a[0] * x[0] ** b + a[1] * x[1] ** b, 1 / b);
  const power = (s, c) => s.c0 * c ** s.d;
  function synthetic(s) {
    const a = [s.a, 1 - s.a],
      b = s.b,
      bd = b * s.d,
      cap = power(s, s.budget);
    const need = ces(s.floors, a, b);
    const make = (x, cost) => ({ x, cost, utility: dot(x, s.weights) });
    if (need > cap + 1e-14) return null;
    if (abs(need - cap) <= 1e-14) return make([...s.floors], s.budget);
    const ratio = s.weights.map((w, i) => log(w) - log(a[i] * b));
    function path(u) {
      const lx = ratio.map((r, i) => clamp((r - u) / (b - 1), log(s.floors[i]), 0));
      const peak = max(...lx);
      const lc =
        (peak + log(a[0] * exp(b * (lx[0] - peak)) + a[1] * exp(b * (lx[1] - peak))) / b - log(s.c0)) /
        s.d;
      return { x: lx.map(exp), lc, lh: u + b * log(s.c0) + log(bd) + (bd - 1) * lc };
    }
    const u = s.lam ? bisect(-1000, 1000, (t) => path(t).lh < log(s.lam)) : -60;
    let p = path(u);
    if (p.lc > log(s.budget)) {
      p = path(bisect(u, 1000, (t) => path(t).lc > log(s.budget)));
      return make(p.x, s.budget);
    }
    return make(p.x, exp(p.lc));
  }

  // HealthBench. Every fitted slope is nonnegative (checked by build_pages.py).
  // At fixed cost and C1 we only need the highest feasible C2. Search each
  // price interval separately, refining sampled peaks and checking the endpoints.
  function maximize(f, l, h, n = 9) {
    let best = null;
    function take(x) {
      const p = f(x);
      if (p && (!best || p.value > best.value || (p.value === best.value && p.cost < best.cost)))
        best = p;
      return p?.value ?? -Infinity;
    }
    if (h - l <= 1e-13) {
      take(l);
      return best;
    }
    const grid = span(l, h, n),
      v = grid.map(take);
    function refine(a, b) {
      const g = 0.6180339887498949;
      let x = b - g * (b - a),
        y = a + g * (b - a),
        u = take(x),
        w = take(y);
      for (let i = 0; i < 42 && b - a > 1e-12; i++) {
        if (u >= w) {
          b = y;
          y = x;
          w = u;
          x = b - g * (b - a);
          u = take(x);
        } else {
          a = x;
          x = y;
          u = w;
          y = a + g * (b - a);
          w = take(y);
        }
      }
    }
    for (let i = 0; i < n; i++) {
      if (!Number.isFinite(v[i]) || v[i] < v[i - 1] || v[i] < v[i + 1]) continue;
      if (v[i] === v[i - 1] && v[i] === v[i + 1]) continue;
      refine(grid[max(0, i - 1)], grid[min(n - 1, i + 1)]);
    }
    return best;
  }
  function bounds(i, c, floors) {
    const t = clamp((c - D.prices[i]) / (D.prices[i + 1] - D.prices[i]), 0, 1);
    const interp = (a, k) => mix(a[i][k], a[i + 1][k], t);
    return {
      l: [0, 1].map((k) => max(floors[k], interp(D.lo, k))),
      h: [0, 1].map((k) => interp(D.hi, k)),
      level: mix(D.envelope[i], D.envelope[i + 1], t),
    };
  }
  function tier(c) {
    let i = 0;
    while (i < D.prices.length - 2 && c > D.prices[i + 1]) i++;
    return i;
  }
  const other = (level, x, a, b, i) => pow(max(0, (level ** b - a[i] * x ** b) / a[1 - i]), 1 / b);
  function slice(i, c, s) {
    const { l, h, level } = bounds(i, c, s.floors);
    const candidate = (x, y) => {
      const utility = fitted(x, y, s.weights);
      return { x: [x, y], cost: c, utility, value: utility - s.lam * c };
    };
    if (s.hull) return hullSlice(l, h, c, candidate);
    if (l[0] > h[0] + 1e-10 || l[1] > h[1] + 1e-10 || ces(l, D.a, D.b) > level + 1e-10) return null;
    const end = min(h[0], other(level, l[1], D.a, D.b, 1));
    const start = min(end, max(l[0], other(level, h[1], D.a, D.b, 1)));
    return maximize((x) => candidate(x, min(h[1], other(level, x, D.a, D.b, 0))), start, end, 9);
  }
  // Intersecting the optional hull with the tier box gives a polygon. The
  // concave envelope contains the whole joint hull by convexity of the CES norm.
  // Clip by every fitted half-space and test the final point again independently.
  function hullSlice(l, h, c, make) {
    let poly = [
      [l[0], l[1]],
      [h[0], l[1]],
      [h[0], h[1]],
      [l[0], h[1]],
    ];
    for (const [a, b, z, d] of D.hull) {
      if (!poly.length) return null;
      const distance = (p) => a * p[0] + b * p[1] + (z * c) / cmax + d;
      const next = [];
      let p = last(poly),
        u = distance(p);
      for (const q of poly) {
        const v = distance(q);
        if (u < 0 !== v < 0) next.push([mix(p[0], q[0], u / (u - v)), mix(p[1], q[1], u / (u - v))]);
        if (v <= 1e-12) next.push(q);
        p = q;
        u = v;
      }
      poly = next;
    }
    let best = null;
    for (let j = 0; j < poly.length; j++) {
      const p = poly[j],
        q = poly[(j + 1) % poly.length];
      // Vertices are ordered counterclockwise. Only negatively sloping
      // upper edges can admit an interior maximizer.
      const trial =
        p[0] > q[0] + 1e-11 && q[1] > p[1] + 1e-11
          ? maximize((t) => make(mix(p[0], q[0], t), mix(p[1], q[1], t)), 0, 1, 5)
          : make(...p);
      if (!best || trial.value > best.value) best = trial;
    }
    return best;
  }
  // Project each tier's hull, range and floor inequalities onto the cost axis.
  // Pairwise intersections in (x,y) are affine in normalized cost. Clip their
  // cost intervals to every remaining inequality to retain narrow feasible sets.
  function hullCosts(i, floors) {
    const low = D.prices[i] / cmax,
      high = D.prices[i + 1] / cmax;
    const planes = [...D.hull, [-1, 0, 0, floors[0]], [0, -1, 0, floors[1]]];
    for (const [arr, sign] of [
      [D.lo, -1],
      [D.hi, 1],
    ]) {
      for (let j = 0; j < 2; j++) {
        const slope = (arr[i + 1][j] - arr[i][j]) / (high - low);
        planes.push([
          j === 0 ? sign : 0,
          j === 1 ? sign : 0,
          -sign * slope,
          -sign * (arr[i][j] - low * slope),
        ]);
      }
    }
    const costs = [];
    for (let j = 0; j < planes.length; j++) {
      const [a, b, c, d] = planes[j];
      for (let k = 0; k < j; k++) {
        const [e, f, g, h] = planes[k],
          det = a * f - b * e;
        if (abs(det) < 1e-13) continue;
        const x0 = (b * h - d * f) / det,
          x1 = (b * g - c * f) / det,
          y0 = (d * e - a * h) / det,
          y1 = (c * e - a * g) / det;
        let lo = low,
          hi = high;
        for (const [u, v, w, z] of planes) {
          const slope = u * x1 + v * y1 + w,
            intercept = u * x0 + v * y0 + z;
          if (abs(slope) < 1e-11) {
            if (intercept > 1e-11) {
              hi = -1;
              break;
            }
          } else if (slope > 0) hi = min(hi, -intercept / slope);
          else lo = max(lo, -intercept / slope);
          if (hi < lo - 1e-11) break;
        }
        if (hi >= lo - 1e-11) costs.push(clamp(lo, low, high) * cmax, clamp(hi, low, high) * cmax);
      }
    }
    return costs.sort((a, b) => a - b).filter((c, k, a) => !k || c - a[k - 1] > 1e-10);
  }
  function costs(i, s) {
    const lo = D.prices[i],
      hi = min(s.budget, D.prices[i + 1]);
    if (hi < lo - 1e-12) return [];
    if (s.hull) {
      const xs = hullCosts(i, s.floors);
      if (!xs.length || xs[0] > hi + 1e-12) return [];
      return [...xs.filter((c) => c < hi - 1e-12), min(hi, last(xs))];
    }
    // The maximum constraint violation at the lowest allowable profile is
    // convex within a price interval, so its sublevel set is an interval.
    function excess(c) {
      const { l, h, level } = bounds(i, c, s.floors);
      return max(l[0] - h[0], l[1] - h[1], ces(l, D.a, D.b) - level);
    }
    let mid = lo;
    if (excess(lo) > 0) {
      mid = excess(hi) <= 0 ? hi : maximize((c) => ({ cost: c, value: -excess(c) }), lo, hi, 5).cost;
      if (excess(mid) > 1e-11) return [];
    }
    return [
      excess(lo) <= 0 ? lo : bisect(lo, mid, (c) => excess(c) > 0),
      excess(hi) <= 0 ? hi : bisect(mid, hi, (c) => excess(c) <= 0),
    ];
  }
  function healthTarget(s, eligible) {
    let best = null;
    function take(p) {
      if (!p) return;
      if (!best || p.value > best.value || (p.value === best.value && p.cost < best.cost)) best = p;
    }
    for (const m of eligible) take({ x: m.x, cost: m.cost, value: m.value, utility: m.utility });
    for (let i = 0; i < D.prices.length - 1; i++) {
      const xs = costs(i, s);
      if (xs.length === 1) take(slice(i, xs[0], s));
      for (let k = 1; k < xs.length; k++) {
        take(maximize((c) => slice(i, c, s), xs[k - 1], xs[k], s.hull ? 5 : 13));
      }
    }
    return best;
  }

  function evaluate(models, s) {
    const r = choose(models, s);
    let ideal = null,
      status = "unavailable",
      outside = [],
      binding = [],
      violation = null;
    if (s.mode !== "csv") {
      const hb = s.mode === "health";
      if (!hb)
        outside = r.eligible
          .filter((m) => ces(m.x, [s.a, 1 - s.a], s.b) > power(s, m.cost) + tol)
          .map((m) => m.id);
      ideal = hb ? healthTarget(s, r.eligible) : synthetic(s);
      const impossible =
        hb &&
        (s.budget < D.prices[0] - 1e-12 ||
          ces(s.floors, D.a, D.b) > bounds(tier(s.budget), s.budget, s.floors).level + tol);
      status = ideal ? "solved" : !hb || impossible ? "infeasible" : "unresolved";
      if (ideal) {
        const { x, cost, utility } = ideal;
        ideal.id = "Ideal";
        ideal.value = utility - s.lam * cost;
        const slack = { budget: s.budget - cost };
        if (hb) {
          const q = bounds(tier(cost), cost, [0, 0]);
          slack.envelope = q.level - ces(x, D.a, D.b);
          slack["minimum cost"] = cost - D.prices[0];
          slack["maximum cost"] = cmax - cost;
          for (let j = 0; j < 2; j++) {
            slack["C" + (j + 1) + " tier minimum"] = x[j] - q.l[j];
            slack["C" + (j + 1) + " tier maximum"] = q.h[j] - x[j];
          }
          if (s.hull)
            slack["joint hull"] = -max(
              ...D.hull.map(([a, b, c, d]) => a * x[0] + b * x[1] + (c * cost) / cmax + d),
            );
        } else slack.frontier = power(s, cost) - ces(x, [s.a, 1 - s.a], s.b);
        x.forEach((v, j) => {
          slack["C" + (j + 1) + " floor"] = v - s.floors[j];
          slack["C" + (j + 1) + " ceiling"] = 1 - v;
        });
        violation = max(0, -min(...Object.values(slack)));
        if (
          !(violation <= tol && Number.isFinite(ideal.value)) ||
          (!outside.length && r.best && ideal.value < r.best.value - tol)
        ) {
          ideal = null;
          status = "unresolved";
        } else binding = Object.keys(slack).filter((k) => abs(slack[k]) <= tol);
      }
    }
    const comparable = ideal && r.best && !outside.length;
    return {
      ...r,
      s,
      ideal,
      status,
      outside,
      binding,
      violation,
      catalog: comparable ? ideal.value - r.best.value : null,
      rule: r.baseline ? r.best.value - r.baseline.value : null,
      total: comparable && r.baseline ? ideal.value - r.baseline.value : null,
    };
  }

  // Affine upper envelope as in mlc.lambda_paths. Breakpoints enter the grid
  // independently of resolution. Floor thresholds include the model on the left.
  function events(models, s, key, low, high) {
    let xs = [];
    if (key === "budget") xs = models.map((m) => m.cost);
    if (key.startsWith("R")) xs = models.map((m) => m.x[Number(key.slice(1)) - 1]);
    if (key === "lam" || key === "weight") {
      const lines = choose(models, s)
        .eligible.map((m) => {
          if (key === "lam") return { b: m.utility, k: -m.cost };
          const b = score(m, at(s, key, 0)).value;
          return { b, k: score(m, at(s, key, 1)).value - b };
        })
        .sort((p, q) => p.k - q.k || q.b - p.b);
      const stack = [];
      for (const line of lines) {
        if (last(stack)?.k === line.k) continue;
        while (stack.length) {
          const prev = last(stack);
          line.from = (prev.b - line.b) / (line.k - prev.k);
          if (line.from > prev.from) break;
          stack.pop();
        }
        if (!stack.length) line.from = -Infinity;
        stack.push(line);
      }
      xs = stack.map((l) => l.from);
    }
    return [...new Set(xs.filter((x) => x > low && x < high))].sort((a, b) => a - b);
  }
  function sweep(models, s, key, low, high, count) {
    const boundaries = [low, ...events(models, s, key, low, high), high];
    const grid = new Set([...span(low, high, count), ...boundaries]);
    const bands = [];
    for (let i = 1; i < boundaries.length; i++) {
      const l = boundaries[i - 1],
        h = boundaries[i],
        mid = (l + h) / 2;
      const best = choose(models, at(s, key, mid)).best;
      if (key === "weight" || key === "lam") {
        const step = Math.min((h - l) / 2, 1e-7 * Math.max(1, Math.abs(l), Math.abs(h)));
        // Preserve both one-sided choices when the tie at the breakpoint favors either model.
        if (i > 1) grid.add(l + step);
        if (i < boundaries.length - 1) grid.add(h - step);
        if (key === "weight") grid.add(mid);
      }
      if (bands.length && last(bands).id === best?.id) last(bands).high = h;
      else bands.push({ low: l, high: h, id: best?.id });
    }
    const cur = position(s, key);
    if (cur >= low && cur <= high) grid.add(cur);
    // Sample on each side of a jump so that step plots show the correct limits.
    for (const x of boundaries) {
      const dx = max(1, abs(x)) * 3e-12;
      if (key.startsWith("R") && x + dx < high) grid.add(x + dx);
      if (key === "budget" && x - dx > low) grid.add(x - dx);
    }
    const points = Array.from(grid)
      .sort((a, b) => a - b)
      .map((x) => {
        const r = evaluate(models, at(s, key, x));
        return { ...r, x, rows: undefined, eligible: r.eligible.length };
      });
    return { points, bands };
  }
  function contour(level, weights, b) {
    if (level >= 1) return [[1, 1]];
    return [
      ...span(other(level, 1, weights, b, 1), level, 101).map((x) => [
        x,
        other(level, x, weights, b, 0),
      ]),
      ...span(level, other(level, 1, weights, b, 0), 101)
        .slice(1)
        .map((y) => [other(level, y, weights, b, 1), y]),
    ];
  }
  return { evaluate, initial, at, position, shares, sweep, events, span, contour, power, ces, choose };
})();
