"""Regroupement par thèmes (TD 5) : un run = articles des dernières 24 h → vecteurs → HDBSCAN →
noms des thèmes → enregistrement tracé dans `runs`, `themes` et `articles_themes`.

Commandes :
  python -m gazette.themes            lance un run et affiche les thèmes du jour
  python -m gazette.themes dernier    affiche les thèmes du dernier run, sans relancer
  python -m gazette.themes runs       liste les derniers runs et leurs métriques
"""

import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
from pathlib import Path

import psycopg
import yaml

from gazette.clustering import hash_entree, hash_parametres, nommer, regrouper
from gazette.embeddings import Encodeur, texte_article, vecteurs

CONFIG = Path(os.environ.get("GAZETTE_CONFIG_THEMES", "config/clustering.yaml"))


def charger_config(chemin: Path = CONFIG) -> dict:
    return yaml.safe_load(chemin.read_text(encoding="utf-8"))


def version_code() -> str:
    """Version du code qui a produit le run (le commit, s'il est fourni à l'image)."""
    commit = os.environ.get("GAZETTE_COMMIT")
    return f"gazette {version('gazette')}" + (f" ({commit})" if commit else "")


def articles_de_la_fenetre(conn: psycopg.Connection, debut: datetime, fin: datetime) -> list[dict]:
    curseur = conn.execute(
        "SELECT id, source, titre, extrait FROM articles_propres "
        "WHERE publie_le >= %s AND publie_le <= %s ORDER BY id",
        (debut, fin),
    )
    colonnes = [c.name for c in curseur.description]
    return [dict(zip(colonnes, ligne, strict=True)) for ligne in curseur]


def dernier_run(conn: psycopg.Connection) -> dict | None:
    ligne = conn.execute(
        "SELECT id, hash_entree, parametres FROM runs ORDER BY debut DESC LIMIT 1"
    ).fetchone()
    return {"id": ligne[0], "hash_entree": ligne[1], "parametres": ligne[2]} if ligne else None


def executer(
    conn: psycopg.Connection,
    config: dict | None = None,
    maintenant: datetime | None = None,
    encodeur: Encodeur | None = None,
) -> dict:
    """Un run complet. Ne refait rien si les articles et les paramètres n'ont pas changé."""
    config = config or charger_config()
    debut_run = time.monotonic()
    fin = maintenant or datetime.now(timezone.utc)
    debut = fin - timedelta(hours=config["fenetre_heures"])

    articles = articles_de_la_fenetre(conn, debut, fin)
    empreinte = hash_entree([a["id"] for a in articles])
    precedent = dernier_run(conn)
    if (
        precedent
        and precedent["hash_entree"] == empreinte
        and hash_parametres(precedent["parametres"]) == hash_parametres(config)
    ):
        return {"statut": "inchange", "run_id": precedent["id"], "nombre_articles": len(articles)}

    nom_modele = config["embeddings"]["modele"]
    matrice, encodes = vecteurs(
        conn, articles, nom_modele, encodeur, config["embeddings"].get("batch_size", 32)
    )
    etiquettes, metriques = regrouper(matrice, **config["clustering"]) if articles else (
        [], {"nombre_articles": 0, "nombre_themes": 0}
    )

    groupes: dict[int, list[dict]] = {}
    for article, etiquette in zip(articles, list(etiquettes), strict=True):
        if etiquette != -1:
            groupes.setdefault(int(etiquette), []).append(article)
    mots = nommer(
        {g: [texte_article(a) for a in arts] for g, arts in groupes.items()},
        config["mots_cles"]["nombre_max"],
    )
    # Rang : d'abord les sujets couverts par le plus de journaux, puis les plus gros.
    ordre = sorted(groupes, key=lambda g: (-len({a["source"] for a in groupes[g]}), -len(groupes[g]), g))

    run_id = f"{fin:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
    metriques |= {"articles_encodes": encodes, "duree_s": round(time.monotonic() - debut_run, 2)}
    with conn.transaction():
        conn.execute(
            "INSERT INTO runs (id, debut, fin, fenetre_debut, fenetre_fin, hash_entree, "
            "nombre_articles, modele_embedding, version_code, parametres, metriques) "
            "VALUES (%s, %s, now(), %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                run_id, fin, debut, fin, empreinte, len(articles), nom_modele, version_code(),
                json.dumps(config), json.dumps(metriques),
            ),
        )
        for rang, g in enumerate(ordre, start=1):
            mots_cles = mots.get(g) or []
            nom = " · ".join(mots_cles[:3]) or f"Thème {rang}"
            theme_id = conn.execute(
                "INSERT INTO themes (run_id, rang, nom, mots_cles, taille, nb_sources) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (run_id, rang, nom, mots_cles, len(groupes[g]), len({a["source"] for a in groupes[g]})),
            ).fetchone()[0]
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO articles_themes (theme_id, article_id) VALUES (%s, %s)",
                    [(theme_id, a["id"]) for a in groupes[g]],
                )
    return {"statut": "ok", "run_id": run_id, **metriques}


def afficher_themes(conn: psycopg.Connection, run_id: str, nombre: int = 10) -> None:
    lignes = conn.execute(
        "SELECT rang, nom, taille, nb_sources FROM themes WHERE run_id = %s ORDER BY rang LIMIT %s",
        (run_id, nombre),
    ).fetchall()
    print(f"Run {run_id} : {len(lignes)} premiers thèmes")
    for rang, nom, taille, nb_sources in lignes:
        print(f"{rang:>3}. {nom}  ({taille} articles, {nb_sources} journaux)")


def main() -> None:
    from gazette.db import connexion, migrer

    commande = sys.argv[1] if len(sys.argv) > 1 else "executer"
    with connexion() as conn:
        migrer(conn)
        if commande == "executer":
            resultat = executer(conn)
            print(json.dumps(resultat, ensure_ascii=False))
            afficher_themes(conn, resultat["run_id"])
        elif commande == "dernier":
            precedent = dernier_run(conn)
            if precedent:
                afficher_themes(conn, precedent["id"])
            else:
                print("Aucun run.")
        elif commande == "runs":
            for rid, n, m in conn.execute(
                "SELECT id, nombre_articles, metriques FROM runs ORDER BY debut DESC LIMIT 10"
            ):
                print(f"{rid}  {n} articles  {m.get('nombre_themes')} thèmes  "
                      f"isolés={m.get('part_isoles')}  silhouette={m.get('silhouette')}")
        else:
            sys.exit("Commande inconnue (attendu : executer, dernier, runs)")


if __name__ == "__main__":
    main()
