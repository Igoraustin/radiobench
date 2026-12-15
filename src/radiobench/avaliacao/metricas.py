"""Judge stored answers against the reference. Calls no model: everything here is recomputed from what
is already saved, so a new policy or a new metric costs nothing.

The reference is the institution's original report, read through the standard. Against a report the
numbers measure agreement with the report, not diagnostic accuracy.

Vocabulary:
  cobertura (coverage)  share of exams that go to DRAFT;
  risco (risk)          among the exams sent to DRAFT, the share whose report has a finding that should
                        have held them;
  positivo              exam whose original report has a finding that holds the exam under the policy.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math

from radiobench.estudo import Estudo
from radiobench.metodos import formulario
from radiobench.padrao import motor as P


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson interval for k successes in n, as fractions. None when n is 0."""
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / d
    meio = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centro - meio), min(1.0, centro + meio)


def taxa(k: int, n: int) -> dict:
    """A proportion with its interval. `valor` is None when there is nothing to divide by."""
    ic = wilson(k, n)
    return {"k": k, "n": n, "valor": k / n if n else None, "ic": list(ic) if ic else None}


def mcnemar_exato(b: int, c: int) -> float | None:
    """Two-sided exact McNemar p-value for b and c discordant pairs. None when there is no discordant pair."""
    n = b + c
    if n == 0:
        return None
    cauda = sum(math.comb(n, i) for i in range(0, min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * cauda)


def referencia(padrao: dict, laudos: dict[str, list[str]]) -> dict[str, dict]:
    """Each exam's original report read through the standard (`padrao` already carries the policy)."""
    barra = {(s["id"], o["id"]) for s in padrao["secoes"] for o in s["opcoes"] if o.get("barra")}
    outros_barram = bool(padrao.get("outros_achados", {}).get("barra", True))
    ref = {}
    for exame, linhas in laudos.items():
        escolhas, sobra = P.laudo_para_escolhas(padrao, linhas)
        achados = sorted({f"{sid}.{oid}" for sid, picks in escolhas.items() for oid, _ in picks if (sid, oid) in barra})
        if sobra and outros_barram:
            achados.append("fora_do_padrao")
        completas = {**escolhas, **{s["id"]: [] for s in padrao["secoes"]
                                    if s["id"] not in escolhas and not s.get("obrigatoria", True)}}
        ref[exame] = {"positivo": bool(achados), "achados": achados, "escolhas": escolhas,
                      "texto": P.montar_laudo(padrao, completas)["texto"] if not sobra else None}
    return ref


def conjuntos(estudo: Estudo, exames: list[str], pacientes: dict[str, str | None]) -> dict[str, str]:
    """{exam: "ajuste" | "teste"}, split by patient when the patient is known, otherwise by exam.
    The same study always gives the same split."""
    pct = int(estudo.dados["teste_pct"])
    saida = {}
    for e in exames:
        chave = pacientes.get(e) or f"exame:{e}"
        n = int(hashlib.sha256(f"{estudo.hash}|{chave}".encode("utf-8")).hexdigest()[:8], 16) % 100
        saida[e] = "teste" if n < pct else "ajuste"
    return saida


def julgar_modelo(padrao: dict, modelo: str, exames: list[str], guardadas: dict, aceita=None) -> dict[str, dict]:
    """{exam: judgement} for one model, from the stored answers. `aceita(exam, line)` says whether a stored
    line is the answer to what would be asked today; a line that is not counts as no answer at all."""
    h = padrao.get("_resumo", {}).get("hash")
    saida = {}
    for e in exames:
        rodadas = []
        for n in range(1, formulario.RODADAS + 1):
            d = guardadas.get((modelo, e, n))
            rodadas.append(d if d and d.get("padrao") == h and (aceita is None or aceita(e, d)) else None)
        saida[e] = formulario.julgar_exame(padrao, rodadas)
    return saida


def texto_mais_comum(ref: dict[str, dict], exames: list[str]) -> str | None:
    """The most frequent whole report text among these exams (ties: the first in exam order). None when no
    report is fully inside the standard."""
    textos = collections.Counter(ref[e]["texto"] for e in sorted(exames) if e in ref and ref[e]["texto"])
    return textos.most_common(1)[0][0] if textos else None


def medir(julgados: dict[str, dict], ref: dict[str, dict], exames: list[str], texto_fixo: str | None = None) -> dict:
    """Every number of the panel for one model on one set of exams. `texto_fixo` is the fixed text the
    model's pre-report is compared with; it is chosen outside, in the tuning set, so that in the test set
    it is a text decided before seeing the test reports. Without it that comparison does not apply."""
    ex = [e for e in exames if e in julgados and e in ref]
    draft = [e for e in ex if julgados[e]["estado"] == formulario.DRAFT]
    pos = [e for e in ex if ref[e]["positivo"]]
    neg = [e for e in ex if not ref[e]["positivo"]]
    retidos_pos = [e for e in pos if e not in draft]
    liberados_neg = [e for e in neg if e in draft]
    perdidos = sorted(e for e in pos if e in draft)
    respondidos = [e for e in ex if julgados[e]["estado"] in (formulario.DRAFT, "RETIDO", "INCERTO")]

    # text of the pre-report, in the exams sent to DRAFT whose original report is fully inside the standard
    com_texto = [e for e in draft if ref[e]["texto"]]
    identicos = sum(julgados[e]["pre_laudo"] == ref[e]["texto"] for e in com_texto)

    por_achado = {}
    for achado in sorted({a for e in pos for a in ref[e]["achados"]}):
        quem = [e for e in pos if achado in ref[e]["achados"]]
        descreveu = 0
        if achado != "fora_do_padrao":
            sid, oid = achado.split(".", 1)
            descreveu = sum(any(oid in [o for o, _ in rod.get(sid, [])] for rod in julgados[e]["escolhas"]) for e in quem)
        por_achado[achado] = {"exames": len(quem), "encaminhou_certo": sum(e not in draft for e in quem),
                              "descreveu_certo": descreveu if achado != "fora_do_padrao" else None}

    return {
        "exames": len(ex),
        "estados": {s: sum(julgados[e]["estado"] == s for e in ex) for s in formulario.ESTADOS},
        "cobertura": taxa(len(draft), len(ex)),
        "risco": taxa(len(perdidos), len(draft)),
        "sensibilidade": taxa(len(retidos_pos), len(pos)),
        "especificidade": taxa(len(liberados_neg), len(neg)),
        "vpn": taxa(len(draft) - len(perdidos), len(draft)),
        "vpp": taxa(len(retidos_pos), len(ex) - len(draft)),
        "perdidos": perdidos,
        "respondidos": len(respondidos),
        "sensibilidade_so_respondidos": taxa(sum(e in respondidos for e in retidos_pos), sum(e in respondidos for e in pos)),
        "estabilidade": taxa(sum(julgados[e]["mudou_entre_rodadas"] for e in respondidos), len(respondidos)),
        "texto_identico": taxa(identicos, len(com_texto)),
        "texto_fixo_identico": taxa(sum(ref[e]["texto"] == texto_fixo for e in com_texto), len(com_texto)) if texto_fixo else taxa(0, 0),
        "por_achado": por_achado,
    }


def comparar(a: dict[str, dict], b: dict[str, dict], ref: dict[str, dict], exames: list[str]) -> dict:
    """Paired comparison of two models on the same exams."""
    ex = [e for e in exames if e in a and e in b and e in ref]
    da = {e: a[e]["estado"] == formulario.DRAFT for e in ex}
    db = {e: b[e]["estado"] == formulario.DRAFT for e in ex}
    pos = [e for e in ex if ref[e]["positivo"]]
    so_a_perde = sum(da[e] and not db[e] for e in pos)
    so_b_perde = sum(db[e] and not da[e] for e in pos)
    so_a_libera = sum(da[e] and not db[e] for e in ex)
    so_b_libera = sum(db[e] and not da[e] for e in ex)
    return {"exames": len(ex), "positivos": len(pos),
            "perdidos_so_por_a": so_a_perde, "perdidos_so_por_b": so_b_perde, "p_sensibilidade": mcnemar_exato(so_a_perde, so_b_perde),
            "liberados_so_por_a": so_a_libera, "liberados_so_por_b": so_b_libera, "p_cobertura": mcnemar_exato(so_a_libera, so_b_libera)}


def pacientes_das_fichas(estudo: Estudo, exames: list[str]) -> dict[str, str | None]:
    saida = {}
    for e in exames:
        ficha = estudo.saida / "imagens" / e / "exame.json"
        try:
            saida[e] = json.loads(ficha.read_text(encoding="utf-8")).get("paciente")
        except (OSError, json.JSONDecodeError):
            saida[e] = None
    return saida
