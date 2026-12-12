# Coude K-Means (k=5) & Scree Plot ACP Kaiser
# Script compatible Power BI Desktop (pythonVisual) & execution Python directe
from pathlib import Path
import pandas as pd
if 'dataset' not in globals():
    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / 'ml_clustering_pca.csv')

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

elb = dataset[dataset['kind'] == 'Elbow'].sort_values('x_val')
pca = dataset[dataset['kind'] == 'PCA'].sort_values('x_val')
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 3.8), dpi=130)
ax1.plot(elb['x_val'], elb['y_val'], marker='o', linewidth=2.5, color='#2563EB')
ax1.axvline(5, color='#D97706', linestyle='--', linewidth=1.6, label='Optimal k=5')
ax1.set_title("Méthode du Coude K-Means (Python)", fontsize=11, fontweight='bold')
ax1.set_xlabel("Nombre de clusters k"); ax1.set_ylabel("Inertie"); ax1.legend(frameon=False)

ax2.bar(pca['label'], pca['y_val'], color=['#059669' if v >= 1.0 else '#94A3B8' for v in pca['y_val']])
ax2.axhline(1.0, color='#E11D48', linestyle='--', linewidth=1.5, label='Critère Kaiser (=1.0)')
ax2.set_title("ACP Scree Plot : 3 Axes Retenus (Python)", fontsize=11, fontweight='bold')
ax2.legend(frameon=False)
plt.tight_layout()
plt.savefig(r'C:\Users\balki\.gemini\antigravity\scratch\Pharmacy_PowerBI_Python_Project\data\rendered\py_11_ml_kmeans_pca.png', dpi=130, bbox_inches='tight')
plt.close('all')
