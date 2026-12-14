"""The form method: the model fills in the standard's form for each exam, in N independent rounds.

The decision is fail-safe. An exam goes to DRAFT only with positive proof: one valid answer for every
planned round, and every one of them clean. A round that failed, came back empty, was invalid or is
simply missing can never count as "clean"; it holds the exam under a state of its own.
"""
from __future__ import annotations

from pathlib import Path

from radiobench.execucao.motor import ERRO_API, OK, SEM_RESPOSTA, VAZIA, Pedido
from radiobench.padrao import motor as P

NOME = "formulario"
RODADAS = 2

# state of one round
ELEGIVEL, RETIDO, INCERTO, INVALIDA, FALHOU = "elegivel", "retido", "incerto", "invalida", "falhou"
# state of the exam
DRAFT = "DRAFT"
ESTADOS = [DRAFT, "RETIDO", "INCERTO", "INVALIDA", "ERRO_API"]
DO_EXAME = {RETIDO: "RETIDO", INCERTO: "INCERTO", INVALIDA: "INVALIDA", FALHOU: "ERRO_API"}


def pedido(padrao: dict, exame: str, imagem: Path) -> Pedido:
    return Pedido(exame, P.prompt(padrao), [imagem])


def julgar_rodada(padrao: dict, estado_da_chamada: str, texto: str) -> dict:
    """One round: its state, the choices read and the reasons. `padrao` already carries the policy in force."""
    if estado_da_chamada in (ERRO_API, SEM_RESPOSTA):
        return {"estado": FALHOU, "motivos": ["a chamada ao modelo falhou"], "escolhas": {}}
    if estado_da_chamada == VAZIA or not (texto or "").strip():
        return {"estado": INVALIDA, "motivos": ["resposta vazia"], "escolhas": {}}
    assert estado_da_chamada == OK
    lida = P.ler_texto(padrao, texto)
    if lida["problemas"]:
        return {"estado": INVALIDA, "motivos": lida["problemas"], "escolhas": {}}
    decisao = P.decisao(padrao, lida)
    if not decisao["retido"]:
        return {"estado": ELEGIVEL, "motivos": [], "escolhas": lida["escolhas"]}
    so_incerto = all(m.endswith(": incerto") for m in decisao["motivos"])
    return {"estado": INCERTO if so_incerto else RETIDO, "motivos": decisao["motivos"], "escolhas": lida["escolhas"]}


def julgar_exame(padrao: dict, rodadas: list[dict | None], planejadas: int = RODADAS) -> dict:
    """The exam, from its rounds (index 0 = round 1; None = no answer stored for that round).

    DRAFT only when exactly `planejadas` rounds exist and all are clean. Otherwise the state is the most
    informative reason found, in this order: a finding, an uncertain section, an invalid answer, a failed call.
    """
    julgadas = [julgar_rodada(padrao, r["estado"], r.get("texto", "")) if r else
                {"estado": FALHOU, "motivos": ["sem resposta guardada"], "escolhas": {}} for r in rodadas]
    julgadas += [{"estado": FALHOU, "motivos": ["rodada não feita"], "escolhas": {}}] * (planejadas - len(julgadas))
    estados = [j["estado"] for j in julgadas]
    if len(rodadas) == planejadas and all(e == ELEGIVEL for e in estados):
        estado = DRAFT
    else:
        estado = next(DO_EXAME[e] for e in (RETIDO, INCERTO, INVALIDA, FALHOU) if e in estados)
    pre_laudo = None
    if estado == DRAFT:
        # round 1 writes the text; chronic lines seen in any round are added (they can only add)
        cronicos: dict = {}
        for j in julgadas[1:]:
            for sid, picks in j["escolhas"].items():
                opcoes = {o["id"]: o for s in padrao["secoes"] if s["id"] == sid for o in s["opcoes"]}
                novos = [x for x in picks if opcoes[x[0]].get("cronico")]
                if novos:
                    cronicos.setdefault(sid, [])
                    cronicos[sid] += [x for x in novos if x not in cronicos[sid]]
        pre_laudo = P.montar_laudo(padrao, P.combinar(padrao, julgadas[0]["escolhas"], cronicos))["texto"]
    return {"estado": estado, "rodadas": estados, "motivos": [m for j in julgadas for m in j["motivos"]],
            "escolhas": [j["escolhas"] for j in julgadas], "pre_laudo": pre_laudo,
            "mudou_entre_rodadas": len({e == ELEGIVEL for e in estados}) > 1}
