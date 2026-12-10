"""Diagnostic des échecs du crawl : pourquoi la moitié des sites n'est pas exploitable.

Chromium renvoie un code `net::ERR_*` par échec. On les regroupe en familles
(DNS, connexion refusée, délai réseau…) pour distinguer ce qui vient du site
lui-même de ce qui vient de notre crawl : un ERR_NAME_NOT_RESOLVED est un site
qui n'existe plus, un ERR_TIMED_OUT peut être notre réseau ou notre concurrence.

Sortie : results/crawl_errors.json (familles, codes bruts, comparaison pilote)
et une liste d'échantillon pour inspection manuelle, tirée avec la graine de
config.yaml et donc reproductible.

Usage :
  python -m tm.crawl.errors --crawl data/raw/full --compare data/raw/pilot \
      --sample 100 --sample-out data/raw/error_sample_sites.txt
"""
import argparse
import random
import re
from collections import Counter

from tm.config import load_config, repo_path
from tm.io import iter_crawl_dir, write_result

NET_CODE = re.compile(r"net::(ERR_[A-Z0-9_]+)")

# Familles d'échec. Un code absent de cette table reste compté sous son nom brut
# dans "by_code" : rien n'est noyé dans un fourre-tout silencieux.
FAMILIES = {
  "dns": ["ERR_NAME_NOT_RESOLVED", "ERR_NAME_RESOLUTION_FAILED"],
  "connexion_refusee": ["ERR_CONNECTION_REFUSED"],
  "delai_reseau": ["ERR_CONNECTION_TIMED_OUT", "ERR_TIMED_OUT"],
  "connexion_coupee": ["ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED",
                       "ERR_CONNECTION_ABORTED", "ERR_EMPTY_RESPONSE",
                       "ERR_CONNECTION_FAILED", "ERR_SOCKET_NOT_CONNECTED"],
  "tls": ["ERR_CERT_COMMON_NAME_INVALID", "ERR_CERT_DATE_INVALID",
          "ERR_CERT_AUTHORITY_INVALID", "ERR_SSL_PROTOCOL_ERROR",
          "ERR_SSL_VERSION_OR_CIPHER_MISMATCH", "ERR_CERT_REVOKED",
          "ERR_SSL_UNRECOGNIZED_NAME_ALERT", "ERR_BAD_SSL_CLIENT_AUTH_CERT"],
  "reseau_inaccessible": ["ERR_ADDRESS_UNREACHABLE", "ERR_NETWORK_CHANGED",
                          "ERR_INTERNET_DISCONNECTED", "ERR_ADDRESS_INVALID"],
  "protocole": ["ERR_HTTP2_PROTOCOL_ERROR", "ERR_QUIC_PROTOCOL_ERROR",
                "ERR_INVALID_HTTP_RESPONSE", "ERR_TOO_MANY_REDIRECTS",
                "ERR_INVALID_REDIRECT", "ERR_CONTENT_DECODING_FAILED",
                "ERR_RESPONSE_HEADERS_TRUNCATED"],
  "bloque": ["ERR_BLOCKED_BY_CLIENT", "ERR_BLOCKED_BY_RESPONSE",
             "ERR_BLOCKED_BY_ORB", "ERR_UNSAFE_PORT"],
}
BY_CODE = {code: fam for fam, codes in FAMILIES.items() for code in codes}


def classify(error):
  """Famille d'un message d'erreur du crawler.

  "playwright_timeout" = le chargement a dépassé --timeout, "worker_timeout" =
  notre propre garde-fou côté crawler ; ces deux-là dépendent de nos réglages,
  pas du site, et ne doivent donc pas être comptés comme des échecs du site.
  """
  if not error:
    return "sans_message"
  m = NET_CODE.search(error)
  if m:
    return BY_CODE.get(m.group(1), f"autre:{m.group(1)}")
  if error == "trop long":
    return "worker_timeout"
  if "Timeout" in error:
    return "playwright_timeout"
  return "autre:sans_code"


def count_errors(records):
  """(compte par famille, compte par code brut, origines en statut error).

  Seul le statut "error" est analysé : un http_error a un code HTTP, pas un code
  réseau, et un timeout est déjà sa propre catégorie.
  """
  fams, codes, origins = Counter(), Counter(), []
  n_records = 0
  for r in records:
    n_records += 1
    if r.get("status") != "error":
      continue
    err = r.get("error") or ""
    fams[classify(err)] += 1
    m = NET_CODE.search(err)
    codes[m.group(1) if m else err[:60]] += 1
    origins.append(r["origin"])
  return fams, codes, origins, n_records


def summarize(fams, codes, n_errors, n_records):
  return {
    "n_records": n_records, "n_errors": n_errors,
    "error_rate": round(n_errors / max(1, n_records), 4),
    "by_family": {f: {"n": n, "share_of_errors": round(n / max(1, n_errors), 4)}
                  for f, n in fams.most_common()},
    "by_code": dict(codes.most_common(20)),
  }


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--crawl", nargs="+", default=["data/raw/full"])
  ap.add_argument("--compare", nargs="+", default=None, help="crawl de référence (pilote)")
  ap.add_argument("--sample", type=int, default=100)
  ap.add_argument("--sample-out", default="data/raw/error_sample_sites.txt")
  ap.add_argument("--results", default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)

  fams, codes, origins, n_rec = count_errors(iter_crawl_dir([repo_path(p) for p in a.crawl]))
  out = {"full": summarize(fams, codes, len(origins), n_rec)}

  if a.compare:
    pf, pc, po, pn = count_errors(iter_crawl_dir([repo_path(p) for p in a.compare]))
    out["pilot"] = summarize(pf, pc, len(po), pn)
    # Écart des parts : ce qui a changé en passant de 200 à 7 781 sites.
    out["share_delta_full_minus_pilot"] = {
      f: round(out["full"]["by_family"].get(f, {}).get("share_of_errors", 0.0)
               - out["pilot"]["by_family"].get(f, {}).get("share_of_errors", 0.0), 4)
      for f in sorted(set(fams) | set(pf))
    }

  # Échantillon reproductible : origines triées puis tirage avec la graine du projet.
  sample = sorted(origins)
  rng = random.Random(cfg["seed"])
  if len(sample) > a.sample:
    sample = sorted(rng.sample(sample, a.sample))
  sample_path = repo_path(a.sample_out)
  sample_path.parent.mkdir(parents=True, exist_ok=True)
  sample_path.write_text("\n".join(sample) + "\n", encoding="utf-8")
  out["sample"] = {"n": len(sample), "seed": cfg["seed"], "path": str(a.sample_out),
                   "crawled": False}

  write_result(repo_path(a.results or cfg["paths"]["results"]) / "crawl_errors.json", out, cfg)
  print(f"{len(origins)} erreurs sur {n_rec} sites")
  for f, v in out["full"]["by_family"].items():
    print(f"  {f:28s} {v['n']:5d}  {v['share_of_errors']:.1%}")
  if a.compare:
    print("écart de part avec le pilote :", out["share_delta_full_minus_pilot"])
  print(f"échantillon de {len(sample)} sites -> {a.sample_out} (non crawlé)")


if __name__ == "__main__":
  main()
