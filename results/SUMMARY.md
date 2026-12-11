# Synthèse des résultats — tracker-mining

Mining the Third-Party Web in Vietnam: Tracker Ecosystem Discovery via Inclusion-Graph Analysis
IT4868E Web Mining, HUST. Branche `final-results`.

Tout chiffre ci-dessous vient d'un fichier `results/*.json` produit par du code commité.
Chaque JSON porte `_meta.git_commit`, le commit exact qui l'a écrit. **Aucun chiffre de ce
document n'a été recopié à la main depuis une sortie console.**

---

## 1. Jeu de données et crawl

| Chiffre | Valeur | Périmètre | Source | Figure |
|---|---|---|---|---|
| Sites visités | 7 781 | liste CrUX Vietnam, instantané 2026-09 | `tables_summary.json` | `fig_crawl_status` |
| Sites exploitables | 3 985 (51,2 %) | document principal + ≥ 1 sous-ressource | `tables_summary.json` | `fig_crawl_status` |
| Sites derrière un anti-bot | 1 003 (12,9 %) | tous statuts confondus | `tables_summary.json` | `fig_crawl_status` |
| Requêtes enregistrées | 449 595, dont 226 958 tierces | sites exploitables | `tables_summary.json` | — |
| Parent fiable | 95,47 % | requêtes tierces | `tables_summary.json` | — |
| Domaines tiers | 3 596 | — | `tables_summary.json` | `fig_longtail` |
| Paires site–domaine | 34 569 | — | `tables_summary.json` | `fig_depth_hist` |
| Profondeur ≥ 2 | 18 503 paires (53,5 %) | paires site–domaine | `site_domain.parquet` | `fig_depth_hist` |
| Domaines vus sur 1 seul site | 2 132 (59 %) | tous domaines | `graph_summary.json` | `fig_longtail` |

**Échecs du crawl** (`crawl_errors.json`, commit `f69d3dd`) : 2 041 erreurs réseau (26,2 %), dont
66,1 % de DNS, 21,6 % de connexion coupée, 9,3 % de réseau inaccessible.

**Contrôle DNS** (`dns_check.json`, commit `91c851c`) — le résultat le plus dérangeant du projet :
sur 100 domaines tirés au hasard (graine 42) parmi les 1 349 en `ERR_NAME_NOT_RESOLVED`,
**79 résolvent aujourd'hui** avec le résolveur système *et* avec 1.1.1.1. Seuls 21 % sont morts.
Ces échecs étaient donc transitoires, probablement dus au résolveur saturé par 12 onglets
simultanés. **Le jeu de données est une borne inférieure**, et un recrawl de ces 1 349 sites est
l'action à plus forte valeur ajoutée si le projet continue.

Le pilote est un **échantillon stratifié** par palier de rang CrUX (20 du palier 1 000, 81 du
5 000, 99 du 10 000), pas les 200 sites les plus populaires. Son profil d'échec (6 %, 100 % DNS)
ne prédisait en rien celui du crawl complet.

---

## 2. Vérité terrain

| Chiffre | Valeur | Périmètre | Source | Figure |
|---|---|---|---|---|
| Absents des **deux** listes | 48,8 % | domaines vus sur ≥ 1 site | `controls.json` | `fig_label_coverage` |
| Absents des deux listes | 30,9 % | ≥ 2 sites | `controls.json` | `fig_label_coverage` |
| Absents des deux listes | 19,7 % | ≥ 5 sites | `controls.json` | `fig_label_coverage` |
| Absents des deux listes | **13,4 %** | pondéré par les 34 569 paires | `controls.json` | `fig_label_coverage` |
| Domaines étiquetables | 606 (417 traceurs, 189 non) | labels `tracking` / `non_tracking` | `labels_summary.json` | — |
| Prévalence des positifs | 68,8 % | sur les 606 | `labels_summary.json` | — |
| Propriétaires identifiés | 566, dont 148 avec ≥ 2 domaines | — | `labels_summary.json` | — |

`unknown` = absent de Tracker Radar **et** d'EasyPrivacy. Écrire « absent de Tracker Radar »
serait inexact.

**Les deux chiffres 48,8 % et 13,4 % doivent figurer ensemble.** Le premier décrit les domaines,
le second ce qu'un visiteur rencontre réellement. Citer seulement le premier surestime le trou de
couverture d'un facteur 3,6.

---

## 3. RQ1 — classement (L03-1)

