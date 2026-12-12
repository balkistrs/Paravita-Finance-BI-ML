-- ============================================================================
-- Star Schema BI pour l'Analyse de Graphes Bipartis Temporels G = (U ∪ V, E)
-- Base SQLite cible : data/bipartite_dw.sqlite
-- ============================================================================

PRAGMA foreign_keys = ON;

-- 1. DIMENSIONS CONFORMES
CREATE TABLE IF NOT EXISTS dim_time (
    period_key      TEXT NOT NULL,
    granularity     TEXT NOT NULL CHECK (granularity IN ('day', 'week', 'month')),
    period_start    TEXT NOT NULL,
    period_end      TEXT NOT NULL,
    period_order    INTEGER NOT NULL,
    PRIMARY KEY (granularity, period_key)
);

CREATE TABLE IF NOT EXISTS dim_node_u (
    u_id            TEXT PRIMARY KEY,
    label           TEXT NOT NULL,
    group_name      TEXT NOT NULL,
    city            TEXT NOT NULL,
    first_seen      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_node_v (
    v_id            TEXT PRIMARY KEY,
    label           TEXT NOT NULL,
    group_name      TEXT NOT NULL,
    brand           TEXT NOT NULL,
    first_seen      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_relation (
    relation_type   TEXT PRIMARY KEY,
    category        TEXT NOT NULL,
    description     TEXT NOT NULL
);

-- 2. TABLE D'ÉVÉNEMENTS NETTOYÉS (STAGING / AUDIT ETL)
CREATE TABLE IF NOT EXISTS stg_bipartite_events (
    event_id        TEXT PRIMARY KEY,
    event_ts        TEXT NOT NULL,
    day_key         TEXT NOT NULL,
    week_key        TEXT NOT NULL,
    month_key       TEXT NOT NULL,
    u_id            TEXT NOT NULL REFERENCES dim_node_u(u_id),
    v_id            TEXT NOT NULL REFERENCES dim_node_v(v_id),
    relation_type   TEXT NOT NULL REFERENCES dim_relation(relation_type),
    weight          REAL NOT NULL CHECK (weight > 0)
);

-- 3. TABLE DE FAITS : ARÊTES AGRÉGÉES PAR SNAPSHOT TEMPOREL
CREATE TABLE IF NOT EXISTS fact_bipartite_edges (
    edge_fact_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    granularity     TEXT NOT NULL,
    period_key      TEXT NOT NULL,
    u_id            TEXT NOT NULL REFERENCES dim_node_u(u_id),
    v_id            TEXT NOT NULL REFERENCES dim_node_v(v_id),
    relation_type   TEXT NOT NULL REFERENCES dim_relation(relation_type),
    weight_sum      REAL NOT NULL,
    event_count     INTEGER NOT NULL,
    weight_norm     REAL NOT NULL,
    UNIQUE (granularity, period_key, u_id, v_id, relation_type)
);

CREATE INDEX IF NOT EXISTS idx_fact_edges_period
    ON fact_bipartite_edges (granularity, period_key);

-- 4. FAITS PRÉ-CALCULÉS : MÉTRIQUES GLOBALES & ÉVOLUTION PAR SNAPSHOT
CREATE TABLE IF NOT EXISTS fact_snapshot_metrics (
    granularity                 TEXT NOT NULL,
    period_key                  TEXT NOT NULL,
    period_order                INTEGER NOT NULL,
    num_u                       INTEGER NOT NULL,
    num_v                       INTEGER NOT NULL,
    num_edges                   INTEGER NOT NULL,
    total_weight                REAL NOT NULL,
    density                     REAL NOT NULL,
    num_components              INTEGER NOT NULL,
    giant_comp_ratio            REAL NOT NULL,
    avg_clustering_bipartite    REAL NOT NULL,
    avg_clustering_u            REAL NOT NULL,
    avg_clustering_v            REAL NOT NULL,
    barber_modularity           REAL NOT NULL,
    proj_u_modularity           REAL NOT NULL,
    proj_v_modularity           REAL NOT NULL,
    num_communities             INTEGER NOT NULL,
    u_growth_pct                REAL,
    v_growth_pct                REAL,
    edge_growth_pct             REAL,
    edges_appeared              INTEGER NOT NULL,
    edges_disappeared           INTEGER NOT NULL,
    edge_persistence_jaccard    REAL NOT NULL,
    community_stability_ari     REAL,
    PRIMARY KEY (granularity, period_key)
);

-- 5. FAITS PRÉ-CALCULÉS : MÉTRIQUES & CENTRALITÉS PAR NŒUD ET SNAPSHOT
CREATE TABLE IF NOT EXISTS fact_node_metrics (
    granularity             TEXT NOT NULL,
    period_key              TEXT NOT NULL,
    node_id                 TEXT NOT NULL,
    node_set                TEXT NOT NULL CHECK (node_set IN ('U', 'V')),
    label                   TEXT NOT NULL,
    group_name              TEXT NOT NULL,
    degree                  INTEGER NOT NULL,
    weighted_degree         REAL NOT NULL,
    degree_centrality       REAL NOT NULL,
    betweenness_centrality  REAL NOT NULL,
    closeness_centrality    REAL NOT NULL,
    clustering_latapy       REAL NOT NULL,
    community_id            INTEGER NOT NULL,
    PRIMARY KEY (granularity, period_key, node_id)
);

-- 6. FAITS PRÉ-CALCULÉS : TRANSITIONS DE COMMUNAUTÉS (SANKEY TEMPOREL)
CREATE TABLE IF NOT EXISTS fact_community_transitions (
    transition_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    granularity     TEXT NOT NULL,
    period_from     TEXT NOT NULL,
    period_to       TEXT NOT NULL,
    comm_from       INTEGER NOT NULL,
    comm_to         INTEGER NOT NULL,
    shared_nodes    INTEGER NOT NULL,
    weight_flow     REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_comm_trans_gran
    ON fact_community_transitions (granularity, period_from, period_to);
