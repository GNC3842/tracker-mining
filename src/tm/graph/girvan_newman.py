"""Girvan-Newman, méthode de détection de communautés du cours (L03-2).

Principe : une arête qui relie deux communautés porte beaucoup de plus courts
chemins. On retire donc l'arête de plus forte betweenness, on RECALCULE toutes
les betweenness (c'est ce recalcul qui fait la méthode, et son coût), et on
recommence. Le graphe se fragmente, et on garde la découpe dont la modularité
est maximale.

Coût : une passe de betweenness est O(nm), répétée m fois, soit O(nm²). Sur un
graphe de quelques centaines de nœuds c'est l'affaire d'une minute ; sur G_co
entier (3 596 nœuds, 13 359 arêtes) ce serait des jours, d'où l'application au
seul périmètre restreint. Louvain reste la méthode qui passe à l'échelle.

Aucun label n'est lu ici (tests/test_leakage.py).
"""
import networkx as nx


def girvan_newman(G, max_removals=None, weight=None):
  """Déroule la méthode et renvoie (historique, meilleure partition).

  historique : une entrée par état du graphe, dès le départ (0 arête retirée),
  avec le nombre d'arêtes retirées, le nombre de composantes et la modularité
  de la partition en composantes connexes.

  La modularité est TOUJOURS mesurée sur le graphe de départ : juger une
  partition sur le graphe amputé la ferait paraître meilleure à chaque retrait.

  weight=None : betweenness non pondérée, comme dans les slides. Le poids de
  G_co est un Jaccard, c'est une similarité, pas une longueur de chemin.
  """
  G0 = G.copy()
  H = G.copy()
  history, best = [], None
  limit = H.number_of_edges() if max_removals is None else min(max_removals,
                                                               H.number_of_edges())
  for removed in range(limit + 1):
    parts = [set(c) for c in nx.connected_components(H)]
    q = nx.community.modularity(G0, parts, weight=weight)
    history.append({"removed": removed, "n_components": len(parts), "modularity": round(q, 6)})
    if best is None or q > best[0]:
      best = (q, removed, parts)
    if removed == limit:
      break
    eb = nx.edge_betweenness_centrality(H, weight=weight)
    if not eb:
      break
    H.remove_edge(*max(eb, key=eb.get))
  q, removed, parts = best
  return history, {"modularity": round(q, 6), "removed": removed,
                   "n_communities": len(parts), "partition": parts}


def partition_to_map(parts):
  """Liste d'ensembles -> dict nœud -> numéro, communautés triées par taille."""
  ordered = sorted(parts, key=len, reverse=True)
  return {n: i for i, part in enumerate(ordered) for n in part}
