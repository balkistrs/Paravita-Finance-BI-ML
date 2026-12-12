# Architecture, Modèle de Données BI & Guide de Déploiement — BiGraph BI

## 1. Choix Technologique et Justification Architecturale

L'application combine un **backend BI Python (Flask + WSGI Gunicorn + moteur topologique NumPy/SciPy/Scikit-Learn + Star Schema SQLite)** et un **frontend interactif natif Plotly.js** (100 % navigateur WebGL/SVG, zéro Matplotlib, zéro image statique).

| Critère | Power BI Embedded | Apache Superset / Metabase | Streamlit | Plotly Dash | **Flask + Plotly.js + SciPy (Implémenté)** |
|---|---|---|---|---|---|
| **Graphe biparti (2 colonnes + force + clic)** | Visuels custom payants | Absent | Ré-exécution complète à chaque clic | Très bon mais bundle JS lourd | **Réseau Plotly.js + fallback SVG interactif, filtrage instantané** |
| **Métriques topologiques ($Q_B$ Barber, Latapy, ARI)** | DAX inadapté | SQL uniquement | Possible | Possible | **Calculs vectorisés SciPy `csgraph` / NumPy + cache LRU** |
| **Matrice d'adjacence & Sankey multi-périodes** | Limité | Basique | Possible | Natif | **Heatmap + Sankey Plotly.js natifs** |
| **Déploiement Docker léger** | Licence Azure | Multi-conteneurs lourds | WebSocket mono-thread | Bon | **1 Dockerfile léger (~150 Mo) + Gunicorn multi-workers** |

**Pourquoi ce choix plutôt que Power BI Embedded / Superset / Metabase / Streamlit / Dash :**
1. **Power BI Embedded, Superset et Metabase** ne calculent pas nativement la modularité bipartie de Barber, les centralités de Borgatti-Everett ou le clustering de Latapy sans pré-traitement Python lourd, et imposent soit une licence cloud, soit une infrastructure multi-services.
2. **Streamlit** relance l'ensemble du script à chaque interaction de curseur ou clic sur un nœud.
3. **Plotly Dash** est excellent pour les callbacks Python, mais nécessite de servir un runtime JS Dash complet ; l'architecture **Flask + API REST JSON `/api/dashboard-data` + Plotly.js natif** offre les **mêmes graphiques interactifs Plotly** avec une latence minimale, des endpoints BI réutilisables et un conteneur Docker ultra-léger.

---

## 2. Schéma de Données BI (Modèle en Étoile — `etl/schema.sql`)

```mermaid
erDiagram
    DIM_TIME ||--o{ FACT_BIPARTITE_EDGES : "granularity, period_key"
    DIM_NODE_U ||--o{ FACT_BIPARTITE_EDGES : "u_id"
    DIM_NODE_V ||--o{ FACT_BIPARTITE_EDGES : "v_id"
    DIM_RELATION ||--o{ FACT_BIPARTITE_EDGES : "relation_type"
    DIM_TIME ||--o{ FACT_SNAPSHOT_METRICS : "precomputed KPIs"
    DIM_TIME ||--o{ FACT_NODE_METRICS : "node centralities"
    DIM_TIME ||--o{ FACT_COMMUNITY_TRANSITIONS : "Sankey flows"
```

- **`dim_node_u` & `dim_node_v`** : ensembles strictement disjoints ($U \cap V = \emptyset$).
- **`dim_relation`** : typologie des relations (`Achat`, `Prescription`, `Réapprovisionnement`).
- **`dim_time`** : calendrier multi-granularités (`day`, `week`, `month`).
- **`fact_bipartite_edges`** : arêtes agrégées pondérées par snapshot et type de relation.
- **Tables pré-calculées pour la performance :**
  - `fact_snapshot_metrics` : densité, composantes connexes, clustering de Latapy, modularité de Barber, croissance, apparition/disparition et ARI.
  - `fact_node_metrics` : degré brut/pondéré, centralités, Latapy et communauté par nœud/snapshot.
  - `fact_community_transitions` : flux inter-communautés $t-1 \to t$ pour le diagramme de Sankey.

---

## 3. Définitions Mathématiques des Métriques

1. **Densité bipartie :** $d_B(G_t) = \frac{|E_t|}{|U_t| \cdot |V_t|}$
2. **Coefficient de clustering biparti (Latapy et al., 2008) :** similarité des voisinages deux-sauts $cc_{\text{dot}}(x, y) = \frac{|N(x) \cap N(y)|}{\max(|N(x)|, |N(y)|)}$ moyennée sur $N^2(x)$.
3. **Centralités biparties normalisées (Borgatti & Everett, 1997) :** degré ($\deg(u)/|V|$), intermédiarité de Brandes normalisée et proximité bipartie.
4. **Modularité bipartie de Barber ($Q_B$) + projections $P_U, P_V$ :**
   $$Q_B = \frac{1}{W} \sum_{u \in U, v \in V} \left(A_{uv} - \frac{k_u d_v}{W}\right)\delta(c_u, c_v)$$
   Optimisée par algorithme **BRIM** initialisé sur les projections monopartites pondérées $A A^T$ et $A^T A$.
5. **Évolution temporelle ($t-1 \to t$) :** croissance des nœuds/arêtes (%), liens apparus $|E_t \setminus E_{t-1}|$, liens disparus $|E_{t-1} \setminus E_t|$, persistance Jaccard, stabilité des communautés (**Adjusted Rand Index — ARI**).

---

## 4. Pipeline ETL, Docker & Mise en Ligne

```bash
# Exécution locale
python -m etl.pipeline --reset
python -m unittest discover -s tests -v
python app.py   # ou gunicorn app:server --bind 0.0.0.0:8050

# Conteneurisation Docker
docker compose up --build -d
```

- **Plateformes Cloud compatibles :** Render (`render.yaml`), Railway, Fly.io, Google Cloud Run (`Dockerfile` écoute automatiquement sur `$PORT` avec sonde `/healthz`).
