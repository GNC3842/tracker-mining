# Méthode : l'ordre des étapes, et la justification de chaque choix

Document de référence du projet **tracker-mining** (IT4868E Web Mining, HUST).
Il répond à deux questions :

1. **Partie A** — dans quel ordre tout s'enchaîne, quel fichier fait quoi, avec quelles fonctions.
2. **Partie B** — pour chaque fichier, pourquoi chaque fonction, chaque paramètre et chaque
   formule sont ce qu'ils sont.

Les chiffres cités viennent de `results/*.json` ; la synthèse des résultats est dans
`results/SUMMARY.md`. Ce document-ci explique la **méthode**, pas les résultats.

---

# Partie A — L'ordre des étapes

Principe d'architecture, posé dès le départ : **une étape = un module qui lit des fichiers et en
écrit d'autres**. Aucune étape ne garde d'état en mémoire entre deux exécutions, donc chacune
peut être relancée seule.

```
data/ref/           données de référence (versionnées, jamais modifiées)
   │
   ├─ E1 prepare_sites ──► data/ref/sites_top.txt, sites_pilot.txt
   │
   ├─ E2 shard ──► data/raw/shards/      ─┐
   │  E2 crawl ──► data/raw/full/*.jsonl  │ non versionné (625 Mo)
   │  E2 failed + crawl ──► crawl_retry.jsonl
   │
   ├─ E3 build_tables ──► data/interim/*.parquet
   ├─ E4 labels ──────► data/interim/labels.parquet      ← SEUL fichier d'étiquettes
   ├─ E5 graph.build ─► g_inc.npz, g_co.npz, b_site_domain.npz, nodes.parquet
   ├─ E6 rank.run ────► ranks.parquet
   ├─ E7 features ────► features.parquet                  ← ne lit JAMAIS les labels
   │
   └─ analyses ──► results/*.json, results/figures/, results/tables/
```

## Tableau d'enchaînement

| # | Étape | Commande | Entrées | Sorties | Modules et fonctions |
|---|---|---|---|---|---|
| E1 | Liste de sites | `python -m tm.crawl.prepare_sites` | CrUX `202609.csv` | `sites_top.txt`, `sites_pilot.txt` | `prepare_sites.read_crux`, `dedup`, `stratified_pilot`, `public_suffix`, `write_list` |
| E2a | Découpage | `make shards` | `sites_top.txt` | `data/raw/shards/sites_shard_{0..3}.txt` | `crawl.shard.shard_of` |
| E2b | Crawl | `make crawl SHARD=i` | un lot | `crawl_shard_i.jsonl` | `crawl.crawl.read_sites`, `done_sites`, `stack_urls` |
| E2c | 2ᵉ passe | `make retry` | `data/raw/full/` | `crawl_retry.jsonl` | `crawl.failed.main`, puis `crawl.crawl` |
| E3 | Tables | `make tables` | `data/raw/full/` | `sites`, `requests`, `site_domain`, `edges_inc`, `cookies` (.parquet) | `parse.build_tables.build`, `is_usable`, `write_tables`, `summarize` ; `parse.resolve.parent_of`, `resolve_site` |
| E4 | Étiquettes | `make labels` | `site_domain.parquet` + `data/ref/` | `labels.parquet` | `labels.labels.build_labels`, `summarize` ; `labels.rules.load_tracker_radar`, `load_easyprivacy`, `label_domain`, `aggregate_to_registrable` |
| E5 | Graphes | `make graphs` | `site_domain`, `edges_inc` | `g_inc.npz`, `g_co.npz`, `b_site_domain.npz`, `nodes.parquet`, `sites_index.parquet` | `graph.build.build_bipartite`, `build_inclusion`, `build_cooccurrence`, `implicit_share`, `graph_stats` |
| E6 | Classements | `make rank` | `g_inc.npz`, `nodes.parquet` | `ranks.parquet`, `rank_summary.json` | `rank.run.main`, `site_teleport`, `rho` ; `rank.pagerank.pagerank`, `binarize`, `transition_matrix` ; `rank.hits.hits` |
| E7 | Features | `python -m tm.features.build` | `requests`, `cookies`, `site_domain`, `ranks` | `features.parquet` | `features.build.request_features`, `cookie_features`, `graph_features`, `url_tail` |

### Analyses (ordre indifférent entre elles, toutes après E7)

| Analyse | Commande | Sortie | Fonctions clés |
|---|---|---|---|
| Diagnostic des échecs | `python -m tm.crawl.errors --crawl data/raw/full --compare data/raw/pilot` | `crawl_errors.json` + échantillon de 100 sites | `classify`, `count_errors`, `summarize` |
| Contrôle DNS | `python -m tm.crawl.dns_check --sample 100` | `dns_check.json` | `verdict`, `check_domains`, `_resolve` |
| Contrôles par seuil | `python -m tm.eval.controls` | `controls.json` | `unknown_coverage`, `spearman_ci`, `rq1_robustness`, `implicit_share`, `collectors_by_label`, `focus_domain` |
| **RQ1** | `python -m tm.eval.rq1_course` | `rq1_course.json`, `tables/rq1_top15.*` | `rank_gaps`, `to_latex` ; `rank.prestige.degree_prestige`, `proximity_prestige`, `betweenness` |
| **RQ3** (Louvain) | `make rq3` | `communities.parquet`, `rq3_communities.json` | `graph.communities.louvain`, `modularity` ; `eval.communities.ari_nmi`, `restrict`, `nmi_reference_points` |
| **RQ3** (final) | `python -m tm.eval.rq3_final` | `rq3_final.json`, `tables/rq3_communities.*` | `perimeter`, `evaluate`, `composition`, `random_baseline` ; `graph.girvan_newman.girvan_newman`, `partition_to_map` |
| **RQ2** | `python -m tm.eval.classify` | `rq2_classification.json`, `tables/rq2_metrics.*` | `run_cv`, `fold_metrics`, `interpolated_precision`, `baselines` ; `features.node2vec.embed_variants` ; `features.gcn.fit_predict` |
| Découverte | `python -m tm.discover.top_unknown` | `discovery_top30.csv`, `discovery.json` | `context_columns` ; `gcn.fit_predict` |
| Découverte (après annotation) | `python -m tm.discover.evaluate` | `discovery_eval.json`, `fig_discovery_precision` | `precision_at_k`, `average_precision` ; `feasibility.kappa.cohen_kappa` |
| Figures | `python -m tm.eval.figures` | 13 figures PNG + PDF | `eval.figures.fig_*`, `save`, `load_context` |

### Dépendances réelles entre étapes

- **E6 doit précéder E7** : `features.build.graph_features` lit `ranks.parquet`.
- **E7 doit précéder RQ2 et la découverte** : les deux lisent `features.parquet`.
- **RQ3 Louvain (`make rq3`) doit précéder `rq3_final`** : celui-ci ne recalcule pas
  `communities.parquet`, il lit les partitions.
- **Les figures passent en dernier** : `load_context` lit `rq1_course.json`, `rq3_final.json`,
  `rq2_classification.json`, `controls.json` et `crawl_errors.json`.
- **E4 est indépendante de E5–E7** : aucun module de features ou de graphe ne lit
  `labels.parquet` (vérifié par `tests/test_leakage.py`).

### Reproduction complète

