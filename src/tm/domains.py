"""Domains normalization and registrable domain extraction.
  https://a.b.example.co.uk/x  ->  example.co.uk
"""
from __future__ import annotations

import ipaddress
from functools import lru_cache
from typing import Container
from urllib.parse import urlsplit

import tldextract

_EXTRACT = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)


def host_of(url):
  if url.startswith("blob:"):
    url = url[5:]
  if "://" not in url:
    return ""
  try:
    h = urlsplit(url).hostname
  except ValueError:
    return ""
  return h.rstrip(".") if h else ""


@lru_cache(maxsize=1_000_000)
def _reg_host(host):
  """Domaine enregistrable d'un hôte, ou "" s'il ne désigne pas un tiers sur Internet.

  - IP publique : gardée telle quelle (certains traceurs sont servis par IP).
  - IP de boucle locale, privée, lien-local, réservée : "" (machine de l'utilisateur
    ou réseau local, jamais un tiers).
  - Hôte sans suffixe public (localhost, intranet, imprimante.local) : "".
  """
  if not host:
    return ""
  try:
    ip = ipaddress.ip_address(host)
  except ValueError:
    ip = None
  if ip is not None:
    return "" if not ip.is_global else host
  e = _EXTRACT(host)
  if not e.suffix:
    return ""
  return e.top_domain_under_public_suffix or host


def reg(url_or_host):
  if not url_or_host:
    return ""
  if "://" not in url_or_host:
    scheme = url_or_host.split(":", 1)[0]
    if ":" in url_or_host and "." not in scheme:
      return ""
  h = host_of(url_or_host) if "://" in url_or_host else url_or_host.lower().lstrip(".")
  return _reg_host(h)


def is_http(url):
  return url.startswith(("http://", "https://"))


def lookup_suffix(host_or_dom, table):
  parts = host_or_dom.split(".")
  for i in range(len(parts) - 1):
    key = ".".join(parts[i:])
    if key in table:
      return key
  return None

_EXTRACT_ICANN = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=False)


@lru_cache(maxsize=1_000_000)
def under_private_suffix(domain):
  """True si le domaine est enregistré sous un suffixe de la section PRIVÉE de la PSL.

  La section privée liste les services où chaque client reçoit son propre
  sous-domaine : cloudfront.net, s3.amazonaws.com, github.io, blogspot.com…
  Un domaine qui en dépend n'appartient pas à l'entreprise qui tient le service,
  c'est un client. Les regrouper par "propriétaire" n'a donc pas de sens.

  Critère : le domaine enregistrable change selon qu'on inclut ou non la section
  privée. d1rao.cloudfront.net -> cloudfront.net sans elle, lui-même avec elle.
  """
  if not domain:
    return False
  with_private = _EXTRACT(domain).top_domain_under_public_suffix or domain
  icann_only = _EXTRACT_ICANN(domain).top_domain_under_public_suffix or domain
  return with_private != icann_only
