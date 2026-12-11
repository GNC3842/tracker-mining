"""RQ2 : classer un domaine tiers en traceur / non-traceur (L03-2, L03-3, L02 §4).

Données : seules les étiquettes tracking (1) et non_tracking (0) servent.
ambiguous, uncategorized et unknown ne sont NI des positifs NI des négatifs :
les compter comme négatifs reviendrait à supposer qu'absent des listes = pas un
traceur, ce que le projet cherche justement à réfuter.

Validation croisée à 5 plis GROUPÉE PAR PROPRIÉTAIRE : les domaines d'une même
entreprise (google.com, gstatic.com, doubleclick.net) se ressemblent beaucoup ;
s'ils sont à la fois en entraînement et en test, le score mesure la mémorisation
de l'entreprise, pas la capacité à reconnaître un traceur inconnu. Un domaine
sans propriétaire forme son propre groupe.

Trois modèles, plus deux baselines obligatoires :
  1. logistic_regression : les 46 features de src/tm/features/
  2. node2vec_sgns       : marches alpha_pq + skip-gram negative sampling
     node2vec_svd_ppmi   : mêmes marches, SVD de la PPMI (variante)
  3. gcn                 : 2 couches sur G_inc symétrisé ∪ G_co
  baseline_all_positive  : tout est un traceur (F1 = 0,815 à 68,8 % de positifs)
  baseline_random        : précision moyenne = prévalence = 0,688

Sorties : results/rq2_classification.json, results/tables/rq2_metrics.csv et .tex

Usage : python -m tm.eval.classify [--config config.yaml]
"""
import argparse
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, f1_score, matthews_corrcoef,
                             precision_recall_curve, precision_score, recall_score)
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from tm.config import ensure_dir, load_config
from tm.eval.rq1_course import to_latex
from tm.features import gcn as gcn_mod
from tm.features.build import feature_columns
from tm.features.node2vec import embed_variants
from tm.graph.io import load_graph
from tm.io import write_result

RECALL_LEVELS = np.linspace(0, 1, 11)


def interpolated_precision(y_true, scores, levels=RECALL_LEVELS):
  """Précision interpolée à 11 points (L02 §4).

  p_interp(r) = max des précisions obtenues à un rappel >= r. L'interpolation
  supprime les dents de scie de la courbe brute : sans elle, la courbe descend
  et remonte au gré des quelques documents suivants.
  """
  prec, rec, _ = precision_recall_curve(y_true, scores)
  return [float(max(prec[rec >= r], default=0.0)) for r in levels]


def fold_metrics(y_true, prob, threshold=0.5):
  """Les métriques du cours, plus le MCC."""
  pred = (prob >= threshold).astype(int)
  return {
    "precision": precision_score(y_true, pred, zero_division=0),
    "recall": recall_score(y_true, pred, zero_division=0),
    "f1": f1_score(y_true, pred, zero_division=0),
    "average_precision": average_precision_score(y_true, prob),
    "mcc": matthews_corrcoef(y_true, pred) if len(set(pred)) > 1 else 0.0,
  }


def aggregate(folds):
  """Moyenne ± écart-type sur les plis, pour chaque métrique."""
  keys = folds[0]
  return {k: {"mean": round(float(np.mean([f[k] for f in folds])), 4),
              "std": round(float(np.std([f[k] for f in folds])), 4)} for k in keys}


def run_cv(name, predict, X_all, y, groups, idx, n_splits, seed):
  """Déroule la validation croisée et renvoie métriques + courbe P-R globale.

  `predict(train_idx, test_idx)` renvoie les probabilités sur test_idx, exprimées
  dans l'espace des indices GLOBAUX (ceux de X_all), pour que le GCN puisse voir
  tout le graphe tout en n'apprenant que sur train.
  """
  folds, oof = [], np.zeros(len(idx))
  gkf = GroupKFold(n_splits=n_splits)
  t0 = time.perf_counter()
  for tr, te in gkf.split(idx, y, groups):
    prob = predict(idx[tr], idx[te])
    oof[te] = prob
    folds.append(fold_metrics(y[te], prob))
  return {
    "model": name, "n_splits": n_splits,
    "metrics": aggregate(folds),
    "per_fold_f1": [round(f["f1"], 4) for f in folds],
    "pr_curve_11pt": {"recall": RECALL_LEVELS.round(1).tolist(),
                      "precision": [round(p, 4) for p in interpolated_precision(y, oof)]},
    "runtime_s": round(time.perf_counter() - t0, 1),
  }


