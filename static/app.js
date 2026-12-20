/**
 * OrbitalPath Explorer main application bootstrap & Hohmann Simulator controller.
 */
(function () {
  "use strict";

  function escapeHtml(text) {
    return String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  const state = {
    presets: null,
    activePresetId: "earth_leo_to_geo",
    activeEngineName: "LH2 / LOX (Hydrolox)",
    lastResult: null,
    lastRequest: null,
    highlightedStepId: null,
  };

  // DOM refs
  const tabButtons = Array.from(document.querySelectorAll(".mc-tab"));
  const tabPanels = {
    curriculum: document.getElementById("panel-curriculum"),
    simulator: document.getElementById("panel-simulator"),
    evidence: document.getElementById("panel-evidence"),
  };
  const trialCountBadge = document.getElementById("trial-count-badge");

  const simForm = document.getElementById("sim-form");
  const bodySelect = document.getElementById("input-body");
  const bodyNote = document.getElementById("body-altitude-note");
  const h1Input = document.getElementById("input-h1");
  const h2Input = document.getElementById("input-h2");
  const dryMassInput = document.getElementById("input-dry-mass");
  const propMassInput = document.getElementById("input-prop-mass");
  const ispInput = document.getElementById("input-isp");
  const reserveInput = document.getElementById("input-reserve");
  const simErrorBanner = document.getElementById("sim-error-banner");
  const trialLabelInput = document.getElementById("input-trial-label");
  const logTrialBtn = document.getElementById("btn-log-trial");
  const logTrialFeedback = document.getElementById("log-trial-feedback");
  const engineGrid = document.getElementById("engine-preset-buttons");
  const presetBtns = Array.from(document.querySelectorAll(".preset-btn"));

  const mathToggleBtn = document.getElementById("btn-toggle-math");
  const mathDrawerBody = document.getElementById("math-drawer-body");
  const mathDrawerArrow = document.getElementById("math-drawer-arrow");
  const mathStepsList = document.getElementById("math-steps-list");

  const playPauseBtn = document.getElementById("btn-play-pause");
  const resetAnimBtn = document.getElementById("btn-reset-anim");
  const phaseScrub = document.getElementById("phase-scrub");
  const scaleEnhancedBtn = document.getElementById("btn-scale-enhanced");
  const scaleTrueBtn = document.getElementById("btn-scale-true");
  const speedBtns = Array.from(document.querySelectorAll(".speed-btn"));

  // Controllers
  const visualizer = new window.OrbitalCanvasVisualizer(document.getElementById("orbital-canvas"), {
    phase: document.getElementById("hud-phase"),
    elapsed: document.getElementById("hud-elapsed"),
    speed: document.getElementById("hud-speed"),
    alt: document.getElementById("hud-alt"),
  });
  visualizer.onProgress = (progress) => {
    phaseScrub.value = (progress * 100).toFixed(1);
  };

  const evidenceCtrl = new window.EvidenceController({
    onCountChange: (count) => {
      trialCountBadge.textContent = String(count);
    },
  });

  const curriculumCtrl = new window.CurriculumController({
    onJumpToSimulator: async (target) => {
      switchTab("simulator");
      if (target.simulator_preset) {
        applyPreset(target.simulator_preset);
      }
      state.highlightedStepId = target.highlight_step || null;
      await runSimulation();
      setMathDrawerOpen(true);
      if (state.highlightedStepId) {
        const el = document.getElementById(`math-step-${state.highlightedStepId}`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }
    },
  });

  function switchTab(tabName) {
    tabButtons.forEach((btn) => {
      const isMatch = btn.dataset.tab === tabName;
      btn.classList.toggle("active", isMatch);
      btn.setAttribute("aria-selected", String(isMatch));
    });
    Object.entries(tabPanels).forEach(([key, panel]) => {
      panel.classList.toggle("active", key === tabName);
    });
    if (tabName === "simulator") {
      // Allow browser layout to settle before measuring HiDPI canvas
      requestAnimationFrame(() => visualizer.resize());
    } else if (tabName === "evidence") {
      evidenceCtrl.loadTrials();
    }
  }

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  function setMathDrawerOpen(open) {
    mathDrawerBody.classList.toggle("hidden", !open);
    mathToggleBtn.setAttribute("aria-expanded", String(open));
    mathDrawerArrow.textContent = open ? "▾ CLOSE" : "▸ OPEN";
  }

  mathToggleBtn.addEventListener("click", () => {
    const isClosed = mathDrawerBody.classList.contains("hidden");
    setMathDrawerOpen(isClosed);
  });

  function updateBodyNote() {
    if (!state.presets) return;
    const body = state.presets.central_bodies[bodySelect.value];
    bodyNote.textContent = body ? body.altitude_note : "";
  }

  function renderEngineButtons() {
    const engines = state.presets.engine_presets;
    engineGrid.innerHTML = engines
      .map(
        (eng) => `
          <button
            type="button"
            class="engine-btn"
            data-engine-id="${escapeHtml(eng.id)}"
            data-engine-name="${escapeHtml(eng.name)}"
            data-isp="${eng.isp_s}"
            title="${escapeHtml(eng.description)}"
          >
            <strong>${escapeHtml(eng.short_label)}</strong>
            <span class="eng-isp">${eng.isp_s} s</span>
          </button>
        `
      )
      .join("");

    engineGrid.querySelectorAll(".engine-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        ispInput.value = btn.dataset.isp;
        state.activeEngineName = btn.dataset.engineName;
        syncActiveEngineBtn();
        runSimulation();
      });
    });
  }

  function syncActiveEngineBtn() {
    const currentIsp = Number(ispInput.value);
    engineGrid.querySelectorAll(".engine-btn").forEach((btn) => {
      btn.classList.toggle("active", Math.abs(Number(btn.dataset.isp) - currentIsp) < 0.01);
    });
  }

  function applyPreset(presetId) {
    state.activePresetId = presetId;
    presetBtns.forEach((btn) => btn.classList.toggle("active", btn.dataset.preset === presetId));
    if (presetId === "custom" || !state.presets) return;

    const p = state.presets.mission_presets.find((item) => item.id === presetId);
    if (!p) return;

    bodySelect.value = p.body_id;
    h1Input.value = p.h1_km;
    h2Input.value = p.h2_km;
    dryMassInput.value = p.dry_mass_kg;
    propMassInput.value = p.propellant_mass_kg;
    ispInput.value = p.isp_s;
    reserveInput.value = p.reserve_margin_pct;
    state.activeEngineName = p.engine_name;
    updateBodyNote();
    syncActiveEngineBtn();
  }

  presetBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.preset;
      applyPreset(id);
      if (id !== "custom") {
        state.highlightedStepId = null;
        runSimulation();
      }
    });
  });

  bodySelect.addEventListener("change", () => {
    state.activePresetId = "custom";
    presetBtns.forEach((b) => b.classList.toggle("active", b.dataset.preset === "custom"));
    updateBodyNote();
  });

  ispInput.addEventListener("input", () => {
    state.activeEngineName = `Custom (${Number(ispInput.value) || "?"} s)`;
    syncActiveEngineBtn();
  });

  function readSimRequest() {
    return {
      body_id: bodySelect.value,
      h1_km: Number(h1Input.value),
      h2_km: Number(h2Input.value),
      dry_mass_kg: Number(dryMassInput.value),
      propellant_mass_kg: Number(propMassInput.value),
      isp_s: Number(ispInput.value),
      reserve_margin_pct: Number(reserveInput.value),
      engine_name: state.activeEngineName || "Custom",
      preset_id: state.activePresetId === "custom" ? null : state.activePresetId,
    };
  }

  function showSimError(msg) {
    simErrorBanner.textContent = msg;
    simErrorBanner.classList.remove("hidden");
  }

  function clearSimError() {
    simErrorBanner.classList.add("hidden");
    simErrorBanner.textContent = "";
  }

  async function runSimulation() {
    clearSimError();
    const payload = readSimRequest();
    let data;
    try {
      data = await window.OrbitalAPI.simulate(payload);
    } catch (err) {
      showSimError(err.message || "Invalid simulation parameters.");
      return null;
    }

    state.lastRequest = payload;
    state.lastResult = data;
    renderResult(data);
    visualizer.setResult(data);
    return data;
  }

  function renderResult(r) {
    const isGo = r.verdict === "GO";
    const verdictCard = document.getElementById("kpi-verdict-card");
    const verdictEl = document.getElementById("kpi-verdict");
    verdictCard.classList.toggle("is-go", isGo);
    verdictCard.classList.toggle("is-nogo", !isGo);
    verdictEl.className = `verdict-pill ${isGo ? "go" : "nogo"}`;
    verdictEl.textContent = r.verdict;
    document.getElementById("kpi-direction").textContent = r.transfer_direction.toUpperCase();
    document.getElementById("kpi-verdict-reason").textContent = r.verdict_reason;

    document.getElementById("kpi-dv-total").textContent = `${r.delta_v_total_km_s.toFixed(3)} km/s`;
    document.getElementById("kpi-dv-design").textContent = `Design (+${r.reserve_margin_pct}%): ${r.delta_v_design_km_s.toFixed(3)} km/s`;

    document.getElementById("kpi-time").textContent =
      r.transfer_time_days >= 2.0
        ? `${r.transfer_time_days.toFixed(2)} days`
        : `${r.transfer_time_hours.toFixed(2)} h`;
    document.getElementById("kpi-ecc").textContent = `e = ${r.eccentricity.toFixed(4)}`;

    const marginSign = r.fuel_margin_kg >= 0 ? "+" : "";
    document.getElementById("kpi-margin-kg").textContent = `${marginSign}${r.fuel_margin_kg.toFixed(1)} kg`;
    document.getElementById("kpi-margin-kg").style.color = isGo ? "var(--emerald)" : "var(--rose)";
    document.getElementById("kpi-margin-pct").textContent = `${marginSign}${r.fuel_margin_pct.toFixed(1)}% vs required`;

    document.getElementById("kpi-dv-avail").textContent = `${r.available_delta_v_km_s.toFixed(3)} km/s`;
    document.getElementById("kpi-dv-margin").textContent = `Margin: ${r.delta_v_margin_km_s >= 0 ? "+" : ""}${r.delta_v_margin_km_s.toFixed(3)} km/s`;

    document.getElementById("canvas-title").textContent = `${r.body_name}: ${r.h1_km.toLocaleString()} km → ${r.h2_km.toLocaleString()} km`;
    document.getElementById("canvas-subtitle").textContent = `${r.engine_name} (I_sp = ${r.isp_s} s) · a = ${r.semi_major_axis_km.toLocaleString(undefined, { maximumFractionDigits: 1 })} km · e = ${r.eccentricity.toFixed(4)}`;

    const telem = [
      ["Initial Circular Speed (v₁)", `${r.v1_km_s.toFixed(3)} km/s`],
      ["Transfer Departure (v_t1)", `${r.vt1_km_s.toFixed(3)} km/s`],
      ["Transfer Arrival (v_t2)", `${r.vt2_km_s.toFixed(3)} km/s`],
      ["Target Circular Speed (v₂)", `${r.v2_km_s.toFixed(3)} km/s`],
      ["Burn 1 Impulse (Δv₁)", `${r.delta_v1_km_s.toFixed(3)} km/s`],
      ["Burn 2 Impulse (Δv₂)", `${r.delta_v2_km_s.toFixed(3)} km/s`],
      ["Exhaust Velocity (v_e)", `${r.exhaust_velocity_m_s.toLocaleString(undefined, { maximumFractionDigits: 1 })} m/s`],
      ["Initial Wet Mass (m₀)", `${r.initial_mass_kg.toLocaleString()} kg`],
      ["Required Prop. (Nominal)", `${r.required_propellant_nominal_kg.toLocaleString(undefined, { maximumFractionDigits: 1 })} kg`],
      ["Required Prop. (+Reserve)", `${r.required_propellant_kg.toLocaleString(undefined, { maximumFractionDigits: 1 })} kg`],
      ["Remaining (After Nominal)", `${r.propellant_remaining_after_nominal_kg.toLocaleString(undefined, { maximumFractionDigits: 1 })} kg`],
      ["Orbital Radii (r₁ / r₂)", `${r.r1_km.toLocaleString(undefined, { maximumFractionDigits: 0 })} / ${r.r2_km.toLocaleString(undefined, { maximumFractionDigits: 0 })} km`],
    ];
    document.getElementById("telemetry-grid").innerHTML = telem
      .map(
        ([k, v]) => `<div class="telem-cell"><span class="t-key">${escapeHtml(k)}</span><span class="t-val">${escapeHtml(v)}</span></div>`
      )
      .join("");

    const notesEl = document.getElementById("engineering-notes");
    if (r.engineering_notes && r.engineering_notes.length > 0) {
      notesEl.innerHTML = r.engineering_notes
        .map((n) => `<div class="note-item">${escapeHtml(n)}</div>`)
        .join("");
      notesEl.classList.remove("hidden");
    } else {
      notesEl.classList.add("hidden");
    }

    mathStepsList.innerHTML = r.math_trace
      .map((step) => {
        const isHighlighted = state.highlightedStepId === step.step_id;
        return `
          <div id="math-step-${escapeHtml(step.step_id)}" class="math-step ${isHighlighted ? "highlighted" : ""}">
            <div class="math-step-head">
              <span class="math-step-title">${escapeHtml(step.title)}</span>
              <button type="button" class="fn-chip" data-fn="${escapeHtml(step.function_name)}">${escapeHtml(step.function_name)}()</button>
            </div>
            <div class="math-formula">${escapeHtml(step.formula)}</div>
            <div class="math-sub">${escapeHtml(step.substituted)}</div>
            <div class="math-res">${escapeHtml(step.result)}</div>
          </div>
        `;
      })
      .join("");

    mathStepsList.querySelectorAll(".fn-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        curriculumCtrl.openCodeInspector({
          function: chip.dataset.fn,
          simulator_preset: "",
          highlight_step: "",
        });
      });
    });
  }

  simForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    runSimulation();
  });

  logTrialBtn.addEventListener("click", async () => {
    clearSimError();
    const payload = readSimRequest();
    let data;
    try {
      data = await window.OrbitalAPI.createTrial({
        simulation: payload,
        label: trialLabelInput.value.trim() || null,
      });
    } catch (err) {
      showSimError(err.message || "Could not log trial.");
      return;
    }

    trialLabelInput.value = "";
    await evidenceCtrl.loadTrials();
    logTrialFeedback.textContent = `Logged "${data.label}" (${data.result.verdict}).`;
    logTrialFeedback.classList.remove("hidden");
    setTimeout(() => logTrialFeedback.classList.add("hidden"), 4000);
  });

  // Playback controls
  playPauseBtn.addEventListener("click", () => {
    const next = !visualizer.playing;
    visualizer.setPlaying(next);
    playPauseBtn.classList.toggle("active", next);
    playPauseBtn.textContent = next ? "❚❚ Pause" : "▶ Play";
  });

  resetAnimBtn.addEventListener("click", () => {
    visualizer.reset();
    phaseScrub.value = "0";
  });

  phaseScrub.addEventListener("input", () => {
    visualizer.setPlaying(false);
    playPauseBtn.classList.remove("active");
    playPauseBtn.textContent = "▶ Play";
    visualizer.setProgress(Number(phaseScrub.value) / 100);
  });

  scaleEnhancedBtn.addEventListener("click", () => {
    visualizer.setScaleMode("enhanced");
    scaleEnhancedBtn.classList.add("active");
    scaleTrueBtn.classList.remove("active");
  });

  scaleTrueBtn.addEventListener("click", () => {
    visualizer.setScaleMode("true");
    scaleTrueBtn.classList.add("active");
    scaleEnhancedBtn.classList.remove("active");
  });

  speedBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const spd = Number(btn.dataset.speed);
      visualizer.setSpeed(spd);
      speedBtns.forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  // Bootstrap initial state
  async function init() {
    try {
      const runtimeLabel = document.getElementById("runtime-status-label");
      if (runtimeLabel) {
        runtimeLabel.textContent = window.OrbitalAPI.isStaticMode()
          ? "SI · STATIC WEB"
          : "SI · LOCAL API";
      }
      state.presets = await window.OrbitalAPI.getPresets();
      renderEngineButtons();
      applyPreset("earth_leo_to_geo");
      await Promise.all([
        curriculumCtrl.load(),
        runSimulation(),
        evidenceCtrl.loadTrials(),
      ]);
    } catch (err) {
      console.error("OrbitalPath init error:", err);
      showSimError(`Initialization error: ${err.message}`);
    }
  }

  init();
})();
