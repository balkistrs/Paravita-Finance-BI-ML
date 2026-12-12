"""
Registre dynamique extrayant le vrai code source Python (.py) et DAX (.tmdl)
derrière chaque graphique BI (Live SVG et captures Power BI p01–p09).
"""
from __future__ import annotations

import inspect
from pathlib import Path
import re

from django.conf import settings


def _slice_lines(path: Path, start: int, end: int) -> str:
    lines = path.read_text(encoding='utf-8').splitlines()
    sub = lines[max(0, start - 1): min(len(lines), end)]
    return '\n'.join(f"{idx}: {txt}" for idx, txt in enumerate(sub, start=max(1, start)))


def _extract_dax(measures_names: list[str]) -> str:
    tmdl_path = (
        settings.BASE_DIR.parent / 'powerbi' / 'Pharmacy_Financial_BI.SemanticModel'
        / 'definition' / 'tables' / '_Measures.tmdl'
    )
    if not tmdl_path.exists():
        return "// Fichier _Measures.tmdl introuvable"
    text = tmdl_path.read_text(encoding='utf-8')
    blocks = []
    for name in measures_names:
        m = re.search(
            rf"(^\tmeasure '{re.escape(name)}'.*?)(?=\n\tmeasure |\Z)",
            text,
            flags=re.MULTILINE | re.DOTALL,
        )
        if m:
            blocks.append(m.group(1).strip())
    return "\n\n".join(blocks) if blocks else f"// Mesures : {', '.join(measures_names)}"


