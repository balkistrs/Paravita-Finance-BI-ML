"""Suite de tests unitaires & d'intégration (`unittest`) pour BiGraph BI."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

import pandas as pd

from analytics.data_store import (
    clear_bi_caches,
    get_community_transitions,
    get_dimensions,
    get_filtered_snapshot,
    get_snapshot_timeline,
)
from analytics.graph_metrics import analyze_snapshot, compute_temporal_delta
from components.charts import (
    build_adjacency_heatmap_spec,
    build_bipartite_network_spec,
    build_degree_and_topk_specs,
    build_sankey_spec,
    build_temporal_evolution_spec,
)
from etl.pipeline import generate_reproducible_events, run_etl_pipeline


class BipartiteBITests(unittest.TestCase):
    def test_no_matplotlib_anywhere(self):
        import ast
        root = Path(__file__).resolve().parent.parent
        for py_file in root.rglob('*.py'):
            if '.venv' in py_file.parts or 'tests' in py_file.parts:
                continue
            tree = ast.parse(py_file.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.lower().startswith('matplotlib'), f"Import matplotlib interdit dans {py_file}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.lower().startswith('matplotlib'), f"Import matplotlib interdit dans {py_file}")

    def test_etl_star_schema_disjointness_and_cleaning(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            csv_path = tmp_dir / 'events.csv'
            db_path = tmp_dir / 'dw_test.sqlite'
            generate_reproducible_events(csv_path, seed=42, days=35)
            stats = run_etl_pipeline(input_csv=csv_path, db_path=db_path)

            self.assertEqual(stats['dropped_rows'], 2)
            self.assertGreater(stats['u_count'], 0)
            self.assertGreater(stats['v_count'], 0)

            conn = sqlite3.connect(str(db_path))
            u_ids = {r[0] for r in conn.execute("SELECT u_id FROM dim_node_u").fetchall()}
            v_ids = {r[0] for r in conn.execute("SELECT v_id FROM dim_node_v").fetchall()}
            self.assertEqual(len(u_ids & v_ids), 0)  # Disjonction stricte U ∩ V = ∅

            snap_cnt = conn.execute("SELECT COUNT(*) FROM fact_snapshot_metrics").fetchone()[0]
            node_cnt = conn.execute("SELECT COUNT(*) FROM fact_node_metrics").fetchone()[0]
            conn.close()
            self.assertGreaterEqual(snap_cnt, 35)
            self.assertGreater(node_cnt, 100)

    def test_bipartite_metrics_barber_latapy_and_evolution(self):
        e1 = pd.DataFrame([
            {'u_id': 'U1', 'v_id': 'V1', 'relation_type': 'Achat', 'weight_sum': 100.0, 'event_count': 2},
            {'u_id': 'U1', 'v_id': 'V2', 'relation_type': 'Achat', 'weight_sum': 90.0, 'event_count': 1},
            {'u_id': 'U2', 'v_id': 'V1', 'relation_type': 'Achat', 'weight_sum': 80.0, 'event_count': 1},
            {'u_id': 'U2', 'v_id': 'V2', 'relation_type': 'Prescription', 'weight_sum': 85.0, 'event_count': 1},
            {'u_id': 'U3', 'v_id': 'V3', 'relation_type': 'Achat', 'weight_sum': 120.0, 'event_count': 2},
            {'u_id': 'U4', 'v_id': 'V3', 'relation_type': 'Achat', 'weight_sum': 110.0, 'event_count': 2},
        ])
        e2 = pd.DataFrame([
            {'u_id': 'U1', 'v_id': 'V1', 'relation_type': 'Achat', 'weight_sum': 100.0, 'event_count': 2},
            {'u_id': 'U2', 'v_id': 'V2', 'relation_type': 'Achat', 'weight_sum': 95.0, 'event_count': 1},
            {'u_id': 'U3', 'v_id': 'V3', 'relation_type': 'Achat', 'weight_sum': 130.0, 'event_count': 2},
            {'u_id': 'U4', 'v_id': 'V1', 'relation_type': 'Prescription', 'weight_sum': 60.0, 'event_count': 1},
        ])

        sa1 = analyze_snapshot(e1)
        sa2 = analyze_snapshot(e2)
        self.assertGreater(sa1.summary['density'], 0.0)
        self.assertLessEqual(sa1.summary['density'], 1.0)
        self.assertGreater(sa1.summary['barber_modularity'], 0.25)
        self.assertGreater(sa1.summary['avg_clustering_bipartite'], 0.0)
        self.assertTrue({
            'degree', 'weighted_degree', 'degree_centrality',
            'betweenness_centrality', 'closeness_centrality', 'clustering_latapy', 'community_id',
        }.issubset(set(sa1.node_metrics_df.columns)))

        delta, trans = compute_temporal_delta(sa1, sa2)
        self.assertEqual(delta['edges_appeared'], 1)
        self.assertEqual(delta['edges_disappeared'], 3)
        self.assertGreaterEqual(delta['edge_persistence_jaccard'], 0.0)
        self.assertIsNotNone(delta['community_stability_ari'])
        self.assertFalse(trans.empty)

    def test_interactive_charts_cache_and_flask_endpoints(self):
        stats = run_etl_pipeline(reset_source=True)
        clear_bi_caches()
        self.assertGreater(stats['clean_rows'], 100)

        dims = get_dimensions()
        rels = tuple(sorted(dims['dim_rel']['relation_type'].tolist()))
        tl = get_snapshot_timeline('week')
        self.assertFalse(tl.empty)
        last_period = tl.iloc[-1]['period_key']

        snap_pre = get_filtered_snapshot('week', last_period, rels, 0.0)
        self.assertTrue(snap_pre['from_precomputed'])

        snap_flt = get_filtered_snapshot('week', last_period, ('Achat',), 50.0)
        self.assertFalse(snap_flt['from_precomputed'])

        sa = snap_pre['analysis']
        spec_col, geom = build_bipartite_network_spec(sa, layout_mode='columns', selected_node='U-001')
        spec_frc, _ = build_bipartite_network_spec(sa, layout_mode='force')
        spec_evo = build_temporal_evolution_spec(tl, last_period)
        spec_deg, spec_top = build_degree_and_topk_specs(sa, centrality_metric='betweenness_centrality')
        spec_heat = build_adjacency_heatmap_spec(sa)
        spec_sankey = build_sankey_spec(get_community_transitions('week'))

        for spec in (spec_col, spec_frc, spec_evo, spec_deg, spec_top, spec_heat, spec_sankey):
            self.assertGreater(len(spec['data']), 0)
        self.assertGreater(len(geom['nodes']), 0)

        from app import app
        client = app.test_client()
        self.assertEqual(client.get('/').status_code, 200)
        r_health = client.get('/healthz')
        self.assertEqual(r_health.status_code, 200)
        self.assertTrue(r_health.get_json()['dw_exists'])

        r_api = client.get('/api/dashboard-data?granularity=week&layout=force&centrality=betweenness_centrality&selected_node=U-001')
        self.assertEqual(r_api.status_code, 200)
        payload = r_api.get_json()
        self.assertEqual(payload['kpis']['period_key'], last_period)
        self.assertIsNotNone(payload['node_details'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
