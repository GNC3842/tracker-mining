"""node2vec : probabilités de transition biaisées, exemple du cours."""
import numpy as np
import pytest
import scipy.sparse as sp

from tm.features.node2vec import embed, to_adj, transition_weights

# Exemple des slides : la marche vient de t et se trouve en v.
#   t - v, v - x1, v - x2, v - x3, et t - x1 (x1 est voisin de t).
#   x2 et x3 ne sont PAS voisins de t.
ADJ = {
  "t": {"v": 1.0, "x1": 1.0},
  "v": {"t": 1.0, "x1": 1.0, "x2": 1.0, "x3": 1.0},
  "x1": {"t": 1.0, "v": 1.0},
  "x2": {"v": 1.0},
  "x3": {"v": 1.0},
}


def test_transition_weights_p1_q05():
  """p = 1, q = 0,5 (les valeurs du projet).

  alpha(t)  = 1/p = 1      -> poids 1
  alpha(x1) = 1            -> poids 1   (x1 voisin de t, distance 1)
  alpha(x2) = 1/q = 2      -> poids 2   (distance 2)
  alpha(x3) = 1/q = 2      -> poids 2
  Total = 6, donc (1/6 ; 1/6 ; 1/3 ; 1/3).
  """
  probs = transition_weights(ADJ, "t", "v", p=1.0, q=0.5)
  assert probs["t"] == pytest.approx(1 / 6)
  assert probs["x1"] == pytest.approx(1 / 6)
  assert probs["x2"] == pytest.approx(1 / 3)
  assert probs["x3"] == pytest.approx(1 / 3)
  assert sum(probs.values()) == pytest.approx(1.0)


def test_transition_weights_retour_penalise():
  """p = 2 divise par deux le poids du retour : (0,5 ; 1 ; 1 ; 1) / 3,5."""
  probs = transition_weights(ADJ, "t", "v", p=2.0, q=1.0)
  assert probs["t"] == pytest.approx(0.5 / 3.5)
  assert probs["x2"] == pytest.approx(1 / 3.5)


def test_transition_weights_premier_pas_sans_biais():
  """Sans nœud précédent, les poids bruts sont simplement normalisés."""
  probs = transition_weights(ADJ, None, "v", p=0.1, q=0.1)
  assert all(v == pytest.approx(0.25) for v in probs.values())


def test_to_adj_ignore_la_diagonale():
  M = sp.csr_matrix(np.array([[1.0, 2.0], [2.0, 0.0]]))
  assert to_adj(M, ["a", "b"]) == {"a": {"b": 2.0}, "b": {"a": 2.0}}


def test_embed_forme_et_reproductibilite():
  M = sp.csr_matrix(np.array([[0, 1, 1, 0], [1, 0, 1, 0],
                              [1, 1, 0, 1], [0, 0, 1, 0]], dtype=float))
  nodes = list("abcd")
  e1, _ = embed(M, nodes, dim=3, n_walks=4, length=6, seed=7)
  e2, _ = embed(M, nodes, dim=3, n_walks=4, length=6, seed=7)
  assert e1.shape == (4, 3)
  assert np.allclose(e1, e2)                 # même graine, mêmes embeddings
