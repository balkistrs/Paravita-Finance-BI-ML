# Répartition CA par Famille (Donut)
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_products_families.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

fams = dataset[dataset['kind'] == 'Family'].sort_values('rev', ascending=False).head(6)
fig, ax = plt.subplots(figsize=(6.8, 3.9), dpi=130)
colors = ['#059669', '#2563EB', '#0891B2', '#D97706', '#E11D48', '#7C3AED']
wedges, texts, autotexts = ax.pie(
    fams['rev'], labels=fams['name'].str.slice(0, 16), autopct='%1.1f%%',
    startangle=140, pctdistance=0.78, colors=colors[:len(fams)],
    wedgeprops={'width': 0.42, 'edgecolor': 'white', 'linewidth': 2}
)
ax.set_title("Part du CA par Famille Parapharmacie (Python)", fontsize=11, fontweight='bold', color='#0F172A')
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_03_families_donut.png', dpi=130, bbox_inches='tight')
plt.close('all')
