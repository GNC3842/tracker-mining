"""node2vec (L03-2) sur le graphe biparti sites-domaines. Aucun label lu.

Marches aléatoires biaisées, formule du cours. À l'étape v, venant de t, le poids
non normalisé vers un voisin x est alpha_pq(t, x) * w(v, x) avec :

    alpha = 1/p  si x == t              (revenir en arrière)
    alpha = 1    si x est voisin de t   (rester dans le voisinage : BFS)
    alpha = 1/q  sinon                  (s'éloigner : DFS)

p contrôle le retour immédiat, q l'exploration. q < 1 favorise l'éloignement,
donc des embeddings qui capturent des communautés plutôt que des rôles.

REPLI ASSUMÉ : le cours utilise Word2Vec skip-gram (gensim) sur les marches.
gensim ne se compile pas contre numpy 2 dans cet environnement, donc les
embeddings viennent d'une SVD tronquée de la matrice de co-occurrence des
marches, pondérée en PPMI. Les marches, elles, sont bien celles de node2vec :
c'est la partie du cours qui est testée. L'approximation est classique (une
factorisation de PPMI approche l'objectif de skip-gram), mais ce n'est pas
skip-gram, et le rapport doit le dire.
"""
import numpy as np
import scipy.sparse as sp


def transition_weights(G_adj, t, v, p=1.0, q=1.0):
  """Probabilités de passer de v vers chacun de ses voisins, en venant de t.

  G_adj : dict nœud -> dict voisin -> poids. Renvoie un dict voisin -> proba.
  t=None : premier pas de la marche, aucun biais (poids bruts normalisés).
  """
  nbrs = G_adj[v]
  if t is None:
    total = sum(nbrs.values())
    return {x: w / total for x, w in nbrs.items()}
  t_nbrs = G_adj[t]
  raw = {}
  for x, w in nbrs.items():
    if x == t:
      alpha = 1.0 / p
    elif x in t_nbrs:
      alpha = 1.0
    else:
      alpha = 1.0 / q
    raw[x] = alpha * w
  total = sum(raw.values())
  return {x: r / total for x, r in raw.items()}


def to_adj(M, nodes):
  """Matrice creuse symétrique -> dict de dicts, forme pratique pour les marches."""
  M = sp.csr_matrix(M)
  adj = {}
  for i, n in enumerate(nodes):
    s, e = M.indptr[i], M.indptr[i + 1]
    adj[n] = {nodes[j]: float(w) for j, w in zip(M.indices[s:e], M.data[s:e]) if j != i}
  return adj


def walk(adj, start, length, p, q, rng):
  """Une marche biaisée de `length` nœuds."""
  path = [start]
  while len(path) < length:
    v = path[-1]
    if not adj[v]:
      break
    t = path[-2] if len(path) > 1 else None
    probs = transition_weights(adj, t, v, p, q)
    keys = list(probs)
    path.append(keys[rng.choice(len(keys), p=[probs[k] for k in keys])])
  return path


def generate_walks(adj, n_walks, length, p, q, seed):
  """n_walks marches par nœud, ordre des départs mélangé à chaque passe."""
  rng = np.random.default_rng(seed)
  nodes = list(adj)
  walks = []
  for _ in range(n_walks):
    rng.shuffle(nodes)
    walks.extend(walk(adj, n, length, p, q, rng) for n in nodes)
  return walks


def ppmi_cooccurrence(walks, nodes, window=5):
  """Matrice PPMI des co-occurrences dans une fenêtre glissante.

  PPMI = max(0, log( p(i,j) / (p(i) p(j)) )) : c'est la quantité que la
  factorisation de skip-gram approche, d'où son usage ici (voir le repli).
  """
  idx = {n: i for i, n in enumerate(nodes)}
  rows, cols = [], []
  for w in walks:
    ids = [idx[n] for n in w if n in idx]
    for i, a in enumerate(ids):
      for b in ids[max(0, i - window):i]:
        rows += [a, b]
        cols += [b, a]
  n = len(nodes)
  C = sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
  C.sum_duplicates()
  total = C.sum()
  if total == 0:
    return C
  row_sum = np.asarray(C.sum(axis=1)).ravel()
  col_sum = np.asarray(C.sum(axis=0)).ravel()
  C = C.tocoo()
  with np.errstate(divide="ignore", invalid="ignore"):
    pmi = np.log((C.data * total) / (row_sum[C.row] * col_sum[C.col]))
  pmi[~np.isfinite(pmi)] = 0.0
  pmi = np.maximum(pmi, 0.0)
  return sp.csr_matrix((pmi, (C.row, C.col)), shape=(n, n))


def embed(M, nodes, dim=64, n_walks=10, length=40, p=1.0, q=0.5, window=5, seed=42):
  """(embeddings de forme (len(nodes), dim), nodes). Voir le repli en docstring."""
  from scipy.sparse.linalg import svds

  adj = to_adj(M, nodes)
  walks = generate_walks(adj, n_walks, length, p, q, seed)
  P = ppmi_cooccurrence(walks, nodes, window)
  k = min(dim, min(P.shape) - 1)
  if k < 1 or P.nnz == 0:
    return np.zeros((len(nodes), dim)), nodes
  u, s, _ = svds(P.astype(np.float64), k=k, random_state=seed)
  order = np.argsort(-s)
  emb = u[:, order] * np.sqrt(s[order])
  if emb.shape[1] < dim:                       # complète si le rang est trop faible
    emb = np.hstack([emb, np.zeros((emb.shape[0], dim - emb.shape[1]))])
  return emb, nodes
