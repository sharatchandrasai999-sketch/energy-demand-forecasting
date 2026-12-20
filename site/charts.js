/* Tiny dependency-free SVG chart kit: line/area/band/dots, bars, heatmap, with tooltips and draw-in animation. */
(() => {
  const NS = "http://www.w3.org/2000/svg";
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  function svgEl(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs || {}) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  const scale = (d0, d1, r0, r1) => {
    const f = v => r0 + ((v - d0) / ((d1 - d0) || 1)) * (r1 - r0);
    f.invert = p => d0 + ((p - r0) / ((r1 - r0) || 1)) * (d1 - d0);
    return f;
  };
  function niceTicks(min, max, count = 5) {
    const range = max - min || 1;
    let step = Math.pow(10, Math.floor(Math.log10(range / count)));
    const err = (count / range) * step;
    if (err <= 0.15) step *= 10; else if (err <= 0.35) step *= 5; else if (err <= 0.75) step *= 2;
    const out = [];
    for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }
  // all timestamps are treated as UTC "wall clock" so DST never shifts the data
  const parseT = s => Date.parse(s.length <= 10 ? s + "T00:00:00Z" : s.replace(" ", "T") + ":00Z");
  const H = 3600e3, D = 24 * H;
  function timeTicks(t0, t1, width) {
    const span = t1 - t0, maxN = Math.max(2, Math.floor(width / 80));
    const d0 = new Date(t0), out = [];
    if (span > 3 * 365 * D) {
      const k = Math.ceil(span / (365.25 * D) / maxN);
      for (let y = d0.getUTCFullYear() + 1; ; y += k) { const t = Date.UTC(y, 0, 1); if (t > t1) break; out.push([t, String(y)]); }
    } else if (span > 50 * D) {
      const k = Math.ceil(span / (30.4 * D) / maxN);
      let y = d0.getUTCFullYear(), m = d0.getUTCMonth() + 1;
      for (;;) { const t = Date.UTC(y, m, 1); if (t > t1) break; out.push([t, MON[m % 12] + (m % 12 === 0 ? " " + (y + Math.floor(m / 12)) : "")]); m += k; }
    } else if (span > 2.5 * D) {
      const k = Math.ceil(span / D / maxN);
      for (let t = Math.ceil(t0 / D) * D; t <= t1; t += k * D) { const d = new Date(t); out.push([t, DOW[d.getUTCDay()] + " " + d.getUTCDate()]); }
    } else {
      const k = [3, 6, 12].find(h => span / (h * H) <= maxN) || 24;
      for (let t = Math.ceil(t0 / (k * H)) * k * H; t <= t1; t += k * H) { const d = new Date(t); out.push([t, String(d.getUTCHours()).padStart(2, "0") + ":00"]); }
    }
    return out;
  }
  const fmtDate = (t, withHour) => {
    const d = new Date(t);
    const s = `${DOW[d.getUTCDay()]} ${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
    return withHour ? s + ", " + String(d.getUTCHours()).padStart(2, "0") + ":00" : s;
  };
  const fmtNum = (v, dp = 0) => v == null || isNaN(v) ? "–" : v.toLocaleString("en-US", { minimumFractionDigits: dp, maximumFractionDigits: dp });

  // ---------- tooltip (one shared div) ----------
  let tip;
  function showTip(html, x, y) {
    if (!tip) { tip = document.createElement("div"); tip.className = "tip"; document.body.appendChild(tip); }
    tip.innerHTML = html; tip.style.opacity = 1;
    const r = tip.getBoundingClientRect();
    let left = x + 16, top = y - r.height - 12;
    if (left + r.width > innerWidth - 8) left = x - r.width - 16;
    if (top < 8) top = y + 18;
    tip.style.transform = `translate(${left}px, ${top}px)`;
  }
  const hideTip = () => { if (tip) tip.style.opacity = 0; };

  // ---------- mounting + resize ----------
  const ro = new ResizeObserver(entries => {
    for (const e of entries) {
      const c = e.target;
      if (c.__chart && Math.abs(c.clientWidth - c.__w) > 2) draw(c);
    }
  });
  function draw(c) { c.__w = c.clientWidth; c.__chart.fn(c, c.__chart.opts); }
  function mount(c, fn, opts) {
    if (typeof c === "string") c = document.querySelector(c);
    const first = !c.__chart;
    c.__chart = { fn, opts };
    draw(c);
    if (first) ro.observe(c);
    return c;
  }

  function frame(c, opts) {
    c.innerHTML = "";
    const W = Math.max(260, c.clientWidth), Hh = opts.height || 320;
    const m = Object.assign({ t: 18, r: 18, b: 34, l: 54 }, opts.margin || {});
    const svg = svgEl("svg", { width: W, height: Hh, viewBox: `0 0 ${W} ${Hh}`, class: "chart" }, c);
    return { svg, W, H: Hh, m, iw: W - m.l - m.r, ih: Hh - m.t - m.b };
  }

  // ======================= LINE / AREA / BAND / DOTS =======================
  function line(c, o) {
    const f = frame(c, o), { svg, m, iw, ih } = f;
    const xs = o.series.flatMap(s => s.x || []);
    const isTime = o.xType === "time";
    const x0 = o.xDomain ? o.xDomain[0] : Math.min(...xs), x1 = o.xDomain ? o.xDomain[1] : Math.max(...xs);
    const X = scale(x0, x1, m.l, m.l + iw);
    const yDom = (axis) => {
      const forced = axis === "y2" ? o.y2Domain : o.yDomain;
      if (forced) return forced;
      const vals = o.series.filter(s => (s.axis || "y") === axis).flatMap(s => [...(s.y || []), ...(s.lo || []), ...(s.hi || [])]).filter(v => v != null);
      (o.hlines || []).filter(h => (h.axis || "y") === axis).forEach(h => vals.push(h.y));
      let lo = Math.min(...vals), hi = Math.max(...vals);
      const pad = (hi - lo) * 0.08 || 1;
      return [o.zero ? 0 : lo - pad, hi + pad];
    };
    const yd = yDom("y"), Y = scale(yd[0], yd[1], m.t + ih, m.t);
    const hasY2 = o.series.some(s => s.axis === "y2");
    let Y2; if (hasY2) { const d2 = yDom("y2"); Y2 = scale(d2[0], d2[1], m.t + ih, m.t); }
    const g = svgEl("g", {}, svg);
    // grid + axes
    const yt = niceTicks(yd[0], yd[1], Math.max(3, Math.floor(ih / 55)));
    yt.forEach(v => {
      svgEl("line", { x1: m.l, x2: m.l + iw, y1: Y(v), y2: Y(v), class: "grid" }, g);
      svgEl("text", { x: m.l - 8, y: Y(v) + 4, class: "tick", "text-anchor": "end" }, g).textContent = (o.yFmt || fmtNum)(v);
    });
    if (hasY2) {
      const d2 = yDom("y2");
      niceTicks(d2[0], d2[1], Math.max(3, Math.floor(ih / 55))).forEach(v => {
        svgEl("text", { x: m.l + iw + 8, y: Y2(v) + 4, class: "tick y2" }, g).textContent = (o.y2Fmt || fmtNum)(v);
      });
    }
    const xt = isTime ? timeTicks(x0, x1, iw) : niceTicks(x0, x1, Math.max(3, Math.floor(iw / 70))).map(v => [v, (o.xFmt || fmtNum)(v)]);
    xt.forEach(([v, lab]) => {
      if (isTime) svgEl("line", { x1: X(v), x2: X(v), y1: m.t, y2: m.t + ih, class: "grid v" }, g);
      svgEl("text", { x: X(v), y: m.t + ih + 20, class: "tick", "text-anchor": "middle" }, g).textContent = lab;
    });
    if (o.yLabel) svgEl("text", { x: m.l - 8, y: m.t - 6, class: "axlab", "text-anchor": "end" }, g).textContent = o.yLabel;
    if (o.y2Label) svgEl("text", { x: m.l + iw + 8, y: m.t - 6, class: "axlab y2" }, g).textContent = o.y2Label;
    if (o.xLabel) svgEl("text", { x: m.l + iw, y: m.t + ih + 32, class: "axlab", "text-anchor": "end" }, g).textContent = o.xLabel;

    const clipId = "c" + Math.random().toString(36).slice(2);
    svgEl("rect", { x: m.l, y: m.t - 4, width: iw, height: ih + 8 }, svgEl("clipPath", { id: clipId }, svgEl("defs", {}, svg)));
    const plot = svgEl("g", { "clip-path": `url(#${clipId})` }, svg);
    const pathOf = (x, y, YS) => {
      let d = "", pen = false;
      for (let i = 0; i < x.length; i++) {
        if (y[i] == null) { pen = false; continue; }
        d += (pen ? "L" : "M") + X(x[i]).toFixed(1) + "," + YS(y[i]).toFixed(1); pen = true;
      }
      return d;
    };
    (o.bands || []).forEach(b => svgEl("rect", { x: X(b.x0), width: Math.max(1, X(b.x1) - X(b.x0)), y: m.t, height: ih, fill: b.color || "rgba(255,255,255,.04)" }, plot));
    o.series.forEach(s => {
      const YS = s.axis === "y2" ? Y2 : Y;
      if (s.type === "band") {
        let top = "", bot = "";
        for (let i = 0; i < s.x.length; i++) if (s.hi[i] != null) top += (top ? "L" : "M") + X(s.x[i]).toFixed(1) + "," + YS(s.hi[i]).toFixed(1);
        for (let i = s.x.length - 1; i >= 0; i--) if (s.lo[i] != null) bot += "L" + X(s.x[i]).toFixed(1) + "," + YS(s.lo[i]).toFixed(1);
        svgEl("path", { d: top + bot + "Z", fill: s.fill || "rgba(59,130,246,.18)", class: "fade" }, plot);
      } else if (s.type === "dots") {
        s.x.forEach((xv, i) => svgEl("circle", { cx: X(xv), cy: YS(s.y[i]), r: s.r || 5, fill: s.color, stroke: s.stroke || "#0b1220", "stroke-width": 1.5, class: "dot pop" }, plot));
      } else {
        const d = pathOf(s.x, s.y, YS);
        if (s.fill) {
          const base = m.t + ih;
          const first = s.x.findIndex((_, i) => s.y[i] != null);
          let last = s.y.length - 1; while (last > 0 && s.y[last] == null) last--;
          const gid = "g" + Math.random().toString(36).slice(2);
          const lg = svgEl("linearGradient", { id: gid, x1: 0, x2: 0, y1: 0, y2: 1 }, svg.querySelector("defs"));
          svgEl("stop", { offset: "0%", "stop-color": s.color, "stop-opacity": s.fillOpacity ?? 0.35 }, lg);
          svgEl("stop", { offset: "100%", "stop-color": s.color, "stop-opacity": 0 }, lg);
          svgEl("path", { d: d + `L${X(s.x[last])},${base}L${X(s.x[first])},${base}Z`, fill: `url(#${gid})`, class: "fade" }, plot);
        }
        svgEl("path", { d, fill: "none", stroke: s.color, "stroke-width": s.width || 2, "stroke-dasharray": s.dash, "stroke-linejoin": "round", "stroke-linecap": "round", "stroke-opacity": s.opacity, pathLength: s.dash ? null : 1, class: s.dash ? "fade" : "draw" }, plot);
      }
    });
    (o.hlines || []).forEach(h => {
      const YS = h.axis === "y2" ? Y2 : Y;
      svgEl("line", { x1: m.l, x2: m.l + iw, y1: YS(h.y), y2: YS(h.y), stroke: h.color || "#f8fafc", "stroke-dasharray": "5 5", "stroke-width": 1.3, opacity: .8 }, svg);
      if (h.label) svgEl("text", { x: m.l + iw - 4, y: YS(h.y) - 6, class: "hlab", "text-anchor": "end", fill: h.color || "#f8fafc" }, svg).textContent = h.label;
    });
    (o.notes || []).forEach(n => {
      const px = X(n.x), py = (n.axis === "y2" ? Y2 : Y)(n.y), dy = n.dy ?? -34, dx = n.dx ?? 0;
      svgEl("line", { x1: px, y1: py, x2: px + dx, y2: py + dy + (dy < 0 ? 8 : -8), stroke: "#cbd5e1", "stroke-width": 1 }, svg);
      svgEl("circle", { cx: px, cy: py, r: 4, fill: "none", stroke: "#f8fafc", "stroke-width": 1.5 }, svg);
      const t = svgEl("text", { x: px + dx, y: py + dy, class: "note", "text-anchor": n.anchor || "middle" }, svg);
      t.textContent = n.text;
    });

    // ---------- hover ----------
    if (o.tooltip === false) return;
    const ref = o.series.find(s => s.type !== "dots" && s.type !== "band" && s.x && s.x.length) || o.series[0];
    const cross = svgEl("line", { y1: m.t, y2: m.t + ih, class: "cross", opacity: 0 }, svg);
    const marks = o.series.filter(s => !s.type && !s.noTip).map(s => ({ s, c: svgEl("circle", { r: 4.5, fill: s.color, stroke: "#0b1220", "stroke-width": 2, opacity: 0 }, svg) }));
    const ov = svgEl("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent" }, svg);
    const dotSeries = o.series.filter(s => s.type === "dots" && s.tip);
    ov.addEventListener("pointermove", ev => {
      const r = svg.getBoundingClientRect(), px = ev.clientX - r.left, py = ev.clientY - r.top;
      for (const s of dotSeries) {
        const YS = s.axis === "y2" ? Y2 : Y;
        let best = -1, bd = 14 * 14;
        s.x.forEach((xv, i) => { const d = (X(xv) - px) ** 2 + (YS(s.y[i]) - py) ** 2; if (d < bd) { bd = d; best = i; } });
        if (best >= 0) { cross.setAttribute("opacity", 0); marks.forEach(k => k.c.setAttribute("opacity", 0)); showTip(s.tip(best), ev.clientX, ev.clientY); return; }
      }
      const xv = X.invert(px);
      let lo = 0, hi = ref.x.length - 1;
      while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (ref.x[mid] < xv) lo = mid; else hi = mid; }
      const i = Math.abs(ref.x[lo] - xv) < Math.abs(ref.x[hi] - xv) ? lo : hi;
      const cx = X(ref.x[i]);
      cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("opacity", 1);
      let rows = "";
      marks.forEach(({ s, c }) => {
        const v = s.y[i];
        if (v == null || s.x[i] !== ref.x[i]) { c.setAttribute("opacity", 0); return; }
        c.setAttribute("cx", cx); c.setAttribute("cy", (s.axis === "y2" ? Y2 : Y)(v)); c.setAttribute("opacity", 1);
        rows += `<div class="row"><i style="background:${s.color}"></i>${s.name}<b>${(s.fmt || o.tipFmt || fmtNum)(v)}</b></div>`;
      });
      const head = o.tipHead ? o.tipHead(ref.x[i], i) : (isTime ? fmtDate(ref.x[i], o.hourly) : (o.xFmt || fmtNum)(ref.x[i]));
      showTip(`<div class="th">${head}</div>${rows}${o.tipExtra ? o.tipExtra(i) : ""}`, ev.clientX, ev.clientY);
    });
    ov.addEventListener("pointerleave", () => { hideTip(); cross.setAttribute("opacity", 0); marks.forEach(k => k.c.setAttribute("opacity", 0)); });
  }

  // ================================ BARS ================================
  function bars(c, o) {
    const hz = !!o.horizontal;
    const f = frame(c, Object.assign({}, o, { margin: Object.assign(hz ? { l: o.labelWidth || 150, r: 56, b: 16, t: 8 } : { t: 26 }, o.margin || {}) }));
    const { svg, m, iw, ih } = f;
    const labels = o.labels, ns = o.series.length;
    const vals = o.series.flatMap(s => s.values);
    const vmax = o.max ?? Math.max(...vals) * 1.12, vmin = o.min ?? Math.min(0, ...vals);
    const V = hz ? scale(vmin, vmax, m.l, m.l + iw) : scale(vmin, vmax, m.t + ih, m.t);
    const band = (hz ? ih : iw) / labels.length, inner = band * (o.gap ?? 0.72), bw = inner / ns;
    const g = svgEl("g", {}, svg);
    if (!hz) niceTicks(vmin, vmax, 4).forEach(v => {
      svgEl("line", { x1: m.l, x2: m.l + iw, y1: V(v), y2: V(v), class: "grid" }, g);
      svgEl("text", { x: m.l - 8, y: V(v) + 4, class: "tick", "text-anchor": "end" }, g).textContent = (o.axisFmt || fmtNum)(v);
    });
    if (o.yLabel && !hz) svgEl("text", { x: m.l - 8, y: m.t - 12, class: "axlab", "text-anchor": "end" }, g).textContent = o.yLabel;
    labels.forEach((lab, i) => {
      const p = (hz ? m.t : m.l) + i * band + (band - inner) / 2;
      const t = hz ? svgEl("text", { x: m.l - 10, y: p + inner / 2 + 4, class: "tick lab", "text-anchor": "end" }, g)
        : svgEl("text", { x: p + inner / 2, y: m.t + ih + 20, class: "tick lab", "text-anchor": "middle" }, g);
      t.textContent = lab;
      o.series.forEach((s, k) => {
        const v = s.values[i]; if (v == null) return;
        const color = (s.colors && s.colors[i]) || s.color;
        const q = p + k * bw + 1;
        const a = V(Math.max(vmin, Math.min(0, v))), b = V(v);
        const rect = hz ? svgEl("rect", { x: Math.min(a, b), y: q, width: Math.abs(b - a), height: bw - 2, rx: 4, fill: color, class: "bar h" }, g)
          : svgEl("rect", { x: q, y: Math.min(a, b), width: bw - 2, height: Math.abs(b - a), rx: 4, fill: color, class: "bar" }, g);
        rect.style.transitionDelay = (i * 40 + k * 20) + "ms";
        if (o.valueLabels !== false && !s.noLabel) {
          const txt = (s.fmt || o.fmt || fmtNum)(v, i);
          hz ? svgEl("text", { x: Math.max(a, b) + 6, y: q + (bw - 2) / 2 + 4, class: "vlab" }, g).textContent = txt
            : svgEl("text", { x: q + (bw - 2) / 2, y: Math.min(a, b) - 7, class: "vlab", "text-anchor": "middle" }, g).textContent = txt;
        }
        rect.addEventListener("pointermove", ev => showTip(`<div class="th">${lab}</div><div class="row"><i style="background:${color}"></i>${s.name || ""}<b>${(s.fmt || o.fmt || fmtNum)(v, i)}</b></div>${o.tipExtra ? o.tipExtra(i, k) : ""}`, ev.clientX, ev.clientY));
        rect.addEventListener("pointerleave", hideTip);
      });
    });
  }

  // ================================ HEATMAP ================================
  function heat(c, o) {
    const f = frame(c, Object.assign({}, o, { margin: { l: 46, r: 12, t: 8, b: 30 } }));
    const { svg, m, iw, ih } = f;
    const rows = o.rows.length, cols = o.z[0].length;
    const cw = iw / cols, rh = ih / rows;
    const flat = o.z.flat().filter(v => v != null);
    const lo = Math.min(...flat), hi = Math.max(...flat);
    const stops = o.colors || ["#0b2447", "#1d4ed8", "#06b6d4", "#facc15", "#f97316", "#dc2626"];
    const color = v => {
      const t = Math.max(0, Math.min(0.9999, (v - lo) / (hi - lo))) * (stops.length - 1), i = Math.floor(t), u = t - i;
      const a = stops[i], b = stops[i + 1], h = (s, k) => parseInt(s.slice(1 + 2 * k, 3 + 2 * k), 16);
      return `rgb(${[0, 1, 2].map(k => Math.round(h(a, k) + (h(b, k) - h(a, k)) * u)).join(",")})`;
    };
    const g = svgEl("g", { class: "heat" }, svg);
    o.z.forEach((row, r) => {
      if (r % Math.ceil(16 / (ih / 16)) === 0 || rows <= 18) svgEl("text", { x: m.l - 8, y: m.t + r * rh + rh / 2 + 4, class: "tick", "text-anchor": "end" }, g).textContent = o.rows[r];
      row.forEach((v, k) => {
        if (v == null) return;
        const rect = svgEl("rect", { x: m.l + k * cw, y: m.t + r * rh, width: cw + 0.5, height: rh + 0.5, fill: color(v), class: "cell" }, g);
        rect.style.transitionDelay = (r * 25 + k * 4) + "ms";
        rect.addEventListener("pointermove", ev => showTip(o.tip(r, k, v), ev.clientX, ev.clientY));
        rect.addEventListener("pointerleave", hideTip);
      });
    });
    (o.colLabels || []).forEach(([k, lab]) => svgEl("text", { x: m.l + k * cw + cw / 2, y: m.t + ih + 20, class: "tick", "text-anchor": "middle" }, g).textContent = lab);
    if (o.legend) o.legend(lo, hi, color);
  }

  window.Charts = { line: (c, o) => mount(c, line, o), bars: (c, o) => mount(c, bars, o), heat: (c, o) => mount(c, heat, o), parseT, fmtDate, fmtNum, H, D, MON, DOW };
})();
