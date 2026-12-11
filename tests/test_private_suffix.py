"""Section privée de la PSL : qui est un client d'un service, qui est une entreprise."""
import pytest

from tm.domains import under_private_suffix


@pytest.mark.parametrize("domain", [
    "d1rao4145q4o1h.cloudfront.net",     # un client CloudFront parmi d'autres
    "monprojet.github.io",
    "unblog.blogspot.com",
])
def test_clients_d_un_service(domain):
  assert under_private_suffix(domain) is True


@pytest.mark.parametrize("domain", [
    "doubleclick.net", "google-analytics.com", "criteo.com",
    "vnexpress.net", "shop.com.vn",       # com.vn est ICANN, pas privé
    "", "localhost",
])
def test_domaines_d_entreprise(domain):
  assert under_private_suffix(domain) is False
