"""The tuning set and the test set of a study, fixed once and kept apart.

    saida/conjuntos.json      which set every exam is in. Written once per exam: an exam never changes set.
    saida/teste_aberto.json   every time the test set was opened: when, for which standard, for which models.

Rules:
  - the report standard is built from the reports of the tuning set only;
  - policy simulation uses the tuning set only;
  - the panel shows the tuning set. The test set stays closed until `radiobench painel --abrir-teste`,
    and every opening is recorded. An opening is valid for one standard and for the models that had
    answers at that moment, each with the configuration it had (where it is served, the name asked for,
    the generation settings and the prompt). Change the standard, add a model, or point the same alias
    to another model, and the test set is closed again.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from radiobench import __version__
from radiobench.avaliacao import metricas as met
from radiobench.entrada import conferir as conf
from radiobench.estudo import Estudo
from radiobench.tela import ErroDeUso

AJUSTE, TESTE = "ajuste", "teste"


def _arquivo(estudo: Estudo) -> Path:
    return estudo.saida / "conjuntos.json"


def _arquivo_aberturas(estudo: Estudo) -> Path:
    return estudo.saida / "teste_aberto.json"


def exames_do_estudo(estudo: Estudo) -> list[str]:
    """Exams that are in the study: checked by `radiobench conferir`, with an image ready and nothing blocking."""
    resumo = conf.ler(estudo.saida)
    if resumo is None or resumo.get("estudo_hash") != estudo.hash:
        raise ErroDeUso("os exames deste estudo ainda não foram conferidos.", "rode `radiobench conferir` primeiro.")
    return sorted(e["id"] for e in resumo.get("detalhe", []) if not e["fora"] and not e["bloqueios"])


def fixar(estudo: Estudo) -> dict:
    """{"divisao": {exam: set}, "por": {exam: "paciente" | "exame"}} for every exam of the study.
    Assigns the exams that have no set yet and never moves one that has. The split is by patient when the
    exam's record has a patient code, otherwise by exam."""
    exames = exames_do_estudo(estudo)
    try:
        dados = json.loads(_arquivo(estudo).read_text(encoding="utf-8")) if _arquivo(estudo).is_file() else {}
    except json.JSONDecodeError:
        raise ErroDeUso("o arquivo saida/conjuntos.json está ilegível.",
                        "ele guarda quais exames são de teste e não pode ser refeito sem risco de misturar os "
                        "conjuntos. Recupere o arquivo de uma cópia, ou crie um estudo novo.") from None
    divisao, por = dados.get("divisao", {}), dados.get("por", {})
    novos = [e for e in exames if e not in divisao]
    if novos:
        sem_ficha = [e for e in novos if not (estudo.saida / "imagens" / e / "exame.json").is_file()]
        if sem_ficha:
            raise ErroDeUso(f"as imagens de {len(sem_ficha)} exame(s) ainda não foram preparadas.",
                            "rode `radiobench conferir` primeiro: a divisão entre ajuste e teste é feita por paciente, "
                            "e o código do paciente vem da preparação das imagens.")
        pacientes = met.pacientes_das_fichas(estudo, novos)
        for e, conjunto in met.conjuntos(estudo, novos, pacientes).items():
            divisao[e], por[e] = conjunto, "paciente" if pacientes.get(e) else "exame"
        estudo.saida.mkdir(parents=True, exist_ok=True)
        _arquivo(estudo).write_text(json.dumps({"divisao": divisao, "por": por}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"divisao": {e: divisao[e] for e in exames}, "por": {e: por.get(e, "exame") for e in exames}}


def do_conjunto(estudo: Estudo, conjunto: str) -> list[str]:
    return sorted(e for e, c in fixar(estudo)["divisao"].items() if c == conjunto)


def aberturas(estudo: Estudo) -> list[dict]:
    try:
        return json.loads(_arquivo_aberturas(estudo).read_text(encoding="utf-8")) if _arquivo_aberturas(estudo).is_file() else []
    except json.JSONDecodeError:
        return []


def aberto_para(estudo: Estudo, padrao_hash: str, modelo: str, configuracao: str | None) -> bool:
    """Was the test set opened for this standard and for this model as it is configured today?
    `configuracao` is the digest of what the model's counted answers are bound to (see
    `rodar.configuracao_efetiva`); a model with no counted answer has none and is never open. An opening
    recorded by an older version, with the alias only, no longer counts."""
    return bool(configuracao) and any(
        a.get("padrao") == padrao_hash and isinstance(a.get("modelos"), dict) and a["modelos"].get(modelo) == configuracao
        for a in aberturas(estudo))


def abrir_teste(estudo: Estudo, padrao_hash: str, modelos: dict[str, str | None]) -> bool:
    """Record that the test set was opened for this standard and these models, {alias: configuration}.
    Returns False when it was already open for all of them (nothing new is recorded)."""
    modelos = {m: c for m, c in modelos.items() if c}
    if all(aberto_para(estudo, padrao_hash, m, c) for m, c in modelos.items()):
        return False
    lista = aberturas(estudo) + [{"quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  "padrao": padrao_hash, "modelos": dict(sorted(modelos.items())), "versao": __version__}]
    estudo.saida.mkdir(parents=True, exist_ok=True)
    _arquivo_aberturas(estudo).write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    return True
