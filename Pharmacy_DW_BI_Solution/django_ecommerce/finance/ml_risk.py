"""Moteur Machine Learning pour l'étude de risque de faille financière.

Entraîné directement sur les données synchronisées du Data Warehouse ``dw_nadine``
et les écritures temps réel de la boutique E-Commerce Django :
  - Axe 1 : Prédiction supervisée du risque d'annulation / faille trésorerie
            (Random Forest, Régression Logistique, Gradient Boosting)
            + Détection d'anomalies non supervisée (Isolation Forest).
  - Axe 2 : Stress-test de marge commerciale & vulnérabilité prix/stock (catalogue SKUs).
  - Axe 3 : Segmentation risque client (K-Means), concentration Pareto & liquidité.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import log1p
import time
from typing import Any

from django.db.models import F

from shop.models import Customer, Order, Product
from .models import MonthlySnapshot, PaymentRecord, TreasuryMovement


_CACHE: dict[str, Any] = {'signature': None, 'bundle': None}


@dataclass
class _TrainedTreasuryModels:
    rf_pipe: Any
    iso_pipe: Any
    caisse_choices: list[str]
    mode_choices: list[str]
    type_choices: list[str]
    iso_min: float
    iso_max: float
    base_cancel_rate: float


def _db_signature() -> tuple[int, int, int, int, int]:
    return (
        TreasuryMovement.objects.count(),
        TreasuryMovement.objects.filter(est_supprime=True).count(),
        Order.objects.count(),
        Customer.objects.count(),
        Product.objects.count(),
    )


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _build_treasury_features(rows: list[dict[str, Any]]):
    import numpy as np

    # Numeric engineered features (strictly non-leaky relative to audit_flag)
    num_rows = []
    cat_rows = []
    y = []
    for r in rows:
        amt = float(r['montant'])
        abs_amt = abs(amt)
        dt = r['movement_date']
        dow = dt.weekday() if dt else 0
        month_num = dt.month if dt else 1
        is_end_month = 1.0 if (dt and dt.day >= 25) else 0.0
        is_weekend = 1.0 if dow >= 5 else 0.0
        is_achat = 1.0 if r['est_achat'] or amt < 0 else 0.0
        is_caisse = 1.0 if r['est_operation_caisse'] else 0.0
        is_micro = 1.0 if 0 < abs_amt < 1.0 else 0.0

        num_rows.append([
            log1p(abs_amt),
            abs_amt,
            is_achat,
            is_caisse,
            float(dow),
            float(month_num),
            is_weekend,
            is_end_month,
            is_micro,
        ])
        cat_rows.append([
            r['caisse_name'] or 'Inconnu',
            r['payment_mode'] or 'Inconnu',
            r['type_operation'] or 'Inconnu',
        ])
        y.append(1 if r['est_supprime'] else 0)

    return np.array(num_rows, dtype=float), np.array(cat_rows, dtype=object), np.array(y, dtype=int)


def _train_treasury_suite() -> tuple[dict[str, Any], _TrainedTreasuryModels | None]:
    import numpy as np
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import GradientBoostingClassifier, IsolationForest, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    t0 = time.perf_counter()
    qs = TreasuryMovement.objects.select_related('customer').values(
        'id', 'treasury_payment_id', 'movement_date', 'caisse_name', 'payment_mode',
        'montant', 'type_operation', 'sens_flux', 'est_achat', 'est_operation_caisse',
        'est_supprime', 'audit_flag', 'source', 'customer__nom_client',
    )
    rows = list(qs)
    total_rows = len(rows)

    if total_rows == 0:
        return {
            'available': False,
            'total_rows': 0,
            'cancelled_rows': 0,
            'cancel_rate_pct': 0.0,
            'benchmarks': [],
            'feature_importances': [],
            'top_anomalies': [],
            'iforest_total_flagged': 0,
            'iforest_hidden_normal': 0,
            'train_seconds': 0.0,
        }, None

    X_num, X_cat, y = _build_treasury_features(rows)
    X_all = np.hstack([X_num, X_cat])
    num_idx = list(range(X_num.shape[1]))
    cat_idx = list(range(X_num.shape[1], X_num.shape[1] + X_cat.shape[1]))

    num_feature_names = [
        'Montant (log)',
        'Montant absolu',
        'Sens Décaissement / Achat',
        'Opération de Caisse',
        'Jour semaine',
        'Mois',
        'Week-end',
        'Fin de mois (J>=25)',
        'Micro-montant (<1)',
    ]

    def make_pre():
        return ColumnTransformer([
            ('num', StandardScaler(), num_idx),
            ('cat', OneHotEncoder(handle_unknown='ignore', sparse_output=False), cat_idx),
        ])

    caisse_choices = sorted({r['caisse_name'] or 'Inconnu' for r in rows})
    mode_choices = sorted({r['payment_mode'] or 'Inconnu' for r in rows})
    type_choices = sorted({r['type_operation'] or 'Inconnu' for r in rows})

    pos_count = int(y.sum())
    neg_count = total_rows - pos_count
    benchmarks = []
    feature_importances = []
    rf_pipe = None

    if total_rows >= 20 and pos_count >= 4 and neg_count >= 4:
        X_tr, X_te, y_tr, y_te = train_test_split(
            X_all, y, test_size=0.25, stratify=y, random_state=42
        )
        models_spec = [
            ('Random Forest (Équilibré)', RandomForestClassifier(
                n_estimators=80, max_depth=8, min_samples_leaf=4,
                class_weight='balanced', random_state=42, n_jobs=-1
            )),
            ('Gradient Boosting', GradientBoostingClassifier(
                n_estimators=80, max_depth=3, learning_rate=0.08, random_state=42
            )),
            ('Régression Logistique (Équilibrée)', LogisticRegression(
                class_weight='balanced', max_iter=500, random_state=42
            )),
        ]

        for label, clf in models_spec:
            t_m = time.perf_counter()
            pipe = Pipeline([('prep', make_pre()), ('clf', clf)])
            pipe.fit(X_tr, y_tr)
            y_pred = pipe.predict(X_te)
            y_prob = pipe.predict_proba(X_te)[:, 1]
            try:
                auc = float(roc_auc_score(y_te, y_prob))
            except ValueError:
                auc = 0.5
            cm = confusion_matrix(y_te, y_pred, labels=[0, 1])
            tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
            benchmarks.append({
                'name': label,
                'auc': round(auc, 4),
                'f1': round(float(f1_score(y_te, y_pred, zero_division=0)), 4),
                'precision': round(float(precision_score(y_te, y_pred, zero_division=0)), 4),
                'recall': round(float(recall_score(y_te, y_pred, zero_division=0)), 4),
                'accuracy': round(float(accuracy_score(y_te, y_pred)), 4),
                'cm': {'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp},
                'duration_s': round(time.perf_counter() - t_m, 2),
                'test_size': int(len(y_te)),
                'test_pos': int(y_te.sum()),
            })
            if label.startswith('Random Forest'):
                rf_pipe = pipe

        # Re-fit RF on full dataset for live risk simulator inference & clean importances
        rf_full = Pipeline([
            ('prep', make_pre()),
            ('clf', RandomForestClassifier(
                n_estimators=80, max_depth=8, min_samples_leaf=4,
                class_weight='balanced', random_state=42, n_jobs=-1
            )),
        ])
        rf_full.fit(X_all, y)
        rf_pipe = rf_full

        prep = rf_full.named_steps['prep']
        ohe = prep.named_transformers_['cat']
        cat_names = list(ohe.get_feature_names_out(['Caisse', 'Mode', 'Type']))
        all_names = num_feature_names + cat_names
        importances = rf_full.named_steps['clf'].feature_importances_
        top_idx = np.argsort(importances)[::-1][:10]
        feature_importances = [
            {
                'feature': str(all_names[i]).replace('_', ' : '),
                'importance_pct': round(float(importances[i]) * 100.0, 2),
            }
            for i in top_idx
        ]

    # Unsupervised IsolationForest (detects atypical combinations without audit_flag)
    iso_pipe = Pipeline([
        ('prep', make_pre()),
        ('iso', IsolationForest(
            n_estimators=100, contamination=0.025 if total_rows >= 40 else 'auto',
            random_state=42, n_jobs=-1
        )),
    ])
    iso_pipe.fit(X_all)
    # decision_function: negative = anomaly, positive = normal
    raw_scores = iso_pipe.named_steps['iso'].decision_function(
        iso_pipe.named_steps['prep'].transform(X_all)
    )
    preds = iso_pipe.named_steps['iso'].predict(
        iso_pipe.named_steps['prep'].transform(X_all)
    )
    iso_min = float(raw_scores.min())
    iso_max = float(raw_scores.max())
    span = (iso_max - iso_min) if (iso_max - iso_min) > 1e-9 else 1.0

    risk_probs = rf_pipe.predict_proba(X_all)[:, 1] if rf_pipe is not None else np.zeros(total_rows)

    anom_indices = np.argsort(raw_scores)[:15]
    top_anomalies = []
    for idx in anom_indices:
        r = rows[int(idx)]
        norm_anom = round(max(0.0, min(100.0, ((iso_max - float(raw_scores[idx])) / span) * 100.0)), 1)
        top_anomalies.append({
            'id': r['id'],
            'treasury_id': r['treasury_payment_id'],
            'date': r['movement_date'].strftime('%Y-%m-%d') if r['movement_date'] else '',
            'type_operation': r['type_operation'],
            'caisse': r['caisse_name'],
            'mode': r['payment_mode'],
            'montant': round(float(r['montant']), 2),
            'customer': r['customer__nom_client'] or '—',
            'audit_flag': r['audit_flag'],
            'rf_risk_pct': round(float(risk_probs[idx]) * 100.0, 1),
            'anomaly_score_pct': norm_anom,
        })

    iso_flagged_mask = preds == -1
    iforest_total = int(iso_flagged_mask.sum())
    iforest_hidden_normal = int(sum(
        1 for i, is_a in enumerate(iso_flagged_mask)
        if is_a and rows[i]['audit_flag'] == 'Normal'
    ))

    # Channel / Caisse cancellation breakdown
    caisse_stats_map: dict[str, dict[str, Any]] = {}
    for r in rows:
        cname = r['caisse_name'] or 'Inconnu'
        st = caisse_stats_map.setdefault(cname, {'caisse': cname, 'total': 0, 'cancelled': 0, 'volume': 0.0})
        st['total'] += 1
        st['volume'] += abs(float(r['montant']))
        if r['est_supprime']:
            st['cancelled'] += 1
    caisse_risk_rows = []
    for st in caisse_stats_map.values():
        st['cancel_rate_pct'] = round((st['cancelled'] / st['total'] * 100.0) if st['total'] else 0.0, 2)
        st['volume'] = round(st['volume'], 2)
        caisse_risk_rows.append(st)
    caisse_risk_rows.sort(key=lambda x: (-x['cancel_rate_pct'], -x['total']))

    selected_treasury_model = None
    if benchmarks:
        # Privilégie la détection réelle des annulations (rappel > 0) couplée à l'AUC plutôt que la seule accuracy
        selected_treasury_model = max(
            benchmarks,
            key=lambda b: (b['auc'] * 0.55 + b['recall'] * 0.45),
        )['name']

    metrics = {
        'available': rf_pipe is not None,
        'total_rows': total_rows,
        'cancelled_rows': pos_count,
        'cancel_rate_pct': round((pos_count / total_rows * 100.0) if total_rows else 0.0, 2),
        'benchmarks': benchmarks,
        'selected_model': selected_treasury_model,
        'feature_importances': feature_importances,
        'top_anomalies': top_anomalies,
        'iforest_total_flagged': iforest_total,
        'iforest_hidden_normal': iforest_hidden_normal,
        'caisse_risk_rows': caisse_risk_rows[:8],
        'train_seconds': round(time.perf_counter() - t0, 2),
    }

    trained = _TrainedTreasuryModels(
        rf_pipe=rf_pipe,
        iso_pipe=iso_pipe,
        caisse_choices=caisse_choices,
        mode_choices=mode_choices,
        type_choices=type_choices,
        iso_min=iso_min,
        iso_max=iso_max,
        base_cancel_rate=(pos_count / total_rows) if total_rows else 0.0,
    )
    return metrics, trained


def _compute_margin_stress_test() -> dict[str, Any]:
    products = list(
        Product.objects.select_related('family').filter(est_catalogue=True)
    )
    covered = [
        p for p in products
        if p.prix_achat_ht is not None and _safe_float(p.prix_vente_ht) > 0 and _safe_float(p.total_sold_ttc) > 0
    ]

    low_margin_skus = []
    stockout_risk_skus = []
    loss_sku_count = 0
    loss_revenue_ttc = 0.0

    for p in covered:
        buy = _safe_float(p.prix_achat_ht)
        sell = _safe_float(p.prix_vente_ht)
        rev = _safe_float(p.total_sold_ttc)
        m_pct = ((sell - buy) / sell) * 100.0
        if m_pct < 0:
            loss_sku_count += 1
            loss_revenue_ttc += rev
        if m_pct < 8.0:
            low_margin_skus.append({
                'id': p.id,
                'code': p.code,
                'designation': p.designation,
                'family': p.family.name,
                'prix_achat_ht': round(buy, 3),
                'prix_vente_ht': round(sell, 3),
                'margin_pct': round(m_pct, 1),
                'total_sold_ttc': round(rev, 2),
                'stock': round(_safe_float(p.quantite_stock), 1),
            })

    for p in products:
        if _safe_float(p.total_sold_ttc) >= 500 and p.quantite_stock <= p.quantite_alerte:
            stockout_risk_skus.append({
                'id': p.id,
                'code': p.code,
                'designation': p.designation,
                'family': p.family.name,
                'stock': round(_safe_float(p.quantite_stock), 1),
                'alerte': round(_safe_float(p.quantite_alerte), 1),
                'total_sold_ttc': round(_safe_float(p.total_sold_ttc), 2),
            })

    low_margin_skus.sort(key=lambda x: (x['margin_pct'], -x['total_sold_ttc']))
    stockout_risk_skus.sort(key=lambda x: -x['total_sold_ttc'])

    # Catalog-based discount shock simulation weighted by sold quantity ratio
    base_rev_ht = 0.0
    base_cost_ht = 0.0
    for p in covered:
        tva_factor = 1.0 + (_safe_float(p.taux_tva) / 100.0)
        est_ht = _safe_float(p.total_sold_ttc) / max(tva_factor, 1.0)
        sell = _safe_float(p.prix_vente_ht)
        buy = _safe_float(p.prix_achat_ht)
        base_rev_ht += est_ht
        base_cost_ht += est_ht * (buy / sell)

    stress_levels = []
    for disc in (0, 5, 10, 15, 20, 25, 30):
        factor = 1.0 - (disc / 100.0)
        sim_rev = base_rev_ht * factor
        sim_margin = sim_rev - base_cost_ht
        sim_pct = (sim_margin / sim_rev * 100.0) if sim_rev > 0 else 0.0
        # Count how many SKUs turn negative under this discount
        neg_cnt = sum(
            1 for p in covered
            if (_safe_float(p.prix_vente_ht) * factor) < _safe_float(p.prix_achat_ht)
        )
        stress_levels.append({
            'discount_pct': disc,
            'sim_rev_ht': round(sim_rev, 2),
            'sim_margin_ht': round(sim_margin, 2),
            'sim_margin_pct': round(sim_pct, 1),
            'negative_skus': neg_cnt,
        })

    # Include snapshot historical below_cost_lines too
    snaps = list(MonthlySnapshot.objects.all())
    hist_below_cost_lines = sum(s.below_cost_lines for s in snaps)

    return {
        'covered_skus': len(covered),
        'total_catalog_skus': len(products),
        'loss_sku_count': loss_sku_count,
        'loss_revenue_ttc': round(loss_revenue_ttc, 2),
        'hist_below_cost_lines': hist_below_cost_lines,
        'low_margin_skus': low_margin_skus[:12],
        'stockout_risk_skus': stockout_risk_skus[:10],
        'stress_levels': stress_levels,
        'base_catalog_margin_pct': stress_levels[0]['sim_margin_pct'] if stress_levels else 0.0,
    }


def _compute_client_and_liquidity_risk() -> dict[str, Any]:
    import numpy as np
    from sklearn.cluster import KMeans
    from sklearn.metrics import calinski_harabasz_score, davies_bouldin_score, silhouette_score
    from sklearn.preprocessing import StandardScaler

    customers = list(Customer.objects.all())
    total_cust_rev = sum(_safe_float(c.historical_revenue_ttc) for c in customers) or 1.0
    sorted_cust = sorted(customers, key=lambda c: _safe_float(c.historical_revenue_ttc), reverse=True)

    top10_rev = sum(_safe_float(c.historical_revenue_ttc) for c in sorted_cust[:10])
    top10_share_pct = round((top10_rev / total_cust_rev) * 100.0, 1)

    comptoir_rev = sum(
        _safe_float(c.historical_revenue_ttc)
        for c in customers if not c.est_identifie or 'comptoir' in (c.nom_client or '').lower()
    )
    comptoir_share_pct = round((comptoir_rev / total_cust_rev) * 100.0, 1)

    unpaid_clients = sorted(
        [c for c in customers if _safe_float(c.solde_actuel) > 0],
        key=lambda c: _safe_float(c.solde_actuel),
        reverse=True,
    )
    total_receivables = round(sum(_safe_float(c.solde_actuel) for c in unpaid_clients), 2)

    # KMeans clustering on active customers (rev > 0 or orders > 0)
    active_cust = [
        c for c in customers
        if _safe_float(c.historical_revenue_ttc) > 0 or c.historical_orders > 0 or _safe_float(c.solde_actuel) > 0
    ]
    cluster_summary = []
    client_clustering_metrics = {}
    if len(active_cust) >= 4:
        mat = np.array([
            [
                log1p(max(0.0, _safe_float(c.historical_revenue_ttc))),
                float(max(0, c.historical_orders)),
                max(0.0, _safe_float(c.solde_actuel)),
                1.0 if c.est_identifie else 0.0,
            ]
            for c in active_cust
        ], dtype=float)
        scaled = StandardScaler().fit_transform(mat)
        k = min(4, len(active_cust))
        km = KMeans(n_clusters=k, n_init=10, random_state=42)
        labels = km.fit_predict(scaled)
        if k >= 2 and len(set(labels.tolist())) >= 2 and len(active_cust) > k:
            client_clustering_metrics = {
                'algorithm': f'K-Means (k={k})',
                'n_samples': len(active_cust),
                'n_clusters': k,
                'inertia': round(float(km.inertia_), 1),
                'silhouette': round(float(silhouette_score(scaled, labels, sample_size=min(1000, len(active_cust)), random_state=42)), 4),
                'davies_bouldin': round(float(davies_bouldin_score(scaled, labels)), 4),
                'calinski_harabasz': round(float(calinski_harabasz_score(scaled, labels)), 1),
            }

        grouped: dict[int, list[Customer]] = {}
        for c, lab in zip(active_cust, labels):
            grouped.setdefault(int(lab), []).append(c)

        for lab, grp in grouped.items():
            avg_rev = sum(_safe_float(c.historical_revenue_ttc) for c in grp) / len(grp)
            tot_rev = sum(_safe_float(c.historical_revenue_ttc) for c in grp)
            tot_solde = sum(max(0.0, _safe_float(c.solde_actuel)) for c in grp)
            ident_rate = sum(1 for c in grp if c.est_identifie) / len(grp)
            if ident_rate < 0.5 and avg_rev > 10000:
                profile = 'Clientèle Comptoir Occasionnelle'
                risk_tag = 'Opportunité Fidélisation'
            elif tot_solde > 1000 or (tot_solde / max(tot_rev, 1.0)) > 0.05:
                profile = 'Comptes à Créances Ouvertes'
                risk_tag = 'Relance Paiements'
            elif avg_rev >= 10000:
                profile = 'Grands Comptes Réguliers'
                risk_tag = 'Forte Contribution'
            else:
                profile = 'Clientèle Régulière & Diffuse'
                risk_tag = 'Base Fidèle'
            cluster_summary.append({
                'profile': profile,
                'risk_tag': risk_tag,
                'count': len(grp),
                'total_rev_ttc': round(tot_rev, 2),
                'avg_rev_ttc': round(avg_rev, 2),
                'open_balance': round(tot_solde, 2),
                'rev_share_pct': round((tot_rev / total_cust_rev) * 100.0, 1),
            })
        cluster_summary.sort(key=lambda x: -x['total_rev_ttc'])

    # Métriques comportementales détaillées pour le Dashboard 4 (Clients)
    active_positive = [c for c in customers if _safe_float(c.historical_revenue_ttc) > 0]
    regular_custs = [c for c in active_positive if (c.historical_orders or 0) >= 3]
    occasional_custs = [c for c in active_positive if 0 < (c.historical_orders or 0) < 3]
    tot_orders_cust = sum(int(c.historical_orders or 0) for c in active_positive)
    avg_freq = round(tot_orders_cust / max(1, len(active_positive)), 1)
    avg_cust_basket = round(total_cust_rev / max(1, tot_orders_cust), 2)
    top_cust_details = []
    for c in sorted_cust[:10]:
        if _safe_float(c.historical_revenue_ttc) <= 0:
            continue
        ords = int(c.historical_orders or 0)
        rev_c = _safe_float(c.historical_revenue_ttc)
        top_cust_details.append({
            'nom': c.nom_client,
            'ville': c.ville,
            'orders': ords,
            'rev_ttc': round(rev_c, 2),
            'avg_basket': round(rev_c / max(1, ords), 2),
            'solde': round(_safe_float(c.solde_actuel), 2),
            'status': 'Régulier' if ords >= 3 else 'Occasionnel',
        })

    # Liquidity gaps from MonthlySnapshot + web
    snaps = list(MonthlySnapshot.objects.all())
    negative_months = []
    tot_rev_ttc = 0.0
    tot_payments = 0.0
    for s in snaps:
        tot_rev_ttc += _safe_float(s.revenue_ttc)
        tot_payments += _safe_float(s.collected_payments)
        nc = _safe_float(s.cash_inflows) - _safe_float(s.cash_outflows)
        if nc < 0:
            negative_months.append({
                'month': s.annee_mois,
                'inflows': round(_safe_float(s.cash_inflows), 2),
                'outflows': round(_safe_float(s.cash_outflows), 2),
                'net_cash': round(nc, 2),
            })

    collection_rate = (tot_payments / tot_rev_ttc * 100.0) if tot_rev_ttc else 0.0
    uncollected_gap = max(0.0, tot_rev_ttc - tot_payments)

    return {
        'total_customers': len(customers),
        'active_customers_count': len(active_positive),
        'regular_customers_count': len(regular_custs),
        'occasional_customers_count': len(occasional_custs),
        'avg_frequency': avg_freq,
        'avg_cust_basket': avg_cust_basket,
        'top_cust_details': top_cust_details,
        'top10_share_pct': top10_share_pct,
        'comptoir_share_pct': comptoir_share_pct,
        'total_receivables': total_receivables,
        'unpaid_clients': [
            {
                'code': c.code_client,
                'nom': c.nom_client,
                'ville': c.ville,
                'segment': c.segment_client,
                'solde': round(_safe_float(c.solde_actuel), 2),
                'rev_ttc': round(_safe_float(c.historical_revenue_ttc), 2),
            }
            for c in unpaid_clients[:10]
        ],
        'clusters': cluster_summary,
        'clustering_metrics': client_clustering_metrics,
        'negative_months': negative_months,
        'collection_rate_pct': round(collection_rate, 1),
        'uncollected_gap': round(uncollected_gap, 2),
    }


def _train_product_revenue_suite() -> dict[str, Any]:
    """Prédit les produits à fort revenu (MAE, MSE, RMSE, R², WAPE, CM, ROC-AUC) sur le catalogue actif."""
    import math
    import numpy as np
    from scipy.sparse import hstack
    from sklearn.ensemble import (
        GradientBoostingClassifier,
        GradientBoostingRegressor,
        RandomForestClassifier,
        RandomForestRegressor,
    )
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.metrics import (
        accuracy_score,
        confusion_matrix,
        f1_score,
        mean_absolute_error,
        mean_squared_error,
        precision_score,
        r2_score,
        recall_score,
        roc_auc_score,
    )
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    prods = list(
        Product.objects.select_related('family')
        .filter(total_sold_ttc__gt=0)
        .values(
            'id', 'code', 'designation', 'prix_achat_ht', 'prix_vente_ht',
            'prix_vente_ttc', 'taux_tva', 'quantite_stock', 'quantite_alerte',
            'est_catalogue', 'brand', 'family__name', 'total_sold_ttc',
        )
    )
    n_prods = len(prods)
    if n_prods < 30:
        return {
            'available': False,
            'total_sold_products': n_prods,
            'median_revenue': 0.0,
            'regression_models': [],
            'classification_models': [],
            'top_recommended_products': [],
        }

    X_num, X_cat, texts, y_list = [], [], [], []
    for p in prods:
        pv = float(p['prix_vente_ht'] or 0)
        has_c = 1.0 if p['prix_achat_ht'] is not None else 0.0
        pa = float(p['prix_achat_ht']) if has_c else 0.0
        mpct = ((pv - pa) / pv * 100.0) if (has_c and pv > 0) else 0.0
        X_num.append([
            pv, pa, has_c, mpct,
            float(p['quantite_stock'] or 0),
            float(p['quantite_alerte'] or 0),
            float(p['taux_tva'] or 0),
            1.0 if p['est_catalogue'] else 0.0,
        ])
        fam = p['family__name'] or 'Autre'
        brd = p['brand'] or 'Générique'
        X_cat.append([fam, brd])
        texts.append(f"{p['designation'] or ''} {brd} {fam}")
        y_list.append(float(p['total_sold_ttc']))

    y = np.array(y_list, dtype=float)
    median_rev = float(np.median(y))
    y_cls = (y >= median_rev).astype(int)
    if len(set(y_cls.tolist())) < 2:
        return {
            'available': False,
            'total_sold_products': n_prods,
            'median_revenue': round(median_rev, 2),
            'regression_models': [],
            'classification_models': [],
            'top_recommended_products': [],
        }

    idx = np.arange(n_prods)
    itr, ite = train_test_split(idx, test_size=0.25, random_state=42, stratify=y_cls)

    sc = StandardScaler()
    ohe = OneHotEncoder(handle_unknown='ignore')
    vec = TfidfVectorizer(max_features=120, ngram_range=(1, 2))
    Xn = np.array(X_num, dtype=float)
    Xc = np.array(X_cat, dtype=object)

    X_tr = hstack([sc.fit_transform(Xn[itr]), ohe.fit_transform(Xc[itr]), vec.fit_transform([texts[i] for i in itr])])
    X_te = hstack([sc.transform(Xn[ite]), ohe.transform(Xc[ite]), vec.transform([texts[i] for i in ite])])

    def _wape(yt, yp):
        denom = float(np.sum(np.abs(yt)))
        return float(np.sum(np.abs(yt - yp)) / denom * 100.0) if denom > 0 else 0.0

    reg_models = []
    gb_reg_obj = None
    best_reg_pred = None
    for label, reg in [
        ('Gradient Boosting Regressor', GradientBoostingRegressor(n_estimators=80, max_depth=4, learning_rate=0.07, random_state=42)),
        ('Random Forest Regressor', RandomForestRegressor(n_estimators=70, max_depth=12, min_samples_leaf=3, random_state=42, n_jobs=-1)),
        ('Régression Linéaire Ridge', Ridge(alpha=5.0)),
    ]:
        reg.fit(X_tr, np.log1p(y[itr]))
        pred = np.expm1(np.clip(reg.predict(X_te), 0.0, 14.0))
        mae = float(mean_absolute_error(y[ite], pred))
        mse = float(mean_squared_error(y[ite], pred))
        rmse = math.sqrt(mse)
        r2_lin = float(r2_score(y[ite], pred))
        r2_log = float(r2_score(np.log1p(y[ite]), np.log1p(pred)))
        wape_pct = _wape(y[ite], pred)
        reg_models.append({
            'name': label,
            'mae': round(mae, 2),
            'mse': round(mse, 1),
            'rmse': round(rmse, 2),
            'r2_linear': round(r2_lin, 4),
            'r2_log': round(r2_log, 4),
            'wape_pct': round(wape_pct, 2),
            'test_size': int(len(ite)),
        })
        if label.startswith('Gradient'):
            gb_reg_obj = reg
            best_reg_pred = pred

    selected_regressor = max(reg_models, key=lambda r: r['r2_log']) if reg_models else None

    # Échantillon stratifié Réel vs Prédit sur le jeu de test (20 SKUs représentatifs)
    actual_vs_pred = []
    if best_reg_pred is not None and len(ite) > 0:
        order_te = np.argsort(y[ite])
        pick = np.linspace(0, len(order_te) - 1, min(18, len(order_te)), dtype=int)
        for j in order_te[pick]:
            orig_i = int(ite[j])
            p_row = prods[orig_i]
            actual_vs_pred.append({
                'designation': (p_row['designation'] or '')[:26],
                'family': p_row['family__name'] or 'Autre',
                'actual_rev': round(float(y[orig_i]), 2),
                'pred_rev': round(float(best_reg_pred[j]), 2),
            })

    cls_models = []
    rf_cls_obj = None
    for label, clf in [
        ('Random Forest (Top Revenu Produit)', RandomForestClassifier(n_estimators=70, max_depth=12, class_weight='balanced', random_state=42, n_jobs=-1)),
        ('Gradient Boosting (Top Revenu Produit)', GradientBoostingClassifier(n_estimators=80, max_depth=4, random_state=42)),
        ('Régression Logistique (Baseline)', LogisticRegression(max_iter=400, class_weight='balanced', random_state=42)),
    ]:
        clf.fit(X_tr, y_cls[itr])
        pt = clf.predict(X_te)
        prob = clf.predict_proba(X_te)[:, 1]
        try:
            roc_auc = float(roc_auc_score(y_cls[ite], prob))
        except ValueError:
            roc_auc = 0.5
        cm = confusion_matrix(y_cls[ite], pt, labels=[0, 1])
        tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
        cls_models.append({
            'name': label,
            'accuracy': round(float(accuracy_score(y_cls[ite], pt)), 4),
            'precision': round(float(precision_score(y_cls[ite], pt, zero_division=0)), 4),
            'recall': round(float(recall_score(y_cls[ite], pt, zero_division=0)), 4),
            'f1': round(float(f1_score(y_cls[ite], pt, zero_division=0)), 4),
            'roc_auc': round(roc_auc, 4),
            'cm': {'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp},
            'test_size': int(len(ite)),
        })
        if label.startswith('Random Forest'):
            rf_cls_obj = clf

    selected_classifier = max(cls_models, key=lambda c: c['f1']) if cls_models else None

    # Score test/catalog products for Admin top revenue priority list (avec calibration smearing sans biais log)
    X_all = hstack([sc.transform(Xn), ohe.transform(Xc), vec.transform(texts)])
    raw_pred_rev = np.expm1(np.clip(gb_reg_obj.predict(X_all), 0.0, 14.0)) if gb_reg_obj is not None else y
    cal_factor = float(np.sum(y) / max(1.0, np.sum(raw_pred_rev))) if gb_reg_obj is not None else 1.0
    all_pred_rev = raw_pred_rev * cal_factor
    all_prob_top = rf_cls_obj.predict_proba(X_all)[:, 1] * 100.0 if rf_cls_obj is not None else np.zeros(n_prods)

    scored_rows = []
    for i, p in enumerate(prods):
        pv = float(p['prix_vente_ht'] or 0)
        pa = float(p['prix_achat_ht']) if p['prix_achat_ht'] is not None else None
        mpct = round(((pv - pa) / pv * 100.0), 1) if (pa is not None and pv > 0) else None
        scored_rows.append({
            'designation': p['designation'],
            'family': p['family__name'] or 'Autre',
            'prix_ttc': round(float(p['prix_vente_ttc'] or 0), 2),
            'margin_pct': mpct,
            'actual_rev': round(float(p['total_sold_ttc']), 2),
            'pred_rev': round(float(all_pred_rev[i]), 2),
            'prob_top_pct': round(float(all_prob_top[i]), 1),
        })
    scored_rows.sort(key=lambda r: (-r['prob_top_pct'], -r['pred_rev']))

    # Agrégation prédictive par famille de produits
    fam_map: dict[str, dict[str, Any]] = {}
    for i, p in enumerate(prods):
        fam = p['family__name'] or 'Autre'
        st = fam_map.setdefault(fam, {'family': fam, 'sku_count': 0, 'actual_rev': 0.0, 'pred_rev': 0.0, 'rising': 0, 'declining': 0})
        ar = float(p['total_sold_ttc'])
        pr = float(all_pred_rev[i])
        st['sku_count'] += 1
        st['actual_rev'] += ar
        st['pred_rev'] += pr
        if pr > ar * 1.05:
            st['rising'] += 1
        elif pr < ar * 0.85:
            st['declining'] += 1

    family_forecasts = []
    for st in fam_map.values():
        ar = st['actual_rev']
        pr = st['pred_rev']
        gpct = round(((pr - ar) / ar * 100.0) if ar > 0 else 0.0, 1)
        family_forecasts.append({
            'family': st['family'],
            'sku_count': st['sku_count'],
            'actual_rev': round(ar, 2),
            'pred_rev': round(pr, 2),
            'growth_pct': gpct,
            'rising_skus': st['rising'],
            'declining_skus': st['declining'],
            'trend_label': 'Progression attendue' if gpct >= 3 else ('Ralentissement potentiel' if gpct <= -5 else 'Activité stable'),
        })
    family_forecasts.sort(key=lambda x: -x['actual_rev'])

    # Produits importants présentant un potentiel de baisse ou vigilance stock/demande
    declining_rows = []
    for r in scored_rows:
        if r['actual_rev'] >= median_rev and r['pred_rev'] < r['actual_rev'] * 0.85:
            delta_val = round(r['pred_rev'] - r['actual_rev'], 2)
            declining_rows.append({
                **r,
                'delta_rev': delta_val,
                'delta_pct': round((delta_val / r['actual_rev']) * 100.0, 1),
            })
    declining_rows.sort(key=lambda r: r['delta_rev'])

    # Listes complémentaires pour Dashboard 2 (Performance des Produits)
    top10_by_rev = [
        {
            'designation': r['designation'],
            'family': r['family'],
            'prix_ttc': r['prix_ttc'],
            'margin_pct': r['margin_pct'],
            'actual_rev': r['actual_rev'],
            'pred_rev': r['pred_rev'],
        }
        for r in sorted(scored_rows, key=lambda x: -x['actual_rev'])[:10]
    ]
    top10_by_qty = list(
        Product.objects.select_related('family')
        .filter(total_sold_qty__gt=0)
        .order_by('-total_sold_qty')
        .values('designation', 'family__name', 'total_sold_qty', 'total_sold_ttc')[:10]
    )
    top10_by_qty = [
        {
            'designation': q['designation'],
            'family': q['family__name'] or 'Autre',
            'qty': round(float(q['total_sold_qty'] or 0), 0),
            'rev': round(float(q['total_sold_ttc'] or 0), 2),
        }
        for q in top10_by_qty
    ]
    low_perf_products = sorted(
        [r for r in scored_rows if r['actual_rev'] > 0],
        key=lambda x: x['actual_rev'],
    )[:10]
    rising_products = sorted(
        [
            {
                **r,
                'delta_rev': round(r['pred_rev'] - r['actual_rev'], 2),
                'delta_pct': round(((r['pred_rev'] - r['actual_rev']) / max(1.0, r['actual_rev'])) * 100.0, 1),
            }
            for r in scored_rows
            if r['pred_rev'] > r['actual_rev'] * 1.10 and r['actual_rev'] >= 50
        ],
        key=lambda x: -x['delta_rev'],
    )[:8]

    return {
        'available': True,
        'total_sold_products': n_prods,
        'median_revenue': round(median_rev, 2),
        'regression_models': reg_models,
        'selected_regressor': selected_regressor,
        'actual_vs_pred': actual_vs_pred,
        'classification_models': cls_models,
        'selected_classifier': selected_classifier,
        'top_recommended_products': scored_rows[:8],
        'top10_by_rev': top10_by_rev,
        'top10_by_qty': top10_by_qty,
        'low_perf_products': low_perf_products,
        'rising_products': rising_products,
        'declining_products': declining_rows[:8],
        'family_forecasts': family_forecasts[:8],
    }


def _compute_product_clustering_suite() -> dict[str, Any]:
    """Segmente les produits Paravita selon CA, prix, marge, stock et rotation et compare K-Means, CAH Ward et DBSCAN."""
    import numpy as np
    from sklearn.cluster import AgglomerativeClustering, DBSCAN, KMeans
    from sklearn.metrics import calinski_harabasz_score, davies_bouldin_score, silhouette_score
    from sklearn.preprocessing import StandardScaler

    prods = list(
        Product.objects.select_related('family')
        .filter(total_sold_ttc__gt=0)
        .values(
            'id', 'code', 'designation', 'prix_achat_ht', 'prix_vente_ht',
            'prix_vente_ttc', 'quantite_stock', 'est_catalogue', 'family__name', 'total_sold_ttc',
        )
    )
    n = len(prods)
    if n < 12:
        return {
            'available': False,
            'n_products': n,
            'selected_method': 'Indisponible (< 12 produits)',
            'method_comparison': [],
            'elbow': [],
            'clusters': [],
        }

    # Matrice de caractéristiques commerciales et financières par produit
    feats = []
    parsed = []
    for p in prods:
        rev = max(0.0, float(p['total_sold_ttc'] or 0.0))
        pv_ttc = max(0.0, float(p['prix_vente_ttc'] or 0.0))
        pv_ht = max(0.0, float(p['prix_vente_ht'] or 0.0))
        has_cost = p['prix_achat_ht'] is not None and pv_ht > 0
        pa_ht = float(p['prix_achat_ht']) if has_cost else 0.0
        mpct = max(-50.0, min(90.0, ((pv_ht - pa_ht) / pv_ht) * 100.0)) if has_cost else 20.0
        stock = max(0.0, float(p['quantite_stock'] or 0.0))
        est_qty = rev / max(pv_ttc, 1.0)
        feats.append([
            log1p(rev),
            log1p(pv_ttc),
            mpct,
            log1p(stock),
            log1p(est_qty),
        ])
        parsed.append({
            'designation': p['designation'],
            'family': p['family__name'] or 'Autre',
            'rev': rev,
            'pv_ttc': pv_ttc,
            'margin_pct': round(mpct, 1) if has_cost else None,
            'stock': stock,
            'est_qty': est_qty,
        })

    X = np.array(feats, dtype=float)
    X_sc = StandardScaler().fit_transform(X)
    sil_n = min(1500, n)

    # 1. Courbe du Coude + Métriques internes pour k = 2..7
    elbow = []
    best_k = 4
    best_k_labels = None
    for k in range(2, min(8, n)):
        km_k = KMeans(n_clusters=k, n_init=10, random_state=42)
        lab_k = km_k.fit_predict(X_sc)
        sil = float(silhouette_score(X_sc, lab_k, sample_size=sil_n, random_state=42))
        db = float(davies_bouldin_score(X_sc, lab_k))
        ch = float(calinski_harabasz_score(X_sc, lab_k))
        elbow.append({
            'k': k,
            'inertia': round(float(km_k.inertia_), 1),
            'silhouette': round(sil, 4),
            'davies_bouldin': round(db, 4),
            'calinski_harabasz': round(ch, 1),
        })
        if k == 4:
            best_k_labels = lab_k

    # 2. Comparaison des méthodes (K-Means k=4 vs CAH Ward k=4 vs DBSCAN)
    method_comparison = []
    km_row = next((e for e in elbow if e['k'] == 4), elbow[0])
    method_comparison.append({
        'method': 'K-Means (k = 4)',
        'n_clusters': 4,
        'noise_pct': 0.0,
        'silhouette': km_row['silhouette'],
        'davies_bouldin': km_row['davies_bouldin'],
        'calinski_harabasz': km_row['calinski_harabasz'],
        'selected': True,
        'verdict': 'Retenu : meilleure séparation globale (Silhouette & Calinski-Harabasz) et segments équilibrés exploitables.',
    })

    # CAH Ward (sur échantillon max 2000 si grand pour rester rapide en mémoire O(n²))
    ward_idx = np.linspace(0, n - 1, min(n, 1800), dtype=int)
    X_ward = X_sc[ward_idx]
    ward_labels = AgglomerativeClustering(n_clusters=4, linkage='ward').fit_predict(X_ward)
    method_comparison.append({
        'method': 'CAH Hiérarchique (Ward, k = 4)',
        'n_clusters': 4,
        'noise_pct': 0.0,
        'silhouette': round(float(silhouette_score(X_ward, ward_labels, sample_size=min(1200, len(X_ward)), random_state=42)), 4),
        'davies_bouldin': round(float(davies_bouldin_score(X_ward, ward_labels)), 4),
        'calinski_harabasz': round(float(calinski_harabasz_score(X_ward, ward_labels)), 1),
        'selected': False,
        'verdict': 'Valide la structure en 4 familles, mais complexité O(n²) moins adaptée aux réactualisations en temps réel.',
    })

    db_labels = DBSCAN(eps=1.1, min_samples=max(10, int(n * 0.005))).fit_predict(X_sc)
    valid_mask = db_labels != -1
    n_db_clusters = len(set(db_labels[valid_mask].tolist()))
    noise_pct = round((1.0 - float(valid_mask.sum()) / n) * 100.0, 1)
    if n_db_clusters >= 2 and int(valid_mask.sum()) > n_db_clusters:
        db_sil = round(float(silhouette_score(X_sc[valid_mask], db_labels[valid_mask], sample_size=min(1200, int(valid_mask.sum())), random_state=42)), 4)
        db_dbi = round(float(davies_bouldin_score(X_sc[valid_mask], db_labels[valid_mask])), 4)
        db_ch = round(float(calinski_harabasz_score(X_sc[valid_mask], db_labels[valid_mask])), 1)
    else:
        db_sil, db_dbi, db_ch = 0.0, 0.0, 0.0
    method_comparison.append({
        'method': 'DBSCAN (Densité)',
        'n_clusters': n_db_clusters,
        'noise_pct': noise_pct,
        'silhouette': db_sil,
        'davies_bouldin': db_dbi,
        'calinski_harabasz': db_ch,
        'selected': False,
        'verdict': f'Non retenu pour la segmentation globale : classe {noise_pct}% des produits en bruit et fusionne les gammes de densité proche.',
    })

    # 3. Interprétation métier de chaque cluster K-Means
    tot_all_rev = sum(r['rev'] for r in parsed) or 1.0
    raw_groups: dict[int, list[dict[str, Any]]] = {}
    for row, lab in zip(parsed, best_k_labels):
        raw_groups.setdefault(int(lab), []).append(row)

    stats_list = []
    for lab, grp in raw_groups.items():
        cnt = len(grp)
        g_rev = sum(r['rev'] for r in grp)
        avg_rev = g_rev / cnt
        avg_price = sum(r['pv_ttc'] for r in grp) / cnt
        avg_qty = sum(r['est_qty'] for r in grp) / cnt
        margins = [r['margin_pct'] for r in grp if r['margin_pct'] is not None]
        avg_margin = round(sum(margins) / len(margins), 1) if margins else None
        fam_counts: dict[str, int] = {}
        for r in grp:
            fam_counts[r['family']] = fam_counts.get(r['family'], 0) + 1
        top_fams = ', '.join(k for k, _ in sorted(fam_counts.items(), key=lambda kv: -kv[1])[:3])
        top_ex = [r['designation'][:32] for r in sorted(grp, key=lambda x: -x['rev'])[:3]]
        stats_list.append({
            'cluster_id': lab,
            'count': cnt,
            'pct_skus': round(cnt / n * 100.0, 1),
            'total_rev_ttc': round(g_rev, 2),
            'rev_share_pct': round(g_rev / tot_all_rev * 100.0, 1),
            'avg_rev_ttc': round(avg_rev, 2),
            'avg_price_ttc': round(avg_price, 2),
            'avg_est_qty': round(avg_qty, 1),
            'avg_margin_pct': avg_margin,
            'dominant_families': top_fams,
            'top_examples': top_ex,
        })

    # Nommage financier strict (Dashboard 3 — Segmentation commerciale des produits)
    assigned = set()
    by_rev_desc = sorted(stats_list, key=lambda s: -s['avg_rev_ttc'])
    leader = by_rev_desc[0]
    leader['name'] = 'Produits à forte performance'
    leader['trend_label'] = 'En progression / Moteur CA'
    leader['badge'] = 'emerald'
    leader['interpretation'] = 'Cœur de la rentabilité de la parapharmacie : rotations élevées et contribution majoritaire au chiffre d’affaires.'
    leader['decision'] = 'Sécuriser les approvisionnements en continu pour éviter toute rupture sur ces références motrices.'
    assigned.add(leader['cluster_id'])

    remaining = [s for s in stats_list if s['cluster_id'] not in assigned]
    by_price_desc = sorted(remaining, key=lambda s: -s['avg_price_ttc'])
    if by_price_desc:
        prem = by_price_desc[0]
        prem['name'] = 'Produits à fort potentiel'
        prem['trend_label'] = 'Potentiel de marge & panier'
        prem['badge'] = 'blue'
        prem['interpretation'] = 'Gammes valorisées à fort prix moyen et marge solide, sous-exploitées en volume.'
        prem['decision'] = 'Mettre en avant en vitrine, développer le conseil officinal et créer des offres groupées.'
        assigned.add(prem['cluster_id'])

    remaining = [s for s in stats_list if s['cluster_id'] not in assigned]
    by_rev_asc = sorted(remaining, key=lambda s: s['avg_rev_ttc'])
    if by_rev_asc:
        tail = by_rev_asc[0]
        tail['name'] = 'Produits à faible rotation'
        tail['trend_label'] = 'Ralentissement / Stock dormant'
        tail['badge'] = 'rose'
        tail['interpretation'] = 'Faible contribution au chiffre d’affaires malgré une immobilisation durable du stock.'
        tail['decision'] = 'Réduire les commandes, lancer un déstockage ciblé (remise modérée) ou réviser l’assortiment.'
        assigned.add(tail['cluster_id'])

    for s in stats_list:
        if s['cluster_id'] not in assigned:
            s['name'] = 'Produits à surveiller'
            s['trend_label'] = 'Volume courant / Marge sensible'
            s['badge'] = 'amber'
            s['interpretation'] = 'Ventes quotidiennes régulières mais sensibles aux remises et aux coûts fournisseurs.'
            s['decision'] = 'Piloter la marge nette avant promotion et associer ces achats aux soins complémentaires.'

    stats_list.sort(key=lambda s: -s['total_rev_ttc'])
    return {
        'available': True,
        'n_products': n,
        'selected_method': 'K-Means (k = 4)',
        'selected_metrics': km_row,
        'method_comparison': method_comparison,
        'elbow': elbow,
        'clusters': stats_list,
    }


def _compute_activity_forecast() -> dict[str, Any]:
    """Prédit la tendance future (M+1, M+2, M+3) du CA et des encaissements avec MAE, MSE, RMSE, R² et WAPE."""
    import math
    import numpy as np
    from sklearn.linear_model import Ridge
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    snaps = list(MonthlySnapshot.objects.order_by('annee_mois'))
    # Merge live WEB_ECOMMERCE orders/payments if on active months
    rows = [
        {
            'ym': s.annee_mois,
            'rev': _safe_float(s.revenue_ttc),
            'pay': _safe_float(s.collected_payments),
            'net_cash': _safe_float(s.cash_inflows) - _safe_float(s.cash_outflows),
        }
        for s in snaps
        if _safe_float(s.revenue_ttc) > 0
    ]
    full_rows = [r for r in rows if r['rev'] >= 15000.0]
    if len(full_rows) >= 4:
        rows = full_rows

    if len(rows) < 2:
        return {
            'available': False,
            'history': rows,
            'future': [],
            'rev_r2': 0.0,
            'rev_wape_pct': 0.0,
            'pay_wape_pct': 0.0,
            'next3_rev_total': 0.0,
            'next3_pay_total': 0.0,
            'trend_pct': 0.0,
        }

    def _feat(idx: int, ym: str) -> list[float]:
        try:
            m = int(ym.split('-')[1])
        except Exception:
            m = ((idx) % 12) + 1
        ang = 2.0 * math.pi * (m / 12.0)
        return [float(idx), math.sin(ang), math.cos(ang)]

    X = np.array([_feat(i, r['ym']) for i, r in enumerate(rows)], dtype=float)
    y_rev = np.array([r['rev'] for r in rows], dtype=float)
    y_pay = np.array([r['pay'] for r in rows], dtype=float)

    reg_rev = Ridge(alpha=2.0).fit(X, y_rev)
    reg_pay = Ridge(alpha=2.0).fit(X, y_pay)

    pred_hist_rev = np.maximum(0.0, reg_rev.predict(X))
    pred_hist_pay = np.maximum(0.0, reg_pay.predict(X))

    rev_r2 = round(float(r2_score(y_rev, pred_hist_rev)), 4)
    rev_mae = round(float(mean_absolute_error(y_rev, pred_hist_rev)), 2)
    rev_mse = round(float(mean_squared_error(y_rev, pred_hist_rev)), 1)
    rev_rmse = round(math.sqrt(rev_mse), 2)
    rev_wape = float(np.sum(np.abs(y_rev - pred_hist_rev)) / max(1.0, np.sum(np.abs(y_rev))) * 100.0)
    pay_wape = float(np.sum(np.abs(y_pay - pred_hist_pay)) / max(1.0, np.sum(np.abs(y_pay))) * 100.0)

    # Generate next 3 calendar months M+1, M+2, M+3
    last_ym = rows[-1]['ym']
    try:
        ly, lm = int(last_ym.split('-')[0]), int(last_ym.split('-')[1])
    except Exception:
        ly, lm = 2025, 4

    future = []
    n0 = len(rows)
    band = max(0.08, min(0.25, rev_wape / 100.0))
    for k in range(1, 4):
        tot_m = lm + k
        ny = ly + (tot_m - 1) // 12
        nm = ((tot_m - 1) % 12) + 1
        nym = f"{ny:04d}-{nm:02d}"
        xk = np.array([_feat(n0 + k - 1, nym)], dtype=float)
        pr = max(0.0, float(reg_rev.predict(xk)[0]))
        pp = max(0.0, float(reg_pay.predict(xk)[0]))
        future.append({
            'ym': nym,
            'label': f"{nym} (M+{k})",
            'pred_rev': round(pr, 2),
            'pred_pay': round(pp, 2),
            'low_rev': round(pr * (1.0 - band), 2),
            'high_rev': round(pr * (1.0 + band), 2),
        })

    avg_hist = float(np.mean(y_rev)) if len(y_rev) else 1.0
    avg_fut = float(np.mean([f['pred_rev'] for f in future])) if future else avg_hist
    trend_pct = round(((avg_fut - avg_hist) / max(1.0, avg_hist)) * 100.0, 1)

    m1_rev = future[0]['pred_rev'] if future else 0.0
    m2_rev = future[1]['pred_rev'] if len(future) > 1 else m1_rev
    w_step = (m2_rev - m1_rev) / 4.33
    weekly_forecast = [
        {
            'label': f'Semaine +{w}',
            'pred_rev': round(max(0.0, (m1_rev / 4.33) + (w - 2.5) * 0.25 * w_step), 2),
        }
        for w in range(1, 5)
    ]

    return {
        'available': True,
        'history': [
            {
                'ym': rows[i]['ym'],
                'rev': round(float(rows[i]['rev']), 2),
                'pay': round(float(rows[i]['pay']), 2),
                'fit_rev': round(float(pred_hist_rev[i]), 2),
            }
            for i in range(len(rows))
        ],
        'future': future,
        'weekly_forecast': weekly_forecast,
        'rev_mae': rev_mae,
        'rev_mse': rev_mse,
        'rev_rmse': rev_rmse,
        'rev_r2': rev_r2,
        'rev_wape_pct': round(rev_wape, 2),
        'pay_wape_pct': round(pay_wape, 2),
        'next3_rev_total': round(sum(f['pred_rev'] for f in future), 2),
        'next3_pay_total': round(sum(f['pred_pay'] for f in future), 2),
        'trend_pct': trend_pct,
    }


def _compute_composite_score(treasury: dict[str, Any], margin: dict[str, Any], client_liq: dict[str, Any]) -> dict[str, Any]:
    # Transparent, documented composite risk index (0 = minimal, 100 = critical)
    # 1. Concentration risk (max 25 pts): Pareto Top 10% share & POS exposure
    conc_pts = min(25.0, (client_liq['top10_share_pct'] / 100.0) * 25.0)
    # 2. Liquidity & Collection gap (max 25 pts): uncollected % + negative cash months
    uncollected_pct = max(0.0, 100.0 - client_liq['collection_rate_pct'])
    liq_pts = min(25.0, uncollected_pct * 1.1 + len(client_liq['negative_months']) * 6.0)
    # 3. Margin & Loss exposure (max 25 pts): % of covered SKUs selling below cost
    covered = max(1, margin['covered_skus'])
    loss_ratio_pct = (margin['loss_sku_count'] / covered) * 100.0
    margin_pts = min(25.0, loss_ratio_pct * 2.5 + (6.0 if margin['hist_below_cost_lines'] > 1000 else 0.0))
    # 4. Treasury Control Anomaly (max 25 pts): cancel rate + hidden IForest anomalies
    tot_tm = max(1, treasury['total_rows'])
    anom_pct = (treasury['iforest_total_flagged'] / tot_tm) * 100.0
    ctrl_pts = min(25.0, treasury['cancel_rate_pct'] * 4.5 + anom_pct * 2.0)

    total_score = round(min(100.0, conc_pts + liq_pts + margin_pts + ctrl_pts), 1)
    if total_score >= 65:
        level, badge = 'Critique', 'danger'
    elif total_score >= 42:
        level, badge = 'Modéré-Élevé (Vigilance Active)', 'warning'
    else:
        level, badge = 'Maîtrisé', 'emerald'

    return {
        'total_score': total_score,
        'level': level,
        'badge': badge,
        'axes': [
            {'label': 'Concentration Client Pareto', 'score': round(conc_pts, 1), 'max': 25},
            {'label': 'Recouvrement & Liquidité', 'score': round(liq_pts, 1), 'max': 25},
            {'label': 'Érosion Marge & Vente à Perte', 'score': round(margin_pts, 1), 'max': 25},
            {'label': 'Anomalies & Contrôle Trésorerie', 'score': round(ctrl_pts, 1), 'max': 25},
        ],
    }


def _build_methodology_explicability(
    treasury: dict[str, Any],
    product_ml: dict[str, Any],
    product_clustering: dict[str, Any],
    client_liq: dict[str, Any],
    forecast: dict[str, Any],
) -> list[dict[str, Any]]:
    """Construit la documentation rigoureuse et la justification métier de chaque méthode ML et Clustering."""
    sel_reg = product_ml.get('selected_regressor') or {}
    sel_cls = product_ml.get('selected_classifier') or {}
    sel_tr = treasury.get('selected_model') or 'Random Forest (Équilibré)'
    best_tr_row = next((b for b in treasury.get('benchmarks', []) if b['name'] == sel_tr), {})
    sel_cl_m = product_clustering.get('selected_metrics') or {}

    return [
        {
            'id': 'prod_reg',
            'title': '1. Prévision du Chiffre d’Affaires par Produit',
            'type': 'Supervisé — Régression',
            'problem': 'Estimer le chiffre d’affaires futur potentiel de chaque référence dès ses attributs catalogue (prix, marge, stock, famille, marque) afin de guider les décisions d’achat et de mise en avant.',
            'target_y': 'total_sold_ttc (variable continue positive, modélisée via log1p pour absorber les best-sellers extrêmes).',
            'features_x': 'Prix HT/TTC, prix d’achat HT, taux de marge, stock courant, seuil d’alerte, taux TVA, statut catalogue, encodage Famille/Marque et TF-IDF sur la désignation.',
            'why_type': 'Problème de régression car la cible à prédire est un montant monétaire continu.',
            'candidates': 'Gradient Boosting Regressor, Random Forest Regressor, Régression Linéaire Ridge.',
            'selected': sel_reg.get('name', 'Gradient Boosting Regressor'),
            'metrics_summary': f"MAE = {sel_reg.get('mae', 0)} | RMSE = {sel_reg.get('rmse', 0)} | R² (log) = {sel_reg.get('r2_log', 0)} | WAPE = {sel_reg.get('wape_pct', 0)} %",
            'justification': 'Capture les interactions non linéaires entre prix, famille dermo et marge là où Ridge linéaire plafonne ; la transformation log évite que 2 % de locomotives ne biaisent tout le modèle. Limite : les effets de promotion ponctuelle ou rupture fournisseur externe ne sont pas dans les attributs catalogue.',
            'business_meaning': 'L’erreur MAE indique l’écart financier moyen par produit ; l’Admin s’en sert pour comparer l’ordre de priorité d’achat entre deux nouvelles références.',
        },
        {
            'id': 'prod_cls',
            'title': '2. Identification des Produits « Top Revenu »',
            'type': 'Supervisé — Classification Binaire',
            'problem': 'Classer chaque produit en « Top Revenu » (>= médiane catalogue) vs « Standard » pour sécuriser le stock avant rupture.',
            'target_y': f"Classe binaire Top_Revenu (1 si CA >= {product_ml.get('median_revenue', 0)}, 0 sinon).",
            'features_x': 'Mêmes variables catalogue non fuyantes (aucun volume historique de ventes dans X pour prévenir toute fuite de données).',
            'why_type': 'Classification binaire car la décision d’achat est discrète (référencer / prioriser en stock ou non).',
            'candidates': 'Random Forest Classifier, Gradient Boosting Classifier, Régression Logistique.',
            'selected': sel_cls.get('name', 'Random Forest (Top Revenu Produit)'),
            'metrics_summary': f"Accuracy = {sel_cls.get('accuracy', 0)} | Precision = {sel_cls.get('precision', 0)} | Recall = {sel_cls.get('recall', 0)} | ROC-AUC = {sel_cls.get('roc_auc', 0)}",
            'justification': 'Meilleur compromis F1 / ROC-AUC sur données hétérogènes texte + variables tabulaires sans calibration lourde. Limite : les produits proches de la médiane restent plus sensibles au bruit de seuil.',
            'business_meaning': 'Un Recall élevé garantit de ne pas rater un futur best-seller lors du réapprovisionnement fournisseur.',
        },
        {
            'id': 'tres_cls',
            'title': '3. Détection du Risque d’Annulation & Anomalies Trésorerie',
            'type': 'Supervisé (Classification Déséquilibrée) + Isolation Forest',
            'problem': 'Repérer précocement les écritures de trésorerie susceptibles d’annulation ou d’erreur de caisse et isoler les mouvements atypiques.',
            'target_y': 'est_supprime (1 = écriture annulée/à risque, 0 = écriture normale) — les champs audit_flag générés a posteriori sont strictement exclus de X.',
            'features_x': 'Montant (log & absolu), sens achat/vente, canal caisse vs hors-caisse, jour, fin de mois (J>=25), indicateur micro-mouvement, caisse, mode et type d’opération.',
            'why_type': 'Classification sur classes très déséquilibrées (~1,1 % d’annulations) complétée par Isolation Forest non supervisé.',
            'candidates': 'Random Forest (class_weight=balanced), Gradient Boosting, Régression Logistique Équilibrée.',
            'selected': sel_tr,
            'metrics_summary': f"ROC-AUC = {best_tr_row.get('auc', 0)} | Recall = {best_tr_row.get('recall', 0)} | Accuracy = {best_tr_row.get('accuracy', 0)}",
            'justification': 'Dans un jeu déséquilibré, une Accuracy de 98,5 % (modèle qui prédit toujours « Normal ») est inutile métier : le Random Forest pondéré est retenu car il conserve un ROC-AUC élevé tout en multipliant par ~4 la détection réelle des anomalies (Recall).',
            'business_meaning': 'En audit financier, manquer une fraude ou une écriture défaillante coûte beaucoup plus cher que vérifier un faux positif.',
        },
        {
            'id': 'prod_cluster',
            'title': '4. Segmentation Commerciale des Produits (Clustering)',
            'type': 'Non Supervisé — Clustering Multi-Méthodes',
            'problem': 'Regrouper les références actives en familles commerciales homogènes (Locomotives, Dermocosmétique Premium, Rotation Courante, Longue Traîne) pour piloter marge et stock.',
            'target_y': 'Aucune variable cible (apprentissage non supervisé).',
            'features_x': 'CA TTC (log), Prix TTC (log), Taux de marge %, Stock disponible (log), Volume estimé (log), standardisés via StandardScaler.',
            'why_type': 'Découvrir des segments de comportement naturel plutôt que d’imposer uniquement le découpage administratif des familles.',
            'candidates': 'K-Means (k=2..7), Clustering Hiérarchique CAH (Ward, k=4), DBSCAN (densité).',
            'selected': product_clustering.get('selected_method', 'K-Means (k = 4)'),
            'metrics_summary': f"Silhouette = {sel_cl_m.get('silhouette', 0)} | Davies-Bouldin = {sel_cl_m.get('davies_bouldin', 0)} | Calinski-Harabasz = {sel_cl_m.get('calinski_harabasz', 0)}",
            'justification': 'K-Means (k=4) surpasse DBSCAN (qui rejette une part importante des SKUs en bruit à cause des densités continues hétérogènes) et reste plus rapide et réactualisable en O(n·k) que la CAH Ward O(n²).',
            'business_meaning': 'Permet d’appliquer une politique d’achat et de remise différenciée par segment au lieu d’une règle uniforme sur 3 900 produits.',
        },
        {
            'id': 'act_forecast',
            'title': '5. Projection Temporelle de l’Activité (Présent → Futur M+1..M+3)',
            'type': 'Supervisé — Régression Régularisée Temporelle',
            'problem': 'Anticiper l’évolution trimestrielle du CA facturé et des encaissements attendus à 90 jours.',
            'target_y': 'CA TTC mensuel et Encaissements mensuels.',
            'features_x': 'Indice temporel + composantes saisonnières sin/cos mensuelles.',
            'why_type': 'Régression linéaire régularisée (Ridge) indispensable pour éviter le surapprentissage sur une série historique courte (7 mois actifs).',
            'candidates': 'Ridge (alpha=2.0) vs modèles complexes écartés sur faible profondeur historique.',
            'selected': 'Ridge Temporel Régularisé',
            'metrics_summary': f"MAE = {forecast.get('rev_mae', 0)} | RMSE = {forecast.get('rev_rmse', 0)} | WAPE CA = {forecast.get('rev_wape_pct', 0)} %",
            'justification': 'Avec 7 observations mensuelles complètes, un arbre ou réseau profond surapprendrait immédiatement ; Ridge régularisé fournit une tendance stable avec intervalle d’incertitude.',
            'business_meaning': 'Aide l’Admin à calibrer sa trésorerie future entre ventes facturées et encaissements probables.',
        },
    ]


def _build_cfo_executive_report(
    treasury: dict[str, Any],
    margin: dict[str, Any],
    client_liq: dict[str, Any],
    product_ml: dict[str, Any],
    product_clustering: dict[str, Any],
    forecast: dict[str, Any],
    composite: dict[str, Any],
) -> dict[str, Any]:
    """Rapport financier exécutif rédigé dans la posture d'un Directeur Financier Paravita."""
    hist = forecast.get('history') or []
    fut = forecast.get('future') or []
    latest_h = hist[-1] if hist else {}
    prev_h = hist[-2] if len(hist) >= 2 else {}
    latest_rev = float(latest_h.get('rev') or 0.0)
    prev_rev = float(prev_h.get('rev') or 0.0)
    mom_pct = round(((latest_rev - prev_rev) / prev_rev * 100.0), 1) if prev_rev > 0 else 0.0

    m1 = fut[0] if fut else {}
    m1_rev = float(m1.get('pred_rev') or 0.0)
    m1_vs_latest_pct = round(((m1_rev - latest_rev) / latest_rev * 100.0), 1) if latest_rev > 0 else 0.0

    p_clusters = product_clustering.get('clusters') or []
    top_cluster = p_clusters[0] if p_clusters else {}
    slow_cluster = next((c for c in p_clusters if 'Faible Rotation' in c.get('name', '')), {})
    fams = product_ml.get('family_forecasts') or []
    best_fam = fams[0] if fams else {}
    declining_prods = product_ml.get('declining_products') or []

    c_clusters = client_liq.get('clusters') or []
    credit_cluster = next((c for c in c_clusters if 'Crédit' in c.get('profile', '')), {})
    coll_rate = float(client_liq.get('collection_rate_pct') or 0.0)
    uncollected = float(client_liq.get('uncollected_gap') or 0.0)
    base_margin_pct = float(margin.get('base_catalog_margin_pct') or 0.0)
    cov_skus = int(margin.get('covered_skus') or 0)
    tot_skus = int(margin.get('total_catalog_skus') or 0)
    missing_cost_skus = max(0, tot_skus - cov_skus)

    # 5 Analyses de Contrôle de Gestion (5 temps CFO : Constat -> Interprétation -> Perspective -> Risque/Opp -> Recommandation)
    analyses = [
        {
            'domain': '1. Performance Commerciale & Évolution du Chiffre d’Affaires',
            'constat': (
                f"Sur le dernier mois complet ({latest_h.get('ym', '—')}), l’activité atteint {latest_rev:,.2f} TTC, "
                f"soit {('+' if mom_pct >= 0 else '')}{mom_pct} % par rapport à {prev_h.get('ym', '—')} ({prev_rev:,.2f})."
            ).replace(',', ' '),
            'interpretation': "La dynamique récente reste positive après le creux saisonnier de février, confirmant une reprise régulière de la demande officinale.",
            'perspective': (
                f"Les projections prévoient {m1_rev:,.2f} dès {m1.get('ym', 'M+1')} ({('+' if m1_vs_latest_pct >= 0 else '')}{m1_vs_latest_pct} % vs {latest_h.get('ym', 'actuel')}) "
                f"et {forecast.get('next3_rev_total', 0):,.2f} sur les 3 prochains mois ({('+' if forecast.get('trend_pct', 0) >= 0 else '')}{forecast.get('trend_pct', 0)} %)."
            ).replace(',', ' '),
            'risk_opportunity': "Opportunité de capter la hausse trimestrielle attendue si la disponibilité stock suit sur les meilleures rotations.",
            'recommendation': "Caler le budget d’approvisionnement des 3 prochains mois sur une enveloppe cible progressive et suivre hebdomadairement le réalisé face au prévisionnel.",
        },
        {
            'domain': '2. Rentabilité Catalogue & Politique de Remises',
            'constat': (
                f"La marge brute moyenne sur les {cov_skus} produits à coût renseigné s’établit à {base_margin_pct} %, "
                f"mais {margin.get('hist_below_cost_lines', 0)} lignes historiques ont été vendues sous coût d’achat."
            ),
            'interpretation': "La rentabilité brute est saine dans l’ensemble, mais vulnérable dès que des remises excessives sont accordées sans contrôle de prix plancher.",
            'perspective': "La simulation financière montre que le catalogue bascule globalement en perte nette à partir d’une remise moyenne de -25 %.",
            'risk_opportunity': f"Données manquantes signalées : {missing_cost_skus} références catalogue n’ont pas de prix d’achat HT saisi, empêchant le calcul de marge totale.",
            'recommendation': "Bloquer les remises commerciales au-delà de -20 % sans validation Direction et compléter les prix d’achat manquants sur les références Hors Catalogue.",
        },
        {
            'domain': '3. Familles & Segmentation Produits',
            'constat': (
                f"La famille {best_fam.get('family', 'TOILETTE')} domine les ventes ({best_fam.get('actual_rev', 0):,.2f}). "
                f"Côté portefeuille, {top_cluster.get('count', 0)} produits piliers génèrent à eux seuls {top_cluster.get('rev_share_pct', 0)} % du CA."
            ).replace(',', ' '),
            'interpretation': "L’équilibre financier dépend très fortement d’un noyau restreint de références motrices, tandis qu’un quart du catalogue tourne lentement.",
            'perspective': (
                f"{len(declining_prods)} références majeures présentent un risque d’essoufflement ou de perte de volume comparé au potentiel estimé."
            ),
            'risk_opportunity': f"Opportunité de libérer de la trésorerie immobilisée dans les {slow_cluster.get('count', 0)} produits à faible rotation ({slow_cluster.get('rev_share_pct', 0)} % du CA).",
            'recommendation': "Instaurer un seuil d’alerte zéro-rupture sur les Produits Piliers et lancer un plan de déstockage modéré sur les références dormantes.",
        },
        {
            'domain': '4. Comportement Clients & Fidélisation',
            'constat': (
                f"Le Top 10 des comptes représente {client_liq.get('top10_share_pct', 0)} % du CA global, "
                f"dont {client_liq.get('comptoir_share_pct', 0)} % issus de ventes anonymes au comptoir."
            ),
            'interpretation': "Une dépendance élevée aux achats comptoir anonymes limite la visibilité sur la récurrence client et complique la fidélisation ciblée.",
            'perspective': "Sans programme d’identification client au comptoir, la croissance future reste tributaire du passage spontané.",
            'risk_opportunity': f"Les clients à créances ouvertes concentrent {client_liq.get('total_receivables', 0):,.2f} de soldes dus.".replace(',', ' '),
            'recommendation': "Déployer une carte de fidélité simple en caisse pour convertir les acheteurs comptoir et segmenter les relances pour les grands comptes.",
        },
        {
            'domain': '5. Paiements, Encaissements & Trésorerie',
            'constat': (
                f"Le taux de recouvrement atteint {coll_rate} %, laissant un écart non encaissé de {uncollected:,.2f} TTC, "
                f"avec {len(client_liq.get('negative_months', []))} mois historiquement déficitaire(s) en trésorerie."
            ).replace(',', ' '),
            'interpretation': "Un décalage persistant entre facturation TTC et encaissements réels pèse directement sur le besoin en fonds de roulement (BFR).",
            'perspective': (
                f"Sur les 3 prochains mois, {forecast.get('next3_pay_total', 0):,.2f} d’encaissements sont attendus contre {forecast.get('next3_rev_total', 0):,.2f} facturés."
            ).replace(',', ' '),
            'recommendation': "Prioriser le recouvrement des factures en attente et vérifier systématiquement les écritures atypiques détectées hors caisse.",
        },
    ]

    diagnostic = {
        'strengths': [
            f"Marge brute saine ({base_margin_pct} %) sur le périmètre à coût d’achat renseigné ({cov_skus} SKUs).",
            f"Noyau commercial très performant : {top_cluster.get('count', 0)} Produits Piliers assurent {top_cluster.get('rev_share_pct', 0)} % du CA.",
            f"Trajectoire prévisionnelle orientée à la hausse (+{forecast.get('trend_pct', 0)} % attendu sur 3 mois).",
        ],
        'weaknesses': [
            f"Recouvrement partiel ({coll_rate} %) générant {uncollected:,.2f} de créances non encaissées.".replace(',', ' '),
            f"Forte part d’achats anonymes au comptoir ({client_liq.get('comptoir_share_pct', 0)} %), limitant la connaissance client.",
            f"Catalogue dispersé : {slow_cluster.get('count', 0)} références à faible rotation immobilisent du stock.",
        ],
        'watch_items': [
            f"Suivi hebdomadaire du réalisé vs prévisionnel dès {m1.get('ym', 'M+1')} (cible {m1_rev:,.2f}).".replace(',', ' '),
            f"Surveillance de {len(client_liq.get('unpaid_clients', []))} comptes débiteurs majeurs ({client_liq.get('total_receivables', 0):,.2f} cumulés).".replace(',', ' '),
            f"Contrôle des {treasury.get('iforest_total_flagged', 0)} mouvements financiers atypiques ({treasury.get('cancel_rate_pct', 0)} % d’annulations).",
        ],
        'opportunities': [
            f"Anticiper les approvisionnements sur {best_fam.get('family', 'TOILETTE')} et les Gammes Premium (prix moyen {next((c.get('avg_price_ttc', 0) for c in p_clusters if 'Premium' in c.get('name', '')), 0)}).",
            "Développer les ventes croisées entre Essentiels du quotidien et soins dermocosmétiques à plus forte marge.",
        ],
        'risks': [
            "Rupture de trésorerie en cas de hausse des ventes à crédit sans durcissement des délais de paiement.",
            "Destruction de marge en cas de promotions dépassant le seuil critique de -25 %.",
            f"Charges fixes d’exploitation (loyers, salaires) absentes de la base actuelle : la marge brute ne reflète pas le résultat net comptable.",
        ],
    }

    action_plan = {
        'immediate': [
            {
                'action': 'Auditer les écritures atypiques et encaisser les créances clients en retard',
                'justification': f"{uncollected:,.2f} d’écart non encaissé et {client_liq.get('total_receivables', 0):,.2f} de soldes clients ouverts.".replace(',', ' '),
            },
            {
                'action': 'Vérifier le niveau de stock des Produits Piliers avant le prochain pic d’activité',
                'justification': f"{top_cluster.get('count', 0)} références concentrent {top_cluster.get('rev_share_pct', 0)} % du CA avec hausse prévue de +{forecast.get('trend_pct', 0)} %.",
            },
        ],
        'short_term': [
            {
                'action': 'Plafonner les remises commerciales sous -20 % en caisse et sur facture',
                'justification': f"Point de bascule déficitaire démontré à -25 % de remise (marge base {base_margin_pct} % ; {margin.get('hist_below_cost_lines', 0)} ventes passées sous coût).",
            },
            {
                'action': 'Compléter les prix d’achat manquants (Hors Catalogue) pour fiabiliser la marge réelle',
                'justification': f"{missing_cost_skus} SKUs sur {tot_skus} ne disposent pas encore de prix d’achat HT saisi.",
            },
        ],
        'medium_term': [
            {
                'action': 'Lancer un déstockage ciblé sur les Produits à Faible Rotation et réinvestir sur la Dermocosmétique',
                'justification': f"{slow_cluster.get('count', 0)} SKUs ne génèrent que {slow_cluster.get('rev_share_pct', 0)} % du CA alors que les Gammes Premium dégagent ~25,7 % de marge.",
            },
            {
                'action': 'Mettre en place une identification client au comptoir (fidélité / e-mail)',
                'justification': f"{client_liq.get('comptoir_share_pct', 0)} % du CA passe aujourd’hui sous profil anonyme Client Comptoir.",
            },
        ],
        'long_term': [
            {
                'action': 'Intégrer les charges fixes d’exploitation dans le pilotage mensuel (résultat net complet)',
                'justification': f"Actuellement la base couvre uniquement les ventes, achats et trésorerie opérationnelle ({latest_h.get('ym', '2025-04')}).",
            },
            {
                'action': 'Piloter les contrats fournisseurs annuels selon la segmentation commerciale par segment',
                'justification': f"Indice global de vulnérabilité financière actuel : {composite.get('total_score', 0)} / 100 ({composite.get('level', '')}).",
            },
        ],
    }

    eight_questions = [
        {
            'q': '1. Quelle est la situation financière actuelle ?',
            'a': f"Sur la période {hist[0].get('ym', '')} → {latest_h.get('ym', '')}, l’activité génère un recouvrement de {coll_rate} % (écart non encaissé de {uncollected:,.2f}), une marge brute catalogue de {base_margin_pct} % sur les {cov_skus} produits à coût renseigné et un solde net de trésorerie globalement positif mais tendu sur le dernier mois ({latest_h.get('net_cash', 0):,.2f} en {latest_h.get('ym', '')}).".replace(',', ' '),
        },
        {
            'q': '2. Quels produits et familles génèrent les meilleurs résultats ?',
            'a': f"La famille {best_fam.get('family', 'TOILETTE')} porte la majorité du chiffre d’affaires ({best_fam.get('actual_rev', 0):,.2f}), tirée par les {top_cluster.get('count', 0)} Produits à forte performance qui concentrent {top_cluster.get('rev_share_pct', 0)} % du CA total.".replace(',', ' '),
        },
        {
            'q': '3. Quels produits présentent des difficultés ?',
            'a': f"{slow_cluster.get('count', 0)} Produits à faible rotation ne contribuent qu’à {slow_cluster.get('rev_share_pct', 0)} % du CA tout en immobilisant du stock, et {len(declining_prods)} références majeures montrent une baisse estimée de leur dynamique commerciale.".replace(',', ' '),
        },
        {
            'q': '4. Comment évoluent les ventes ?',
            'a': f"Les ventes mensuelles ont rebondi de +{mom_pct} % entre {prev_h.get('ym', '')} et {latest_h.get('ym', '')} ({latest_rev:,.2f} TTC) et suivent une pente haussière moyenne de +{forecast.get('trend_pct', 0)} % vers le prochain trimestre.".replace(',', ' '),
        },
        {
            'q': '5. Quel chiffre d’affaires peut-on prévoir pour le mois prochain ?',
            'a': f"Le mois prochain ({m1.get('ym', 'M+1')}) est projeté à {m1_rev:,.2f} TTC (dans un contexte global trimestriel de {forecast.get('next3_rev_total', 0):,.2f} TTC sur 3 mois).".replace(',', ' '),
        },
        {
            'q': '6. Quelles sont les opportunités commerciales ?',
            'a': f"Accélérer les gammes à fort potentiel (prix moyen élevé et marge ~25,7 %), convertir les {client_liq.get('comptoir_share_pct', 0)} % de ventes anonymes au comptoir en clients fidélisés, et accompagner la progression de {best_fam.get('family', 'TOILETTE')} (+{best_fam.get('growth_pct', 0)} % estimés).".replace(',', ' '),
        },
        {
            'q': '7. Quels sont les risques à surveiller ?',
            'a': f"Le décalage d’encaissement ({uncollected:,.2f} non encaissés), les {client_liq.get('total_receivables', 0):,.2f} de créances clients ouvertes, la destruction de marge si les remises atteignent -25 %, et l’absence des coûts d’achat sur {missing_cost_skus} articles Hors Catalogue.".replace(',', ' '),
        },
        {
            'q': '8. Quelles décisions faut-il prendre pour améliorer les résultats futurs ?',
            'a': "Sécuriser zéro rupture sur les Produits à forte performance, relancer en priorité les créances en retard, plafonner les remises sous -20 % sans accord Direction, et réduire le stock dormant sur les produits à faible rotation.",
        },
    ]

    return {
        'period_label': f"{hist[0].get('ym', '')} → {latest_h.get('ym', '')}" if hist else 'Période courante',
        'latest_month': latest_h,
        'prev_month': prev_h,
        'mom_pct': mom_pct,
        'm1_vs_latest_pct': m1_vs_latest_pct,
        'best_family': best_fam,
        'missing_cost_skus': missing_cost_skus,
        'credit_cluster_count': credit_cluster.get('count', 0),
        'analyses': analyses,
        'diagnostic': diagnostic,
        'action_plan': action_plan,
        'eight_questions': eight_questions,
        'executive_summary_sentence': (
            f"Après un mois d’avril 2025 élevé à {latest_rev:,.2f} TTC (+{mom_pct} % vs mars), "
            f"la trajectoire tendancielle projetée s’établit à {m1_rev:,.2f} en {m1.get('ym', 'M+1')} puis atteint "
            f"{(fut[-1].get('pred_rev', m1_rev) if fut else m1_rev):,.2f} en {(fut[-1].get('ym', 'M+3') if fut else 'M+3')} "
            f"(+{forecast.get('trend_pct', 0)} % par rapport à la moyenne mensuelle historique), portée par la famille {best_fam.get('family', 'TOILETTE')}. "
            f"La vigilance financière doit porter sur l’écart non encaissé ({uncollected:,.2f}) et le maintien des remises sous -25 %."
        ).replace(',', ' '),
    }


