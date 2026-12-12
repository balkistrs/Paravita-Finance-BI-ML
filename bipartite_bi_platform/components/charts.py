"""
Générateurs de spécifications Plotly.js natives (`{'data': [...], 'layout': {...}}`)
100 % interactives sans Matplotlib ni export d'image statique.
Inclut également les coordonnées calculées du réseau pour le rendu SVG interactif
de secours en environnement sans accès CDN.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from analytics.graph_metrics import SnapshotAnalysis, compute_bipartite_layout

COMM_COLORS = [
    '#10B981', '#3B82F6', '#F59E0B', '#EC4899',
    '#8B5CF6', '#06B6D4', '#F97316', '#84CC16',
]

BASE_LAYOUT = {
    'paper_bgcolor': 'rgba(15, 23, 42, 0.0)',
    'plot_bgcolor': 'rgba(15, 23, 42, 0.45)',
    'font': {'family': 'Inter, Segoe UI, system-ui, sans-serif', 'color': '#E2E8F0', 'size': 12},
    'margin': {'l': 46, 'r': 24, 't': 46, 'b': 42},
}


def _empty_spec(msg: str, height: int = 360) -> dict:
    return {
        'data': [],
        'layout': {
            **BASE_LAYOUT,
            'height': height,
            'xaxis': {'visible': False},
            'yaxis': {'visible': False},
            'annotations': [{
                'text': msg, 'x': 0.5, 'y': 0.5, 'xref': 'paper', 'yref': 'paper',
                'showarrow': False, 'font': {'size': 13, 'color': '#94A3B8'},
            }],
        },
    }


def build_bipartite_network_spec(
    sa: SnapshotAnalysis,
    layout_mode: str = 'columns',
    selected_node: Optional[str] = None,
    node_set_filter: str = 'ALL',
) -> tuple[dict, dict]:
    """
    Construit :
    1) La figure Plotly.js (`data`, `layout`) du réseau biparti (2 colonnes ou force-directed)
    2) Un payload géométrique compact (`nodes`, `edges`) pour inspecteur & rendu SVG réactif hors-ligne.
    """
    df = sa.node_metrics_df
    if df.empty or not sa.edges:
        return _empty_spec("Aucun nœud ou arête actif pour ces filtres", 470), {'nodes': [], 'edges': []}

    pos = compute_bipartite_layout(sa, mode=layout_mode)
    metrics_map = df.set_index('node_id').to_dict(orient='index')
    neighbors = (
        set(sa.adj_list.get(selected_node, {}).keys()) | {selected_node}
        if (selected_node and selected_node in sa.adj_list) else None
    )

    norm_x, norm_y, hi_x, hi_y = [], [], [], []
    mid_x, mid_y, mid_txt = [], [], []
    edges_geom = []

    for u, v, w, ev, rel in sa.edges:
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        is_hi = bool(neighbors and (u == selected_node or v == selected_node))
        edges_geom.append({'u': u, 'v': v, 'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1, 'weight': w, 'events': ev, 'relations': rel, 'hi': is_hi or not neighbors})
        if is_hi or not neighbors:
            hi_x.extend([x0, x1, None])
            hi_y.extend([y0, y1, None])
            mid_x.append((x0 + x1) / 2.0)
            mid_y.append((y0 + y1) / 2.0)
            lu = metrics_map.get(u, {}).get('label', u)
            lv = metrics_map.get(v, {}).get('label', v)
            mid_txt.append(f"<b>{lu}</b> ↔ <b>{lv}</b><br>Poids : <b>{w:.1f}</b> · Événements : {ev}<br>Relations : {rel}")
        else:
            norm_x.extend([x0, x1, None])
            norm_y.extend([y0, y1, None])

    traces = []
    if norm_x:
        traces.append({
            'type': 'scatter', 'x': norm_x, 'y': norm_y, 'mode': 'lines',
            'line': {'width': 0.9, 'color': 'rgba(148,163,184,0.14)'},
            'hoverinfo': 'skip', 'showlegend': False,
        })
    if hi_x:
        traces.append({
            'type': 'scatter', 'x': hi_x, 'y': hi_y, 'mode': 'lines',
            'line': {
                'width': 2.2 if neighbors else 1.15,
                'color': 'rgba(16,185,129,0.82)' if neighbors else 'rgba(56,189,248,0.34)',
            },
            'hoverinfo': 'skip', 'showlegend': False,
        })
    if mid_x:
        traces.append({
            'type': 'scatter', 'x': mid_x, 'y': mid_y, 'mode': 'markers',
            'marker': {'size': 7, 'color': 'rgba(0,0,0,0)'},
            'text': mid_txt, 'hovertemplate': '%{text}<extra></extra>', 'showlegend': False,
        })

    max_w = max(float(df['weighted_degree'].max()), 1.0)
    nodes_geom = []
    for nset, sym, lbl_name in [('U', 'circle', 'Ensemble U (Acteurs)'), ('V', 'diamond', 'Ensemble V (Items)')]:
        sub = df[df['node_set'] == nset]
        if sub.empty:
            continue
        xs, ys, sz, cols, ops, htxt, cdata, txts = [], [], [], [], [], [], [], []
        for r in sub.itertuples(index=False):
            x, y = pos[r.node_id]
            dim_set = (node_set_filter in ('U', 'V') and r.node_set != node_set_filter)
            dim_ego = bool(neighbors and r.node_id not in neighbors)
            op = 0.18 if (dim_set or dim_ego) else 0.96
            color = COMM_COLORS[int(r.community_id) % len(COMM_COLORS)]
            size = float(11 + 18 * np.sqrt(r.weighted_degree / max_w))
            xs.append(x)
            ys.append(y)
            sz.append(size)
            cols.append(color)
            ops.append(op)
            cdata.append(r.node_id)
            txts.append(r.label[:18])
            htxt.append(
                f"<b>{r.label}</b> ({r.node_id} · Ensemble {r.node_set})<br>"
                f"Groupe : {r.group_name} · Communauté : <b>C{int(r.community_id) + 1}</b><br>"
                f"Degré : <b>{r.degree}</b> · Poids : <b>{r.weighted_degree:.1f}</b><br>"
                f"Clustering Latapy : <b>{r.clustering_latapy:.3f}</b><br>"
                f"Centralités → Deg: {r.degree_centrality:.3f} · Inter: {r.betweenness_centrality:.3f} · Prox: {r.closeness_centrality:.3f}"
            )
            nodes_geom.append({
                'id': r.node_id, 'label': r.label, 'set': r.node_set, 'x': x, 'y': y,
                'size': size, 'color': color, 'opacity': op, 'community': int(r.community_id) + 1,
                'degree': int(r.degree), 'weight': float(r.weighted_degree),
            })

        show_txt = (layout_mode == 'columns' and len(sub) <= 32)
        traces.append({
            'type': 'scatter',
            'x': xs, 'y': ys,
            'mode': 'markers+text' if show_txt else 'markers',
            'name': lbl_name,
            'marker': {
                'symbol': sym, 'size': sz, 'color': cols, 'opacity': ops,
                'line': {
                    'width': [3 if nid == selected_node else 1.2 for nid in cdata],
                    'color': ['#FBBF24' if nid == selected_node else '#0F172A' for nid in cdata],
                },
            },
            'text': txts if show_txt else None,
            'textposition': 'middle left' if nset == 'U' else 'middle right',
            'textfont': {'size': 9.5, 'color': '#CBD5E1'},
            'customdata': cdata,
            'hovertext': htxt,
            'hovertemplate': '%{hovertext}<extra></extra>',
        })

    ann = []
    if layout_mode == 'columns':
        ann = [
            {'x': -1.0, 'y': 1.13, 'text': '<b>Ensemble U</b>', 'showarrow': False, 'font': {'color': '#34D399', 'size': 13}},
            {'x': 1.0, 'y': 1.13, 'text': '<b>Ensemble V</b>', 'showarrow': False, 'font': {'color': '#38BDF8', 'size': 13}},
        ]

    title_extra = f" · Focus : {metrics_map[selected_node]['label']}" if (selected_node and selected_node in metrics_map) else ""
    spec = {
        'data': traces,
        'layout': {
            **BASE_LAYOUT,
            'height': 475,
            'dragmode': 'pan',
            'hovermode': 'closest',
            'title': {'text': f"Graphe Biparti G = (U ∪ V, E) — Communautés Barber{title_extra}", 'font': {'size': 14}},
            'legend': {'orientation': 'h', 'y': 1.08, 'x': 0.0, 'bgcolor': 'rgba(0,0,0,0)'},
            'xaxis': {'range': [-1.62, 1.62] if layout_mode == 'columns' else None, 'showgrid': False, 'zeroline': False, 'showticklabels': False},
            'yaxis': {'showgrid': False, 'zeroline': False, 'showticklabels': False},
            'annotations': ann,
        },
    }
    return spec, {'nodes': nodes_geom, 'edges': edges_geom, 'layout': layout_mode}


def build_temporal_evolution_spec(timeline_df: pd.DataFrame, current_period: str) -> dict:
    if timeline_df.empty:
        return _empty_spec("Aucune série temporelle disponible")

    x = timeline_df['period_key'].tolist()

    def _safe_list(col: str, mult: float = 1.0):
        return [None if pd.isna(v) else round(float(v) * mult, 4) for v in timeline_df[col]]

    shapes = []
    if current_period in x:
        shapes.append({
            'type': 'line', 'x0': current_period, 'x1': current_period,
            'y0': 0, 'y1': 1, 'xref': 'x', 'yref': 'paper',
            'line': {'color': '#FBBF24', 'width': 2, 'dash': 'dash'},
        })

    return {
        'data': [
            {'type': 'scatter', 'x': x, 'y': _safe_list('barber_modularity'), 'name': 'Modularité Barber Q_B', 'mode': 'lines+markers', 'line': {'color': '#10B981', 'width': 2.5}, 'xaxis': 'x', 'yaxis': 'y'},
            {'type': 'scatter', 'x': x, 'y': _safe_list('avg_clustering_bipartite'), 'name': 'Clustering Biparti', 'mode': 'lines+markers', 'line': {'color': '#38BDF8', 'width': 2.2}, 'xaxis': 'x', 'yaxis': 'y'},
            {'type': 'scatter', 'x': x, 'y': _safe_list('density'), 'name': 'Densité Bipartie', 'mode': 'lines+markers', 'line': {'color': '#F59E0B', 'width': 2, 'dash': 'dot'}, 'xaxis': 'x', 'yaxis': 'y'},
            {'type': 'scatter', 'x': x, 'y': _safe_list('community_stability_ari'), 'name': 'Stabilité ARI', 'mode': 'lines+markers', 'line': {'color': '#A78BFA', 'width': 2.4}, 'xaxis': 'x', 'yaxis': 'y'},
            {'type': 'bar', 'x': x, 'y': _safe_list('edges_appeared'), 'name': 'Liens Apparus (+)', 'marker': {'color': 'rgba(16,185,129,0.8)'}, 'xaxis': 'x2', 'yaxis': 'y2'},
            {'type': 'bar', 'x': x, 'y': [-abs(v) if v is not None else 0 for v in _safe_list('edges_disappeared')], 'name': 'Liens Disparus (-)', 'marker': {'color': 'rgba(244,63,94,0.8)'}, 'xaxis': 'x2', 'yaxis': 'y2'},
            {'type': 'scatter', 'x': x, 'y': _safe_list('edge_persistence_jaccard', 100.0), 'name': 'Persistance Jaccard (%)', 'mode': 'lines+markers', 'line': {'color': '#FBBF24', 'width': 2}, 'xaxis': 'x2', 'yaxis': 'y2'},
        ],
        'layout': {
            **BASE_LAYOUT,
            'height': 430,
            'barmode': 'relative',
            'hovermode': 'x unified',
            'grid': {'rows': 2, 'columns': 1, 'pattern': 'coupled', 'roworder': 'top to bottom'},
            'yaxis': {'domain': [0.55, 1.0], 'title': 'Score [0..1]', 'gridcolor': 'rgba(148,163,184,0.12)'},
            'yaxis2': {'domain': [0.0, 0.44], 'title': 'Liens / %', 'gridcolor': 'rgba(148,163,184,0.12)'},
            'xaxis': {'showticklabels': False, 'anchor': 'y'},
            'xaxis2': {'anchor': 'y2'},
            'shapes': shapes,
            'legend': {'orientation': 'h', 'y': 1.13, 'x': 0.0, 'font': {'size': 10.5}},
            'title': {'text': "Évolution Temporelle : Topologie, Stabilité ARI & Turn-Over des Liens", 'font': {'size': 13.5}},
        },
    }


def build_adjacency_heatmap_spec(sa: SnapshotAnalysis) -> dict:
    df = sa.node_metrics_df
    if df.empty or not sa.edges:
        return _empty_spec("Matrice d'adjacence vide pour ce filtre")

    u_df = df[df['node_set'] == 'U'].sort_values(['community_id', 'weighted_degree'], ascending=[True, False])
    v_df = df[df['node_set'] == 'V'].sort_values(['community_id', 'weighted_degree'], ascending=[True, False])
    u_ids = u_df['node_id'].tolist()
    v_ids = v_df['node_id'].tolist()
    u_lbls = [f"{r.label[:16]} [C{int(r.community_id)+1}]" for r in u_df.itertuples(index=False)]
    v_lbls = [f"{r.label[:16]} [C{int(r.community_id)+1}]" for r in v_df.itertuples(index=False)]

    z = np.zeros((len(u_ids), len(v_ids)), dtype=float)
    up, vp = {u: i for i, u in enumerate(u_ids)}, {v: j for j, v in enumerate(v_ids)}
    for u, v, w, _, _ in sa.edges:
        if u in up and v in vp:
            z[up[u], vp[v]] = round(float(w), 2)

    return {
        'data': [{
            'type': 'heatmap',
            'z': z.tolist(),
            'x': v_lbls,
            'y': u_lbls,
            'colorscale': [[0.0, '#0F172A'], [0.01, '#064E3B'], [0.5, '#10B981'], [1.0, '#38BDF8']],
            'colorbar': {'title': 'Poids', 'thickness': 12},
            'hovertemplate': 'U : %{y}<br>V : %{x}<br>Poids : <b>%{z:.2f}</b><extra></extra>',
        }],
        'layout': {
            **BASE_LAYOUT,
            'height': 390,
            'margin': {'l': 115, 'r': 24, 't': 46, 'b': 85},
            'title': {'text': "Matrice d'Adjacence Pondérée (ordonnée par Communautés Barber)", 'font': {'size': 13.5}},
            'xaxis': {'tickangle': -35, 'tickfont': {'size': 9.5}},
            'yaxis': {'autorange': 'reversed', 'tickfont': {'size': 9.5}},
        },
    }


def build_degree_and_topk_specs(
    sa: SnapshotAnalysis,
    centrality_metric: str = 'weighted_degree',
    node_set_filter: str = 'ALL',
    top_k: int = 12,
) -> tuple[dict, dict]:
    df = sa.node_metrics_df
    if df.empty:
        return _empty_spec("Aucune distribution de degrés"), _empty_spec("Aucun Top-K disponible")

    deg_traces = []
    for nset, lbl, col in [('U', 'Ensemble U', '#10B981'), ('V', 'Ensemble V', '#38BDF8')]:
        sub = df[df['node_set'] == nset]
        if not sub.empty:
            deg_traces.append({
                'type': 'histogram', 'x': sub['degree'].astype(int).tolist(),
                'name': lbl, 'marker': {'color': col}, 'opacity': 0.72, 'nbinsx': 12,
                'hovertemplate': 'Degré %{x} : <b>%{y}</b> nœuds<extra></extra>',
            })

    fig_deg = {
        'data': deg_traces,
        'layout': {
            **BASE_LAYOUT,
            'height': 345,
            'barmode': 'overlay',
            'title': {'text': "Distribution des Degrés (k) : U vs V", 'font': {'size': 13.5}},
            'xaxis': {'title': "Degré du nœud (voisins)", 'gridcolor': 'rgba(148,163,184,0.12)'},
            'yaxis': {'title': "Nombre de nœuds", 'gridcolor': 'rgba(148,163,184,0.12)'},
            'legend': {'orientation': 'h', 'y': 1.09, 'x': 0.0},
        },
    }

    valid_col = centrality_metric if centrality_metric in df.columns else 'weighted_degree'
    sub_top = df if node_set_filter == 'ALL' else df[df['node_set'] == node_set_filter]
    sub_top = sub_top.sort_values(valid_col, ascending=False).head(top_k).iloc[::-1]

    metric_labels = {
        'degree': 'Degré brut (k)',
        'weighted_degree': 'Degré pondéré (Σ poids)',
        'degree_centrality': 'Centralité de degré biparti',
        'betweenness_centrality': "Centralité d'intermédiarité",
        'closeness_centrality': 'Centralité de proximité',
        'clustering_latapy': 'Clustering biparti (Latapy)',
    }

    fig_top = {
        'data': [{
            'type': 'bar',
            'x': [round(float(v), 4) for v in sub_top[valid_col]],
            'y': [f"[{r.node_set}] {r.label[:20]}" for r in sub_top.itertuples(index=False)],
            'orientation': 'h',
            'marker': {'color': [COMM_COLORS[int(c) % len(COMM_COLORS)] for c in sub_top['community_id']]},
            'customdata': sub_top['node_id'].tolist(),
            'text': [f"{v:.3f}" if v < 5 else f"{v:.1f}" for v in sub_top[valid_col]],
            'textposition': 'auto',
            'hovertemplate': '<b>%{y}</b><br>' + metric_labels.get(valid_col, valid_col) + ' : <b>%{x:.4f}</b><extra></extra>',
        }],
        'layout': {
            **BASE_LAYOUT,
            'height': 345,
            'margin': {'l': 140, 'r': 24, 't': 46, 'b': 42},
            'title': {'text': f"Top-{top_k} Nœuds · {metric_labels.get(valid_col, valid_col)}", 'font': {'size': 13.5}},
            'xaxis': {'title': metric_labels.get(valid_col, valid_col), 'gridcolor': 'rgba(148,163,184,0.12)'},
        },
    }
    return fig_deg, fig_top


def build_sankey_spec(trans_df: pd.DataFrame, max_periods: int = 4) -> dict:
    if trans_df.empty:
        return _empty_spec("Pas assez de transitions temporelles pour le diagramme de Sankey")

    periods = sorted(set(trans_df['period_from']) | set(trans_df['period_to']))
    if len(periods) > max_periods:
        kept = set(periods[-max_periods:])
        sub = trans_df[trans_df['period_from'].isin(kept) & trans_df['period_to'].isin(kept)].copy()
    else:
        sub = trans_df.copy()

    if sub.empty:
        return _empty_spec("Aucune transition sur la fenêtre récente")

    nodes_keys = sorted(set(zip(sub['period_from'], sub['comm_from'])) | set(zip(sub['period_to'], sub['comm_to'])))
    node_idx = {k: i for i, k in enumerate(nodes_keys)}

    return {
        'data': [{
            'type': 'sankey',
            'arrangement': 'snap',
            'node': {
                'pad': 14, 'thickness': 18,
                'line': {'color': '#0F172A', 'width': 0.8},
                'label': [f"{p} · C{int(c) + 1}" for p, c in nodes_keys],
                'color': [COMM_COLORS[int(c) % len(COMM_COLORS)] for _, c in nodes_keys],
            },
            'link': {
                'source': [node_idx[(r.period_from, r.comm_from)] for r in sub.itertuples(index=False)],
                'target': [node_idx[(r.period_to, r.comm_to)] for r in sub.itertuples(index=False)],
                'value': [int(r.shared_nodes) for r in sub.itertuples(index=False)],
                'color': [
                    'rgba(16, 185, 129, 0.35)' if r.comm_from == r.comm_to else 'rgba(245, 158, 11, 0.42)'
                    for r in sub.itertuples(index=False)
                ],
                'hovertemplate': '%{source.label} → %{target.label}<br>Nœuds communs : <b>%{value}</b><extra></extra>',
            },
        }],
        'layout': {
            **BASE_LAYOUT,
            'height': 390,
            'title': {'text': "Diagramme de Sankey : Flux & Stabilité des Communautés entre Périodes", 'font': {'size': 13.5}},
        },
    }
