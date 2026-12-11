"""Découverte : quels domaines inconnus des deux listes ressemblent à des traceurs ?

Le meilleur modèle de RQ2 est entraîné sur les 606 domaines étiquetés, puis
appliqué aux domaines `unknown` vus sur au moins 2 sites. Le seuil de 2 sites
écarte la longue traîne : un domaine vu une seule fois n'intéresse personne, et
59 % des domaines sont dans ce cas.

Le CSV produit est destiné à une annotation MANUELLE à deux : les colonnes
label_A et label_B restent vides, elles seront remplies à la main, puis
tm.discover.evaluate calcule le kappa de Cohen et la précision du classement.

Sorties : results/discovery_top30.csv, results/discovery.json

Usage : python -m tm.discover.top_unknown [--config config.yaml] [--top 30]
"""
import argparse

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.preprocessing import StandardScaler

from tm.config import ensure_dir, load_config
from tm.features import gcn as gcn_mod
from tm.features.build import feature_columns
from tm.graph.io import load_graph
from tm.io import write_result


def context_columns(requests, domains, max_parents=3):
  """Une URL d'exemple et les parents les plus fréquents, pour l'annotation.

  Sans ces deux colonnes, l'annotateur n'a qu'un nom de domaine et ne peut pas
  trancher : c'est l'URL (/collect ?uid=...) et l'identité du parent qui
  permettent de dire si c'est de la mesure d'audience ou un CDN.
  """
  sel = requests[requests.domain.isin(domains)]
  ex = (sel.sort_values("url", key=lambda s: s.str.len(), ascending=False)
        .groupby("domain").url.first())
  par = (sel[sel.parent_domain.notna() & (sel.parent_domain != "__FP__")]
         .groupby(["domain", "parent_domain"]).size().reset_index(name="n")
         .sort_values("n", ascending=False).groupby("domain")
         .parent_domain.apply(lambda s: "; ".join(s.head(max_parents))))
  return ex, par


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  ap.add_argument("--top", type=int, default=30)
  ap.add_argument("--min-sites", type=int, default=2)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  results = ensure_dir(a.results or cfg["paths"]["results"])
  rc = cfg["rq2"]

  feats = pq.read_table(interim / "features.parquet").to_pandas()
  lab = pq.read_table(interim / "labels.parquet",
                      columns=["domain", "label", "n_sites"]).to_pandas()
  df = feats.merge(lab[["domain", "label"]], on="domain", how="left")
  cols = feature_columns(feats)
  X = StandardScaler().fit_transform(df[cols].to_numpy(dtype=np.float64))

  train_mask = df.label.isin(["tracking", "non_tracking"]).to_numpy()
  y = np.zeros(len(df))
  y[train_mask] = (df.label[train_mask] == "tracking").to_numpy().astype(float)
  cand_mask = ((df.label == "unknown") & (df.n_sites >= a.min_sites)).to_numpy()

  A_inc, _ = load_graph(interim, "g_inc")
  A_co, _ = load_graph(interim, "g_co")
  A_hat = gcn_mod.normalize_adjacency(gcn_mod.combined_graph(A_inc, A_co))
  model = "gcn"
  if gcn_mod.available() and not rc["gcn"]["force_linear_fallback"]:
    prob = gcn_mod.fit_predict(A_hat, X, y, np.where(train_mask)[0],
                               np.where(cand_mask)[0], hidden=rc["gcn"]["hidden"],
                               epochs=rc["gcn"]["epochs"], lr=rc["gcn"]["lr"],
                               seed=cfg["seed"])
  else:                                            # repli documenté de RQ2
    from sklearn.linear_model import LogisticRegression
    model = "gcn_linear_fallback"
    H = gcn_mod.propagate(A_hat, X, times=2)
    m = LogisticRegression(max_iter=2000, class_weight="balanced", random_state=cfg["seed"])
    m.fit(H[train_mask], y[train_mask])
    prob = m.predict_proba(H[cand_mask])[:, 1]

  cand = df[cand_mask].copy()
  cand["p_tracker"] = prob
  cand = cand.sort_values("p_tracker", ascending=False).head(a.top)

  req = pq.read_table(interim / "requests.parquet",
                      columns=["domain", "url", "parent_domain"]).to_pandas()
  ex, par = context_columns(req, set(cand.domain))
  out = pd.DataFrame({
    "domain": cand.domain.values,
    "n_sites": cand.n_sites.astype(int).values,
    "p_tracker": cand.p_tracker.round(4).values,
    "example_url": [str(ex.get(d, ""))[:300] for d in cand.domain],
    "top_parents": [par.get(d, "") for d in cand.domain],
    "label_A": "", "label_B": "",
  })
  path = results / "discovery_top30.csv"
  out.to_csv(path, index=False)

  write_result(results / "discovery.json", {
    "model": model, "min_sites": a.min_sites, "top": a.top,
    "n_candidates": int(cand_mask.sum()),
    "n_unknown_total": int((df.label == "unknown").sum()),
    "p_tracker_min": round(float(out.p_tracker.min()), 4),
    "p_tracker_max": round(float(out.p_tracker.max()), 4),
    "csv": "results/discovery_top30.csv",
    "annotation": "label_A et label_B à remplir À LA MAIN (1 = traceur, 0 = non), "
                  "puis python -m tm.discover.evaluate",
  }, cfg)
  print(f"{int(cand_mask.sum())} candidats inconnus vus sur >= {a.min_sites} sites "
        f"({model}) -> top {a.top} dans {path}")
  print(out[["domain", "n_sites", "p_tracker"]].head(12).to_string(index=False))


if __name__ == "__main__":
  main()
