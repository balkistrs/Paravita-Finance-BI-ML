"""
Moteur mathématique et topologique pur NumPy / SciPy / Scikit-Learn pour l'analyse
de graphes bipartis temporels G = (U ∪ V, E).

Toutes les métriques respectent strictement la structure biparti (U ∩ V = ∅) :
- Densité biparti : |E| / (|U| * |V|)
- Composantes connexes (`scipy.sparse.csgraph`) et ratio de composante géante
- Coefficient de clustering biparti de Latapy et al. (2008, mode dot)
- Centralités bipartis normalisées (degré, intermédiarité Brandes, proximité Borgatti-Everett)
- Modularité biparti de Barber (BRIM) + modularités des projections monopartites P_U, P_V
- Évolution temporelle t-1 -> t : croissance, apparition/disparition de liens, stabilité ARI
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from sklearn.metrics import adjusted_rand_score


@dataclass
class SnapshotAnalysis:
    """Résultat complet de l'analyse topologique d'un snapshot G_t = (U_t ∪ V_t, E_t)."""

    u_nodes: List[str]
    v_nodes: List[str]
    edges: List[Tuple[str, str, float, int, str]]
    adj_list: Dict[str, Dict[str, dict]]
    node_meta: Dict[str, dict]
    summary: Dict[str, float]
    node_metrics_df: pd.DataFrame
    communities: Dict[str, int]


def build_bipartite_graph(
    edges_df: pd.DataFrame,
    u_labels: Optional[Dict[str, str]] = None,
    u_groups: Optional[Dict[str, str]] = None,
    v_labels: Optional[Dict[str, str]] = None,
    v_groups: Optional[Dict[str, str]] = None,
):
    """Construit la représentation bipartie canonique à partir d'un DataFrame d'arêtes."""
    u_labels = u_labels or {}
    u_groups = u_groups or {}
    v_labels = v_labels or {}
    v_groups = v_groups or {}

    if edges_df.empty:
        return [], [], [], {}, {}

    agg = (
        edges_df.groupby(['u_id', 'v_id'], as_index=False)
        .agg(
            weight=('weight_sum', 'sum'),
            events=('event_count', 'sum'),
            relations=('relation_type', lambda s: ', '.join(sorted(set(s)))),
        )
    )

    u_set: Set[str] = set(agg['u_id'].astype(str))
    v_set: Set[str] = set(agg['v_id'].astype(str))
    overlap = u_set & v_set
    if overlap:
        raise ValueError(f"Violation de disjonction U ∩ V ≠ ∅ : {sorted(overlap)[:5]}")

    u_nodes = sorted(u_set)
    v_nodes = sorted(v_set)

    node_meta: Dict[str, dict] = {}
    adj_list: Dict[str, Dict[str, dict]] = {n: {} for n in u_nodes + v_nodes}
    edges: List[Tuple[str, str, float, int, str]] = []

    for u in u_nodes:
        node_meta[u] = {'node_set': 'U', 'label': u_labels.get(u, u), 'group_name': u_groups.get(u, 'Groupe U')}
    for v in v_nodes:
        node_meta[v] = {'node_set': 'V', 'label': v_labels.get(v, v), 'group_name': v_groups.get(v, 'Groupe V')}

    for row in agg.itertuples(index=False):
        u, v = str(row.u_id), str(row.v_id)
        w = float(row.weight)
        ev = int(row.events)
        rel = str(row.relations)
        edges.append((u, v, w, ev, rel))
        edata = {'weight': w, 'events': ev, 'relations': rel}
        adj_list[u][v] = edata
        adj_list[v][u] = edata

    return u_nodes, v_nodes, edges, adj_list, node_meta


def _latapy_bipartite_clustering(a_bin: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """
    Coefficient de clustering biparti de Latapy et al. (2008) en mode 'dot' :
    Pour deux nœuds x, y du même ensemble : cc_dot(x, y) = |N(x) ∩ N(y)| / max(|N(x)|, |N(y)|),
    et cc(x) est la moyenne de cc_dot(x, y) sur les voisins à distance 2 (y ∈ N²(x)).
    """
    nu, nv = a_bin.shape
    deg_u = a_bin.sum(axis=1)
    deg_v = a_bin.sum(axis=0)

    def _side_clust(mat: np.ndarray, degs: np.ndarray) -> np.ndarray:
        n = mat.shape[0]
        if n == 0:
            return np.zeros(0, dtype=float)
        common = mat @ mat.T
        res = np.zeros(n, dtype=float)
        for i in range(n):
            row = common[i]
            nbr2 = [j for j in range(n) if j != i and row[j] > 0]
            if not nbr2:
                continue
            vals = [row[j] / max(degs[i], degs[j]) for j in nbr2]
            res[i] = float(np.mean(vals))
        return res

    return _side_clust(a_bin, deg_u), _side_clust(a_bin.T, deg_v)


def _bipartite_centralities(
    u_nodes: List[str],
    v_nodes: List[str],
    adj_list: Dict[str, Dict[str, dict]],
) -> Tuple[Dict[str, float], Dict[str, float], Dict[str, float]]:
    """
    Calcule les centralités bipartis normalisées selon Borgatti & Everett (1997) :
    - Degré normalisé : deg(u)/|V|, deg(v)/|U|
    - Intermédiarité de Brandes normalisée par le maximum théorique biparti
    - Proximité biparti normalisée : (|V| + 2*(|U|-1)) / sum_d pour u ∈ U (et symétrique pour V)
    """
    nu, nv = len(u_nodes), len(v_nodes)
    all_nodes = u_nodes + v_nodes
    n_total = len(all_nodes)
    u_set = set(u_nodes)

    deg_cent: Dict[str, float] = {}
    for u in u_nodes:
        deg_cent[u] = round(len(adj_list[u]) / max(1, nv), 4)
    for v in v_nodes:
        deg_cent[v] = round(len(adj_list[v]) / max(1, nu), 4)

    bet = {n: 0.0 for n in all_nodes}
    clo = {n: 0.0 for n in all_nodes}

    for s in all_nodes:
        stack: List[str] = []
        pred: Dict[str, List[str]] = {w: [] for w in all_nodes}
        sigma: Dict[str, float] = {w: 0.0 for w in all_nodes}
        sigma[s] = 1.0
        dist: Dict[str, int] = {w: -1 for w in all_nodes}
        dist[s] = 0
        q: deque = deque([s])

        while q:
            v = q.popleft()
            stack.append(v)
            for w in adj_list[v]:
                if dist[w] < 0:
                    q.append(w)
                    dist[w] = dist[v] + 1
                if dist[w] == dist[v] + 1:
                    sigma[w] += sigma[v]
                    pred[w].append(v)

        delta = {w: 0.0 for w in all_nodes}
        while stack:
            w = stack.pop()
            for v in pred[w]:
                if sigma[w] > 0:
                    delta[v] += (sigma[v] / sigma[w]) * (1.0 + delta[w])
            if w != s:
                bet[w] += delta[w]

        # Closeness dans la composante connexe atteinte
        reach_dists = [d for w, d in dist.items() if w != s and d > 0]
        if reach_dists:
            r = len(reach_dists)
            # Borne inférieure des longueurs de chemins dans un graphe biparti connexe
            min_sum = nv + 2 * max(0, nu - 1) if s in u_set else nu + 2 * max(0, nv - 1)
            raw_sum = float(sum(reach_dists))
            scale = r / max(1, n_total - 1)
            clo[s] = round(min(1.0, (min_sum / raw_sum) * scale), 4) if raw_sum > 0 else 0.0

    # Normalisation de l'intermédiarité biparti (somme dirigée -> /2 puis norme Borgatti-Everett)
    def _bipartite_bet_norm(m: int, k: int) -> float:
        if m <= 0 or k <= 0:
            return 1.0
        if m > k:
            return 2.0 * (k - 1) * (m - 1) + (k - 1) * (m - k) * 2
        return max(1.0, 0.5 * ((k ** 2) * ((m + 1) ** 2) + k * ((m + 1) ** 2) - k * (2 * m + 1)))

    b_norm_u = max(1.0, float((nu - 1) * nv * 2 if (nu > 1 and nv > 0) else 1.0))
    b_norm_v = max(1.0, float((nv - 1) * nu * 2 if (nv > 1 and nu > 0) else 1.0))
    bet_out: Dict[str, float] = {}
    for n in all_nodes:
        denom = b_norm_u if n in u_set else b_norm_v
        bet_out[n] = round(min(1.0, (bet[n] / 2.0) / max(1.0, denom / 2.0)), 4)

    return deg_cent, bet_out, clo


def _greedy_monopartite_modularity(w_mat: np.ndarray, k_init: int = 4) -> Tuple[np.ndarray, float]:
    """
    Détecte des communautés sur projection monopartite pondérée par gloutonnerie
    de modularité de Newman-Girvan : Q = (1/2m) sum (W_ij - k_i k_j / 2m) delta(c_i, c_j).
    """
    n = w_mat.shape[0]
    if n == 0:
        return np.zeros(0, dtype=int), 0.0
    mat = w_mat.copy()
    np.fill_diagonal(mat, 0.0)
    m2 = float(mat.sum())
    if m2 <= 0:
        return np.zeros(n, dtype=int), 0.0

    k = mat.sum(axis=1)
    # Initialisation gloutonne : démarre avec chaque nœud dans sa communauté puis fusionne
    # les paires augmentant le plus Q jusqu'à convergence.
    labels = np.arange(n, dtype=int)
    for _ in range(max(1, n - 1)):
        unique_c = np.unique(labels)
        if len(unique_c) <= 1:
            break
        best_dq = 1e-9
        best_pair = None
        for i in range(len(unique_c)):
            ci = unique_c[i]
            mi = labels == ci
            for j in range(i + 1, len(unique_c)):
                cj = unique_c[j]
                mj = labels == cj
                w_ij = float(mat[np.ix_(mi, mj)].sum())
                if w_ij <= 0:
                    continue
                dq = 2.0 * (w_ij / m2 - (float(k[mi].sum()) * float(k[mj].sum())) / (m2 * m2))
                if dq > best_dq:
                    best_dq = dq
                    best_pair = (ci, cj)
        if best_pair is None:
            break
        labels[labels == best_pair[1]] = best_pair[0]

    # Calcul final de Q
    mod = 0.0
    for c in np.unique(labels):
        mc = labels == c
        e_cc = float(mat[np.ix_(mc, mc)].sum()) / m2
        a_c = float(k[mc].sum()) / m2
        mod += e_cc - a_c * a_c

    uniq = {old: idx for idx, old in enumerate(np.unique(labels))}
    mapped = np.array([uniq[c] for c in labels], dtype=int)
    return mapped, round(float(mod), 4)


def compute_barber_communities(
    a_mat: np.ndarray,
    u_nodes: List[str],
    v_nodes: List[str],
    max_iter: int = 35,
) -> Tuple[Dict[str, int], float, float, float]:
    """
    Optimisation BRIM maximisant la modularité biparti de Barber (2007) :
        Q_B = (1 / W) * sum_{u,v} (A_uv - k_u d_v / W) * delta(c_u, c_v)
    Retourne (communities_dict, barber_qb, proj_u_modularity, proj_v_modularity).
    """
    nu, nv = len(u_nodes), len(v_nodes)
    total_w = float(a_mat.sum())
    if nu == 0 or nv == 0 or total_w <= 0:
        return {n: 0 for n in u_nodes + v_nodes}, 0.0, 0.0, 0.0

    # Projections monopartites pondérées P_U = A A^T et P_V = A^T A
    proj_u_mat = a_mat @ a_mat.T
    proj_v_mat = a_mat.T @ a_mat
    labels_pu, proj_u_q = _greedy_monopartite_modularity(proj_u_mat)
    labels_pv, proj_v_q = _greedy_monopartite_modularity(proj_v_mat)

    k_u = a_mat.sum(axis=1, keepdims=True)
    d_v = a_mat.sum(axis=0, keepdims=True)
    b_mat = a_mat - (k_u @ d_v) / total_w

    seed_on_u = nu <= nv
    c_u = labels_pu.copy() if seed_on_u else np.zeros(nu, dtype=int)
    c_v = np.zeros(nv, dtype=int) if seed_on_u else labels_pv.copy()
    k_max = max(1, int(max(c_u.max() if nu else 0, c_v.max() if nv else 0)) + 1)

    def _qb(cu: np.ndarray, cv: np.ndarray) -> float:
        return float((b_mat * (cu[:, None] == cv[None, :])).sum() / total_w)

    best_qb = -1.0
    for step in range(max_iter):
        changed = False
        if (step == 0 and seed_on_u) or step > 0:
            scores_v = np.vstack([b_mat[c_u == c].sum(axis=0) if (c_u == c).any() else np.full(nv, -1e9) for c in range(k_max)])
            new_cv = scores_v.argmax(axis=0)
            if not np.array_equal(new_cv, c_v):
                c_v = new_cv
                changed = True

        scores_u = np.column_stack([b_mat[:, c_v == c].sum(axis=1) if (c_v == c).any() else np.full(nu, -1e9) for c in range(k_max)])
        new_cu = scores_u.argmax(axis=1)
        if not np.array_equal(new_cu, c_u):
            c_u = new_cu
            changed = True

        qb_now = _qb(c_u, c_v)
        if not changed or abs(qb_now - best_qb) < 1e-6:
            best_qb = qb_now
            break
        best_qb = qb_now

    # Renumérotation canonique 0..C-1 par poids total décroissant
    comm_raw: Dict[str, int] = {}
    for u, c in zip(u_nodes, c_u):
        comm_raw[u] = int(c)
    for v, c in zip(v_nodes, c_v):
        comm_raw[v] = int(c)

    node_w = {}
    for i, u in enumerate(u_nodes):
        node_w[u] = float(k_u[i, 0])
    for j, v in enumerate(v_nodes):
        node_w[v] = float(d_v[0, j])

    comm_weights: Dict[int, float] = {}
    for n, cid in comm_raw.items():
        comm_weights[cid] = comm_weights.get(cid, 0.0) + node_w.get(n, 0.0)

    ordered = sorted(comm_weights.keys(), key=lambda c: (-comm_weights[c], c))
    remap = {old: idx for idx, old in enumerate(ordered)}
    communities = {n: remap[cid] for n, cid in comm_raw.items()}
    return communities, round(max(-0.5, min(1.0, best_qb)), 4), proj_u_q, proj_v_q


def compute_bipartite_layout(sa: SnapshotAnalysis, mode: str = 'columns') -> Dict[str, Tuple[float, float]]:
    """Calcule les positions 2D (2 colonnes U|V triées ou Force-Directed Fruchterman-Reingold)."""
    df = sa.node_metrics_df
    if df.empty:
        return {}

    u_sorted = df[df['node_set'] == 'U'].sort_values(['community_id', 'weighted_degree'], ascending=[True, False])['node_id'].tolist()
    v_sorted = df[df['node_set'] == 'V'].sort_values(['community_id', 'weighted_degree'], ascending=[True, False])['node_id'].tolist()

    pos: Dict[str, Tuple[float, float]] = {}
    nu, nv = len(u_sorted), len(v_sorted)
    for i, u in enumerate(u_sorted):
        pos[u] = (-1.0, 1.0 - (2.0 * i / max(1, nu - 1)) if nu > 1 else 0.0)
    for j, v in enumerate(v_sorted):
        pos[v] = (1.0, 1.0 - (2.0 * j / max(1, nv - 1)) if nv > 1 else 0.0)

    if mode != 'force' or (nu + nv) <= 1:
        return pos

    # Fruchterman-Reingold déterministe en NumPy
    nodes = u_sorted + v_sorted
    idx_map = {n: i for i, n in enumerate(nodes)}
    coords = np.array([pos[n] for n in nodes], dtype=float)
    n_tot = len(nodes)
    k_opt = 0.55 / np.sqrt(max(1, n_tot))
    max_w = max((w for _, _, w, _, _ in sa.edges), default=1.0) or 1.0

    for step in range(48):
        temp = 0.16 * (1.0 - step / 48.0)
        disp = np.zeros_like(coords)
        # Répulsion vectorisée toutes paires
        diff = coords[:, None, :] - coords[None, :, :]
        dist = np.linalg.norm(diff, axis=2) + 1e-6
        np.fill_diagonal(dist, np.inf)
        rep_force = (k_opt ** 2) / (dist ** 2)
        disp += (diff * rep_force[:, :, None]).sum(axis=1)

        # Attraction le long des arêtes pondérées
        for u, v, w, _, _ in sa.edges:
            iu, iv = idx_map[u], idx_map[v]
            dv = coords[iu] - coords[iv]
            d = float(np.linalg.norm(dv)) + 1e-6
            attr = ((d ** 2) / k_opt) * (0.4 + 0.6 * (w / max_w))
            delta = (dv / d) * attr
            disp[iu] -= delta
            disp[iv] += delta

        disp_norm = np.linalg.norm(disp, axis=1, keepdims=True) + 1e-6
        coords += (disp / disp_norm) * np.minimum(disp_norm, temp)
        coords[:, 0] = np.clip(coords[:, 0], -1.45, 1.45)
        coords[:, 1] = np.clip(coords[:, 1], -1.15, 1.15)

    return {n: (float(coords[i, 0]), float(coords[i, 1])) for i, n in enumerate(nodes)}


def analyze_snapshot(
    edges_df: pd.DataFrame,
    u_labels: Optional[Dict[str, str]] = None,
    u_groups: Optional[Dict[str, str]] = None,
    v_labels: Optional[Dict[str, str]] = None,
    v_groups: Optional[Dict[str, str]] = None,
) -> SnapshotAnalysis:
    """Calcule l'ensemble des métriques topologiques, centralités et communautés sur G_t."""
    u_nodes, v_nodes, edges, adj_list, node_meta = build_bipartite_graph(
        edges_df, u_labels, u_groups, v_labels, v_groups
    )
    nu, nv, ne = len(u_nodes), len(v_nodes), len(edges)
    total_w = float(sum(w for _, _, w, _, _ in edges))

    if nu == 0 or nv == 0 or ne == 0:
        return SnapshotAnalysis(
            u_nodes=u_nodes, v_nodes=v_nodes, edges=edges, adj_list=adj_list, node_meta=node_meta,
            summary={
                'num_u': nu, 'num_v': nv, 'num_edges': ne, 'total_weight': total_w,
                'density': 0.0, 'num_components': nu + nv,
                'giant_comp_ratio': 0.0, 'avg_clustering_bipartite': 0.0,
                'avg_clustering_u': 0.0, 'avg_clustering_v': 0.0,
                'barber_modularity': 0.0, 'proj_u_modularity': 0.0,
                'proj_v_modularity': 0.0, 'num_communities': 0,
            },
            node_metrics_df=pd.DataFrame(),
            communities={},
        )

    u_idx = {u: i for i, u in enumerate(u_nodes)}
    v_idx = {v: j for j, v in enumerate(v_nodes)}
    a_mat = np.zeros((nu, nv), dtype=float)
    a_bin = np.zeros((nu, nv), dtype=float)
    for u, v, w, _, _ in edges:
        a_mat[u_idx[u], v_idx[v]] = w
        a_bin[u_idx[u], v_idx[v]] = 1.0

    # Composantes connexes via scipy.sparse.csgraph sur la matrice bloc [[0, A], [A^T, 0]]
    n_all = nu + nv
    full_bin = np.zeros((n_all, n_all), dtype=float)
    full_bin[:nu, nu:] = a_bin
    full_bin[nu:, :nu] = a_bin.T
    num_comp, comp_labels = connected_components(csr_matrix(full_bin), directed=False)
    _, counts = np.unique(comp_labels, return_counts=True)
    giant_ratio = float(counts.max()) / float(n_all)

    density = ne / (nu * nv)
    clust_u, clust_v = _latapy_bipartite_clustering(a_bin)
    avg_clust_u = float(clust_u.mean())
    avg_clust_v = float(clust_v.mean())
    avg_clust = float(np.concatenate([clust_u, clust_v]).mean())

    deg_cent, bet_cent, clo_cent = _bipartite_centralities(u_nodes, v_nodes, adj_list)
    communities, barber_q, proj_u_q, proj_v_q = compute_barber_communities(a_mat, u_nodes, v_nodes)
    num_comms = len(set(communities.values()))

    clust_map = {**{u: float(clust_u[i]) for i, u in enumerate(u_nodes)}, **{v: float(clust_v[j]) for j, v in enumerate(v_nodes)}}

    rows = []
    for n in u_nodes + v_nodes:
        meta = node_meta[n]
        w_deg = sum(d['weight'] for d in adj_list[n].values())
        rows.append({
            'node_id': n,
            'node_set': meta['node_set'],
            'label': meta['label'],
            'group_name': meta['group_name'],
            'degree': len(adj_list[n]),
            'weighted_degree': round(w_deg, 2),
            'degree_centrality': deg_cent.get(n, 0.0),
            'betweenness_centrality': bet_cent.get(n, 0.0),
            'closeness_centrality': clo_cent.get(n, 0.0),
            'clustering_latapy': round(clust_map.get(n, 0.0), 4),
            'community_id': int(communities.get(n, 0)),
        })

    node_df = pd.DataFrame(rows)
    summary = {
        'num_u': nu,
        'num_v': nv,
        'num_edges': ne,
        'total_weight': round(total_w, 2),
        'density': round(density, 4),
        'num_components': int(num_comp),
        'giant_comp_ratio': round(giant_ratio, 4),
        'avg_clustering_bipartite': round(avg_clust, 4),
        'avg_clustering_u': round(avg_clust_u, 4),
        'avg_clustering_v': round(avg_clust_v, 4),
        'barber_modularity': barber_q,
        'proj_u_modularity': proj_u_q,
        'proj_v_modularity': proj_v_q,
        'num_communities': int(num_comms),
    }
    return SnapshotAnalysis(
        u_nodes=u_nodes, v_nodes=v_nodes, edges=edges, adj_list=adj_list,
        node_meta=node_meta, summary=summary, node_metrics_df=node_df, communities=communities,
    )