```bash
make shards && make crawl SHARD=0   # puis 1, 2, 3
make retry && make pipeline          # = tables, labels, graphs, rank
python -m tm.crawl.errors --crawl data/raw/full --compare data/raw/pilot
python -m tm.crawl.dns_check --sample 100
python -m tm.features.build
python -m tm.eval.controls
python -m tm.eval.rq1_course
make rq3 && python -m tm.eval.rq3_final
python -m tm.eval.classify           # ~25 min
python -m tm.discover.top_unknown
python -m tm.eval.figures
```

---

# Partie B — Justification, fichier par fichier

## `src/tm/config.py`

Charge `config.yaml` et résout les chemins.

| Élément | Justification |
|---|---|
| `REPO_ROOT = parents[2]` | Le fichier est à `src/tm/config.py`, donc la racine est trois niveaux au-dessus. Permet de lancer n'importe quel module depuis n'importe quel répertoire. |
| `load_config()` lève `FileNotFoundError` | Un `config.yaml` manquant doit arrêter le programme immédiatement, pas produire des résultats avec des valeurs par défaut invisibles. |
| `repo_path()` laisse passer les chemins absolus | Les tests écrivent dans `tmp_path`, qui est absolu. |
| `ensure_dir()` crée le dossier | Évite de répéter `mkdir(parents=True, exist_ok=True)` dans chaque module. |

## `src/tm/domains.py`

**La seule définition du domaine enregistrable du projet.** Toute autre définition
ailleurs serait une source d'incohérence silencieuse entre les tables.

| Élément | Justification |
|---|---|
| `tldextract` avec `include_psl_private_domains=True` | La section privée de la PSL fait de `d1rao.cloudfront.net` un domaine distinct. **Choix délibéré** : deux clients CloudFront sont deux entités différentes, les confondre dans `cloudfront.net` créerait de fausses arêtes entre sites sans rapport. Conséquence assumée : `fonts.googleapis.com` est distinct de `google.com`. |
| `suffix_list_urls=()` | Interdit le téléchargement de la PSL à l'exécution : le résultat doit être reproductible et ne pas dépendre de l'état du réseau un jour donné. |
| `@lru_cache(maxsize=1_000_000)` | `reg()` est appelée 449 595 fois (une fois par requête). Le cache transforme un coût d'analyse en coût de dictionnaire. 1 M d'entrées couvre largement les 3 596 domaines distincts. |
| `host_of()` retire le préfixe `blob:` | Les URL `blob:https://site/uuid` désignent une ressource créée par le script de la page ; l'hôte utile est celui qui suit. |
| `host_of()` renvoie `""` si pas de `://` | `data:`, `about:blank`, `javascript:` n'ont pas d'hôte : ce ne sont pas des tiers. |
| `host.rstrip(".")` | `example.com.` (point final, FQDN absolu) et `example.com` sont le même domaine. |
| `_reg_host()` : IP globale gardée, IP privée rejetée | Certains traceurs sont servis directement par IP, donc une IP publique est un nœud légitime. Une IP de boucle locale ou privée désigne la machine de l'utilisateur ou son réseau : jamais un tiers sur Internet. |
| `_reg_host()` : hôte sans suffixe public → `""` | `localhost`, `intranet`, `imprimante.local` ne sont pas des domaines enregistrables. Sans ce filtre, `localhost` apparaissait comme « domaine tiers » sur 2 sites du pilote. |
| `under_private_suffix()` compare avec et sans section privée | Critère **fixé a priori** pour détecter un client d'un service d'hébergement. Si le domaine enregistrable change selon qu'on inclut la section privée, c'est que le domaine est sous un suffixe privé. Remplace la liste d'hébergeurs écrite à la main dans RQ3. |

## `src/tm/io.py`

| Élément | Justification |
|---|---|
| `iter_jsonl()` ignore les lignes illisibles | Un crawl interrompu en pleine écriture laisse une ligne tronquée. Perdre une ligne vaut mieux que perdre le fichier. |
| `iter_crawl_dir()` garde la visite **avec le plus de requêtes** | Un site peut être visité deux fois (crawl + 2ᵉ passe). La visite la plus riche est la plus informative ; prendre la dernière favoriserait arbitrairement la 2ᵉ passe, qui a un timeout différent. |
| `CODE_PATHS = ("src", "tests", "config.yaml", "Makefile", "pyproject.toml")` | Le suffixe `-dirty` répond à une seule question : les chiffres sortent-ils de ce commit ? **`results/` en est exclu** parce que le pipeline y réécrit ses propres sorties — sans cette exclusion, la première étape rendait « dirty » toutes les suivantes (ça a été un vrai bug, six JSON sur douze portaient un faux drapeau). |
| `git_commit()` renvoie `"unknown"` hors dépôt | Permet d'exécuter le code depuis une archive téléchargée sans planter. |
| `_git(..., timeout=5)` | Un `git` qui pend ne doit pas bloquer un pipeline de 25 minutes. |
| `write_result()` écrit `_meta = {git_commit, config}` | Contrat du projet : tout chiffre du rapport est rattachable au commit et à la configuration qui l'ont produit. |
| `default=str` dans `json.dump` | Les types numpy (`int64`, `float64`) ne sont pas sérialisables en JSON ; les convertir en texte plutôt que planter. |

## `src/tm/crawl/prepare_sites.py`

| Élément | Justification |
|---|---|
| Source CrUX, instantané Vietnam 2026-09 | Liste de sites **réellement visités** par des utilisateurs Chrome, pas un classement d'audience estimé. |
| `read_crux(max_rank)` | Les paliers CrUX sont logarithmiques (1 000, 5 000, 10 000…) ; au-delà, la liste devient trop bruitée pour un crawl de cette taille. |
| `ADULT` : exclusion de domaines adultes | Intention : ces sites ont un écosystème publicitaire atypique qui biaiserait les statistiques. **Mais l'exclusion n'a PAS pris effet sur le jeu de données réel — voir l'encadré ci-dessous.** |
| `dedup()` préfère `https://dom` et `https://www.dom` | Un même domaine peut apparaître sous plusieurs origines. On garde la forme canonique pour ne pas crawler deux fois le même site. |
| `stratified_pilot(n, seed)` : `k = max(1, round(n * len(items) / total))` par palier | Le pilote doit **ressembler** à la population, pas être son sommet. Tirer les 200 premiers aurait donné un pilote de gros sites, non représentatif — et le profil d'échec du crawl complet (26 % d'erreurs) l'a confirmé : le pilote n'en annonçait que 6 %. Le `max(1, …)` garantit qu'aucun palier ne disparaît. |
| `random.Random(seed)` | Même graine, même pilote : l'étape E0 est reproductible. |


### ⚠️ Le filtre adulte n'a pas été appliqué au jeu de données

Deux défauts, trouvés en rédigeant ce document :

**1. Le filtre n'a jamais tourné sur la liste utilisée.** `dedup()` écarte bien les origines
correspondantes (`continue` ligne 36), mais `data/ref/sites_top.txt` a été produit et commité
(`d753137`, 8 novembre) **avant** que le filtre ne soit branché (`6d34a7f`, même jour), et la
liste n'a jamais été régénérée. Conséquence mesurée :

| | |
|---|---|
| Sites adultes encore dans `sites_top.txt` | 51 |
| Sites adultes effectivement crawlés | 53 |
| **Sites adultes exploitables, donc dans tous les résultats** | **19** (0,48 % des 3 985) |

Parmi eux : `onlyfans.com`, `xvideos005.com`, `youjizz.com`, `xnxx365.net`, `faphouse4k.com`.

