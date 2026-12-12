"""
Application web BI interactive — Analyse d'un graphe biparti G = (U ∪ V, E)
et de son évolution temporelle (Flask + WSGI Gunicorn + Star Schema SQLite + Plotly.js).

Points d'entrée :
- GET  /                    : Cockpit BI interactif responsive
- GET  /api/dashboard-data  : Endpoint JSON des visuels Plotly.js, KPIs et table nœuds
- POST /api/rerun-etl       : Ré-exécution reproductible du pipeline ETL & invalidation du cache
- GET  /healthz             : Sonde de santé pour Docker / Cloud Run / Render
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from flask import Flask, jsonify, render_template, request
import pandas as pd

from analytics.data_store import (
    DW_PATH,
    clear_bi_caches,
    get_community_transitions,
    get_dimensions,
    get_filtered_snapshot,
    get_snapshot_timeline,
)
from components.charts import (
    build_adjacency_heatmap_spec,
    build_bipartite_network_spec,
    build_degree_and_topk_specs,
    build_sankey_spec,
    build_temporal_evolution_spec,
)
from etl.pipeline import run_etl_pipeline

# Pré-calcul ETL automatique si le Data Warehouse SQLite n'est pas encore initialisé
if not Path(DW_PATH).exists():
    run_etl_pipeline()

app = Flask(__name__, static_folder='assets', template_folder='templates')
server = app  # Compatibilité Gunicorn (`gunicorn app:server`)


@app.route('/healthz')
def healthz():
    return jsonify({'status': 'ok', 'dw_exists': Path(DW_PATH).exists()}), 200


@app.route('/')
def index():
    dims = get_dimensions()
    rels = dims['dim_rel']['relation_type'].tolist()
    tl_week = get_snapshot_timeline('week')
    return render_template(
        'dashboard.html',
        relations=rels,
        default_granularity='week',
        initial_periods=tl_week['period_key'].tolist(),
    )


def build_dashboard_payload(
    granularity: str = 'week',
    period_idx: Optional[int] = None,
    period_key_req: Optional[str] = None,
    layout_mode: str = 'columns',
    node_set_filter: str = 'ALL',
    relations: Optional[List[str]] = None,
    min_weight: float = 0.0,
    centrality_metric: str = 'weighted_degree',
    selected_node: Optional[str] = None,
) -> dict:
    """Construit l'ensemble des KPIs, figures Plotly.js et détails du nœud pour un état de filtres."""
    gran = granularity if granularity in ('day', 'week', 'month') else 'week'
    dims = get_dimensions()
    all_rels = dims['dim_rel']['relation_type'].tolist()
    active_rels = relations if relations is not None else all_rels

    tl = get_snapshot_timeline(gran)
    periods = tl['period_key'].tolist()
    if not periods:
        return {'error': 'Aucune période trouvée dans le Data Warehouse'}

    if period_key_req and period_key_req in periods:
        safe_idx = periods.index(period_key_req)
    elif period_idx is not None:
        safe_idx = max(0, min(int(period_idx), len(periods) - 1))
    else:
        safe_idx = len(periods) - 1
    period_key = periods[safe_idx]

    snap = get_filtered_snapshot(gran, period_key, tuple(sorted(active_rels)), float(min_weight))
    sa = snap['analysis']
    summary = dict(sa.summary)

    row_tl = tl[tl['period_key'] == period_key].iloc[0].to_dict() if not tl.empty else {}

    def _safe_num(val):
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return None
        return float(val)

    kpis = {
        'period_key': period_key,
        'period_idx': safe_idx,
        'periods': periods,
        'granularity': gran,
        'cache_mode': 'Pré-calculé SQL' if snap.get('from_precomputed') else 'Sous-graphe filtré (LRU)',
        'num_u': int(summary.get('num_u', 0)),
        'num_v': int(summary.get('num_v', 0)),
        'num_edges': int(summary.get('num_edges', 0)),
        'total_weight': float(summary.get('total_weight', 0.0)),
        'density': float(summary.get('density', 0.0)),
        'num_components': int(summary.get('num_components', 0)),
        'giant_comp_ratio': float(summary.get('giant_comp_ratio', 0.0)),
        'avg_clustering_bipartite': float(summary.get('avg_clustering_bipartite', 0.0)),
        'avg_clustering_u': float(summary.get('avg_clustering_u', 0.0)),
        'avg_clustering_v': float(summary.get('avg_clustering_v', 0.0)),
        'barber_modularity': float(summary.get('barber_modularity', 0.0)),
        'proj_u_modularity': float(summary.get('proj_u_modularity', 0.0)),
        'proj_v_modularity': float(summary.get('proj_v_modularity', 0.0)),
        'num_communities': int(summary.get('num_communities', 0)),
        'u_growth_pct': _safe_num(row_tl.get('u_growth_pct')),
        'v_growth_pct': _safe_num(row_tl.get('v_growth_pct')),
        'edge_growth_pct': _safe_num(row_tl.get('edge_growth_pct')),
        'edges_appeared': int(row_tl.get('edges_appeared', 0) or 0),
        'edges_disappeared': int(row_tl.get('edges_disappeared', 0) or 0),
        'edge_persistence_jaccard': float(row_tl.get('edge_persistence_jaccard', 0.0) or 0.0),
        'community_stability_ari': _safe_num(row_tl.get('community_stability_ari')),
    }

    fig_net, net_geom = build_bipartite_network_spec(
        sa, layout_mode=layout_mode, selected_node=selected_node, node_set_filter=node_set_filter
    )
    fig_evo = build_temporal_evolution_spec(tl, period_key)
    fig_deg, fig_top = build_degree_and_topk_specs(
        sa, centrality_metric=centrality_metric, node_set_filter=node_set_filter
    )
    fig_heat = build_adjacency_heatmap_spec(sa)
    fig_sankey = build_sankey_spec(get_community_transitions(gran))

    node_details = None
    node_df = sa.node_metrics_df
    if selected_node and not node_df.empty and selected_node in set(node_df['node_id']):
        rec = node_df[node_df['node_id'] == selected_node].iloc[0].to_dict()
        nbrs = [
            {
                'id': nb,
                'label': sa.node_meta.get(nb, {}).get('label', nb),
                'weight': round(float(d['weight']), 2),
                'relations': d['relations'],
            }
            for nb, d in sa.adj_list.get(selected_node, {}).items()
        ]
        nbrs.sort(key=lambda x: -x['weight'])
        node_details = {**rec, 'neighbors': nbrs[:10]}

    if not node_df.empty:
        tbl_df = node_df if node_set_filter == 'ALL' else node_df[node_df['node_set'] == node_set_filter]
        sort_col = centrality_metric if centrality_metric in tbl_df.columns else 'weighted_degree'
        tbl_df = tbl_df.sort_values(sort_col, ascending=False).head(30)
        table_rows = tbl_df.to_dict(orient='records')
    else:
        table_rows = []

    return {
        'kpis': kpis,
        'charts': {
            'network': fig_net,
            'network_geom': net_geom,
            'evolution': fig_evo,
            'degree_dist': fig_deg,
            'topk': fig_top,
            'heatmap': fig_heat,
            'sankey': fig_sankey,
        },
        'node_details': node_details,
        'table_rows': table_rows,
    }