def compute_temporal_delta(
    prev: Optional[SnapshotAnalysis],
    curr: SnapshotAnalysis,
) -> Tuple[Dict[str, Optional[float]], pd.DataFrame]:
    """
    Indicateurs d'évolution t-1 -> t : taux de croissance, liens apparus/disparus,
    persistance de Jaccard, stabilité des communautés (ARI) et flux Sankey.
    """
    if prev is None or prev.summary['num_edges'] == 0:
        return {
            'u_growth_pct': None, 'v_growth_pct': None, 'edge_growth_pct': None,
            'edges_appeared': curr.summary['num_edges'], 'edges_disappeared': 0,
            'edge_persistence_jaccard': 0.0, 'community_stability_ari': None,
        }, pd.DataFrame(columns=['comm_from', 'comm_to', 'shared_nodes', 'weight_flow'])

    e_prev = {(u, v) for u, v, _, _, _ in prev.edges}
    e_curr = {(u, v) for u, v, _, _, _ in curr.edges}
    inter = e_prev & e_curr
    union = e_prev | e_curr

    def _pct(new_v: int, old_v: int) -> Optional[float]:
        return round((new_v - old_v) / old_v * 100.0, 2) if old_v > 0 else None

    common_nodes = sorted(set(prev.communities.keys()) & set(curr.communities.keys()))
    if len(common_nodes) >= 2:
        labels_prev = [prev.communities[n] for n in common_nodes]
        labels_curr = [curr.communities[n] for n in common_nodes]
        ari = round(float(adjusted_rand_score(labels_prev, labels_curr)), 4)

        w_map = dict(zip(curr.node_metrics_df['node_id'], curr.node_metrics_df['weighted_degree'])) if not curr.node_metrics_df.empty else {}
        trans_df = pd.DataFrame([
            {'comm_from': prev.communities[n], 'comm_to': curr.communities[n], 'node_id': n, 'weight_flow': float(w_map.get(n, 1.0))}
            for n in common_nodes
        ]).groupby(['comm_from', 'comm_to'], as_index=False).agg(shared_nodes=('node_id', 'count'), weight_flow=('weight_flow', 'sum'))
    else:
        ari = None
        trans_df = pd.DataFrame(columns=['comm_from', 'comm_to', 'shared_nodes', 'weight_flow'])

    return {
        'u_growth_pct': _pct(curr.summary['num_u'], prev.summary['num_u']),
        'v_growth_pct': _pct(curr.summary['num_v'], prev.summary['num_v']),
        'edge_growth_pct': _pct(curr.summary['num_edges'], prev.summary['num_edges']),
        'edges_appeared': len(e_curr - e_prev),
        'edges_disappeared': len(e_prev - e_curr),
        'edge_persistence_jaccard': round(len(inter) / len(union), 4) if union else 0.0,
        'community_stability_ari': ari,
    }, trans_df