**2. La regex est trop large pour être appliquée telle quelle.** Elle cherche des sous-chaînes
sans frontière de mot :

| Motif | Faux positifs |
|---|---|
| `anal` | `google-analytics.com`, `analytics.vn`, `canal.vn`, `analog.com` |
| `sex` | `essex.co.uk`, `sussex.ac.uk`, `middlesex.com` |
| `cum` | `cumbria.com`, `cumulus.vn` |
| `cock` | `thecocktail.com`, `babcock.media` |
| `fap` | `fapt.vn` |

Régénérer la liste aujourd'hui supprimerait donc des sites légitimes.

**Ce qu'il faut en faire.** Régénérer `sites_top.txt` invaliderait les 2 h 45 de crawl et tous
les résultats : c'est exclu à ce stade. La conduite honnête est de **le déclarer dans le
rapport** : 19 sites adultes (0,48 %) sont dans l'échantillon, l'exclusion annoncée n'a pas été
effective. Pour une suite éventuelle, corriger la regex avec des frontières de mot
(`\b`) et des motifs plus spécifiques, puis régénérer avant de recrawler.

## `src/tm/crawl/shard.py`

| Élément | Justification |
|---|---|
| `shard_of(origin, k)` par hachage | Les lots doivent être **disjoints et stables** : deux personnes crawlent en parallèle sans se recouvrir, et relancer donne le même découpage. Un découpage par tranches de rang aurait mis tous les gros sites dans le lot 0. |

## `src/tm/crawl/crawl.py`

| Élément | Justification |
|---|---|
| Playwright + CDP `Network.requestWillBeSent` | Le seul moyen d'obtenir l'**initiateur** de chaque requête. Un proxy HTTP verrait les requêtes mais pas qui les a déclenchées, donc pas les chaînes d'inclusion. |
| Isolation de sites de Chromium **désactivée** | Avec l'isolation, une iframe d'un autre domaine tourne dans un autre processus et ses requêtes échappent à la session CDP. Sans ce réglage, on perdrait exactement les chaînes profondes qui font l'objet du projet. |
| `Debugger.enable` | Nécessaire pour obtenir les piles d'appels JS, sans lesquelles la méthode `stack` (128 691 parents, 57 % du total) serait impossible. |
| `Debugger.setSkipAllPauses` | Certains anti-bots insèrent des instructions `debugger;` pour piéger l'inspection ; sans ce réglage le crawler se fige. |
| Un **contexte navigateur neuf par site** | Sinon les cookies d'un site fuiraient sur le suivant et fausseraient la mesure des cookies tiers. |
| `timeout_s: 30` (45 en 2ᵉ passe) | Compromis : à 10 s on perd des sites lents mais valides, à 60 s le crawl double de durée. 30 s laisse 4,9 % de timeouts. **Ce paramètre change les résultats** — d'où les 45 s en 2ᵉ passe, annoncés comme tels. |
| `wait_after_load_s: 6` | L'événement `load` arrive avant que les scripts différés n'aient tiré leurs requêtes. 6 s capturent la vague de balises qui suit, sans attendre les requêtes périodiques qui n'apportent plus de nouveaux domaines. |
| `concurrency` | **Ne change aucun résultat en théorie** (contexte isolé par site) mais **l'effet n'a pas été mesuré** : 12 onglets se partagent CPU et réseau et peuvent créer des timeouts. Le contrôle DNS suggère que c'est arrivé (79 % des « domaines morts » résolvent aujourd'hui). Limite déclarée. |
| `stack_urls(stack, limit=12)` | Une pile d'appels profonde n'apporte rien au-delà des premiers cadres, et stocker 100 cadres par requête ferait exploser la taille des JSONL. |
| `done_sites()` : reprise sur `--out` | Un crawl de 2 h 45 doit survivre à une interruption. |
| Valeurs de cookies **non enregistrées** | Vie privée : on a besoin du nom, du domaine et de la durée, jamais de l'identifiant lui-même. |
| `CHALLENGE_TITLE` / `CHALLENGE_URL` | Détecter les pages anti-bot permet de les **compter** (1 003 sites) au lieu de les analyser comme des sites normaux, ce qui produirait des domaines tiers inventés (Cloudflare challenge). |

## `src/tm/crawl/failed.py`

| Élément | Justification |
|---|---|
| Relance les sites **non exploitables**, pas seulement les erreurs | Un site `ok` avec une seule requête est inutilisable : il mérite une 2ᵉ chance autant qu'un timeout. |
| Les sites en **anti-bot sont écartés** par défaut | Relancer depuis la même IP donne le même résultat. `--include-challenges` existe pour le cas contraire. |
| `--min-requests 2` | Même seuil que `is_usable`, pour que les deux étapes soient cohérentes. |

## `src/tm/crawl/errors.py`

| Élément | Justification |
|---|---|
| `NET_CODE = r"net::(ERR_[A-Z0-9_]+)"` | Chromium préfixe systématiquement ses codes réseau par `net::`. |
| `FAMILIES` (8 familles) | Regrouper 30 codes bruts en familles interprétables : un rapport ne peut pas commenter `ERR_SOCKET_NOT_CONNECTED` ligne par ligne. |
| Un code inconnu devient `autre:ERR_XXX`, pas `autre` | **Rien n'est noyé dans un fourre-tout silencieux** : si un code non prévu devient fréquent, il est visible dans le JSON. |
| `playwright_timeout` et `worker_timeout` séparés | Ces deux-là viennent de **nos réglages**, pas du site. Les compter comme des échecs du site serait malhonnête. |
| Seul le statut `error` est analysé | Un `http_error` a un code HTTP, pas un code réseau ; un `timeout` est déjà sa propre catégorie. |
| Échantillon tiré sur les origines **triées** puis `random.Random(seed)` | Le tri rend le tirage indépendant de l'ordre de lecture des fichiers, donc reproductible. |

## `src/tm/crawl/dns_check.py`

| Élément | Justification |
|---|---|
| Deux résolveurs : système puis `1.1.1.1` | Sépare deux causes confondues : le domaine n'existe plus, ou **notre** résolveur filtrait. C'est la seule façon de savoir si 1 349 échecs DNS sont réels. |
| `verdict()` : table de vérité à 4 cas | `dead_everywhere` confirme le diagnostic du crawl ; `local_resolver_only` l'invalide. Les deux autres cas sont rares mais doivent être nommés plutôt qu'agrégés. |
| `timeout=3.0` | Un domaine mort ne répond pas ; 3 s suffisent à distinguer « pas de réponse » de « lent ». Au-delà, 100 domaines × 2 résolveurs deviendraient interminables. |
| `workers=16` | Les requêtes DNS sont dominées par l'attente réseau, donc parallélisables sans coût CPU. |
| `except Exception: continue` dans `_resolve` | NXDOMAIN, SERVFAIL et timeout signifient tous « pas d'adresse » pour notre question. Les distinguer n'ajouterait rien. |
| Teste `A` **et** `AAAA` | Un domaine qui n'a qu'un enregistrement IPv6 existe quand même. |

## `src/tm/parse/resolve.py`

Le cœur méthodologique du projet : reconstruire **qui a chargé quoi**.

