/* ==========================================================================
   MemoryGraph — dependency-free force-directed memory graph
   Renders the shared memory fabric as a living particle field: ambient dust,
   glowing nodes, relationship edges and pulses travelling along connections.
   ========================================================================== */
(function () {
  "use strict";

  const LAYER_COLORS = {
    semantic: "#5eead4",
    episodic: "#a78bfa",
    project: "#f0b45f",
    knowledge: "#6ea8fe",
    working: "#f472b6",
  };

  const EDGE_COLORS = {
    related: [94, 234, 212, 0.10],
    supports: [110, 168, 254, 0.16],
    derived_from: [167, 139, 250, 0.18],
    supersedes: [240, 180, 95, 0.26],
    contradicts: [251, 113, 133, 0.42],
  };

  function hexToRgb(hex) {
    const clean = hex.replace("#", "");
    const n = parseInt(clean.length === 3 ? clean.split("").map((c) => c + c).join("") : clean, 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  class MemoryGraph {
    constructor(canvas, options = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.options = options;
      this.nodes = [];
      this.links = [];
      this.byId = new Map();
      this.cam = { x: 0, y: 0, k: 1 };
      this.width = 0;
      this.height = 0;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.alpha = 1;
      this.running = true;
      this.hovered = null;
      this.selected = null;
      this.dragging = null;
      this.panning = null;
      this.pointer = { x: 0, y: 0 };
      this.moved = false;
      this.stars = [];
      this.pulses = [];
      this.conflictIds = new Set();
      this.neighbors = new Set();
      this._raf = null;
      this._bind();
      this._observe();
      this.resize();
      this._loop = this._loop.bind(this);
      this._raf = requestAnimationFrame(this._loop);
    }

    /* ------------------------------------------------------------- public */
    setData(nodes, links, conflictIds = [], options = {}) {
      const { fit = true } = options;
      const previous = new Map(this.nodes.map((n) => [n.id, n]));
      this.conflictIds = new Set(conflictIds);

      this.nodes = nodes.map((node, index) => {
        const old = previous.get(node.id);
        const angle = (index / Math.max(nodes.length, 1)) * Math.PI * 2 + index * 0.7;
        const radius = old ? 0 : 26 + Math.sqrt(index) * 16;
        const base = old || {
          x: Math.cos(angle) * radius,
          y: Math.sin(angle) * radius * 0.72,
        };
        const color = LAYER_COLORS[node.layer] || "#8fa3ba";
        const degree = node.degree || 0;
        return {
          ...node,
          x: base.x,
          y: base.y,
          vx: old ? old.vx : 0,
          vy: old ? old.vy : 0,
          r: 3.0 + Math.min(degree * 0.45, 4.4) + (node.importance >= 5 ? 0.9 : 0),
          color,
          rgb: hexToRgb(color),
          conflict: this.conflictIds.has(node.id),
        };
      });
      this.byId = new Map(this.nodes.map((n) => [n.id, n]));

      this.links = links
        .map((link) => {
          const source = this.byId.get(link.source);
          const target = this.byId.get(link.target);
          if (!source || !target) return null;
          return { ...link, source, target };
        })
        .filter(Boolean);

      this._seedPulses();
      this.alpha = 0.85;
      // settle a few dozen steps synchronously so the first frame is composed
      for (let i = 0; i < 150; i += 1) this._step(0.9);
      if (fit) this.fit();
      this.neighbors.clear();
      if (this.selected && !this.byId.has(this.selected)) this.selected = null;
    }

    fit(padding = 55) {
      if (!this.nodes.length) {
        this.cam = { x: 0, y: 0, k: 1 };
        return;
      }
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const n of this.nodes) {
        if (n.x < minX) minX = n.x;
        if (n.y < minY) minY = n.y;
        if (n.x > maxX) maxX = n.x;
        if (n.y > maxY) maxY = n.y;
      }
      const bw = Math.max(maxX - minX, 80) + padding * 2;
      const bh = Math.max(maxY - minY, 80) + padding * 2;
      const k = Math.min(this.width / bw, this.height / bh, 2.4);
      this.cam = {
        x: (minX + maxX) / 2,
        y: (minY + maxY) / 2,
        k: Math.max(0.4, Math.min(k, 2.4)),
      };
    }

    focus(id) {
      const node = this.byId.get(id);
      if (!node) return;
      this.selected = id;
      this._highlight(id);
      this.cam.x += (node.x - this.cam.x) * 0.75;
      this.cam.y += (node.y - this.cam.y) * 0.75;
      this.cam.k = Math.max(this.cam.k, 1.25);
    }

    clearSelection() {
      this.selected = null;
      this.neighbors.clear();
    }

    reheat(value = 0.6) {
      this.alpha = Math.max(this.alpha, value);
    }

    destroy() {
      this.running = false;
      cancelAnimationFrame(this._raf);
      if (this._resizeObserver) this._resizeObserver.disconnect();
      window.removeEventListener("resize", this._onResize);
    }

    /* ------------------------------------------------------------ internal */
    _observe() {
      this._onResize = () => this.resize();
      window.addEventListener("resize", this._onResize);
      if (window.ResizeObserver) {
        this._resizeObserver = new ResizeObserver(() => this.resize());
        this._resizeObserver.observe(this.canvas.parentElement || this.canvas);
      }
    }

    resize() {
      const parent = this.canvas.parentElement;
      const rect = parent ? parent.getBoundingClientRect() : this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      this.width = rect.width;
      this.height = rect.height;
      this.canvas.width = Math.floor(rect.width * this.dpr);
      this.canvas.height = Math.floor(rect.height * this.dpr);
      this.canvas.style.width = `${rect.width}px`;
      this.canvas.style.height = `${rect.height}px`;
      this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      this._seedStars();
    }

    _seedStars() {
      const count = Math.round((this.width * this.height) / 5200);
      this.stars = Array.from({ length: Math.min(count, 320) }, () => ({
        x: Math.random() * this.width,
        y: Math.random() * this.height,
        r: Math.random() * 1.1 + 0.25,
        a: Math.random() * 0.28 + 0.05,
        drift: (Math.random() - 0.5) * 0.012,
        phase: Math.random() * Math.PI * 2,
      }));
    }

    _seedPulses() {
      this.pulses = [];
      this.links.forEach((link, index) => {
        if (link.relation === "related" && Math.random() > 0.35) return;
        this.pulses.push({
          link,
          t: Math.random(),
          speed: (link.relation === "contradicts" ? 0.0022 : 0.0013) * (0.6 + Math.random()),
          phase: Math.random() * index,
        });
      });
    }

    _screen(node) {
      return {
        x: (node.x - this.cam.x) * this.cam.k + this.width / 2,
        y: (node.y - this.cam.y) * this.cam.k + this.height / 2,
      };
    }

    _toWorld(sx, sy) {
      return {
        x: (sx - this.width / 2) / this.cam.k + this.cam.x,
        y: (sy - this.height / 2) / this.cam.k + this.cam.y,
      };
    }

    _highlight(id) {
      this.neighbors.clear();
      if (!id) return;
      this.neighbors.add(id);
      for (const link of this.links) {
        if (link.source.id === id) this.neighbors.add(link.target.id);
        if (link.target.id === id) this.neighbors.add(link.source.id);
      }
    }

    _hitTest(sx, sy) {
      let best = null;
      let bestDist = Infinity;
      for (const node of this.nodes) {
        const p = this._screen(node);
        const dx = p.x - sx;
        const dy = p.y - sy;
        const dist = Math.hypot(dx, dy);
        const threshold = Math.max(node.r * this.cam.k + 7, 10);
        if (dist < threshold && dist < bestDist) {
          best = node;
          bestDist = dist;
        }
      }
      return best;
    }

    _bind() {
      const canvas = this.canvas;
      canvas.addEventListener("pointerdown", (event) => {
        const rect = canvas.getBoundingClientRect();
        const sx = event.clientX - rect.left;
        const sy = event.clientY - rect.top;
        const node = this._hitTest(sx, sy);
        this.moved = false;
        if (node) {
          this.dragging = node;
          node.pinned = true;
          this.reheat(0.45);
        } else {
          this.panning = { x: event.clientX, y: event.clientY, cx: this.cam.x, cy: this.cam.y };
        }
        canvas.setPointerCapture(event.pointerId);
      });

      canvas.addEventListener("pointermove", (event) => {
        const rect = canvas.getBoundingClientRect();
        const sx = event.clientX - rect.left;
        const sy = event.clientY - rect.top;
        this.pointer = { x: sx, y: sy };

        if (this.dragging) {
          const world = this._toWorld(sx, sy);
          this.dragging.x = world.x;
          this.dragging.y = world.y;
          this.dragging.vx = 0;
          this.dragging.vy = 0;
          this.moved = true;
          this.reheat(0.35);
          return;
        }
        if (this.panning) {
          this.cam.x = this.panning.cx - (event.clientX - this.panning.x) / this.cam.k;
          this.cam.y = this.panning.cy - (event.clientY - this.panning.y) / this.cam.k;
          this.moved = true;
          return;
        }

        const node = this._hitTest(sx, sy);
        if (node !== this.hovered) {
          this.hovered = node;
          if (node) this._highlight(node.id);
          else this._highlight(this.selected);
          if (this.options.onHover) {
            this.options.onHover(node, rect.left + sx, rect.top + sy);
          }
        } else if (node && this.options.onHover) {
          this.options.onHover(node, rect.left + sx, rect.top + sy);
        }
      });

      const end = (event) => {
        if (this.dragging) this.dragging.pinned = false;
        if (!this.moved && this.dragging) {
          this.selected = this.dragging.id;
          this._highlight(this.dragging.id);
          if (this.options.onSelect) this.options.onSelect(this.dragging);
        }
        if (!this.moved && !this.dragging && !this.panning) {
          this.clearSelection();
          if (this.options.onSelect) this.options.onSelect(null);
        }
        this.dragging = null;
        this.panning = null;
        try { canvas.releasePointerCapture(event.pointerId); } catch (err) { /* noop */ }
      };
      canvas.addEventListener("pointerup", end);
      canvas.addEventListener("pointercancel", end);

      canvas.addEventListener("pointerleave", () => {
        this.hovered = null;
        this._highlight(this.selected);
        if (this.options.onHover) this.options.onHover(null, 0, 0);
      });

      canvas.addEventListener("wheel", (event) => {
        event.preventDefault();
        const rect = canvas.getBoundingClientRect();
        const sx = event.clientX - rect.left;
        const sy = event.clientY - rect.top;
        const before = this._toWorld(sx, sy);
        const factor = Math.exp(-event.deltaY * 0.0012);
        this.cam.k = Math.max(0.32, Math.min(this.cam.k * factor, 3.4));
        const after = this._toWorld(sx, sy);
        this.cam.x += before.x - after.x;
        this.cam.y += before.y - after.y;
      }, { passive: false });

      canvas.addEventListener("dblclick", (event) => {
        const rect = canvas.getBoundingClientRect();
        const node = this._hitTest(event.clientX - rect.left, event.clientY - rect.top);
        if (node) this.focus(node.id);
      });
    }

    _step(alpha) {
      const nodes = this.nodes;
      const links = this.links;
      const n = nodes.length;
      if (!n) return;

      for (let i = 0; i < n; i += 1) {
        const a = nodes[i];
        for (let j = i + 1; j < n; j += 1) {
          const b = nodes[j];
          let dx = b.x - a.x;
          let dy = b.y - a.y;
          let dist2 = dx * dx + dy * dy;
          if (dist2 < 0.01) {
            dx = (Math.random() - 0.5) * 0.6;
            dy = (Math.random() - 0.5) * 0.6;
            dist2 = dx * dx + dy * dy;
          }
          const dist = Math.sqrt(dist2);
          const force = Math.min(620 / (dist2 + 70), 1.9) * alpha;
          const fx = (dx / dist) * force;
          const fy = (dy / dist) * force;
          a.vx -= fx;
          a.vy -= fy;
          b.vx += fx;
          b.vy += fy;
        }
      }

      for (const link of links) {
        const a = link.source;
        const b = link.target;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dist = Math.max(Math.hypot(dx, dy), 0.01);
        const weight = link.relation === "related" ? 1 : 1.25;
        const rest = (link.relation === "contradicts" ? 100 : 60) * weight;
        const force = ((dist - rest) / dist) * 0.03 * alpha;
        const fx = dx * force;
        const fy = dy * force;
        a.vx += fx;
        a.vy += fy;
        b.vx -= fx;
        b.vy -= fy;
      }

      for (const node of nodes) {
        node.vx -= node.x * 0.005 * alpha;
        node.vy -= node.y * 0.005 * alpha;
        node.vx *= 0.87;
        node.vy *= 0.87;
        if (!node.pinned) {
          node.x += node.vx;
          node.y += node.vy;
        }
      }
    }

    _loop() {
      if (!this.running) return;
      if (document.hidden) {
        this._raf = requestAnimationFrame(this._loop);
        return;
      }
      this.alpha = Math.max(this.alpha * 0.992, 0.012);
      if (this.alpha > 0.02) this._step(Math.min(this.alpha, 1));
      this._render();
      this._raf = requestAnimationFrame(this._loop);
    }

    _render() {
      const ctx = this.ctx;
      const { width, height } = this;
      ctx.clearRect(0, 0, width, height);

      const bg = ctx.createRadialGradient(width / 2, height * 0.46, 40, width / 2, height / 2, Math.max(width, height) * 0.75);
      bg.addColorStop(0, "#070d16");
      bg.addColorStop(1, "#04070c");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, width, height);

      const time = performance.now() / 1000;
      for (const star of this.stars) {
        star.x += star.drift;
        if (star.x < 0) star.x = width;
        if (star.x > width) star.x = 0;
        const twinkle = 0.6 + Math.sin(time * 0.7 + star.phase) * 0.4;
        ctx.fillStyle = `rgba(160, 210, 235, ${star.a * twinkle})`;
        ctx.beginPath();
        ctx.arc(star.x, star.y, star.r, 0, Math.PI * 2);
        ctx.fill();
      }

      const k = this.cam.k;
      const focus = this.hovered || (this.selected ? this.byId.get(this.selected) : null);
      const activeIds = this.neighbors;

      for (const link of this.links) {
        const a = this._screen(link.source);
        const b = this._screen(link.target);
        const [r, g, bl, alpha] = EDGE_COLORS[link.relation] || EDGE_COLORS.related;
        const highlighted = focus && (link.source.id === focus.id || link.target.id === focus.id);
        const dimmed = focus && !highlighted;
        ctx.beginPath();
        ctx.strokeStyle = `rgba(${r}, ${g}, ${bl}, ${(highlighted ? alpha * 3.2 : alpha) * (dimmed ? 0.42 : 1)})`;
        ctx.lineWidth = (link.relation === "contradicts" ? 1.2 : highlighted ? 1.35 : 0.75) * Math.min(Math.max(k, 0.6), 1.8);
        if (link.relation === "contradicts") ctx.setLineDash([4, 5]);
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
        ctx.setLineDash([]);
      }

      // travelling pulses
      for (const pulse of this.pulses) {
        const link = pulse.link;
        if (!link.source || !link.target) continue;
        pulse.t += pulse.speed;
        if (pulse.t > 1) pulse.t -= 1;
        const a = this._screen(link.source);
        const b = this._screen(link.target);
        const x = a.x + (b.x - a.x) * pulse.t;
        const y = a.y + (b.y - a.y) * pulse.t;
        const [r, g, bl] = EDGE_COLORS[link.relation] || EDGE_COLORS.related;
        const alpha = link.relation === "contradicts" ? 0.8 : 0.5;
        ctx.fillStyle = `rgba(${r}, ${g}, ${bl}, ${alpha})`;
        ctx.beginPath();
        ctx.arc(x, y, link.relation === "contradicts" ? 1.5 : 1.1, 0, Math.PI * 2);
        ctx.fill();
      }

      // nodes
      for (const node of this.nodes) {
        const p = this._screen(node);
        const radius = Math.max(node.r * Math.min(k, 1.6), 1.6);
        const dim = focus && !activeIds.has(node.id);
        const alpha = dim ? 0.26 : 1;

        if (node.conflict) {
          const pulse = 0.5 + Math.sin(time * 2.2 + node.x) * 0.5;
          ctx.beginPath();
          ctx.arc(p.x, p.y, radius + 6 + pulse * 4, 0, Math.PI * 2);
          ctx.strokeStyle = `rgba(251, 113, 133, ${0.1 + pulse * 0.12})`;
          ctx.lineWidth = 1;
          ctx.stroke();
        }

        ctx.beginPath();
        ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${node.rgb[0]}, ${node.rgb[1]}, ${node.rgb[2]}, ${0.13 * alpha})`;
        ctx.fill();

        ctx.beginPath();
        ctx.arc(p.x, p.y, radius * 0.62, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${node.rgb[0]}, ${node.rgb[1]}, ${node.rgb[2]}, ${0.9 * alpha})`;
        ctx.fill();

        ctx.beginPath();
        ctx.arc(p.x, p.y, radius * 0.26, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(255, 255, 255, ${0.72 * alpha})`;
        ctx.fill();

        if (this.selected === node.id) {
          ctx.beginPath();
          ctx.arc(p.x, p.y, radius + 7, 0, Math.PI * 2);
          ctx.strokeStyle = "rgba(232, 239, 248, .55)";
          ctx.lineWidth = 1.2;
          ctx.stroke();
        }

        const showLabel = this.selected === node.id || (focus && activeIds.has(node.id)) || (k > 2.7 && node.importance >= 4);
        if (showLabel && !dim) {
          ctx.font = `500 ${Math.min(Math.max(10, k * 9), 13)}px "Segoe UI", "Leelawadee UI", sans-serif`;
          ctx.fillStyle = "rgba(214, 228, 242, .82)";
          ctx.textAlign = "left";
          ctx.textBaseline = "middle";
          const label = node.label.length > 42 ? `${node.label.slice(0, 42)}…` : node.label;
          ctx.fillText(label, p.x + radius + 6, p.y + 0.5);
        }
      }
    }
  }

  window.MemoryGraph = MemoryGraph;
})();
