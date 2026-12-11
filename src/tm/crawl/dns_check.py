"""Contrôle DNS : les 1 349 sites en ERR_NAME_NOT_RESOLVED sont-ils vraiment morts ?

Un échec DNS dans Chromium peut venir du domaine (il n'existe plus) ou de notre
résolveur (filtrage du FAI, cache empoisonné, blocage régional). On rejoue donc
un échantillon avec le résolveur du système, puis avec 1.1.1.1 (Cloudflare) :

- les deux échouent  -> le domaine est mort, l'échec du crawl est correct ;
- le système échoue mais 1.1.1.1 répond -> notre résolveur filtrait, et le crawl
  a perdu des sites qui existent. C'est le cas qui invaliderait le diagnostic.

Sortie : results/dns_check.json

Usage :
  python -m tm.crawl.dns_check --crawl data/raw/full --sample 100
"""
import argparse
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from tm.config import load_config, repo_path
from tm.io import iter_crawl_dir, write_result

NXDOMAIN_MARKER = "ERR_NAME_NOT_RESOLVED"


def verdict(system_ok, public_ok):
  """Conclusion pour un domaine, à partir des deux résolutions."""
  if system_ok and public_ok:
    return "resolves_everywhere"       # le crawl a échoué pour une autre raison
  if public_ok:
    return "local_resolver_only"       # notre résolveur filtrait : échec à nous
  if system_ok:
    return "public_resolver_only"      # rare : 1.1.1.1 ne connaît pas
  return "dead_everywhere"             # domaine mort, diagnostic du crawl confirmé


def _resolve(host, nameservers=None, timeout=3.0):
  """True si le domaine a au moins une adresse A ou AAAA."""
  import dns.resolver

  r = dns.resolver.Resolver(configure=nameservers is None)
  if nameservers:
    r.nameservers = list(nameservers)
  r.timeout = r.lifetime = timeout
  for rdtype in ("A", "AAAA"):
    try:
      if len(r.resolve(host, rdtype)) > 0:
        return True
    except Exception:                  # NXDOMAIN, timeout, SERVFAIL : tous "pas d'adresse"
      continue
  return False


def check_domains(hosts, public_ns=("1.1.1.1",), workers=16, timeout=3.0):
  def one(h):
    s = _resolve(h, None, timeout)
    p = _resolve(h, public_ns, timeout)
    return {"host": h, "system": s, "public": p, "verdict": verdict(s, p)}

  with ThreadPoolExecutor(max_workers=workers) as ex:
    return list(ex.map(one, hosts))


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--crawl", nargs="+", default=["data/raw/full"])
  ap.add_argument("--sample", type=int, default=100)
  ap.add_argument("--timeout", type=float, default=3.0)
  ap.add_argument("--results", default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)

  hosts = sorted({r["origin"].split("://", 1)[-1].rstrip("/")
                  for r in iter_crawl_dir([repo_path(p) for p in a.crawl])
                  if r.get("status") == "error" and NXDOMAIN_MARKER in (r.get("error") or "")})
  population = len(hosts)
  rng = random.Random(cfg["seed"])
  if population > a.sample:
    hosts = sorted(rng.sample(hosts, a.sample))

  rows = check_domains(hosts, timeout=a.timeout)
  counts = Counter(r["verdict"] for r in rows)
  n = len(rows)
  out = {
    "population_nxdomain": population, "n_checked": n, "seed": cfg["seed"],
    "public_resolver": "1.1.1.1",
    "verdicts": {k: {"n": v, "share": round(v / max(1, n), 4)} for k, v in counts.most_common()},
    "share_confirmed_dead": round(counts["dead_everywhere"] / max(1, n), 4),
    "resolvable_somewhere": [r["host"] for r in rows if r["verdict"] != "dead_everywhere"][:40],
  }
  write_result(repo_path(a.results or cfg["paths"]["results"]) / "dns_check.json", out, cfg)
  print(f"{n} domaines testés sur {population} en ERR_NAME_NOT_RESOLVED")
  for k, v in out["verdicts"].items():
    print(f"  {k:22s} {v['n']:4d}  {v['share']:.1%}")


if __name__ == "__main__":
  main()
