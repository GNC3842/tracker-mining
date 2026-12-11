"""RQ3 final : Girvan-Newman (L03-2) contre Louvain, sur le périmètre restreint.

Périmètre : les domaines pour lesquels la question « une communauté retrouve-t-elle
un propriétaire ? » peut recevoir une réponse.
1. n'être pas isolé dans G_co (un singleton forcé ne teste rien) ;
2. n'être pas sous un suffixe de la section PRIVÉE de la PSL : ces domaines sont
   des clients d'un service (cloudfront.net, github.io), pas des filiales, donc
   leur « propriétaire » commun ne traduit aucune parenté. Critère fixé a
   priori, qui remplace la liste d'hébergeurs écrite à la main ;
3. avoir un propriétaire possédant au moins 2 domaines parmi ceux qui restent.

La variante `manual_owner_list` rejoue le tout avec l'ancienne liste, pour
montrer que la conclusion ne dépend pas du critère choisi.

Sorties : results/rq3_final.json, results/tables/rq3_communities.csv et .tex

Usage : python -m tm.eval.rq3_final [--config config.yaml]
"""
import argparse
import time
from collections import Counter, defaultdict

import networkx as nx
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from tm.config import ensure_dir, load_config, repo_path
from tm.domains import under_private_suffix
from tm.eval.communities import ari_nmi, nmi_reference_points
from tm.eval.rq1_course import to_latex
from tm.graph.girvan_newman import girvan_newman, partition_to_map
from tm.graph.io import load_graph
from tm.io import write_result


def perimeter(doms, degrees, owner_by_domain, min_owner_domains, exclude_owners=None):
  """Domaines retenus -> propriétaire. exclude_owners=None : critère PSL privée."""
  keep = {}
  for d, k in zip(doms, degrees):
    o = owner_by_domain.get(d) or ""
    if k == 0 or not o:
      continue
    if exclude_owners is None:
      if under_private_suffix(d):
        continue
    elif o in set(exclude_owners):
      continue
    keep[d] = o
  counts = Counter(keep.values())
  return {d: o for d, o in keep.items() if counts[o] >= min_owner_domains}


def random_baseline(comm_labels, owner_labels, n_draws, seed, observed_ari):
  """Partitions aléatoires de mêmes tailles : moyenne, écart-type, valeur p.

  p empirique = (nb de tirages au moins aussi bons + 1) / (n_draws + 1).
  Le +1 évite d'annoncer p = 0, qu'un millier de tirages ne peut pas établir.
  """
  rng = np.random.default_rng(seed)
  labels = np.asarray(comm_labels)
  aris, nmis = [], []
  for _ in range(n_draws):
    a, n = ari_nmi(rng.permutation(labels), owner_labels)
    aris.append(a)
    nmis.append(n)
  aris = np.asarray(aris)
  ge = int((aris >= observed_ari).sum())
  return {"n_draws": n_draws,
          "ari_mean": round(float(aris.mean()), 4), "ari_std": round(float(aris.std()), 4),
          "ari_p95": round(float(np.percentile(aris, 95)), 4),
          "ari_max": round(float(aris.max()), 4),
          "nmi_mean": round(float(np.mean(nmis)), 4), "nmi_std": round(float(np.std(nmis)), 4),
          "n_draws_ge_observed": ge,
          "p_value_empirical": round((ge + 1) / (n_draws + 1), 4)}


def evaluate(name, comm_map, nodes, owners, G, n_draws, seed):
  """ARI, NMI et modularité d'une partition sur le périmètre."""
  comm_labels = [comm_map[d] for d in nodes]
  owner_labels = [owners[d] for d in nodes]
  ari, nmi = ari_nmi(comm_labels, owner_labels)
  parts = defaultdict(set)
  for d in nodes:
    parts[comm_map[d]].add(d)
  sizes = sorted((len(p) for p in parts.values()), reverse=True)
  return {
    "method": name, "n_communities": len(parts), "community_sizes": sizes[:15],
    "modularity": round(nx.community.modularity(G, list(parts.values()), weight=None), 4),
    "ari": round(ari, 4), "nmi": round(nmi, 4),
    "baseline_random": random_baseline(comm_labels, owner_labels, n_draws, seed, ari),
    "nmi_reference_points": nmi_reference_points(owner_labels),
  }


