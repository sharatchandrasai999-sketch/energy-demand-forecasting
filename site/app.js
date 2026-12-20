/* Predicting the Grid: story site logic. All numbers come from data/*.json (exported by src/export_site_data.py). */
(async () => {
  // Fill these in after deploying, and the buttons in the last chapter appear automatically.
  const LINKS = { app: "https://predicting-the-grid.streamlit.app", github: "https://github.com/sharatchandrasai999-sketch/energy-demand-forecasting" };

  const C = window.Charts, { parseT, fmtDate, fmtNum, H, D, MON, DOW } = C;
  const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  const COL = { amber: "#f59e0b", blue: "#3b82f6", red: "#ef4444", green: "#22c55e", purple: "#a855f7", cyan: "#06b6d4", grey: "#64748b", white: "#f8fafc" };
  const SEASON = { Winter: COL.blue, Spring: COL.green, Summer: COL.red, Autumn: COL.amber };
  const getJSON = u => fetch(u).then(r => { if (!r.ok) throw new Error(u + " " + r.status); return r.json(); });
  const pct = (v, dp = 1) => fmtNum(v, dp) + "%";
  const gw = (mw, dp = 1) => fmtNum(mw / 1000, dp) + " GW";
  const hours = (start, n) => { const t0 = parseT(start); return Array.from({ length: n }, (_, i) => t0 + i * H); };
  const shortDate = t => { const d = new Date(t); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  const html = (el, s) => { (typeof el === "string" ? $(el) : el).innerHTML = s; };
  const setRangeFill = r => r.style.setProperty("--p", ((r.value - r.min) / (r.max - r.min)) * 100 + "%");

  let S;
  try { S = await getJSON("data/story.json"); }
  catch (e) { document.querySelector("main").insertAdjacentHTML("afterbegin", `<p class="nojs">Could not load the data (${e.message}). Open this page through a web server, not as a file.</p>`); return; }
  const raceP = getJSON("data/race.json"), whatP = getJSON("data/whatif.json");
  const T = S.meta.test, gb = T.gradient_boosting, nv = T.naive_last_week, ln = T.linear, A = S.adv;

  // ---------- animation helpers ----------
  const chartIO = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add("in"); chartIO.unobserve(e.target); } }), { threshold: 0.2 });
  const revealIO = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add("shown"); revealIO.unobserve(e.target); } }), { threshold: 0.08, rootMargin: "0px 0px -40px 0px" });
  const replay = box => { box = typeof box === "string" ? $(box) : box; if (!box.classList.contains("in")) return; box.classList.remove("in"); void box.offsetWidth; requestAnimationFrame(() => box.classList.add("in")); };

  // ---------- headline numbers ----------
  const bt = Object.values(A.backtest_by_year).map(v => v.model);
  const btMin = Math.min(...bt), btMax = Math.max(...bt);
  const sens = A.sensitivity_mw_per_degC.Summer;
  const mis = A.misforecast_twh_per_year;
  const K = {
    gbMape: pct(gb.MAPE_pct), nvMape: pct(nv.MAPE_pct), lnMape: pct(ln.MAPE_pct),
    hotLabel: fmtDate(parseT(S.hotweek.start)),
    peakGw: S.peak.gw.toFixed(1) + " GW", peakWhen: shortDate(parseT(S.peak.date)) + ", " + ((h => (h % 12 || 12) + (h < 12 ? " am" : " pm"))(new Date(parseT(S.peak.date)).getUTCHours())),
    swing: S.swing.pct + "%", sens: "+" + fmtNum(sens) + " MW",
    rawRows: fmtNum(S.quality["raw rows"]), dups: S.quality["duplicate timestamps"], missing: S.quality["missing hours"],
    cleanRows: fmtNum(S.quality["clean rows"]), dups2: S.quality["duplicate timestamps"], missing2: S.quality["missing hours"],
    btRange: `${btMin.toFixed(1)}% to ${btMax.toFixed(1)}%`, btRange2: `${btMin.toFixed(1)} to ${btMax.toFixed(1)}%`,
    rawCov: pct(A.interval_raw_coverage_calib_pct), cov: pct(A.interval_coverage_pct),
    unusual: A.unusual_days_count, unusual2: S.storms.unusual.filter(u => !/not explained/i.test(u.event)).length + "/" + S.storms.unusual.length,
    unOpen: S.storms.unusual.filter(u => /not explained/i.test(u.event)).length, unThr: pct(A.unusual_threshold_pct),
    misGb: mis.gradient_boosting + " TWh", misNv: mis.naive + " TWh", alertGw: gw(S.meta.alert_mw),
    caught: `${gb.alert_days_caught}/${gb.alert_days_actual}`, nvCaught: `${nv.alert_days_caught}/${nv.alert_days_actual}`,
  };
  $$("[data-k]").forEach(el => { if (K[el.dataset.k] !== undefined) el.textContent = K[el.dataset.k]; });
  const cnt = $$(".counter b");
  [[S.meta.rows, 0, ""], [gb.MAPE_pct, 1, "%"], [Math.round((1 - gb.MAPE_pct / nv.MAPE_pct) * 100), 0, "%"], [gb.alert_days_caught, 0, "/" + gb.alert_days_actual]]
    .forEach(([v, dp, suf], i) => Object.assign(cnt[i].dataset, { count: v, dp, suffix: suf }));
  function runCounters() {
    cnt.forEach(el => {
      const target = +el.dataset.count, dp = +el.dataset.dp || 0, suf = el.dataset.suffix || "", t0 = performance.now();
      const step = now => { const k = Math.min(1, (now - t0) / 1600), e = 1 - Math.pow(1 - k, 3); el.textContent = fmtNum(target * e, dp) + suf; if (k < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }

  // ---------- hero background: every daily peak since 2002 ----------
  const dailyX = S.daily.peak.map((_, i) => parseT(S.daily.start) + i * D);
  const heroBox = $("#hero-chart");
  // 15-day centred rolling mean keeps the summer/winter waves but drops the day-to-day spikes
  const heroY = S.daily.peak.map((_, i, a) => { const w = a.slice(Math.max(0, i - 7), i + 8).filter(v => v != null); return w.length ? w.reduce((p, v) => p + v, 0) / w.length : null; });
  C.line(heroBox, { height: Math.max(240, heroBox.clientHeight), margin: { t: 10, r: 0, b: 0, l: 0 }, tooltip: false, yDomain: [15, 64],
    series: [{ x: dailyX, y: heroY, color: COL.amber, width: 1.6, fill: true, fillOpacity: 0.3 }] });
  requestAnimationFrame(() => { heroBox.classList.add("in"); runCounters(); });

  // ---------- nav: rail, progress, top bar ----------
  const chapters = $$(".chapter");
  html("#rail", chapters.map(c => `<a href="#${c.id}" data-id="${c.id}"><i></i><span>${c.dataset.n} · ${c.dataset.title}</span></a>`).join(""));
  const railLinks = $$("#rail a"), topLinks = $$(".toplinks a");
  function onScroll() {
    const y = scrollY, max = document.documentElement.scrollHeight - innerHeight;
    $("#progress").style.width = (y / max) * 100 + "%";
    $(".topbar").classList.toggle("solid", y > 40);
    $("#rail").classList.toggle("show", y > innerHeight * 0.6);
    let cur = -1;
    chapters.forEach((c, i) => { if (c.getBoundingClientRect().top < innerHeight * 0.45) cur = i; });
    railLinks.forEach((a, i) => { a.classList.toggle("on", i === cur); a.classList.toggle("done", i < cur); });
    const id = cur >= 0 ? chapters[cur].id : "";
    topLinks.forEach(a => a.classList.toggle("on", a.getAttribute("href") === "#" + id));
  }
  addEventListener("scroll", onScroll, { passive: true }); onScroll();
  $$(".reveal").forEach(el => revealIO.observe(el));
  $$(".chart-box, .split-tl, .waffles").forEach(el => chartIO.observe(el));

  // ======================= 01 IDEA =======================
  {
    const x = hours(S.hotweek.start, S.hotweek.mw.length);
    const gwv = S.hotweek.mw.map(v => v == null ? null : v / 1000);
    C.line("#c-hot", { xType: "time", hourly: true, height: 320, yLabel: "GW", y2Label: "°C", margin: { r: 44 },
      yDomain: [20, Math.max(...gwv) * 1.08], yFmt: v => fmtNum(v),
      series: [
        { x, y: gwv, name: "Demand", color: COL.amber, width: 2.4, fill: true, fmt: v => fmtNum(v, 1) + " GW" },
        { x, y: S.hotweek.temp, name: "Temperature", color: COL.red, width: 1.8, dash: "4 4", axis: "y2", fmt: v => fmtNum(v, 1) + "°C" },
      ],
      hlines: [{ y: S.meta.alert_mw / 1000, label: "Grid-stress level " + gw(S.meta.alert_mw), color: COL.white }] });
  }

  // ======================= 02 SOURCES: city blend =======================
  {
    const box = $("#c-cities"), tot = S.cities.reduce((a, c) => a + c.w, 0);
    const LON = [-77.9, -73.3], LAT = [38.45, 41.25], k = Math.cos(39.8 * Math.PI / 180);
    function drawCities() {
      const W = box.clientWidth, Hh = box.clientHeight, narrow = W < 560;
      const place = narrow ? { "Philadelphia": "r", "Newark": "l", "Baltimore": "r", "Washington DC": "b" }
        : { "Philadelphia": "r", "Newark": "r", "Baltimore": "r", "Washington DC": "l" };
      const padL = narrow ? 24 : Math.min(170, W * 0.26), padR = narrow ? 24 : Math.min(190, W * 0.3);
      const sx = (W - padL - padR) / ((LON[1] - LON[0]) * k), sy = (Hh - 70) / (LAT[1] - LAT[0]), s = Math.min(sx, sy);
      const ox = padL + (W - padL - padR - (LON[1] - LON[0]) * k * s) / 2, oy = (Hh - (LAT[1] - LAT[0]) * s) / 2;
      box.innerHTML = '<div class="compass">↑ North · positions to scale<br>bubble area ∝ metro population</div>';
      S.cities.forEach((c, i) => {
        const x = ox + (c.lon - LON[0]) * k * s, y = oy + (LAT[1] - c.lat) * s, r = Math.sqrt(c.w) * Math.min(W, 520) / 46;
        const d = document.createElement("div");
        d.className = "city"; Object.assign(d.style, { left: x + "px", top: y + "px", width: 2 * r + "px", height: 2 * r + "px", animationDelay: i * 0.5 + "s" });
        const share = Math.round(c.w / tot * 100);
        d.title = `${c.name}: metro ≈ ${c.w} M people, ${share}% of the blended temperature`;
        box.appendChild(d);
        const lab = document.createElement("div");
        lab.className = "city-lab"; lab.innerHTML = narrow ? `${c.name.replace("Washington DC", "DC")}<small>${share}% weight</small>` : `${c.name}<small>${share}% weight · ${c.w} M people</small>`;
        box.appendChild(lab);
        const lw = lab.offsetWidth, lh = lab.offsetHeight, p = place[c.name];
        Object.assign(lab.style, p === "r" ? { left: x + r + 10 + "px", top: y - lh / 2 + "px" }
          : p === "l" ? { left: x - r - 10 - lw + "px", top: y - lh / 2 + "px" }
          : { left: Math.max(4, x - lw / 2) + "px", top: y + r + 6 + "px", textAlign: "center" });
      });
    }
    drawCities(); new ResizeObserver(drawCities).observe(box);
  }

  // ======================= 03 CLEANING =======================
  {
    const strip = $("#gap-strip"), y0 = Date.UTC(2002, 0, 1), y1 = Date.UTC(2019, 0, 1);
    const xp = t => ((t - y0) / (y1 - y0)) * 100;
    let marks = "";
    for (let y = 2002; y <= 2018; y += 2) marks += `<span class="yr" style="left:${xp(Date.UTC(y, 0, 1))}%">${y}</span>`;
    S.gaps.forEach((g, i) => { marks += `<button class="gdot ${g.kind}" data-i="${i}" style="left:${xp(parseT(g.ts))}%;bottom:${g.kind === "gap" ? 50 : (new Date(parseT(g.ts)).getUTCMonth() < 6 ? 30 : 62)}%" aria-label="${g.ts}"></button>`; });
    strip.innerHTML = marks;
    function showGap(i) {
      const g = S.gaps[i], t = parseT(g.ts), d = new Date(t), spring = d.getUTCMonth() < 6;
      $$(".gdot").forEach(b => b.classList.toggle("sel", +b.dataset.i === i));
      const why = g.kind === "gap" ? "<span class='pill red'>data gap</span> A genuine hole in the source file, the only one in 16 years."
        : `<span class='pill amber'>clock change</span> Clocks went ${spring ? "forward" : "back"} an hour this night, and the source has no reading for this hour.`;
      html("#gap-info", `<b>${fmtDate(t, true)}</b> · ${why}`);
      const x = hours(g.start, g.v.length), y = g.v.map(v => v == null ? null : v);
      C.line("#c-gap", { xType: "time", hourly: true, height: 230, yLabel: "MW", series: [
        { x, y, name: "Demand", color: COL.blue, width: 2.2, fmt: v => fmtNum(v) + " MW" },
        { type: "dots", x, y, color: COL.blue, r: 3 },
        { type: "dots", x: [x[12]], y: [y[12]], color: COL.amber, r: 8, stroke: "#f8fafc" }],
        tipExtra: i => i === 12 ? "<p>⬥ This value was missing and filled in.</p>" : "" });
    }
    strip.addEventListener("click", e => { const b = e.target.closest(".gdot"); if (b) { showGap(+b.dataset.i); replay("#c-gap"); } });
    showGap(S.gaps.findIndex(g => g.kind === "gap"));
  }

  // ======================= 04 SQL =======================
  {
    const KW = /\b(SELECT|FROM|WHERE|GROUP BY|ORDER BY|HAVING|LIMIT|AS|AND|NOT|CASE|WHEN|THEN|ELSE|END|BETWEEN|DESC|CAST)\b/g;
    const hl = sql => sql.replace(/&/g, "&amp;").replace(/</g, "&lt;").split("\n").map(line => {
      const i = line.indexOf("--"), code = i >= 0 ? line.slice(0, i) : line, cm = i >= 0 ? line.slice(i) : "";
      return code.replace(/'[^']*'/g, m => `\u0001${m}\u0002`).replace(KW, '<span class="kw">$1</span>')
        .replace(/\b(ROUND|AVG|SUM|COUNT|MAX|MIN)\b/g, '<span class="fn">$1</span>').replace(/\b(\d+(?:e\d+)?)\b/g, '<span class="num">$1</span>')
        .replace(/\u0001/g, '<span class="str">').replace(/\u0002/g, "</span>") + (cm ? `<span class="cm">${cm}</span>` : "");
    }).join("\n");
    const ICON = { busy: "⏰", temp: "🌡️", trend: "📉", peaks: "🔥", daytype: "🏖️" };
    html("#sql-tabs", S.sql.map((q, i) => `<button role="tab" data-i="${i}">${ICON[q.key] || ""} ${q.q}</button>`).join(""));
    function show(i) {
      const q = S.sql[i], R = q.rows, col = n => q.cols.indexOf(n);
      $$("#sql-tabs button").forEach(b => b.classList.toggle("on", +b.dataset.i === i));
      html("#sql-code", hl(q.sql));
      let answer = "", legend = "";
      if (q.key === "busy") {
        const seasons = ["Winter", "Spring", "Summer", "Autumn"];
        const series = seasons.map(s => { const rr = R.filter(r => r[col("season")] === s); return { x: rr.map(r => r[col("hour")]), y: rr.map(r => r[col("avg_mw")] / 1000), name: s, color: SEASON[s], width: s === "Summer" ? 3 : 2, fmt: v => fmtNum(v, 1) + " GW" }; });
        legend = seasons.map(s => `<span><i style="background:${SEASON[s]}"></i>${s}</span>`).join("");
        C.line("#c-sql", { height: 340, series, yLabel: "GW", xLabel: "hour of day", xFmt: v => String(v).padStart(2, "0") + ":00", tipHead: x => `${String(x).padStart(2, "0")}:00 on a working day` });
        answer = `Summer weekdays peak at ${S.swing.high_hour}:00 at ${gw(S.swing.high_mw)}, ${S.swing.pct}% above the ${S.swing.low_hour} am low of ${gw(S.swing.low_mw)}.`;
      } else if (q.key === "temp") {
        const x = R.map(r => r[col("temp_c")]), y = R.map(r => r[col("avg_mw")] / 1000), n = R.map(r => r[col("hours")]);
        const lo = y.indexOf(Math.min(...y)), at = t => y[x.indexOf(t)];
        C.line("#c-sql", { height: 340, yLabel: "GW", xLabel: "temperature (°C)", xFmt: v => v + "°C",
          series: [{ x, y, name: "Average demand", color: COL.amber, width: 3, fill: true, fillOpacity: .18, fmt: v => fmtNum(v, 1) + " GW" }],
          notes: [{ x: x[lo], y: y[lo], text: `Lowest at ${x[lo]}°C`, dy: -46 }], tipExtra: i => `<div class="row">Hours at this temperature<b>${fmtNum(n[i])}</b></div>` });
        answer = `Demand bottoms out at ${x[lo]}°C (${fmtNum(y[lo], 1)} GW). At 30°C it averages ${fmtNum(at(30), 1)} GW, and at 0°C ${fmtNum(at(0), 1)} GW: heat pushes demand up faster than cold.`;
      } else if (q.key === "trend") {
        const yrs = R.map(r => r[col("year")]), v = R.map(r => r[col("energy_twh")]);
        const mx = v.indexOf(Math.max(...v)), last = v.length - 1;
        C.bars("#c-sql", { height: 340, labels: yrs.map(y => "'" + String(y).slice(2)), min: 0, max: Math.max(...v) * 1.08,
          series: [{ name: "Energy used", values: v, colors: v.map((_, i) => i === mx ? COL.amber : i === last ? COL.cyan : COL.blue), fmt: x => fmtNum(x, 0) }],
          yLabel: "TWh", tipExtra: i => `<p>${yrs[i]}: ${fmtNum(v[i], 1)} TWh</p>` });
        answer = `Yearly energy peaked at ${v[mx]} TWh in ${yrs[mx]} and fell to ${v[last]} TWh in ${yrs[last]}, down ${Math.round((1 - v[last] / v[mx]) * 100)}%, while the hottest-day peaks stayed high. Total energy and peak load tell different stories.`;
      } else if (q.key === "peaks") {
        const days = R.map(r => r[col("day")]), pk = R.map(r => r[col("peak_mw")] / 1000), tmax = R.map(r => r[col("max_temp_c")]);
        const months = new Set(days.map(d => +d.slice(5, 7)));
        C.bars("#c-sql", { height: 340, horizontal: true, labelWidth: 96, labels: days.map(d => shortDate(parseT(d))), min: 0, max: Math.max(...pk) * 1.12,
          series: [{ name: "Peak", values: pk, colors: pk.map((_, i) => i === 0 ? COL.red : COL.amber), fmt: v => fmtNum(v, 1) + " GW" }],
          tipExtra: i => `<div class="row">Max temperature<b>${tmax[i]}°C</b></div>` });
        const mList = [...months].sort((a, b) => a - b).map(m => MON[m - 1]);
        const mText = mList.length > 1 ? mList.slice(0, -1).join(", ") + " or " + mList[mList.length - 1] : mList[0];
        answer = `Every top-10 day fell in ${mText}, with highs of ${Math.min(...tmax)} to ${Math.max(...tmax)}°C. The record: ${fmtNum(pk[0], 1)} GW on ${shortDate(parseT(days[0]))}.`;
      } else {
        const lab = R.map(r => r[col("day_type")]), v = R.map(r => r[col("avg_mw")] / 1000), dd = R.map(r => r[col("days")]);
        const wd = v[lab.indexOf("Weekday")];
        C.bars("#c-sql", { height: 340, labels: lab, min: 0, series: [{ name: "Average demand", values: v, colors: lab.map(l => ({ Weekday: COL.blue, Weekend: COL.purple, Holiday: COL.green })[l]), fmt: x => fmtNum(x, 1) + " GW" }],
          yLabel: "GW", tipExtra: i => `<div class="row">Days<b>${fmtNum(dd[i])}</b></div>` });
        answer = `Weekends run ${Math.round((1 - v[lab.indexOf("Weekend")] / wd) * 100)}% below weekdays and holidays ${Math.round((1 - v[lab.indexOf("Holiday")] / wd) * 100)}% below, so the calendar is a must-have feature.`;
      }
      html("#sql-legend", legend);
      html("#sql-answer", "💡 " + answer);
      replay("#c-sql");
    }
    $("#sql-tabs").addEventListener("click", e => { const b = e.target.closest("button"); if (b) show(+b.dataset.i); });
    show(0);

    // heatmap year x week
    const cols = S.heatmap.z[0].length, monLabels = [];
    for (let m = 0; m < 12; m += 1) monLabels.push([Math.round(m * 52 / 12 + 2), MON[m]]);
    C.heat("#c-heat", { height: 380, rows: S.heatmap.years.map(String), z: S.heatmap.z, colLabels: monLabels,
      tip: (r, k, v) => { const y = S.heatmap.years[r]; return `<div class="th">Week of ${shortDate(Date.UTC(y, 0, 1) + k * 7 * D)}</div><div class="row">Average demand<b>${fmtNum(v, 1)} GW</b></div>`; },
      legend: (lo, hi, color) => html("#heat-legend", `<span>${fmtNum(lo, 0)} GW</span><span class="bar" style="background:linear-gradient(90deg,${[0, .2, .4, .6, .8, 1].map(t => color(lo + t * (hi - lo))).join(",")})"></span><span>${fmtNum(hi, 0)} GW average</span>`) });
  }

  // ======================= 05 FEATURES =======================
  {
    const GC = { Calendar: COL.blue, Weather: COL.red, Memory: COL.purple };
    let fam = "All";
    html("#fam-chips", ["All", "Calendar", "Weather", "Memory"].map(f => `<button class="chip${f === fam ? " on" : ""}" data-f="${f}">${f === "All" ? "All 19" : f}</button>`).join(""));
    function drawImp() {
      const F = S.features.filter(f => fam === "All" || f.group === fam);
      C.bars("#c-imp", { horizontal: true, height: 26 * F.length + 24, labelWidth: 200, labels: F.map(f => f.name), gap: 0.78,
        series: [{ name: "Extra error", values: F.map(f => f.mw), colors: F.map(f => GC[f.group]), fmt: v => "+" + fmtNum(v) + " MW" }],
        tipExtra: i => `<p>${F[i].group} feature. Scrambling it adds ${fmtNum(F[i].mw)} MW of average error.</p>` });
    }
    $("#fam-chips").addEventListener("click", e => { const b = e.target.closest(".chip"); if (!b) return; fam = b.dataset.f; $$("#fam-chips .chip").forEach(c => c.classList.toggle("on", c === b)); drawImp(); replay("#c-imp"); });
    drawImp();

    const order = ["temp_c", "hour", "dow", "month", "temp_72h_mean", "humidity", "lag_168"];
    const XF = { hour: v => String(Math.round(v)).padStart(2, "0") + ":00", dow: v => ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][Math.round(v)] || "", month: v => MON[Math.round(v) - 1] || "",
      temp_c: v => fmtNum(v, 0) + "°C", temp_72h_mean: v => fmtNum(v, 0) + "°C", humidity: v => fmtNum(v, 0) + "%", lag_168: v => fmtNum(v / 1000, 0) + " GW" };
    let cur = "temp_c";
    html("#curve-chips", order.map(f => `<button class="chip${f === cur ? " on" : ""}" data-f="${f}">${S.curves[f].name}</button>`).join(""));
    function drawCurve() {
      const c = S.curves[cur];
      C.line("#c-curve", { height: 300, yLabel: "GW", xFmt: XF[cur], series: [{ x: c.x, y: c.y.map(v => v / 1000), name: "Average demand", color: COL.cyan, width: 3, fill: true, fillOpacity: .16, fmt: v => fmtNum(v, 1) + " GW" }],
        tipHead: x => `${c.name}: ${XF[cur](x)}` });
    }
    $("#curve-chips").addEventListener("click", e => { const b = e.target.closest(".chip"); if (!b) return; cur = b.dataset.f; $$("#curve-chips .chip").forEach(c => c.classList.toggle("on", c === b)); drawCurve(); replay("#c-curve"); });
    drawCurve();
  }

  // ======================= 08 TESTING (static parts first) =======================
  {
    const t0 = Date.UTC(2002, 0, 1), t1 = parseT(S.meta.last), w = (a, b) => ((parseT(b) - parseT(a)) / (t1 - t0)) * 100;
    const row = (label, parts) => `<div class="tl-row"><span>${label}</span><div class="tl-bar">${parts.map(([a, b, c, txt], i) => `<div style="width:${w(a, b)}%;background:${c};transition-delay:${i * 0.35}s">${txt}</div>`).join("")}</div></div>`;
    const axis = [2002, 2005, 2008, 2011, 2014, 2017].map(y => `<span style="left:${((Date.UTC(y, 0, 1) - t0) / (t1 - t0)) * 100}%">${y}</span>`).join("");
    html("#split-tl", row("Step 1: tune", [["2002-01-01", "2015-01-01", COL.blue, "Train 2002 to 2014"], ["2015-01-01", "2017-01-01", COL.amber, "Validate"]]) +
      row("Step 2: final exam", [["2002-01-01", "2017-01-01", COL.blue, "Train 2002 to 2016"], ["2017-01-01", S.meta.last, COL.green, "Test"]]) +
      `<div class="tl-axis"><span></span><div>${axis}</div></div>`);
    // hide a segment's label when the segment is too narrow to fit it (phones); the colour + legend still tell the story
    const fitTl = () => document.querySelectorAll("#split-tl .tl-bar div").forEach(d => { d.style.color = d.scrollWidth > d.clientWidth + 1 ? "transparent" : ""; d.title = d.textContent; });
    fitTl(); new ResizeObserver(fitTl).observe($("#split-tl"));
    const yrs = Object.keys(A.backtest_by_year);
    C.bars("#c-bt", { height: 300, labels: yrs.map(y => "'" + y.slice(2)), yLabel: "error %", axisFmt: v => v + "%", gap: 0.8,
      series: [{ name: "Naive rule", values: yrs.map(y => A.backtest_by_year[y].naive), color: COL.grey, noLabel: true, fmt: v => pct(v) },
        { name: "My model", values: yrs.map(y => A.backtest_by_year[y].model), color: COL.amber, noLabel: $("#c-bt").clientWidth < 480, fmt: v => fmtNum(v, 1) + "%" }] });
    const tb = Object.keys(A.error_by_temp), tv = Object.values(A.error_by_temp);
    const tcol = [COL.blue, "#60a5fa", COL.green, COL.amber, "#f97316", COL.red];
    C.bars("#c-errtemp", { height: 200, labels: tb.map(b => b.replace(" ", "") + "°C"), min: 0, axisFmt: v => v + "%", series: [{ name: "Average error", values: tv, colors: tcol, fmt: v => pct(v) }] });
    const db = Object.keys(A.error_by_daytype);
    C.bars("#c-errday", { height: 170, labels: db, min: 0, axisFmt: v => v + "%", series: [{ name: "Average error", values: Object.values(A.error_by_daytype), colors: [COL.blue, COL.purple, COL.green], fmt: v => pct(v) }] });
  }

  // ======================= 09 STORMS =======================
  {
    const St = S.storms, x = St.gap.map((_, i) => parseT(St.start) + i * D);
    const U = St.unusual, ux = U.map(u => parseT(u.d)), uy = U.map(u => u.gap);
    const note = (d, text, dy, dx, anchor) => { const u = U.find(u => u.d === d); return u ? { x: parseT(d), y: u.gap, text, dy, dx, anchor } : null; };
    C.line("#c-storm", { xType: "time", height: 400, yDomain: [-36, 18], yLabel: "gap", yFmt: v => (v > 0 ? "+" : "") + v + "%",
      series: [{ x, y: St.gap, name: "Daily gap", color: "rgba(148,163,184,.75)", width: 1, fmt: v => (v > 0 ? "+" : "") + fmtNum(v, 1) + "%" },
        { type: "dots", x: ux, y: uy, color: COL.red, r: 5.5, stroke: "#f8fafc",
          tip: i => `<div class="th">${fmtDate(ux[i])}</div><b>${U[i].event}</b><div class="row">Actual vs forecast<b>${uy[i] > 0 ? "+" : ""}${uy[i]}%</b></div><div class="row">Avg temperature<b>${U[i].temp}°C</b></div><p>${U[i].why}</p>` }],
      hlines: [{ y: 0, color: "#64748b" }],
      notes: [$("#c-storm").clientWidth < 600 ? note("2012-10-30", "🌀 Sandy", 24, -14, "end") : note("2012-10-30", "🌀 Hurricane Sandy", 26, 70, "start"), note("2011-08-28", "🌀 Irene", 40, -10, "end"), note("2012-06-30", "⛈️ Derecho", -40, -20, "end"), note("2014-01-07", "🥶 Polar vortex", -34, 0)].filter(Boolean) });

    // case files
    const grp = {};
    U.forEach(u => { (grp[u.event] = grp[u.event] || { n: 0, worst: 0, first: u.d, why: u.why }); const g = grp[u.event]; g.n++; if (Math.abs(u.gap) > Math.abs(g.worst)) g.worst = u.gap; if (u.d < g.first) g.first = u.d; });
    html("#cases", Object.entries(grp).sort((a, b) => Math.abs(b[1].worst) - Math.abs(a[1].worst)).map(([name, g]) =>
      `<div class="case" style="--c:${g.worst < 0 ? COL.red : COL.amber}"><header><b>${name}</b><strong>${g.worst > 0 ? "+" : ""}${g.worst}%</strong></header><small>${g.n} day${g.n > 1 ? "s" : ""} · first ${shortDate(parseT(g.first))}</small><p>${g.why}</p></div>`).join(""));

    // zoom
    html("#zoom-btns", St.zooms.map((z, i) => `<button data-i="${i}">${z.name} <span class="muted">${z.when}</span></button>`).join(""));
    function zoom(i) {
      const z = St.zooms[i], zx = hours(z.start, z.actual.length);
      const a = z.actual.map(v => v == null ? null : v / 100), p = z.pred.map(v => v == null ? null : v / 100);
      $$("#zoom-btns button").forEach(b => b.classList.toggle("on", +b.dataset.i === i));
      html("#zoom-sub", `Biggest daily gap <b>${z.worst > 0 ? "+" : ""}${z.worst}%</b> · energy gap over 8 days <b>${z.gwh > 0 ? "+" : ""}${fmtNum(z.gwh)} GWh</b>`);
      C.line("#c-zoom", { xType: "time", hourly: true, height: 300, yLabel: "GW", series: [
        { type: "band", x: zx, lo: a.map((v, k) => v == null || p[k] == null ? null : Math.min(v, p[k])), hi: a.map((v, k) => v == null || p[k] == null ? null : Math.max(v, p[k])), fill: "rgba(239,68,68,.32)" },
        { x: zx, y: p, name: "Expected", color: COL.blue, width: 2.2, dash: "6 4", fmt: v => fmtNum(v, 1) + " GW" },
        { x: zx, y: a, name: "Actual", color: COL.white, width: 2.2, fmt: v => fmtNum(v, 1) + " GW" }] });
    }
    $("#zoom-btns").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { zoom(+b.dataset.i); replay("#c-zoom"); } });
    zoom(0);
  }

  // ======================= 10 IMPACT =======================
  {
    C.bars("#c-mis", { height: 260, labels: ["Naive rule", "Linear", "Gradient boosting"], min: 0, yLabel: "TWh / year",
      series: [{ name: "Forecast wrong", values: [mis.naive, mis.linear, mis.gradient_boosting], colors: [COL.grey, COL.blue, COL.amber], fmt: v => fmtNum(v, 1) + " TWh" }] });
    const cost = $("#cost");
    const upd = () => { const p = +cost.value; setRangeFill(cost); $("#cost-lab").textContent = "$" + p;
      $("#save-nv").textContent = "$" + fmtNum((mis.naive - mis.gradient_boosting) * p) + "M / yr"; $("#save-ln").textContent = "$" + fmtNum((mis.linear - mis.gradient_boosting) * p) + "M / yr"; };
    cost.addEventListener("input", upd); upd();
    const M = [["Gradient boosting", gb], ["Linear regression", ln], ["Naive rule", nv]];
    html("#waffles", M.map(([name, m]) => {
      let sq = ""; for (let i = 0; i < m.alert_days_actual; i++) sq += `<i class="${i < m.alert_days_caught ? "c" : ""}" style="transition-delay:${i * 30}ms"></i>`;
      for (let i = 0; i < m.false_alerts; i++) sq += `<i class="f" style="transition-delay:${(m.alert_days_actual + i) * 30}ms"></i>`;
      return `<div class="waffle"><header><span>${name}</span><b>${m.alert_days_caught} caught · ${m.false_alerts} false alarm${m.false_alerts === 1 ? "" : "s"}</b></header><div class="sq">${sq}</div></div>`;
    }).join(""));
  }

  // ======================= 11 CTA =======================
  if (LINKS.app) { $("#link-app").href = LINKS.app; $("#link-app").hidden = false; }
  if (LINKS.github) { $("#link-gh").href = LINKS.github; $("#link-gh").hidden = false; }

  // ======================= 06 MODEL RACE (lazy data) =======================
  raceP.then(R => {
    const n = R.actual_mw.length, weeks = Math.floor(n / 168), t0 = parseT(R.start);
    const keys = ["naive_last_week", "linear", "gradient_boosting"], MC = { naive_last_week: COL.grey, linear: COL.blue, gradient_boosting: COL.amber };
    const SHORT = { naive_last_week: "Naive rule", linear: "Linear", gradient_boosting: "Gradient boosting" };
    const on = new Set(keys);
    html("#model-toggles", `<span class="tog-static"><i></i>Actual</span>` + keys.map(k => `<button data-k="${k}"><i style="background:${MC[k]}"></i>${SHORT[k]}</button>`).join(""));
    const slider = $("#race-week");
    slider.max = weeks - 1;
    slider.value = Math.max(0, Math.min(weeks - 1, Math.round((parseT(R.hot) - t0) / (7 * D))));
    function draw() {
      const w = +slider.value, a = w * 168, b = a + 168, x = Array.from({ length: 168 }, (_, i) => t0 + (a + i) * H);
      const act = R.actual_mw.slice(a, b).map(v => v / 100);
      setRangeFill(slider);
      $("#race-label").textContent = "Week of " + fmtDate(x[0]);
      const series = [{ x, y: act, name: "Actual", color: COL.white, width: 3, fmt: v => fmtNum(v, 1) + " GW" }];
      keys.filter(k => on.has(k)).forEach(k => series.push({ x, y: R[k].slice(a, b).map(v => v / 100), name: SHORT[k], color: MC[k], width: k === "gradient_boosting" ? 2.4 : 1.8, dash: k === "gradient_boosting" ? null : "5 4", fmt: v => fmtNum(v, 1) + " GW" }));
      const all = series.flatMap(s => s.y);
      C.line("#c-race", { xType: "time", hourly: true, height: 340, yLabel: "GW", yDomain: [Math.min(...all) * 0.94, Math.max(...all) * 1.05], series });
      const err = keys.map(k => { let s = 0; for (let i = a; i < b; i++) s += Math.abs(R[k][i] - R.actual_mw[i]) / R.actual_mw[i]; return s / 168 * 100; });
      const best = err.indexOf(Math.min(...err));
      html("#race-scores", keys.map((k, i) => `<div class="score${i === best ? " best" : ""}"><span><i style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${MC[k]};margin-right:7px"></i>${SHORT[k]} error this week</span><b>${pct(err[i])}</b></div>`).join(""));
    }
    slider.addEventListener("input", draw);
    $("#model-toggles").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; const k = b.dataset.k; on.has(k) ? on.delete(k) : on.add(k); b.classList.toggle("off", !on.has(k)); draw(); });
    let timer = null;
    $("#race-play").addEventListener("click", e => {
      if (timer) { clearInterval(timer); timer = null; e.target.textContent = "▶ Play"; return; }
      if (+slider.value >= weeks - 1) slider.value = 0;
      e.target.textContent = "❚❚ Pause";
      timer = setInterval(() => { if (+slider.value >= weeks - 1) { clearInterval(timer); timer = null; $("#race-play").textContent = "▶ Play"; return; } slider.value = +slider.value + 1; draw(); }, 850);
    });
    draw();
  }).catch(err => html("#c-race", `<p class="muted">Could not load model data: ${err.message}</p>`));

  // ======================= 07 SIMULATOR (lazy data) =======================
  whatP.then(Wt => {
    let wi = 0;
    const off = $("#sim-off"), alert = Wt.alert_mw / 1000;
    html("#sim-weeks", Wt.weeks.map((w, i) => `<button data-i="${i}">${w.label}<br><span class="muted">${shortDate(parseT(w.start))}</span></button>`).join(""));
    const delta = (v, base, unit, dp = 1) => { const d = v - base; if (Math.abs(d) < Math.pow(10, -dp) / 2) return ["same as real weather", ""]; return [`${d > 0 ? "+" : ""}${fmtNum(d, dp)}${unit} vs real weather`, d > 0 ? "up" : "down"]; };
    function draw() {
      const w = Wt.weeks[wi], o = +off.value, run = w.runs[String(o)], base = w.runs["0"];
      setRangeFill(off);
      $("#sim-off-lab").textContent = (o > 0 ? "+" : o < 0 ? "−" : "") + Math.abs(o) + "°C";
      $$("#sim-weeks button").forEach(b => b.classList.toggle("on", +b.dataset.i === wi));
      const x = hours(w.start + " 00:00", run.f.length), g = a => a.map(v => v == null ? null : v / 100);
      const f = g(run.f), lo = g(run.lo), hi = g(run.hi), act = g(w.actual);
      const every = Object.values(w.runs).flatMap(r => [...g(r.lo), ...g(r.hi)]).concat(act.filter(v => v != null), [alert]);
      C.line("#c-sim", { xType: "time", hourly: true, height: innerWidth > 980 ? 470 : 330, yLabel: "GW", yDomain: [Math.min(...every) * 0.95, Math.max(...every) * 1.04],
        series: [{ type: "band", x, lo, hi, fill: "rgba(245,158,11,.2)" },
          { x, y: act, name: "Actual (real temps)", color: COL.white, width: 1.8, opacity: o === 0 ? 0.95 : 0.4, fmt: v => fmtNum(v, 1) + " GW" },
          { x, y: f, name: `Forecast (${o > 0 ? "+" : ""}${o}°C)`, color: COL.amber, width: 2.8, fmt: v => fmtNum(v, 1) + " GW" }],
        hlines: [{ y: alert, label: "Stress level " + fmtNum(alert, 1) + " GW", color: COL.red }],
        tipExtra: i => `<div class="row">Temperature<b>${fmtNum(w.temp[i] + o, 1)}°C</b></div>` });
      const dayPeaks = arr => Array.from({ length: 7 }, (_, d) => Math.max(...arr.slice(d * 24, d * 24 + 24).filter(v => v != null)));
      const dp = dayPeaks(f), dpb = dayPeaks(g(base.f));
      html("#sim-days", dp.map((v, d) => `<div class="day${v >= alert ? " alert" : ""}"><span>${DOW[new Date(x[d * 24]).getUTCDay()]} ${new Date(x[d * 24]).getUTCDate()}</span><b>${fmtNum(v, 1)}</b></div>`).join(""));
      const pk = Math.max(...dp), pkb = Math.max(...dpb), sd = dp.filter(v => v >= alert).length, sdb = dpb.filter(v => v >= alert).length;
      const en = f.reduce((s, v) => s + v, 0), enb = g(base.f).reduce((s, v) => s + v, 0);
      $("#k-peak").textContent = fmtNum(pk, 1) + " GW";
      $("#k-stress").textContent = sd + " of 7";
      $("#k-stress").style.color = sd ? "#fca5a5" : "";
      $("#k-gwh").textContent = fmtNum(en, 0) + " GWh";
      [["#k-peak-d", delta(pk, pkb, " GW")], ["#k-stress-d", delta(sd, sdb, "", 0)], ["#k-gwh-d", delta(en, enb, " GWh", 0)]].forEach(([id, [t, c]]) => { const e = $(id); e.textContent = t; e.className = c; });
    }
    off.addEventListener("input", draw);
    $("#sim-weeks").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { wi = +b.dataset.i; draw(); replay("#c-sim"); } });
    draw();
  }).catch(err => html("#c-sim", `<p class="muted">Could not load simulator data: ${err.message}</p>`));
})();
