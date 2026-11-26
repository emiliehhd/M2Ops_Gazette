# --- Étape 1 : construire le paquet ---
FROM python:3.12-slim AS builder
WORKDIR /build
COPY pyproject.toml ./
COPY src/ src/
# PyTorch en version CPU (bien plus légère que la version GPU) pour le modèle d'embeddings.
RUN pip install --no-cache-dir --prefix=/install \
      --extra-index-url https://download.pytorch.org/whl/cpu ".[themes]"

# --- Étape 2 : image de test (dépendances de dev, tests, sources.csv) ---
FROM builder AS test
RUN pip install --no-cache-dir ".[dev]"
COPY tests/ tests/
COPY sources.csv ./
COPY migrations/ migrations/
CMD ["pytest"]

# --- Étape finale : image d'exécution, petite et non root ---
FROM python:3.12-slim AS final
RUN useradd --create-home --uid 1000 gazette \
 && mkdir /home/gazette/data /home/gazette/rapports \
 && chown gazette:gazette /home/gazette/data /home/gazette/rapports
COPY --from=builder /install /usr/local
USER gazette
WORKDIR /home/gazette
COPY sources.csv ./
COPY migrations/ migrations/
COPY config/ config/
# Cache du modèle d'embeddings dans data/ (monté) : téléchargé une seule fois.
ENV HF_HOME=/home/gazette/data/hf_cache
CMD ["python", "-m", "gazette.collecteur"]