@app.route('/api/dashboard-data')
def api_dashboard_data():
    gran = request.args.get('granularity', 'week')
    period_idx_raw = request.args.get('period_idx')
    period_idx = int(period_idx_raw) if (period_idx_raw is not None and period_idx_raw.isdigit()) else None
    period_key = request.args.get('period_key')
    layout_mode = request.args.get('layout', 'columns')
    node_set = request.args.get('node_set', 'ALL')
    rels_param = request.args.get('relations')
    rels = [r for r in rels_param.split(',') if r] if rels_param is not None else None
    min_weight = float(request.args.get('min_weight', '0') or '0')
    centrality = request.args.get('centrality', 'weighted_degree')
    selected_node = request.args.get('selected_node') or None

    payload = build_dashboard_payload(
        granularity=gran,
        period_idx=period_idx,
        period_key_req=period_key,
        layout_mode=layout_mode,
        node_set_filter=node_set,
        relations=rels,
        min_weight=min_weight,
        centrality_metric=centrality,
        selected_node=selected_node,
    )
    return jsonify(payload)


@app.route('/api/rerun-etl', methods=['POST'])
def api_rerun_etl():
    stats = run_etl_pipeline(reset_source=True)
    clear_bi_caches()
    return jsonify({'status': 'ok', 'stats': stats})


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '8050'))
    app.run(host='0.0.0.0', port=port, debug=False)
