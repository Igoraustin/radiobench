"""Blind re-reading: a radiologist reads again, without seeing the original report or any model answer,
the exams where model and report disagree, mixed with a random sample of the exams where they agree.

    saida/releitura/lista.json       the exams to read, in random order. Made once; codes only, no reason given.
    saida/releitura/leituras.jsonl   one line per reading: the same form the model fills in.

Why the agreeing exams are mixed in: a list with only doubtful exams tells the reader that something is
wrong in every one of them. With controls in random order the reader cannot know why an exam is there.

The reader answers the same form as the model, and the answer is read by the same strict reader. So the
three opinions (report, model, re-reading) are compared code with code, with nobody interpreting text.
"""
from __future__ import annotations

import hashlib
import json
import random
from datetime import datetime, timezone
from pathlib import Path

from radiobench.estudo import Estudo
from radiobench.metodos import formulario
from radiobench.padrao import motor as P
from radiobench.tela import ErroDeUso

CONTROLES = 15  # agreeing exams drawn from each side (both say normal; both say finding)
LIBEROU_COM_ACHADO, RETEVE_SEM_ACHADO, FORA_DO_PADRAO = "liberou_com_achado", "reteve_sem_achado", "fora_do_padrao"
CONCORDA_NORMAL, CONCORDA_ACHADO, SEM_OPINIAO = "concorda_normal", "concorda_achado", "sem_opiniao"
DUVIDOSOS = (LIBEROU_COM_ACHADO, RETEVE_SEM_ACHADO, FORA_DO_PADRAO)
OPINOU = (formulario.DRAFT, "RETIDO", "INCERTO")  # an invalid answer or a failed call is not an opinion


def grupo(exame: str, julgados: dict[str, dict], ref: dict) -> str:
    """Why an exam would be read again, looking at every model. Doubt wins over agreement."""
    positivo = ref[exame]["positivo"]
    estados = [j[exame]["estado"] for j in julgados.values() if exame in j and j[exame]["estado"] in OPINOU]
    if positivo and formulario.DRAFT in estados:
        return LIBEROU_COM_ACHADO
    if not positivo and any(e != formulario.DRAFT for e in estados):
        return RETEVE_SEM_ACHADO
    if "fora_do_padrao" in ref[exame]["achados"]:
        return FORA_DO_PADRAO
    if not estados:
        return SEM_OPINIAO
    return CONCORDA_ACHADO if positivo else CONCORDA_NORMAL


def escolher(julgados: dict[str, dict], ref: dict, exames: list[str], semente: str, controles: int = CONTROLES) -> list[str]:
    """Every doubtful exam plus up to `controles` agreeing exams from each side, in random order.
    The same study always gives the same list."""
    grupos = {e: grupo(e, julgados, ref) for e in sorted(exames) if e in ref}
    sorteio = random.Random(int(hashlib.sha256(f"releitura|{semente}".encode("utf-8")).hexdigest()[:16], 16))
    lista = [e for e, g in grupos.items() if g in DUVIDOSOS]
    for lado in (CONCORDA_NORMAL, CONCORDA_ACHADO):
        candidatos = [e for e, g in grupos.items() if g == lado]
        lista += sorteio.sample(candidatos, min(controles, len(candidatos)))
    sorteio.shuffle(lista)
    return lista


def _pasta(estudo: Estudo) -> Path:
    return estudo.saida / "releitura"


def ler_lista(estudo: Estudo) -> list[str] | None:
    caminho = _pasta(estudo) / "lista.json"
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))["exames"] if caminho.is_file() else None
    except (json.JSONDecodeError, KeyError):
        raise ErroDeUso("o arquivo saida/releitura/lista.json está ilegível.",
                        "recupere o arquivo de uma cópia. Ele não pode ser refeito sem mudar a ordem dos casos.") from None


