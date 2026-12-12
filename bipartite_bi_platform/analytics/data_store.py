"""
Couche d'accès aux données BI et cache mémoire haute performance (`lru_cache`).
Lit le Star Schema `data/bipartite_dw.sqlite` (agrégations pré-calculées par ETL)
et recalcule à la volée avec mise en cache lorsqu'un filtre croisé est actif.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import sqlite3
from typing import Tuple

import pandas as pd

from analytics.graph_metrics import SnapshotAnalysis, analyze_snapshot, build_bipartite_graph

BASE_DIR = Path(__file__).resolve().parent.parent
DW_PATH = BASE_DIR / 'data' / 'bipartite_dw.sqlite'


@lru_cache(maxsize=16)
def get_dimensions(db_path_str: str = str(DW_PATH)) -> dict:
    conn = sqlite3.connect(db_path_str)
    dim_time = pd.read_sql_query("SELECT * FROM dim_time ORDER BY granularity, period_order", conn)
    dim_u = pd.read_sql_query("SELECT * FROM dim_node_u", conn)
    dim_v = pd.read_sql_query("SELECT * FROM dim_node_v", conn)
    dim_rel = pd.read_sql_query("SELECT * FROM dim_relation ORDER BY relation_type", conn)
    conn.close()
    return {
        'dim_time': dim_time,
        'dim_u': dim_u,
        'dim_v': dim_v,
        'dim_rel': dim_rel,
        'u_labels': dict(zip(dim_u['u_id'], dim_u['label'])),
        'u_groups': dict(zip(dim_u['u_id'], dim_u['group_name'])),
        'v_labels': dict(zip(dim_v['v_id'], dim_v['label'])),
        'v_groups': dict(zip(dim_v['v_id'], dim_v['group_name'])),
    }


@lru_cache(maxsize=64)
def get_snapshot_timeline(granularity: str, db_path_str: str = str(DW_PATH)) -> pd.DataFrame:
    conn = sqlite3.connect(db_path_str)
    df = pd.read_sql_query(
        "SELECT * FROM fact_snapshot_metrics WHERE granularity = ? ORDER BY period_order",
        conn, params=(granularity,),
    )
    conn.close()
    return df


@lru_cache(maxsize=64)
def get_community_transitions(granularity: str, db_path_str: str = str(DW_PATH)) -> pd.DataFrame:
    conn = sqlite3.connect(db_path_str)
    df = pd.read_sql_query(
        "SELECT * FROM fact_community_transitions WHERE granularity = ? ORDER BY period_from, comm_from, comm_to",
        conn, params=(granularity,),
    )
    conn.close()
    return df


@lru_cache(maxsize=256)
def get_filtered_snapshot(
    granularity: str,
    period_key: str,
    relations_tuple: Tuple[str, ...],
    min_weight: float,
    db_path_str: str = str(DW_PATH),
) -> dict:
    """
    Sert instantanément les métriques pré-calculées SQL si aucun sous-filtre n'est actif,
    sinon recalcule et met en cache LRU le sous-graphe filtré par relation et seuil de poids.
    """
    dims = get_dimensions(db_path_str)
    all_rels = tuple(sorted(dims['dim_rel']['relation_type'].tolist()))
    is_unfiltered = (tuple(sorted(relations_tuple)) == all_rels) and (float(min_weight) <= 0.0)

    conn = sqlite3.connect(db_path_str)
    edges_df = pd.read_sql_query(
        "SELECT u_id, v_id, relation_type, weight_sum, event_count, weight_norm "
        "FROM fact_bipartite_edges WHERE granularity = ? AND period_key = ?",
        conn, params=(granularity, period_key),
    )

    if is_unfiltered:
        snap_row = pd.read_sql_query(
            "SELECT * FROM fact_snapshot_metrics WHERE granularity = ? AND period_key = ?",
            conn, params=(granularity, period_key),
        )
        node_df = pd.read_sql_query(
            "SELECT * FROM fact_node_metrics WHERE granularity = ? AND period_key = ?",
            conn, params=(granularity, period_key),
        )
        conn.close()
        summary = snap_row.iloc[0].to_dict() if not snap_row.empty else {}
        u_nodes, v_nodes, edges, adj_list, node_meta = build_bipartite_graph(
            edges_df, dims['u_labels'], dims['u_groups'], dims['v_labels'], dims['v_groups']
        )
        comm_map = dict(zip(node_df['node_id'], node_df['community_id'])) if not node_df.empty else {}
        sa = SnapshotAnalysis(
            u_nodes=u_nodes, v_nodes=v_nodes, edges=edges, adj_list=adj_list,
            node_meta=node_meta, summary=summary, node_metrics_df=node_df, communities=comm_map,
        )
        return {'analysis': sa, 'edges_df': edges_df, 'from_precomputed': True}

    conn.close()
    if relations_tuple:
        edges_df = edges_df[edges_df['relation_type'].isin(relations_tuple)].copy()
    else:
        edges_df = edges_df.iloc[0:0].copy()

    if not edges_df.empty and float(min_weight) > 0:
        pair_w = edges_df.groupby(['u_id', 'v_id'])['weight_sum'].transform('sum')
        edges_df = edges_df[pair_w >= float(min_weight)].copy()

    sa = analyze_snapshot(edges_df, dims['u_labels'], dims['u_groups'], dims['v_labels'], dims['v_groups'])
    return {'analysis': sa, 'edges_df': edges_df, 'from_precomputed': False}


def clear_bi_caches() -> None:
    get_dimensions.cache_clear()
    get_snapshot_timeline.cache_clear()
    get_community_transitions.cache_clear()
    get_filtered_snapshot.cache_clear()
