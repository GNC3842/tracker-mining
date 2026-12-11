"""Verdict du contrôle DNS : table de vérité écrite à la main."""
from tm.crawl.dns_check import verdict


def test_verdict():
  # (résolveur système, résolveur public) -> conclusion
  assert verdict(True, True) == "resolves_everywhere"
  assert verdict(False, True) == "local_resolver_only"   # notre résolveur filtrait
  assert verdict(True, False) == "public_resolver_only"
  assert verdict(False, False) == "dead_everywhere"      # domaine mort
