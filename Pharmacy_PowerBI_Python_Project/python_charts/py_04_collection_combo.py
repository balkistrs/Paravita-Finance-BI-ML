# CA TTC vs Taux de Recouvrement (%)
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'bi_monthly.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

df = dataset.sort_values('month').copy()
fig, ax1 = plt.subplots(figsize=(7.0, 3.9), dpi=130)
ax1.bar(df['month'], df['revenue_ttc'] / 1000, color='#10B981', alpha=0.82, width=0.55, label='CA TTC (K)')
ax1.set_ylabel("CA TTC (K)", color='#047857')
ax1.tick_params(axis='x', rotation=25)
ax2 = ax1.twinx()
ax2.plot(df['month'], df['collection_rate'], color='#E11D48', marker='o', linewidth=2.4, label='Recouvrement (%)')
ax2.set_ylabel("Recouvrement (%)", color='#BE123C')
ax1.set_title("Discipline de Crédit : CA vs Recouvrement % (Python)", fontsize=11, fontweight='bold')
ax1.grid(axis='y', linestyle='--', alpha=0.3)
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_04_collection_combo.png', dpi=130, bbox_inches='tight')
plt.close('all')