Source : `rq1_course.json` (commit `20fc1e8`), 2 014 nœuds ayant au moins une arête tiers → tiers.
IC à 95 % par bootstrap sur les paires, 2 000 tirages, graine 42.

| Mesure | ρ avec la prévalence | IC 95 % | Figure |
|---|---|---|---|
| PageRank ancré sur les sites | **0,775** | [0,752 ; 0,798] | `fig_rq1_spearman` |
| Degree prestige | 0,564 | [0,530 ; 0,598] | `fig_rq1_spearman` |
| PageRank uniforme (formule du cours) | 0,472 | [0,434 ; 0,507] | `fig_rq1_spearman` |
| Proximity prestige | 0,465 | [0,428 ; 0,503] | `fig_rq1_spearman` |
| Autorité HITS | 0,469 | [0,433 ; 0,506] | `fig_rq1_spearman` |
| Betweenness | 0,400 | [0,358 ; 0,441] | `fig_rq1_spearman` |

**Contrôle décisif** (`controls.json`) : ρ(PageRank ancré, `fp_loads`) = **0,595** [0,560 ; 0,629].
`fp_loads` est le vecteur de téléportation du PageRank ancré. Si ce ρ avait été proche de 1, la
mesure principale n'aurait été qu'un habillage de son propre vecteur d'entrée.

**Robustesse** : sur les domaines vus sur ≥ 2 sites, ρ(PageRank ancré, prévalence) = 0,790
[0,756 ; 0,820]. Les IC des deux périmètres se recouvrent.

**Ce que le graphe voit et que le comptage rate** (classement par *rapport* de rangs, pas par
différence : une différence absolue met en tête des domaines vus sur 5 sites) :
`seedtag.com` 191ᵉ → 23ᵉ, `recaptcha.net` 217ᵉ → 32ᵉ, `sparteo.com` 269ᵉ → 69ᵉ,
`adobedc.net` 374ᵉ → 96ᵉ. Ce sont des régies publicitaires.

**criteo.com**, le cas d'école (`controls.json`) : 249 sites, mais chargé directement par 22
seulement et atteint par une arête tiers → tiers sur **les 249**, `implicit_share` 0,855,
88 parents distincts (`gstatic.com` 70 sites, `criteo.net` 64, `doubleclick.net` 52).

Tableau : `results/tables/rq1_top15.csv` et `.tex`.

---

## 4. RQ3 — communautés (L03-2)

Source : `rq3_final.json` (commit `b97a32f`). Périmètre restreint : 244 domaines, 80 propriétaires,
943 arêtes. Trois filtres, chacun motivé : nœud non isolé dans G_co, domaine **pas sous un suffixe
de la section privée de la PSL** (critère fixé a priori, pas une liste de noms), propriétaire
possédant ≥ 2 domaines parmi ceux qui restent.

| Méthode | ARI | Modularité | Communautés | Hasard (1 000 tirages) | p |
|---|---|---|---|---|---|
| **Girvan–Newman** (cours) | **0,2569** | 0,5820 | 53 | −0,0002 ± 0,0065 | 0,001 |
| Louvain (passe à l'échelle) | 0,2496 | 0,5932 | 47 | +0,0001 ± 0,0065 | 0,001 |

Girvan–Newman complet : 943 passes de betweenness recalculées, 1,3 minute. Coupe à 88 arêtes
retirées (`fig_gn_modularity`).

**Variante de contrôle** : avec l'ancienne liste manuelle d'hébergeurs, ARI 0,2340 (GN) et
0,2369 (Louvain). La conclusion ne dépend pas du critère d'exclusion.

**Le NMI est inutilisable ici** : une partition entièrement en singletons, qui ne retrouve aucun
propriétaire, obtient NMI 0,90. C'est plus que la valeur observée sur le périmètre complet. Le NMI
n'est pas corrigé du hasard et mesure surtout le nombre de groupes. Il n'apparaît dans le rapport
qu'accompagné de ses trois points de référence (identique = 1, une seule communauté = 0, tous
singletons = 0,90).

**Composition** (`results/tables/rq3_communities.csv`) : Microsoft forme une communauté pure à
100 %, Google 47 %, HubSpot 57 %, Alibaba 44 %. La plus grande communauté (38 domaines) mélange
**23 propriétaires** autour de `criteo.com`, `adsrvr.org`, `adnxs.com` : c'est une pile
publicitaire déployée ensemble, pas une entreprise.

