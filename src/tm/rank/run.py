"""E6 — Classement des domaines du graphe d'inclusion G_inc.

Sorties : interim/ranks.parquet (un score par domaine) et results/rank_summary.json
(convergence, top 20, corrélations de Spearman).

Trois PageRank sont calculés, du plus fidèle au cours au plus adapté :
- "cours, non pondéré" : graphe binaire (A > 0), d = 0,85, téléportation 1/N,
  nœud pendant redistribué sur 1/N. C'est exactement la formule de L03-1 ;
- "pondéré" : même téléportation, mais A[u, v] = nombre de sites. Un nœud qui
  n'a qu'une arête sortante transmet toute sa masse, que l'arête vienne de 1
  site ou de 1 000, d'où l'écart avec la version binaire ;
- "pondéré ancré" (mesure principale) : téléportation proportionnelle à
  fp_loads, c.-à-d. aux tiers chargés directement par les sites.

Les trois sont publiés côte à côte : la version pondérée et la version ancrée
sont des ADAPTATIONS, et le rapport doit pouvoir les comparer à la formule nue.

Question du projet : PageRank apporte-t-il plus que le simple comptage de sites ?
-> corrélation de Spearman entre PageRank et prévalence.

Usage : python -m tm.rank.run [--config config.yaml]
"""
import argparse

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.stats import spearmanr

from tm.config import ensure_dir, load_config, repo_path
from tm.graph.io import load_graph
from tm.io import write_result
from tm.rank.hits import hits
from tm.rank.pagerank import binarize, pagerank


def rho(x, y):
  """Spearman, ou None si une des deux séries est constante (corrélation indéfinie)."""
  if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
    return None
  return round(float(spearmanr(x, y).statistic), 4)


def site_teleport(fp_loads):
  """Vecteur de téléportation proportionnel au nombre de sites qui chargent
  directement chaque domaine (None si aucun chargement direct)."""
  v = np.asarray(fp_loads, dtype=np.float64)
  return v if v.sum() > 0 else None


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  ap.add_argument("--top", type=int, default=20)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  rc = cfg["rank"]

  A, doms = load_graph(interim, "g_inc")
  nodes = pq.read_table(interim / "nodes.parquet").to_pandas()
  kw = dict(d=rc["damping"], tol=rc["tol"], max_iter=rc["max_iter"])
  # Trois variantes, de la plus proche du cours à la plus adaptée au problème.
  pr_c = pagerank(binarize(A), **kw)                  # cours : graphe binaire, téléportation 1/N
  pr_w = pagerank(A, **kw)                            # pondéré par le nombre de sites
  v = site_teleport(nodes["fp_loads"].values)
  pr_s = pagerank(A, **kw, personalization=v)         # pondéré + ancré sur les sites
  hub, auth = hits(A, tol=rc["tol"], max_iter=rc["max_iter"])

  in_w = np.asarray(A.sum(axis=0)).ravel()
  out_w = np.asarray(A.sum(axis=1)).ravel()
  in_deg = np.diff(A.tocsc().indptr)
  out_deg = np.diff(A.indptr)
  df = nodes.assign(pagerank_course=pr_c.scores, pagerank_weighted=pr_w.scores,
                    pagerank_weighted_site=pr_s.scores,
                    hub=hub.scores, authority=auth.scores,
                    in_w=in_w, out_w=out_w, in_deg=in_deg, out_deg=out_deg)
  pq.write_table(pa.Table.from_pandas(df, preserve_index=False), interim / "ranks.parquet")

  # Corrélations et top-N sur les nœuds qui ont au moins une arête tiers -> tiers.
  linked = df[(in_deg + out_deg) > 0]

  def top(col):
    return linked.nlargest(a.top, col)[["domain", col, "n_sites"]].to_dict("records")

  summary = {
    "n_nodes": len(df), "n_nodes_with_tp_edge": len(linked),
    "pagerank_course": {"iterations": pr_c.n_iter, "converged": pr_c.converged,
                        "graph": "binary (A > 0)", "teleport": "uniform 1/N",
                        "damping": rc["damping"]},
    "pagerank_weighted": {"iterations": pr_w.n_iter, "converged": pr_w.converged,
                          "graph": "weighted by number of sites", "teleport": "uniform 1/N"},
    "pagerank_weighted_site": {"iterations": pr_s.n_iter, "converged": pr_s.converged,
                               "graph": "weighted by number of sites",
                               "teleport": "fp_loads" if v is not None else "uniform"},
    "hits": {"iterations": hub.n_iter, "converged": hub.converged},
    "spearman": {
      "pagerank_course_vs_prevalence": rho(linked.pagerank_course.values, linked.n_sites.values),
      "pagerank_weighted_vs_prevalence": rho(linked.pagerank_weighted.values, linked.n_sites.values),
      "pagerank_weighted_site_vs_prevalence": rho(linked.pagerank_weighted_site.values, linked.n_sites.values),
      "authority_vs_in_weight": rho(linked.authority.values, linked.in_w.values),
      "hub_vs_out_weight": rho(linked.hub.values, linked.out_w.values),
    },
    "top_pagerank_course": top("pagerank_course"),
    "top_pagerank_weighted": top("pagerank_weighted"),
    "top_pagerank_weighted_site": top("pagerank_weighted_site"),
    "top_authority": top("authority"), "top_hub": top("hub"),
  }
  write_result(repo_path(a.results or cfg["paths"]["results"]) / "rank_summary.json", summary, cfg)
  print(f"PageRank cours : {pr_c.n_iter} it. · pondéré : {pr_w.n_iter} it. · "
        f"pondéré ancré : {pr_s.n_iter} it. · HITS : {hub.n_iter} it.")
  print("Spearman :", summary["spearman"])
  print(linked.nlargest(min(10, len(linked)), "pagerank_weighted_site")
        [["domain", "pagerank_weighted_site", "pagerank_course", "authority", "hub",
          "n_sites"]].to_string(index=False))


if __name__ == "__main__":
  main()
