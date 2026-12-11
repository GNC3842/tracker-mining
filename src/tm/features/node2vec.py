"""node2vec (L03-2) sur le graphe biparti sites-domaines. Aucun label lu.

Marches aléatoires biaisées, formule du cours. À l'étape v, venant de t, le poids
non normalisé vers un voisin x est alpha_pq(t, x) * w(v, x) avec :

    alpha = 1/p  si x == t              (revenir en arrière)
    alpha = 1    si x est voisin de t   (rester dans le voisinage : BFS)
    alpha = 1/q  sinon                  (s'éloigner : DFS)

p contrôle le retour immédiat, q l'exploration. q < 1 favorise l'éloignement,
donc des embeddings qui capturent des communautés plutôt que des rôles.

Deux manières d'obtenir les embeddings à partir des MÊMES marches :

- "sgns" (défaut, méthode du cours) : skip-gram avec negative sampling, écrit
  en PyTorch parce que gensim ne se compile pas contre numpy 2 ici. C'est bien
  l'objectif de Word2Vec, entraîné par descente de gradient.
- "svd_ppmi" (variante) : SVD tronquée de la matrice de co-occurrence pondérée
  en PPMI. Levy & Goldberg 2014, "Neural Word Embedding as Implicit Matrix
  Factorization" (NeurIPS) montrent que skip-gram avec negative sampling
  factorise implicitement une matrice PMI décalée ; la SVD de la PPMI en est
  l'approximation déterministe et sans apprentissage.

Les deux sont publiées côte à côte dans RQ2.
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


def skipgram_pairs(walks, nodes, window=5, max_pairs=8_000_000, seed=42):
  """Paires (centre, contexte) tirées des marches, fenêtre symétrique.

  Au-delà de max_pairs, on sous-échantillonne : 10 marches par nœud sur 7 196
  nœuds produisent près de 30 millions de paires, ce qui ne tient pas en mémoire
  sur une machine d'étudiant. Le tirage utilise la graine du projet.
  """
  idx = {n: i for i, n in enumerate(nodes)}
  centers, contexts = [], []
  for w in walks:
    ids = [idx[n] for n in w if n in idx]
    for i, c in enumerate(ids):
      lo, hi = max(0, i - window), min(len(ids), i + window + 1)
      for j in range(lo, hi):
        if j != i:
          centers.append(c)
          contexts.append(ids[j])
  centers = np.asarray(centers, dtype=np.int64)
  contexts = np.asarray(contexts, dtype=np.int64)
  if len(centers) > max_pairs:
    rng = np.random.default_rng(seed)
    keep = rng.choice(len(centers), max_pairs, replace=False)
    centers, contexts = centers[keep], contexts[keep]
  return centers, contexts


def noise_distribution(contexts, n_nodes, power=0.75):
  """Distribution de tirage des négatifs : fréquence^0.75, comme Word2Vec.

  L'exposant 0.75 relève les nœuds rares : sans lui, les négatifs seraient
  presque toujours les mêmes quelques nœuds très fréquents.
  """
  counts = np.bincount(contexts, minlength=n_nodes).astype(np.float64)
  p = np.power(counts, power)
  total = p.sum()
  return p / total if total > 0 else np.full(n_nodes, 1.0 / n_nodes)


def embed_sgns(walks, nodes, dim=64, window=5, negatives=5, epochs=1, batch=8192,
               lr=0.01, seed=42, max_pairs=8_000_000):
  """Skip-gram avec negative sampling (PyTorch CPU) sur des marches données.

  Objectif maximisé, pour une paire (w, c) et N négatifs n_i :
      log σ(u_c · v_w) + Σ_i log σ(-u_{n_i} · v_w)
  v = embeddings d'entrée (ceux qu'on garde), u = embeddings de sortie.
  """
  import torch

  torch.manual_seed(seed)
  n = len(nodes)
  centers, contexts = skipgram_pairs(walks, nodes, window, max_pairs, seed)
  if len(centers) == 0:
    return np.zeros((n, dim))
  noise = torch.tensor(noise_distribution(contexts, n), dtype=torch.float32)

  v_in = torch.nn.Embedding(n, dim)
  v_out = torch.nn.Embedding(n, dim)
  torch.nn.init.uniform_(v_in.weight, -0.5 / dim, 0.5 / dim)
  torch.nn.init.zeros_(v_out.weight)
  opt = torch.optim.Adam(list(v_in.parameters()) + list(v_out.parameters()), lr=lr)

  c_t = torch.tensor(centers)
  x_t = torch.tensor(contexts)
  g = torch.Generator().manual_seed(seed)
  for _ in range(epochs):
    perm = torch.randperm(len(c_t), generator=g)
    for s0 in range(0, len(perm), batch):
      sel = perm[s0:s0 + batch]
      w, c = c_t[sel], x_t[sel]
      neg = torch.multinomial(noise, len(sel) * negatives, replacement=True,
                              generator=g).view(len(sel), negatives)
      vw = v_in(w)                                   # (B, dim)
      pos = torch.nn.functional.logsigmoid((v_out(c) * vw).sum(1))
      negs = torch.nn.functional.logsigmoid(-(v_out(neg) @ vw.unsqueeze(2)).squeeze(2))
      loss = -(pos.mean() + negs.sum(1).mean())
      opt.zero_grad()
      loss.backward()
      opt.step()
  return v_in.weight.detach().numpy()


def embed_variants(M, nodes, dim=64, n_walks=10, length=40, p=1.0, q=0.5, window=5,
                   seed=42, methods=("sgns", "svd_ppmi"), **sgns_kw):
  """Les marches sont générées UNE fois et partagées par toutes les variantes.

  Générer 10 marches par nœud sur le graphe biparti coûte une dizaine de
  minutes : les deux variantes doivent partir des mêmes marches, et c'est aussi
  la seule façon de les comparer honnêtement.
  """
  from scipy.sparse.linalg import svds

  adj = to_adj(M, nodes)
  walks = generate_walks(adj, n_walks, length, p, q, seed)
  out = {}
  if "sgns" in methods:
    out["sgns"] = embed_sgns(walks, nodes, dim=dim, window=window, seed=seed, **sgns_kw)
  if "svd_ppmi" in methods:
    P = ppmi_cooccurrence(walks, nodes, window)
    k = min(dim, min(P.shape) - 1)
    if k < 1 or P.nnz == 0:
      out["svd_ppmi"] = np.zeros((len(nodes), dim))
    else:
      u, sv, _ = svds(P.astype(np.float64), k=k, random_state=seed)
      order = np.argsort(-sv)
      e = u[:, order] * np.sqrt(sv[order])
      if e.shape[1] < dim:
        e = np.hstack([e, np.zeros((e.shape[0], dim - e.shape[1]))])
      out["svd_ppmi"] = e
  return out, walks
