"""Analyses de contrôle : chaque chiffre du rapport résiste-t-il à son seuil ?

59 % des domaines n'apparaissent que sur un seul site. Toute moyenne calculée
sur l'ensemble des domaines est donc dominée par cette longue traîne, faite
d'hébergeurs et de domaines propres à un site plutôt que de traceurs. Ce module
recalcule les chiffres clés en écartant cette traîne, et répond à quatre
objections précises :

a. la part de domaines inconnus de Tracker Radar dépend-elle du seuil de sites ?
b. le ρ de Spearman de RQ1 survit-il au retrait des domaines vus une seule fois,
   et le PageRank ancré est-il autre chose que son propre vecteur de téléportation ?
c. mean_implicit_share change-t-il quand on écarte les domaines vus une fois ?
d. les 951 collecteurs purs sont-ils des traceurs, ou n'importe quoi ?
e. criteo.com, 10e du PageRank avec seulement 249 sites, est-il vraiment atteint
   indirectement ?

Ce module lit les labels : il doit donc rester sous src/tm/eval/
(tests/test_leakage.py).

Sortie : results/controls.json

Usage : python -m tm.eval.controls [--config config.yaml]
"""
import argparse
from collections import Counter

import numpy as np
import pyarrow.parquet as pq
from scipy.stats import spearmanr

from tm.config import ensure_dir, load_config, repo_path
from tm.io import write_result
from tm.parse.resolve import FP_NODE


def unknown_coverage(rows, thresholds):
  """(a) Part de domaines absents de Tracker Radar, par seuil de sites.

  La version pondérée compte les paires site-domaine : un domaine vu sur 1 000
  sites y pèse 1 000 fois plus qu'un domaine vu une fois. C'est la part qui
  répond à "quelle fraction de ce qu'un visiteur rencontre est inconnue".
  """
  out = {}
  for k in thresholds:
    sel = [r for r in rows if r["n_sites"] >= k]
    n_unk = sum(1 for r in sel if r["label"] == "unknown")
    out[f"n_sites_ge_{k}"] = {"n_domains": len(sel), "n_unknown": n_unk,
                              "share_unknown": round(n_unk / max(1, len(sel)), 4)}
  pairs = sum(r["n_sites"] for r in rows)
  pairs_unk = sum(r["n_sites"] for r in rows if r["label"] == "unknown")
  out["weighted_by_site_domain_pairs"] = {
    "n_pairs": int(pairs), "n_pairs_unknown": int(pairs_unk),
    "share_unknown": round(pairs_unk / max(1, pairs), 4)}
  return out


def spearman_ci(x, y, n_boot, seed, level=0.95):
  """ρ de Spearman et son intervalle de confiance par bootstrap sur les paires.

  On retire les paires (x_i, y_i) avec remise, n_boot fois, et on prend les
  centiles de la distribution obtenue. None si une série est constante : la
  corrélation n'est alors pas définie.
  """
  x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
  if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
    return None
  rng = np.random.default_rng(seed)
  n = len(x)
  boots = []
  for _ in range(n_boot):
    i = rng.integers(0, n, n)
    if np.ptp(x[i]) == 0 or np.ptp(y[i]) == 0:
      continue
    boots.append(spearmanr(x[i], y[i]).statistic)
  lo, hi = np.percentile(boots, [100 * (1 - level) / 2, 100 * (1 + level) / 2])
  return {"rho": round(float(spearmanr(x, y).statistic), 4),
          "ci_low": round(float(lo), 4), "ci_high": round(float(hi), 4),
          "n": n, "n_boot": len(boots), "ci_level": level}


def rq1_robustness(ranks, min_sites, n_boot, seed, level):
  """(b) ρ de RQ1 sur les domaines vus sur au moins min_sites sites.

  ρ(PageRank ancré, fp_loads) est le contrôle décisif : fp_loads EST le vecteur
  de téléportation du PageRank ancré. Si ce ρ valait 1, le PageRank ancré ne
  serait qu'un habillage de son propre vecteur d'entrée et n'apporterait rien.
  """
  sel = ranks[(ranks.n_sites >= min_sites) & ((ranks.in_deg + ranks.out_deg) > 0)]
  pairs = {
    "pagerank_weighted_site_vs_prevalence": ("pagerank_weighted_site", "n_sites"),
    "pagerank_weighted_vs_prevalence": ("pagerank_weighted", "n_sites"),
    "pagerank_course_vs_prevalence": ("pagerank_course", "n_sites"),
    "pagerank_weighted_site_vs_teleport_fp_loads": ("pagerank_weighted_site", "fp_loads"),
    "authority_vs_in_weight": ("authority", "in_w"),
    "hub_vs_out_weight": ("hub", "out_w"),
  }
  return {"min_sites": min_sites, "n_domains": int(len(sel)),
          **{name: spearman_ci(sel[a].values, sel[b].values, n_boot, seed, level)
             for name, (a, b) in pairs.items()}}


