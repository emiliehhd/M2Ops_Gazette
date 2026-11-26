"""Vectorisation des articles (embeddings), avec un cache en base : un article n'est encodé qu'une fois."""

from typing import Protocol

import numpy as np
import psycopg


class Encodeur(Protocol):
    def encode(self, textes: list[str], **options) -> np.ndarray: ...


def charger_modele(nom: str) -> Encodeur:
    """Charge le modèle sentence-transformers (téléchargé au premier appel, puis en cache disque)."""
    # Import tardif : la bibliothèque est lourde, et inutile aux tests (qui passent un faux modèle).
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(nom, device="cpu")


def texte_article(article: dict) -> str:
    titre = (article.get("titre") or "").strip()
    extrait = (article.get("extrait") or "").strip()
    return f"{titre}. {extrait}" if extrait else titre


def vecteurs(
    conn: psycopg.Connection,
    articles: list[dict],
    nom_modele: str,
    encodeur: Encodeur | None = None,
    batch_size: int = 32,
) -> tuple[np.ndarray, int]:
    """Vecteurs des articles, dans leur ordre. Renvoie aussi le nombre d'articles encodés ce run."""
    if not articles:
        return np.zeros((0, 0)), 0
    ids = [a["id"] for a in articles]
    cache = dict(
        conn.execute(
            "SELECT article_id, vecteur FROM embeddings WHERE modele = %s AND article_id = ANY(%s)",
            (nom_modele, ids),
        ).fetchall()
    )
    a_encoder = [a for a in articles if a["id"] not in cache]
    if a_encoder:
        encodeur = encodeur or charger_modele(nom_modele)
        nouveaux = encodeur.encode(
            [texte_article(a) for a in a_encoder],
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO embeddings (article_id, modele, vecteur) VALUES (%s, %s, %s) "
                "ON CONFLICT DO NOTHING",
                [(a["id"], nom_modele, v.tolist()) for a, v in zip(a_encoder, nouveaux, strict=True)],
            )
        for a, v in zip(a_encoder, nouveaux, strict=True):
            cache[a["id"]] = v.tolist()
    return np.array([cache[i] for i in ids], dtype=float), len(a_encoder)
