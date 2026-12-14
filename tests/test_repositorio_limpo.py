"""This repository is public: no exam, image, database or key may ever be in it."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
IGNORAR = {".git", ".venv", "__pycache__", ".pytest_cache", "build", "dist"}
PROIBIDAS = {".dcm", ".dicom", ".png", ".jpg", ".jpeg", ".zip", ".sqlite", ".db", ".eval", ".env", ".xlsx", ".docx", ".pdf"}
CHAVE = re.compile(r"sk-[A-Za-z0-9_-]{20,}|hf_[A-Za-z0-9]{20,}|_API_KEY\s*=\s*['\"]?[A-Za-z0-9_-]{16,}")


def arquivos():
    for p in RAIZ.rglob("*"):
        partes = set(p.relative_to(RAIZ).parts)
        if p.is_file() and not partes & IGNORAR and not any(x.endswith(".egg-info") for x in partes):
            yield p


def test_nenhum_arquivo_de_dado():
    achados = [str(p.relative_to(RAIZ)) for p in arquivos()
               if p.suffix.lower() in PROIBIDAS or p.name.startswith(".env")]
    assert achados == [], f"arquivos que não podem estar no repositório: {achados}"


def test_nenhuma_chave_no_texto():
    achados = []
    for p in arquivos():
        if p.suffix.lower() in {".py", ".md", ".toml", ".yaml", ".yml", ".txt", ".json", ".cfg"}:
            if CHAVE.search(p.read_text(encoding="utf-8", errors="replace")):
                achados.append(str(p.relative_to(RAIZ)))
    assert achados == [], f"parece haver chave em: {achados}"


def test_nenhuma_pasta_de_estudo():
    for nome in ("entrada", "saida", "estudos"):
        assert not (RAIZ / nome).exists(), f"a pasta {nome}/ não pode ficar dentro do repositório"
    assert not (RAIZ / "estudo.yaml").exists()


def _padroes_do_gitignore():
    linhas = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in linhas if l.strip() and not l.strip().startswith("#")]


def test_gitignore_nao_esconde_codigo():
    """A data folder ignored by bare name (`entrada/`) also hides a code folder of the same name: a clone would
    come without it. Data folders must be anchored at the root (`/entrada/`), and no ignored name may exist in the code."""
    nomes = {p.strip("/") for p in _padroes_do_gitignore() if not p.startswith("/") and "*" not in p}
    escondidos = [str(p.relative_to(RAIZ)) for base in ("src", "tests") for p in (RAIZ / base).rglob("*")
                  if p.name in nomes and "__pycache__" not in p.parts and not p.name.endswith(".egg-info")]
    assert escondidos == [], f"o .gitignore esconde código: {escondidos}"


def test_git_enxerga_todo_o_codigo():
    """Same check through git itself, when this is a git checkout."""
    import shutil
    import subprocess
    import pytest
    if not (RAIZ / ".git").exists() or shutil.which("git") is None:
        pytest.skip("não é um repositório git")
    codigo = [str(p.relative_to(RAIZ)).replace("\\", "/") for base in ("src", "tests") for p in (RAIZ / base).rglob("*.py")]
    r = subprocess.run(["git", "check-ignore", "--stdin"], input="\n".join(codigo), capture_output=True, text=True, cwd=RAIZ)
    assert r.stdout.strip() == "", f"arquivos de código ignorados pelo git: {r.stdout.split()}"