| Élément | Justification |
|---|---|
| Ordre des méthodes : `redirect` > `stack` > `init_url` > `fallback` > `none` | Du plus sûr au moins sûr. Une redirection est un fait observé ; une pile d'appels identifie le script responsable ; `init_url` identifie le document mais pas le script ; `fallback` est une supposition. |
| `RELIABLE = ("redirect", "stack", "init_url")` | **Seules ces trois méthodes créent une arête.** Le `fallback` (10 241 requêtes) attribue la requête au document du cadre, ce qui créerait de fausses arêtes site → tiers. Taux de parent fiable obtenu : 95,47 %. |
| `DEFAULT_LIBRARY_HOSTS` (9 hôtes) | jQuery, jsDelivr, unpkg… n'émettent pas de requêtes pour leur compte : ils exécutent le code de leur appelant. Les garder comme parents ferait de `cdnjs.cloudflare.com` un faux hub majeur. La liste est **volontairement courte** : n'y figurent que des CDN de bibliothèques open source, jamais un CDN générique. |
| Si la pile ne contient **que** des bibliothèques, on prend quand même `stack[0]` | Mieux vaut un parent imparfait qu'un `fallback`. |
| `FP_NODE = "__FP__"` | Le site visité n'est pas un nœud du graphe tiers → tiers : il lui faut un marqueur distinct, pas une chaîne vide qui se confondrait avec « pas de parent ». |
| Profondeur = nombre de **changements de domaine tiers** | 1 = chargé par le site, 2 = chargé par un tiers, etc. Compter les sauts d'URL donnerait des profondeurs artificielles quand un tiers se redirige vers lui-même. |
| Arête seulement si les deux domaines **diffèrent** | Une boucle `criteo.com → criteo.com` n'apprend rien sur l'écosystème. |
| `pair_depth` garde le **minimum** | Un domaine atteint à la fois en profondeur 1 et 4 sur un site est, pour ce site, un tiers direct. |

## `src/tm/parse/build_tables.py`

| Élément | Justification |
|---|---|
| `SCHEMAS` explicite pour les 5 tables | **Contrat entre étapes.** Un schéma écrit noir sur blanc évite qu'une colonne change de type silencieusement entre deux exécutions. Modifier `SCHEMAS` oblige à modifier `tests/test_build_tables.py`. |
| `min_requests_usable: 2` | « Document principal + au moins une sous-ressource ». Un site qui n'a servi que son HTML n'a chargé aucun tiers : il n'est pas exploitable, mais ce n'est pas un échec non plus. Seuil minimal défendable ; à 5 on perdrait des sites légitimement sobres. |
| Parquet et non CSV | 449 595 lignes avec types et listes (`types` est une liste de chaînes) ; le CSV perdrait les types et pèserait trois fois plus. |
| `to_int()` tolérant | Les rangs CrUX arrivent parfois vides ou en texte. |

## `src/tm/labels/rules.py`

| Élément | Justification |
|---|---|
| Deux sources : Tracker Radar **et** EasyPrivacy | Tracker Radar donne la catégorie et le propriétaire ; EasyPrivacy donne l'avis des bloqueurs. Leur union est plus large que chacune. |
| `TRACKING_CATS` (10 catégories) | Retenues parce qu'elles décrivent une **fonction d'identification ou de profilage** : publicité, mesure d'audience, pixels d'action, rejeu de session, fraude publicitaire, propriété obscure. |
| `FUNCTIONAL_CATS` (12 catégories) | Décrivent un service rendu à l'utilisateur : CDN, paiement, login fédéré, chat de support, bandeau de consentement. |
| Règle 1 : pistage **et** fonctionnel → `ambiguous` | `cloudflare.com` est à la fois Analytics et CDN. Le ranger d'un côté serait un choix arbitraire qui contaminerait l'apprentissage. |
| Règle 5 : dans Tracker Radar sans catégorie → `uncategorized`, **pas** `non_tracking` | 76 % des domaines de Tracker Radar n'ont aucune catégorie. Les traiter comme négatifs gonflerait artificiellement la classe 0 et fausserait RQ2. |
| Règle 6 : absent des **deux** listes → `unknown` | C'est la classe que la partie découverte cible. Écrire « absent de Tracker Radar » serait inexact : il est aussi absent d'EasyPrivacy. |
| `_EP_RULE` : seulement `\|\|domaine^` et `\|\|domaine^$third-party` | Les règles à chemin (`\|\|x.com/track.js`) ciblent **une URL**, pas un domaine entier. Les appliquer au domaine étiquetterait `x.com` en entier sur la foi d'un seul fichier. |
| `lookup_suffix()` : plus long suffixe d'abord, jamais le TLD | `stats.g.doubleclick.net` doit trouver `doubleclick.net`, et `other.com` ne doit **pas** descendre jusqu'à `com`. |
| `aggregate_to_registrable()` | Tracker Radar indexe parfois des sous-domaines ; le projet travaille au domaine enregistrable, il faut donc agréger. |

## `src/tm/graph/build.py`

Trois graphes, parce que les trois questions ne portent pas sur la même relation.

