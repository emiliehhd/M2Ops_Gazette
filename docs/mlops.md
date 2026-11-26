# Thèmes et MLOps (TD 5)

## 1. Ce que fait un run

Le DAG `collecte_flux` lance la tâche `regrouper` après le nettoyage, toutes les 30 min :

1. **Sélection** : les articles de `articles_propres` publiés dans les **24 dernières heures**.
2. **Vecteurs** : `titre. extrait` → modèle `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions,
   vecteurs normalisés). Chaque vecteur est **mis en cache** dans la table `embeddings` : un article
   n'est encodé qu'une fois.
3. **Regroupement** : **HDBSCAN** (distance cosinus). Il trouve seul le nombre de thèmes et laisse les
   articles isolés hors thème (étiquette −1).
4. **Noms** : **c-TF-IDF** : chaque thème devient un document ; ses mots-clés sont ceux qui le
   distinguent des autres thèmes (liste de mots vides **française**, mots d'au moins 3 lettres,
   unigrammes et bigrammes). Nom du thème = ses 3 premiers mots-clés.
5. **Rang** : d'abord les thèmes couverts par le plus de **journaux**, puis les plus gros.
6. **Traçabilité** : le run est écrit dans `runs`, ses thèmes dans `themes`, leurs articles dans
   `articles_themes` (migration `004_creer_tables_themes.sql`).

**Pas de run inutile** : si les articles de la fenêtre (empreinte `hash_entree`) et les paramètres
sont identiques au dernier run, rien n'est recalculé (`statut: inchange`).

## 2. Ce qu'un run garde (table `runs`)

| Colonne | Pourquoi |
|---|---|
| `id` | `AAAAMMJJTHHMMSSZ-xxxxxx` : date du run + suffixe unique |
| `fenetre_debut`, `fenetre_fin` | Quels articles ont été pris |
| `hash_entree` | Empreinte des identifiants d'articles : mêmes entrées → même empreinte |
| `modele_embedding`, `parametres` | Le modèle et **toute** la configuration (`config/clustering.yaml`) |
| `version_code` | La version du paquet `gazette` (et le commit si `GAZETTE_COMMIT` est fourni) |
| `metriques` | `nombre_themes`, `part_isoles`, `taille_max`, `taille_mediane`, `silhouette`, `articles_encodes`, `duree_s` |

Avec l'empreinte, les paramètres, le modèle et la version du code, un run se **rejoue** et se
**compare** à un autre.

## 3. Choix et alternatives écartées

| Composant | Retenu | Écartés, et pourquoi |
|---|---|---|
| Vecteurs | `paraphrase-multilingual-MiniLM-L12-v2` (≈ 120 Mo, CPU, multilingue) | TF-IDF seul (ne comprend pas les synonymes : « budget » ≠ « loi de finances ») ; API payante (budget zéro, réseau) |
| Regroupement | HDBSCAN | K-Means (nombre de thèmes fixé à l'avance, alors qu'il change chaque jour ; force les articles isolés dans un groupe) ; BERTopic (dépendances lourdes pour ce qu'on en utilise) |
| Noms | c-TF-IDF | LLM (hors cadrage, non reproductible, coûteux) |
| Suivi des runs | Tables PostgreSQL `runs` / `themes` | MLflow (un service de plus à exploiter ; à reconsidérer au TD 6 pour le registre de modèles) |

## 4. Réglages (`config/clustering.yaml`)

| Paramètre | Valeur | Effet |
|---|---|---|
| `fenetre_heures` | 24 | Contrainte du cadrage : un article de l'édition a moins de 24 h |
| `clustering.min_cluster_size` | 2 | Un thème = au moins 2 articles |
| `clustering.min_samples` | 1 | Peu conservateur : plus de thèmes, moins d'isolés |
| `clustering.metric` | cosine | Distance adaptée aux vecteurs de phrases |
| `clustering.cluster_selection_epsilon` | 0,15 | Fusionne les thèmes très proches |
| `mots_cles.nombre_max` | 5 | Mots-clés gardés par thème |

Changer un réglage = changer ce fichier, dans une pull request : le run suivant le trace.

## 5. Consulter

```bash
docker compose run --rm app python -m gazette.themes            # lance un run, affiche les thèmes
docker compose run --rm app python -m gazette.themes dernier    # thèmes du dernier run
docker compose run --rm app python -m gazette.themes runs       # 10 derniers runs et métriques
```

## 6. Limites connues

- La **silhouette** n'est qu'un indicateur de séparation, pas de qualité éditoriale : il faut aussi
  regarder les thèmes (sont-ils un vrai sujet ?).
- Le premier run télécharge le modèle (≈ 120 Mo, dans `data/hf_cache`) : il faut Internet une fois.
- Les seuils (`min_cluster_size`, `epsilon`) sont à **évaluer** sur plusieurs jours : c'est le TD 6.