def composition(comm_map, owners, n_sites, top_n=5, examples=4):
  """Les plus grandes communautés : propriétaires dominants et exemples."""
  parts = defaultdict(list)
  for d, c in comm_map.items():
    parts[c].append(d)
  rows = []
  for c, members in sorted(parts.items(), key=lambda kv: -len(kv[1]))[:top_n]:
    own = Counter(owners[d] for d in members)
    main, main_n = own.most_common(1)[0]
    top_doms = sorted(members, key=lambda d: -n_sites.get(d, 0))[:examples]
    rows.append({
      "community": c, "size": len(members), "n_owners": len(own),
      "dominant_owner": main, "dominant_share": round(main_n / len(members), 2),
      "other_owners": "; ".join(o for o, _ in own.most_common(4)[1:]),
      "example_domains": "; ".join(top_doms),
    })
  return pd.DataFrame(rows)


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  ap.add_argument("--max-removals", type=int, default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  results = ensure_dir(a.results or cfg["paths"]["results"])
  cc = cfg["communities"]
  n_draws = cc["n_random_baseline_final"]

  M, doms = load_graph(interim, "g_co")
  lab = pq.read_table(interim / "labels.parquet",
                      columns=["domain", "owner", "n_sites"]).to_pandas()
  # pd.isna et non "o or ''": un NaN pandas est truthy, les domaines sans
  # propriétaire passeraient le filtre du périmètre.
  owners_all = {d: ("" if pd.isna(o) else str(o)) for d, o in zip(lab.domain, lab.owner)}
  n_sites = dict(zip(lab.domain, lab.n_sites))
  degrees = np.diff(M.tocsr().indptr)

  out = {"variants": {}}
  for variant, excl in (("psl_private_suffix", None),
                        ("manual_owner_list", cc["exclude_owners"])):
    owners = perimeter(doms, degrees, owners_all, cc["min_owner_domains"], excl)
    idx = {d: i for i, d in enumerate(doms)}
    nodes = sorted(owners)
    sub = M[[idx[d] for d in nodes]][:, [idx[d] for d in nodes]]
    G = nx.relabel_nodes(nx.from_scipy_sparse_array(sub),
                         {i: nodes[i] for i in range(len(nodes))})
    G.remove_nodes_from(list(nx.isolates(G)))
    nodes = sorted(G.nodes)
    owners = {d: owners[d] for d in nodes}

    t0 = time.perf_counter()
    history, best = girvan_newman(G, max_removals=a.max_removals)
    t_gn = time.perf_counter() - t0
    gn_map = partition_to_map(best["partition"])
    lv_parts = nx.community.louvain_communities(G, weight="weight", seed=cfg["seed"],
                                                resolution=cc["resolution"])
    lv_map = partition_to_map(lv_parts)

    v = {
      "perimeter": {"n_domains": len(nodes), "n_owners": len(set(owners.values())),
                    "n_edges": G.number_of_edges(),
                    "criterion": "PSL private suffix" if excl is None else "manual owner list"},
      "girvan_newman": {**evaluate("girvan_newman", gn_map, nodes, owners, G, n_draws,
                                   cfg["seed"]),
                        "edges_removed_at_cut": best["removed"], "runtime_s": round(t_gn, 1)},
      "louvain": evaluate("louvain", lv_map, nodes, owners, G, n_draws, cfg["seed"]),
    }
    if variant == "psl_private_suffix":
      v["gn_modularity_history"] = history
      # Partitions écrites sur disque : la figure du périmètre en a besoin, et
      # relancer Girvan-Newman pour dessiner coûterait dix minutes de plus.
      pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "domain": nodes, "owner": [owners[d] for d in nodes],
        "gn_community": [gn_map[d] for d in nodes],
        "louvain_community": [lv_map[d] for d in nodes]}), preserve_index=False),
        interim / "rq3_partitions.parquet")
      tables = ensure_dir(results / "tables")
      comp = composition(gn_map, owners, n_sites)
      comp.to_csv(tables / "rq3_communities.csv", index=False)
      (tables / "rq3_communities.tex").write_text(
        to_latex(comp[["community", "size", "n_owners", "dominant_owner", "dominant_share"]],
                 "Five largest Girvan-Newman communities on the restricted perimeter.",
                 "tab:rq3_communities"), encoding="utf-8")
      v["composition"] = comp.to_dict("records")
    out["variants"][variant] = v

  out["headline"] = {
    k: out["variants"]["psl_private_suffix"][k]["ari"] for k in ("girvan_newman", "louvain")}
  write_result(results / "rq3_final.json", out, cfg)

  for name, v in out["variants"].items():
    p = v["perimeter"]
    print(f"\n{name} : {p['n_domains']} domaines, {p['n_owners']} propriétaires, "
          f"{p['n_edges']} arêtes")
    for m in ("girvan_newman", "louvain"):
      e = v[m]
      b = e["baseline_random"]
      print(f"  {m:14s} ARI={e['ari']:.4f}  Q={e['modularity']:.4f}  "
            f"communautés={e['n_communities']:3d}  "
            f"hasard={b['ari_mean']:+.4f}±{b['ari_std']:.4f}  p={b['p_value_empirical']}")


if __name__ == "__main__":
  main()
