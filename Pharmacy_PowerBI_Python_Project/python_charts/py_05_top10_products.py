# Top 10 Produits Parapharmacie (CA TTC)
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_products_families.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

prods = dataset[dataset['kind'] == 'Product'].sort_values('rev', ascending=False).head(10).iloc[::-1]
fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=130)
ax.barh(prods['name'].str.slice(0, 26), prods['rev'] / 1000, color='#059669', height=0.65)
ax.set_title("Top 10 Produits par Chiffre d'Affaires (Python)", fontsize=11, fontweight='bold')
ax.set_xlabel("CA TTC (K)")
ax.grid(axis='x', linestyle='--', alpha=0.35)
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_05_top10_products.png', dpi=130, bbox_inches='tight')
plt.close('all')
