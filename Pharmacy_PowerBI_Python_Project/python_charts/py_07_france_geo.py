# Carte Dispersion Clients France (Lat/Lon)
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_geography.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

g = dataset.copy()
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 3.8), dpi=130)
sizes = 80 + 700 * (g['rev_ttc'] / max(g['rev_ttc'].max(), 1))
ax1.scatter(g['lon'], g['lat'], s=sizes, c='#059669', alpha=0.55, edgecolors='#064E3B', linewidths=1.5)
for _, r in g.head(8).iterrows():
    ax1.annotate(r['ville'], (r['lon'], r['lat']), textcoords='offset points', xytext=(0, 7), ha='center', fontsize=8.5, fontweight='bold')
ax1.set_title("Carte France Clients GPS (Python Scatter)", fontsize=11, fontweight='bold')
ax1.set_xlabel("Longitude"); ax1.set_ylabel("Latitude")
ax1.grid(linestyle=':', alpha=0.4)
top_v = g.sort_values('rev_ttc', ascending=False).head(8).iloc[::-1]
ax2.barh(top_v['ville'], top_v['rev_ttc'] / 1000, color='#0891B2', height=0.6)
ax2.set_title("CA TTC par Métropole Française (K)", fontsize=11, fontweight='bold')
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_07_france_geo.png', dpi=130, bbox_inches='tight')
plt.close('all')
