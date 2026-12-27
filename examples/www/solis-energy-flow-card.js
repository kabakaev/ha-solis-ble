class SolisEnergyFlowCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._rendered = false;
    this._layout = "wide";
    this._resizeObserver = null;
    this._ageTimer = null;
    this._lastUpdateTs = null;
    this._statusLabel = "";
  }

  connectedCallback() {
    if (this._resizeObserver && this._container) {
      this._resizeObserver.observe(this._container);
    }
    this._startAgeTimer();
  }

  disconnectedCallback() {
    if (this._resizeObserver) {
      this._resizeObserver.disconnect();
    }
    if (this._ageTimer) {
      clearInterval(this._ageTimer);
      this._ageTimer = null;
    }
  }

  _startAgeTimer() {
    if (this._ageTimer) return;
    this._ageTimer = setInterval(() => this._updateStatusText(), 1000);
  }

  _fmtAge(tsMs) {
    if (!tsMs) return "";
    const sec = Math.max(0, Math.floor((Date.now() - tsMs) / 1000));
    if (sec < 60) return `${sec}s ago`;
    const min = Math.floor(sec / 60);
    if (min < 60) return `${min}m ${sec % 60}s ago`;
    const hr = Math.floor(min / 60);
    return `${hr}h ${min % 60}m ago`;
  }

  _updateStatusText() {
    const el = this.shadowRoot && this.shadowRoot.getElementById("status-text");
    if (!el) return;
    const age = this._fmtAge(this._lastUpdateTs);
    el.textContent = age ? `${this._statusLabel} · ${age}` : this._statusLabel;
    const stale = this._lastUpdateTs && Date.now() - this._lastUpdateTs > 90000;
    el.style.color = stale ? "#f59e0b" : "";
  }

  setConfig(config) {
    if (!config || !config.entities) {
      throw new Error(
        "Please define 'entities' in solis-energy-flow-card configuration."
      );
    }
    this._config = config;
    this._rendered = false;
    if (this._hass) {
      this._render();
      this._update();
    }
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._rendered) {
      this._render();
    }
    this._update();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return {
      columns: "full",
      min_columns: 6,
      rows: "auto",
    };
  }

  _num(entityId) {
    if (!entityId || !this._hass || !this._hass.states[entityId]) return 0;
    const val = parseFloat(this._hass.states[entityId].state);
    return Number.isFinite(val) ? val : 0;
  }

  _str(entityId) {
    if (!entityId || !this._hass || !this._hass.states[entityId]) return "";
    return this._hass.states[entityId].state || "";
  }

  _fmtW(val) {
    const abs = Math.round(Math.abs(val));
    return abs >= 10000 ? `${(abs / 1000).toFixed(2)} kW` : `${abs} W`;
  }

  _fmtKwh(val, decimals = 1) {
    return `${Number(val).toFixed(decimals)} kWh`;
  }

  _duration(watts) {
    const abs = Math.abs(watts);
    if (abs < 5) return "0s";
    const dur = Math.max(0.9, Math.min(4.5, 4.5 - (Math.log10(abs + 10) - 1) * 1.1));
    return `${dur.toFixed(2)}s`;
  }

  _openMoreInfo(entityId) {
    if (!entityId) return;
    const ev = new Event("hass-more-info", { bubbles: true, composed: true });
    ev.detail = { entityId };
    this.dispatchEvent(ev);
  }

  _render() {
    const title = this._config.title || "Energy Flow";
    const e = this._config.entities;
    const lbl = {
      pv: "PV",
      ac_coupled: "AC Coupled",
      ac_coupled_sub: "",
      battery: "Battery",
      inverter: "Solis S6 Inverter",
      grid: "Grid",
      grid_load: "Grid Load",
      grid_load_sub: "",
      backup_load: "Backup Load",
      backup_load_sub: "",
      ...(this._config.labels || {}),
    };
    this._lbl = lbl;

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          width: 100%;
        }
        ha-card {
          padding: 1rem 1.125rem 1.25rem;
          background: var(--ha-card-background, var(--card-background-color, #1c1c1e));
          color: var(--primary-text-color, #f1f5f9);
          border-radius: var(--ha-card-border-radius, 12px);
          box-sizing: border-box;
        }
        .header {
          display: flex;
          justify-content: space-between;
          align-items: baseline;
          gap: 0.75rem;
          margin-bottom: 1rem;
        }
        .title {
          font-size: 1.3rem;
          font-weight: 500;
        }
        .subtitle {
          font-size: 0.9rem;
          color: var(--secondary-text-color, #94a3b8);
        }
        .board {
          position: relative;
          width: 100%;
          box-sizing: border-box;
        }
        .wires {
          position: absolute;
          inset: 0;
          width: 100%;
          height: 100%;
          pointer-events: none;
          overflow: visible;
          z-index: 0;
        }
        .wire {
          fill: none;
          stroke: rgba(148, 163, 184, 0.3);
          stroke-width: 2.5;
          stroke-linecap: round;
          stroke-linejoin: round;
        }
        .grid-layout {
          position: relative;
          z-index: 1;
          display: grid;
          gap: 1.25rem 4.4rem;
          align-items: center;
          grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1fr);
          grid-template-areas:
            "pv   .    grid"
            "ac   inv  gl"
            "bat  .    bk";
        }
        .board[data-layout="medium"] .grid-layout {
          gap: 2.6rem 0.6rem;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          grid-template-areas:
            "pv   ac   bat"
            "inv  inv  inv"
            "grid gl   bk";
        }
        .board[data-layout="medium"] .node {
          padding: 0.45rem 0.45rem;
        }
        .board[data-layout="medium"] .node-title {
          font-size: 0.78rem;
        }
        .board[data-layout="medium"] .node-val {
          font-size: 1.05rem;
        }
        .board[data-layout="medium"] .node-sub,
        .board[data-layout="medium"] .node-badge {
          font-size: 0.7rem;
        }
        .board[data-layout="medium"] .flow-pill {
          font-size: 0.7rem;
          padding: 0.08rem 0.3rem;
        }
        .board[data-layout="narrow"] .grid-layout {
          gap: 2.3rem 1.1rem;
          padding: 0 0.9rem;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          grid-template-areas:
            "pv   ac"
            "inv  inv"
            "bat  bk"
            "grid gl";
        }
        .board[data-layout="narrow"] .node-title {
          font-size: 0.78rem;
        }
        .area-pv   { grid-area: pv; }
        .area-ac   { grid-area: ac; }
        .area-bat  { grid-area: bat; }
        .area-inv  { grid-area: inv; }
        .area-grid { grid-area: grid; }
        .area-gl   { grid-area: gl; }
        .area-bk   { grid-area: bk; }

        .node {
          cursor: pointer;
          border: 2px solid var(--node-color, #94a3b8);
          background: rgba(255, 255, 255, 0.04);
          border-radius: 14px;
          padding: 0.5rem 0.7rem;
          text-align: center;
          display: flex;
          flex-direction: column;
          justify-content: center;
          gap: 0.1rem;
          box-sizing: border-box;
          transition: background 0.15s ease;
          min-width: 0;
        }
        .node:hover {
          background: rgba(255, 255, 255, 0.09);
        }
        .node-inv {
          border-color: #94a3b8;
          background: rgba(255, 255, 255, 0.07);
          padding: 0.9rem 1rem;
        }
        .node-title {
          font-size: 0.88rem;
          font-weight: 600;
          color: var(--primary-text-color, #cbd5e1);
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .node-val {
          font-size: 1.25rem;
          font-weight: 700;
          line-height: 1.2;
          color: var(--primary-text-color, #f8fafc);
          font-variant-numeric: tabular-nums;
        }
        .node-sub {
          font-size: 0.8rem;
          color: var(--secondary-text-color, #94a3b8);
          line-height: 1.25;
          overflow-wrap: anywhere;
        }
        .node-badge {
          font-size: 0.8rem;
          font-weight: 600;
          line-height: 1.2;
        }
        .flow-pill {
          position: absolute;
          z-index: 2;
          transform: translate(-50%, -50%);
          font-size: 0.8rem;
          font-weight: 600;
          padding: 0.1rem 0.4rem;
          border-radius: 999px;
          background: var(--ha-card-background, var(--card-background-color, #1c1c1e));
          color: var(--pill-color, #e2e8f0);
          border: 1px solid rgba(148, 163, 184, 0.28);
          white-space: nowrap;
          pointer-events: none;
          font-variant-numeric: tabular-nums;
        }
        .flow-pill.hidden {
          display: none;
        }
      </style>
      <ha-card>
        <div class="header">
          <div class="title">${title}</div>
          <div class="subtitle" id="status-text"></div>
        </div>
        <div class="board" id="board" data-layout="wide">
          <svg class="wires" id="wires" xmlns="http://www.w3.org/2000/svg">
            <path id="path-pv" class="wire" />
            <path id="path-ac" class="wire" />
            <path id="path-bat" class="wire" />
            <path id="path-grid" class="wire" />
            <path id="path-gl" class="wire" />
            <path id="path-bk" class="wire" />

            <circle id="dot-pv" r="4.5" fill="#f59e0b" visibility="hidden">
              <animateMotion id="anim-pv" dur="2s" repeatCount="indefinite" keyPoints="0;1" keyTimes="0;1" calcMode="linear">
                <mpath href="#path-pv" />
              </animateMotion>
            </circle>
            <circle id="dot-ac" r="4.5" fill="#fbbf24" visibility="hidden">
              <animateMotion id="anim-ac" dur="2s" repeatCount="indefinite" keyPoints="0;1" keyTimes="0;1" calcMode="linear">
                <mpath href="#path-ac" />
              </animateMotion>
            </circle>
            <circle id="dot-bat" r="4.5" fill="#22c55e" visibility="hidden">
              <animateMotion id="anim-bat" dur="2s" repeatCount="indefinite" keyPoints="0;1" keyTimes="0;1" calcMode="linear">
                <mpath href="#path-bat" />
              </animateMotion>
            </circle>
            <circle id="dot-grid" r="4.5" fill="#60a5fa" visibility="hidden">
              <animateMotion id="anim-grid" dur="2s" repeatCount="indefinite" keyPoints="0;1" keyTimes="0;1" calcMode="linear">
                <mpath href="#path-grid" />
              </animateMotion>
            </circle>
            <circle id="dot-gl" r="4.5" fill="#38bdf8" visibility="hidden">
              <animateMotion id="anim-gl" dur="2s" repeatCount="indefinite" keyPoints="0;1" keyTimes="0;1" calcMode="linear">
                <mpath href="#path-gl" />
              </animateMotion>
            </circle>
            <circle id="dot-bk" r="4.5" fill="#2dd4bf" visibility="hidden">
              <animateMotion id="anim-bk" dur="2s" repeatCount="indefinite" keyPoints="0;1" keyTimes="0;1" calcMode="linear">
                <mpath href="#path-bk" />
              </animateMotion>
            </circle>
          </svg>

          <div class="flow-pill" id="pill-pv" style="--pill-color: #f59e0b">0 W</div>
          <div class="flow-pill" id="pill-ac" style="--pill-color: #fbbf24">0 W</div>
          <div class="flow-pill" id="pill-bat" style="--pill-color: #22c55e">0 W</div>
          <div class="flow-pill" id="pill-grid" style="--pill-color: #60a5fa">0 W</div>
          <div class="flow-pill" id="pill-gl" style="--pill-color: #38bdf8">0 W</div>
          <div class="flow-pill" id="pill-bk" style="--pill-color: #2dd4bf">0 W</div>

          <div class="grid-layout">
            <div class="node area-pv" id="node-pv" style="--node-color: #f59e0b">
              <div class="node-title">${lbl.pv}</div>
              <div class="node-val" id="val-pv-p">0 W</div>
              <div class="node-sub" id="val-pv-day">Today 0.0 kWh</div>
            </div>

            <div class="node area-ac" id="node-ac" style="--node-color: #fbbf24">
              <div class="node-title">${lbl.ac_coupled}</div>
              <div class="node-val" id="val-ac-p">0 W</div>
              <div class="node-sub" id="val-ac-day">Today 0.00 kWh</div>
              ${lbl.ac_coupled_sub ? `<div class="node-sub">${lbl.ac_coupled_sub}</div>` : ""}
            </div>

            <div class="node area-bat" id="node-bat" style="--node-color: #22c55e">
              <div class="node-title" id="val-bat-title">${lbl.battery} Idle</div>
              <div class="node-val" id="val-bat-soc">--%</div>
              <div class="node-sub" id="val-bat-day">0.0 / 0.0 kWh</div>
            </div>

            <div class="node node-inv area-inv" id="node-inv">
              <div class="node-title">${lbl.inverter}</div>
              <div class="node-val" id="val-inv-p">-- W</div>
              <div class="node-sub" id="val-inv-t">-- °C</div>
            </div>

            <div class="node area-grid" id="node-grid" style="--node-color: #60a5fa">
              <div class="node-title" id="val-grid-title">${lbl.grid}: Idle</div>
              <div class="node-sub" id="val-grid-imp">In 0.0 kWh</div>
              <div class="node-sub" id="val-grid-exp">Out 0.0 kWh</div>
            </div>

            <div class="node area-gl" id="node-gl" style="--node-color: #38bdf8">
              <div class="node-title">${lbl.grid_load}</div>
              <div class="node-val" id="val-gl-p">0 W</div>
              <div class="node-sub" id="val-gl-day">Today 0.0 kWh</div>
              ${lbl.grid_load_sub ? `<div class="node-sub">${lbl.grid_load_sub}</div>` : ""}
            </div>

            <div class="node area-bk" id="node-bk" style="--node-color: #2dd4bf">
              <div class="node-title">${lbl.backup_load}</div>
              <div class="node-val" id="val-bk-p">0 W</div>
              <div class="node-sub" id="val-bk-day">Today 0.0 kWh</div>
              ${lbl.backup_load_sub ? `<div class="node-sub">${lbl.backup_load_sub}</div>` : ""}
            </div>
          </div>
        </div>
      </ha-card>
    `;

    const bind = (id, entityId) => {
      const el = this.shadowRoot.getElementById(id);
      if (el && entityId) {
        el.addEventListener("click", () => this._openMoreInfo(entityId));
      }
    };
    bind("node-pv", e.pv_power);
    bind("node-ac", e.ac_coupled_power);
    bind("node-bat", e.battery_soc || e.battery_power);
    bind("node-grid", e.grid_power);
    bind("node-gl", e.grid_load_power);
    bind("node-bk", e.backup_load_power);
    bind("node-inv", e.inverter_power);

    this._container = this.shadowRoot.getElementById("board");
    if (this._resizeObserver) {
      this._resizeObserver.disconnect();
    }
    this._resizeObserver = new ResizeObserver(() => {
      this._updateLayoutAndWires();
    });
    this._resizeObserver.observe(this._container);

    this._rendered = true;
    this._startAgeTimer();
    requestAnimationFrame(() => this._updateLayoutAndWires());
  }

  _rectRel(el, baseRect) {
    const r = el.getBoundingClientRect();
    return {
      left: r.left - baseRect.left,
      right: r.right - baseRect.left,
      top: r.top - baseRect.top,
      bottom: r.bottom - baseRect.top,
      cx: r.left - baseRect.left + r.width / 2,
      cy: r.top - baseRect.top + r.height / 2,
      w: r.width,
      h: r.height,
    };
  }

  _updateLayoutAndWires() {
    if (!this._container) return;
    const width = this._container.getBoundingClientRect().width;
    if (width <= 0) return;

    const layout = width >= 620 ? "wide" : width >= 440 ? "medium" : "narrow";
    if (this._layout !== layout) {
      this._layout = layout;
      this._container.setAttribute("data-layout", layout);
    }

    const baseRect = this._container.getBoundingClientRect();
    const svg = this.shadowRoot.getElementById("wires");
    if (svg) {
      svg.setAttribute("viewBox", `0 0 ${baseRect.width} ${baseRect.height}`);
    }

    const getR = (id) => {
      const el = this.shadowRoot.getElementById(id);
      return el ? this._rectRel(el, baseRect) : null;
    };
    const inv = getR("node-inv");
    const pv = getR("node-pv");
    const ac = getR("node-ac");
    const bat = getR("node-bat");
    const grid = getR("node-grid");
    const gl = getR("node-gl");
    const bk = getR("node-bk");
    if (!inv || !pv || !ac || !bat || !grid || !gl || !bk) return;

    const setWire = (name, d, px, py) => {
      const path = this.shadowRoot.getElementById(`path-${name}`);
      const pill = this.shadowRoot.getElementById(`pill-${name}`);
      if (path) path.setAttribute("d", d);
      if (pill) {
        pill.style.left = `${px}px`;
        pill.style.top = `${py}px`;
      }
    };

    if (layout === "wide") {
      const leftX = inv.left + inv.w * 0.3;
      const rightX = inv.left + inv.w * 0.7;
      setWire("pv", `M ${pv.right} ${pv.cy} L ${leftX} ${pv.cy} L ${leftX} ${inv.top}`, (pv.right + leftX) / 2, pv.cy - 18);
      setWire("ac", `M ${ac.right} ${ac.cy} L ${inv.left} ${ac.cy}`, (ac.right + inv.left) / 2, ac.cy - 18);
      setWire("bat", `M ${leftX} ${inv.bottom} L ${leftX} ${bat.cy} L ${bat.right} ${bat.cy}`, (bat.right + leftX) / 2, bat.cy - 18);
      setWire("grid", `M ${grid.left} ${grid.cy} L ${rightX} ${grid.cy} L ${rightX} ${inv.top}`, (grid.left + rightX) / 2, grid.cy - 18);
      setWire("gl", `M ${inv.right} ${gl.cy} L ${gl.left} ${gl.cy}`, (inv.right + gl.left) / 2, gl.cy - 18);
      setWire("bk", `M ${rightX} ${inv.bottom} L ${rightX} ${bk.cy} L ${bk.left} ${bk.cy}`, (bk.left + rightX) / 2, bk.cy - 18);
    } else if (layout === "medium") {
      // Straight vertical wires directly between each node center and the full-width inverter,
      // with every pill centered vertically right next to its wire.
      const midTop = (pv.bottom + inv.top) / 2;
      const midBot = (inv.bottom + grid.top) / 2;
      setWire("pv", `M ${pv.cx} ${pv.bottom} L ${pv.cx} ${inv.top}`, pv.cx + 28, midTop);
      setWire("ac", `M ${ac.cx} ${ac.bottom} L ${ac.cx} ${inv.top}`, ac.cx + 28, midTop);
      setWire("bat", `M ${bat.cx} ${inv.top} L ${bat.cx} ${bat.bottom}`, bat.cx - 34, midTop);
      setWire("grid", `M ${grid.cx} ${grid.top} L ${grid.cx} ${inv.bottom}`, grid.cx + 28, midBot);
      setWire("gl", `M ${gl.cx} ${inv.bottom} L ${gl.cx} ${gl.top}`, gl.cx + 34, midBot);
      setWire("bk", `M ${bk.cx} ${inv.bottom} L ${bk.cx} ${bk.top}`, bk.cx - 32, midBot);
    } else {
      // Narrow (<440px): straight vertical wires for top/middle pairs, outer rails for bottom pair.
      // Pills sit vertically centered beside their vertical wire segment.
      const railLeft = 4;
      const railRight = baseRect.width - 4;
      const midTop = (pv.bottom + inv.top) / 2;
      const midBot = (inv.bottom + bat.top) / 2;
      const midLower = (bat.bottom + grid.top) / 2;
      setWire("pv", `M ${pv.cx} ${pv.bottom} L ${pv.cx} ${inv.top}`, pv.cx + 30, midTop);
      setWire("ac", `M ${ac.cx} ${ac.bottom} L ${ac.cx} ${inv.top}`, ac.cx + 30, midTop);
      setWire("bat", `M ${bat.cx} ${inv.bottom} L ${bat.cx} ${bat.top}`, bat.cx + 38, midBot);
      setWire("bk", `M ${bk.cx} ${inv.bottom} L ${bk.cx} ${bk.top}`, bk.cx + 36, midBot);
      setWire("grid", `M ${grid.left} ${grid.cy} L ${railLeft} ${grid.cy} L ${railLeft} ${inv.cy} L ${inv.left} ${inv.cy}`, railLeft + 34, midLower);
      setWire("gl", `M ${inv.right} ${inv.cy} L ${railRight} ${inv.cy} L ${railRight} ${gl.cy} L ${gl.right} ${gl.cy}`, railRight - 38, midLower);
    }
  }

  _setFlow(name, watts, reverse, color) {
    const dot = this.shadowRoot.getElementById(`dot-${name}`);
    const anim = this.shadowRoot.getElementById(`anim-${name}`);
    const path = this.shadowRoot.getElementById(`path-${name}`);
    const pill = this.shadowRoot.getElementById(`pill-${name}`);
    if (!dot || !anim || !path) return;

    const abs = Math.abs(watts);
    if (pill) {
      pill.textContent = this._fmtW(watts);
      pill.style.setProperty("--pill-color", abs < 5 ? "#94a3b8" : color);
    }

    if (abs < 5) {
      dot.setAttribute("visibility", "hidden");
      path.setAttribute("stroke", "rgba(148, 163, 184, 0.28)");
      path.setAttribute("stroke-opacity", "1");
      return;
    }

    dot.setAttribute("visibility", "visible");
    dot.setAttribute("fill", color);
    path.setAttribute("stroke", color);
    path.setAttribute("stroke-opacity", "0.6");
    anim.setAttribute("keyPoints", reverse ? "1;0" : "0;1");
    anim.setAttribute("dur", this._duration(abs));
  }

  _text(id, value) {
    const el = this.shadowRoot.getElementById(id);
    if (el) el.textContent = value;
  }

  _update() {
    if (!this._hass || !this._rendered) return;
    const e = this._config.entities;

    const pvP = this._num(e.pv_power);
    const pvDay = this._num(e.pv_today);
    const pvTot = this._num(e.pv_total);

    const acP = this._num(e.ac_coupled_power);
    const acDay = this._num(e.ac_coupled_today);

    const batRawP = this._num(e.battery_power);
    const batDir = this._str(e.battery_direction).toLowerCase();
    let batSigned = batRawP;
    if (batDir === "discharging" && batSigned > 0) batSigned = -batSigned;
    if (batDir === "charging" && batSigned < 0) batSigned = Math.abs(batSigned);
    const batSoc = Math.round(this._num(e.battery_soc));
    const batChgDay = this._num(e.battery_charge_today);
    const batDisDay = this._num(e.battery_discharge_today);

    // Normalized grid power: negative = importing, positive = exporting.
    const gridP = this._num(e.grid_power);
    const gridImpDay = this._num(e.grid_import_today);
    const gridExpDay = this._num(e.grid_export_today);

    const glP = this._num(e.grid_load_power);
    const glDay = this._num(e.grid_load_today);

    const bkP = this._num(e.backup_load_power);
    const bkDay = this._num(e.backup_load_today);

    const invP = this._num(e.inverter_power);
    const invT = this._num(e.inverter_temperature);

    const lbl = this._lbl || { battery: "Battery", grid: "Grid" };

    // PV -> Inverter
    this._text("val-pv-p", this._fmtW(pvP));
    this._text("val-pv-day", `Today ${this._fmtKwh(pvDay)}`);
    this._setFlow("pv", pvP, false, "#f59e0b");

    // AC Coupled -> Inverter
    this._text("val-ac-p", this._fmtW(acP));
    this._text("val-ac-day", `Today ${this._fmtKwh(acDay, 2)}`);
    this._setFlow("ac", acP, false, "#fbbf24");

    // Battery <-> Inverter
    const isCharging = batSigned > 5;
    const isDischarging = batSigned < -5;
    const batColor = isCharging ? "#22c55e" : isDischarging ? "#f472b6" : "#94a3b8";
    const batStateText = isCharging ? "Charging" : isDischarging ? "Discharging" : "Idle";
    this._text("val-bat-title", `${lbl.battery} ${batStateText}`);
    const batTitleEl = this.shadowRoot.getElementById("val-bat-title");
    if (batTitleEl) batTitleEl.style.color = batColor;
    this._text("val-bat-soc", `${batSoc}%`);
    this._text("val-bat-day", `${batChgDay.toFixed(1)} / ${batDisDay.toFixed(1)} kWh`);
    const batNode = this.shadowRoot.getElementById("node-bat");
    if (batNode) batNode.style.setProperty("--node-color", batColor);
    this._setFlow("bat", batSigned, isDischarging, batColor);

    // Grid <-> Inverter
    const isImporting = gridP < -5;
    const isExporting = gridP > 5;
    const gridColor = isExporting ? "#a78bfa" : isImporting ? "#60a5fa" : "#94a3b8";
    const gridStateText = isExporting ? "Export" : isImporting ? "Import" : "Idle";
    this._text("val-grid-title", `${lbl.grid}: ${gridStateText}`);
    const gridTitleEl = this.shadowRoot.getElementById("val-grid-title");
    if (gridTitleEl) gridTitleEl.style.color = gridColor;
    this._text("val-grid-imp", `In ${this._fmtKwh(gridImpDay)}`);
    this._text("val-grid-exp", `Out ${this._fmtKwh(gridExpDay)}`);
    const gridNode = this.shadowRoot.getElementById("node-grid");
    if (gridNode) gridNode.style.setProperty("--node-color", gridColor);
    this._setFlow("grid", gridP, isExporting, gridColor);

    // Inverter -> Grid Load
    this._text("val-gl-p", this._fmtW(glP));
    this._text("val-gl-day", `Today ${this._fmtKwh(glDay)}`);
    this._setFlow("gl", glP, false, "#38bdf8");

    // Inverter -> Backup Load
    this._text("val-bk-p", this._fmtW(bkP));
    this._text("val-bk-day", `Today ${this._fmtKwh(bkDay)}`);
    this._setFlow("bk", bkP, false, "#2dd4bf");

    // Central Inverter & update age
    this._text("val-inv-p", this._fmtW(invP));
    this._text("val-inv-t", `${invT.toFixed(1)} °C`);
    this._statusLabel = isExporting
      ? "Exporting"
      : isImporting
      ? "Importing"
      : "Balanced";
    let newest = 0;
    for (const id of [
      e.inverter_power,
      e.pv_power,
      e.battery_power,
      e.grid_power,
      e.backup_load_power,
      e.grid_load_power,
    ]) {
      const st = id && this._hass.states[id];
      if (st && st.last_updated) {
        const ts = Date.parse(st.last_updated);
        if (Number.isFinite(ts) && ts > newest) newest = ts;
      }
    }
    this._lastUpdateTs = newest || null;
    this._updateStatusText();

    requestAnimationFrame(() => this._updateLayoutAndWires());
  }
}

customElements.define("solis-energy-flow-card", SolisEnergyFlowCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "solis-energy-flow-card",
  name: "Solis Energy Flow Card",
  description: "Responsive central-inverter energy flow card for Solis S6 hybrid inverters",
});
