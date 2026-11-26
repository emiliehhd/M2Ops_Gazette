"""Regroupement par thèmes : fonctions pures, puis un run complet en base avec un faux modèle."""

from datetime import datetime, timedelta, timezone

import numpy as np

from gazette.clustering import MOTS_VIDES_FR, hash_entree, nommer, regrouper
from gazette.db import migrer
from gazette.themes import executer

MAINTENANT = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
CONFIG = {
    "fenetre_heures": 24,
    "embeddings": {"modele": "faux-modele", "batch_size": 8},
    "clustering": {"min_cluster_size": 2, "min_samples": 1, "metric": "cosine",
                   "cluster_selection_epsilon": 0.15},
    "mots_cles": {"nombre_max": 5},
}


def test_hash_entree_ne_depend_pas_de_l_ordre():
    assert hash_entree(["b", "a"]) == hash_entree(["a", "b"])
    assert hash_entree(["a"]) != hash_entree(["a", "b"])


def test_regrouper_trouve_deux_themes_et_un_isole():
    vecteurs = np.array([[1, 0, 0], [0.99, 0.05, 0], [0.98, 0.02, 0.01],
                         [0, 1, 0], [0.03, 0.99, 0], [0, 0, 1]], dtype=float)
    etiquettes, m = regrouper(vecteurs)
    assert len(set(etiquettes[:3])) == 1 and len(set(etiquettes[3:5])) == 1
    assert etiquettes[0] != etiquettes[3] and etiquettes[5] == -1
    assert m["nombre_themes"] == 2 and m["part_isoles"] == round(1 / 6, 4)
    assert m["silhouette"] is not None and m["silhouette"] > 0.5


def test_regrouper_trop_peu_d_articles():
    etiquettes, m = regrouper(np.array([[1.0, 0.0]]))
    assert list(etiquettes) == [-1] and m["nombre_themes"] == 0


def test_nommer_sans_mots_vides_et_distinctif():
    noms = nommer({
        0: ["La tempête Ciaran frappe la Bretagne", "Tempête Ciaran : des milliers de foyers privés"],
        1: ["Le budget 2027 adopté à l'Assemblée", "Budget : les députés votent le texte"],
    })
    assert any("tempête" in m for m in noms[0]) and any("budget" in m for m in noms[1])
    assert not set(noms[0]) & set(MOTS_VIDES_FR)
    assert not any("budget" in m for m in noms[0])


class FauxModele:
    """Range chaque texte selon un mot repère, comme le ferait un vrai modèle de langue."""

    def __init__(self):
        self.encodes = 0

    def encode(self, textes, **options):
        self.encodes += len(textes)
        reperes = ["tempête", "budget", "football"]
        sortie = []
        for t in textes:
            v = np.array([1.0 if r in t.lower() else 0.0 for r in reperes] + [0.05])
            sortie.append(v / np.linalg.norm(v))
        return np.array(sortie)


def _articles(conn, titres):
    for i, (source, titre) in enumerate(titres):
        conn.execute(
            "INSERT INTO articles_propres (id, source, lien, titre, extrait, publie_le, recupere_le) "
            "VALUES (%s, %s, %s, %s, '', %s, %s)",
            (f"a{i}", source, f"https://ex.fr/{i}", titre,
             MAINTENANT - timedelta(hours=2), MAINTENANT - timedelta(hours=1)),
        )
    conn.commit()


TITRES = [
    ("Le Monde", "La tempête Ciaran frappe la Bretagne"),
    ("Ouest-France", "Tempête Ciaran : des milliers de foyers privés d'électricité"),
    ("Sud Ouest", "Tempête : la côte atlantique en alerte"),
    ("Le Figaro", "Budget 2027 : l'Assemblée adopte le texte"),
    ("Libération", "Budget : les députés votent dans la nuit"),
    ("La Croix", "Football : victoire des Bleues"),
]


def test_run_complet_trace_et_rejouable(conn):
    migrer(conn)
    _articles(conn, TITRES)
    modele = FauxModele()

    r = executer(conn, CONFIG, MAINTENANT, modele)
    assert r["statut"] == "ok" and r["nombre_themes"] == 2 and r["articles_encodes"] == 6
    themes = conn.execute(
        "SELECT rang, nb_sources, taille, mots_cles FROM themes WHERE run_id = %s ORDER BY rang",
        (r["run_id"],),
    ).fetchall()
    assert [(rang, nb, taille) for rang, nb, taille, _ in themes] == [(1, 3, 3), (2, 2, 2)]
    assert any("tempête" in m for m in themes[0][3])
    run = conn.execute(
        "SELECT nombre_articles, modele_embedding, parametres, version_code FROM runs WHERE id = %s",
        (r["run_id"],),
    ).fetchone()
    assert run[0] == 6 and run[1] == "faux-modele" and run[2] == CONFIG and run[3].startswith("gazette")

    # Mêmes articles, mêmes paramètres : rien n'est refait.
    assert executer(conn, CONFIG, MAINTENANT, modele)["statut"] == "inchange"

    # Paramètres changés : nouveau run, mais les vecteurs viennent du cache.
    autre = CONFIG | {"mots_cles": {"nombre_max": 3}}
    r2 = executer(conn, autre, MAINTENANT, modele)
    assert r2["statut"] == "ok" and r2["articles_encodes"] == 0 and modele.encodes == 6
    assert conn.execute("SELECT count(*) FROM runs").fetchone()[0] == 2


def test_fenetre_de_24_heures(conn):
    migrer(conn)
    _articles(conn, TITRES[:2])
    vieux = MAINTENANT + timedelta(days=3)  # plus aucun article dans la fenêtre
    r = executer(conn, CONFIG, vieux, FauxModele())
    assert r["statut"] == "ok" and r["nombre_themes"] == 0
