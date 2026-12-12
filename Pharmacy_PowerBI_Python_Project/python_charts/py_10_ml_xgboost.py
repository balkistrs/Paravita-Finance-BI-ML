# Benchmark XGBoost vs 6 Modèles & Surapprentissage
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'ml_supervised.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

nb = dataset[dataset['source'] == 'Notebook'].copy()
x = np.arange(len(nb))
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 3.8), dpi=130)
ax1.bar(x - 0.24, nb['f1_train'], width=0.24, color='#94A3B8', label='F1 Train')
ax1.bar(x, nb['f1_cv'], width=0.24, color='#2563EB', label='F1 CV (5-plis)')
ax1.bar(x + 0.24, nb['f1_test'], width=0.24, color='#059669', label='F1 Test')
ax1.set_xticks(x); ax1.set_xticklabels(nb['name'], rotation=20, fontsize=8.5)
ax1.set_title("Benchmark 6 Modèles ML : XGBoost Champion CV", fontsize=11, fontweight='bold')
ax1.legend(frameon=False); ax1.grid(axis='y', linestyle='--', alpha=0.3)

cols = ['#E11D48' if g > 0.15 else ('#D97706' if g > 0.08 else '#059669') for g in nb['gap']]
ax2.barh(nb['name'], nb['gap'], color=cols, height=0.55)
ax2.axvline(0, color='#475569')
ax2.set_title("Surapprentissage (Écart Train - Test)", fontsize=11, fontweight='bold')
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_10_ml_xgboost.png', dpi=130, bbox_inches='tight')
plt.close('all')