def baselines(y):
  """Les deux baselines imposées, calculées exactement."""
  prevalence = float(y.mean())
  all_pos = fold_metrics(y, np.ones(len(y)))
  return {
    "baseline_all_positive": {
      "model": "baseline_all_positive",
      "metrics": {k: {"mean": round(float(v), 4), "std": 0.0} for k, v in all_pos.items()},
      "note": "tout classé traceur : rappel 1, précision = prévalence",
      "pr_curve_11pt": {"recall": RECALL_LEVELS.round(1).tolist(),
                        "precision": [round(prevalence, 4)] * len(RECALL_LEVELS)},
    },
    "baseline_random": {
      "model": "baseline_random",
      "metrics": {"precision": {"mean": round(prevalence, 4), "std": 0.0},
                  "recall": {"mean": 0.5, "std": 0.0},
                  "f1": {"mean": round(2 * prevalence * 0.5 / (prevalence + 0.5), 4), "std": 0.0},
                  "average_precision": {"mean": round(prevalence, 4), "std": 0.0},
                  "mcc": {"mean": 0.0, "std": 0.0}},
      "note": "score aléatoire : la précision moyenne vaut la prévalence",
      "pr_curve_11pt": {"recall": RECALL_LEVELS.round(1).tolist(),
                        "precision": [round(prevalence, 4)] * len(RECALL_LEVELS)},
    },
  }


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  ap.add_argument("--results", default=None)
  ap.add_argument("--skip", nargs="*", default=[], help="modèles à sauter")
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])
  results = ensure_dir(a.results or cfg["paths"]["results"])
  rc = cfg["rq2"]
  seed = cfg["seed"]

  feats = pq.read_table(interim / "features.parquet").to_pandas()
  lab = pq.read_table(interim / "labels.parquet",
                      columns=["domain", "label", "owner"]).to_pandas()
  df = feats.merge(lab, on="domain", how="left")
  cols = feature_columns(feats)
  X_all = StandardScaler().fit_transform(df[cols].to_numpy(dtype=np.float64))

  train = df[df.label.isin(["tracking", "non_tracking"])]
  idx = train.index.to_numpy()
  y = (train.label == "tracking").to_numpy().astype(int)
  # Un domaine sans propriétaire est son propre groupe : il ne doit pas se
  # retrouver dans le même groupe que tous les autres sans propriétaire.
  groups = np.array([o if isinstance(o, str) and o else f"__self__{d}"
                     for o, d in zip(train.owner, train.domain)])

  models, notes = {}, []
  if "logistic_regression" not in a.skip:
    def predict_lr(tr, te):
      m = make_pipeline(StandardScaler(),
                        LogisticRegression(max_iter=2000, class_weight="balanced",
                                           random_state=seed))
      m.fit(X_all[tr], df.label.iloc[tr].eq("tracking").to_numpy().astype(int))
      return m.predict_proba(X_all[te])[:, 1]
    models["logistic_regression"] = run_cv("logistic_regression", predict_lr, X_all, y,
                                           groups, idx, rc["n_splits"], seed)

  if "node2vec" not in a.skip:
    import scipy.sparse as sp
    # B est sites x domaines : load_graph() attend une matrice carrée, on la
    # charge donc directement.
    Bm = sp.load_npz(interim / "b_site_domain.npz").tocsr()
    sites = pq.read_table(interim / "sites_index.parquet").column("origin").to_pylist()
    doms = list(df.domain)
    n_s = Bm.shape[0]
    big = sp.bmat([[None, Bm], [Bm.T, None]], format="csr").astype(np.float64)
    graph_doms = pq.read_table(interim / "nodes.parquet",
                               columns=["domain"]).column("domain").to_pylist()
    nodes = [f"site::{s}" for s in sites] + graph_doms
    nc = rc["node2vec"]
    t0 = time.perf_counter()
    # Les marches sont générées UNE fois et partagées par les deux variantes :
    # c'est la seule comparaison honnête, et elles coûtent une dizaine de minutes.
    embs, walks = embed_variants(
      big, nodes, dim=nc["dim"], n_walks=nc["n_walks"], length=nc["walk_length"],
      p=nc["p"], q=nc["q"], window=nc["window"], seed=seed,
      methods=("sgns", "svd_ppmi"), negatives=nc["negatives"], epochs=nc["epochs"],
      batch=nc["batch"], lr=nc["lr"], max_pairs=nc["max_pairs"])
    notes.append(f"node2vec : {len(walks)} marches alpha_pq en "
                 f"{time.perf_counter() - t0:.0f}s, partagées par les deux variantes")
    notes.append("node2vec_sgns : skip-gram + negative sampling (PyTorch), méthode du cours")
    notes.append("node2vec_svd_ppmi : SVD de la co-occurrence PPMI, variante "
                 "(Levy & Goldberg 2014) ; gensim ne compile pas contre numpy 2")
    pos = {d: i for i, d in enumerate(graph_doms)}

    for variant, emb in embs.items():
      dom_emb = emb[n_s:]
      E = np.vstack([dom_emb[pos[d]] if d in pos else np.zeros(emb.shape[1]) for d in doms])

      def make_predict(E=E):
        def predict(tr, te):
          m = make_pipeline(StandardScaler(),
                            LogisticRegression(max_iter=2000, class_weight="balanced",
                                               random_state=seed))
          m.fit(E[tr], df.label.iloc[tr].eq("tracking").to_numpy().astype(int))
          return m.predict_proba(E[te])[:, 1]
        return predict

      name = f"node2vec_{variant}"
      models[name] = run_cv(name, make_predict(), E, y, groups, idx, rc["n_splits"], seed)

  if "gcn" not in a.skip:
    A_inc, _ = load_graph(interim, "g_inc")
    A_co, _ = load_graph(interim, "g_co")
    A_hat = gcn_mod.normalize_adjacency(gcn_mod.combined_graph(A_inc, A_co))
    use_torch = gcn_mod.available() and not rc["gcn"]["force_linear_fallback"]
    if use_torch:
      def predict_gcn(tr, te):
        yy = df.label.iloc[tr].eq("tracking").to_numpy().astype(int)
        return gcn_mod.fit_predict(A_hat, X_all, _full_y(df, tr, yy), tr, te,
                                   hidden=rc["gcn"]["hidden"], epochs=rc["gcn"]["epochs"],
                                   lr=rc["gcn"]["lr"], seed=seed)
      models["gcn"] = run_cv("gcn", predict_gcn, X_all, y, groups, idx, rc["n_splits"], seed)
      notes.append("gcn : PyTorch CPU, 2 couches")
    else:
      H = gcn_mod.propagate(A_hat, X_all, times=2)

      def predict_lin(tr, te):
        m = make_pipeline(StandardScaler(),
                          LogisticRegression(max_iter=2000, class_weight="balanced",
                                             random_state=seed))
        m.fit(H[tr], df.label.iloc[tr].eq("tracking").to_numpy().astype(int))
        return m.predict_proba(H[te])[:, 1]
      models["gcn_linear_fallback"] = run_cv("gcn_linear_fallback", predict_lin, H, y,
                                             groups, idx, rc["n_splits"], seed)
      notes.append("REPLI : GCN linéaire (Â²X puis régression logistique), PyTorch absent")

  out = {
    "n_examples": int(len(y)), "n_positive": int(y.sum()), "n_negative": int((1 - y).sum()),
    "prevalence": round(float(y.mean()), 4), "n_groups": int(len(set(groups))),
    "n_features": len(cols), "feature_names": cols,
    "models": {**models, **baselines(y)},
    "notes": notes,
  }

  rows = []
  for name, m in out["models"].items():
    r = {"model": name}
    for k, v in m["metrics"].items():
      r[k] = f"{v['mean']:.3f} ± {v['std']:.3f}" if v["std"] else f"{v['mean']:.3f}"
    rows.append(r)
  table = pd.DataFrame(rows)
  tables = ensure_dir(results / "tables")
  table.to_csv(tables / "rq2_metrics.csv", index=False)
  (tables / "rq2_metrics.tex").write_text(
    to_latex(table, "RQ2: tracker classification, 5-fold CV grouped by owner.",
             "tab:rq2_metrics"), encoding="utf-8")
  out["tables"] = ["results/tables/rq2_metrics.csv", "results/tables/rq2_metrics.tex"]
  write_result(results / "rq2_classification.json", out, cfg)

  print(f"{len(y)} exemples ({y.sum()} traceurs, {(1 - y).sum()} non), "
        f"{out['n_groups']} groupes, {len(cols)} features")
  print(table.to_string(index=False))
  for n in notes:
    print(" ·", n)


def _full_y(df, tr, yy):
  """Vecteur y de la taille du graphe entier, rempli seulement sur tr.

  Le GCN propage sur tous les nœuds mais ne calcule sa perte que sur tr :
  les valeurs hors tr ne sont jamais lues."""
  full = np.zeros(len(df))
  full[tr] = yy
  return full


if __name__ == "__main__":
  main()
