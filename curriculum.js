/**
 * Curriculum-to-Engineering Map controller with Further Maths toggle and live Python inspector.
 */
(function (global) {
  "use strict";

  const SUBJECT_CLASS = {
    Maths: "subj-maths",
    "Further Maths": "subj-further",
    Physics: "subj-physics",
    "Computer Science": "subj-cs",
  };

  function escapeHtml(text) {
    return String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  class CurriculumController {
    constructor(options) {
      this.onJumpToSimulator = options.onJumpToSimulator;
      this.subject = "all";
      this.module = "all";
      this.includeFurtherMaths = true;
      this.search = "";
      this.activeCodeTarget = null;

      this.grid = document.getElementById("curriculum-grid");
      this.countEl = document.getElementById("curriculum-count");
      this.fmToggle = document.getElementById("further-maths-toggle");
      this.moduleSelect = document.getElementById("module-filter-select");
      this.searchInput = document.getElementById("curriculum-search");
      this.subjectButtons = Array.from(document.querySelectorAll("#subject-filter-group .pill"));

      // Modal elements
      this.modal = document.getElementById("code-modal");
      this.modalTitle = document.getElementById("code-modal-title");
      this.modalMeta = document.getElementById("code-modal-meta");
      this.modalDoc = document.getElementById("code-modal-doc");
      this.modalSource = document.getElementById("code-modal-source");
      this.closeModalBtn = document.getElementById("btn-close-modal");
      this.jumpBtn = document.getElementById("btn-jump-simulator");

      this._bindEvents();
    }

    _bindEvents() {
      this.fmToggle.addEventListener("change", () => {
        this.includeFurtherMaths = this.fmToggle.checked;
        if (!this.includeFurtherMaths && this.subject === "Further Maths") {
          this.subject = "all";
          this._syncSubjectPills();
        }
        this.load();
      });

      this.subjectButtons.forEach((btn) => {
        btn.addEventListener("click", () => {
          const subj = btn.dataset.subject;
          if (subj === "Further Maths" && !this.includeFurtherMaths) {
            this.includeFurtherMaths = true;
            this.fmToggle.checked = true;
          }
          this.subject = subj;
          this._syncSubjectPills();
          this.load();
        });
      });

      this.moduleSelect.addEventListener("change", () => {
        this.module = this.moduleSelect.value;
        this.load();
      });

      let timer = null;
      this.searchInput.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(() => {
          this.search = this.searchInput.value;
          this.load();
        }, 160);
      });

      this.closeModalBtn.addEventListener("click", () => this.closeModal());
      this.modal.addEventListener("click", (ev) => {
        if (ev.target === this.modal) this.closeModal();
      });
      document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape" && !this.modal.classList.contains("hidden")) {
          this.closeModal();
        }
      });

      this.jumpBtn.addEventListener("click", () => {
        const target = this.activeCodeTarget;
        this.closeModal();
        if (target && typeof this.onJumpToSimulator === "function") {
          this.onJumpToSimulator(target);
        }
      });
    }

    _syncSubjectPills() {
      this.subjectButtons.forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.subject === this.subject);
      });
    }

    async load() {
      const data = await global.OrbitalAPI.getCurriculum({
        include_further_maths: this.includeFurtherMaths,
        subject: this.subject,
        module: this.module,
        search: this.search,
      });
      this.countEl.textContent = `${data.count} / ${data.total} topics`;
      this.render(data.items);
    }

    render(items) {
      if (!items.length) {
        this.grid.innerHTML = `<div class="card muted">No curriculum cards match the current filters. Try enabling Further Maths or clearing the search box.</div>`;
        return;
      }

      this.grid.innerHTML = items
        .map((card) => {
          const badgeClass = SUBJECT_CLASS[card.alevel_subject] || "subj-maths";
          return `
            <article class="curr-card ${card.is_further_maths ? "is-fm" : ""}">
              <div class="curr-badges">
                <span class="subj-badge ${badgeClass}">${escapeHtml(card.alevel_subject)}</span>
                <span class="mod-badge">${escapeHtml(card.university_module)}</span>
              </div>
              <div class="curr-flow">
                <h3 class="curr-topic">${escapeHtml(card.alevel_topic)}</h3>
                <p class="curr-concept">${escapeHtml(card.alevel_concept)}</p>
                <span class="curr-arrow">↓ University Astronautical Engineering</span>
                <div class="curr-uni">${escapeHtml(card.university_detail)}</div>
              </div>
              <div class="curr-formula">${escapeHtml(card.formula_display)}</div>
              <div class="curr-footer">
                <span class="mono small muted">${escapeHtml(card.code_target.function)}()</span>
                <button
                  type="button"
                  class="code-link-btn"
                  data-fn="${escapeHtml(card.code_target.function)}"
                  data-preset="${escapeHtml(card.code_target.simulator_preset)}"
                  data-step="${escapeHtml(card.code_target.highlight_step)}"
                >
                  See It in the Code
                </button>
              </div>
            </article>
          `;
        })
        .join("");

      this.grid.querySelectorAll(".code-link-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.openCodeInspector({
            function: btn.dataset.fn,
            simulator_preset: btn.dataset.preset,
            highlight_step: btn.dataset.step,
          });
        });
      });
    }

    async openCodeInspector(target) {
      this.activeCodeTarget = target;
      let snippet;
      try {
        snippet = await global.OrbitalAPI.getCodeSnippet(target.function);
      } catch (err) {
        this.modalTitle.textContent = target.function;
        this.modalMeta.textContent = "Source lookup failed";
        this.modalDoc.textContent = "";
        this.modalSource.textContent = err.message || "Could not load code snippet.";
        this.modal.classList.remove("hidden");
        return;
      }
      this.modalTitle.textContent = `${snippet.function_name}()`;
      this.modalMeta.textContent = `${snippet.file_path} · Lines ${snippet.start_line}–${snippet.end_line}`;
      this.modalDoc.textContent = snippet.docstring || "";

      const lines = snippet.source.replace(/\n$/, "").split("\n");
      this.modalSource.innerHTML = lines
        .map(
          (line, idx) =>
            `<span class="code-line"><span class="code-ln">${snippet.start_line + idx}</span><span>${escapeHtml(line)}</span></span>`
        )
        .join("\n");

      this.jumpBtn.classList.toggle("hidden", !target.simulator_preset);
      this.modal.classList.remove("hidden");
    }

    closeModal() {
      this.modal.classList.add("hidden");
    }
  }

  global.CurriculumController = CurriculumController;
})(window);
