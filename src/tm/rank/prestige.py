"""Mesures de prestige et de centralité du cours (L03-1), sur le graphe orienté.

Degree prestige      P_D(i) = indegré(i) / (n - 1)
                     Compte qui pointe vers i, sans regarder qui sont ces nœuds.

Proximity prestige   P_P(i) = [ |I_i| / (n - 1) ] / [ moyenne des distances de I_i à i ]
                     I_i = nœuds qui PEUVENT atteindre i. Le numérateur récompense
                     un grand bassin d'influence, le dénominateur pénalise un
                     bassin éloigné. Vaut 0 si personne n'atteint i.

Betweenness          part des plus courts chemins entre deux autres nœuds qui
                     passent par i. Calculée par networkx (Brandes).

Les trois sont calculées sur la structure NON pondérée : une arête u -> v existe
dès qu'un site au moins a vu u charger v. Les poids comptent le nombre de sites,
ce qui n'est pas une longueur de chemin, et les distances n'auraient pas de sens.
"""
import networkx as nx
import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import shortest_path


def degree_prestige(A):
  """Indegré normalisé par (n - 1). Vecteur aligné sur les indices de A."""
  A = sp.csr_matrix(A)
  n = A.shape[0]
  if n < 2:
    return np.zeros(n)
  indeg = np.diff(A.tocsc().indptr).astype(np.float64)
  return indeg / (n - 1)


def proximity_prestige(A):
  """Prestige de proximité, formule du cours.

  Les distances sont calculées sur le graphe inversé (de i vers ses influenceurs)
  pour obtenir d'un coup, pour chaque i, les distances de tous ses influenceurs.
  """
  A = sp.csr_matrix(A)
  n = A.shape[0]
  if n < 2:
    return np.zeros(n)
  # D[i, j] = distance de i à j dans le graphe inversé = distance de j à i dans A.
  D = shortest_path(sp.csr_matrix((np.ones(A.nnz), A.indices, A.indptr), shape=A.shape).T,
                    method="D", unweighted=True, directed=True)
  out = np.zeros(n)
  for i in range(n):
    d = D[i]
    reach = np.isfinite(d) & (np.arange(n) != i)     # influenceurs de i, i exclu
    k = int(reach.sum())
    if k == 0:
      continue
    mean_d = d[reach].mean()
    out[i] = (k / (n - 1)) / mean_d
  return out


def betweenness(A, normalized=False, seed=None, k=None):
  """Betweenness de Brandes (networkx), sur la structure non pondérée.

  normalized=False donne le comptage brut des paires, celui des slides.
  k échantillonne k sources au lieu de n : utile si le graphe est gros.
  """
  G = nx.from_scipy_sparse_array(sp.csr_matrix(A), create_using=nx.DiGraph)
  for _, _, data in G.edges(data=True):
    data.pop("weight", None)                          # non pondéré : voir docstring
  b = nx.betweenness_centrality(G, normalized=normalized, k=k, seed=seed)
  return np.array([b[i] for i in range(A.shape[0])])


def betweenness_undirected(A, normalized=False):
  """Betweenness sur la version non orientée : c'est la variante des slides
  (étoile, cliques), et celle utilisée par Girvan-Newman."""
  G = nx.from_scipy_sparse_array(sp.csr_matrix(A), create_using=nx.Graph)
  for _, _, data in G.edges(data=True):
    data.pop("weight", None)
  b = nx.betweenness_centrality(G, normalized=normalized)
  return np.array([b[i] for i in range(A.shape[0])])
