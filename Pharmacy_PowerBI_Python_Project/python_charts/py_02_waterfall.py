# Pont de Trésorerie Mensuel (Waterfall)
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_monthly.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

df = dataset.sort_values('month').copy()
fig, ax = plt.subplots(figsize=(7.2, 4.0), dpi=130)
running = 0.0
for idx, row in df.iterrows():
    val = float(row['net_cash'])
    bottom = running if val >= 0 else running + val
    color = '#059669' if val >= 0 else '#E11D48'
    ax.bar(row['month'], abs(val) / 1000, bottom=bottom / 1000, color=color, width=0.58)
    running += val
ax.bar('Cumul Net', running / 1000, color='#2563EB', width=0.58)
ax.axhline(0, color='#64748B', linewidth=1)
ax.set_title("Pont de Trésorerie (Waterfall Python)", fontsize=11, fontweight='bold', color='#0F172A')
ax.set_ylabel("Flux Net (K)")
ax.tick_params(axis='x', rotation=25)
ax.grid(axis='y', linestyle='--', alpha=0.35)
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_02_waterfall.png', dpi=130, bbox_inches='tight')
plt.close('all')
