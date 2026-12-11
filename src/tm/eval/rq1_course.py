"""RQ1 avec les mesures du cours (L03-1) : PageRank apporte-t-il plus qu'un comptage ?

On compare la prévalence (nombre de sites où le domaine apparaît) à cinq
classements calculés sur G_inc : PageRank uniforme (formule du cours), PageRank
ancré sur les sites, autorité HITS, degree prestige et betweenness.

Un ρ proche de 1 signifie que la mesure ne dit rien de plus que le comptage.
L'intérêt du graphe est dans les domaines dont le RANG change beaucoup : d'où le
top 15 des plus gros écarts de rang, qui est le tableau du rapport.

Sorties : results/rq1_course.json, results/tables/rq1_top15.csv et .tex

Usage : python -m tm.eval.rq1_course [--config config.yaml]
"""
import argparse
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from tm.config import ensure_dir, load_config, repo_path
from tm.eval.controls import spearman_ci
from tm.graph.io import load_graph
from tm.io import write_result
from tm.rank.prestige import betweenness, degree_prestige, proximity_prestige

MEASURES = ["pagerank_course", "pagerank_weighted", "pagerank_weighted_site",
            "authority", "hub", "degree_prestige", "proximity_prestige", "betweenness"]

# Libellés publiés. "uniforme" ne doit JAMAIS désigner la version pondérée :
# le PageRank du cours est celui du graphe binaire.
MEASURE_LABELS = {
  "pagerank_course": "PageRank (course, unweighted)",
  "pagerank_weighted": "PageRank (weighted)",
  "pagerank_weighted_site": "PageRank (weighted, site-anchored)",
  "authority": "HITS authority", "hub": "HITS hub",
  "degree_prestige": "Degree prestige", "proximity_prestige": "Proximity prestige",
  "betweenness": "Betweenness",
}


def rank_gaps(df, a="pagerank_weighted_site", b="n_sites", top=15, min_sites=1):
  """Domaines dont le rang change le plus entre deux mesures.

  Les rangs sont denses et décroissants (1 = meilleur). Un écart positif
  signifie que `a` classe le domaine MIEUX que `b` : c'est ce que le graphe
  voit et que le comptage rate.

  min_sites écarte la longue traîne : un domaine vu sur un seul site est dernier
  ex aequo en prévalence, donc il « gagne » des centaines de places sans que
  cela veuille dire quoi que ce soit. Les rangs sont calculés APRÈS ce filtre,
  pour qu'ils décrivent le classement effectivement publié.

  Le classement se fait sur le RAPPORT des rangs, pas sur leur différence : un
  écart absolu favorise mécaniquement les domaines peu présents, dont le rang de
  prévalence est de toute façon mauvais. Passer de la 500e à la 250e place et de
  la 20e à la 10e sont le même gain relatif, et c'est celui-là qui est
  interprétable. Les ex aequo prennent le rang moyen.
  """
  d = df[df[b] >= min_sites].copy()
  d["rank_a"] = d[a].rank(ascending=False, method="average")
  d["rank_b"] = d[b].rank(ascending=False, method="average")
  d["rank_gain"] = (d["rank_b"] - d["rank_a"]).round(1)
  d["rank_ratio"] = (d["rank_b"] / d["rank_a"]).round(2)
  return d.nlargest(top, "rank_ratio")