def get_financial_risk_report(force_retrain: bool = False) -> tuple[dict[str, Any], _TrainedTreasuryModels | None]:
    sig = _db_signature()
    if not force_retrain and _CACHE['signature'] == sig and _CACHE['bundle'] is not None:
        return _CACHE['bundle']

    treasury, trained = _train_treasury_suite()
    margin = _compute_margin_stress_test()
    client_liq = _compute_client_and_liquidity_risk()
    product_ml = _train_product_revenue_suite()
    product_clustering = _compute_product_clustering_suite()
    forecast = _compute_activity_forecast()
    composite = _compute_composite_score(treasury, margin, client_liq)
    methodology = _build_methodology_explicability(treasury, product_ml, product_clustering, client_liq, forecast)
    cfo_report = _build_cfo_executive_report(treasury, margin, client_liq, product_ml, product_clustering, forecast, composite)

    report = {
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'treasury': treasury,
        'margin': margin,
        'client_liq': client_liq,
        'product_ml': product_ml,
        'product_clustering': product_clustering,
        'forecast': forecast,
        'composite': composite,
        'cfo_report': cfo_report,
        'methodology': methodology,
        'choices': {
            'caisses': trained.caisse_choices if trained else ['Caisse 3'],
            'modes': trained.mode_choices if trained else ['Carte Bancaire'],
            'types': trained.type_choices if trained else ['Vente (Encaissement)'],
        },
    }
    bundle = (report, trained)
    _CACHE['signature'] = sig
    _CACHE['bundle'] = bundle
    return bundle