def get_chart_python_bundle(chart_id: str) -> dict:
    from . import ml_risk, models as fin_models, powerbi_renderer, views as fin_views

    clean_id = (chart_id or '').split('.')[0].strip()
    views_path = Path(fin_views.__file__)
    rend_path = Path(powerbi_renderer.__file__)

    # Cartographie des fonctions Python réelles par identifiant de graphe
    specs = {
        'p01_rev_vs_pay': {
            'title': 'CA Mensuel vs Encaissements Clients',
            'desc': 'Agrège chaque mois les factures TTC (`Order`) et paiements reçus (`PaymentRecord`) puis trace les deux courbes Power BI Live.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_dual_line,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Total Collected Payments'],
        },
        'p01_cash_io': {
            'title': 'Flux Mensuels de Trésorerie (Entrées vs Sorties)',
            'desc': 'Calcule les encaissements et décaissements mensuels actifs (`est_supprime=False`) et trace les barres groupées.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_grouped_bars,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Treasury Cash Inflows', 'Treasury Cash Outflows'],
        },
        'p01_top8_prods': {
            'title': 'Top 8 Produits (CA TTC)',
            'desc': 'Classe les 8 références les plus rentables par `total_sold_ttc` en direct depuis la table Produit.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_hbar,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Top 10 Product Revenue'],
        },
        'p01_france_map': {
            'title': 'Carte Géographique Clients France',
            'desc': 'Agrège les clients identifiés par ville (`latitude`, `longitude`, `historical_revenue_ttc`) et projette la carte de France.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_france_map,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Active Customers'],
        },
        'p01_families_donut': {
            'title': 'Familles de Parapharmacie (Donut)',
            'desc': 'Calcule la part de CA par famille (`ProductFamily`) et dessine les arcs SVG du Donut avec pourcentages.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_donut,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Family Revenue Share %'],
        },
        'p05_waterfall': {
            'title': 'Pont de Trésorerie Mensuel (Waterfall)',
            'desc': 'Calcule le flux net mensuel (`inflows - outflows`) et le solde cumulé en cascade jusqu’au cumul final.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_waterfall,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Net Cash Flow', 'Cumulative Cash Flow'],
        },
        'p05_collection_combo': {
            'title': 'CA vs Paiements & Taux de Recouvrement (%)',
            'desc': 'Croise le CA TTC mensuel et le ratio `collected_payments / revenue_ttc * 100` en double axe Y.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_collection_combo,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Collection Rate %'],
        },
        'p04_caisse_io': {
            'title': 'Flux Actifs par Caisse & Canal',
            'desc': 'Ventile les mouvements actifs (`TreasuryMovement`) par `caisse_name` (Entrées vs Sorties).',
            'data_fn': fin_views.treasury_audit,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_grouped_bars,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Treasury Cash Inflows', 'Treasury Cash Outflows'],
        },
        'p04_cash_trend': {
            'title': 'Position de Trésorerie Cumulée',
            'desc': 'Suit l’aire cumulée du solde net de trésorerie mois par mois (`cum_cash`).',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_area_line,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Cumulative Cash Flow', 'Net Cash Flow'],
        },
        'p04_audit_rules': {
            'title': "Règles d'Audit & Anomalies Trésorerie",
            'desc': 'Applique `compute_audit_flag()` (Annulé/Supprimé, >= 5 000, < 1) puis trace le décompte par règle.',
            'data_fn': fin_models.TreasuryMovement.compute_audit_flag,
            'data_file': 'finance/models.py',
            'render_fn': powerbi_renderer.render_bi_svg,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Flagged Treasury Movements', 'Deleted Or Cancelled Movements'],
        },
        'p02_top10_rev': {
            'title': 'Top 10 Produits (CA TTC)',
            'desc': 'Extrait les 10 meilleurs produits par chiffre d’affaires et génère les barres horizontales.',
            'data_fn': fin_views.margins_control,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_hbar,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Top 10 Product Revenue', 'Gross Margin Catalog %'],
        },
        'p02_families_bar': {
            'title': 'Toutes Familles Actives',
            'desc': 'Agrège le chiffre d’affaires live par famille de produits (`ProductFamily.objects.annotate`).',
            'data_fn': fin_views.margins_control,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_hbar,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Catalog Revenue Coverage %'],
        },
        'p02_pareto': {
            'title': 'Courbe de Pareto (% Cumulé)',
            'desc': 'Calcule la somme cumulée `cum_pct` des familles pour vérifier la concentration 80/20.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_pareto,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Family Cumulative Share %'],
        },
        'p03_france_map': {
            'title': 'Carte France Clients',
            'desc': 'Projette les coordonnées GPS des clients identifiés (`CITY_COORDS`) et classe les métropoles.',
            'data_fn': fin_views.customer_geography,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_france_map,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Active Customers'],
        },
        'p03_top10_cust': {
            'title': 'Top 10 Clients Achetants',
            'desc': 'Classe les 10 premiers comptes clients par `historical_revenue_ttc` pour surveiller la dépendance client.',
            'data_fn': fin_views.customer_geography,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_hbar,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Customer Current Balance'],
        },
        'p03_city_bar': {
            'title': 'CA par Ville Française',
            'desc': 'Classe les villes françaises selon leur contribution totale TTC.',
            'data_fn': fin_views.customer_geography,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_hbar,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Total Sales'],
        },
        # Pages complètes Power BI Desktop (Galerie /finance/powerbi/)
        'p01_full': {
            'title': 'Power BI Page 01 — Executive Overview',
            'desc': 'Vue exécutive Python & Power BI : CA TTC, Paiements, Trésorerie nette, Top 8 Produits, Carte France et Familles.',
            'data_fn': fin_views.cockpit,
            'data_file': 'finance/views.py',
            'render_fn': fin_views.powerbi_gallery,
            'render_file': 'finance/views.py',
            'dax': ['Total Revenue', 'Total Collected Payments', 'Net Cash Flow'],
        },
        'p02_full': {
            'title': 'Power BI Page 02 — Product & Sales Analytics',
            'desc': 'Analyse Python & Power BI des Top 10 produits, marges catalogue et loi de Pareto.',
            'data_fn': fin_views.margins_control,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_pareto,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Gross Margin Catalog', 'Gross Margin Catalog %'],
        },
        'p03_full': {
            'title': 'Power BI Page 03 — Customer & Geo Intelligence',
            'desc': 'Analyse géographique France, segments clients et solde débiteur.',
            'data_fn': fin_views.customer_geography,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_france_map,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Customer Current Balance'],
        },
        'p04_full': {
            'title': 'Power BI Page 04 — Treasury & Cash Audit',
            'desc': 'Audit Python & Power BI des caisses, mouvements supprimés et montants élevés.',
            'data_fn': fin_views.treasury_audit,
            'data_file': 'finance/views.py',
            'render_fn': fin_models.TreasuryMovement.compute_audit_flag,
            'render_file': 'finance/models.py',
            'dax': ['Treasury Cash Inflows', 'Treasury Cash Outflows', 'Flagged Treasury Movements'],
        },
        'p05_full': {
            'title': 'Power BI Page 05 — Financial Diagnostics',
            'desc': 'Waterfall de trésorerie mensuel, taux de recouvrement et scorecard.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_waterfall,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Net Cash Flow', 'Collection Rate %'],
        },
        'p06_full': {
            'title': 'Power BI Page 06 — Transaction Explorer',
            'desc': 'Explorateur des factures extrêmes (`Top 10 / Bottom 10 Document Revenue`) et drill-through.',
            'data_fn': fin_views.api_summary,
            'data_file': 'finance/views.py',
            'render_fn': ml_risk.build_invoice_failure_audit,
            'render_file': 'finance/ml_risk.py',
            'dax': ['Top 10 Document Revenue', 'Bottom 10 Document Revenue'],
        },
        # Graphes ML Dynamiques & Notebook (/finance/ml-bi/)
        'mlLiveAxes': {
            'title': '4 Piliers du Score de Faille Financière (Live ML)',
            'desc': 'Calcule les 4 axes de vulnérabilité sur 25 points (Pareto, Recouvrement, Marge, Anomalies Trésorerie) en temps réel.',
            'data_fn': ml_risk._compute_composite_score,
            'data_file': 'finance/ml_risk.py',
            'render_fn': fin_views.ml_bi_presentation,
            'render_file': 'finance/views.py',
            'dax': ['ML Failure Metric1', 'Total Revenue'],
        },
        'mlLiveStress': {
            'title': 'Stress-Test Marge & Rupture Remise (0% → -30%)',
            'desc': 'Simule l impact de remises progressives sur la marge nette HT du catalogue et compte les SKUs déficitaires.',
            'data_fn': ml_risk._compute_margin_stress_test,
            'data_file': 'finance/ml_risk.py',
            'render_fn': fin_views._build_ml_failure_tmdl,
            'render_file': 'finance/views.py',
            'dax': ['Gross Margin Catalog %', 'Catalog Revenue Coverage %'],
        },
        'mlLiveRiskModels': {
            'title': 'Prédiction Risque Trésorerie : Random Forest · LogReg · Gradient Boosting · Isolation Forest',
            'desc': 'Entraîne les pipelines scikit-learn sur TreasuryMovement sans fuite de données (ROC-AUC, F1, Recall) + Isolation Forest.',
            'data_fn': ml_risk._train_treasury_suite,
            'data_file': 'finance/ml_risk.py',
            'render_fn': ml_risk.predict_treasury_risk,
            'render_file': 'finance/ml_risk.py',
            'dax': ['Flagged Treasury Movements', 'Deleted Or Cancelled Movements'],
        },
        'mlLiveClientClusters': {
            'title': 'Clustering K-Means Clients (Live ORM)',
            'desc': 'Segmente dynamiquement tous les comptes clients en clusters homogènes (Pareto, Crédit ouvert, Comptoir).',
            'data_fn': ml_risk._compute_client_and_liquidity_risk,
            'data_file': 'finance/ml_risk.py',
            'render_fn': fin_views._render_ml_powerbi_csv,
            'render_file': 'finance/views.py',
            'dax': ['Active Customers', 'Collection Rate %'],
        },
        'mlLiveDocTypes': {
            'title': 'Répartition des Factures par Type (Live)',
            'desc': 'Agrège le volume TTC et le nombre de documents FactureClient vs VenteComptoir.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': fin_views.api_bi_charts,
            'render_file': 'finance/views.py',
            'dax': ['Total Sales', 'Total Revenue'],
        },
        'mlLiveTopCust': {
            'title': 'Top Clients Actifs (CA TTC Live)',
            'desc': 'Classe les comptes clients par chiffre d affaires cumulé et met à jour le poids comptoir.',
            'data_fn': fin_views._compute_financial_kpis,
            'data_file': 'finance/views.py',
            'render_fn': powerbi_renderer._render_hbar,
            'render_file': 'finance/powerbi_renderer.py',
            'dax': ['Total Revenue', 'Customer Current Balance'],
        },
        'nbSupBench': {
            'title': 'Benchmark 6 Modèles ML : XGBoost · Random Forest · CART · KNN · SVM · Naive Bayes',
            'desc': 'Compare F1 Train, Validation Croisée (5 plis) et Test Équilibré (248 documents) du notebook Kaggle exporté.',
            'data_fn': fin_views.ml_bi_presentation,
            'data_file': 'finance/views.py',
            'render_fn': fin_views._render_ml_powerbi_csv,
            'render_file': 'finance/views.py',
            'dax': ['ML F1 Train', 'ML F1 CV', 'ML F1 Test'],
        },
        'nbOverfit': {
            'title': 'Analyse du Surapprentissage (Écart Train − Test)',
            'desc': 'Mesure la généralisation réelle de chaque modèle ML pour prouver l absence de fuite de données.',
            'data_fn': fin_views.ml_bi_presentation,
            'data_file': 'finance/views.py',
            'render_fn': fin_views._build_ml_failure_tmdl,
            'render_file': 'finance/views.py',
            'dax': ['ML F1 Train', 'ML F1 Test'],
        },
        'nbElbow': {
            'title': 'Courbe du Coude K-Means (k = 2 → 20)',
            'desc': 'Détermine le nombre optimal de clusters (k=5) via la chute d inertie intra-classe.',
            'data_fn': ml_risk._compute_client_and_liquidity_risk,
            'data_file': 'finance/ml_risk.py',
            'render_fn': fin_views._render_ml_powerbi_csv,
            'render_file': 'finance/views.py',
            'dax': ['Active Customers'],
        },
        'nbPCA': {
            'title': 'Scree Plot ACP (Critère de Kaiser > 1)',
            'desc': 'Retient les 3 premières composantes principales expliquant 56,72 % de la variance totale.',
            'data_fn': fin_views.ml_bi_presentation,
            'data_file': 'finance/views.py',
            'render_fn': fin_views._render_ml_powerbi_csv,
            'render_file': 'finance/views.py',
            'dax': ['ML Failure Metric1'],
        },
        'p07_full': {
            'title': 'Power BI Page 07 — Benchmark XGBoost & Modèles ML',
            'desc': 'Page Power BI dédiée au benchmark F1 et au surapprentissage exportée depuis Django.',
            'data_fn': fin_views.export_ml_powerbi,
            'data_file': 'finance/views.py',
            'render_fn': fin_views._render_ml_powerbi_csv,
            'render_file': 'finance/views.py',
            'dax': ['ML F1 Train', 'ML F1 CV', 'ML F1 Test'],
        },
        'p08_full': {
            'title': 'Power BI Page 08 — Clustering K-Means, ACP & Apriori',
            'desc': 'Page Power BI dédiée aux clusters K-Means et axes ACP.',
            'data_fn': ml_risk._compute_client_and_liquidity_risk,
            'data_file': 'finance/ml_risk.py',
            'render_fn': fin_views._render_ml_powerbi_csv,
            'render_file': 'finance/views.py',
            'dax': ['Active Customers'],
        },
        'p09_full': {
            'title': 'Power BI Page 09 — Étude Financière des Failles Parapharmacie',
            'desc': 'Page Power BI synchronisée avec `ML_Failure_Study.tmdl` (4 axes + stress test + anomalies Isolation Forest).',
            'data_fn': fin_views._build_ml_failure_tmdl,
            'data_file': 'finance/views.py',
            'render_fn': ml_risk._compute_composite_score,
            'render_file': 'finance/ml_risk.py',
            'dax': ['Failure Metric1'],
        },
    }

    spec = specs.get(clean_id)
    if not spec:
        return {
            'chart_id': clean_id,
            'title': f'Visuel BI : {clean_id}',
            'desc': 'Code source Python du pipeline BI PharmaFlow.',
            'data_file': 'finance/views.py',
            'data_code': inspect.getsource(fin_views.bi_chart_svg),
            'render_file': 'finance/powerbi_renderer.py',
            'render_code': _slice_lines(rend_path, 1, 60),
            'dax_code': _extract_dax(['Total Revenue', 'Net Cash Flow']),
        }

    data_src = inspect.getsource(spec['data_fn'])
    # Limiter la longueur si _compute_financial_kpis (garder ~95 lignes max lisibles)
    data_lines = data_src.splitlines()
    if len(data_lines) > 95:
        data_src = '\n'.join(data_lines[:95]) + '\n# ... (voir finance/views.py pour la suite)'

    render_src = inspect.getsource(spec['render_fn'])
    return {
        'chart_id': clean_id,
        'title': spec['title'],
        'desc': spec['desc'],
        'data_file': f"{spec['data_file']} → {spec['data_fn'].__name__}()",
        'data_code': data_src,
        'render_file': f"{spec['render_file']} → {spec['render_fn'].__name__}()",
        'render_code': render_src,
        'dax_code': _extract_dax(spec['dax']),
    }
