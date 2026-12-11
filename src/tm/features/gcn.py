"""GCN à 2 couches (L03-3), PyTorch CPU. Aucun label lu dans ce module.

Propagation du cours :

    Ã = A + I                    (on ajoute la boucle sur soi : un nœud garde
                                  sa propre information)
    D̃ = diag(somme des lignes de Ã)
    Â = D̃^(-1/2) Ã D̃^(-1/2)      (normalisation symétrique : un nœud de fort
                                  degré ne domine pas ses voisins)
    H1 = ReLU(Â X W0)
    H2 = Â H1 W1                 (logits)

Graphe utilisé : G_inc symétrisé ∪ G_co. Les deux disent des choses différentes
— « u charge v » et « u et v sont sur les mêmes sites » — et un GCN ne lit qu'un
seul graphe, donc on les réunit.

L'entraînement (fit_predict) reçoit des labels en argument : il est appelé
depuis src/tm/eval/, jamais d'ici. Ce module ne lit aucun fichier d'étiquettes.
"""
import numpy as np
import scipy.sparse as sp


def normalize_adjacency(A):
  """Â = D̃^(-1/2) (A + I) D̃^(-1/2), en creux."""
  A = sp.csr_matrix(A, dtype=np.float64)
  n = A.shape[0]
  At = A + sp.eye(n, format="csr")
  deg = np.asarray(At.sum(axis=1)).ravel()
  inv_sqrt = np.zeros_like(deg)
  nz = deg > 0
  inv_sqrt[nz] = 1.0 / np.sqrt(deg[nz])
  D = sp.diags(inv_sqrt)
  return (D @ At @ D).tocsr()


def combined_graph(A_inc, A_co):
  """G_inc symétrisé ∪ G_co, en binaire : on veut la structure, pas les poids,
  qui ne sont pas comparables entre les deux graphes (nb de sites vs Jaccard)."""
  S = (sp.csr_matrix(A_inc) + sp.csr_matrix(A_inc).T + sp.csr_matrix(A_co))
  S.data = np.ones_like(S.data)
  S.setdiag(0)
  S.eliminate_zeros()
  return S


def propagate(A_hat, X, times=2):
  """Â^k X : la version linéaire du GCN, utilisée comme repli sans PyTorch."""
  H = np.asarray(X, dtype=np.float64)
  for _ in range(times):
    H = A_hat @ H
  return H


def available():
  """True si PyTorch est installable et importable."""
  try:
    import torch  # noqa: F401
    return True
  except Exception:
    return False


def fit_predict(A_hat, X, y, train_idx, test_idx, hidden=32, epochs=200, lr=0.01,
                weight_decay=5e-4, seed=42, dropout=0.5):
  """Entraîne un GCN à 2 couches et renvoie la probabilité de la classe 1 sur test.

  Apprentissage semi-supervisé : la propagation voit TOUT le graphe, mais la
  perte n'est calculée que sur train_idx. C'est le cadre du cours, et c'est
  licite ici parce que les features ne contiennent aucun label.
  """
  import torch
  import torch.nn as nn

  torch.manual_seed(seed)
  A = A_hat.tocoo()
  idx = torch.tensor(np.vstack([A.row, A.col]), dtype=torch.long)
  Ah = torch.sparse_coo_tensor(idx, torch.tensor(A.data, dtype=torch.float32),
                               A.shape).coalesce()
  Xt = torch.tensor(np.asarray(X), dtype=torch.float32)
  yt = torch.tensor(np.asarray(y), dtype=torch.float32)
  tr = torch.tensor(np.asarray(train_idx), dtype=torch.long)
  te = torch.tensor(np.asarray(test_idx), dtype=torch.long)

  class GCN(nn.Module):
    def __init__(self, d_in, d_hid):
      super().__init__()
      self.w0 = nn.Linear(d_in, d_hid)
      self.w1 = nn.Linear(d_hid, 1)
      self.drop = nn.Dropout(dropout)

    def forward(self, x):
      h = torch.relu(torch.sparse.mm(Ah, self.w0(x)))
      h = self.drop(h)
      return torch.sparse.mm(Ah, self.w1(h)).squeeze(-1)

  model = GCN(Xt.shape[1], hidden)
  opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)
  # Classes déséquilibrées (69 % de positifs) : on repondère la classe rare.
  pos_weight = torch.tensor([(yt[tr] == 0).sum() / max(1.0, (yt[tr] == 1).sum().item())])
  loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
  model.train()
  for _ in range(epochs):
    opt.zero_grad()
    loss = loss_fn(model(Xt)[tr], yt[tr])
    loss.backward()
    opt.step()
  model.eval()
  with torch.no_grad():
    return torch.sigmoid(model(Xt)[te]).numpy()
