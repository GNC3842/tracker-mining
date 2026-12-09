"""RQ3 — Les communautés de G_co retrouvent-elles les propriétaires des traceurs ?

Entrées : interim/communities.parquet (tm.graph.communities), interim/g_co.npz,
interim/labels.parquet (colonne owner, venue de Tracker Radar).
Sortie : results/rq3_communities.json

Seuls les domaines dont le propriétaire est connu entrent dans la comparaison :
pour les autres il n'y a rien à comparer, et les compter comme un propriétaire
"inconnu" commun les rassemblerait à tort dans un même groupe.

ARI (Adjusted Rand Index) et NMI (Normalized Mutual Information) valent 1 pour
deux partitions identiques et environ 0 pour deux partitions sans rapport.
L'ARI est déjà corrigé du hasard, mais pas le NMI : on compare donc les deux à
une baseline obtenue en permutant au hasard les numéros de communauté des mêmes
domaines. La permutation conserve exactement le nombre et la taille des
communautés, donc l'écart observé ne vient pas de la forme de la partition.

Usage : python -m tm.eval.communities [--config config.yaml]
"""
import argparse
from collections import Counter

import numpy as np
import pyarrow.parquet as pq
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score

from tm.config import ensure_dir, load_config, repo_path
from tm.graph.communities import modularity
from tm.graph.io import load_graph
from tm.io import write_result


def ari_nmi(comm_labels, owner_labels):
  """(ARI, NMI) entre deux étiquetages des mêmes domaines, dans le même ordre."""
  return (float(adjusted_rand_score(owner_labels, comm_labels)),
          float(normalized_mutual_info_score(owner_labels, comm_labels)))


def random_baseline(comm_labels, owner_labels, n_draws, seed):
  """ARI et NMI de partitions aléatoires de mêmes tailles (n_draws tirages)."""
  rng = np.random.default_rng(seed)
  labels = np.asarray(comm_labels)
  aris, nmis = [], []
  for _ in range(n_draws):
    ari, nmi = ari_nmi(rng.permutation(labels), owner_labels)
    aris.append(ari)
    nmis.append(nmi)
  return {"n_draws": n_draws, "ari": _dist(aris), "nmi": _dist(nmis)}


def _dist(values):
  return {"mean": round(float(np.mean(values)), 4), "std": round(float(np.std(values)), 4),
          "p95": round(float(np.percentile(values, 95)), 4),
          "max": round(float(np.max(values)), 4)}


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  ccfg = cfg["communities"]

  comm = {r["domain"]: r["community"]
          for r in pq.read_table(interim / "communities.parquet").to_pylist()}
  owners = pq.read_table(interim / "labels.parquet", columns=["domain", "owner"]).to_pylist()
  known = [r for r in owners if r["owner"] and r["domain"] in comm]
  comm_labels = [comm[r["domain"]] for r in known]
  owner_labels = [r["owner"] for r in known]

  ari, nmi = ari_nmi(comm_labels, owner_labels)
  baseline = random_baseline(comm_labels, owner_labels, ccfg["n_random_baseline"], cfg["seed"])
  M, doms = load_graph(interim, "g_co")
  q = modularity(M, doms, comm, resolution=ccfg["resolution"])

  sizes = Counter(comm.values())
  summary = {
    "n_domains": len(comm), "n_communities": len(sizes), "modularity": round(q, 4),
    "n_singletons": sum(1 for s in sizes.values() if s == 1),
    "evaluated": {"n_domains": len(known), "n_owners": len(set(owner_labels)),
                  "n_communities": len(set(comm_labels)),
                  "share_of_domains": round(len(known) / max(1, len(comm)), 4)},
    "ari": round(ari, 4), "nmi": round(nmi, 4),
    "baseline_random": baseline,
  }
  write_result(repo_path(a.results or cfg["paths"]["results"]) / "rq3_communities.json",
               summary, cfg)
  for k, v in summary.items():
    print(f"{k:16s} {v}")


if __name__ == "__main__":
  main()
