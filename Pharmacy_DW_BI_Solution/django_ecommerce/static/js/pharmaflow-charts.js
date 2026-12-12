/* PharmaFlow Interactive BI & ML Chart Engine (Zero CDN, HiDPI Retina Canvas, Hover Tooltips) */
window.PharmaCharts = (function () {
  'use strict';

  const PALETTE = ['#10B981', '#06B6D4', '#3B82F6', '#FBBF24', '#8B5CF6', '#F87171', '#14B8A6', '#6366F1'];
  const chartRegistry = {};

  function getThemeInk() {
    const light = document.documentElement.getAttribute('data-theme') === 'light';
    return {
      light,
      ink: light ? '#0F172A' : '#F8FAFC',
      inkSub: light ? '#334155' : '#CBD5E1',
      muted: light ? '#64748B' : '#94A3B8',
      grid: light ? '#E2E8F0' : 'rgba(248, 250, 252, 0.10)',
      dotStroke: light ? '#FFFFFF' : '#092228',
      mapFill: light ? '#ECFDF5' : 'rgba(16, 185, 129, 0.12)',
      mapStroke: light ? '#6EE7B7' : 'rgba(52, 211, 153, 0.45)',
    };
  }

  function setupCanvas(canvas) {
    if (!canvas) return null;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const parentW = canvas.parentElement ? canvas.parentElement.clientWidth : 600;
    const cssW = Math.max(300, canvas.getAttribute('data-width') ? parseInt(canvas.getAttribute('data-width'), 10) : parentW);
    const cssH = parseInt(canvas.getAttribute('data-height') || canvas.getAttribute('height') || '290', 10);
    canvas.style.width = '100%';
    canvas.style.height = cssH + 'px';
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, W: cssW, H: cssH };
  }

  function fmtNum(v) {
    if (v === null || v === undefined || isNaN(v)) return '0';
    const av = Math.abs(v);
    if (av >= 1000000) return (v / 1000000).toFixed(2) + 'M';
    if (av >= 10000) return (v / 1000).toFixed(1) + 'K';
    if (Math.abs(v - Math.round(v)) < 0.001) return Math.round(v).toLocaleString('fr-FR');
    return Number(v).toLocaleString('fr-FR', { maximumFractionDigits: 2 });
  }

  function ensureTooltip(canvas) {
    let tip = document.getElementById('pfChartTooltip');
    if (!tip) {
      tip = document.createElement('div');
      tip.id = 'pfChartTooltip';
      tip.style.cssText = 'position:fixed;display:none;pointer-events:none;z-index:9998;background:#0F172A;color:#F8FAFC;padding:6px 10px;border-radius:8px;font-size:12px;font-weight:600;box-shadow:0 8px 20px rgba(15,23,42,0.28);border:1px solid rgba(16,185,129,0.45);max-width:260px;';
      document.body.appendChild(tip);
    }
    return tip;
  }

  function attachHover(canvas, hitZones) {
    const tip = ensureTooltip(canvas);
    canvas.onmousemove = function (ev) {
      const rect = canvas.getBoundingClientRect();
      const mx = ev.clientX - rect.left;
      const my = ev.clientY - rect.top;
      let hit = null;
      for (let i = hitZones.length - 1; i >= 0; i--) {
        const z = hitZones[i];
        if (z.r !== undefined) {
          const dx = mx - z.cx, dy = my - z.cy;
          if (dx * dx + dy * dy <= (z.r + 5) * (z.r + 5)) { hit = z; break; }
        } else if (mx >= z.x && mx <= z.x + z.w && my >= z.y && my <= z.y + z.h) {
          hit = z; break;
        }
      }
      if (hit) {
        tip.innerHTML = hit.text;
        tip.style.display = 'block';
        tip.style.left = Math.min(window.innerWidth - 270, ev.clientX + 14) + 'px';
        tip.style.top = Math.max(10, ev.clientY - 38) + 'px';
        canvas.style.cursor = 'pointer';
      } else {
        tip.style.display = 'none';
        canvas.style.cursor = 'default';
      }
    };
    canvas.onmouseleave = function () {
      tip.style.display = 'none';
    };
  }

  function registerAndDraw(id, drawFn) {
    chartRegistry[id] = drawFn;
    drawFn();
  }

  function renderBarChart(id, cfg) {
    registerAndDraw(id, () => {
      const canvas = document.getElementById(id);
      const s = setupCanvas(canvas);
      if (!s) return;
      const { ctx, W, H } = s;
      const labels = cfg.labels || [];
      const datasets = cfg.datasets || [];
      const horiz = !!cfg.horizontal;
      const hitZones = [];

      const tk = getThemeInk();
      ctx.clearRect(0, 0, W, H);
      if (!labels.length) {
        ctx.fillStyle = tk.muted; ctx.font = '13px system-ui'; ctx.fillText('Aucune donnée disponible', 20, 40);
        return;
      }

      const maxLabelLen = Math.max(...labels.map(l => String(l).length), 4);
      const pad = horiz
        ? { l: Math.min(185, Math.max(95, maxLabelLen * 6.4)), r: 52, t: datasets.length > 1 ? 34 : 16, b: 24 }
        : { l: 54, r: 18, t: datasets.length > 1 ? 36 : 22, b: 46 };
      const gw = Math.max(80, W - pad.l - pad.r);
      const gh = Math.max(80, H - pad.t - pad.b);

      let allVals = [0];
      datasets.forEach(ds => ds.data.forEach(v => allVals.push(Number(v) || 0)));
      let minV = Math.min(...allVals);
      let maxV = Math.max(...allVals);
      if (minV === maxV) maxV = minV + 1;
      const span = maxV - minV;

      // Legend
      if (datasets.length > 1) {
        let lx = pad.l;
        datasets.forEach((ds, i) => {
          const col = ds.color || PALETTE[i % PALETTE.length];
          ctx.fillStyle = col; ctx.fillRect(lx, 8, 11, 11);
          ctx.fillStyle = tk.ink; ctx.font = 'bold 11px system-ui';
          ctx.fillText(ds.label || '', lx + 15, 17);
          lx += ctx.measureText(ds.label || '').width + 34;
        });
      }

      if (horiz) {
        const slot = gh / labels.length;
        const bh = Math.max(8, Math.min(26, (slot - 8) / Math.max(1, datasets.length)));
        const zeroX = pad.l + ((0 - minV) / span) * gw;

        // Grid
        ctx.strokeStyle = tk.grid;
        ctx.beginPath(); ctx.moveTo(zeroX, pad.t); ctx.lineTo(zeroX, H - pad.b); ctx.stroke();

        if (cfg.threshold !== undefined) {
          const tx = pad.l + ((cfg.threshold - minV) / span) * gw;
          ctx.save(); ctx.setLineDash([4, 3]); ctx.strokeStyle = '#F87171'; ctx.lineWidth = 1.5;
          ctx.beginPath(); ctx.moveTo(tx, pad.t); ctx.lineTo(tx, H - pad.b); ctx.stroke();
          ctx.restore();
          ctx.fillStyle = '#F87171'; ctx.font = 'bold 10px system-ui';
          ctx.fillText('Seuil ' + cfg.threshold, tx + 4, H - 8);
        }

        labels.forEach((lbl, i) => {
          const sy = pad.t + i * slot + (slot - bh * datasets.length) / 2;
          ctx.fillStyle = tk.ink; ctx.font = '600 11px system-ui';
          const shortLbl = String(lbl).length > 26 ? String(lbl).slice(0, 25) + '…' : String(lbl);
          ctx.fillText(shortLbl, 6, pad.t + i * slot + slot / 2 + 4);

          datasets.forEach((ds, di) => {
            const val = Number(ds.data[i] || 0);
            const xVal = pad.l + ((val - minV) / span) * gw;
            const bx = Math.min(zeroX, xVal);
            const bw = Math.max(3, Math.abs(xVal - zeroX));
            const by = sy + di * (bh + 2);
            const col = Array.isArray(ds.colors) ? ds.colors[i % ds.colors.length] : (ds.color || PALETTE[di % PALETTE.length]);
            ctx.fillStyle = col;
            ctx.beginPath();
            ctx.roundRect ? ctx.roundRect(bx, by, bw, bh, 4) : ctx.rect(bx, by, bw, bh);
            ctx.fill();
            ctx.fillStyle = tk.inkSub; ctx.font = 'bold 10px system-ui';
            ctx.fillText(fmtNum(val) + (cfg.suffix || ''), Math.max(zeroX, xVal) + 5, by + bh / 2 + 3);
            hitZones.push({ x: bx, y: by, w: bw + 35, h: bh, text: `<strong>${lbl}</strong><br/>${ds.label || 'Valeur'} : ${fmtNum(val)}${cfg.suffix || ''}` });
          });
        });
      } else {
        // Vertical bar chart
        ctx.font = '10px system-ui';
        for (let k = 0; k <= 4; k++) {
          const v = minV + (span * k) / 4;
          const y = pad.t + gh * (1 - (v - minV) / span);
          ctx.strokeStyle = tk.grid;
          ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(W - pad.r, y); ctx.stroke();
          ctx.fillStyle = tk.muted;
          ctx.fillText(fmtNum(v), 4, y + 3);
        }
        const zeroY = pad.t + gh * (1 - (0 - minV) / span);
        if (cfg.baseline !== undefined) {
          const by = pad.t + gh * (1 - (cfg.baseline - minV) / span);
          ctx.save(); ctx.setLineDash([5, 4]); ctx.strokeStyle = '#F87171'; ctx.lineWidth = 1.6;
          ctx.beginPath(); ctx.moveTo(pad.l, by); ctx.lineTo(W - pad.r, by); ctx.stroke();
          ctx.restore();
          ctx.fillStyle = '#F87171'; ctx.font = 'bold 10px system-ui';
          ctx.fillText(cfg.baselineLabel || ('Seuil ' + cfg.baseline), W - 135, by - 4);
        }

        const slot = gw / labels.length;
        const bw = Math.max(8, Math.min(28, (slot - 12) / Math.max(1, datasets.length)));
        labels.forEach((lbl, i) => {
          const gx = pad.l + i * slot + (slot - bw * datasets.length - (datasets.length - 1) * 3) / 2;
          datasets.forEach((ds, di) => {
            const val = Number(ds.data[i] || 0);
            const yVal = pad.t + gh * (1 - (val - minV) / span);
            const topY = Math.min(zeroY, yVal);
            const bh = Math.max(3, Math.abs(yVal - zeroY));
            const bx = gx + di * (bw + 3);
            const col = Array.isArray(ds.colors) ? ds.colors[i % ds.colors.length] : (ds.color || PALETTE[di % PALETTE.length]);
            ctx.fillStyle = col;
            ctx.fillRect(bx, topY, bw, bh);
            if (labels.length <= 10 && datasets.length <= 3) {
              ctx.fillStyle = tk.ink; ctx.font = 'bold 10px system-ui';
              ctx.textAlign = 'center';
              ctx.fillText(fmtNum(val), bx + bw / 2, topY - 4);
              ctx.textAlign = 'left';
            }
            hitZones.push({ x: bx, y: topY - 4, w: bw, h: bh + 8, text: `<strong>${lbl}</strong><br/>${ds.label || 'Valeur'} : ${fmtNum(val)}${cfg.suffix || ''}` });
          });
          ctx.fillStyle = tk.inkSub; ctx.font = '600 10px system-ui';
          ctx.textAlign = 'center';
          const shortLbl = String(lbl).length > 12 ? String(lbl).slice(0, 11) + '…' : String(lbl);
          ctx.fillText(shortLbl, pad.l + i * slot + slot / 2, H - 16);
          ctx.textAlign = 'left';
        });
      }
      attachHover(canvas, hitZones);
    });
  }

  function renderLineChart(id, cfg) {
    registerAndDraw(id, () => {
      const canvas = document.getElementById(id);
      const s = setupCanvas(canvas);
      if (!s) return;
      const { ctx, W, H } = s;
      const labels = cfg.labels || [];
      const datasets = cfg.datasets || [];
      const hitZones = [];
      ctx.clearRect(0, 0, W, H);
      if (!labels.length) return;
      const tk = getThemeInk();

      const pad = { l: 54, r: 22, t: 36, b: 36 };
      const gw = W - pad.l - pad.r, gh = H - pad.t - pad.b;

      let minV = Infinity, maxV = -Infinity;
      datasets.forEach(ds => ds.data.forEach(v => {
        if (v === null || v === undefined) return;
        const n = Number(v);
        if (Number.isNaN(n)) return;
        if (n < minV) minV = n;
        if (n > maxV) maxV = n;
      }));
      if (Array.isArray(cfg.bandHigh)) {
        cfg.bandHigh.forEach(v => { if (v !== null && v !== undefined && Number(v) > maxV) maxV = Number(v); });
      }
      if (Array.isArray(cfg.bandLow)) {
        cfg.bandLow.forEach(v => { if (v !== null && v !== undefined && Number(v) < minV) minV = Number(v); });
      }
      if (!Number.isFinite(minV)) minV = 0;
      if (!Number.isFinite(maxV)) maxV = 1;
      if (minV > 0 && !cfg.tightY) minV = 0;
      if (minV === maxV) maxV = minV + 1;
      const span = maxV - minV;

      let lx = pad.l;
      datasets.forEach((ds, i) => {
        const col = ds.color || PALETTE[i % PALETTE.length];
        ctx.fillStyle = col; ctx.fillRect(lx, 8, 12, 4);
        ctx.fillStyle = tk.ink; ctx.font = 'bold 11px system-ui';
        ctx.fillText(ds.label || '', lx + 16, 15);
        lx += ctx.measureText(ds.label || '').width + 34;
      });

      ctx.font = '10px system-ui';
      for (let k = 0; k <= 4; k++) {
        const v = minV + (span * k) / 4;
        const y = pad.t + gh * (1 - (v - minV) / span);
        ctx.strokeStyle = tk.grid;
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(W - pad.r, y); ctx.stroke();
        ctx.fillStyle = tk.muted;
        ctx.fillText(fmtNum(v), 4, y + 3);
      }

      const step = labels.length > 1 ? gw / (labels.length - 1) : gw;
      if (Array.isArray(cfg.bandLow) && Array.isArray(cfg.bandHigh)) {
        const ptsTop = [], ptsBot = [];
        for (let i = 0; i < labels.length; i++) {
          const lo = cfg.bandLow[i], hi = cfg.bandHigh[i];
          if (lo === null || lo === undefined || hi === null || hi === undefined) continue;
          const x = labels.length > 1 ? pad.l + i * step : pad.l + gw / 2;
          ptsTop.push([x, pad.t + gh * (1 - (Number(hi) - minV) / span)]);
          ptsBot.push([x, pad.t + gh * (1 - (Number(lo) - minV) / span)]);
        }
        if (ptsTop.length >= 2) {
          ctx.save();
          ctx.fillStyle = cfg.bandColor || 'rgba(11, 195, 226, 0.16)';
          ctx.beginPath();
          ptsTop.forEach((p, idx) => idx === 0 ? ctx.moveTo(p[0], p[1]) : ctx.lineTo(p[0], p[1]));
          for (let j = ptsBot.length - 1; j >= 0; j--) ctx.lineTo(ptsBot[j][0], ptsBot[j][1]);
          ctx.closePath();
          ctx.fill();
          ctx.restore();
        }
      }

      datasets.forEach((ds, di) => {
        const col = ds.color || PALETTE[di % PALETTE.length];
        ctx.save();
        ctx.strokeStyle = col; ctx.lineWidth = ds.dashed ? 2.4 : 2.6;
        if (ds.dashed) ctx.setLineDash([6, 4]);
        ctx.beginPath();
        let penDown = false;
        ds.data.forEach((v, i) => {
          if (v === null || v === undefined) { penDown = false; return; }
          const x = labels.length > 1 ? pad.l + i * step : pad.l + gw / 2;
          const y = pad.t + gh * (1 - (Number(v) - minV) / span);
          if (!penDown) { ctx.moveTo(x, y); penDown = true; } else ctx.lineTo(x, y);
        });
        ctx.stroke();
        ctx.restore();

        ds.data.forEach((v, i) => {
          if (v === null || v === undefined) return;
          const val = Number(v);
          const x = labels.length > 1 ? pad.l + i * step : pad.l + gw / 2;
          const y = pad.t + gh * (1 - (val - minV) / span);
          const isHighlight = (cfg.highlightLabel && labels[i] === cfg.highlightLabel);
          ctx.beginPath();
          ctx.arc(x, y, isHighlight ? 6.5 : 4, 0, Math.PI * 2);
          ctx.fillStyle = isHighlight ? '#F87171' : col;
          ctx.fill();
          ctx.strokeStyle = tk.dotStroke; ctx.lineWidth = 1.5; ctx.stroke();
          hitZones.push({ cx: x, cy: y, r: 8, text: `<strong>${labels[i]}</strong><br/>${ds.label || 'Valeur'} : ${fmtNum(val)}${cfg.suffix || ''}` });
        });
      });

      labels.forEach((lbl, i) => {
        if (labels.length <= 10 || i % Math.ceil(labels.length / 8) === 0 || i === labels.length - 1) {
          const x = labels.length > 1 ? pad.l + i * step : pad.l + gw / 2;
          ctx.fillStyle = tk.inkSub; ctx.font = '600 10px system-ui';
          ctx.textAlign = 'center';
          ctx.fillText(String(lbl), x, H - 12);
          ctx.textAlign = 'left';
        }
      });
      attachHover(canvas, hitZones);
    });
  }

  function renderComboChart(id, cfg) {
    registerAndDraw(id, () => {
      const canvas = document.getElementById(id);
      const s = setupCanvas(canvas);
      if (!s) return;
      const { ctx, W, H } = s;
      const labels = cfg.labels || [];
      const barData = cfg.barData || [];
      const lineData = cfg.lineData || [];
      const hitZones = [];
      ctx.clearRect(0, 0, W, H);
      if (!labels.length) return;
      const tk = getThemeInk();

      const pad = { l: 54, r: 46, t: 36, b: 36 };
      const gw = W - pad.l - pad.r, gh = H - pad.t - pad.b;

      const bMin = Math.min(0, ...barData);
      const bMax = Math.max(1, ...barData);
      const bSpan = bMax - bMin;
      const lMin = Math.min(0, ...lineData);
      const lMax = Math.max(1, ...lineData);
      const lSpan = lMax - lMin;

      // Legend
      ctx.fillStyle = cfg.barColor || '#10B981'; ctx.fillRect(pad.l, 8, 11, 11);
      ctx.fillStyle = tk.ink; ctx.font = 'bold 11px system-ui';
      ctx.fillText(cfg.barLabel || 'Volume', pad.l + 16, 17);
      const x2 = pad.l + ctx.measureText(cfg.barLabel || 'Volume').width + 38;
      ctx.fillStyle = cfg.lineColor || '#F87171'; ctx.fillRect(x2, 12, 14, 3);
      ctx.fillStyle = tk.ink; ctx.fillText(cfg.lineLabel || 'Taux %', x2 + 18, 17);

      const zeroY = pad.t + gh * (1 - (0 - bMin) / bSpan);
      ctx.font = '10px system-ui';
      for (let k = 0; k <= 4; k++) {
        const bv = bMin + (bSpan * k) / 4;
        const lv = lMin + (lSpan * k) / 4;
        const y = pad.t + gh * (1 - (bv - bMin) / bSpan);
        ctx.strokeStyle = tk.grid;
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(W - pad.r, y); ctx.stroke();
        ctx.fillStyle = tk.muted; ctx.fillText(fmtNum(bv), 4, y + 3);
        ctx.fillText(fmtNum(lv) + (cfg.lineSuffix || '%'), W - pad.r + 6, y + 3);
      }

      const slot = gw / labels.length;
      const bw = Math.max(10, Math.min(34, slot * 0.52));
      barData.forEach((v, i) => {
        const val = Number(v) || 0;
        const bx = pad.l + i * slot + (slot - bw) / 2;
        const yVal = pad.t + gh * (1 - (val - bMin) / bSpan);
        const topY = Math.min(zeroY, yVal);
        const bh = Math.max(3, Math.abs(yVal - zeroY));
        ctx.fillStyle = val < 0 ? '#F87171' : (cfg.barColor || '#10B981');
        ctx.fillRect(bx, topY, bw, bh);
        ctx.fillStyle = tk.inkSub; ctx.font = '600 10px system-ui';
        ctx.textAlign = 'center';
        ctx.fillText(String(labels[i]).slice(0, 10), pad.l + i * slot + slot / 2, H - 12);
        ctx.textAlign = 'left';
        hitZones.push({ x: bx, y: topY, w: bw, h: bh, text: `<strong>${labels[i]}</strong><br/>${cfg.barLabel}: ${fmtNum(val)}<br/>${cfg.lineLabel}: ${fmtNum(lineData[i])}${cfg.lineSuffix || ''}` });
      });

      ctx.strokeStyle = cfg.lineColor || '#E11D48'; ctx.lineWidth = 2.5;
      ctx.beginPath();
      lineData.forEach((v, i) => {
        const x = pad.l + i * slot + slot / 2;
        const y = pad.t + gh * (1 - ((Number(v) || 0) - lMin) / lSpan);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();

      lineData.forEach((v, i) => {
        const val = Number(v) || 0;
        const x = pad.l + i * slot + slot / 2;
        const y = pad.t + gh * (1 - (val - lMin) / lSpan);
        ctx.beginPath(); ctx.arc(x, y, 4.5, 0, Math.PI * 2);
        ctx.fillStyle = cfg.lineColor || '#E11D48'; ctx.fill();
        ctx.strokeStyle = '#FFFFFF'; ctx.lineWidth = 1.5; ctx.stroke();
        hitZones.push({ cx: x, cy: y, r: 8, text: `<strong>${labels[i]}</strong><br/>${cfg.lineLabel}: ${fmtNum(val)}${cfg.lineSuffix || ''}` });
      });
      attachHover(canvas, hitZones);
    });
  }

  function renderWaterfallChart(id, cfg) {
    registerAndDraw(id, () => {
      const canvas = document.getElementById(id);
      const s = setupCanvas(canvas);
      if (!s) return;
      const { ctx, W, H } = s;
      const labels = cfg.labels || [];
      const values = cfg.values || [];
      const hitZones = [];
      ctx.clearRect(0, 0, W, H);
      if (!labels.length) return;
      const tk = getThemeInk();

      const pad = { l: 54, r: 18, t: 24, b: 36 };
      const gw = W - pad.l - pad.r, gh = H - pad.t - pad.b;

      let running = 0;
      const bars = [];
      let minV = 0, maxV = 0;
      values.forEach((v, i) => {
        const val = Number(v) || 0;
        const start = running;
        const end = running + val;
        running = end;
        minV = Math.min(minV, start, end);
        maxV = Math.max(maxV, start, end);
        bars.push({ label: labels[i], val, start, end, isTotal: false });
      });
      bars.push({ label: 'Total Net', val: running, start: 0, end: running, isTotal: true });
      minV = Math.min(minV, 0, running);
      maxV = Math.max(maxV, 1, running);
      const span = maxV - minV;

      ctx.font = '10px system-ui';
      for (let k = 0; k <= 4; k++) {
        const v = minV + (span * k) / 4;
        const y = pad.t + gh * (1 - (v - minV) / span);
        ctx.strokeStyle = tk.grid;
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(W - pad.r, y); ctx.stroke();
        ctx.fillStyle = tk.muted; ctx.fillText(fmtNum(v), 4, y + 3);
      }

      const slot = gw / bars.length;
      const bw = Math.max(12, Math.min(44, slot * 0.62));
      bars.forEach((b, i) => {
        const x = pad.l + i * slot + (slot - bw) / 2;
        const y1 = pad.t + gh * (1 - (b.start - minV) / span);
        const y2 = pad.t + gh * (1 - (b.end - minV) / span);
        const topY = Math.min(y1, y2);
        const bh = Math.max(4, Math.abs(y1 - y2));
        ctx.fillStyle = b.isTotal ? '#06B6D4' : (b.val >= 0 ? '#10B981' : '#F87171');
        ctx.fillRect(x, topY, bw, bh);
        ctx.fillStyle = tk.ink; ctx.font = 'bold 9.5px system-ui'; ctx.textAlign = 'center';
        ctx.fillText((b.val >= 0 && !b.isTotal ? '+' : '') + fmtNum(b.val), x + bw / 2, topY - 4);
        ctx.fillStyle = tk.inkSub; ctx.font = '600 10px system-ui';
        ctx.fillText(String(b.label).slice(0, 9), x + bw / 2, H - 12);
        ctx.textAlign = 'left';
        hitZones.push({ x, y: topY, w: bw, h: bh, text: `<strong>${b.label}</strong><br/>Variation : ${fmtNum(b.val)}<br/>Cumul : ${fmtNum(b.end)}` });
      });
      attachHover(canvas, hitZones);
    });
  }

  function renderDonutChart(id, cfg) {
    registerAndDraw(id, () => {
      const canvas = document.getElementById(id);
      const s = setupCanvas(canvas);
      if (!s) return;
      const { ctx, W, H } = s;
      const labels = cfg.labels || [];
      const values = (cfg.values || []).map(v => Math.max(0, Number(v) || 0));
      const colors = cfg.colors || PALETTE;
      const total = values.reduce((a, b) => a + b, 0) || 1;
      const hitZones = [];
      ctx.clearRect(0, 0, W, H);
      const tk = getThemeInk();

      const cx = Math.min(W * 0.34, H * 0.48);
      const cy = H * 0.5;
      const outerR = Math.min(cx - 14, cy - 16);
      const innerR = outerR * 0.56;

      let angle = -Math.PI / 2;
      values.forEach((v, i) => {
        const slice = (v / total) * Math.PI * 2;
        const col = colors[i % colors.length];
        ctx.beginPath();
        ctx.arc(cx, cy, outerR, angle, angle + slice);
        ctx.arc(cx, cy, innerR, angle + slice, angle, true);
        ctx.closePath();
        ctx.fillStyle = col;
        ctx.fill();
        angle += slice;
      });

      // Center KPI label
      ctx.fillStyle = tk.ink; ctx.font = 'bold 14px system-ui'; ctx.textAlign = 'center';
      ctx.fillText(fmtNum(total), cx, cy + 2);
      ctx.fillStyle = tk.muted; ctx.font = '10px system-ui';
      ctx.fillText(cfg.centerLabel || 'Total', cx, cy + 16);
      ctx.textAlign = 'left';

      // Right Legend
      const lx = cx + outerR + 22;
      const maxRows = Math.min(labels.length, 8);
      const startY = Math.max(18, (H - maxRows * 26) / 2);
      for (let i = 0; i < maxRows; i++) {
        const y = startY + i * 26;
        const col = colors[i % colors.length];
        const pct = ((values[i] / total) * 100).toFixed(1);
        ctx.fillStyle = col; ctx.fillRect(lx, y, 11, 11);
        ctx.fillStyle = tk.ink; ctx.font = '600 11px system-ui';
        const txt = `${String(labels[i]).slice(0, 18)} (${pct}%)`;
        ctx.fillText(txt, lx + 17, y + 10);
        hitZones.push({ x: lx, y: y - 2, w: W - lx, h: 20, text: `<strong>${labels[i]}</strong><br/>${fmtNum(values[i])} (${pct}%)` });
      }
      attachHover(canvas, hitZones);
    });
  }

  function renderGeoBubbleChart(id, points) {
    registerAndDraw(id, () => {
      const canvas = document.getElementById(id);
      const s = setupCanvas(canvas);
      if (!s) return;
      const { ctx, W, H } = s;
      const pts = points || [];
      const hitZones = [];
      ctx.clearRect(0, 0, W, H);
      const tk = getThemeInk();

      // Clean bounding box covering France (lat 42..51.5, lon -5..8.5)
      const pad = 26;
      const gw = W - pad * 2, gh = H - pad * 2;
      const lonMin = -5.2, lonMax = 8.6, latMin = 42.0, latMax = 51.4;
      function proj(lat, lon) {
        return {
          x: pad + ((lon - lonMin) / (lonMax - lonMin)) * gw,
          y: pad + ((latMax - lat) / (latMax - latMin)) * gh,
        };
      }

      // Light France hexagon silhouette backdrop
      const outline = [
        [51.09, 2.38], [50.1, 1.5], [48.6, -2.0], [48.4, -4.5], [47.3, -2.4], [46.0, -1.2],
        [43.4, -1.7], [42.5, 3.1], [43.3, 5.4], [43.7, 7.4], [45.9, 6.9], [47.6, 7.5], [49.0, 8.2], [50.0, 4.7]
      ];
      ctx.beginPath();
      outline.forEach(([la, lo], i) => {
        const p = proj(la, lo);
        if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      });
      ctx.closePath();
      ctx.fillStyle = tk.mapFill; ctx.fill();
      ctx.strokeStyle = tk.mapStroke; ctx.lineWidth = 1.8; ctx.stroke();

      const maxRev = Math.max(1, ...pts.map(p => Number(p.rev_ttc) || 0));
      pts.forEach((pt, idx) => {
        const pos = proj(pt.lat, pt.lon);
        const r = Math.max(5, Math.min(26, 5 + Math.sqrt((Number(pt.rev_ttc) || 0) / maxRev) * 21));
        ctx.beginPath(); ctx.arc(pos.x, pos.y, r, 0, Math.PI * 2);
        ctx.fillStyle = idx === 0 ? 'rgba(16, 185, 129, 0.82)' : 'rgba(6, 182, 212, 0.78)';
        ctx.fill();
        ctx.strokeStyle = tk.dotStroke; ctx.lineWidth = 1.5; ctx.stroke();
        if (idx < 6 || pt.rev_ttc > maxRev * 0.01) {
          ctx.fillStyle = tk.ink; ctx.font = 'bold 10px system-ui';
          ctx.fillText(`${pt.ville} (${fmtNum(pt.rev_ttc)})`, pos.x + r + 4, pos.y + 3);
        }
        hitZones.push({
          cx: pos.x, cy: pos.y, r,
          text: `<strong>${pt.ville}</strong> (${pt.region})<br/>Clients : ${pt.clients} · Cmd : ${pt.orders}<br/>CA TTC : ${fmtNum(pt.rev_ttc)}`
        });
      });
      attachHover(canvas, hitZones);
    });
  }

  window.addEventListener('resize', () => {
    Object.values(chartRegistry).forEach(fn => fn());
  });
  window.addEventListener('pf:themechange', () => {
    Object.values(chartRegistry).forEach(fn => fn());
  });

  return {
    renderBarChart,
    renderLineChart,
    renderComboChart,
    renderWaterfallChart,
    renderDonutChart,
    renderGeoBubbleChart,
  };
})();
