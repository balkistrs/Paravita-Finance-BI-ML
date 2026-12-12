"""
Extrait les données réelles de PharmaFlow (`dw_nadine` / SQLite ORM + Modèles ML)
et prépare des CSV propres (via `csv` standard) pour le projet Power BI Desktop 100 % Python.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path
import sys

NEW_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = NEW_ROOT / 'data'
LEGACY_DJANGO = NEW_ROOT.parent / 'Pharmacy_DW_BI_Solution' / 'django_ecommerce'


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in fieldnames})


def extract_all() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_path = LEGACY_DJANGO / 'db.sqlite3'
    if not db_path.exists():
        raise FileNotFoundError(f"Base introuvable : {db_path}")

    sys.path.insert(0, str(LEGACY_DJANGO))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pharma_portal.settings')
    import django
    django.setup()

    from finance.ml_risk import build_invoice_failure_audit, get_financial_risk_report
    from finance.views import (
        ELBOW_NB_DATA,
        PCA_NB_DATA,
        SUPERVISED_NB_BENCHMARKS,
        _compute_financial_kpis,
    )

    kpis = _compute_financial_kpis()
    risk_report, _ = get_financial_risk_report()
    inv_audit = build_invoice_failure_audit()

    # 1. Mensuel
    _write_csv(
        DATA_DIR / 'bi_monthly.csv',
        ['month', 'revenue_ttc', 'revenue_ht', 'payments', 'inflows', 'outflows', 'net_cash', 'cum_cash', 'collection_rate'],
        kpis['months'],
    )

    # 2. Produits & Familles
    pf_rows = [
        {'kind': 'Product', 'name': p['name'], 'rev': p['rev'], 'qty': p['qty'], 'color': '#059669', 'cum_pct': 0.0}
        for p in kpis['top_products']
    ] + [
        {'kind': 'Family', 'name': f['name'], 'rev': f['rev'], 'qty': 0.0, 'color': f.get('color') or '#2563EB', 'cum_pct': f.get('cum_pct', 0.0)}
        for f in kpis['families']
    ]
    _write_csv(DATA_DIR / 'bi_products_families.csv', ['kind', 'name', 'rev', 'qty', 'color', 'cum_pct'], pf_rows)

    # 3. Géographie & Top Clients
    _write_csv(DATA_DIR / 'bi_geography.csv', ['ville', 'region', 'lat', 'lon', 'clients', 'orders', 'rev_ttc'], kpis['geo_points'])
    _write_csv(DATA_DIR / 'bi_top_customers.csv', ['name', 'ville', 'rev', 'orders'], kpis['top_customers'])

    # 4. Caisses & Audit
    _write_csv(DATA_DIR / 'bi_caisse_io.csv', ['caisse', 'inflows', 'outflows'], kpis['caisse_io'])
    audit_rows = [
        {'rule': k, 'count': int(v)}
        for k, v in kpis['audit_counts'].items()
        if k != 'Normal' and int(v) > 0
    ] or [{'rule': 'Aucune anomalie', 'count': 0}]
    _write_csv(DATA_DIR / 'bi_audit_rules.csv', ['rule', 'count'], audit_rows)

    # 5. ML Supervisé
    sup_rows = [
        {'source': 'Notebook', 'name': m['name'], 'f1_train': m['f1_train'], 'f1_cv': m['f1_cv'], 'f1_test': m['f1_test'], 'gap': m['gap'], 'auc': round(m['acc_test'] / 100.0, 4)}
        for m in SUPERVISED_NB_BENCHMARKS
    ] + [
        {'source': 'Live_ORM', 'name': b['name'], 'f1_train': b['auc'], 'f1_cv': b['recall'], 'f1_test': b['f1'], 'gap': 0.0, 'auc': b['auc']}
        for b in risk_report['treasury']['benchmarks']
    ]
    _write_csv(DATA_DIR / 'ml_supervised.csv', ['source', 'name', 'f1_train', 'f1_cv', 'f1_test', 'gap', 'auc'], sup_rows)

    # 6. K-Means Coude, PCA & Clusters
    clust_rows = [
        {'kind': 'Elbow', 'label': f'k={k}', 'x_val': k, 'y_val': inr, 'extra': 0.0}
        for k, inr in ELBOW_NB_DATA
    ] + [
        {'kind': 'PCA', 'label': p['pc'], 'x_val': idx + 1, 'y_val': p['val'], 'extra': p['cum']}
        for idx, p in enumerate(PCA_NB_DATA)
    ] + [
        {'kind': 'KMeans_Client', 'label': c['profile'], 'x_val': c['count'], 'y_val': c['total_rev_ttc'], 'extra': c['open_balance']}
        for c in risk_report['client_liq']['clusters']
    ]
    _write_csv(DATA_DIR / 'ml_clustering_pca.csv', ['kind', 'label', 'x_val', 'y_val', 'extra'], clust_rows)

    # 7. Faille & Stress Test
    fail_rows = [
        {'section': 'Axes', 'label': ax['label'], 'm1': ax['score'], 'm2': ax['max'], 'm3': round(ax['score'] / max(1, ax['max']) * 100, 1)}
        for ax in risk_report['composite']['axes']
    ] + [
        {'section': 'Stress', 'label': f"-{st['discount_pct']}%", 'm1': st['sim_margin_ht'], 'm2': st['negative_skus'], 'm3': st['sim_margin_pct']}
        for st in risk_report['margin']['stress_levels']
    ] + [
        {'section': 'Audit', 'label': 'Marge Négative', 'm1': inv_audit['neg_margin_count'], 'm2': inv_audit['total_orders'], 'm3': 0.0},
        {'section': 'Audit', 'label': 'Isolation Forest', 'm1': risk_report['treasury']['iforest_total_flagged'], 'm2': risk_report['treasury']['iforest_hidden_normal'], 'm3': risk_report['treasury']['cancel_rate_pct']},
    ]
    _write_csv(DATA_DIR / 'ml_failure_study.csv', ['section', 'label', 'm1', 'm2', 'm3'], fail_rows)

    return {
        'months': len(kpis['months']),
        'products_families': len(pf_rows),
        'geo': len(kpis['geo_points']),
        'ml_supervised': len(sup_rows),
        'ml_clustering': len(clust_rows),
        'ml_failure': len(fail_rows),
    }


if __name__ == '__main__':
    print('Extraction terminée :', extract_all())
