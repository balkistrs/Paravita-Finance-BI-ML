# Image de production légère (sans Matplotlib) pour le Cockpit BI Biparti
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8050

WORKDIR /app

# Installation des dépendances applicatives
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copie du code applicatif
COPY . .

# Pré-exécution reproductible du pipeline ETL pour embarquer les agrégats BI pré-calculés
RUN python -m etl.pipeline --reset

# Sécurité : utilisateur non-root
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8050

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8050/healthz')" || exit 1

CMD ["sh", "-c", "gunicorn app:server --bind 0.0.0.0:${PORT} --workers 2 --threads 4 --timeout 120"]
