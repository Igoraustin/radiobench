"""A study: one folder with estudo.yaml (locked by hash), entrada/ and saida/.

The answers given in `radiobench novo-estudo` are locked before any model runs. Editing estudo.yaml
afterwards is detected, so the rules of a study cannot change after its results are known.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from radiobench.tela import ErroDeUso

ARQUIVO = "estudo.yaml"
PROTOCOLO = "protocolo.md"
VERSAO = 1

TESTES = {
    "triagem": "Triagem: o modelo separa o exame normal do alterado?",
    "pre_laudo": "Pré-laudo: o texto do modelo bate com o laudo?",
    "comparacao": "Comparação: modelo A contra modelo B, nos mesmos exames",
    "estabilidade": "Estabilidade: o modelo muda de resposta sozinho?",
}
REFERENCIAS = {
    "laudo_original": "O laudo original do serviço",
    "leitura_cega": "Leitura cega de um radiologista",
    "as_duas": "As duas",
}
PADRAO = {
    "nome": "meu-estudo",
    "exame": "RX de tórax",
    "incidencia": "PA",
    "testes": ["triagem", "pre_laudo"],
    "referencia": "laudo_original",
    "risco_maximo_pct": 3.0,
    "teste_pct": 30,
    "destinos_permitidos": [],
    "teto_custo_usd": 20.0,
}


def canonico(dados: dict) -> str:
    return json.dumps(dados, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def hash_de(dados: dict) -> str:
    return hashlib.sha256(canonico(dados).encode("utf-8")).hexdigest()


def validar(dados: dict) -> list[str]:
    """Problems in the answers, in plain Portuguese. Empty list means valid."""
    p = []
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}", str(dados.get("nome", ""))):
        p.append("o nome do estudo só pode ter letras sem acento, números, hífen e sublinhado (ex.: rx-torax-01)")
    testes = dados.get("testes") or []
    if not testes:
        p.append("escolha pelo menos um teste")
    p += [f"teste desconhecido: {t}" for t in testes if t not in TESTES]
    if dados.get("referencia") not in REFERENCIAS:
        p.append(f"referência desconhecida: {dados.get('referencia')}")
    try:
        if not 0 < float(dados.get("risco_maximo_pct")) <= 50:
            p.append("o risco máximo tem que ficar entre 0 e 50 (em %)")
    except (TypeError, ValueError):
        p.append("o risco máximo tem que ser um número (em %)")
    try:
        if not 0 <= int(dados.get("teste_pct")) <= 90:
            p.append("a parte de teste tem que ficar entre 0 e 90 (em %)")
    except (TypeError, ValueError):
        p.append("a parte de teste tem que ser um número inteiro (em %)")
    try:
        if float(dados.get("teto_custo_usd")) < 0:
            p.append("o teto de custo não pode ser negativo")
    except (TypeError, ValueError):
        p.append("o teto de custo tem que ser um número (em US$)")
    for d in dados.get("destinos_permitidos") or []:
        if not re.match(r"https?://", str(d)):
            p.append(f"endereço de API tem que começar com http:// ou https:// ({d})")
    return p


@dataclass
class Estudo:
    pasta: Path
    dados: dict
    hash: str

    @property
    def nome(self) -> str:
        return self.dados["nome"]

    @property
    def entrada(self) -> Path:
        return self.pasta / "entrada"

    @property
    def saida(self) -> Path:
        return self.pasta / "saida"


def existe(pasta: Path) -> bool:
    return (pasta / ARQUIVO).is_file()


def _trava(pasta: Path) -> Path:
    return pasta / "saida" / "trava.json"


def repositorio_acima(pasta: Path) -> Path | None:
    """The git repository this folder is inside of, if any (the folder itself or any parent holding `.git`)."""
    pasta = Path(pasta).resolve()
    return next((p for p in (pasta, *pasta.parents) if (p / ".git").exists()), None)


def criar(pasta: Path, respostas: dict, *, refazer: bool = False) -> Estudo:
    """Write estudo.yaml, protocolo.md and the lock. Refuses to overwrite a study unless `refazer`.
    Refuses a folder inside a git repository: a study holds exams and report text, which must never be committed."""
    repo = repositorio_acima(pasta)
    if repo is not None:
        raise ErroDeUso(f"esta pasta fica dentro de um repositório git ({repo}).",
                        "um estudo guarda exames e texto de laudo, que não podem ir para um repositório. "
                        "Crie a pasta do estudo em outro lugar, fora de qualquer repositório.")
    dados = {"versao": VERSAO, **{k: respostas.get(k, v) for k, v in PADRAO.items()}}
    problemas = validar(dados)
    if problemas:
        raise ErroDeUso("as respostas do estudo têm problema: " + "; ".join(problemas),
                        "rode `radiobench novo-estudo` de novo e corrija a resposta.")
    if existe(pasta):
        if not refazer:
            raise ErroDeUso("já existe um estudo travado nesta pasta.",
                            "para outro estudo, use outra pasta. Para refazer as respostas deste, antes de rodar "
                            "qualquer modelo, use `radiobench novo-estudo --refazer`.")
        if (pasta / "saida" / "execucao").exists():
            raise ErroDeUso("este estudo já rodou modelos, então as respostas não podem mais mudar.",
                            "crie um estudo novo em outra pasta.")
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "entrada" / "exames").mkdir(parents=True, exist_ok=True)
    (pasta / "saida").mkdir(exist_ok=True)
    h = hash_de(dados)
    (pasta / ARQUIVO).write_text(
        "# Respostas do estudo. Não edite: o arquivo é travado. Para mudar, crie um estudo novo.\n"
        + yaml.safe_dump(dados, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _trava(pasta).write_text(json.dumps(
        {"hash": h, "travado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2), encoding="utf-8")
    (pasta / PROTOCOLO).write_text(protocolo(dados, h), encoding="utf-8")
    return Estudo(pasta, dados, h)


def carregar(pasta: Path) -> Estudo:
    """Load the study of a folder and check that it was not edited after being locked."""
    if not existe(pasta):
        raise ErroDeUso(f"não há estudo nesta pasta ({pasta}).",
                        "entre na pasta do estudo, ou crie uma pasta nova e rode `radiobench novo-estudo`.")
    try:
        dados = yaml.safe_load((pasta / ARQUIVO).read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ErroDeUso(f"o arquivo {ARQUIVO} está ilegível ({e}).",
                        "rode `radiobench novo-estudo --refazer` para gravá-lo de novo.") from e
    if not isinstance(dados, dict):
        raise ErroDeUso(f"o arquivo {ARQUIVO} está vazio ou fora do formato.",
                        "rode `radiobench novo-estudo --refazer` para gravá-lo de novo.")
    if not _trava(pasta).is_file():
        raise ErroDeUso("este estudo não tem trava: o arquivo estudo.yaml não foi criado pelo RadioBench.",
                        "rode `radiobench novo-estudo --refazer` para criar o estudo do jeito certo.")
    travado = json.loads(_trava(pasta).read_text(encoding="utf-8")).get("hash")
    h = hash_de(dados)
    if h != travado:
        raise ErroDeUso("o arquivo estudo.yaml foi alterado depois de travado.",
                        "desfaça a alteração, ou crie um estudo novo em outra pasta. As regras de um estudo não "
                        "mudam depois de definidas.")
    return Estudo(pasta, dados, h)


def protocolo(dados: dict, h: str) -> str:
    """The study in plain words, for the radiologist, the meeting and the paper."""
    destinos = dados["destinos_permitidos"]
    linhas = [
        f"# Protocolo do estudo {dados['nome']}",
        "",
        "Gerado pelo RadioBench a partir das respostas dadas antes de qualquer modelo rodar.",
        "",
        f"- **Exame:** {dados['exame']}, incidência {dados['incidencia']}.",
        "- **Testes:** " + "; ".join(TESTES[t] for t in dados["testes"]) + ".",
        f"- **Referência:** {REFERENCIAS[dados['referencia']].lower()}."
        + (" Com o laudo original como referência, o resultado mede concordância com o laudo, não acurácia."
           if dados["referencia"] == "laudo_original" else
           " A leitura cega é feita com `radiobench releitura`, depois de rodar os modelos: um radiologista relê, sem ver o laudo "
           "nem a resposta do modelo, os exames em que os dois discordam e uma amostra dos demais."),
        f"- **Risco máximo aceito** entre os exames liberados para pré-laudo: {dados['risco_maximo_pct']:g}%.",
        f"- **Ajuste e teste:** {dados['teste_pct']}% dos pacientes ficam reservados para o teste final; "
        "a divisão é por paciente.",
        "- **Para onde os exames podem ir:** "
        + ("só modelos que rodam nesta máquina ou nesta rede." if not destinos
           else "só para estes endereços: " + ", ".join(destinos) + "."),
        f"- **Teto de custo:** US$ {dados['teto_custo_usd']:g}.",
        "",
        f"Trava do estudo (hash): `{h}`",
        "",
        "O radiologista sempre assina o laudo. Este estudo avalia modelos; não é um produto médico.",
        "",
    ]
    return "\n".join(linhas)
