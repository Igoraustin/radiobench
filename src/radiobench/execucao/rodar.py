"""Step 3: run the form method for every working model, in small batches, without paying twice.

What is stored, all inside the study folder:
  saida/execucao/respostas.jsonl   one line per (model, exam, round): the state and the model's raw answer
  saida/execucao/estado.json       progress, for the bar of `radiobench status`
  saida/diario.jsonl               one line per batch: new calls, cached ones, cost

An answer already stored as OK is never asked again. A failed or empty one is asked again next time.

Every stored answer carries its binding (`vinculo`): the content of the image, the prompt and the model
configuration it came from. An answer whose binding differs from what would be sent today is not this
exam's answer any more: it is neither reused here nor counted in the panel.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from radiobench import modelos as mod
from radiobench.entrada import conferir as conf
from radiobench.estudo import Estudo
from radiobench.execucao import motor
from radiobench.metodos import formulario
from radiobench.padrao import comando as padrao_cmd
from radiobench.tela import ErroDeUso

LOTE = 20       # exams per batch: progress, diary and the cost ceiling are checked between batches
LOTE_SONDA = 2  # first batch of a model with no known cost: small, to learn what a call costs


def _arquivo(estudo: Estudo) -> Path:
    return estudo.saida / "execucao" / "respostas.jsonl"


def respostas_guardadas(estudo: Estudo) -> dict[tuple[str, str, int], dict]:
    """{(model, exam, round): line}. A later line for the same key replaces an earlier one."""
    guardadas = {}
    if _arquivo(estudo).is_file():
        for linha in _arquivo(estudo).read_text(encoding="utf-8").splitlines():
            if linha.strip():
                d = json.loads(linha)
                guardadas[(d["modelo"], d["exame"], d["rodada"])] = d
    return guardadas


def guardar(estudo: Estudo, modelo: str, respostas: list[motor.Resposta], padrao_hash: str) -> None:
    _arquivo(estudo).parent.mkdir(parents=True, exist_ok=True)
    with open(_arquivo(estudo), "a", encoding="utf-8") as f:
        for r in respostas:
            f.write(json.dumps({"metodo": formulario.NOME, "modelo": modelo, "exame": r.pedido, "rodada": r.rodada,
                                "estado": r.estado, "texto": r.texto, "erro": r.erro, "padrao": padrao_hash,
                                "vinculo": r.vinculo, "modelo_servidor": r.modelo_servidor,
                                "tokens_entrada": r.tokens_entrada, "tokens_saida": r.tokens_saida},
                               ensure_ascii=False) + "\n")


def vale(linha: dict, esperado: dict, *, conferir_modelo: bool = True) -> bool:
    """Is this stored line the answer to what would be asked today? A line with no binding never is."""
    v = linha.get("vinculo") or {}
    partes = ("imagens", "pedido", "modelo") if conferir_modelo else ("imagens", "pedido")
    return bool(v) and all(v.get(k) == esperado.get(k) for k in partes)


def configuracao_efetiva(linhas: list[dict]) -> str | None:
    """One digest for what a model's answers are bound to, apart from the images: the prompt and the model
    configuration. The same alias pointed to another model, or asked with another prompt, gives another
    digest. None when there is no answer."""
    pares = sorted({f"{(l.get('vinculo') or {}).get('pedido')}|{(l.get('vinculo') or {}).get('modelo')}" for l in linhas})
    return hashlib.sha256("\n".join(pares).encode("utf-8")).hexdigest() if pares else None


def digitais_das_imagens(estudo: Estudo, exames: list[str], incidencia: str) -> dict[str, str]:
    """{exam: sha256 of the image a model receives}, from the record `radiobench conferir` wrote."""
    saida = {}
    for e in exames:
        try:
            dados = json.loads((estudo.saida / "imagens" / e / "exame.json").read_text(encoding="utf-8"))
            saida[e] = next(i for i in dados["imagens"] if i["incidencia"] == incidencia)["nivel3"]["sha256"]
        except (OSError, json.JSONDecodeError, KeyError, StopIteration):
            pass
    return saida


def vinculos_esperados(padrao: dict, modelo: mod.Modelo | None, digitais: dict[str, str]) -> dict[str, dict]:
    """{exam: binding} of what the form method would send to this model today (no model part when None)."""
    return {e: motor.vinculo(modelo, formulario.pedido(padrao, e, Path()).texto, [sha]) for e, sha in digitais.items()}


@dataclass
class Plano:
    modelo: mod.Modelo
    vinculos: dict[str, dict]  # {exam: binding of what will be sent}
    exames: list[str]         # every exam of the study
    faltam: list[str]         # exams with at least one round still not stored as OK
    chamadas_novas: int       # rounds still to ask
    custo_estimado: float | None  # None when there is no answer yet to estimate from


def preparar(estudo: Estudo) -> tuple[dict, dict[str, Path], list[Plano]]:
    """Check everything step 3 needs and say what would run. Returns (standard, {exam: image}, plans)."""
    resumo = conf.ler(estudo.saida)
    if (resumo is None or resumo.get("estudo_hash") != estudo.hash
            or resumo.get("entrada") != conf.impressao_digital(estudo.entrada) or not resumo.get("pode_seguir")):
        raise ErroDeUso("o passo 2 ainda não está completo.", "rode `radiobench conferir` e resolva o que ele apontar.")
    padrao = padrao_cmd.carregar_compilado(estudo)
    imagens = {}
    for e in resumo["detalhe"]:
        if e["fora"] or e["bloqueios"]:
            continue
        ficha = estudo.saida / "imagens" / e["id"] / "exame.json"
        if not ficha.is_file():
            raise ErroDeUso(f"a imagem do exame {e['id']} não está preparada.", "rode `radiobench conferir` de novo.")
        dados = json.loads(ficha.read_text(encoding="utf-8"))
        registro = next(i for i in dados["imagens"] if i["incidencia"] == resumo["incidencia"])
        nivel3 = registro["nivel3"]
        imagens[e["id"]] = (estudo.pasta / nivel3["arquivo"]) if not nivel3["copia"] else ficha.parent / nivel3["arquivo"]
    bons = {m["modelo"] for m in resumo["modelos"] if m["estado"] == "ok"}
    guardadas = respostas_guardadas(estudo)
    h = padrao["_resumo"]["hash"]
    digitais = digitais_das_imagens(estudo, sorted(imagens), resumo["incidencia"])
    planos = []
    for m in mod.carregar(estudo.pasta):
        if m.id not in bons:
            continue
        esperados = vinculos_esperados(padrao, m, digitais)
        feitas = {(e, n) for (mid, e, n), d in guardadas.items()
                  if mid == m.id and d["estado"] == motor.OK and d.get("padrao") == h
                  and e in esperados and vale(d, esperados[e])}
        faltam = [e for e in sorted(imagens) if any((e, n) not in feitas for n in range(1, formulario.RODADAS + 1))]
        novas = sum((e, n) not in feitas for e in imagens for n in range(1, formulario.RODADAS + 1))
        usadas = [d for (mid, e, _), d in guardadas.items() if mid == m.id and d["estado"] == motor.OK
                  and e in esperados and vale(d, esperados[e])]
        custo = None
        if usadas and (m.preco_entrada or m.preco_saida):
            media = sum(m.custo(d["tokens_entrada"], d["tokens_saida"]) for d in usadas) / len(usadas)
            custo = media * novas
        elif not (m.preco_entrada or m.preco_saida):
            custo = 0.0
        planos.append(Plano(m, esperados, sorted(imagens), faltam, novas, custo))
    if not planos:
        raise ErroDeUso("nenhum modelo está funcionando.", "rode `radiobench conferir` e veja a parte MODELOS.")
    return padrao, imagens, planos


def texto_do_plano(estudo: Estudo, planos: list[Plano]) -> str:
    linhas = [f"O QUE VAI RODAR    método: formulário, {formulario.RODADAS} rodadas por exame", ""]
    for p in planos:
        total = len(p.exames) * formulario.RODADAS
        if p.custo_estimado is None:
            custo = "custo ainda desconhecido (aparece depois do primeiro lote)"
        elif p.custo_estimado == 0 and not (p.modelo.preco_entrada or p.modelo.preco_saida):
            custo = "sem preço informado no modelos.yaml"
        else:
            custo = f"custo estimado US$ {p.custo_estimado:.2f}"
        linhas.append(f"  {p.modelo.id}: {p.chamadas_novas} chamadas novas de {total} ({total - p.chamadas_novas} já feitas); {custo}")
    teto, gasto = estudo.dados["teto_custo_usd"], motor.gasto(estudo)
    linhas += ["", f"  Gasto até agora: US$ {gasto:.2f}. Teto do estudo: US$ {teto:.2f}."]
    return "\n".join(linhas)


def executar(estudo: Estudo, padrao: dict, imagens: dict[str, Path], planos: list[Plano],
             ao_avancar: Callable[[str, int, int], None] | None = None) -> dict:
    """Run what is missing. Stops between batches when the cost ceiling is reached. Returns a summary."""
    teto = float(estudo.dados["teto_custo_usd"])
    h = padrao["_resumo"]["hash"]
    resumo = {"parou_no_teto": False, "modelos": {}}
    for plano in planos:
        m, feitos = plano.modelo, len(plano.exames) - len(plano.faltam)
        inicio = time.time()
        _gravar_estado(estudo, m.id, feitos, len(plano.exames), inicio, rodando=True)
        if ao_avancar:
            ao_avancar(m.id, feitos, len(plano.exames))
        i = 0
        while i < len(plano.faltam):
            por_chamada = _custo_por_chamada(estudo, m)
            pago = bool(m.preco_entrada or m.preco_saida)
            tamanho = LOTE_SONDA if pago and por_chamada is None else LOTE
            lote = plano.faltam[i:i + tamanho]
            previsto = (por_chamada or 0) * len(lote) * formulario.RODADAS
            # stop BEFORE a batch that would cross the ceiling; the first, tiny batch is how the cost is learnt
            if pago and (motor.gasto(estudo) >= teto or (por_chamada is not None and motor.gasto(estudo) + previsto > teto)):
                resumo["parou_no_teto"] = True
                break
            i += len(lote)
            respostas = motor.chamar(estudo, m, [formulario.pedido(padrao, e, imagens[e]) for e in lote],
                                     rodadas=formulario.RODADAS)
            mudou = sorted({r.pedido for r in respostas if r.vinculo != plano.vinculos.get(r.pedido)})
            if mudou:  # the bytes sent are not the ones `conferir` recorded: nothing from this batch is kept
                raise ErroDeUso(f"a imagem de {len(mudou)} exame(s) mudou depois da conferência (por exemplo {mudou[0]}).",
                                "rode `radiobench conferir` de novo e depois `radiobench rodar`.")
            guardar(estudo, m.id, respostas, h)
            motor.anotar(estudo, "rodar", m, respostas)
            feitos += len(lote)
            _gravar_estado(estudo, m.id, feitos, len(plano.exames), inicio, rodando=True)
            if ao_avancar:
                ao_avancar(m.id, feitos, len(plano.exames))
        _gravar_estado(estudo, m.id, feitos, len(plano.exames), inicio, rodando=False)
        resumo["modelos"][m.id] = {"exames": feitos, "de": len(plano.exames)}
        if resumo["parou_no_teto"]:
            break
    return resumo


def _custo_por_chamada(estudo: Estudo, modelo: mod.Modelo) -> float | None:
    """Average cost of a paid call of this model in this study so far. None before the first one."""
    linhas = [l for l in motor.diario(estudo) if l["modelo"] == modelo.id and l["comando"] == "rodar" and l["chamadas_novas"]]
    chamadas = sum(l["chamadas_novas"] for l in linhas)
    return sum(l["custo_usd"] for l in linhas) / chamadas if chamadas else None


def _gravar_estado(estudo: Estudo, modelo: str, feito: int, total: int, inicio: float, *, rodando: bool) -> None:
    caminho = estudo.saida / "execucao" / "estado.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    estado = ler_estado(estudo) or {"modelos": {}}
    estado["modelos"][modelo] = {"feito": feito, "total": total, "rodando": rodando,
                                 "segundos": round(time.time() - inicio, 1)}
    estado["gasto_usd"] = round(motor.gasto(estudo), 4)
    caminho.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")


def ler_estado(estudo: Estudo) -> dict | None:
    caminho = estudo.saida / "execucao" / "estado.json"
    try:
        return json.loads(caminho.read_text(encoding="utf-8")) if caminho.is_file() else None
    except json.JSONDecodeError:
        return None


def completo(estudo: Estudo) -> bool:
    estado = ler_estado(estudo)
    return bool(estado and estado["modelos"] and all(m["feito"] >= m["total"] and not m["rodando"]
                                                     for m in estado["modelos"].values()))
