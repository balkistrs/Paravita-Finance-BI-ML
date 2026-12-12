# Décompte des Anomalies par Règle d'Audit
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_audit_rules.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

a = dataset.sort_values('count', ascending=True)
fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=130)
colors = ['#0891B2', '#D97706', '#E11D48']
ax.barh(a['rule'], a['count'], color=colors[:len(a)], height=0.55)
for i, v in enumerate(a['count']):
    ax.text(v + 1, i, str(int(v)), va='center', fontweight='bold')
ax.set_title("Alertes Déterministes de Trésorerie (Python)", fontsize=11, fontweight='bold')
ax.grid(axis='x', linestyle='--', alpha=0.35)
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_09_audit_rules.png', dpi=130, bbox_inches='tight')
plt.close('all')
