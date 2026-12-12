/* PharmaFlow UI & Animations Engine (Balkis Trabelsi) — Zero external dependencies */
(function () {
  'use strict';

  // 1. Staggered Scroll Reveal via IntersectionObserver
  const revealNodes = document.querySelectorAll('.kpi-card, .card-panel, .product-card, .pillar-item, .section-header');
  revealNodes.forEach((el, idx) => {
    el.classList.add('reveal');
    el.style.transitionDelay = Math.min(idx % 6, 5) * 45 + 'ms';
  });

  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          // Animate child horizontal risk/progress bars smoothly
          entry.target.querySelectorAll('.anim-bar-fill[data-width]').forEach((bar) => {
            requestAnimationFrame(() => {
              bar.style.width = bar.getAttribute('data-width');
            });
          });
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.06, rootMargin: '0px 0px -20px 0px' });

    revealNodes.forEach((el) => io.observe(el));
  } else {
    revealNodes.forEach((el) => el.classList.add('is-visible'));
  }

  // 2. Smooth Count-Up Animation on numeric KPI values ([data-countup] or plain numeric .kpi-value)
  function animateValue(el, start, end, duration, decimals, prefix, suffix) {
    const t0 = performance.now();
    function step(now) {
      const p = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      const val = start + (end - start) * eased;
      const formatted = val.toLocaleString('fr-FR', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      });
      el.textContent = prefix + formatted + suffix;
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  document.querySelectorAll('.kpi-value[data-countup]').forEach((el) => {
    const raw = (el.getAttribute('data-countup') || '').replace(/\s+/g, '').replace(',', '.');
    const target = parseFloat(raw);
    if (isNaN(target)) return;
    const dec = parseInt(el.getAttribute('data-decimals') || '0', 10);
    const prefix = el.getAttribute('data-prefix') || '';
    const suffix = el.getAttribute('data-suffix') || '';
    animateValue(el, 0, target, 720, dec, prefix, suffix);
  });

  // 3. Organized Collapsible Sidebar Groups (persist open/closed state cleanly)
  document.querySelectorAll('.nav-section-toggle').forEach((btn) => {
    const grp = btn.closest('.nav-group');
    const key = 'pf_nav_' + (btn.getAttribute('data-group') || '');
    // Keep any group containing an active link open automatically
    const hasActive = grp.querySelector('.nav-link.active') !== null;
    if (!hasActive && localStorage.getItem(key) === '1') {
      grp.classList.add('collapsed');
    }
    btn.addEventListener('click', () => {
      grp.classList.toggle('collapsed');
      localStorage.setItem(key, grp.classList.contains('collapsed') ? '1' : '0');
    });
  });

  // 4. Mobile Sidebar Drawer Toggle & Escape Key Closing
  const sidebar = document.querySelector('.sidebar');
  const menuBtn = document.getElementById('mobileMenuBtn');
  if (menuBtn && sidebar) {
    menuBtn.addEventListener('click', () => sidebar.classList.toggle('open'));
    document.addEventListener('click', (e) => {
      if (window.innerWidth <= 1024 && sidebar.classList.contains('open')) {
        if (!sidebar.contains(e.target) && e.target !== menuBtn) {
          sidebar.classList.remove('open');
        }
      }
    });
  }

  // 5. Lightbox Escape support + auto "<> Code .py" triggers on BI/ML charts
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const lb = document.getElementById('biLightbox');
      if (lb) lb.style.display = 'none';
      if (sidebar) sidebar.classList.remove('open');
    }
  });

  document.querySelectorAll('.card-panel').forEach((card) => {
    const img = card.querySelector('img.bi-chart-img');
    const badge = card.querySelector('.bi-badge');
    if (img && badge && badge.parentElement && typeof window.openBiZoom === 'function') {
      const pyBtn = document.createElement('button');
      pyBtn.type = 'button';
      pyBtn.className = 'bi-py-btn';
      pyBtn.textContent = '<> Code .py';
      pyBtn.title = 'Afficher le code Python exécuté pour ce graphique';
      pyBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        window.openBiZoom(img.src);
      });
      badge.parentElement.appendChild(pyBtn);
    }
  });

  const mlCanvasIds = ['mlLiveAxes', 'mlLiveStress', 'mlLiveRiskModels', 'mlLiveClientClusters', 'mlLiveDocTypes', 'mlLiveTopCust', 'nbSupBench', 'nbOverfit', 'nbElbow', 'nbPCA'];
  mlCanvasIds.forEach((cid) => {
    const cv = document.getElementById(cid);
    if (cv && typeof window.openBiCanvasCode === 'function') {
      cv.style.cursor = 'pointer';
      cv.title = 'Cliquez pour voir le code Python (.py) exécuté pour ce graphique ML';
      cv.addEventListener('click', () => window.openBiCanvasCode(cv, cid));
    }
  });
})();
