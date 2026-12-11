"""Figures du rapport et des slides. Un fichier PNG (200 dpi) + PDF par figure.

Les figures vivent sous src/tm/eval/ parce que plusieurs d'entre elles colorent
ou mesurent des étiquettes : seuls eval/ et discover/ ont le droit de lire les
labels (tests/test_leakage.py).

Titres et axes en anglais : les figures partent telles quelles dans le rapport.

Usage :
  python -m tm.eval.figures --config config.yaml            # toutes
  python -m tm.eval.figures --only fig_depth_hist           # une seule
"""
import argparse
import json

import matplotlib
import numpy as np
import pyarrow.parquet as pq

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402  (après le choix du backend)

from tm.config import ensure_dir, load_config, repo_path  # noqa: E402

# Palette stable : la même couleur désigne la même chose d'une figure à l'autre.
C_OK = "#2a7f62"
C_FAIL = "#b23a48"
C_WARN = "#d99d2a"
C_MAIN = "#2d5d8f"
C_ALT = "#7a5195"
C_GREY = "#8a8a8a"
LABEL_COLORS = {"tracking": C_FAIL, "non_tracking": C_OK, "uncategorized": C_WARN,
                "unknown": C_GREY, "ambiguous": C_ALT}



def _ranks_with_labels(interim):
  """ranks.parquet enrichi de l'étiquette, utilisé par plusieurs figures."""
  r = pq.read_table(interim / "ranks.parquet").to_pandas()
  lab = pq.read_table(interim / "labels.parquet",
                      columns=["domain", "label", "owner"]).to_pandas()
  out = r.merge(lab, on="domain", how="left")
  out["label"] = out["label"].fillna("unknown")
  return out


def save(fig, name, outdir):
  """PNG 200 dpi + PDF, même nom de base."""
  outdir.mkdir(parents=True, exist_ok=True)
  fig.savefig(outdir / f"{name}.png", dpi=200, bbox_inches="tight")
  fig.savefig(outdir / f"{name}.pdf", bbox_inches="tight")
  plt.close(fig)
  return name


def fig_crawl_status(ctx):
  """Statuts finaux du crawl, avec les erreurs réseau éclatées par famille."""
  sites = ctx["sites"]
  fam = ctx["errors"]["full"]["by_family"]
  top = ["dns", "connexion_coupee", "reseau_inaccessible", "delai_reseau"]
  fam_en = {"dns": "error: DNS not resolved", "connexion_coupee": "error: connection closed",
            "reseau_inaccessible": "error: network unreachable",
            "delai_reseau": "error: network timeout"}
  other = sum(v["n"] for k, v in fam.items() if k not in top)

  rows = [("ok", int((sites.status == "ok").sum()), C_OK),
          ("http_error", int((sites.status == "http_error").sum()), C_WARN),
          ("timeout (page load)", int((sites.status == "timeout").sum()), C_WARN)]
  rows += [(fam_en[k], fam[k]["n"], C_FAIL) for k in top if k in fam]
  rows += [("error: other", other, C_FAIL),
           ("anti-bot page (overlaps rows above)", int(sites.challenge.sum()), C_ALT)]

  labels = [r[0] for r in rows]
  vals = [r[1] for r in rows]
  fig, ax = plt.subplots(figsize=(7.5, 4.2))
  y = np.arange(len(rows))
  ax.barh(y, vals, color=[r[2] for r in rows])
  ax.set_yticks(y, labels, fontsize=9)
  ax.invert_yaxis()
  n = len(sites)
  for i, v in enumerate(vals):
    ax.text(v + n * 0.008, i, f"{v}  ({v / n:.1%})", va="center", fontsize=8)
  ax.set_xlim(0, max(vals) * 1.22)
  ax.set_xlabel(f"Sites (out of {n} crawled)")
  ax.set_title("Crawl outcome per site, Vietnamese CrUX top list")
  ax.spines[["top", "right"]].set_visible(False)
  return save(fig, "fig_crawl_status", ctx["outdir"])


