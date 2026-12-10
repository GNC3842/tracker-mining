"""Analyses de contrôle, valeurs attendues calculées à la main."""
import numpy as np
import pandas as pd
import pytest

from tm.eval.controls import (collectors_by_label, focus_domain, implicit_share, spearman_ci,
                              unknown_coverage)

# 4 domaines : a vu sur 10 sites, b sur 5, c sur 2, d sur 1.
LABELS = [
  {"domain": "a.com", "label": "tracking", "owner": "A", "n_sites": 10},
  {"domain": "b.com", "label": "unknown", "owner": "", "n_sites": 5},
  {"domain": "c.com", "label": "unknown", "owner": "", "n_sites": 2},
  {"domain": "d.com", "label": "non_tracking", "owner": "B", "n_sites": 1},
]


def test_unknown_coverage():
  out = unknown_coverage(LABELS, [1, 2, 5])
  # >= 1 site : 4 domaines, 2 inconnus -> 0,5
  assert out["n_sites_ge_1"] == {"n_domains": 4, "n_unknown": 2, "share_unknown": 0.5}
  # >= 2 sites : a, b, c -> 2 inconnus sur 3 = 0,6667
  assert out["n_sites_ge_2"] == {"n_domains": 3, "n_unknown": 2, "share_unknown": 0.6667}
  # >= 5 sites : a, b -> 1 inconnu sur 2 = 0,5
  assert out["n_sites_ge_5"] == {"n_domains": 2, "n_unknown": 1, "share_unknown": 0.5}
  # Pondéré : 18 paires au total, 5 + 2 = 7 inconnues -> 7/18 = 0,3889
  assert out["weighted_by_site_domain_pairs"] == {"n_pairs": 18, "n_pairs_unknown": 7,
                                                  "share_unknown": 0.3889}


def test_spearman_ci_sur_une_relation_parfaite():
  x = list(range(10))
  out = spearman_ci(x, x, n_boot=200, seed=42)
  # Deux séries identiques : ρ = 1 exactement, donc l'IC est [1, 1].
  assert out["rho"] == 1.0
  assert out["ci_low"] == 1.0 and out["ci_high"] == 1.0
  assert out["n"] == 10


def test_spearman_ci_decroissante_et_reproductible():
  x = list(range(10))
  y = list(range(10))[::-1]
  a = spearman_ci(x, y, n_boot=200, seed=42)
  b = spearman_ci(x, y, n_boot=200, seed=42)
  assert a["rho"] == -1.0
  assert a == b                       # même graine, même IC


def test_spearman_ci_serie_constante():
  assert spearman_ci([1, 1, 1, 1], [1, 2, 3, 4], n_boot=50, seed=42) is None
  assert spearman_ci([1, 2], [1, 2], n_boot=50, seed=42) is None   # moins de 3 points


def test_implicit_share():
  nodes = pd.DataFrame({"domain": list("abcd"), "n_sites": [10, 5, 2, 1],
                        "implicit_share": [1.0, 0.5, 0.0, 0.0]})
  out = implicit_share(nodes, [1, 2])
  # >= 1 : (1 + 0,5 + 0 + 0) / 4 = 0,375 ; >= 2 : (1 + 0,5 + 0) / 3 = 0,5
  assert out["n_sites_ge_1"]["mean_implicit_share"] == 0.375
  assert out["n_sites_ge_2"]["mean_implicit_share"] == 0.5
  assert out["n_sites_ge_2"]["median_implicit_share"] == 0.5


def test_collectors_by_label():
  ranks = pd.DataFrame({"domain": list("abcd"), "in_deg": [3, 1, 0, 2], "out_deg": [0, 0, 0, 5]})
  labels = {"domain": ["a", "b"], "label": ["tracking", "unknown"]}
  out = collectors_by_label(ranks, labels)
  # a et b sont des collecteurs purs ; c n'a aucune arête, d en a une sortante.
  assert out["n_collectors"] == 2
  assert out["by_label"]["tracking"] == {"n": 1, "share": 0.5}
  assert out["by_label"]["unknown"] == {"n": 1, "share": 0.5}
  assert out["share_of_all_nodes"] == 0.5          # 2 collecteurs sur 4 nœuds


def test_focus_domain_compte_les_sites_par_parent_tiers():
  nodes = pd.DataFrame({"domain": ["x.com"], "n_sites": [3], "fp_loads": [1],
                        "implicit_share": [0.6667]})
  # x.com est vu sur 3 sites : s1 et s2 via p.com, s3 chargé par le site lui-même.
  # La requête x.com -> x.com est une boucle, écartée comme dans le graphe.
  requests = pd.DataFrame({
    "origin": ["s1", "s2", "s2", "s3", "s1"],
    "domain": ["x.com"] * 5,
    "parent_domain": ["p.com", "p.com", "q.com", "__FP__", "x.com"],
  })
  out = focus_domain(requests, nodes, "x.com")
  assert out["n_sites_with_incoming_tp_edge"] == 2        # s1 et s2
  assert out["n_distinct_parents"] == 2                   # p.com et q.com
  assert out["top_parents_by_distinct_sites"][0] == {"parent": "p.com", "n_sites": 2}
  assert out["implicit_share"] == 0.6667


def test_focus_domain_absent():
  nodes = pd.DataFrame({"domain": ["x.com"], "n_sites": [3], "fp_loads": [1],
                        "implicit_share": [0.5]})
  out = focus_domain(pd.DataFrame({"origin": [], "domain": [], "parent_domain": []}),
                     nodes, "absent.com")
  assert out == {"domain": "absent.com", "present": False}
