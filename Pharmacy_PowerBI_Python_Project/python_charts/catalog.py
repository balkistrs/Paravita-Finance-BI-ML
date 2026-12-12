"""
Catalogue complet des 12 scripts Python exécutés à la fois :
1) Comme visuels Python natifs (`visualType: "pythonVisual"`) dans Power BI Desktop
2) Comme graphiques matplotlib/seaborn exécutés en direct sur le portail web Python BI.
"""
from __future__ import annotations

from pathlib import Path

CHARTS_SPECS = [
    {
        'id': 'py_01_rev_vs_pay',
        'page': 'p01',
        'table': 'BI_Monthly',
        'columns': ['month', 'revenue_ttc', 'payments'],
        'title': 'CA Mensuel TTC vs Paiements Encaissés',
        'csv': 'bi_monthly.csv',
        'pos': {'x': 212, 'y': 72, 'width': 670, 'height': 390},
        'code': """import matplotlib.pyplot as plt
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
plt.show()""",
    },
    {
        'id': 'py_02_waterfall',
        'page': 'p01',
        'table': 'BI_Monthly',
        'columns': ['month', 'net_cash', 'cum_cash'],
        'title': 'Pont de Trésorerie Mensuel (Waterfall)',
        'csv': 'bi_monthly.csv',
        'pos': {'x': 898, 'y': 72, 'width': 686, 'height': 390},
        'code': """import matplotlib.pyplot as plt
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
plt.show()""",
    },
    {
        'id': 'py_03_families_donut',
        'page': 'p01',
        'table': 'BI_Products_Families',
        'columns': ['kind', 'name', 'rev'],
        'title': 'Répartition CA par Famille (Donut)',
        'csv': 'bi_products_families.csv',
        'pos': {'x': 212, 'y': 478, 'width': 670, 'height': 404},
        'code': """import matplotlib.pyplot as plt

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
plt.show()""",
    },
    {
        'id': 'py_04_collection_combo',
        'page': 'p01',
        'table': 'BI_Monthly',
        'columns': ['month', 'revenue_ttc', 'collection_rate'],
        'title': 'CA TTC vs Taux de Recouvrement (%)',
        'csv': 'bi_monthly.csv',
        'pos': {'x': 898, 'y': 478, 'width': 686, 'height': 404},
        'code': """import matplotlib.pyplot as plt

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
plt.show()""",
    },
    {
        'id': 'py_05_top10_products',
        'page': 'p02',
        'table': 'BI_Products_Families',
        'columns': ['kind', 'name', 'rev'],
        'title': 'Top 10 Produits Parapharmacie (CA TTC)',
        'csv': 'bi_products_families.csv',
        'pos': {'x': 212, 'y': 72, 'width': 670, 'height': 400},
        'code': """import matplotlib.pyplot as plt

prods = dataset[dataset['kind'] == 'Product'].sort_values('rev', ascending=False).head(10).iloc[::-1]
fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=130)
ax.barh(prods['name'].str.slice(0, 26), prods['rev'] / 1000, color='#059669', height=0.65)
ax.set_title("Top 10 Produits par Chiffre d'Affaires (Python)", fontsize=11, fontweight='bold')
ax.set_xlabel("CA TTC (K)")
ax.grid(axis='x', linestyle='--', alpha=0.35)
plt.tight_layout()
plt.show()""",
    },
    {
        'id': 'py_06_pareto',
        'page': 'p02',
        'table': 'BI_Products_Families',
        'columns': ['kind', 'name', 'rev', 'cum_pct'],
        'title': 'Courbe de Pareto 80/20 des Familles',
        'csv': 'bi_products_families.csv',
        'pos': {'x': 898, 'y': 72, 'width': 686, 'height': 400},
        'code': """import matplotlib.pyplot as plt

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
plt.show()""",
    },
    {
        'id': 'py_07_france_geo',
        'page': 'p02',
        'table': 'BI_Geography',
        'columns': ['ville', 'lon', 'lat', 'rev_ttc', 'clients'],
        'title': 'Carte Dispersion Clients France (Lat/Lon)',
        'csv': 'bi_geography.csv',
        'pos': {'x': 212, 'y': 488, 'width': 1372, 'height': 394},
        'code': """import matplotlib.pyplot as plt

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
plt.show()""",
    },
    {
        'id': 'py_08_caisse_audit',
        'page': 'p03',
        'table': 'BI_Caisse_IO',
        'columns': ['caisse', 'inflows', 'outflows'],
        'title': 'Flux Actifs par Caisse & Canal',
        'csv': 'bi_caisse_io.csv',
        'pos': {'x': 212, 'y': 72, 'width': 670, 'height': 400},
        'code': """import matplotlib.pyplot as plt
import numpy as np

c = dataset.head(6).copy()
x = np.arange(len(c))
fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=130)
ax.bar(x - 0.18, c['inflows'] / 1000, width=0.35, color='#059669', label='Entrées (+)')
ax.bar(x + 0.18, c['outflows'] / 1000, width=0.35, color='#E11D48', label='Sorties (-)')
ax.set_xticks(x); ax.set_xticklabels(c['caisse'], rotation=20)
ax.set_title("Trésorerie Active par Caisse (Python)", fontsize=11, fontweight='bold')
ax.set_ylabel("Montant (K)"); ax.legend(frameon=False); ax.grid(axis='y', linestyle='--', alpha=0.35)
plt.tight_layout()
plt.show()""",
    },
    {
        'id': 'py_09_audit_rules',
        'page': 'p03',
        'table': 'BI_Audit_Rules',
        'columns': ['rule', 'count'],
        'title': "Décompte des Anomalies par Règle d'Audit",
        'csv': 'bi_audit_rules.csv',
        'pos': {'x': 898, 'y': 72, 'width': 686, 'height': 400},
        'code': """import matplotlib.pyplot as plt

a = dataset.sort_values('count', ascending=True)
fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=130)
colors = ['#0891B2', '#D97706', '#E11D48']
ax.barh(a['rule'], a['count'], color=colors[:len(a)], height=0.55)
for i, v in enumerate(a['count']):
    ax.text(v + 1, i, str(int(v)), va='center', fontweight='bold')
ax.set_title("Alertes Déterministes de Trésorerie (Python)", fontsize=11, fontweight='bold')
ax.grid(axis='x', linestyle='--', alpha=0.35)
plt.tight_layout()
plt.show()""",
    },
    {
        'id': 'py_10_ml_xgboost',
        'page': 'p04',
        'table': 'ML_Supervised',
        'columns': ['source', 'name', 'f1_train', 'f1_cv', 'f1_test', 'gap'],
        'title': 'Benchmark XGBoost vs 6 Modèles & Surapprentissage',
        'csv': 'ml_supervised.csv',
        'pos': {'x': 212, 'y': 72, 'width': 1372, 'height': 395},
        'code': """import matplotlib.pyplot as plt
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
plt.show()""",
    },
    {
        'id': 'py_11_ml_kmeans_pca',
        'page': 'p04',
        'table': 'ML_Clustering_PCA',
        'columns': ['kind', 'label', 'x_val', 'y_val', 'extra'],
        'title': 'Coude K-Means (k=5) & Scree Plot ACP Kaiser',
        'csv': 'ml_clustering_pca.csv',
        'pos': {'x': 212, 'y': 482, 'width': 1372, 'height': 400},
        'code': """import matplotlib.pyplot as plt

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
plt.show()""",
    },
    {
        'id': 'py_12_ml_failure_stress',
        'page': 'p05',
        'table': 'ML_Failure_Study',
        'columns': ['section', 'label', 'm1', 'm2', 'm3'],
        'title': 'Étude Financière de Faille & Stress-Test Remise',
        'csv': 'ml_failure_study.csv',
        'pos': {'x': 212, 'y': 72, 'width': 1372, 'height': 808},
        'code': """import matplotlib.pyplot as plt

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
plt.show()""",
    },
]


def export_standalone_py_files(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered_dir = out_dir.parent / 'data' / 'rendered'
    for spec in CHARTS_SPECS:
        py_path = out_dir / f"{spec['id']}.py"
        out_png = rendered_dir / f"{spec['id']}.png"
        header = (
            f"# {spec['title']}\n"
            f"# Script compatible Power BI Desktop (pythonVisual) & execution Python directe\n"
            f"from pathlib import Path\n"
            f"import pandas as pd\n"
            f"if 'dataset' not in globals():\n"
            f"    dataset = pd.read_csv(Path(__file__).resolve().parent.parent / 'data' / '{spec['csv']}')\n\n"
        )
        body = spec['code'].replace(
            "import matplotlib.pyplot as plt\n",
            "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\n",
        ).replace(
            "plt.show()",
            f"plt.savefig(r'{out_png}', dpi=130, bbox_inches='tight')\nplt.close('all')",
        )
        py_path.write_text(header + body + "\n", encoding='utf-8')
