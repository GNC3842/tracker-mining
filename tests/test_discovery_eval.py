"""Précision aux rangs, calculée à la main."""
import pytest

from tm.discover.evaluate import average_precision, precision_at_k


def test_precision_at_k():
  # Classement : traceur, non, traceur, traceur
  # p(1) = 1/1, p(2) = 1/2, p(3) = 2/3, p(4) = 3/4
  assert precision_at_k([1, 0, 1, 1]) == [1.0, 0.5, 0.6667, 0.75]


def test_average_precision():
  # Moyenne des p(i) aux rangs pertinents (1, 3, 4) :
  # (1 + 2/3 + 3/4) / 3 = 2,41666.../3 = 0,80555...
  assert average_precision([1, 0, 1, 1]) == pytest.approx((1 + 2 / 3 + 0.75) / 3)


def test_average_precision_sans_pertinent():
  assert average_precision([0, 0, 0]) == 0.0


def test_classement_parfait():
  assert average_precision([1, 1, 1]) == pytest.approx(1.0)
  assert precision_at_k([1, 1, 1]) == [1.0, 1.0, 1.0]
