"""Classement des échecs du crawl, sur des messages écrits à la main."""
from tm.crawl.errors import classify, count_errors, summarize

CAS = [
  ("Page.goto: net::ERR_NAME_NOT_RESOLVED at https://x.vn/", "dns"),
  ("Page.goto: net::ERR_CONNECTION_REFUSED at https://x.vn/", "connexion_refusee"),
  ("Page.goto: net::ERR_CONNECTION_TIMED_OUT at https://x.vn/", "delai_reseau"),
  ("Page.goto: net::ERR_TIMED_OUT at https://x.vn/", "delai_reseau"),
  ("Page.goto: net::ERR_CONNECTION_RESET at https://x.vn/", "connexion_coupee"),
  ("Page.goto: net::ERR_CERT_DATE_INVALID at https://x.vn/", "tls"),
  ("Page.goto: net::ERR_HTTP2_PROTOCOL_ERROR at https://x.vn/", "protocole"),
  ("Page.goto: net::ERR_ADDRESS_UNREACHABLE at https://x.vn/", "reseau_inaccessible"),
  ("Page.goto: net::ERR_BLOCKED_BY_CLIENT at https://x.vn/", "bloque"),
  # Un code inconnu garde son nom : il ne disparaît pas dans un fourre-tout.
  ("Page.goto: net::ERR_INVENTE_XYZ at https://x.vn/", "autre:ERR_INVENTE_XYZ"),
  # Ces deux-là viennent de nos réglages, pas du site.
  ("Timeout 30000ms exceeded.", "playwright_timeout"),
  ("trop long", "worker_timeout"),
  ("", "sans_message"),
  (None, "sans_message"),
]


def test_classify():
  for msg, attendu in CAS:
    assert classify(msg) == attendu, msg


def test_count_errors_ignore_les_autres_statuts():
  recs = [
    {"origin": "https://a.vn", "status": "error", "error": "net::ERR_NAME_NOT_RESOLVED"},
    {"origin": "https://b.vn", "status": "error", "error": "net::ERR_NAME_NOT_RESOLVED"},
    {"origin": "https://c.vn", "status": "error", "error": "net::ERR_CONNECTION_REFUSED"},
    {"origin": "https://d.vn", "status": "ok", "error": None},
    {"origin": "https://e.vn", "status": "http_error", "error": "HTTP 403"},
    {"origin": "https://f.vn", "status": "timeout", "error": "Timeout 30000ms exceeded."},
  ]
  fams, codes, origins, n = count_errors(recs)
  assert n == 6                                    # 6 sites lus
  assert len(origins) == 3                         # 3 en statut error
  assert fams == {"dns": 2, "connexion_refusee": 1}
  assert codes == {"ERR_NAME_NOT_RESOLVED": 2, "ERR_CONNECTION_REFUSED": 1}

  s = summarize(fams, codes, len(origins), n)
  assert s["error_rate"] == 0.5                    # 3 / 6
  assert s["by_family"]["dns"]["share_of_errors"] == 0.6667   # 2 / 3, arrondi à 4
