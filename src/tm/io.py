"""Lecture des fichiers JSONL du crawler et écriture des résultats JSON."""
import gzip
import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def iter_jsonl(path):
  """Itère sur un .jsonl ou .jsonl.gz. Les lignes illisibles (crawl interrompu
  en pleine écriture) sont ignorées."""
  path = Path(path)
  opener = gzip.open if path.suffix == ".gz" else open
  with opener(path, "rt", encoding="utf-8") as fh:
    for line in fh:
      line = line.strip()
      if not line:
        continue
      try:
        yield json.loads(line)
      except json.JSONDecodeError:
        print(f"[iter_jsonl] ligne illisible ignorée dans {path.name}")


def iter_crawl_dir(paths):
  """Itère sur plusieurs fichiers ou dossiers de crawl, un enregistrement par site.
  Un site peut avoir été visité deux fois (2e passe sur les échecs) : on garde la
  visite qui a vu le plus de requêtes."""
  files = []
  for p in map(Path, paths):
    if p.is_dir():
      files += sorted(p.glob("*.jsonl")) + sorted(p.glob("*.jsonl.gz"))
    else:
      files.append(p)
  best = {}
  for f in files:
    for rec in iter_jsonl(f):
      origin = rec.get("origin")
      if not origin:
        continue
      prev = best.get(origin)
      if prev is None or len(rec.get("requests", [])) > len(prev.get("requests", [])):
        best[origin] = rec
  return best.values()


def _git(*args):
  """Sortie d'une commande git dans le dépôt, ou None si git échoue."""
  try:
    r = subprocess.run(["git", "-C", str(REPO_ROOT), *args],
                       capture_output=True, text=True, timeout=5)
  except (OSError, subprocess.SubprocessError):
    return None
  return r.stdout if r.returncode == 0 else None


# Chemins dont une modification rend un résultat irreproductible. results/ en est
# EXCLU : le pipeline y réécrit ses propres sorties, et la première étape rendrait
# "dirty" toutes les suivantes. Les fichiers non suivis par git ne comptent pas non
# plus, pour la même raison.
CODE_PATHS = ("src", "tests", "config.yaml", "Makefile", "pyproject.toml")


def git_commit(code_paths=CODE_PATHS):
  """Commit qui a produit un résultat, suffixé "-dirty" si le CODE a changé depuis.

  Le suffixe répond à une seule question : les chiffres de ce fichier
  sortent-ils du code de ce commit, ou d'un code modifié qu'on ne retrouvera
  pas ? Réécrire un JSON de résultats ne change pas la réponse, d'où
  l'exclusion de results/.
  "unknown" hors dépôt git (archive téléchargée, git absent).
  """
  head = _git("rev-parse", "HEAD")
  if head is None:
    return "unknown"
  clean = _git("diff-index", "--quiet", "HEAD", "--", *code_paths) is not None
  return head.strip() + ("" if clean else "-dirty")


def write_result(path, payload, cfg=None):
  """Écrit un JSON de résultat, avec le commit et la config qui l'ont produit."""
  path = Path(path)
  path.parent.mkdir(parents=True, exist_ok=True)
  doc = {"_meta": {"git_commit": git_commit(), "config": cfg or {}}, **payload}
  with open(path, "w", encoding="utf-8") as fh:
    json.dump(doc, fh, indent=2, ensure_ascii=False, default=str)
  return path
