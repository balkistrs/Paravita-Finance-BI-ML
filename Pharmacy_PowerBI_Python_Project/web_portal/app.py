"""
Portail web autonome Flask pour le projet Pharmacy_PowerBI_Python_Project.
Affiche les 12 graphiques générés par Python (matplotlib) + leur script exact
Power BI Desktop (`pythonVisual`), avec possibilité de modifier/tester le `.py`.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import time

from flask import Flask, jsonify, render_template_string, request, send_from_directory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from python_charts.catalog import CHARTS_SPECS

PY_DIR = ROOT / 'python_charts'
RENDERED_DIR = ROOT / 'data' / 'rendered'
PBIP_PATH = ROOT / 'powerbi_python' / 'Pharmacy_Python_BI.pbip'

app = Flask(__name__)

HTML_TPL = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Pharmacy Power BI Python Project — Charts Python &amp; PBI Desktop</title>
  <style>
    body { margin:0; font-family:'Segoe UI',Inter,sans-serif; background:#0F172A; color:#F8FAFC; }
    .wrap { max-width:1420px; margin:0 auto; padding:1.25rem; }
    .hdr { background:#1E293B; border:1px solid #334155; border-radius:14px; padding:1rem 1.25rem; margin-bottom:1.25rem; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.75rem; }
    .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(580px,1fr)); gap:1rem; }
    .card { background:#1E293B; border:1px solid #334155; border-radius:14px; padding:1rem; }
    .card img { width:100%; border-radius:10px; background:#FFF; cursor:pointer; }
    textarea { width:100%; height:220px; background:#0B1120; color:#A7F3D0; border:1px solid #334155; border-radius:10px; padding:0.75rem; font-family:Consolas,monospace; font-size:0.78rem; box-sizing:border-box; margin-top:0.65rem; }
    .btn { background:#059669; color:#FFF; border:none; border-radius:8px; padding:0.45rem 0.85rem; font-weight:700; cursor:pointer; }
    .tag { background:#064E3B; color:#6EE7B7; padding:0.2rem 0.6rem; border-radius:999px; font-size:0.75rem; font-weight:700; }
  </style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <div>
      <h1 style="margin:0;font-size:1.2rem;">Pharmacy_PowerBI_Python_Project — Visuels 100 % Python (Matplotlib + Power BI <code>pythonVisual</code>)</h1>
      <div style="font-size:0.82rem;color:#94A3B8;margin-top:0.25rem;">Projet Power BI Desktop : <code>{{ pbip_path }}</code></div>
    </div>
    <span class="tag">{{ charts|length }} Graphiques Python Actifs</span>
  </div>
  <div class="grid">
    {% for c in charts %}
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.5rem;">
        <strong>{{ c.title }}</strong>
        <span class="tag">{{ c.page }} · {{ c.table }}</span>
      </div>
      <img id="img_{{ c.id }}" src="/rendered/{{ c.id }}.png?t={{ ts }}" alt="{{ c.title }}" />
      <details style="margin-top:0.65rem;">
        <summary style="cursor:pointer;font-weight:700;color:#38BDF8;">&lt;&gt; Modifier / Tester le Code Python (<code>{{ c.id }}.py</code>)</summary>
        <textarea id="code_{{ c.id }}">{{ c.file_code }}</textarea>
        <div style="display:flex;gap:0.5rem;align-items:center;margin-top:0.45rem;">
          <button class="btn" onclick="runPyChart('{{ c.id }}')">▶ Sauvegarder &amp; Exécuter .py</button>
          <span id="msg_{{ c.id }}" style="font-size:0.78rem;color:#6EE7B7;"></span>
        </div>
      </details>
    </div>
    {% endfor %}
  </div>
</div>
<script>
async function runPyChart(cid) {
  const msg = document.getElementById('msg_' + cid);
  msg.textContent = 'Exécution Python...';
  const code = document.getElementById('code_' + cid).value;
  const r = await fetch('/api/run/' + cid, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({code}) });
  const d = await r.json();
  if (d.ok) {
    document.getElementById('img_' + cid).src = '/rendered/' + cid + '.png?t=' + Date.now();
    msg.textContent = '✓ Graphique mis à jour !';
  } else {
    msg.textContent = 'Erreur : ' + d.error;
  }
}
</script>
</body>
</html>"""


@app.route('/')
def index():
    enriched = []
    for spec in CHARTS_SPECS:
        py_file = PY_DIR / f"{spec['id']}.py"
        enriched.append({
            **spec,
            'file_code': py_file.read_text(encoding='utf-8') if py_file.exists() else spec['code'],
        })
    return render_template_string(HTML_TPL, charts=enriched, pbip_path=str(PBIP_PATH), ts=int(time.time()))


@app.route('/rendered/<path:filename>')
def rendered_img(filename):
    return send_from_directory(str(RENDERED_DIR), filename)


@app.route('/api/run/<chart_id>', methods=['POST'])
def run_chart(chart_id: str):
    valid_ids = {c['id'] for c in CHARTS_SPECS}
    if chart_id not in valid_ids:
        return jsonify({'ok': False, 'error': 'chart_id inconnu'}), 404
    payload = request.get_json(silent=True) or {}
    new_code = payload.get('code', '')
    if not new_code.strip():
        return jsonify({'ok': False, 'error': 'Code vide'}), 400
    py_file = PY_DIR / f'{chart_id}.py'
    py_file.write_text(new_code, encoding='utf-8')
    res = subprocess.run([sys.executable, str(py_file)], capture_output=True, text=True, timeout=20)
    if res.returncode != 0:
        return jsonify({'ok': False, 'error': res.stderr[-400:]}), 400
    return jsonify({'ok': True})


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8070, debug=False)
