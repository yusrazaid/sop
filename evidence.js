/**
 * Simulation-to-SoP / UCAS Evidence Builder controller.
 */
(function (global) {
  "use strict";

  function escapeHtml(text) {
    return String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function formatTime(result) {
    if (result.transfer_time_days >= 2) {
      return `${result.transfer_time_days.toFixed(2)} d`;
    }
    return `${result.transfer_time_hours.toFixed(2)} h`;
  }

  class EvidenceController {
    constructor(options) {
      this.onCountChange = options.onCountChange;
      this.trials = [];
      this.selectedIds = [];
      this.mode = "ucas";
      this.lastEvidence = null;

      this.trialsListEl = document.getElementById("trials-list");
      this.selectedIndicator = document.getElementById("selected-trial-indicator");
      this.comparisonEl = document.getElementById("comparison-container");
      this.form = document.getElementById("reflection-form");
      this.hypInput = document.getElementById("ref-hypothesis");
      this.tradeoffInput = document.getElementById("ref-tradeoff");
      this.conceptInput = document.getElementById("ref-concept");
      this.errorBanner = document.getElementById("evidence-error-banner");

      this.modeBtns = [
        document.getElementById("mode-btn-ucas"),
        document.getElementById("mode-btn-sop"),
      ];

      this.outputCard = document.getElementById("evidence-output-card");
      this.outputTitle = document.getElementById("evidence-output-title");
      this.statsEl = document.getElementById("evidence-stats");
      this.warningsEl = document.getElementById("cliche-warnings");
      this.evContext = document.getElementById("ev-context");
      this.evQuant = document.getElementById("ev-quantitative");
      this.evTradeoff = document.getElementById("ev-tradeoff");
      this.evSyllabus = document.getElementById("ev-syllabus");
      this.exportFeedback = document.getElementById("export-feedback");

      this._bindEvents();
    }

    _bindEvents() {
      this.modeBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
          this.mode = btn.dataset.mode;
          this.modeBtns.forEach((b) => b.classList.toggle("active", b.dataset.mode === this.mode));
          // Re-synthesize live if the student already generated an evidence block
          if (this.lastEvidence && this.selectedIds.length > 0 && this._reflectionReady()) {
            this.synthesize(false);
          }
        });
      });

      document.querySelectorAll("#concept-quick-picks .chip-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.conceptInput.value = btn.dataset.text;
        });
      });

      this.form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this.synthesize(true);
      });

      document.getElementById("btn-copy-md").addEventListener("click", async () => {
        if (!this.lastEvidence) return;
        try {
          await navigator.clipboard.writeText(this.lastEvidence.markdown);
          this._showFeedback("Copied Markdown to clipboard.");
        } catch {
          this._showFeedback("Clipboard unavailable — use Export .md instead.");
        }
      });

      document.getElementById("btn-export-md").addEventListener("click", () => {
        this.exportFile("markdown");
      });

      document.getElementById("btn-export-json").addEventListener("click", () => {
        this.exportFile("json");
      });
    }

    _reflectionReady() {
      return (
        this.hypInput.value.trim().length >= 5 &&
        this.tradeoffInput.value.trim().length >= 5 &&
        this.conceptInput.value.trim().length >= 3
      );
    }

    _showError(message) {
      this.errorBanner.textContent = message;
      this.errorBanner.classList.remove("hidden");
    }

    _clearError() {
      this.errorBanner.classList.add("hidden");
      this.errorBanner.textContent = "";
    }

    _showFeedback(message) {
      this.exportFeedback.textContent = message;
      this.exportFeedback.classList.remove("hidden");
      clearTimeout(this._fbTimer);
      this._fbTimer = setTimeout(() => this.exportFeedback.classList.add("hidden"), 3500);
    }

    async loadTrials() {
      this.trials = await global.OrbitalAPI.listTrials();
      // Keep only IDs that still exist; auto-select up to 3 most recent if empty
      const validSet = new Set(this.trials.map((t) => t.id));
      this.selectedIds = this.selectedIds.filter((id) => validSet.has(id));
      if (this.selectedIds.length === 0 && this.trials.length > 0) {
        this.selectedIds = this.trials.slice(0, Math.min(3, this.trials.length)).map((t) => t.id).reverse();
      }
      if (typeof this.onCountChange === "function") {
        this.onCountChange(this.trials.length);
      }
      this.renderTrials();
      this.renderComparison();
    }

    renderTrials() {
      this.selectedIndicator.textContent = `${this.selectedIds.length} / 3 selected`;
      if (this.trials.length === 0) {
        this.trialsListEl.innerHTML = `
          <div class="muted small">
            No trials logged yet. Open the <strong>Hohmann Simulator</strong> tab, run a mission, and click <strong>+ Log Trial</strong> to capture snapshots for comparison.
          </div>
        `;
        return;
      }

      this.trialsListEl.innerHTML = this.trials
        .map((t) => {
          const r = t.result;
          const isSelected = this.selectedIds.includes(t.id);
          const vClass = r.verdict === "GO" ? "go" : "nogo";
          return `
            <div class="trial-item ${isSelected ? "selected" : ""}">
              <div class="trial-item-top">
                <label class="trial-check-label">
                  <input type="checkbox" class="trial-checkbox" data-id="${escapeHtml(t.id)}" ${isSelected ? "checked" : ""} />
                  <span>${escapeHtml(t.label)}</span>
                </label>
                <span class="verdict-pill ${vClass}" style="font-size:11px;padding:1px 7px;">${r.verdict}</span>
              </div>
              <div class="trial-meta mono">
                <span>${escapeHtml(r.body_name)} ${r.h1_km.toLocaleString()}→${r.h2_km.toLocaleString()} km</span>
                <span>I_sp ${r.isp_s} s</span>
              </div>
              <div class="trial-meta mono">
                <span>Δv ${r.delta_v_total_km_s.toFixed(3)} km/s · ${formatTime(r)}</span>
                <span>Margin ${r.fuel_margin_kg >= 0 ? "+" : ""}${r.fuel_margin_kg.toFixed(1)} kg</span>
                <button type="button" class="danger-btn" data-delete-id="${escapeHtml(t.id)}">Delete</button>
              </div>
            </div>
          `;
        })
        .join("");

      this.trialsListEl.querySelectorAll(".trial-checkbox").forEach((cb) => {
        cb.addEventListener("change", () => {
          const id = cb.dataset.id;
          if (cb.checked) {
            if (this.selectedIds.length >= 3) {
              cb.checked = false;
              this._showError("Select up to 3 trials at a time for side-by-side comparison.");
              return;
            }
            this._clearError();
            if (!this.selectedIds.includes(id)) this.selectedIds.push(id);
          } else {
            this.selectedIds = this.selectedIds.filter((x) => x !== id);
          }
          this.renderTrials();
          this.renderComparison();
        });
      });

      this.trialsListEl.querySelectorAll("[data-delete-id]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const id = btn.dataset.deleteId;
          await global.OrbitalAPI.deleteTrial(id);
          await this.loadTrials();
        });
      });
    }

    getSelectedTrials() {
      const byId = new Map(this.trials.map((t) => [t.id, t]));
      return this.selectedIds.map((id) => byId.get(id)).filter(Boolean);
    }

    renderComparison() {
      const selected = this.getSelectedTrials();
      if (!selected.length) {
        this.comparisonEl.innerHTML = `<p class="muted">Select 1–3 logged trials on the left to compare telemetry side-by-side.</p>`;
        return;
      }

      const headerCols = selected
        .map((t, idx) => `<th>Trial ${idx + 1}: ${escapeHtml(t.label)}</th>`)
        .join("");

      const row = (label, fn) =>
        `<tr><td><strong>${label}</strong></td>${selected.map((t) => `<td class="mono">${fn(t.result)}</td>`).join("")}</tr>`;

      let deltaHtml = "";
      if (selected.length >= 2) {
        const first = selected[0].result;
        const last = selected[selected.length - 1].result;
        const dIsp = last.isp_s - first.isp_s;
        const dReq = last.required_propellant_kg - first.required_propellant_kg;
        const dMargin = last.fuel_margin_kg - first.fuel_margin_kg;
        deltaHtml = `
          <tr class="delta-row">
            <td>Delta (T1 → T${selected.length})</td>
            <td colspan="${selected.length}" class="mono">
              ${first.verdict} → ${last.verdict} &nbsp;|&nbsp;
              ΔI_sp = ${dIsp >= 0 ? "+" : ""}${dIsp.toFixed(0)} s &nbsp;|&nbsp;
              Δm_req = ${dReq >= 0 ? "+" : ""}${dReq.toFixed(1)} kg &nbsp;|&nbsp;
              ΔMargin = ${dMargin >= 0 ? "+" : ""}${dMargin.toFixed(1)} kg
            </td>
          </tr>
        `;
      }

      this.comparisonEl.innerHTML = `
        <table class="comp-table">
          <thead>
            <tr><th>Metric</th>${headerCols}</tr>
          </thead>
          <tbody>
            ${row("Verdict", (r) => `<span class="verdict-pill ${r.verdict === "GO" ? "go" : "nogo"}" style="font-size:11px;padding:1px 7px;">${r.verdict}</span>`)}
            ${row("Orbit (km)", (r) => `${r.h1_km.toLocaleString()} → ${r.h2_km.toLocaleString()}`)}
            ${row("Engine (I_sp)", (r) => `${escapeHtml(r.engine_name)} (${r.isp_s} s)`)}
            ${row("Δv_total", (r) => `${r.delta_v_total_km_s.toFixed(3)} km/s`)}
            ${row("Transfer Time", (r) => formatTime(r))}
            ${row("Loaded m_prop", (r) => `${r.propellant_mass_kg.toLocaleString()} kg`)}
            ${row("Required m_prop", (r) => `${r.required_propellant_kg.toLocaleString(undefined, { maximumFractionDigits: 1 })} kg`)}
            ${row("Fuel Margin", (r) => `${r.fuel_margin_kg >= 0 ? "+" : ""}${r.fuel_margin_kg.toFixed(1)} kg (${r.fuel_margin_pct >= 0 ? "+" : ""}${r.fuel_margin_pct.toFixed(1)}%)`)}
            ${deltaHtml}
          </tbody>
        </table>
      `;
    }

    _buildPayload(save = true) {
      return {
        trial_ids: this.selectedIds,
        mode: this.mode,
        hypothesis_tested: this.hypInput.value.trim(),
        key_tradeoff_observed: this.tradeoffInput.value.trim(),
        alevel_concept_applied: this.conceptInput.value.trim(),
        save,
      };
    }

    async synthesize(save = true) {
      this._clearError();
      if (this.selectedIds.length === 0) {
        this._showError("Please select at least 1 logged simulation trial first.");
        return;
      }
      if (!this._reflectionReady()) {
        this._showError("Please complete all 3 Guided Reflection inputs before synthesizing.");
        return;
      }

      let data;
      try {
        data = await global.OrbitalAPI.synthesizeEvidence(this._buildPayload(save));
      } catch (err) {
        this._showError(err.message || "Synthesis failed.");
        return;
      }

      this.lastEvidence = data;
      this.outputTitle.textContent =
        data.mode === "ucas"
          ? "UCAS Personal Statement Evidence Block"
          : "Statement of Purpose Project Narrative";
      this.statsEl.textContent = `${data.word_count} words · ${data.char_count} chars`;
      this.evContext.textContent = data.sections.context;
      this.evQuant.textContent = data.sections.quantitative_experiment;
      this.evTradeoff.textContent = data.sections.engineering_tradeoff;
      this.evSyllabus.textContent = data.sections.syllabus_link;

      if (data.cliche_warnings && data.cliche_warnings.length > 0) {
        this.warningsEl.innerHTML = data.cliche_warnings.map((w) => escapeHtml(w)).join("<br/>");
        this.warningsEl.classList.remove("hidden");
      } else {
        this.warningsEl.classList.add("hidden");
      }

      this.outputCard.classList.remove("hidden");
    }

    async exportFile(format) {
      if (this.selectedIds.length === 0 || !this._reflectionReady()) {
        this._showError("Select trials and complete the reflection inputs before exporting.");
        return;
      }
      let exported;
      try {
        exported = await global.OrbitalAPI.exportEvidence({
          ...this._buildPayload(false),
          export_format: format,
        });
      } catch (err) {
        this._showError(err.message || "Export failed.");
        return;
      }
      const { blob, filename } = exported;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      this._showFeedback(`Exported ${filename}.`);
    }
  }

  global.EvidenceController = EvidenceController;
})(window);
