r"""RQ3 sur un graphe synthétique : deux triangles reliés par une arête.

    a.com --- b.com          d.net --- e.net
       \     /                  \     /
        c.com ------------------ f.net   (arête pont c.com - d.net)

Les valeurs attendues sont calculées à la main dans chaque test.
"""
import math

import numpy as np
import pytest
import scipy.sparse as sp

from tm.eval.communities import ari_nmi, nmi_reference_points, random_baseline, restrict
from tm.graph.communities import louvain, modularity

DOMS = ["a.com", "b.com", "c.com", "d.net", "e.net", "f.net"]
EDGES = [(0, 1), (0, 2), (1, 2), (3, 4), (3, 5), (4, 5), (2, 3)]
OWNERS = ["A", "A", "A", "B", "B", "B"]          # les vrais propriétaires
TRUE_COMM = dict(zip(DOMS, [0, 0, 0, 1, 1, 1]))


def two_cliques():
  """Matrice symétrique du graphe ci-dessus, poids 1 sur chaque arête."""
  rows = [i for i, _ in EDGES] + [j for _, j in EDGES]
  cols = [j for _, j in EDGES] + [i for i, _ in EDGES]
  return sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(6, 6))


def groups(comm):
  return {frozenset(d for d in DOMS if comm[d] == c) for c in set(comm.values())}


def test_louvain_retrouve_les_deux_triangles():
  comm, q = louvain(two_cliques(), DOMS, seed=42)
  assert groups(comm) == {frozenset(DOMS[:3]), frozenset(DOMS[3:])}
  # m = 7 arêtes. Par communauté : 3 arêtes internes, somme des degrés 2+2+3 = 7.
  # Q = 2 * (3/7 - (7/14)^2) = 6/7 - 1/2 = 5/14
  assert q == pytest.approx(5 / 14)


def test_modularite_d_une_partition_donnee():
  M = two_cliques()
  assert modularity(M, DOMS, TRUE_COMM) == pytest.approx(5 / 14)
  # Tout dans une seule communauté : Q = 7/7 - (14/14)^2 = 0
  assert modularity(M, DOMS, dict.fromkeys(DOMS, 0)) == pytest.approx(0.0)


def test_ari_et_nmi_valent_1_contre_les_vrais_proprietaires():
  comm, _ = louvain(two_cliques(), DOMS, seed=42)
  ari, nmi = ari_nmi([comm[d] for d in DOMS], OWNERS)
  assert ari == pytest.approx(1.0)       # partitions identiques
  assert nmi == pytest.approx(1.0)


def test_ari_negatif_quand_les_communautes_coupent_les_proprietaires():
  # Trois communautés de 2, chacune à cheval sur les deux propriétaires : les
  # 6 cases de la table de contingence valent 1.
  #   sum C(n_ij, 2) = 0 ; sum C(a_i, 2) = 3 * C(2,2) = 3 ; sum C(b_j, 2) = 2 * C(3,2) = 6
  #   attendu = 3*6 / C(6,2) = 18/15 = 1.2
  #   ARI = (0 - 1.2) / ((3+6)/2 - 1.2) = -1.2 / 3.3 = -4/11
  ari, _ = ari_nmi([0, 1, 2, 0, 1, 2], OWNERS)
  assert ari == pytest.approx(-4 / 11)   # pire que le hasard : l'ARI peut être négatif


def test_baseline_aleatoire_loin_sous_le_score_observe():
  base = random_baseline([TRUE_COMM[d] for d in DOMS], OWNERS, n_draws=100, seed=42)
  # 20 arrangements possibles de trois 0 et trois 1, dont 2 donnent ARI = 1 :
  # la moyenne reste donc très basse, loin du 1.0 observé.
  assert base["n_draws"] == 100
  assert base["ari"]["mean"] < 0.3
  assert base["nmi"]["mean"] < 0.5


# --- RQ3 restreint (4f) ---------------------------------------------------
# 6 domaines dans G_co, dont g.net isolé. Propriétaires :
#   A possède a, b, c | B possède d, e | CDN possède f | A possède g (isolé)
COMM_R = {"a": 0, "b": 0, "c": 0, "d": 1, "e": 1, "f": 2, "g": 3}
OWNER_R = {"a": "A", "b": "A", "c": "A", "d": "B", "e": "B", "f": "CDN", "g": "A", "h": ""}
CONNECTED_R = {"a", "b", "c", "d", "e", "f"}        # g est isolé


def test_restrict_applique_les_trois_filtres():
  doms, comms, owners = restrict(COMM_R, OWNER_R, CONNECTED_R,
                                 exclude_owners=["CDN"], min_owner_domains=2)
  # g écarté (isolé), f écarté (propriétaire exclu), h écarté (propriétaire vide).
  assert doms == ["a", "b", "c", "d", "e"]
  assert owners == ["A", "A", "A", "B", "B"]
  assert comms == [0, 0, 0, 1, 1]
  # Les communautés retrouvent exactement les propriétaires sur ce sous-ensemble.
  ari, nmi = ari_nmi(comms, owners)
  assert ari == pytest.approx(1.0)
  assert nmi == pytest.approx(1.0)


def test_restrict_ecarte_un_proprietaire_tombe_a_un_seul_domaine():
  # B ne garde que d une fois e retiré de G_co : il ne teste plus rien.
  doms, _, owners = restrict(COMM_R, OWNER_R, CONNECTED_R - {"e"},
                             exclude_owners=["CDN"], min_owner_domains=2)
  assert doms == ["a", "b", "c"]
  assert set(owners) == {"A"}


def test_nmi_reference_points_montre_que_le_nmi_n_est_pas_fige():
  owners = ["A", "A", "A", "B", "B", "B"]
  ref = nmi_reference_points(owners)
  # Partition identique : NMI = 1. Une seule communauté : aucune information
  # partagée, NMI = 0.
  assert ref["identique_aux_proprietaires"] == pytest.approx(1.0)
  assert ref["une_seule_communaute"] == pytest.approx(0.0)
  # Tous singletons, calculé à la main (NMI à moyenne arithmétique, n = 6) :
  #   H(Y) = log 2, H(X) = log 6, I(X;Y) = log 2
  #   NMI = log2 / ((log6 + log2) / 2) = 2 log 2 / log 12 = 0,5579
  # La partition ne retrouve AUCUN propriétaire et obtient quand même 0,56 :
  # c'est pourquoi un NMI ne se lit jamais sans ses points de référence.
  assert ref["tous_singletons"] == pytest.approx(2 * math.log(2) / math.log(12), abs=5e-5)
