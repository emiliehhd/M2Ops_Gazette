"""Regroupement des articles (HDBSCAN), métriques du run et nommage des thèmes (c-TF-IDF).

Fonctions pures : des vecteurs et des textes en entrée, des étiquettes et des noms en sortie.
Pas de base, pas de modèle : tout se teste sur des exemples construits.
"""

import hashlib
import json
import re

import numpy as np
from sklearn.cluster import HDBSCAN
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score

# scikit-learn n'a de liste de mots vides qu'en anglais : la nôtre, en français.
MOTS_VIDES_FR = sorted(
    set(
        re.split(r"\s+", """
        a afin ai aie aient ainsi alors apres au aucun aucune aujourd auprès aussi autre autres aux
        avant avec avoir avait avant ayant bien bon car ce ceci cela celle celles celui cependant
        certains ces cet cette ceux chaque chez ci comme comment contre d dans de des depuis deux
        dire dit doit donc dont du elle elles en encore entre est et etaient etait ete etre eu fait
        faire fois font hors il ils je jusqu l la le les leur leurs lors lui m ma mais me meme mes
        moi moins mon n ne ni non nos notre nous on ont ou où par parce pas peu peut plus plusieurs
        pour pourquoi qu quand que quel quelle quelles quels qui quoi s sa sans se selon ses si
        sien son sont sous sur ta te tes toi ton tous tout toute toutes tres trop tu un une vers
        voici voila vos votre vous y à ça ès été être après très déjà où même entre selon
        """.strip())
    )
)


def hash_entree(article_ids: list[str]) -> str:
    """Empreinte SHA-256 des identifiants d'articles (dans l'ordre trié) : mêmes entrées, même hash."""
    return hashlib.sha256(",".join(sorted(article_ids)).encode()).hexdigest()


def hash_parametres(parametres: dict) -> str:
    return hashlib.sha256(json.dumps(parametres, sort_keys=True).encode()).hexdigest()


def regrouper(
    vecteurs: np.ndarray,
    min_cluster_size: int = 2,
    min_samples: int = 1,
    metric: str = "cosine",
    cluster_selection_epsilon: float = 0.15,
) -> tuple[np.ndarray, dict]:
    """HDBSCAN : renvoie une étiquette par article (-1 = isolé) et les métriques du run."""
    n = len(vecteurs)
    if n < max(2, min_cluster_size):
        return np.full(n, -1), metriques_du_run(np.full(n, -1), vecteurs, metric)
    etiquettes = HDBSCAN(
        min_cluster_size=min_cluster_size,
        min_samples=min_samples,
        metric=metric,
        cluster_selection_epsilon=cluster_selection_epsilon,
        copy=True,
    ).fit_predict(vecteurs)
    return etiquettes, metriques_du_run(etiquettes, vecteurs, metric)


def metriques_du_run(etiquettes: np.ndarray, vecteurs: np.ndarray, metric: str = "cosine") -> dict:
    """Ce qu'on suit d'un run à l'autre : nombre de thèmes, part d'isolés, tailles, silhouette."""
    n = len(etiquettes)
    groupes = sorted(set(etiquettes.tolist()) - {-1})
    tailles = [int((etiquettes == g).sum()) for g in groupes]
    dans_un_theme = etiquettes != -1
    silhouette = None
    if len(groupes) >= 2 and dans_un_theme.sum() > len(groupes):
        silhouette = round(
            float(silhouette_score(vecteurs[dans_un_theme], etiquettes[dans_un_theme], metric=metric)),
            4,
        )
    return {
        "nombre_articles": n,
        "nombre_themes": len(groupes),
        "part_isoles": round(float((~dans_un_theme).mean()), 4) if n else 0.0,
        "taille_max": max(tailles, default=0),
        "taille_mediane": float(np.median(tailles)) if tailles else 0.0,
        "silhouette": silhouette,  # entre -1 et 1 : plus c'est haut, mieux les thèmes sont séparés
    }


def nommer(textes_par_theme: dict[int, list[str]], nombre_mots: int = 5) -> dict[int, list[str]]:
    """c-TF-IDF : chaque thème devient un document ; ses mots-clés sont ceux qui le distinguent."""
    if not textes_par_theme:
        return {}
    ids = sorted(textes_par_theme)
    documents = [" ".join(textes_par_theme[i]) for i in ids]
    vectoriseur = TfidfVectorizer(
        stop_words=MOTS_VIDES_FR,
        token_pattern=r"(?u)\b[^\W\d_]{3,}\b",  # des mots d'au moins 3 lettres, pas de nombres
        ngram_range=(1, 2),
        lowercase=True,
    )
    try:
        matrice = vectoriseur.fit_transform(documents)
    except ValueError:  # aucun mot utilisable
        return {i: [] for i in ids}
    vocabulaire = vectoriseur.get_feature_names_out()
    resultat = {}
    for ligne, i in enumerate(ids):
        scores = matrice[ligne].toarray().ravel()
        ordre = [j for j in np.argsort(-scores, kind="stable") if scores[j] > 0]
        mots: list[str] = []
        for j in ordre:  # pas de mot déjà contenu dans un bigramme retenu (« tempête » et « tempête ciaran »)
            terme = vocabulaire[j]
            if not any(terme in m or m in terme for m in mots):
                mots.append(terme)
            if len(mots) == nombre_mots:
                break
        resultat[i] = mots
    return resultat
