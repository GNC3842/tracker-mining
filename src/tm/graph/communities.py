"""E7 — Communautés du graphe de co-occurrence G_co (RQ3).

Louvain cherche la partition qui maximise la modularité : des groupes de domaines
qui apparaissent sur les mêmes sites. L'hypothèse de RQ3 est qu'un tel groupe
correspond souvent à une seule entreprise (un propriétaire Tracker Radar), parce
qu'un site qui installe un service d'un éditeur en installe souvent plusieurs.

Aucun label ni propriétaire n'est lu ici (tests/test_leakage.py) : la comparaison
aux propriétaires est faite par tm.eval.communities.

Sortie : interim/communities.parquet (domain, community).

Usage : python -m tm.graph.communities [--config config.yaml]
"""
import argparse
from collections import Counter, defaultdict

import networkx as nx
import pyarrow as pa
import pyarrow.parquet as pq

from tm.config import ensure_dir, load_config
from tm.graph.io import load_graph


def _nx_graph(M):
  """G_co en graphe networkx ; le poids des arêtes (le Jaccard) va dans "weight"."""
  return nx.from_scipy_sparse_array(M)


def louvain(M, doms, seed, resolution=1.0):
  """(domaine -> numéro de communauté, modularité de la partition).

  Les communautés sont numérotées par taille décroissante : le numéro 0 est
  toujours la plus grosse, ce qui rend les sorties lisibles d'un run à l'autre.
  Les domaines isolés (aucune arête dans G_co) forment chacun leur communauté.
  """
  G = _nx_graph(M)
  parts = sorted(nx.community.louvain_communities(G, weight="weight", seed=seed,
                                                  resolution=resolution),
                 key=len, reverse=True)
  q = nx.community.modularity(G, parts, weight="weight", resolution=resolution)
  return {doms[i]: c for c, part in enumerate(parts) for i in part}, float(q)


def modularity(M, doms, comm, resolution=1.0):
  """Modularité d'une partition déjà calculée (domaine -> communauté)."""
  parts = defaultdict(set)
  for i, d in enumerate(doms):
    parts[comm[d]].add(i)
  return float(nx.community.modularity(_nx_graph(M), list(parts.values()),
                                       weight="weight", resolution=resolution))


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])

  M, doms = load_graph(interim, "g_co")
  comm, q = louvain(M, doms, seed=cfg["seed"], resolution=cfg["communities"]["resolution"])
  pq.write_table(pa.table({"domain": doms, "community": [comm[d] for d in doms]}),
                 interim / "communities.parquet")

  sizes = Counter(comm.values())
  print(f"{len(doms)} domaines, {len(sizes)} communautés "
        f"({sum(1 for s in sizes.values() if s == 1)} singletons), modularité {q:.4f}")
  print("tailles des 10 plus grosses :", [s for _, s in sizes.most_common(10)])


if __name__ == "__main__":
  main()
