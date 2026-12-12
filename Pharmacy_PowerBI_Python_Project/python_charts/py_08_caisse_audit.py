# Flux Actifs par Caisse & Canal
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_caisse_io.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

c = dataset.head(6).copy()
x = np.arange(len(c))
fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=130)
ax.bar(x - 0.18, c['inflows'] / 1000, width=0.35, color='#059669', label='Entrées (+)')
ax.bar(x + 0.18, c['outflows'] / 1000, width=0.35, color='#E11D48', label='Sorties (-)')
ax.set_xticks(x); ax.set_xticklabels(c['caisse'], rotation=20)
ax.set_title("Trésorerie Active par Caisse (Python)", fontsize=11, fontweight='bold')
ax.set_ylabel("Montant (K)"); ax.legend(frameon=False); ax.grid(axis='y', linestyle='--', alpha=0.35)
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_08_caisse_audit.png', dpi=130, bbox_inches='tight')
plt.close('all')
