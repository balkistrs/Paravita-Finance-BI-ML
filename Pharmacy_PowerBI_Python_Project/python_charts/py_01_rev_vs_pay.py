# CA Mensuel TTC vs Paiements Encaissés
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
ax.plot(df['month'], df['revenue_ttc'] / 1000, marker='o', linewidth=2.5, color='#059669', label='CA TTC (K)')
ax.plot(df['month'], df['payments'] / 1000, marker='s', linewidth=2.3, color='#2563EB', label='Paiements (K)')
ax.fill_between(df['month'], df['payments'] / 1000, df['revenue_ttc'] / 1000, alpha=0.10, color='#059669')
ax.set_title("CA Mensuel vs Encaissements Clients (Python)", fontsize=11, fontweight='bold', color='#0F172A')
ax.set_ylabel("Montant (K)")
ax.tick_params(axis='x', rotation=25)
ax.grid(axis='y', linestyle='--', alpha=0.35)
ax.legend(frameon=False)
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_01_rev_vs_pay.png', dpi=130, bbox_inches='tight')
plt.close('all')