def fig_depth_hist(ctx):
  """Profondeur minimale à laquelle chaque paire site-domaine est atteinte."""
  d = ctx["site_domain"].min_depth.dropna().astype(int)
  bins = [("1\n(loaded by the site)", (d == 1).sum()),
          ("2", (d == 2).sum()), ("3", (d == 3).sum()),
          ("≥ 4\n(deep chains)", (d >= 4).sum())]
  fig, ax = plt.subplots(figsize=(6, 4))
  x = np.arange(len(bins))
  vals = [int(b[1]) for b in bins]
  total = sum(vals)
  ax.bar(x, vals, color=[C_OK, C_MAIN, C_ALT, C_FAIL], width=0.65)
  ax.set_xticks(x, [b[0] for b in bins], fontsize=9)
  for i, v in enumerate(vals):
    ax.text(i, v + total * 0.012, f"{v}\n{v / total:.1%}", ha="center", fontsize=8)
  ax.set_ylim(0, max(vals) * 1.2)
  ax.set_ylabel("Site–domain pairs")
  ax.set_xlabel("Third-party depth")
  ax.set_title(f"How deep third parties sit ({total} site–domain pairs)")
  ax.spines[["top", "right"]].set_visible(False)
  return save(fig, "fig_depth_hist", ctx["outdir"])


def fig_label_coverage(ctx):
  """Part de domaines absents de Tracker Radar ET d'EasyPrivacy, par périmètre.

  "unknown" signifie absent des DEUX listes : écrire "absent de Tracker Radar"
  serait inexact (src/tm/labels/rules.py).
  """
  cov = ctx["controls"]["a_unknown_coverage"]
  keys = ["n_sites_ge_1", "n_sites_ge_2", "n_sites_ge_5", "weighted_by_site_domain_pairs"]
  names = ["Domains\nseen on ≥ 1 site", "Domains\nseen on ≥ 2 sites",
           "Domains\nseen on ≥ 5 sites", "Weighted by\nsite–domain pairs"]
  vals = [cov[k]["share_unknown"] for k in keys]
  counts = [cov[k].get("n_domains") or cov[k]["n_pairs"] for k in keys]

  fig, ax = plt.subplots(figsize=(6.5, 4))
  x = np.arange(len(keys))
  ax.bar(x, vals, color=[C_FAIL, C_WARN, C_MAIN, C_OK], width=0.6)
  ax.set_xticks(x, names, fontsize=9)
  for i, (v, c) in enumerate(zip(vals, counts)):
    ax.text(i, v + 0.012, f"{v:.1%}\nn = {c}", ha="center", fontsize=8)
  ax.set_ylim(0, max(vals) * 1.3)
  ax.set_ylabel("Share absent from both lists")
  ax.set_title("Domains absent from both Tracker Radar and EasyPrivacy")
  ax.spines[["top", "right"]].set_visible(False)
  return save(fig, "fig_label_coverage", ctx["outdir"])


def fig_longtail(ctx):
  """Combien de domaines sont vus sur exactement k sites, en échelle log-log."""
  n_sites = ctx["labels"].n_sites.values
  k, counts = np.unique(n_sites, return_counts=True)
  fig, ax = plt.subplots(figsize=(6, 4.2))
  ax.scatter(k, counts, s=14, color=C_MAIN, alpha=0.75, edgecolors="none")
  ax.set_xscale("log")
  ax.set_yscale("log")
  ax.set_xlabel("Number of sites a domain appears on (k)")
  ax.set_ylabel("Number of domains")
  n_once = int((n_sites == 1).sum())
  ax.set_title("Long tail of third-party domains")
  ax.annotate(f"{n_once} domains on a single site\n({n_once / len(n_sites):.0%} of all domains)",
              xy=(1, n_once), xytext=(3, n_once * 0.35), fontsize=8,
              arrowprops=dict(arrowstyle="->", color=C_GREY, lw=0.8))
  top = ctx["labels"].nlargest(1, "n_sites").iloc[0]
  ax.annotate(f"{top.domain}\n{int(top.n_sites)} sites",
              xy=(top.n_sites, 1), xytext=(top.n_sites * 0.18, 3.2), fontsize=8,
              arrowprops=dict(arrowstyle="->", color=C_GREY, lw=0.8))
  ax.grid(alpha=0.25, which="both", lw=0.4)
  ax.spines[["top", "right"]].set_visible(False)
  return save(fig, "fig_longtail", ctx["outdir"])


# --- RQ1 -----------------------------------------------------------------
def _annotate(ax, df, names, xcol, ycol, fontsize=7.5):
  """Étiquette quelques domaines nommés, sans chevaucher les points."""
  import itertools
  offsets = itertools.cycle([(8, 6), (8, -10), (-10, 8), (-10, -12)])
  for name in names:
    row = df[df.domain == name]
    if row.empty:
      continue
    r = row.iloc[0]
    ax.annotate(name, xy=(r[xcol], r[ycol]), xytext=next(offsets),
                textcoords="offset points", fontsize=fontsize,
                arrowprops=dict(arrowstyle="-", color=C_GREY, lw=0.5))


