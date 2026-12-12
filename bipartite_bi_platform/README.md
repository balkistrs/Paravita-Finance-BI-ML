# BiGraph BI — Tableau de Bord BI Interactif de Graphe Biparti Temporel $G = (U \cup V, E)$

Dashboard BI web **100 % interactif** (Plotly.js + Flask + Gunicorn + Star Schema SQLite, zéro Matplotlib, zéro image statique) pour analyser un graphe biparti pondéré et son évolution temporelle.

## Démarrage local

```bash
# 1. Pipeline ETL reproductible (charge data/bipartite_dw.sqlite)
python -m etl.pipeline --reset

# 2. Suite de tests unitaires & d'intégration
python -m unittest discover -s tests -v

# 3. Serveur web (port 8050)
python app.py
# Ouvrir http://127.0.0.1:8050
```

## Documentation & Déploiement
- Schéma SQL : [`etl/schema.sql`](etl/schema.sql)
- Architecture, formules & déploiement Cloud/Docker : [`docs/ARCHITECTURE_ET_DEPLOIEMENT.md`](docs/ARCHITECTURE_ET_DEPLOIEMENT.md)
- Conteneurisation : [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml), [`render.yaml`](render.yaml)
