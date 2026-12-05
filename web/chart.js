// Lightweight Charts wrapper with a canvas overlay for zones (entry, OB, FVG, S/D).
const TEH_OFFSET = 12600; // Asia/Tehran = UTC+03:30 (no DST)
const LW = () => window.LightweightCharts;
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const theme = () => ({ bg: css("--chart-bg") || "#0f141e", grid: css("--chart-grid") || "rgba(148,163,184,.07)", text: css("--chart-text") || "#8e9ab0",
  line: css("--line-2") || "#223047", up: css("--up") || "#2fbf71", down: css("--down") || "#f0555a", accent: css("--accent") || "#7c93ff" });

export class RadarChart {
  constructor(host, { compact = false } = {}) {
    this.host = host; this.compact = compact;
    const th = theme(); this.th = th;
    host.innerHTML = `<div class="lw"></div><canvas class="zones"></canvas><div class="legend"></div>`;
    this.el = host.querySelector(".lw");
    this.canvas = host.querySelector("canvas.zones");
    this.legend = host.querySelector(".legend");
    this.zones = [];
    this.priceLines = [];
    this.chart = LW().createChart(this.el, {
      autoSize: true,
      layout: { background: { type: "solid", color: th.bg }, textColor: th.text, fontFamily: "Vazirmatn, system-ui", fontSize: compact ? 10 : 11 },
      grid: { vertLines: { color: th.grid }, horzLines: { color: th.grid } },
      rightPriceScale: { borderColor: th.line, scaleMargins: { top: 0.1, bottom: 0.08 } },
      timeScale: { borderColor: th.line, timeVisible: true, secondsVisible: false, rightOffset: 6, barSpacing: compact ? 5 : 8 },
      crosshair: { mode: 0 },
      handleScale: { axisPressedMouseMove: { time: true, price: true } },
    });
    this.candles = this.chart.addCandlestickSeries({
      upColor: th.up, downColor: th.down, borderVisible: false, wickUpColor: th.up, wickDownColor: th.down,
    });
    const line = (color, w = 1) => this.chart.addLineSeries({ color, lineWidth: w, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    this.ema = { ema20: line("rgba(124,147,255,.9)"), ema50: line("rgba(231,176,74,.85)"), ema200: line("rgba(160,130,250,.8)", 2) };
    const redraw = () => requestAnimationFrame(() => this.drawZones());
    this.chart.timeScale().subscribeVisibleLogicalRangeChange(redraw);
    this.ro = new ResizeObserver(redraw);
    this.ro.observe(host);
    this.chart.subscribeCrosshairMove((p) => this.updateLegend(p));
  }

  setData(tfData, opts) {
    const { decimals, show, levels, setup, symbol, tfName } = opts;
    this.dec = decimals; this.symbol = symbol; this.tfName = tfName;
    const prec = { type: "price", precision: decimals, minMove: 1 / 10 ** decimals };
    this.candles.applyOptions({ priceFormat: prec });
    const bars = tfData.candles.map((c) => ({ time: c[0] + TEH_OFFSET, open: c[1], high: c[2], low: c[3], close: c[4] }));
    this.bars = bars;
    this.candles.setData(bars);
    for (const k of Object.keys(this.ema)) {
      const data = show.ema ? (tfData.ema[k] || []).map(([t, v]) => ({ time: t + TEH_OFFSET, value: v })) : [];
      this.ema[k].setData(data);
    }
    // price lines
    this.priceLines.forEach((pl) => this.candles.removePriceLine(pl));
    this.priceLines = [];
    const addLine = (price, color, title, style = 0, width = 1, label = true) =>
      this.priceLines.push(this.candles.createPriceLine({ price, color, lineWidth: width, lineStyle: style, axisLabelVisible: label, title }));
    if (show.sr && levels) for (const l of (this.compact ? levels.slice(0, 5) : levels)) addLine(l.p, "rgba(141,155,178,.5)", "", 2, 1, !this.compact);
    // zones
    const first = bars.length ? bars[0].time : 0;
    const z = [];
    const zt = (t) => Math.max(first, t + TEH_OFFSET);
    const recent = bars.slice(-120);
    const rLo = Math.min(...recent.map((b) => b.low)), rHi = Math.max(...recent.map((b) => b.high));
    const lastC = bars.length ? bars[bars.length - 1].close : 0;
    const near = (arr, n) => (arr || []).filter((o) => o.top >= rLo && o.bottom <= rHi)
      .sort((a, b) => Math.abs((a.top + a.bottom) / 2 - lastC) - Math.abs((b.top + b.bottom) / 2 - lastC)).slice(0, n);
    tfData = { ...tfData, ob: near(tfData.ob, 3), fvg: near(tfData.fvg, 3), sd: near(tfData.sd, 2) };
    if (show.zones) {
      for (const o of tfData.ob || []) z.push({ t: zt(o.t), top: o.top, bottom: o.bottom, fill: o.dir === "bull" ? "rgba(34,197,94,.13)" : "rgba(240,71,71,.13)", stroke: o.dir === "bull" ? "rgba(34,197,94,.55)" : "rgba(240,71,71,.55)", label: "OB" });
      for (const o of tfData.fvg || []) z.push({ t: zt(o.t), top: o.top, bottom: o.bottom, fill: "rgba(139,92,246,.12)", stroke: "rgba(139,92,246,.45)", label: "FVG", dash: true });
      for (const o of tfData.sd || []) z.push({ t: zt(o.t), top: o.top, bottom: o.bottom, fill: o.dir === "bull" ? "rgba(56,189,248,.10)" : "rgba(245,165,36,.10)", stroke: o.dir === "bull" ? "rgba(56,189,248,.4)" : "rgba(245,165,36,.4)", label: o.dir === "bull" ? "D" : "S" });
    }
    if (setup) {
      const st = bars.length ? bars[Math.max(0, bars.length - 30)].time : first;
      z.push({ t: Math.min(st, zt(setup.created_ts)), top: setup.entry_high, bottom: setup.entry_low, fill: "rgba(124,147,255,.20)", stroke: this.th.accent, label: "ENTRY", strong: true });
      addLine(setup.sl, this.th.down, "SL", 0, 2);
      addLine(setup.tp1, this.th.up, "TP1", 0, 2);
      addLine(setup.tp2, this.th.up, "TP2", 2, 2);
      addLine(setup.entry, this.th.accent, "Entry", 1, 1);
    }
    this.zones = z;
    // markers
    const m = [];
    if (show.structure) {
      for (const s of tfData.swings || []) {
        if (!s.label) continue;
        m.push({ time: s.t + TEH_OFFSET, position: s.type === "H" ? "aboveBar" : "belowBar", color: s.label.startsWith("H") && s.type === "H" || s.label === "HL" ? this.th.up : this.th.down, shape: "circle", size: 0.1, text: s.label });
      }
      for (const e of tfData.events || []) {
        m.push({ time: e.t + TEH_OFFSET, position: e.dir === "bull" ? "belowBar" : "aboveBar", color: e.type === "CHoCH" ? "#e7b04a" : this.th.accent, shape: e.dir === "bull" ? "arrowUp" : "arrowDown", text: e.type });
      }
    }
    m.sort((a, b) => a.time - b.time);
    const cutoff = bars.length > 100 ? bars[bars.length - 100].time : first;
    this.candles.setMarkers(m.filter((x) => x.time >= cutoff));
    this.fit(setup);
    this.updateLegend(null);
    requestAnimationFrame(() => this.drawZones());
  }

  fit(setup) {
    const n = this.bars.length;
    const show = Math.min(n, this.compact ? 70 : window.innerWidth < 600 ? 90 : 160);
    this.chart.timeScale().setVisibleLogicalRange({ from: n - show, to: n + 6 });
    if (setup) {
      // make sure entry/SL/TP are inside the visible price range
      const lo = Math.min(setup.sl, setup.tp2, setup.entry_low), hi = Math.max(setup.sl, setup.tp2, setup.entry_high);
      this.candles.applyOptions({ autoscaleInfoProvider: (orig) => {
        const r = orig();
        if (!r) return r;
        return { priceRange: { minValue: Math.min(r.priceRange.minValue, lo), maxValue: Math.max(r.priceRange.maxValue, hi) } };
      } });
    } else {
      this.candles.applyOptions({ autoscaleInfoProvider: undefined });
    }
  }

  drawZones() {
    const c = this.canvas, host = this.host;
    const dpr = window.devicePixelRatio || 1;
    const w = host.clientWidth, h = host.clientHeight;
    if (c.width !== w * dpr || c.height !== h * dpr) { c.width = w * dpr; c.height = h * dpr; c.style.width = w + "px"; c.style.height = h + "px"; }
    const ctx = c.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const ps = this.chart.priceScale("right").width();
    const right = w - ps;
    const ts = this.chart.timeScale();
    for (const z of this.zones) {
      let x1 = ts.timeToCoordinate(z.t);
      if (x1 === null) {
        const vr = ts.getVisibleRange();
        if (vr && z.t > vr.to) continue;
        x1 = 0;
      }
      const y1 = this.candles.priceToCoordinate(z.top), y2 = this.candles.priceToCoordinate(z.bottom);
      if (y1 === null || y2 === null) continue;
      const top = Math.min(y1, y2), ht = Math.max(2, Math.abs(y2 - y1));
      if (x1 >= right) continue;
      ctx.fillStyle = z.fill;
      ctx.fillRect(x1, top, right - x1, ht);
      ctx.strokeStyle = z.stroke; ctx.lineWidth = z.strong ? 1.5 : 1;
      ctx.setLineDash(z.dash ? [4, 3] : []);
      ctx.strokeRect(x1 + 0.5, top + 0.5, right - x1 - 1, ht - 1);
      ctx.setLineDash([]);
      ctx.fillStyle = z.stroke; ctx.font = `${z.strong ? 700 : 600} 10px Vazirmatn, system-ui`;
      if (ht >= 10) ctx.fillText(z.label, Math.max(x1 + 4, 4), top + Math.min(ht - 2, 11));
    }
  }

  updateLegend(p) {
    const b = p && p.seriesData ? p.seriesData.get(this.candles) : null;
    const bar = b || (this.bars && this.bars[this.bars.length - 1]);
    if (!bar) { this.legend.innerHTML = ""; return; }
    const f = (v) => Number(v).toLocaleString("en-US", { minimumFractionDigits: this.dec, maximumFractionDigits: this.dec });
    const ch = ((bar.close - bar.open) / bar.open) * 100;
    this.legend.innerHTML = `<b>${this.symbol}</b> · ${this.tfName}<br>O ${f(bar.open)} H ${f(bar.high)} L ${f(bar.low)} C <span style="color:${ch >= 0 ? this.th.up : this.th.down}">${f(bar.close)}</span>`;
  }

  destroy() { this.ro.disconnect(); this.chart.remove(); }
}

export function lineChart(host, points, { height = 200, baseline = 0, precision = 2 } = {}) {
  host.innerHTML = "";
  host.style.height = height + "px";
  const th = theme();
  const chart = LW().createChart(host, {
    autoSize: true,
    layout: { background: { type: "solid", color: "transparent" }, textColor: th.text, fontFamily: "Vazirmatn, system-ui", fontSize: 11 },
    grid: { vertLines: { visible: false }, horzLines: { color: th.grid } },
    rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false, timeVisible: false },
    handleScroll: false, handleScale: false, crosshair: { mode: 0 },
  });
  const s = chart.addBaselineSeries({
    baseValue: { type: "price", price: baseline }, lineWidth: 2,
    topLineColor: th.up, topFillColor1: "rgba(47,191,113,.22)", topFillColor2: "rgba(47,191,113,.02)",
    bottomLineColor: th.down, bottomFillColor1: "rgba(240,85,90,.02)", bottomFillColor2: "rgba(240,85,90,.22)",
    priceFormat: { type: "price", precision, minMove: 1 / 10 ** precision },
  });
  // ensure strictly increasing times
  let last = 0;
  const data = points.map((p) => { const t = Math.max(p.t + TEH_OFFSET, last + 1); last = t; return { time: t, value: p.v }; });
  s.setData(data);
  chart.timeScale().fitContent();
  return chart;
}
