"""Écarts de rang et export LaTeX, sur un exemple calculé à la main."""
import pandas as pd

from tm.eval.rq1_course import rank_gaps, to_latex

# 4 domaines. Prévalence décroissante : a(100), b(50), c(10), d(2).
# PageRank décroissant : c, a, b, d.
DF = pd.DataFrame({
  "domain": ["a", "b", "c", "d"],
  "n_sites": [100, 50, 10, 2],
  "pagerank_weighted_site": [0.20, 0.05, 0.50, 0.01],
})


def test_rank_gaps_classe_par_rapport_de_rangs():
  # min_sites = 5 écarte d. Rangs de prévalence : a=1, b=2, c=3.
  # Rangs de PageRank : c=1, a=2, b=3.
  # Rapports : c = 3/1 = 3 ; a = 1/2 = 0,5 ; b = 2/3 = 0,67.
  g = rank_gaps(DF, top=3, min_sites=5)
  assert list(g.domain) == ["c", "b", "a"]
  assert list(g.rank_ratio) == [3.0, 0.67, 0.5]
  assert list(g.rank_gain) == [2.0, -1.0, -1.0]
  assert "d" not in set(g.domain)          # écarté par min_sites


def test_rank_gaps_sans_filtre():
  g = rank_gaps(DF, top=4, min_sites=1)
  assert len(g) == 4
  assert g.iloc[0].domain == "c"           # 4e en prévalence, 1er en PageRank


def test_to_latex_echappe_les_underscores():
  tex = to_latex(pd.DataFrame({"a_b": ["x_y"], "n": [1.5]}), "Cap", "tab:t")
  assert r"a\_b" in tex and r"x\_y" in tex
  assert r"\begin{tabular}{ll}" in tex
  assert r"\caption{Cap}" in tex and r"\label{tab:t}" in tex
