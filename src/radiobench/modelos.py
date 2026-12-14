"""The models of a study: modelos.yaml, the API keys, and the lock on where exams may be sent."""
from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from radiobench.tela import ErroDeUso

ARQUIVO = "modelos.yaml"
MODELO_DO_ARQUIVO = """\
# Modelos deste estudo. Um bloco por modelo. Apague o # das linhas do exemplo e preencha.
# Qualquer servidor que fale o formato da API da OpenAI serve (vLLM, Ollama, OpenRouter e a maioria dos fornecedores).
# A chave NUNCA fica neste arquivo: aqui vai só o nome da variável de ambiente que guarda a chave.
# O passo a passo está em COMO_ADICIONAR_MODELO.md.

modelos:
#  - id: meu-modelo                       # um apelido curto, sem espaço
#    endereco: http://localhost:8000/v1   # onde o modelo atende
#    nome: nome-do-modelo-no-servidor
#    chave_env: MINHA_CHAVE               # opcional para modelo local sem chave
#    preco_entrada_usd_por_milhao: 0      # opcional: preço por milhão de tokens de entrada
#    preco_saida_usd_por_milhao: 0        # opcional: preço por milhão de tokens de saída
#    max_tokens_saida: 8192               # opcional: tamanho máximo da resposta
"""


@dataclass(frozen=True)
class Modelo:
    id: str
    endereco: str
    nome: str
    chave_env: str | None = None
    preco_entrada: float = 0.0  # US$ per million input tokens
    preco_saida: float = 0.0    # US$ per million output tokens
    max_tokens: int = 8192      # room for the answer; a cut-off answer is invalid and holds the exam

    def custo(self, tokens_entrada: int, tokens_saida: int) -> float:
        return (tokens_entrada * self.preco_entrada + tokens_saida * self.preco_saida) / 1e6


def escrever_modelo_do_arquivo(pasta: Path) -> None:
    if not (pasta / ARQUIVO).exists():
        (pasta / ARQUIVO).write_text(MODELO_DO_ARQUIVO, encoding="utf-8")


def carregar(pasta: Path) -> list[Modelo]:
    """Models configured for the study. An absent or empty file gives an empty list."""
    caminho = pasta / ARQUIVO
    if not caminho.is_file():
        return []
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ErroDeUso(f"o arquivo {ARQUIVO} está fora do formato ({str(e).splitlines()[0]}).",
                        "confira os espaços no começo das linhas; o exemplo está em COMO_ADICIONAR_MODELO.md.") from e
    itens = dados.get("modelos") if isinstance(dados, dict) else None
    if itens in (None, []):
        return []
    if not isinstance(itens, list) or not all(isinstance(i, dict) for i in itens):
        raise ErroDeUso(f"em {ARQUIVO}, `modelos` tem que ser uma lista de blocos começados por `- id:`.",
                        "veja o exemplo em COMO_ADICIONAR_MODELO.md.")
    modelos, problemas = [], []
    for n, item in enumerate(itens, 1):
        nome_bloco = str(item.get("id") or f"bloco {n}")
        for campo in ("id", "endereco", "nome"):
            if not str(item.get(campo) or "").strip():
                problemas.append(f"{nome_bloco}: falta `{campo}`")
        if item.get("id") and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", str(item["id"])):
            problemas.append(f"{nome_bloco}: o `id` só pode ter letras sem acento, números, ponto, hífen e sublinhado")
        if item.get("endereco") and not re.match(r"https?://", str(item["endereco"])):
            problemas.append(f"{nome_bloco}: o `endereco` tem que começar com http:// ou https://")
        if any(str(item.get(c) or "").lower().startswith(("sk-", "hf_")) for c in ("chave_env", "chave")) or "chave" in item:
            problemas.append(f"{nome_bloco}: parece haver uma chave escrita no arquivo. Use `chave_env` com o NOME "
                             "da variável de ambiente, e guarde a chave fora daqui")
        precos = []
        for campo in ("preco_entrada_usd_por_milhao", "preco_saida_usd_por_milhao"):
            try:
                precos.append(float(item.get(campo) or 0))
            except (TypeError, ValueError):
                problemas.append(f"{nome_bloco}: `{campo}` tem que ser um número")
                precos.append(0.0)
        if not any(p.startswith(nome_bloco + ":") for p in problemas):
            modelos.append(Modelo(str(item["id"]), str(item["endereco"]).rstrip("/"), str(item["nome"]),
                                  str(item["chave_env"]) if item.get("chave_env") else None, precos[0], precos[1],
                                  int(item.get("max_tokens_saida") or 8192)))
    repetidos = sorted({m.id for m in modelos if sum(x.id == m.id for x in modelos) > 1})
    problemas += [f"o id `{i}` aparece mais de uma vez" for i in repetidos]
    if problemas:
        raise ErroDeUso(f"o arquivo {ARQUIVO} tem problema: " + "; ".join(problemas) + ".",
                        f"corrija o {ARQUIVO} e rode `radiobench conferir` de novo.")
    return modelos


def _origem(endereco: str) -> tuple[str, str, int]:
    u = urlsplit(endereco)
    return (u.scheme.lower(), (u.hostname or "").lower(), u.port or (443 if u.scheme.lower() == "https" else 80))


def e_local(endereco: str) -> bool:
    """True for this machine and for private network addresses written as numbers."""
    host = _origem(endereco)[1]
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False  # a name: it may resolve to anywhere, so it has to be approved by name
    return ip.is_loopback or ip.is_private


def destino_permitido(endereco: str, destinos: list[str]) -> bool:
    """The lock of question 5: an exam only goes to this machine, a private address, or an approved address."""
    return e_local(endereco) or any(_origem(endereco) == _origem(d) for d in destinos)


def _env_do_estudo(pasta: Path) -> dict[str, str]:
    """KEY=value lines of an optional .env file in the study folder (never inside the repository)."""
    caminho = pasta / ".env"
    valores = {}
    if caminho.is_file():
        for linha in caminho.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in linha and not linha.lstrip().startswith("#"):
                k, v = linha.split("=", 1)
                valores[k.strip()] = v.strip().strip('"').strip("'")
    return valores


def chave_de(modelo: Modelo, pasta: Path) -> str | None:
    """The API key, from the environment or the study's .env. None when the model names one and it is missing."""
    if not modelo.chave_env:
        return "sem-chave"
    return os.environ.get(modelo.chave_env) or _env_do_estudo(pasta).get(modelo.chave_env) or None