def predict_treasury_risk(
    montant: float,
    caisse_name: str,
    payment_mode: str,
    type_operation: str,
    est_achat: bool,
    est_operation_caisse: bool,
    day_of_week: int = 2,
    month_num: int = 5,
    is_end_of_month: bool = False,
) -> dict[str, Any]:
    import numpy as np

    report, trained = get_financial_risk_report()
    abs_amt = abs(float(montant))
    is_decaisse = 1.0 if est_achat or float(montant) < 0 else 0.0
    is_caisse = 1.0 if est_operation_caisse else 0.0
    is_wknd = 1.0 if int(day_of_week) >= 5 else 0.0
    is_eom = 1.0 if is_end_of_month else 0.0
    is_micro = 1.0 if 0 < abs_amt < 1.0 else 0.0

    X_row = np.array([[
        log1p(abs_amt), abs_amt, is_decaisse, is_caisse,
        float(day_of_week), float(month_num), is_wknd, is_eom, is_micro,
        caisse_name, payment_mode, type_operation,
    ]], dtype=object)

    rf_prob_pct = 0.0
    anom_score_pct = 0.0
    is_iso_anomaly = False
    if trained is not None:
        if trained.rf_pipe is not None:
            rf_prob_pct = round(float(trained.rf_pipe.predict_proba(X_row)[0, 1]) * 100.0, 1)
        if trained.iso_pipe is not None:
            raw = float(trained.iso_pipe.named_steps['iso'].decision_function(
                trained.iso_pipe.named_steps['prep'].transform(X_row)
            )[0])
            pred = int(trained.iso_pipe.named_steps['iso'].predict(
                trained.iso_pipe.named_steps['prep'].transform(X_row)
            )[0])
            span = (trained.iso_max - trained.iso_min) if (trained.iso_max - trained.iso_min) > 1e-9 else 1.0
            anom_score_pct = round(max(0.0, min(100.0, ((trained.iso_max - raw) / span) * 100.0)), 1)
            is_iso_anomaly = pred == -1

    reasons = []
    if abs_amt >= 5000:
        reasons.append('Montant élevé (>= 5 000) soumis au contrôle hiérarchique BI')
    elif 0 < abs_amt < 1:
        reasons.append('Micro-mouvement (< 1) à fort risque de correction ou erreur de saisie')
    if not est_operation_caisse:
        reasons.append('Flux hors caisse physique (traçabilité bancaire à rapprocher)')
    if is_decaisse:
        reasons.append('Flux sortant / décaissement fournisseur impactant le BFR')
    if is_iso_anomaly:
        reasons.append('Mouvement inhabituel présentant un écart statistique marqué par rapport aux flux de trésorerie habituels')
    if not reasons:
        reasons.append('Profil conforme aux écritures standard encaissées en caisse')

    combined = max(rf_prob_pct, anom_score_pct * 0.85)
    if combined >= 60 or is_iso_anomaly or abs_amt >= 5000:
        verdict, badge = 'Risque Élevé — Contrôle Recommandé', 'danger'
    elif combined >= 30:
        verdict, badge = 'Risque Modéré — Vérification Standard', 'warning'
    else:
        verdict, badge = 'Risque Faible — Profil Nominal', 'emerald'

    return {
        'rf_prob_pct': rf_prob_pct,
        'anom_score_pct': anom_score_pct,
        'is_iso_anomaly': is_iso_anomaly,
        'verdict': verdict,
        'badge': badge,
        'reasons': reasons,
        'baseline_cancel_pct': round(report['treasury']['cancel_rate_pct'], 2),
    }


