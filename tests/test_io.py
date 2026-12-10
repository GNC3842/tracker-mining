"""write_result : tout résultat doit être traçable jusqu'au commit qui l'a produit."""
import json
import subprocess

from tm.io import git_commit, write_result


def test_write_result_ecrit_meta_commit_et_config(tmp_path):
  out = write_result(tmp_path / "sub" / "r.json", {"ari": 0.5}, {"seed": 42})
  doc = json.loads(out.read_text(encoding="utf-8"))
  assert doc["ari"] == 0.5
  assert doc["_meta"]["config"] == {"seed": 42}
  assert doc["_meta"]["git_commit"] == git_commit()


def test_git_commit_est_le_head_du_depot():
  got = git_commit()
  head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
  if head.returncode != 0:            # pas un dépôt git : seul "unknown" est valide
    assert got == "unknown"
    return
  assert got.startswith(head.stdout.strip())
  # Le suffixe "-dirty" est le seul ajout autorisé au hash.
  assert got[40:] in ("", "-dirty")


def test_git_commit_hors_depot(tmp_path, monkeypatch):
  """Sans dépôt git, pas de plantage : "unknown"."""
  monkeypatch.setattr("tm.io.REPO_ROOT", tmp_path)
  assert git_commit() == "unknown"
