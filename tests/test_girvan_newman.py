"""Girvan-Newman sur le graphe des slides : deux triangles reliés par un pont."""
import networkx as nx
import pytest

from tm.graph.girvan_newman import girvan_newman, partition_to_map

EDGES = [(0, 1), (0, 2), (1, 2), (3, 4), (3, 5), (4, 5), (2, 3)]


def graph():
  G = nx.Graph()
  G.add_nodes_from(range(6))
  G.add_edges_from(EDGES)
  return G


def test_girvan_newman_coupe_le_pont_en_premier():
  """L'arête 2-3 porte tous les chemins entre les deux triangles : sa
  betweenness est maximale, elle part donc au premier tour.

  Après ce retrait, la partition est {0,1,2} / {3,4,5}, de modularité
  2 * (3/7 - (7/14)^2) = 5/14, calculée sur le graphe de DÉPART (7 arêtes).
  """
  history, best = girvan_newman(graph())
  assert history[0] == {"removed": 0, "n_components": 1, "modularity": 0.0}
  assert best["removed"] == 1
  assert best["n_communities"] == 2
  assert best["modularity"] == pytest.approx(5 / 14, abs=1e-6)
  assert {frozenset(p) for p in best["partition"]} == {frozenset({0, 1, 2}),
                                                      frozenset({3, 4, 5})}


def test_historique_complet_et_decroissance_finale():
  history, _ = girvan_newman(graph())
  assert len(history) == len(EDGES) + 1          # un état par retrait, plus l'état initial
  assert history[-1]["n_components"] == 6        # plus aucune arête : 6 singletons
  assert history[-1]["modularity"] < history[1]["modularity"]


def test_partition_to_map_numerote_par_taille():
  m = partition_to_map([{"c"}, {"a", "b", "d"}])
  assert m == {"a": 0, "b": 0, "d": 0, "c": 1}


def test_max_removals_arrete_tot():
  history, best = girvan_newman(graph(), max_removals=1)
  assert len(history) == 2
  assert best["removed"] == 1