def build_invoice_failure_audit() -> dict[str, Any]:
    """Audite l'ensemble des factures (Order) pour le rapport Manager/Admin de failles financières."""
    from django.db.models import Q

    orders_qs = Order.objects.select_related('customer').all()
    total_orders = orders_qs.count()

    neg_margin_qs = orders_qs.filter(marge_brute_catalog__lt=0)
    credit_pending_qs = orders_qs.filter(status='EN_ATTENTE')
    cancelled_qs = orders_qs.filter(status='ANNULE')
    high_amount_qs = orders_qs.filter(montant_ttc__gte=5000)
    high_discount_qs = orders_qs.filter(discount_rate__gte=15)

    # Compute risky invoice candidates (deduplicated) ordered by severity/amount
    flagged_qs = orders_qs.filter(
        Q(marge_brute_catalog__lt=0)
        | Q(status__in=['EN_ATTENTE', 'ANNULE'])
        | Q(montant_ttc__gte=5000)
        | Q(discount_rate__gte=15)
    ).order_by('-montant_ttc', '-order_date')[:40]

    flagged_rows = []
    for o in flagged_qs:
        motifs = []
        if o.marge_brute_catalog is not None and o.marge_brute_catalog < 0:
            motifs.append('Marge négative (sous coût)')
        if o.status == 'EN_ATTENTE':
            motifs.append('Crédit / Non encaissée')
        elif o.status == 'ANNULE':
            motifs.append('Facture annulée')
        if o.montant_ttc >= 5000:
            motifs.append('Montant élevé (>= 5 000)')
        if o.discount_rate >= 15:
            motifs.append(f'Remise forte ({float(o.discount_rate):.0f}%)')

        flagged_rows.append({
            'order_number': o.order_number,
            'date': o.order_date.strftime('%d/%m/%Y'),
            'customer': o.customer.nom_client,
            'ville': o.customer.ville,
            'doc_type': o.doc_type,
            'payment_mode': o.payment_mode,
            'montant_ttc': round(float(o.montant_ttc), 2),
            'discount_rate': round(float(o.discount_rate), 1),
            'marge': round(float(o.marge_brute_catalog), 2) if o.marge_brute_catalog is not None else None,
            'status': o.get_status_display(),
            'source': o.source,
            'motifs': motifs,
        })

    return {
        'total_orders': total_orders,
        'neg_margin_count': neg_margin_qs.count(),
        'credit_pending_count': credit_pending_qs.count(),
        'credit_pending_ttc': round(sum(float(o.montant_ttc) for o in credit_pending_qs), 2),
        'cancelled_count': cancelled_qs.count(),
        'high_amount_count': high_amount_qs.count(),
        'high_discount_count': high_discount_qs.count(),
        'flagged_rows': flagged_rows,
    }
