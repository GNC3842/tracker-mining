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


# --- skip-gram avec negative sampling -------------------------------------
def test_skipgram_pairs_fenetre_symetrique():
  """Marche a-b-c-d, fenêtre 1 : chaque nœud voit ses voisins immédiats.
  Paires attendues : (a,b) (b,a) (b,c) (c,b) (c,d) (d,c), soit 6."""
  from tm.features.node2vec import skipgram_pairs
  c, x = skipgram_pairs([["a", "b", "c", "d"]], list("abcd"), window=1)
  assert sorted(zip(c.tolist(), x.tolist())) == [(0, 1), (1, 0), (1, 2),
                                                 (2, 1), (2, 3), (3, 2)]


def test_skipgram_pairs_sous_echantillonne():
  from tm.features.node2vec import skipgram_pairs
  c, _ = skipgram_pairs([list("abcd") * 10], list("abcd"), window=2, max_pairs=7, seed=1)
  assert len(c) == 7


def test_noise_distribution_exposant_075():
  """Contextes : a x4, b x1. Poids 4^0.75 = 2,8284 et 1, somme 3,8284.
  p(a) = 0,7387, p(b) = 0,2613."""
  from tm.features.node2vec import noise_distribution
  p = noise_distribution(np.array([0, 0, 0, 0, 1]), 2)
  assert p[0] == pytest.approx(4 ** 0.75 / (4 ** 0.75 + 1), abs=1e-6)
  assert p.sum() == pytest.approx(1.0)


def test_embed_sgns_apprend_la_structure():
  """Deux triangles reliés par un pont : après entraînement, deux nœuds du même
  triangle doivent être plus proches (cosinus) que deux nœuds opposés."""
  from tm.features.node2vec import embed_sgns, generate_walks, to_adj
  M = sp.csr_matrix(np.array([
    [0, 1, 1, 0, 0, 0], [1, 0, 1, 0, 0, 0], [1, 1, 0, 1, 0, 0],
    [0, 0, 1, 0, 1, 1], [0, 0, 0, 1, 0, 1], [0, 0, 0, 1, 1, 0]], dtype=float))
  nodes = list("abcdef")
  walks = generate_walks(to_adj(M, nodes), n_walks=40, length=20, p=1.0, q=0.5, seed=42)
  E = embed_sgns(walks, nodes, dim=8, window=3, negatives=3, epochs=6, batch=256, seed=42)

  def cos(i, j):
    return float(E[i] @ E[j] / (np.linalg.norm(E[i]) * np.linalg.norm(E[j]) + 1e-12))

  assert E.shape == (6, 8)
  assert cos(0, 1) > cos(0, 4)        # a-b (même triangle) plus proche que a-e
