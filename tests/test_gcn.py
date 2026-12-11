"""Normalisation du GCN (L03-3), vérifiée à la main sur un graphe de 3 nœuds."""
import numpy as np
import pytest
import scipy.sparse as sp

from tm.features.gcn import combined_graph, normalize_adjacency, propagate

# Chaîne a - b - c.
A = sp.csr_matrix(np.array([[0, 1, 0],
                            [1, 0, 1],
                            [0, 1, 0]], dtype=float))


def test_normalize_adjacency_chaine_de_3():
  r"""Ã = A + I a pour degrés (2, 3, 2), donc D̃^(-1/2) = (1/√2, 1/√3, 1/√2).

  Â[i, j] = Ã[i, j] / (√d_i √d_j) :
      Â[a,a] = 1/2            Â[a,b] = 1/√6         Â[a,c] = 0
      Â[b,b] = 1/3            Â[b,c] = 1/√6
  """
  H = normalize_adjacency(A).toarray()
  s6 = 1 / np.sqrt(6)
  expected = np.array([[0.5, s6, 0.0],
                       [s6, 1 / 3, s6],
                       [0.0, s6, 0.5]])
  assert H == pytest.approx(expected, abs=1e-12)
  assert H == pytest.approx(H.T)                   # symétrique


def test_normalize_adjacency_noeud_isole():
  """Un nœud isolé n'a que sa boucle : Â[i, i] = 1, pas de division par zéro."""
  H = normalize_adjacency(sp.csr_matrix((2, 2))).toarray()
  assert H == pytest.approx(np.eye(2))


def test_propagate_moyenne_les_voisins():
  """Une passe de Â sur X = (1, 0, 0)ᵀ redistribue vers a et b uniquement."""
  X = np.array([[1.0], [0.0], [0.0]])
  H = propagate(normalize_adjacency(A), X, times=1)
  assert H[0, 0] == pytest.approx(0.5)
  assert H[1, 0] == pytest.approx(1 / np.sqrt(6))
  assert H[2, 0] == pytest.approx(0.0)


def test_combined_graph_est_binaire_et_symetrique():
  inc = sp.csr_matrix(np.array([[0, 5, 0], [0, 0, 0], [0, 0, 0]], dtype=float))
  co = sp.csr_matrix(np.array([[0, 0, 0.2], [0, 0, 0], [0.2, 0, 0]], dtype=float))
  S = combined_graph(inc, co).toarray()
  assert S == pytest.approx(np.array([[0, 1, 1], [1, 0, 0], [1, 0, 0]], dtype=float))