Réponse à RQ3 : **partiellement oui**. Un ARI de 0,26 est très au-dessus du hasard (p = 0,001) mais
loin de 1. Les communautés capturent d'abord des piles techniques, qui recoupent la propriété sans
s'y réduire.

Figures : `fig_gn_modularity`, `fig_community_sizes`, `fig_communities_graph`.

---

## 5. RQ2 — classification traceur / non-traceur (L03-2, L03-3, L02 §4)

Source : `rq2_classification.json` (commit `b97a32f`). 606 exemples (417 positifs, 189 négatifs),
400 groupes, 46 features. Validation croisée à 5 plis **groupée par propriétaire** ; un domaine
sans propriétaire forme son propre groupe.

| Modèle | Précision | Rappel | F1 | Précision moyenne | MCC |
|---|---|---|---|---|---|
| **GCN** (2 couches) | 0,851 ± 0,097 | 0,807 ± 0,064 | **0,820 ± 0,026** | 0,893 ± 0,074 | **0,472 ± 0,083** |
| node2vec + régression log. | 0,820 ± 0,097 | 0,756 ± 0,052 | 0,781 ± 0,042 | 0,868 ± 0,062 | 0,370 ± 0,116 |
| Régression logistique | 0,836 ± 0,103 | 0,737 ± 0,057 | 0,776 ± 0,033 | **0,901 ± 0,052** | 0,396 ± 0,084 |
| baseline « tout traceur » | 0,688 | 1,000 | *0,815* | 0,688 | 0,000 |
| baseline hasard | 0,688 | 0,500 | 0,579 | 0,688 | 0,000 |

**Le point à ne pas cacher** : sur le F1, le meilleur modèle (0,820) ne bat presque pas
« tout est un traceur » (0,815). Avec 69 % de positifs, le F1 ne discrimine rien. C'est la
précision moyenne (0,90 contre 0,688) et le MCC (0,47 contre 0) qui montrent que les modèles
apprennent réellement. C'est exactement pourquoi L02 §4 impose plusieurs métriques.

Figures : `fig_rq2_pr_curves` (11 points interpolés), `fig_rq2_metrics`.
Tableau : `results/tables/rq2_metrics.csv` et `.tex`.

---

## 6. Découverte

Source : `discovery.json` (commit `b7b66cd`). Le GCN entraîné sur les 606 étiquetés classe les
**452 domaines `unknown` vus sur ≥ 2 sites**. Les 30 premiers sont dans
`results/discovery_top30.csv`, avec une URL d'exemple et leurs parents fréquents.

Têtes de liste : `qipxcokfe.in` (p = 0,9996), `onmarketer.net` (0,9994), `autoads.asia` (0,9986),
`novaontech.com` (0,9986), `delivrfy.cloud` (0,9652, sur 38 sites).

**Non terminé** : `label_A` et `label_B` sont vides. Une fois annotées à deux,
`python -m tm.discover.evaluate` calcule le κ de Cohen, p(i) à chaque rang, la précision moyenne,
et trace `fig_discovery_precision`. Le script refuse de tourner tant que les colonnes sont vides.

---

## 7. Limites

1. **L'effet de la concurrence du crawl n'a pas été mesuré.** 12 onglets au premier passage,
   10 à la 2ᵉ passe. Le contrôle DNS suggère fortement que cette concurrence a causé des échecs :
   79 % des « domaines morts » ne l'étaient pas. Le vérifier demande de recrawler un échantillon à
   deux concurrences.
2. **La moitié des sites n'est pas exploitable**, dont 1 003 derrière un anti-bot. L'échantillon
   est biaisé vers les sites qui acceptent un navigateur automatisé.
3. **Une seule visite, une seule IP, un seul moment**, sans clic sur les bannières de consentement.
   Les sites qui ne chargent leurs traceurs qu'après acceptation sont sous-mesurés.
4. **La section privée de la PSL gonfle le nombre de domaines** : `fonts.googleapis.com` est
   distinct de `google.com`. Choix délibéré et testé, mais à annoncer. C'est aussi ce qui motive le
   filtre de RQ3.
5. **La longue traîne domine toute moyenne brute.** 59 % des domaines sont vus une seule fois.
   Trois chiffres changent de sens selon le seuil : part d'inconnus (48,8 % → 13,4 %),
   `implicit_share` (0,333 → 0,566 pour ≥ 5 sites), ARI de RQ3 (0,020 sur tout → 0,257 restreint).
