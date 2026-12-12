"""Tests du nouveau projet Pharmacy_PowerBI_Python_Project (PBIP pythonVisual + Matplotlib)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from python_charts.catalog import CHARTS_SPECS


class PythonPowerBIProjectTests(unittest.TestCase):
    def test_all_12_pbip_visuals_are_real_python_visuals_and_valid_tmdl(self):
        rep = ROOT / 'powerbi_python' / 'Pharmacy_Python_BI.Report' / 'definition'
        sm = ROOT / 'powerbi_python' / 'Pharmacy_Python_BI.SemanticModel' / 'definition'

        py_vis_count = 0
        for vf in (rep / 'pages').rglob('visual.json'):
            d = json.loads(vf.read_text(encoding='utf-8-sig'))
            if d['visual']['visualType'] == 'pythonVisual':
                py_vis_count += 1
                script_props = d['visual']['objects']['script'][0]['properties']
                self.assertIn('matplotlib', script_props['source']['expr']['Literal']['Value'])
                self.assertEqual(script_props['provider']['expr']['Literal']['Value'], "'Python'")
        self.assertEqual(py_vis_count, len(CHARTS_SPECS))

        # Vérifier 0 erreur d'indentation TMDL
        for tf in (sm / 'tables').glob('*.tmdl'):
            for line in tf.read_text(encoding='utf-8').splitlines():
                self.assertFalse(line.startswith(' '), f"TMDL leading space dans {tf.name}")

    def test_standalone_py_charts_execute_and_produce_png(self):
        py_script = ROOT / 'python_charts' / 'py_01_rev_vs_pay.py'
        res = subprocess.run([sys.executable, str(py_script)], capture_output=True, text=True, timeout=20)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((ROOT / 'data' / 'rendered' / 'py_01_rev_vs_pay.png').exists())

    def test_web_portal_endpoints(self):
        from web_portal.app import app
        client = app.test_client()
        r = client.get('/')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'py_01_rev_vs_pay', r.data)


if __name__ == '__main__':
    unittest.main(verbosity=2)