def implicit_share(nodes, thresholds):
  """(c) Part de présence indirecte, par seuil de sites."""
  out = {}
  for k in thresholds:
    sel = nodes[nodes.n_sites >= k]
    out[f"n_sites_ge_{k}"] = {
      "n_domains": int(len(sel)),
      "mean_implicit_share": round(float(sel.implicit_share.mean()), 4) if len(sel) else None,
      "median_implicit_share": round(float(sel.implicit_share.median()), 4) if len(sel) else None,
    }
  return out


def collectors_by_label(ranks, labels):
  """(d) Les collecteurs purs (aucune arête sortante, au moins une entrante),
  répartis par étiquette."""
  pure = ranks[(ranks.out_deg == 0) & (ranks.in_deg > 0)]
  lab = dict(zip(labels["domain"], labels["label"]))
  counts = Counter(lab.get(d, "absent_des_labels") for d in pure.domain)
  n = len(pure)
  return {"n_collectors": int(n),
          "by_label": {k: {"n": v, "share": round(v / max(1, n), 4)}
                       for k, v in counts.most_common()},
          "share_of_all_nodes": round(n / max(1, len(ranks)), 4)}


def focus_domain(requests, nodes, domain):
  """(e) Un domaine en détail : présence indirecte et sites d'où viennent ses
  arêtes entrantes.

  Les arêtes entrantes de G_inc sont tiers -> tiers : on écarte donc les
  requêtes initiées par le site lui-même (FP_NODE) et par le domaine lui-même
  (les boucles sont retirées du graphe).
  """
  row = nodes[nodes.domain == domain]
  if row.empty:
    return {"domain": domain, "present": False}
  req = requests[requests.domain == domain]
  inc = req[(req.parent_domain != FP_NODE) & (req.parent_domain != domain)
            & req.parent_domain.astype(bool)]
  per_parent = inc.groupby("parent_domain").origin.nunique().sort_values(ascending=False)
  r = row.iloc[0]
  return {
    "domain": domain, "present": True,
    "n_sites": int(r.n_sites), "fp_loads": int(r.fp_loads),
    "implicit_share": round(float(r.implicit_share), 4),
    "n_sites_with_incoming_tp_edge": int(inc.origin.nunique()),
    "n_distinct_parents": int(per_parent.size),
    "top_parents_by_distinct_sites": [{"parent": p, "n_sites": int(c)}
                                      for p, c in per_parent.head(10).items()],
  }


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  cc = cfg["controls"]
  thr = cc["site_thresholds"]

  labels = pq.read_table(interim / "labels.parquet",
                         columns=["domain", "label", "owner", "n_sites"]).to_pandas()
  nodes = pq.read_table(interim / "nodes.parquet").to_pandas()
  ranks = pq.read_table(interim / "ranks.parquet").to_pandas()
  requests = pq.read_table(interim / "requests.parquet",
                           columns=["origin", "domain", "parent_domain"]).to_pandas()

  out = {
    "a_unknown_coverage": unknown_coverage(labels.to_dict("records"), thr),
    "b_rq1_robustness": {
      f"min_sites_{k}": rq1_robustness(ranks, k, cc["n_bootstrap"], cfg["seed"], cc["ci_level"])
      for k in (1, 2)},
    "c_implicit_share": implicit_share(nodes, thr),
    "d_collectors_by_label": collectors_by_label(ranks, labels),
    "e_focus_domain": focus_domain(requests, nodes, cc["focus_domain"]),
  }
  write_result(repo_path(a.results or cfg["paths"]["results"]) / "controls.json", out, cfg)

  print("a. part d'inconnus :",
        {k: v["share_unknown"] for k, v in out["a_unknown_coverage"].items()})
  for k, v in out["b_rq1_robustness"].items():
    print(f"b. {k} ({v['n_domains']} domaines)")
    for name in ("pagerank_weighted_site_vs_prevalence",
                 "pagerank_weighted_site_vs_teleport_fp_loads"):
      ci = v[name]
      print(f"     {name:38s} ρ={ci['rho']} IC95=[{ci['ci_low']}, {ci['ci_high']}]")
  print("c. implicit_share :",
        {k: v["mean_implicit_share"] for k, v in out["c_implicit_share"].items()})
  print("d. collecteurs :", {k: v["n"] for k, v in out["d_collectors_by_label"]["by_label"].items()})
  e = out["e_focus_domain"]
  print(f"e. {e['domain']} : implicit_share={e.get('implicit_share')} "
        f"sites_avec_arête_entrante={e.get('n_sites_with_incoming_tp_edge')}/{e.get('n_sites')}")


if __name__ == "__main__":
  main()
