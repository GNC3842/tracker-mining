"""Mesures du cours, sur les exemples chiffrés des slides L03-1."""
import numpy as np
import pytest
import scipy.sparse as sp

from tm.rank.pagerank import pagerank
from tm.rank.prestige import (betweenness, betweenness_undirected, degree_prestige,
                              proximity_prestige)


def adj(n, edges):
  r = [u for u, _ in edges]
  c = [v for _, v in edges]
  return sp.csr_matrix((np.ones(len(edges)), (r, c)), shape=(n, n))


# Exemple des slides : A->B, A->C, B->C, C->A (indices A=0, B=1, C=2).
SLIDE_EDGES = [(0, 1), (0, 2), (1, 2), (2, 0)]


def test_pagerank_sans_amortissement_exemple_des_slides():
  """d = 1 : le PageRank est le vecteur propre de la matrice de transition.

  r_A = r_C (seul C pointe vers A, et C a un seul lien sortant)
  r_B = r_A / 2 (A partage sa masse entre B et C)
  r_C = r_A / 2 + r_B = r_A
  Somme = 2,5 * r_A = 1  ->  (0,4 ; 0,2 ; 0,4)
  """
  r = pagerank(adj(3, SLIDE_EDGES), d=1.0, tol=1e-14, max_iter=10_000)
  assert r.converged
  assert r.scores == pytest.approx([0.4, 0.2, 0.4], abs=1e-9)


def test_betweenness_etoile_a_6_feuilles():
  """Centre = 0, feuilles 1..6. Tout chemin entre deux feuilles passe par le
  centre, et il y en a C(6, 2) = 15 paires. Betweenness du centre = 15."""
  edges = [(0, i) for i in range(1, 7)]
  b = betweenness_undirected(adj(7, edges), normalized=False)
  assert b[0] == pytest.approx(15.0)
  assert b[1:] == pytest.approx(np.zeros(6))        # une feuille n'est sur aucun chemin


def test_degree_prestige():
  """Indegrés de l'exemple : A <- C (1), B <- A (1), C <- A, B (2).
  n - 1 = 2, donc (0,5 ; 0,5 ; 1,0)."""
  assert degree_prestige(adj(3, SLIDE_EDGES)) == pytest.approx([0.5, 0.5, 1.0])


def test_proximity_prestige_sur_une_chaine():
  """Chaîne A -> B -> C (n = 3).

  C est atteint par A (distance 2) et B (distance 1) : |I_C| = 2,
  distance moyenne 1,5, P_P(C) = (2/2) / 1,5 = 0,6667.
  B est atteint par A seul (distance 1) : (1/2) / 1 = 0,5.
  A n'est atteint par personne : 0.
  """
  p = proximity_prestige(adj(3, [(0, 1), (1, 2)]))
  assert p == pytest.approx([0.0, 0.5, 2 / 3])


def test_proximity_prestige_graphe_vide():
  assert proximity_prestige(adj(3, [])) == pytest.approx(np.zeros(3))


def test_betweenness_orientee_sur_une_chaine():
  """A -> B -> C : seul B est sur le chemin A->C, donc betweenness 1."""
  b = betweenness(adj(3, [(0, 1), (1, 2)]), normalized=False)
  assert b == pytest.approx([0.0, 1.0, 0.0])
