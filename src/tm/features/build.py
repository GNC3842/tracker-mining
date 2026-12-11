"""Features par domaine pour RQ2. AUCUN accès aux labels (tests/test_leakage.py).

Trois familles, qui correspondent à trois intuitions différentes :

- COMPORTEMENT : à quoi ressemblent les requêtes du domaine ? Un traceur envoie
  surtout des images 1x1 et des requêtes XHR, pas des feuilles de style ; son URL
  contient souvent collect, pixel, sync, track.
- COOKIES : pose-t-il des cookies tiers, et de quelle durée ? Un cookie tiers de
  deux ans portant un identifiant est la technique de pistage classique.
- GRAPHE : où est-il dans le graphe d'inclusion ? Un traceur est souvent chargé
  par d'autres tiers plutôt que par le site, et termine la chaîne.

Sortie : interim/features.parquet (une ligne par domaine tiers).

Usage : python -m tm.features.build [--config config.yaml]
"""
import argparse
import re

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from tm.config import ensure_dir, load_config

# Types de ressources de CDP, regroupés. "Other" est le fourre-tout de Chromium,
# et c'est précisément là que tombent beaucoup de balises de mesure.
TYPES = ["Document", "Script", "Image", "XHR", "Fetch", "Stylesheet", "Font", "Other"]

# Marqueurs d'URL de collecte. Cherchés dans le CHEMIN et la REQUÊTE de l'URL,
# jamais dans le nom de domaine : sinon le modèle apprendrait le domaine lui-même,
# ce qui ne se généralise pas à un domaine inconnu.
URL_TOKENS = ["pixel", "collect", "track", "sync", "analytics", "beacon", "event",
              "impression", "adserv", "bid", "usersync", "match", "telemetry"]
TOKEN_RE = {t: re.compile(re.escape(t), re.I) for t in URL_TOKENS}


def url_tail(url):
  """Chemin + requête d'une URL, sans le schéma ni l'hôte."""
  i = url.find("://")
  if i == -1:
    return url
  j = url.find("/", i + 3)
  return url[j:] if j != -1 else ""


def request_features(requests):
  """Par domaine : répartition des types de ressources et marqueurs d'URL."""
  df = requests.copy()
  df["path_query"] = df["url"].map(url_tail)   # "tail" est déjà une méthode DataFrame
  g = df.groupby("domain")
  out = pd.DataFrame({"n_requests": g.size()})
  types = pd.crosstab(df.domain, df.type.where(df.type.isin(TYPES), "Other"))
  types = types.reindex(columns=TYPES, fill_value=0)
  out = out.join(types.div(types.sum(axis=1).replace(0, 1), axis=0)
                 .add_prefix("share_type_"))
  for t, rx in TOKEN_RE.items():
    hit = (df.assign(h=df["path_query"].str.contains(rx, regex=True, na=False))
           .groupby("domain").h.mean())
    out[f"url_{t}"] = hit
  return out.fillna(0.0)


def cookie_features(cookies, n_sites):
  """Par domaine : cookies tiers posés, durée de vie, part de sites concernés."""
  tp = cookies[cookies.is_third_party]
  g = tp.groupby("domain")
  out = pd.DataFrame({
    "n_cookies": g.size(),
    "n_sites_with_cookie": g.origin.nunique(),
    "cookie_ttl_max_days": g.ttl_days.max(),
    "cookie_ttl_median_days": g.ttl_days.median(),
    "share_http_only": g.http_only.mean(),
  })
  out["share_sites_with_cookie"] = out.n_sites_with_cookie / out.index.map(n_sites).astype(float)
  # Un cookie de plus de 180 jours est un identifiant persistant, pas une session.
  out["has_long_cookie"] = (out.cookie_ttl_max_days.fillna(0) >= 180).astype(float)
  return out.fillna(0.0)


def graph_features(ranks, site_domain):
  """Par domaine : position dans le graphe et profondeur d'apparition."""
  depth = site_domain.groupby("domain").min_depth.median().rename("median_depth")
  parents = site_domain.groupby("domain").origin.nunique().rename("n_sites_seen")
  out = ranks.set_index("domain")[
    ["n_sites", "fp_loads", "implicit_share", "pagerank_course", "pagerank_weighted",
     "pagerank_weighted_site",
     "authority", "hub", "in_w", "out_w", "in_deg", "out_deg"]].copy()
  out = out.join(depth).join(parents)
  out["is_sink"] = (out.out_deg == 0).astype(float)      # collecteur pur
  out["log_n_sites"] = np.log1p(out.n_sites)
  out["log_in_w"] = np.log1p(out.in_w)
  out["log_out_w"] = np.log1p(out.out_w)
  return out.fillna(0.0)


def build(requests, cookies, site_domain, ranks):
  """Table de features, une ligne par domaine de ranks."""
  n_sites = dict(zip(ranks.domain, ranks.n_sites))
  f = (graph_features(ranks, site_domain)
       .join(request_features(requests), how="left")
       .join(cookie_features(cookies, n_sites), how="left"))
  f = f.fillna(0.0).reset_index().rename(columns={"index": "domain"})
  return f


def feature_columns(df):
  """Colonnes numériques utilisables comme features (domaine exclu)."""
  return [c for c in df.columns if c != "domain" and pd.api.types.is_numeric_dtype(df[c])]


def main(argv=None):
  ap = argparse.ArgumentParser()
  ap.add_argument("--config", default=None)
  ap.add_argument("--interim", default=None)
  a = ap.parse_args(argv)
  cfg = load_config(a.config)
  interim = ensure_dir(a.interim or cfg["paths"]["interim"])

  req = pq.read_table(interim / "requests.parquet",
                      columns=["origin", "domain", "url", "type", "is_third_party"]).to_pandas()
  req = req[req.is_third_party]
  cookies = pq.read_table(interim / "cookies.parquet").to_pandas()
  sd = pq.read_table(interim / "site_domain.parquet",
                     columns=["origin", "domain", "min_depth"]).to_pandas()
  ranks = pq.read_table(interim / "ranks.parquet").to_pandas()

  f = build(req, cookies, sd, ranks)
  pq.write_table(pa.Table.from_pandas(f, preserve_index=False), interim / "features.parquet")
  print(f"{len(f)} domaines x {len(feature_columns(f))} features -> features.parquet")
  print(", ".join(feature_columns(f)[:12]), "...")


if __name__ == "__main__":
  main()
