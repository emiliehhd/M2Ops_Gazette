-- 004 : regroupement par thèmes (TD 5) et traçage de chaque run.
--
-- `embeddings` : cache des vecteurs, un par (article, modèle) : un article n'est vectorisé qu'une fois.
-- `runs`       : une ligne par exécution du regroupement (paramètres, empreinte des entrées,
--                versions, métriques) : un run se rejoue et se compare.
-- `themes`     : les thèmes trouvés par un run ; `articles_themes` : quels articles y sont.
-- Les clés `article_id` sont du TEXTE, comme `articles_propres.id` (l'id du brut).

CREATE TABLE embeddings (
    article_id  TEXT NOT NULL REFERENCES articles_propres (id) ON DELETE CASCADE,
    modele      TEXT NOT NULL,
    vecteur     REAL[] NOT NULL,
    cree_le     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, modele)
);

CREATE TABLE runs (
    id                TEXT PRIMARY KEY,
    debut             TIMESTAMPTZ NOT NULL,
    fin               TIMESTAMPTZ NOT NULL,
    fenetre_debut     TIMESTAMPTZ NOT NULL,
    fenetre_fin       TIMESTAMPTZ NOT NULL,
    hash_entree       TEXT NOT NULL,
    nombre_articles   INTEGER NOT NULL,
    modele_embedding  TEXT NOT NULL,
    version_code      TEXT NOT NULL,
    parametres        JSONB NOT NULL,
    metriques         JSONB NOT NULL
);
CREATE INDEX runs_debut ON runs (debut);

CREATE TABLE themes (
    id           BIGSERIAL PRIMARY KEY,
    run_id       TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    rang         INTEGER NOT NULL,
    nom          TEXT NOT NULL,
    mots_cles    TEXT[] NOT NULL,
    taille       INTEGER NOT NULL,
    nb_sources   INTEGER NOT NULL
);
CREATE INDEX themes_run ON themes (run_id);

CREATE TABLE articles_themes (
    theme_id    BIGINT NOT NULL REFERENCES themes (id) ON DELETE CASCADE,
    article_id  TEXT NOT NULL REFERENCES articles_propres (id) ON DELETE CASCADE,
    PRIMARY KEY (theme_id, article_id)
);