| Élément | Formule / valeur | Justification |
|---|---|---|
| `B` biparti | `B[s, v] = 1` si le domaine `v` apparaît sur le site `s` | Base du Jaccard et des marches node2vec. Binaire : la question est « présent ou non », pas « combien de requêtes ». |
| `G_inc` | `A[u, v]` = nb de sites où `u` a chargé `v` | Relation **orientée** « charge ». Le poids est un nombre de sites, pas de requêtes : un site qui recharge 50 fois le même pixel ne doit pas peser 50 fois. |
| `A.setdiag(0)` | — | Pas de boucle sur soi-même : `criteo.com → criteo.com` n'est pas une inclusion tierce. |
| `fp_loads` | nb de sites chargeant directement le domaine | Les chargements par le site lui-même ne sont **pas** des arêtes (le premier parti n'est pas un nœud), mais ils portent l'information « ce tiers est installé volontairement ». Deviennent le vecteur de téléportation du PageRank ancré. |
| `G_co` | `C = Bᵀ B` donne `\|S_u ∩ S_v\|`, poids = Jaccard | Relation **non orientée** « apparaissent ensemble ». |
| `jaccard_min: 0.1` | `J = \|S_u ∩ S_v\| / (\|S_u\| + \|S_v\| − \|S_u ∩ S_v\|)` | En dessous, deux domaines qui se croisent par hasard sur quelques sites créeraient une arête. 0,1 garde les co-occurrences systématiques. |
| `co_min: 2` | `\|S_u ∩ S_v\| ≥ 2` | **Indispensable** : deux domaines vus ensemble sur un seul site ont un Jaccard de 1 et passeraient tous les seuils. |
| `implicit_share` | part des sites où `min_depth ≥ 2` | Mesure simple à laquelle PageRank est comparé : un domaine toujours chargé indirectement est invisible dans le HTML de la page d'accueil. |
| `graph_stats` : `n_collectors` | `out_deg == 0 & in_deg > 0` | Un « collecteur pur » est un bout de chaîne. Position dans le graphe, **pas** preuve de pistage (76 % sont non étiquetés). |

## `src/tm/rank/pagerank.py`

Formule du cours (L03-1) : `R(A) = (1−d)/N + d · Σ_{B→A} R(B)/do(B)`

| Élément | Justification |
|---|---|
| `binarize(A)` | Le PageRank du cours est défini sur un graphe **non pondéré** : chaque lien sortant reçoit `1/do(B)`. `pagerank_course` l'applique tel quel ; les versions pondérées sont des **adaptations**, publiées séparément pour que le rapport puisse les comparer à la formule nue. |
| `transition_matrix()` : lignes nulles pour les pendants | Un nœud sans arête sortante n'a pas de ligne stochastique ; il faut le traiter à part plutôt que de diviser par zéro. |
| Redistribution des pendants sur `v` | Sans elle, la masse des 951 collecteurs disparaît à chaque itération et `Σ R < 1`. Équivaut à dire qu'un nœud pendant pointe vers tout le monde — convention du cours. |
| `d = 0.85` | Valeur de Brin & Page, reprise par le cours. Non réglée sur nos données : la régler reviendrait à choisir le résultat. |
| `d = 1` autorisé | Nécessaire pour reproduire l'exemple des slides. L'itération n'est alors plus une contraction : `max_iter` et `converged=False` signalent le cas où le point fixe n'existe pas (testé sur un cycle périodique). |
| `tol = 1e-10`, arrêt en **norme L1** | `‖R_k − R_{k−1}‖₁ < tol`. La L1 somme toutes les variations ; une L2 ou une L∞ laisseraient passer un grand nombre de petites dérives. 1e-10 est très en deçà de la précision utile, donc la convergence n'est jamais le facteur limitant. |
| `max_iter = 1000` | Atteint en 109–115 itérations en pratique : la borne n'est qu'un garde-fou. |
| `personalization` : vecteur positif, non nul, normalisé | La téléportation doit être une distribution de probabilité. Un vecteur nul rendrait la formule indéfinie, d'où l'exception explicite. |
| Poids négatifs interdits | Un poids négatif n'a pas de sens pour « nombre de sites » et casserait la stochasticité. |

## `src/tm/rank/hits.py`

Formule du cours : `a ← Aᵀh`, `h ← Aa`, avec normalisation à chaque pas.

| Élément | Justification |
|---|---|
| Normalisation **L2** par itération | Convention de Kleinberg (1998) : les vecteurs propres sont de norme 1. |
| Arrêt en **norme L1** : `‖a_new − a‖₁ + ‖h_new − h‖₁ < tol` | Même raison que pour PageRank : la L1 agrège toutes les variations. |
| Sortie normalisée en somme = 1 | Rend les scores comparables à ceux de PageRank et à ceux de networkx. |
| Départ `h = 1/√n` | Vecteur uniforme de norme 1 : aucun nœud n'est privilégié au départ. |
| **Sans root set ni base set** | Le HITS du cours part d'une requête : root set par recherche, extension en base set, puis itération. Ici **il n'y a pas de requête** : l'objet d'étude est le graphe entier. Les scores sont donc globaux. À déclarer dans le rapport. |
| `hits_per_component()` disponible | L'effet TKC (*Tightly Knit Community*) fait qu'une communauté dense capte toute la masse et que les autres composantes tombent à ~0. La variante par composante corrige ça ; elle n'est pas publiée mais existe pour vérification. |

## `src/tm/rank/prestige.py`

| Mesure | Formule | Justification |
|---|---|---|
| `degree_prestige` | `P_D(i) = d_I(i) / (n − 1)` | Formule du cours. Le dénominateur `n − 1` est le nombre maximal d'entrants possibles, ce qui rend la mesure comparable entre graphes de tailles différentes. |
| `proximity_prestige` | `P_P(i) = [\|I_i\| / (n − 1)] / [moyenne des distances de I_i à i]` | Formule du cours. `I_i` = nœuds qui **peuvent atteindre** `i`. Le numérateur récompense un grand bassin d'influence, le dénominateur pénalise un bassin lointain. Vaut 0 si personne n'atteint `i`. |
| Distances sur le graphe **inversé** | Astuce de calcul : une seule passe de plus courts chemins depuis `i` dans `Aᵀ` donne d'un coup les distances de tous les influenceurs de `i`. |
| `betweenness` | Brandes, `normalized=False` | **Orientée** sur `G_inc` (le graphe l'est) et en **comptage brut** des paires, comme dans l'exemple des slides (étoile à 6 feuilles → 15). `normalized=True` diviserait par `(n−1)(n−2)` et rendrait les valeurs incomparables à celles du cours. |
| Les trois sur la structure **non pondérée** | Les poids de `G_inc` comptent des sites, pas des longueurs de chemin. Les utiliser comme distances dirait « une arête vue sur 1 000 sites est 1 000 fois plus longue », ce qui est l'inverse du sens. |
| `betweenness_undirected` | — | Variante pour `G_co`, qui est non orienté, et pour Girvan–Newman. |

## `src/tm/rank/run.py`

| Élément | Justification |
|---|---|
| Trois PageRank publiés côte à côte | `pagerank_course` (formule nue), `pagerank_weighted` (poids = sites), `pagerank_weighted_site` (+ téléportation `fp_loads`). Le ρ avec la prévalence passe de 0,438 à 0,775 : **c'est l'adaptation qui rapproche PageRank du comptage**, et le rapport doit pouvoir le dire. |
| `site_teleport(fp_loads)` | Le surfeur aléatoire doit redémarrer depuis un tiers **réellement installé par un site**, pas depuis un tiers au hasard. Renvoie `None` si aucun chargement direct, pour retomber sur l'uniforme. |
| `rho()` renvoie `None` si une série est constante | La corrélation de Spearman n'est pas définie dans ce cas ; renvoyer 0 serait un mensonge. |
| Corrélations calculées sur `linked` seulement | Les nœuds sans arête tiers → tiers ont toutes leurs mesures de graphe à 0 ; les inclure créerait une corrélation artificielle entre les zéros. |

## `src/tm/graph/communities.py`

| Élément | Justification |
|---|---|
| `louvain(..., weight="weight")` | Sur `G_co` le poids **est** le Jaccard, c'est-à-dire la force de la co-occurrence : l'ignorer perdrait l'information principale du graphe. |
| `resolution: 1.0` | Modularité classique. `> 1` donnerait des communautés plus petites ; laisser 1,0 évite de choisir la granularité qui arrange le résultat. |
| `seed` depuis `config.yaml` | Louvain est stochastique (ordre de parcours aléatoire) : sans graine, deux exécutions donnent deux ARI différents. |
| Communautés numérotées **par taille décroissante** | Rend les sorties lisibles et stables d'une exécution à l'autre : la communauté 0 est toujours la plus grosse. |
| `modularity()` séparée de `louvain()` | Permet de noter une partition **venue d'ailleurs** (Girvan–Newman, propriétaires) sur le même graphe, donc de comparer. |
| Aucun label lu | Les communautés sont une **feature** : les calculer en regardant les propriétaires reviendrait à répondre à RQ3 avec la réponse. |

## `src/tm/graph/girvan_newman.py`

Méthode du cours (L03-2) : retirer l'arête de plus forte betweenness, **recalculer**, recommencer.

| Élément | Justification |
|---|---|
| Betweenness **recalculée à chaque retrait** | C'est ce qui fait la méthode. Retirer les arêtes dans l'ordre d'un unique calcul initial serait une autre méthode, plus rapide et moins bonne. |
| `weight=None` | **Non pondérée, comme dans le cours.** Le Jaccard de `G_co` est une **similarité** : l'utiliser comme longueur de chemin dirait que deux domaines très proches sont très éloignés. |
| Modularité mesurée sur le graphe **de départ** `G0` | Juger une partition sur le graphe amputé la ferait paraître meilleure à chaque retrait, puisqu'on supprime précisément les arêtes qui la contredisent. |
| Coupe au **maximum** de modularité | Critère du cours pour choisir où couper le dendrogramme. |
| Historique complet renvoyé | Permet de tracer `fig_gn_modularity` et de vérifier que le maximum est net, pas un plateau. |
| `max_removals` | Garde-fou pour un graphe trop gros. Non utilisé : 943 arêtes = 1,3 min. |
| Appliqué au **périmètre restreint** (244 nœuds) | Coût `O(n·m²)`. Sur les 3 596 nœuds et 13 359 arêtes de `G_co` entier, ce serait plusieurs jours. Louvain reste la méthode qui passe à l'échelle. |

## `src/tm/features/build.py`

47 features par domaine, **sans aucun accès aux labels** (`tests/test_leakage.py`).

| Groupe | Contenu | Justification |
|---|---|---|
| Comportement | `share_type_*` (8 types CDP), `n_requests` | Un traceur envoie surtout des images et des XHR, pas des feuilles de style. `Other` est le fourre-tout de Chromium, et c'est justement là que tombent beaucoup de balises de mesure. |
| URL | 13 jetons : `pixel`, `collect`, `track`, `sync`, `analytics`, `beacon`, `event`, `impression`, `adserv`, `bid`, `usersync`, `match`, `telemetry` | Cherchés dans le **chemin et la requête uniquement**, jamais dans le nom de domaine : sinon le modèle apprendrait le domaine lui-même, ce qui ne se généralise pas à un domaine inconnu — exactement l'usage visé par la partie découverte. |
| Cookies | nombre, TTL max et médian, part de sites, `share_http_only`, `has_long_cookie` | Un cookie tiers de longue durée portant un identifiant est la technique de pistage classique. |
| `has_long_cookie` à **180 jours** | Au-delà de six mois, un cookie n'est plus une session : c'est un identifiant persistant. |
| Graphe | degrés, poids, les 3 PageRank, HITS, `implicit_share`, `median_depth`, `is_sink` | Un traceur est souvent chargé par d'autres tiers plutôt que par le site, et termine la chaîne. |
| `log1p` sur `n_sites`, `in_w`, `out_w` | Ces variables suivent une loi de puissance (59 % des domaines à 1 site, le maximum à 2 320). Sans log, la régression logistique est dominée par une poignée de valeurs extrêmes. |
| `fillna(0.0)` partout | Un domaine sans cookie n'a pas une valeur « manquante » : il en a zéro. |

## `src/tm/features/node2vec.py`

Marches biaisées du cours : `α_pq(t,x) · w(v,x)` avec `α = 1/p` si `x = t`, `1` si `x` voisin de `t`, `1/q` sinon.

| Élément | Justification |
|---|---|
| `p = 1.0` | Aucun biais de retour : la marche n'est ni encouragée ni découragée à revenir en arrière. Valeur neutre, non réglée. |
| `q = 0.5` | `q < 1` favorise l'éloignement (comportement DFS), donc des embeddings qui capturent des **communautés** plutôt que des rôles structurels. C'est la propriété utile ici : on veut que deux domaines du même écosystème publicitaire se ressemblent. |
| `dim = 64` | Ordre de grandeur usuel pour 7 196 nœuds. Fixé **a priori, sans grille** : avec 606 exemples étiquetés, régler un hyperparamètre sur le test reviendrait à surajuster. |
| `n_walks = 10`, `length = 40` | 10 × 40 × 7 196 ≈ 2,9 M de pas, soit 14 min. Doubler n'améliorerait pas visiblement 64 dimensions. |
| `window = 5` | Fenêtre standard de Word2Vec : au-delà, le contexte devient du bruit. |
| Marches générées **une seule fois** et partagées | Les deux variantes d'embedding doivent partir des mêmes marches, sinon la comparaison mesure aussi l'aléa des marches. |
| `embed_sgns` : skip-gram + negative sampling | **Méthode du cours**, réécrite en PyTorch parce que gensim ne compile pas contre numpy 2 dans cet environnement. Objectif : `log σ(u_c·v_w) + Σᵢ log σ(−u_{nᵢ}·v_w)`. |
| `negatives = 5` | Valeur de Mikolov et al. pour un corpus de taille moyenne. |
| `noise_distribution(power=0.75)` | Exposant de Word2Vec : relève les nœuds rares. Sans lui, les négatifs seraient presque toujours les mêmes quelques nœuds très fréquents, et le modèle n'apprendrait rien d'eux. |
| `max_pairs = 8 000 000` | 10 marches par nœud sur 7 196 nœuds produisent près de 30 M de paires, qui ne tiennent pas en mémoire sur une machine d'étudiant. Sous-échantillonnage avec la graine du projet. |
| `v_in` initialisé uniformément, `v_out` à zéro | Initialisation standard de Word2Vec : les vecteurs de sortie partent neutres. |
| `ppmi_cooccurrence` + SVD : **variante** | `PPMI = max(0, log(p(i,j)/(p(i)p(j))))`. Levy & Goldberg (NeurIPS 2014) montrent que skip-gram avec negative sampling factorise implicitement une matrice PMI décalée ; la SVD de la PPMI en est l'approximation déterministe et sans apprentissage. Publiée à côté du SGNS, pas à sa place. |

## `src/tm/features/gcn.py`

Propagation du cours (L03-3) : `Â = D̃^(−1/2)(A+I)D̃^(−1/2)`, `H₁ = ReLU(ÂXW₀)`, `H₂ = ÂH₁W₁`.

| Élément | Justification |
|---|---|
| `A + I` | Un nœud doit garder sa propre information ; sans la boucle, la couche ne voit que les voisins. |
| Normalisation **symétrique** | `D̃^(−1/2) · D̃^(−1/2)` plutôt que `D̃^(−1)` : empêche un nœud de fort degré de dominer ses voisins **dans les deux sens**. C'est la formule de Kipf & Welling reprise par le cours. |
| `inv_sqrt = 0` quand `deg = 0` | Pas de division par zéro. Avec la boucle ajoutée, le cas ne se produit pas, mais la garde reste. |
| `combined_graph` : `G_inc` symétrisé **∪** `G_co`, binarisé | Un GCN ne lit qu'un seul graphe. « u charge v » et « u et v sont sur les mêmes sites » disent des choses différentes et complémentaires. Binarisé parce que les poids des deux graphes (nombre de sites vs Jaccard) ne sont **pas comparables** : les additionner n'aurait aucun sens. |
| 2 couches | Profondeur du cours. Au-delà, un GCN lisse excessivement (*over-smoothing*) : tous les nœuds convergent vers la même représentation. |
| `hidden = 32`, `epochs = 200`, `lr = 0.01`, `weight_decay = 5e-4`, `dropout = 0.5` | Valeurs par défaut de Kipf & Welling, fixées **a priori, sans grille**, pour la même raison que node2vec : 606 exemples ne permettent pas de régler sans surajuster. |
| `pos_weight` dans la perte | 69 % de positifs : sans repondération, le modèle gagne en répondant « traceur » partout — ce que fait déjà la baseline. |
| **Transductif** | La propagation voit **tout** le graphe ; seule la **perte** est calculée sur les nœuds d'entraînement. Cadre semi-supervisé standard de L03-3, licite ici parce qu'aucune feature ne contient d'étiquette. Il serait en revanche abusif d'annoncer ces scores comme une performance *inductive* sur un domaine jamais vu. |
| `propagate(Â, X, times=2)` | Repli linéaire `Â²X` si PyTorch est indisponible. Non utilisé. |

## `src/tm/eval/classify.py`

| Élément | Justification |
|---|---|
| Seuls `tracking` (1) et `non_tracking` (0) | `ambiguous`, `uncategorized` et `unknown` ne sont **ni** positifs **ni** négatifs. Les compter comme négatifs supposerait qu'absent des listes = pas un traceur, ce que le projet cherche justement à réfuter. |
| `GroupKFold(5)` **groupé par propriétaire** | `google.com`, `gstatic.com` et `doubleclick.net` se ressemblent beaucoup. S'ils sont à la fois en entraînement et en test, le score mesure la mémorisation de l'entreprise, pas la capacité à reconnaître un traceur inconnu. |
| Un domaine sans propriétaire = **son propre groupe** | Sinon tous les domaines sans propriétaire formeraient un seul groupe géant, qui tomberait entier dans un pli. |
| 5 plis | 606 exemples : 10 plis donneraient des plis de 60 exemples, trop petits pour une précision stable. |
| `class_weight="balanced"` | Même raison que `pos_weight` du GCN. |
| `StandardScaler` **dans le pipeline** | Ajusté sur l'entraînement de chaque pli seulement : ajuster sur tout le jeu ferait fuir l'information du test. |
| `fold_metrics(threshold=0.5)` | Seuil neutre. Optimiser le seuil sur le test serait de la triche ; la courbe P-R montre déjà tous les seuils. |
| `interpolated_precision` à 11 points | `p_interp(r) = max{p(r′) : r′ ≥ r}`, méthode de L02 §4. L'interpolation supprime les dents de scie de la courbe brute. |
| **Deux baselines obligatoires** | « Tout traceur » : précision = prévalence = 0,688, rappel = 1, donc `F1 = 2·0,688/1,688 = 0,815`. « Hasard » : précision moyenne = prévalence = 0,688. Sans elles, un F1 de 0,81 paraîtrait excellent. |
| MCC en plus de F1 | Avec 69 % de positifs, le F1 ne discrimine presque rien (le meilleur modèle fait 0,814 contre 0,815 pour la baseline). Le MCC reste à 0 pour un classifieur constant : c'est lui qui montre que les modèles apprennent. |
| Moyenne ± écart-type **sur les plis** | Un score unique cacherait que l'écart-type du MCC atteint 0,11 : les différences entre modèles sont du même ordre que leur variabilité. |

## `src/tm/eval/communities.py` et `rq3_final.py`

| Élément | Justification |
|---|---|
| `ari_nmi()` | ARI et NMI de scikit-learn. L'ARI est **corrigé du hasard**, donc citable seul ; le NMI ne l'est pas. |
| `random_baseline()` : **permutation** des étiquettes de communauté | La permutation conserve **exactement** le nombre et la taille des communautés. L'écart entre l'observé et cette baseline ne peut donc pas venir de la forme de la partition. Tirer des partitions aléatoires de tailles différentes mélangerait deux effets. |
| `n_random_baseline: 100` / `n_random_baseline_final: 1000` | 100 suffisent pour un ordre de grandeur ; 1 000 pour une valeur p au millième dans le résultat final. |
| `p = (nb ≥ observé + 1) / (n + 1)` | Le `+1` évite d'annoncer `p = 0`, qu'un millier de tirages ne peut pas établir. |
| `nmi_reference_points()` | Trois repères : partition identique (1), une seule communauté (0), **tous singletons (0,90)**. Ce dernier est décisif : une partition qui ne retrouve **aucun** propriétaire obtient 0,90, soit plus que la valeur observée de 0,798. Sans ces repères, le NMI serait lu comme un excellent score. |
| `perimeter()` : trois filtres | (1) nœud non isolé dans `G_co` — un singleton forcé ne teste rien, et il y en a 2 455 sur 3 596 ; (2) pas sous un suffixe PSL privé — ces domaines sont des **clients** d'un service, pas des filiales ; (3) propriétaire possédant ≥ 2 domaines **parmi ceux qui restent** — un propriétaire d'un seul domaine ne peut pas être retrouvé par une communauté et écrase l'ARI. |
| Filtres appliqués **dans cet ordre** | Le comptage des domaines par propriétaire doit se faire après les deux premiers filtres, sinon un propriétaire conservé n'aurait plus qu'un domaine dans le périmètre final. |
| Variante `manual_owner_list` conservée | Montre que la conclusion ne dépend pas du critère d'exclusion : ARI 0,257 contre 0,234. |
| `pd.isna(o)` et non `o or ""` | **Un NaN pandas est *truthy*** : avec `o or ""`, les domaines sans propriétaire passaient le filtre. Bug réel, corrigé. |

## `src/tm/eval/controls.py`

Chaque fonction répond à une objection précise qu'un correcteur pourrait soulever.

| Fonction | Objection traitée | Justification du choix |
|---|---|---|
| `unknown_coverage` | « Vos 48,8 % d'inconnus, c'est par domaine ou par exposition ? » | Les deux sont calculés. Pondéré par les paires site–domaine, c'est 13,4 %. Les deux chiffres sont justes et doivent figurer ensemble. |
| `spearman_ci` | « Votre ρ, c'est significatif ? » | Bootstrap **sur les paires** `(xᵢ, yᵢ)` avec remise, `n_boot = 2000`, centiles 2,5 % et 97,5 %. Rééchantillonner les paires, et non les deux séries séparément, préserve la dépendance qu'on mesure. |
| `rq1_robustness` | « Et sans la longue traîne ? » | Recalcule tout à `min_sites = 1` et `2`. Inclut ρ(PageRank ancré, `fp_loads`) : **le contrôle décisif**, puisque `fp_loads` est le vecteur de téléportation. À 0,595, PageRank réordonne substantiellement son propre vecteur d'entrée. |
| `implicit_share` | « Votre moyenne de 0,333 est-elle représentative ? » | Non : elle monte à 0,566 pour les domaines vus sur ≥ 5 sites. La moyenne brute décrit la traîne, pas les traceurs. |
| `collectors_by_label` | « Vos 951 collecteurs sont-ils des traceurs ? » | Non : 76 % sont non étiquetés, 14,8 % seulement sont `tracking`. |
| `focus_domain` | « Un exemple concret ? » | `criteo.com` : 249 sites, chargé directement par 22, atteint par une arête tierce sur les 249. |
| `n_bootstrap: 2000` | — | Stabilise les bornes de l'IC à la troisième décimale. 10 000 ne changerait pas les conclusions pour 5 fois le temps. |
| `rank_gap_min_sites: 5` | — | Sans seuil, le classement des écarts est occupé par des domaines vus sur **un** site, dernier ex aequo en prévalence, qui « gagnent » 900 places sans rien signifier. |
| Écarts classés par **rapport** de rangs | — | Une différence absolue favorise mécaniquement les domaines peu présents. Passer de la 500ᵉ à la 250ᵉ place et de la 20ᵉ à la 10ᵉ est le même gain relatif. |

## `src/tm/discover/`

| Élément | Justification |
|---|---|
| Candidats : `unknown` **et** `n_sites ≥ 2` | Un domaine vu une seule fois n'intéresse personne, et 59 % des domaines sont dans ce cas. |
| Modèle : le **meilleur de RQ2** (GCN) | Cohérence : on applique ce qu'on a validé. |
| `context_columns()` : URL d'exemple + parents fréquents | Sans elles, l'annotateur n'a qu'un nom de domaine et ne peut pas trancher. C'est l'URL (`/collect?uid=…`) et l'identité du parent qui permettent de décider. |
| URL d'exemple = **la plus longue** | La plus longue porte le plus de paramètres, donc le plus d'indices. |
| `label_A` et `label_B` laissées **vides** | L'annotation est manuelle et à deux : la préremplir détruirait l'indépendance des annotateurs et donc le κ. |
| `evaluate` **refuse** de tourner si les colonnes sont vides | Garde-fou contre un κ calculé sur des cases vides. |
| Désaccords **écartés** du calcul de précision, et comptés | Un désaccord signifie que le cas est ambigu ; le trancher arbitrairement fabriquerait une précision. |
| `cohen_kappa` | `κ = (p_o − p_e)/(1 − p_e)`. Corrige l'accord dû au hasard : deux annotateurs qui répondent « traceur » 90 % du temps s'accordent à 82 % par pur hasard. |
| `precision_at_k`, `average_precision` | `p(i) = (nb de pertinents dans les i premiers)/i` ; la précision moyenne est la moyenne des `p(i)` aux rangs pertinents. Méthode de L02 §4. |

## `src/tm/eval/figures.py`

| Élément | Justification |
|---|---|
| Sous `src/tm/eval/` | Plusieurs figures colorent par étiquette ; seuls `eval/` et `discover/` ont le droit de lire les labels. |
| `matplotlib.use("Agg")` **avant** l'import de pyplot | Backend sans affichage : le script doit tourner sans serveur graphique. |
| PNG **200 dpi** + PDF | Le PNG pour les slides, le PDF vectoriel pour le rapport LaTeX. |
| `bbox_inches="tight"` | Supprime les marges blanches, qui ruinent la mise en page d'un rapport à 25 pages. |
| Palette fixe (`LABEL_COLORS`, `MODEL_COLORS`) | La même couleur désigne la même chose d'une figure à l'autre : le lecteur n'a pas à réapprendre la légende à chaque page. |
| Titres et axes **en anglais** | Les figures partent telles quelles dans un rapport en anglais. |
| `load_context()` charge tout **une fois** | 13 figures qui reliraient chacune `requests.parquet` coûteraient treize fois le même travail. |
| `--only` | Permet de régénérer une seule figure après un ajustement, au lieu des treize. |
| `fig_inclusion_subgraph` en disposition **circulaire** | Avec 30 nœuds très inégaux, un layout à ressorts tasse tout au centre et les noms deviennent illisibles. Le cercle ordonné par PageRank est toujours lisible. |
| `fig_communities_graph` : étiquettes sur les **centroïdes** | Au centre du graphe les gros nœuds se touchent ; poser l'étiquette sur le nœud principal les fait se recouvrir. |
| Étiquettes de `fig_rq1_spearman` après la **borne haute de l'IC** | Sinon elles chevauchent la barre d'erreur. |

## `config.yaml` — tous les paramètres

| Paramètre | Valeur | Influence sur les résultats |
|---|---|---|
| `seed` | 42 | **Oui.** Pilote, Louvain, bootstrap, marches node2vec, GCN, baselines aléatoires, échantillons. Une seule graine pour tout le projet. |
| `crawl.shards` | 4 | Non. Découpage du travail. |
| `crawl.concurrency` | 3 par lot (12 au total) | **Effet non mesuré.** Voir la limite déclarée. |
| `crawl.timeout_s` | 30 | **Oui.** Détermine ce qui est un timeout. |
| `crawl.wait_after_load_s` | 6 | **Oui.** Détermine combien de requêtes différées sont vues. |
| `crawl.retry.concurrency` | 10 | Effet non mesuré. |
| `crawl.retry.timeout_s` | 45 | **Oui**, et c'est pourquoi il est annoncé. |
| `tables.min_requests_usable` | 2 | **Oui.** Définit « site exploitable ». |
| `graph.jaccard_min` | 0.1 | **Oui.** Densité de `G_co`, donc toutes les communautés. |
| `graph.co_min` | 2 | **Oui.** Sans lui, une co-occurrence unique donne un Jaccard de 1. |
| `communities.resolution` | 1.0 | **Oui.** Granularité de Louvain. |
| `communities.n_random_baseline` | 100 | Non (précision de la baseline seulement). |
| `communities.n_random_baseline_final` | 1000 | Non, mais fixe la résolution de la valeur p. |
| `communities.min_owner_domains` | 2 | **Oui.** Définit le périmètre de RQ3. |
| `communities.exclude_owners` | 11 noms | **Oui**, pour la variante manuelle. Remplacé par le critère PSL dans la version principale. |
| `controls.site_thresholds` | [1, 2, 5] | Non : ce sont les périmètres rapportés, pas un choix caché. |
| `controls.n_bootstrap` | 2000 | Non (largeur des IC seulement). |
| `controls.ci_level` | 0.95 | Convention. |
| `controls.focus_domain` | `criteo.com` | Non : illustration. |
| `controls.rank_gap_min_sites` | 5 | **Oui** pour le tableau des écarts de rang. |
| `rq2.n_splits` | 5 | **Oui.** |
| `rq2.node2vec.*` | dim 64, 10 marches, longueur 40, fenêtre 5, p 1, q 0,5, 5 négatifs, 3 époques | **Oui.** Fixés a priori, **sans grille**. |
| `rq2.gcn.*` | 32 unités, 200 époques, lr 0,01 | **Oui.** Valeurs par défaut de la littérature, sans réglage. |
| `rank.damping` | 0.85 | **Oui.** Valeur de Brin & Page. |
| `rank.tol` | 1e-10 | Non : bien en deçà de la précision utile. |
| `rank.max_iter` | 1000 | Non : atteint en ~110 itérations. |

---

## Ce que les tests garantissent

183 tests, dont ceux qui portent une valeur **calculée à la main** :

| Test | Valeur attendue, et d'où elle vient |
|---|---|
| `test_pagerank_exemple_des_slides_d_egal_1` | (0,4 ; 0,2 ; 0,4) — `r_A = r_C`, `r_B = r_A/2`, somme `2,5·r_A = 1` |
| `test_betweenness_etoile_a_6_feuilles` | 15 — `C(6,2)` paires de feuilles passant par le centre |
| `test_girvan_newman_coupe_le_pont_en_premier` | `Q = 5/14` — `2·(3/7 − (7/14)²)` sur 7 arêtes |
| `test_ari_negatif_quand_les_communautes_coupent_les_proprietaires` | `−4/11` — table de contingence développée dans le commentaire |
| `test_nmi_reference_points` | `2·log2/log12 = 0,5579` — entropies calculées à la main |
| `test_transition_weights_p1_q05` | (1/6 ; 1/6 ; 1/3 ; 1/3) — poids `α` 1, 1, 2, 2 normalisés |
| `test_normalize_adjacency_chaine_de_3` | `Â = [[1/2, 1/√6, 0], [1/√6, 1/3, 1/√6], [0, 1/√6, 1/2]]` |
| `test_unknown_coverage`, `test_precision_at_k`, `test_average_precision` | fractions développées dans les commentaires |

Et le garde-fou structurel : **`tests/test_leakage.py`** vérifie qu'aucun fichier hors
`labels/`, `eval/`, `discover/`, `feasibility/` et `tools/` ne mentionne `labels.parquet`,
`tm.labels`, `tracker_radar`, `easyprivacy` ou `load_tracker_radar`. C'est ce qui garantit que
les features de RQ2 et les communautés de RQ3 ne contiennent pas la réponse.
