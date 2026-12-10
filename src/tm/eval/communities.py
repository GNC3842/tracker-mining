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


def restrict(comm, owner_by_domain, connected, exclude_owners, min_owner_domains):
  """Sous-ensemble de domaines sur lequel la question de RQ3 a un sens.

  Trois filtres, dans cet ordre :
  1. le domaine a au moins une arête dans G_co. Un nœud isolé est un singleton
     forcé : il ne teste rien, et il y en a 2 455 sur 3 596.
  2. son propriétaire n'est ni un hébergeur ni un CDN (liste de config.yaml) :
     leurs domaines sont des clients distincts, pas une entreprise commune.
  3. son propriétaire possède au moins min_owner_domains domaines PARMI CEUX QUI
     RESTENT après les deux premiers filtres. Un propriétaire d'un seul domaine
     ne peut pas être retrouvé par une communauté, et sa présence écrase l'ARI.
  """
  keep = {d: o for d, o in owner_by_domain.items()
          if d in comm and d in connected and o and o not in set(exclude_owners)}
  counts = Counter(keep.values())
  keep = {d: o for d, o in keep.items() if counts[o] >= min_owner_domains}
  doms = sorted(keep)
  return doms, [comm[d] for d in doms], [keep[d] for d in doms]


def nmi_reference_points(owner_labels):
  """NMI de trois partitions de référence, pour situer la valeur observée.

  Le NMI n'est pas corrigé du hasard. Si "tous singletons" donne déjà 0,8, alors
  un NMI observé de 0,8 ne dit rien de l'alignement sur les propriétaires : il
  dit seulement que la partition compte beaucoup de petits groupes. C'est le
  contrôle qui empêche de lire ce 0,8 comme un score de qualité.
  """
  n = len(owner_labels)
  return {
    "identique_aux_proprietaires": round(ari_nmi(owner_labels, owner_labels)[1], 4),
    "une_seule_communaute": round(ari_nmi([0] * n, owner_labels)[1], 4),
    "tous_singletons": round(ari_nmi(list(range(n)), owner_labels)[1], 4),
  }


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

  # Variante restreinte : la question de RQ3 n'a de sens que là où une communauté
  # pourrait effectivement retrouver un propriétaire.
  connected = {d for d, deg in zip(doms, np.diff(M.tocsr().indptr)) if deg > 0}
  rdoms, rcomm, rowners = restrict({d: comm[d] for d in comm},
                                   {r["domain"]: r["owner"] for r in owners},
                                   connected, ccfg["exclude_owners"],
                                   ccfg["min_owner_domains"])
  restricted = {"n_domains": len(rdoms), "n_owners": len(set(rowners)),
                "n_communities": len(set(rcomm)),
                "filters": {"connected_in_g_co": True,
                            "min_owner_domains": ccfg["min_owner_domains"],
                            "n_excluded_owners": len(ccfg["exclude_owners"])}}
  if len(rdoms) >= 3:
    rari, rnmi = ari_nmi(rcomm, rowners)
    restricted |= {
      "ari": round(rari, 4), "nmi": round(rnmi, 4),
      "baseline_random": random_baseline(rcomm, rowners, ccfg["n_random_baseline"], cfg["seed"]),
      "nmi_reference_points": nmi_reference_points(rowners),
    }

  sizes = Counter(comm.values())
  summary = {
    "n_domains": len(comm), "n_communities": len(sizes), "modularity": round(q, 4),
    "n_singletons": sum(1 for s in sizes.values() if s == 1),
    "evaluated": {"n_domains": len(known), "n_owners": len(set(owner_labels)),
                  "n_communities": len(set(comm_labels)),
                  "share_of_domains": round(len(known) / max(1, len(comm)), 4)},
    "ari": round(ari, 4), "nmi": round(nmi, 4),
    "baseline_random": baseline,
    "nmi_reference_points": nmi_reference_points(owner_labels),
    "restricted": restricted,
  }
  write_result(repo_path(a.results or cfg["paths"]["results"]) / "rq3_communities.json",
               summary, cfg)
  for k, v in summary.items():
    print(f"{k:16s} {v}")


if __name__ == "__main__":
  main()