6. **Tracker Radar est à la fois la vérité terrain et l'objet d'étude.** Légitime pour dire « cette
   base ignore ces domaines », pas pour dire « ces domaines sont des traceurs ». D'où l'annotation
   manuelle, qui reste à faire.
7. **606 exemples seulement** pour RQ2, et des IC larges (écart-type du MCC jusqu'à 0,12 entre
   plis). Les écarts entre modèles sont du même ordre que leur variabilité.
8. **Les collecteurs purs ne sont pas des traceurs prouvés** : sur les 951 nœuds sans arête
   sortante, 76 % n'ont aucune étiquette et 14,8 % seulement sont `tracking`.

## 8. Replis utilisés

| Étape | Prévu | Fait | Pourquoi |
|---|---|---|---|
| node2vec | Word2Vec skip-gram (gensim) | SVD de la co-occurrence PPMI des marches | gensim ne compile pas contre numpy 2. Les marches biaisées α_pq sont bien celles du cours et sont testées. |
| Girvan–Newman | limiter à 300 domaines si > 45 min | **non utilisé** | une passe mesurée à 0,080 s, total 1,3 min sur les 943 arêtes |
| GCN | version linéaire Â²X si PyTorch bloque | **non utilisé** | torch 2.15.0+cpu installé et entraîné |
| Contrôle DNS | sauter si dnspython ou réseau bloquent | **non utilisé** | dnspython installé, 100 domaines testés |

## 9. Figures

| Fichier | Ce qu'elle montre | Section du rapport | Slide ? |
|---|---|---|---|
| `fig_crawl_status` | statuts du crawl, erreurs par famille, anti-bot | Datasets | oui |
| `fig_depth_hist` | profondeur des paires site–domaine (1, 2, 3, ≥ 4) | Datasets | oui |
| `fig_label_coverage` | part absente des deux listes, par seuil et pondérée | Datasets / Discussion | **oui, essentielle** |
| `fig_longtail` | nombre de sites par domaine, log-log | Datasets | non (annexe) |
| `fig_pagerank_vs_prevalence` | PageRank contre comptage, log-log, domaines annotés | RQ1 | oui |
| `fig_rq1_spearman` | ρ de chaque mesure avec son IC | RQ1 | **oui, essentielle** |
| `fig_hits_hub_authority` | hub contre autorité | RQ1 | oui |
| `fig_inclusion_subgraph` | top 30 du PageRank, disposition circulaire | RQ1 | oui |
| `fig_gn_modularity` | modularité au fil des retraits, coupe marquée | RQ3 | oui |
| `fig_community_sizes` | tailles des communautés, GN contre Louvain | RQ3 | non |
| `fig_communities_graph` | périmètre restreint coloré par communauté | RQ3 | **oui, essentielle** |
| `fig_rq2_pr_curves` | P-R interpolée à 11 points, par modèle | RQ2 | oui |
| `fig_rq2_metrics` | F1, précision moyenne, MCC, avec baselines | RQ2 | **oui, essentielle** |
| `fig_discovery_precision` | p(i) au rang i après annotation | Découverte | oui — **à produire** |

Chaque figure existe en PNG 200 dpi et en PDF dans `results/figures/`.

## 10. Traçabilité

| Fichier | Commit qui l'a produit |
|---|---|
| `tables_summary.json`, `labels_summary.json`, `graph_summary.json`, `rank_summary.json` | `9fd800c` |
| `crawl_errors.json` | `f69d3dd` |
| `controls.json`, `rq3_communities.json` | `eee84d2` |
| `dns_check.json` | `91c851c` |
| `rq1_course.json` | `20fc1e8` |
| `rq2_classification.json`, `rq3_final.json` | `b97a32f` |
| `discovery.json` | `b7b66cd` |

Reproduction complète depuis un dépôt propre :

```bash
make shards && make crawl SHARD=0   # puis 1, 2, 3
make retry && make pipeline
python -m tm.crawl.errors --crawl data/raw/full --compare data/raw/pilot
python -m tm.crawl.dns_check --crawl data/raw/full --sample 100
python -m tm.features.build
python -m tm.eval.controls
python -m tm.eval.rq1_course
make rq3 && python -m tm.eval.rq3_final
python -m tm.eval.classify
python -m tm.discover.top_unknown
python -m tm.eval.figures
```
