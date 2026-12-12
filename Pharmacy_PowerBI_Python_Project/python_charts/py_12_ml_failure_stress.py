# Étude Financière de Faille & Stress-Test Remise
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'ml_failure_study.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

axes_df = dataset[dataset['section'] == 'Axes']
stress_df = dataset[dataset['section'] == 'Stress']
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.2), dpi=130)

ax1.barh(axes_df['label'], axes_df['m1'], color='#E11D48', height=0.55)
ax1.set_xlim(0, 26)
ax1.set_title("4 Piliers du Score de Faille (/25 pts)", fontsize=11, fontweight='bold')
ax1.grid(axis='x', linestyle='--', alpha=0.35)

colors = ['#059669' if v >= 0 else '#E11D48' for v in stress_df['m1']]
ax2.bar(stress_df['label'], stress_df['m1'] / 1000, color=colors, width=0.55)
ax2.axhline(0, color='#0F172A', linewidth=1.2)
ax2.set_title("Stress-Test Remise : Point de Rupture à -25%", fontsize=11, fontweight='bold')
ax2.set_ylabel("Marge Simulée HT (K)")
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_12_ml_failure_stress.png', dpi=130, bbox_inches='tight')
plt.close('all')
