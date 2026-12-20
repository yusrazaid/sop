/**
 * HiDPI HTML5 Canvas visualizer for 2D Keplerian Hohmann transfer trajectories.
 */
(function (global) {
  "use strict";

  const BODY_COLORS = {
    earth: { core: "#38bdf8", glow: "rgba(56, 189, 248, 0.32)", label: "Earth" },
    sun: { core: "#fbbf24", glow: "rgba(251, 191, 36, 0.35)", label: "Sun" },
    mars: { core: "#f97316", glow: "rgba(249, 115, 22, 0.32)", label: "Mars" },
    moon: { core: "#cbd5e1", glow: "rgba(203, 213, 225, 0.25)", label: "Moon" },
  };

  class OrbitalCanvasVisualizer {
    constructor(canvas, hudEls) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.hudEls = hudEls;
      this.simResult = null;
      this.playing = true;
      this.speed = 1.0;
      this.scaleMode = "enhanced"; // "enhanced" | "true"
      this.progress = 0.0; // 0..1 across transfer arc
      this.lastFrameTime = null;
      this.rafId = null;
      this.stars = this._generateStars(70);

      this.resize = this.resize.bind(this);
      this._tick = this._tick.bind(this);
      window.addEventListener("resize", this.resize);
      this.resize();
      this.rafId = requestAnimationFrame(this._tick);
    }

    _generateStars(count) {
      const list = [];
      for (let i = 0; i < count; i += 1) {
        // Deterministic pseudo-random stars so canvas stays calm on resize
        const s1 = Math.sin(i * 12.9898) * 43758.5453;
        const s2 = Math.sin(i * 78.233) * 43758.5453;
        list.push({
          x: s1 - Math.floor(s1),
          y: s2 - Math.floor(s2),
          r: (i % 5 === 0 ? 1.4 : 0.8),
          a: 0.2 + (i % 7) * 0.08,
        });
      }
      return list;
    }

    resize() {
      const dpr = Math.max(1, window.devicePixelRatio || 1);
      const rect = this.canvas.getBoundingClientRect();
      const width = Math.max(320, Math.floor(rect.width || 800));
      const height = Math.max(260, Math.floor(rect.height || 390));
      if (this.canvas.width !== width * dpr || this.canvas.height !== height * dpr) {
        this.canvas.width = width * dpr;
        this.canvas.height = height * dpr;
      }
      this.viewW = width;
      this.viewH = height;
      this.dpr = dpr;
      this.draw();
    }

    setResult(result) {
      this.simResult = result;
      this.progress = 0.0;
      this.lastFrameTime = null;
      this.draw();
    }

    setPlaying(playing) {
      this.playing = playing;
      this.lastFrameTime = null;
    }

    setSpeed(speed) {
      this.speed = speed;
    }

    setScaleMode(mode) {
      this.scaleMode = mode;
      this.draw();
    }

    setProgress(progress) {
      this.progress = Math.max(0, Math.min(1, progress));
      this.draw();
    }

    reset() {
      this.progress = 0.0;
      this.lastFrameTime = null;
      this.draw();
    }

    _tick(timestamp) {
      if (this.playing && this.simResult) {
        if (this.lastFrameTime !== null) {
          const dtSec = Math.min(0.1, (timestamp - this.lastFrameTime) / 1000);
          // Complete one transfer animation in ~9 seconds at 1x speed
          this.progress += (dtSec * this.speed) / 9.0;
          if (this.progress > 1.0) {
            this.progress = 0.0;
          }
          if (typeof this.onProgress === "function") {
            this.onProgress(this.progress);
          }
        }
        this.lastFrameTime = timestamp;
        this.draw();
      }
      this.rafId = requestAnimationFrame(this._tick);
    }

    _mapPoint(xNorm, yNorm, cx, cy, maxOrbitPx, rRatio) {
      if (this.scaleMode === "true") {
        return {
          x: cx + xNorm * maxOrbitPx,
          y: cy - yNorm * maxOrbitPx,
        };
      }
      // Enhanced visual scaling gently boosts very small inner orbits (e.g. LEO vs GEO)
      const rNorm = Math.hypot(xNorm, yNorm);
      if (rNorm < 1e-6) return { x: cx, y: cy };
      const minVisualRatio = 0.34;
      const mappedRatio =
        rRatio < minVisualRatio
          ? minVisualRatio + ((rNorm - rRatio) / (1 - rRatio)) * (1 - minVisualRatio)
          : rNorm;
      const scale = (mappedRatio / rNorm) * maxOrbitPx;
      return {
        x: cx + xNorm * scale,
        y: cy - yNorm * scale,
      };
    }

    _sampleAtProgress(progress) {
      const pts = this.simResult.trajectory_points;
      if (!pts || pts.length === 0) return null;
      const exactIdx = progress * (pts.length - 1);
      const i0 = Math.floor(exactIdx);
      const i1 = Math.min(pts.length - 1, i0 + 1);
      const t = exactIdx - i0;
      const p0 = pts[i0];
      const p1 = pts[i1];
      return {
        x_norm: p0.x_norm + (p1.x_norm - p0.x_norm) * t,
        y_norm: p0.y_norm + (p1.y_norm - p0.y_norm) * t,
        speed_km_s: p0.speed_km_s + (p1.speed_km_s - p0.speed_km_s) * t,
        radius_km: p0.radius_km + (p1.radius_km - p0.radius_km) * t,
      };
    }

    draw() {
      const ctx = this.ctx;
      if (!ctx) return;
      const w = this.viewW || 800;
      const h = this.viewH || 390;

      ctx.save();
      ctx.scale(this.dpr, this.dpr);

      // Deep space background
      ctx.fillStyle = "#04070e";
      ctx.fillRect(0, 0, w, h);

      // Subtle starfield
      for (const s of this.stars) {
        ctx.fillStyle = `rgba(210, 228, 255, ${s.a})`;
        ctx.beginPath();
        ctx.arc(s.x * w, s.y * h, s.r, 0, Math.PI * 2);
        ctx.fill();
      }

      // Faint polar crosshair grid
      const cx = w * 0.5;
      const cy = h * 0.47;
      const maxOrbitPx = Math.min(w * 0.39, h * 0.37);

      ctx.strokeStyle = "rgba(30, 45, 72, 0.45)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(20, cy);
      ctx.lineTo(w - 20, cy);
      ctx.moveTo(cx, 16);
      ctx.lineTo(cx, h - 42);
      ctx.stroke();

      if (!this.simResult) {
        ctx.fillStyle = "#8fa3c7";
        ctx.font = "13px ui-monospace, monospace";
        ctx.textAlign = "center";
        ctx.fillText("Run a Hohmann transfer simulation to render orbital trajectory", cx, cy);
        ctx.restore();
        return;
      }

      const res = this.simResult;
      const rMin = Math.min(res.r1_m, res.r2_m);
      const rMax = Math.max(res.r1_m, res.r2_m);
      const rRatio = rMin / rMax;
      const r1Ratio = res.r1_m / rMax;
      const r2Ratio = res.r2_m / rMax;

      const mapRadius = (normRatio) => {
        if (this.scaleMode === "true") return normRatio * maxOrbitPx;
        const minVisualRatio = 0.34;
        if (rRatio >= minVisualRatio) return normRatio * maxOrbitPx;
        return (
          (minVisualRatio + ((normRatio - rRatio) / (1 - rRatio)) * (1 - minVisualRatio)) *
          maxOrbitPx
        );
      };

      const r1Px = mapRadius(r1Ratio);
      const r2Px = mapRadius(r2Ratio);

      // Initial orbit circle
      ctx.save();
      ctx.strokeStyle = "rgba(56, 189, 248, 0.65)";
      ctx.lineWidth = 1.6;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.arc(cx, cy, r1Px, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Target orbit circle
      ctx.save();
      ctx.strokeStyle = "rgba(16, 185, 129, 0.68)";
      ctx.lineWidth = 1.8;
      ctx.setLineDash([7, 5]);
      ctx.beginPath();
      ctx.arc(cx, cy, r2Px, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // Ghost return half-ellipse (dotted lower half)
      const pts = res.trajectory_points;
      ctx.save();
      ctx.strokeStyle = "rgba(245, 158, 11, 0.22)";
      ctx.lineWidth = 1.4;
      ctx.setLineDash([3, 5]);
      ctx.beginPath();
      pts.forEach((pt, idx) => {
        const mapped = this._mapPoint(pt.x_norm, -pt.y_norm, cx, cy, maxOrbitPx, rRatio);
        if (idx === 0) ctx.moveTo(mapped.x, mapped.y);
        else ctx.lineTo(mapped.x, mapped.y);
      });
      ctx.stroke();
      ctx.restore();

      // Active Hohmann transfer arc (upper half)
      ctx.save();
      ctx.strokeStyle = "rgba(245, 158, 11, 0.45)";
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      pts.forEach((pt, idx) => {
        const mapped = this._mapPoint(pt.x_norm, pt.y_norm, cx, cy, maxOrbitPx, rRatio);
        if (idx === 0) ctx.moveTo(mapped.x, mapped.y);
        else ctx.lineTo(mapped.x, mapped.y);
      });
      ctx.stroke();
      ctx.restore();

      // Highlight swept transfer trail up to current spacecraft progress
      const stopIdx = Math.floor(this.progress * (pts.length - 1));
      if (stopIdx > 0) {
        ctx.save();
        ctx.strokeStyle = "#f59e0b";
        ctx.lineWidth = 3;
        ctx.beginPath();
        for (let i = 0; i <= stopIdx; i += 1) {
          const mapped = this._mapPoint(pts[i].x_norm, pts[i].y_norm, cx, cy, maxOrbitPx, rRatio);
          if (i === 0) ctx.moveTo(mapped.x, mapped.y);
          else ctx.lineTo(mapped.x, mapped.y);
        }
        ctx.stroke();
        ctx.restore();
      }

      // Central body glow + sphere
      const bodyTheme = BODY_COLORS[res.body_id] || BODY_COLORS.earth;
      const bodyRadiusPx =
        this.scaleMode === "true"
          ? Math.max(4, (res.body_radius_km / (rMax / 1000)) * maxOrbitPx)
          : Math.max(11, Math.min(26, Math.min(r1Px, r2Px) * 0.42));

      const grad = ctx.createRadialGradient(cx, cy, bodyRadiusPx * 0.3, cx, cy, bodyRadiusPx * 2.2);
      grad.addColorStop(0, bodyTheme.glow);
      grad.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, bodyRadiusPx * 2.2, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = bodyTheme.core;
      ctx.beginPath();
      ctx.arc(cx, cy, bodyRadiusPx, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = "#e6eefc";
      ctx.font = "600 11px ui-monospace, monospace";
      ctx.textAlign = "center";
      ctx.fillText(bodyTheme.label.toUpperCase(), cx, cy + bodyRadiusPx + 14);

      // Burn markers
      const burn1Pt = this._mapPoint(pts[0].x_norm, pts[0].y_norm, cx, cy, maxOrbitPx, rRatio);
      const burn2Pt = this._mapPoint(
        pts[pts.length - 1].x_norm,
        pts[pts.length - 1].y_norm,
        cx,
        cy,
        maxOrbitPx,
        rRatio
      );
      this._drawBurnMarker(ctx, burn1Pt.x, burn1Pt.y, `BURN 1  Δv₁ ${res.delta_v1_km_s.toFixed(2)} km/s`, "#38bdf8", "right");
      this._drawBurnMarker(ctx, burn2Pt.x, burn2Pt.y, `BURN 2  Δv₂ ${res.delta_v2_km_s.toFixed(2)} km/s`, "#10b981", "left");

      // Orbit legend top-left
      ctx.textAlign = "left";
      ctx.font = "11px ui-monospace, monospace";
      ctx.fillStyle = "#7dd3fc";
      ctx.fillText(`--- r₁ (${res.h1_km.toLocaleString()} km alt)`, 14, 22);
      ctx.fillStyle = "#6ee7b7";
      ctx.fillText(`--- r₂ (${res.h2_km.toLocaleString()} km alt)`, 14, 38);
      ctx.fillStyle = "#fcd34d";
      ctx.fillText(
        `─── Transfer (a=${(res.semi_major_axis_km).toLocaleString(undefined, { maximumFractionDigits: 0 })} km, e=${res.eccentricity.toFixed(3)})`,
        14,
        54
      );
      if (this.scaleMode === "enhanced" && rRatio < 0.34) {
        ctx.fillStyle = "#8fa3c7";
        ctx.textAlign = "right";
        ctx.fillText("ENHANCED SCALE (INNER ORBIT ENLARGED)", w - 14, 22);
      }

      // Spacecraft marker
      const craft = this._sampleAtProgress(this.progress);
      if (craft) {
        const scPt = this._mapPoint(craft.x_norm, craft.y_norm, cx, cy, maxOrbitPx, rRatio);
        ctx.fillStyle = "rgba(255, 255, 255, 0.25)";
        ctx.beginPath();
        ctx.arc(scPt.x, scPt.y, 10, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = "#ffffff";
        ctx.strokeStyle = "#f59e0b";
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.arc(scPt.x, scPt.y, 5, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        // Update HUD
        const elapsedHours = res.transfer_time_hours * this.progress;
        const elapsedStr =
          res.transfer_time_days >= 2.0
            ? `T+ ${(res.transfer_time_days * this.progress).toFixed(1)} d`
            : `T+ ${elapsedHours.toFixed(2)} h`;
        const altKm = Math.max(0, craft.radius_km - res.body_radius_km);

        if (this.hudEls.phase) this.hudEls.phase.textContent = `PHASE: ${(this.progress * 100).toFixed(1)}%`;
        if (this.hudEls.elapsed) this.hudEls.elapsed.textContent = elapsedStr;
        if (this.hudEls.speed) this.hudEls.speed.textContent = `v = ${craft.speed_km_s.toFixed(3)} km/s`;
        if (this.hudEls.alt) this.hudEls.alt.textContent = `alt = ${altKm.toLocaleString(undefined, { maximumFractionDigits: 0 })} km`;
      }

      ctx.restore();
    }

    _drawBurnMarker(ctx, x, y, label, color, side) {
      ctx.save();
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x, y, 5.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#04070e";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      ctx.font = "700 11px ui-monospace, monospace";
      const pad = 10;
      const w = ctx.measureText(label).width + 12;
      const boxX = side === "right" ? Math.min(this.viewW - w - 8, x + pad) : Math.max(8, x - pad - w);
      const boxY = y + 10;

      ctx.fillStyle = "rgba(6, 10, 19, 0.85)";
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(boxX, boxY, w, 20, 4);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = "#e6eefc";
      ctx.textAlign = "left";
      ctx.fillText(label, boxX + 6, boxY + 13.5);
      ctx.restore();
    }
  }

  global.OrbitalCanvasVisualizer = OrbitalCanvasVisualizer;
})(window);
