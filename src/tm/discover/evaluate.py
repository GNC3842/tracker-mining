"""Évalue le classement de découverte, UNE FOIS le CSV annoté à la main.

Entrée : results/discovery_top30.csv avec label_A et label_B remplis
(1 = traceur, 0 = non). Tant qu'ils sont vides, le script s'arrête et le dit.

Trois mesures, toutes de L02 §4 :
- kappa de Cohen entre les deux annotateurs : sans accord, la suite ne vaut rien ;
- p(i) = précision aux i premiers rangs, pour chaque i ;
- précision moyenne = moyenne des p(i) aux rangs où le domaine est un traceur.

Les désaccords sont ÉCARTÉS du calcul de précision (et comptés), plutôt que
tranchés arbitrairement : un désaccord signifie que le cas est ambigu.

Sorties : results/discovery_eval.json, results/figures/fig_discovery_precision.*

Usage : python -m tm.discover.evaluate [--config config.yaml]
"""
import argparse

import numpy as np
import pandas as pd

from tm.config import ensure_dir, load_config
from tm.feasibility.kappa import cohen_kappa
from tm.io import write_result


def precision_at_k(relevant):
  """p(i) pour i = 1..n, où relevant[i] vaut 1 si le i-e est un traceur."""
  r = np.asarray(relevant, dtype=float)
  return (np.cumsum(r) / np.arange(1, len(r) + 1)).round(4).tolist()


def average_precision(relevant):
  """Moyenne des p(i) aux rangs pertinents (0 si aucun)."""
  r = np.asarray(relevant, dtype=float)
  if r.sum() == 0:
    return 0.0
  p = np.cumsum(r) / np.arange(1, len(r) + 1)
  return float((p * r).sum() / r.sum())


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--csv", default=None)
  ap.add_argument("--results", default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  results = ensure_dir(a.results or cfg["paths"]["results"])
  path = a.csv or (results / "discovery_top30.csv")

  df = pd.read_csv(path)
  for col in ("label_A", "label_B"):
    if df[col].isna().all() or (df[col].astype(str).str.strip() == "").all():
      raise SystemExit(
        f"{col} est vide dans {path}.\n"
        "Annotez les 30 domaines à deux (1 = traceur, 0 = non), puis relancez.")

  ok = df.label_A.notna() & df.label_B.notna()
  d = df[ok].copy()
  d["label_A"] = d.label_A.astype(int)
  d["label_B"] = d.label_B.astype(int)
  kappa, agreement = cohen_kappa(list(d.label_A), list(d.label_B))

  agreed = d[d.label_A == d.label_B]
  rel = agreed.label_A.tolist()
  p_at = precision_at_k(rel)
  out = {
    "n_annotated": int(len(d)), "n_agreed": int(len(agreed)),
    "n_disagreed": int(len(d) - len(agreed)),
    "cohen_kappa": round(float(kappa), 4), "raw_agreement": round(float(agreement), 4),
    "n_trackers_found": int(sum(rel)),
    "precision_at_k": p_at,
    "precision_at_10": p_at[9] if len(p_at) >= 10 else None,
    "precision_at_30": p_at[-1] if p_at else None,
    "average_precision": round(average_precision(rel), 4),
    "note": "désaccords écartés du calcul de précision, comptés dans n_disagreed",
  }
  write_result(results / "discovery_eval.json", out, cfg)

  import matplotlib
  matplotlib.use("Agg")
  import matplotlib.pyplot as plt
  fig, ax = plt.subplots(figsize=(6, 4))
  k = np.arange(1, len(p_at) + 1)
  ax.plot(k, p_at, marker="o", ms=4, color="#2d5d8f")
  ax.axhline(float(np.mean(rel)) if rel else 0, color="#8a8a8a", ls="--", lw=1,
             label=f"overall rate among agreed ({np.mean(rel) if rel else 0:.2f})")
  ax.set_ylim(0, 1.05)
  ax.set_xlabel("Rank k (ordered by predicted p_tracker)")
  ax.set_ylabel("Precision at k")
  ax.set_title(f"Discovery: manual validation of the top {len(df)} unknown domains\n"
               f"Cohen's κ = {kappa:.3f}, average precision = {out['average_precision']:.3f}")
  ax.legend(fontsize=8, frameon=False)
  ax.grid(alpha=0.2, lw=0.4)
  ax.spines[["top", "right"]].set_visible(False)
  figdir = ensure_dir(results / "figures")
  fig.savefig(figdir / "fig_discovery_precision.png", dpi=200, bbox_inches="tight")
  fig.savefig(figdir / "fig_discovery_precision.pdf", bbox_inches="tight")
  plt.close(fig)

  print(f"kappa = {kappa:.4f} (accord brut {agreement:.1%}), "
        f"{out['n_disagreed']} désaccords écartés")
  print(f"p@10 = {out['precision_at_10']}  p@30 = {out['precision_at_30']}  "
        f"précision moyenne = {out['average_precision']}")


if __name__ == "__main__":
  main()