def to_latex(df, caption, label):
  """Tableau LaTeX simple : booktabs, échappement des underscores."""
  cols = list(df.columns)
  head = " & ".join(c.replace("_", r"\_") for c in cols) + r" \\"
  lines = []
  for _, r in df.iterrows():
    cells = [f"{v:.4g}" if isinstance(v, (int, float, np.floating, np.integer))
             else str(v).replace("_", r"\_") for v in r]
    lines.append(" & ".join(cells) + r" \\")
  return "\n".join([
    r"\begin{table}[ht]", r"\centering",
    r"\begin{tabular}{" + "l" * len(cols) + "}", r"\toprule", head, r"\midrule",
    *lines, r"\bottomrule", r"\end{tabular}",
    rf"\caption{{{caption}}}", rf"\label{{{label}}}", r"\end{table}"])


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  ap.add_argument("--top", type=int, default=15)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  results = ensure_dir(a.results or cfg["paths"]["results"])
  cc = cfg["controls"]

  A, doms = load_graph(interim, "g_inc")
  ranks = pq.read_table(interim / "ranks.parquet").to_pandas()
  labels = pq.read_table(interim / "labels.parquet",
                         columns=["domain", "label", "owner"]).to_pandas()

  t0 = time.perf_counter()
  dp = degree_prestige(A)
  pp = proximity_prestige(A)
  t_prox = time.perf_counter() - t0
  t0 = time.perf_counter()
  bt = betweenness(A, normalized=False)
  t_btw = time.perf_counter() - t0

  df = ranks.assign(degree_prestige=dp, proximity_prestige=pp, betweenness=bt)
  df = df.merge(labels, on="domain", how="left")
  df["label"] = df["label"].fillna("unknown")

  # Comme pour les contrôles : on ne corrèle que les nœuds qui ont au moins une
  # arête tiers -> tiers, sinon toutes les mesures de graphe valent 0.
  linked = df[(df.in_deg + df.out_deg) > 0]

  spearman = {m: spearman_ci(linked[m].values, linked.n_sites.values,
                             cc["n_bootstrap"], cfg["seed"], cc["ci_level"])
              for m in MEASURES}

  gaps = rank_gaps(linked, top=a.top, min_sites=cc["rank_gap_min_sites"])
  top15 = linked.nlargest(a.top, "pagerank_weighted_site")[
    ["domain", "pagerank_weighted_site", "authority", "hub", "betweenness", "n_sites", "label"]]

  tables = ensure_dir(results / "tables")
  out_csv = top15.copy()
  out_csv.to_csv(tables / "rq1_top15.csv", index=False, float_format="%.6g")
  (tables / "rq1_top15.tex").write_text(
    to_latex(out_csv.round({"pagerank_weighted_site": 4, "authority": 4, "hub": 4, "betweenness": 0}),
             "Top 15 third-party domains by site-anchored PageRank.", "tab:rq1_top15"),
    encoding="utf-8")

  out = {
    "n_nodes": int(len(df)), "n_nodes_with_tp_edge": int(len(linked)),
    "runtime_s": {"proximity_prestige": round(t_prox, 1), "betweenness": round(t_btw, 1)},
    "measure_labels": MEASURE_LABELS,
    "method_notes": {
      "pagerank_course": "graphe binaire A > 0, d = 0,85, téléportation 1/N, "
                         "noeud pendant redistribué sur 1/N : formule de L03-1",
      "pagerank_weighted": "mêmes réglages, A[u,v] = nombre de sites (adaptation)",
      "pagerank_weighted_site": "pondéré + téléportation proportionnelle à fp_loads",
      "betweenness": "ORIENTÉE, sur G_inc non pondéré, comptage BRUT des paires "
                     "(normalized=False) : pas de division par (n-1)(n-2)",
      "proximity_prestige": "(|I_i| / (n-1)) / distance moyenne de I_i à i, I_i = "
                            "noeuds qui atteignent i",
      "degree_prestige": "indegre(i) / (n - 1)",
      "hits": "a = A^T h, h = A a, normalisation L2 par iteration, arret en norme L1 ; "
              "appliqué au graphe entier, SANS root set ni base set",
    },
    "spearman_vs_prevalence": spearman,
    "rank_gap_min_sites": cc["rank_gap_min_sites"],
    "top_rank_gains_pagerank_vs_prevalence": gaps[
      ["domain", "rank_a", "rank_b", "rank_gain", "rank_ratio", "n_sites", "pagerank_weighted_site", "label"]
    ].rename(columns={"rank_a": "rank_pagerank_weighted_site", "rank_b": "rank_prevalence"}
             ).to_dict("records"),
    "top15_by_pagerank_weighted_site": top15.to_dict("records"),
    "tables": ["results/tables/rq1_top15.csv", "results/tables/rq1_top15.tex"],
  }
  write_result(results / "rq1_course.json", out, cfg)

  print(f"proximity {t_prox:.1f}s · betweenness {t_btw:.1f}s · {len(linked)} nœuds reliés")
  for m, s in spearman.items():
    print(f"  {m:20s} ρ={s['rho']:+.4f}  IC95=[{s['ci_low']:+.4f}, {s['ci_high']:+.4f}]")
  print("\nplus gros gains de rang (PageRank ancré vs prévalence) :")
  print(gaps[["domain", "rank_b", "rank_a", "rank_ratio", "n_sites", "label"]]
        .head(10).to_string(index=False))


if __name__ == "__main__":
  main()
