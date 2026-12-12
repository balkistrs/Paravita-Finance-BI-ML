# Courbe de Pareto 80/20 des Familles
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_products_families.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

fams = dataset[dataset['kind'] == 'Family'].sort_values('rev', ascending=False).head(8)
fig, ax1 = plt.subplots(figsize=(7.0, 4.0), dpi=130)
ax1.bar(fams['name'].str.slice(0, 12), fams['rev'] / 1000, color='#2563EB', alpha=0.85)
ax1.tick_params(axis='x', rotation=25)
ax1.set_ylabel("CA (K)")
ax2 = ax1.twinx()
ax2.plot(fams['name'].str.slice(0, 12), fams['cum_pct'], color='#E11D48', marker='o', linewidth=2.3)
ax2.axhline(80, color='#D97706', linestyle='--', linewidth=1.4)
ax2.set_ylim(0, 108)
ax2.set_ylabel("Cumul %")
ax1.set_title("Analyse Pareto 80/20 des Familles (Python)", fontsize=11, fontweight='bold')
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_06_pareto.png', dpi=130, bbox_inches='tight')
plt.close('all')
