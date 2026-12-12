"""
Pipeline ETL reproductible (Extract -> Clean/Transform -> Aggregate -> Load)
pour alimenter le modèle en étoile BI `data/bipartite_dw.sqlite`.

Exemples d'utilisation :
    python -m etl.pipeline                      # Génère/extrait le flux d'événements et charge le DW
    python -m etl.pipeline --input-csv path.csv # Charge un fichier d'événements CSV personnalisé
    python -m etl.pipeline --from-dw path.db     # Extrait Clients (U) x Produits (V) depuis dw_nadine
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from typing import Optional

import numpy as np
import pandas as pd

from analytics.graph_metrics import analyze_snapshot, compute_temporal_delta

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / 'data'
SCHEMA_PATH = BASE_DIR / 'etl' / 'schema.sql'
DEFAULT_RAW_CSV = DATA_DIR / 'raw_bipartite_events.csv'
DEFAULT_DW_SQLITE = DATA_DIR / 'bipartite_dw.sqlite'

RELATIONS_CATALOG = {
    'Achat': ('Transactionnel', 'Facture ou achat direct d un acteur U vers un item V'),
    'Prescription': ('Recommandation', 'Orientation ou conseil ciblé entre U et V'),
    'Réapprovisionnement': ('Logistique', 'Flux de réassort et dotation récurrente'),
}


def generate_reproducible_events(
    output_csv: Path = DEFAULT_RAW_CSV,
    seed: int = 42,
    days: int = 90,
) -> Path:
    """
    Génère de manière déterministe (seed=42) un flux réaliste d'événements bipartis
    sur 90 jours (~3 mois, 13 semaines) avec :
    - 30 acteurs U (Officines, Cliniques, E-Acheteurs) et 24 items V (Sérums, Compléments, Soins)
    - 3 communautés latentes évolutives (dérive de communautés entre le mois 1 et le mois 3)
    - 3 types de relations pondérées (Achat, Prescription, Réapprovisionnement)
    - Doublons et lignes invalides injectés volontairement pour prouver l'étape ETL Clean.
    """
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    cities = ['Paris', 'Lyon', 'Toulouse', 'Lille', 'Marseille', 'Nice']
    u_groups = ['Officine Premium', 'Clinique Santé', 'Particulier Fidèle']
    u_meta = [
        (f"U-{i:03d}", f"Acteur {['Alpha','Bêta','Delta','Saphir','Émeraude'][i % 5]} #{i:02d}", u_groups[i % 3], cities[i % 6])
        for i in range(1, 31)
    ]

    v_groups = ['Dermocosmétique', 'Compléments Bio-Tech', 'Soins & Hygiène']
    brands = ['Bioherbes', 'AktivLab', 'Biohealth', 'NuxDerm', 'LieracPro']
    v_meta = [
        (f"V-{j:03d}", f"{brands[j % 5]} Formule #{j:02d}", v_groups[j % 3], brands[j % 5])
        for j in range(1, 25)
    ]

    start_dt = datetime(2025, 1, 6, 8, 0, tzinfo=timezone.utc)
    rows = []
    ev_idx = 1

    rel_names = ['Achat', 'Prescription', 'Réapprovisionnement']
    rel_probs = [0.58, 0.25, 0.17]

    for day_offset in range(days):
        curr_dt = start_dt + timedelta(days=day_offset)
        phase = day_offset / float(days)  # 0.0 -> 1.0 évolution temporelle

        # Croissance graduelle d'activité + saisonnalité hebdomadaire
        base_events = int(28 + 18 * phase + (6 if curr_dt.weekday() < 4 else -4))
        n_ev = max(14, int(rng.poisson(base_events)))

        # Nombre d'acteurs U actifs qui croît progressivement puis rééquilibre certaines arêtes
        active_u_cap = min(len(u_meta), int(18 + 12 * min(1.0, phase * 1.15)))
        active_v_cap = min(len(v_meta), int(16 + 8 * min(1.0, phase * 1.1)))

        for _ in range(n_ev):
            ui = int(rng.integers(0, active_u_cap))
            u_comm = ui % 3

            # Au fil du temps, le cluster 2 migre partiellement vers le cluster 0 (détecté par Sankey & ARI)
            if u_comm == 2 and phase > 0.55 and rng.random() < 0.38:
                target_v_comm = 0
            elif rng.random() < 0.78:
                target_v_comm = u_comm
            else:
                target_v_comm = int(rng.integers(0, 3))

            cand_v = [idx for idx in range(active_v_cap) if idx % 3 == target_v_comm]
            vi = int(rng.choice(cand_v if cand_v else range(active_v_cap)))

            # Disparition progressive d'anciennes arêtes du mois 1 après jour 45
            if day_offset > 45 and (ui + vi) % 7 == 0 and rng.random() < 0.75:
                vi = (vi + 1) % active_v_cap

            u_id, u_lbl, u_grp, u_city = u_meta[ui]
            v_id, v_lbl, v_grp, v_brand = v_meta[vi]
            rel = str(rng.choice(rel_names, p=rel_probs))
            weight = round(float(rng.gamma(shape=2.6, scale=42.0) * (1.0 + 0.25 * phase)), 2)
            ts = (curr_dt + timedelta(hours=int(rng.integers(0, 12)), minutes=int(rng.integers(0, 60)))).isoformat()

            rows.append({
                'event_id': f"EV-{ev_idx:06d}",
                'event_ts': ts,
                'u_id': u_id, 'u_label': u_lbl, 'u_group': u_grp, 'u_city': u_city,
                'v_id': v_id, 'v_label': v_lbl, 'v_group': v_grp, 'v_brand': v_brand,
                'relation_type': rel,
                'weight': weight,
            })
            ev_idx += 1

    # Injection volontaire de 2 anomalies de qualité pour démonstration du nettoyage ETL
    if rows:
        rows.append(dict(rows[0]))  # Doublon exact d'event_id
        bad_row = dict(rows[1])
        bad_row['event_id'] = 'EV-INVALID-ZERO'
        bad_row['weight'] = -15.0  # Poids invalide filtré par ETL Clean
        rows.append(bad_row)

    df = pd.DataFrame(rows)
    df.to_csv(output_csv, index=False, encoding='utf-8')
    return output_csv


def extract_from_pharmacy_dw(dw_sqlite_path: Path, output_csv: Path = DEFAULT_RAW_CSV) -> Path:
    """Adaptateur ETL optionnel extrayant Clients (U) x Produits (V) depuis dw_nadine Django SQLite."""
    conn = sqlite3.connect(str(dw_sqlite_path))
    query = """
        SELECT
            'DW-' || oi.id AS event_id,
            o.order_date AS event_ts,
            'U-' || c.id AS u_id,
            c.nom_client AS u_label,
            c.segment_client AS u_group,
            c.ville AS u_city,
            'V-' || p.id AS v_id,
            p.designation AS v_label,
            pf.name AS v_group,
            p.brand AS v_brand,
            CASE WHEN o.doc_type = 'VenteComptoir' THEN 'Achat' ELSE 'Prescription' END AS relation_type,
            oi.montant_ttc AS weight
        FROM shop_orderitem oi
        JOIN shop_order o ON o.id = oi.order_id
        JOIN shop_customer c ON c.id = o.customer_id
        JOIN shop_product p ON p.id = oi.product_id
        JOIN shop_productfamily pf ON pf.id = p.family_id
        WHERE oi.montant_ttc > 0
    """
    df = pd.read_sql_query(query, conn)
    conn.close()
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_csv, index=False, encoding='utf-8')
    return output_csv


def clean_events(df: pd.DataFrame) -> pd.DataFrame:
    """Étape Clean/Transform : déduplication, validation U ∩ V = ∅, poids > 0, clés temporelles."""
    clean = df.copy()
    clean = clean.drop_duplicates(subset=['event_id'])
    clean['weight'] = pd.to_numeric(clean['weight'], errors='coerce')
    clean = clean.dropna(subset=['u_id', 'v_id', 'event_ts', 'weight'])
    clean = clean[clean['weight'] > 0].copy()

    clean['u_id'] = clean['u_id'].astype(str).str.strip()
    clean['v_id'] = clean['v_id'].astype(str).str.strip()
    # Garantit l'absence d'auto-boucle ou de collision d'identifiant
    clean = clean[clean['u_id'] != clean['v_id']].copy()
    overlap = set(clean['u_id']) & set(clean['v_id'])
    if overlap:
        clean['u_id'] = 'U_' + clean['u_id']
        clean['v_id'] = 'V_' + clean['v_id']

    dt = pd.to_datetime(clean['event_ts'], utc=True, errors='coerce')
    clean = clean[dt.notna()].copy()
    dt = dt[dt.notna()]

    clean['event_ts'] = dt.dt.strftime('%Y-%m-%dT%H:%M:%SZ')
    clean['day_key'] = dt.dt.strftime('%Y-%m-%d')
    iso = dt.dt.isocalendar()
    clean['week_key'] = iso['year'].astype(str) + '-W' + iso['week'].astype(str).str.zfill(2)
    clean['month_key'] = dt.dt.strftime('%Y-%m')
    return clean.reset_index(drop=True)


def run_etl_pipeline(
    input_csv: Optional[Path] = None,
    db_path: Path = DEFAULT_DW_SQLITE,
    from_dw: Optional[Path] = None,
    reset_source: bool = False,
) -> dict:
    """
    Exécute le pipeline complet ETL et pré-calcule les agrégats BI dans `bipartite_dw.sqlite`.
    Retourne un rapport de synthèse d'exécution (lignes lues, nettoyées, snapshots).
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if from_dw is not None and Path(from_dw).exists():
        csv_path = extract_from_pharmacy_dw(Path(from_dw))
    elif input_csv is not None:
        csv_path = Path(input_csv)
    else:
        csv_path = DEFAULT_RAW_CSV
        if reset_source or not csv_path.exists():
            generate_reproducible_events(csv_path)

    raw_df = pd.read_csv(csv_path, encoding='utf-8')
    clean_df = clean_events(raw_df)

    # Tables de dimensions
    dim_u = (
        clean_df.sort_values('event_ts')
        .groupby('u_id', as_index=False)
        .agg(
            label=('u_label', 'first'),
            group_name=('u_group', 'first'),
            city=('u_city', 'first'),
            first_seen=('day_key', 'min'),
        )
    )
    dim_v = (
        clean_df.sort_values('event_ts')
        .groupby('v_id', as_index=False)
        .agg(
            label=('v_label', 'first'),
            group_name=('v_group', 'first'),
            brand=('v_brand', 'first'),
            first_seen=('day_key', 'min'),
        )
    )
    rel_rows = [
        (r, RELATIONS_CATALOG.get(r, ('Autre', 'Relation personnalisée'))[0],
         RELATIONS_CATALOG.get(r, ('Autre', 'Relation personnalisée'))[1])
        for r in sorted(clean_df['relation_type'].unique())
    ]
    dim_rel = pd.DataFrame(rel_rows, columns=['relation_type', 'category', 'description'])

    u_labels = dict(zip(dim_u['u_id'], dim_u['label']))
    u_groups = dict(zip(dim_u['u_id'], dim_u['group_name']))
    v_labels = dict(zip(dim_v['v_id'], dim_v['label']))
    v_groups = dict(zip(dim_v['v_id'], dim_v['group_name']))

    # Agrégations par granularité : day, week, month
    gran_col_map = {'day': 'day_key', 'week': 'week_key', 'month': 'month_key'}
    time_rows = []
    fact_edges_frames = []
    snap_metric_rows = []
    node_metric_frames = []
    transition_frames = []

    for gran, col in gran_col_map.items():
        # Dim time
        t_df = (
            clean_df.groupby(col, as_index=False)
            .agg(period_start=('day_key', 'min'), period_end=('day_key', 'max'))
            .rename(columns={col: 'period_key'})
            .sort_values('period_key')
            .reset_index(drop=True)
        )
        t_df['granularity'] = gran
        t_df['period_order'] = range(1, len(t_df) + 1)
        time_rows.append(t_df[['period_key', 'granularity', 'period_start', 'period_end', 'period_order']])

        # Fact edges
        e_df = (
            clean_df.groupby([col, 'u_id', 'v_id', 'relation_type'], as_index=False)
            .agg(weight_sum=('weight', 'sum'), event_count=('event_id', 'count'))
            .rename(columns={col: 'period_key'})
        )
        max_w = max(float(e_df['weight_sum'].max()), 1.0)
        e_df['granularity'] = gran
        e_df['weight_sum'] = e_df['weight_sum'].round(2)
        e_df['weight_norm'] = (e_df['weight_sum'] / max_w).round(4)
        fact_edges_frames.append(
            e_df[['granularity', 'period_key', 'u_id', 'v_id', 'relation_type', 'weight_sum', 'event_count', 'weight_norm']]
        )

        # Pré-calcul des métriques de graphe et d'évolution par snapshot
        prev_analysis = None
        for idx, period_row in t_df.iterrows():
            pkey = period_row['period_key']
            p_edges = e_df[e_df['period_key'] == pkey]
            curr_analysis = analyze_snapshot(p_edges, u_labels, u_groups, v_labels, v_groups)
            delta, trans_df = compute_temporal_delta(prev_analysis, curr_analysis)

            snap_metric_rows.append({
                'granularity': gran,
                'period_key': pkey,
                'period_order': int(period_row['period_order']),
                **curr_analysis.summary,
                **delta,
            })

            if not curr_analysis.node_metrics_df.empty:
                ndf = curr_analysis.node_metrics_df.copy()
                ndf['granularity'] = gran
                ndf['period_key'] = pkey
                node_metric_frames.append(
                    ndf[['granularity', 'period_key', 'node_id', 'node_set', 'label', 'group_name',
                         'degree', 'weighted_degree', 'degree_centrality', 'betweenness_centrality',
                         'closeness_centrality', 'clustering_latapy', 'community_id']]
                )

            if not trans_df.empty and prev_analysis is not None:
                prev_pkey = t_df.loc[idx - 1, 'period_key']
                trans_df = trans_df.copy()
                trans_df['granularity'] = gran
                trans_df['period_from'] = prev_pkey
                trans_df['period_to'] = pkey
                transition_frames.append(
                    trans_df[['granularity', 'period_from', 'period_to', 'comm_from', 'comm_to', 'shared_nodes', 'weight_flow']]
                )

            prev_analysis = curr_analysis

    # Chargement atomique dans le Data Warehouse SQLite
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    conn.executescript(SCHEMA_PATH.read_text(encoding='utf-8'))

    pd.concat(time_rows, ignore_index=True).to_sql('dim_time', conn, if_exists='append', index=False)
    dim_u.to_sql('dim_node_u', conn, if_exists='append', index=False)
    dim_v.to_sql('dim_node_v', conn, if_exists='append', index=False)
    dim_rel.to_sql('dim_relation', conn, if_exists='append', index=False)

    clean_df[['event_id', 'event_ts', 'day_key', 'week_key', 'month_key', 'u_id', 'v_id', 'relation_type', 'weight']].to_sql(
        'stg_bipartite_events', conn, if_exists='append', index=False
    )
    pd.concat(fact_edges_frames, ignore_index=True).to_sql('fact_bipartite_edges', conn, if_exists='append', index=False)
    pd.DataFrame(snap_metric_rows).to_sql('fact_snapshot_metrics', conn, if_exists='append', index=False)
    if node_metric_frames:
        pd.concat(node_metric_frames, ignore_index=True).to_sql('fact_node_metrics', conn, if_exists='append', index=False)
    if transition_frames:
        pd.concat(transition_frames, ignore_index=True).to_sql('fact_community_transitions', conn, if_exists='append', index=False)

    conn.commit()
    conn.close()

    return {
        'raw_rows': len(raw_df),
        'clean_rows': len(clean_df),
        'dropped_rows': len(raw_df) - len(clean_df),
        'u_count': len(dim_u),
        'v_count': len(dim_v),
        'snapshots_total': len(snap_metric_rows),
        'db_path': str(db_path),
    }


def main():
    parser = argparse.ArgumentParser(description='Pipeline ETL Star Schema pour Graphe Biparti Temporel')
    parser.add_argument('--input-csv', type=str, default=None, help='Chemin CSV source')
    parser.add_argument('--from-dw', type=str, default=None, help='Chemin SQLite dw_nadine Django')
    parser.add_argument('--reset', action='store_true', help='Régénérer le CSV brut déterministe')
    args = parser.parse_args()

    stats = run_etl_pipeline(
        input_csv=Path(args.input_csv) if args.input_csv else None,
        from_dw=Path(args.from_dw) if args.from_dw else None,
        reset_source=args.reset,
    )
    print(f"ETL terminé avec succès : {stats}")


if __name__ == '__main__':
    main()