def criar_lista(estudo: Estudo, julgados: dict[str, dict], ref: dict, exames: list[str]) -> tuple[list[str], bool]:
    """(list, was it created now?). The list is made once and never changes: the reader's order is part of
    the blinding. It stores codes only, never the reason an exam is in it."""
    existente = ler_lista(estudo)
    if existente is not None:
        return existente, False
    lista = escolher(julgados, ref, exames, estudo.hash)
    if not lista:
        raise ErroDeUso("não há exames para reler.", "a lista é feita depois que os modelos rodaram: `radiobench rodar`.")
    _pasta(estudo).mkdir(parents=True, exist_ok=True)
    (_pasta(estudo) / "lista.json").write_text(json.dumps(
        {"criada_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "exames": lista}, indent=1), encoding="utf-8")
    return lista, True


def leituras(estudo: Estudo) -> dict[str, dict]:
    """{exam: last reading stored}. A later reading of the same exam replaces the earlier one."""
    caminho, saida = _pasta(estudo) / "leituras.jsonl", {}
    if caminho.is_file():
        for linha in caminho.read_text(encoding="utf-8").splitlines():
            if linha.strip():
                d = json.loads(linha)
                saida[d["exame"]] = d
    return saida


def gravar_leitura(estudo: Estudo, padrao: dict, exame: str, resposta: dict) -> list[str]:
    """Store one reading if it is a valid form. Returns the problems found (empty when stored)."""
    lista = ler_lista(estudo) or []
    if exame not in lista:
        return ["este exame não está na lista de releitura"]
    lida = P.ler_resposta(padrao, resposta)
    if lida["problemas"]:
        return lida["problemas"]
    _pasta(estudo).mkdir(parents=True, exist_ok=True)
    with open(_pasta(estudo) / "leituras.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"exame": exame, "resposta": resposta, "padrao": padrao.get("_resumo", {}).get("hash"),
                            "quando": datetime.now(timezone.utc).isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
    return []


def proximo(estudo: Estudo) -> tuple[str | None, int, int]:
    """(next exam to read or None, how many read, how many in the list)."""
    lista, feitas = ler_lista(estudo) or [], leituras(estudo)
    lidos = [e for e in lista if e in feitas]
    return next((e for e in lista if e not in feitas), None), len(lidos), len(lista)


def achados_da_releitura(estudo: Estudo, padrao: dict) -> dict[str, bool]:
    """{exam: did the re-reading see something that holds the exam, under the policy in `padrao`?}
    An uncertain section holds, as it does for a model. Readings made for another standard are left out."""
    h, saida = padrao.get("_resumo", {}).get("hash"), {}
    for exame, d in leituras(estudo).items():
        if d.get("padrao") != h:
            continue
        lida = P.ler_resposta(padrao, d["resposta"])
        if not lida["problemas"]:
            saida[exame] = P.decisao(padrao, lida)["retido"]
    return saida


SITUACOES = [  # (key, model released?, report has a finding?, text)
    ("liberou_laudo_achado", True, True, "Modelo liberou, laudo com achado"),
    ("reteve_laudo_normal", False, False, "Modelo reteve, laudo normal"),
    ("liberou_laudo_normal", True, False, "Modelo liberou, laudo normal (controle)"),
    ("reteve_laudo_achado", False, True, "Modelo reteve, laudo com achado (controle)"),
]


def contar(julgados_do_modelo: dict[str, dict], ref: dict, relidos: dict[str, bool], exames: list[str]) -> dict:
    """For one model, on the exams read again: in each situation, how often the re-reading saw a finding."""
    saida = {chave: {"relidos": 0, "viu_achado": 0, "exames_com_achado": []} for chave, *_ in SITUACOES}
    for e in exames:
        j = julgados_do_modelo.get(e)
        if e not in relidos or e not in ref or j is None or j["estado"] not in OPINOU:
            continue
        liberou, positivo = j["estado"] == formulario.DRAFT, ref[e]["positivo"]
        chave = next(c for c, lib, pos, _ in SITUACOES if lib == liberou and pos == positivo)
        saida[chave]["relidos"] += 1
        if relidos[e]:
            saida[chave]["viu_achado"] += 1
            saida[chave]["exames_com_achado"].append(e)
    return saida