def fig_pagerank_vs_prevalence(ctx):
  """PageRank ancré contre simple comptage de sites, en log-log."""
  df = ctx["ranks_full"]
  linked = df[(df.in_deg + df.out_deg) > 0]
  fig, ax = plt.subplots(figsize=(6.5, 5))
  for lab in ["unknown", "uncategorized", "non_tracking", "ambiguous", "tracking"]:
    sel = linked[linked.label == lab]
    ax.scatter(sel.n_sites, sel.pagerank_site, s=10, alpha=0.55,
               color=LABEL_COLORS[lab], label=lab, edgecolors="none")
  ax.set_xscale("log")
  ax.set_yscale("log")
  top10 = list(linked.nlargest(10, "pagerank_site").domain)
  _annotate(ax, linked, top10 + ["criteo.com"], "n_sites", "pagerank_site")
  ax.set_xlabel("Prevalence: number of sites (log)")
  ax.set_ylabel("Site-anchored PageRank (log)")
  rho = ctx["rq1"]["spearman_vs_prevalence"]["pagerank_site"]["rho"]
  ax.set_title(f"PageRank vs prevalence (Spearman ρ = {rho:.3f})")
  ax.legend(fontsize=7.5, frameon=False, loc="upper left")
  ax.grid(alpha=0.2, which="both", lw=0.4)
  ax.spines[["top", "right"]].set_visible(False)
  return save(fig, "fig_pagerank_vs_prevalence", ctx["outdir"])


def fig_rq1_spearman(ctx):
  """ρ de chaque mesure contre la prévalence, avec son IC bootstrap."""
  sp = ctx["rq1"]["spearman_vs_prevalence"]
  names = {"pagerank_site": "PageRank (site-anchored)", "pagerank_uniform": "PageRank (uniform)",
           "degree_prestige": "Degree prestige", "proximity_prestige": "Proximity prestige",
           "authority": "HITS authority", "hub": "HITS hub", "betweenness": "Betweenness"}
  items = sorted(((names[k], sp[k]) for k in names if sp.get(k)),
                 key=lambda t: t[1]["rho"])
  y = np.arange(len(items))
  rho = [v["rho"] for _, v in items]
  lo = [v["rho"] - v["ci_low"] for _, v in items]
  hi = [v["ci_high"] - v["rho"] for _, v in items]
  fig, ax = plt.subplots(figsize=(6.8, 4))
  ax.barh(y, rho, xerr=[lo, hi], color=C_MAIN, height=0.6,
          error_kw=dict(ecolor="#333", lw=1.1, capsize=3))
  ax.set_yticks(y, [n for n, _ in items], fontsize=9)
  for i, v in enumerate(rho):
    ax.text(v + 0.02, i, f"{v:.3f}", va="center", fontsize=8)
  ax.set_xlim(0, 1)
  ax.set_xlabel("Spearman ρ with prevalence (95% bootstrap CI)")
  n = ctx["rq1"]["n_nodes_with_tp_edge"]
  ax.set_title(f"Do graph measures say more than counting? (n = {n})")
  ax.spines[["top", "right"]].set_visible(False)
  return save(fig, "fig_rq1_spearman", ctx["outdir"])


def fig_hits_hub_authority(ctx):
  """Hub contre autorité : qui charge les autres, qui est chargé."""
  df = ctx["ranks_full"]
  linked = df[(df.in_deg + df.out_deg) > 0].copy()
  eps = 1e-12
  fig, ax = plt.subplots(figsize=(6.2, 5))
  ax.scatter(linked.hub + eps, linked.authority + eps, s=10, alpha=0.5,
             color=C_MAIN, edgecolors="none")
  ax.set_xscale("log")
  ax.set_yscale("log")
  _annotate(ax, linked.assign(hub=linked.hub + eps, authority=linked.authority + eps),
            ["googletagmanager.com", "doubleclick.net", "google.com"], "hub", "authority")
  ax.set_xlabel("Hub score (loads others, log)")
  ax.set_ylabel("Authority score (loaded by others, log)")
  ax.set_title("HITS: tag managers are hubs, ad exchanges are authorities")
  ax.grid(alpha=0.2, which="both", lw=0.4)
  ax.spines[["top", "right"]].set_visible(False)
  return save(fig, "fig_hits_hub_authority", ctx["outdir"])


def fig_inclusion_subgraph(ctx):
  """Sous-graphe d'inclusion des 30 meilleurs domaines par PageRank ancré.

  Disposition circulaire ordonnée par PageRank décroissant, étiquettes placées
  radialement : avec 30 nœuds très inégaux, un layout à ressorts tasse tout le
  monde au centre et les noms deviennent illisibles.
  """
  import networkx as nx

  from tm.graph.io import load_graph
  A, doms = load_graph(ctx["interim"], "g_inc")
  df = ctx["ranks_full"]
  top = df.nlargest(30, "pagerank_site").reset_index(drop=True)
  idx = {d: i for i, d in enumerate(doms)}
  keep = [idx[d] for d in top.domain if d in idx]
  sub = A[keep][:, keep]
  names = list(top.domain)
  G = nx.relabel_nodes(nx.from_scipy_sparse_array(sub, create_using=nx.DiGraph),
                       {i: names[i] for i in range(len(names))})

  n = len(names)
  ang = {d: 2 * np.pi * i / n + np.pi / 2 for i, d in enumerate(names)}
  pos = {d: (np.cos(a), np.sin(a)) for d, a in ang.items()}
  pr = dict(zip(top.domain, top.pagerank_site))
  lab = dict(zip(top.domain, top.label))

  fig, ax = plt.subplots(figsize=(8.5, 8.5))
  if G.number_of_edges():
    w = np.array([d.get("weight", 1.0) for _, _, d in G.edges(data=True)])
    nx.draw_networkx_edges(G, pos, ax=ax, alpha=0.35, edge_color=C_GREY,
                           width=0.3 + 2.0 * w / w.max(), arrowsize=6,
                           node_size=600, connectionstyle="arc3,rad=0.18")
  nx.draw_networkx_nodes(G, pos, ax=ax, nodelist=names,
                         node_size=[80 + 9000 * pr[d] for d in names],
                         node_color=[LABEL_COLORS.get(lab[d], C_GREY) for d in names],
                         alpha=0.92, linewidths=0)
  for d, a in ang.items():
    x, y = np.cos(a) * 1.13, np.sin(a) * 1.13
    ax.text(x, y, d, fontsize=7, ha="left" if -np.pi / 2 < a % (2 * np.pi) < np.pi / 2 else "right",
            va="center", rotation=np.degrees(a) + (180 if np.cos(a) < 0 else 0),
            rotation_mode="anchor")
  handles = [plt.Line2D([], [], marker="o", ls="", color=c, label=k, markersize=7)
             for k, c in LABEL_COLORS.items()]
  ax.legend(handles=handles, fontsize=8, frameon=False, loc="upper left",
            bbox_to_anchor=(-0.08, 1.02), title="label", title_fontsize=8.5)
  ax.set_title("Inclusion graph: top 30 domains by site-anchored PageRank\n"
               "node size ∝ PageRank, edge width ∝ number of sites, clockwise by rank",
               fontsize=11)
  ax.set_xlim(-1.6, 1.6)
  ax.set_ylim(-1.45, 1.75)          # marge haute : le titre ne doit pas croiser les étiquettes
  ax.axis("off")
  return save(fig, "fig_inclusion_subgraph", ctx["outdir"])


FIGURES = {f.__name__: f for f in [fig_crawl_status, fig_depth_hist, fig_label_coverage,
                                   fig_longtail, fig_pagerank_vs_prevalence, fig_rq1_spearman,
                                   fig_hits_hub_authority, fig_inclusion_subgraph]}


def load_context(cfg, interim, results, outdir):
  """Tout ce dont les figures ont besoin, chargé une seule fois."""
  def result(name):
    p = results / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

  return {
    "cfg": cfg, "interim": interim, "results": results, "outdir": outdir,
    "sites": pq.read_table(interim / "sites.parquet",
                           columns=["origin", "status", "challenge", "usable"]).to_pandas(),
    "site_domain": pq.read_table(interim / "site_domain.parquet",
                                 columns=["origin", "domain", "min_depth"]).to_pandas(),
    "labels": pq.read_table(interim / "labels.parquet").to_pandas(),
    "ranks_full": _ranks_with_labels(interim),
    "errors": result("crawl_errors.json"), "controls": result("controls.json"),
    "rq1": result("rq1_course.json"), "rq3": result("rq3_final.json"),
    "rq2": result("rq2_classification.json"),
  }


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  ap.add_argument("--only", nargs="*", default=None, help="noms de figures à (re)générer")
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  results = ensure_dir(a.results or cfg["paths"]["results"])
  outdir = results / "figures"

  ctx = load_context(cfg, interim, results, outdir)
  wanted = a.only or list(FIGURES)
  for name in wanted:
    if name not in FIGURES:
      raise SystemExit(f"figure inconnue : {name} (connues : {', '.join(FIGURES)})")
    print(f"{FIGURES[name](ctx)} -> {outdir}/{name}.png + .pdf")


if __name__ == "__main__":
  main()
