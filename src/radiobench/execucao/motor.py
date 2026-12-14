"""The only place that calls a model. It wraps Inspect AI with the privacy switches forced on.

Rules this module guarantees:
  - nothing is sent to an address the study did not approve (checked here again, whatever the caller did);
  - images never go into the logs, and raw API requests are not logged;
  - logs and cache live inside the study folder; the cache never expires, so the same call is never paid twice;
  - every request gets exactly one answer per round, each with a state. A missing or failed answer is a
    state of its own, never silence, so no caller can mistake it for a normal answer;
  - the text of an API error is never returned, printed or stored: Inspect's error text carries the request;
  - every answer carries its binding (`vinculo`): the content of the images, the text asked and the model
    configuration it came from. The cache is keyed on it, so a swapped image or model never reuses an answer.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from radiobench.estudo import Estudo
from radiobench.modelos import Modelo, chave_de, destino_permitido
from radiobench.tela import ErroDeUso

OK, VAZIA, ERRO_API, SEM_RESPOSTA = "ok", "vazia", "erro_api", "sem_resposta"


@dataclass
class Pedido:
    id: str
    texto: str
    imagens: list[Path] = field(default_factory=list)


@dataclass
class Resposta:
    pedido: str
    rodada: int
    estado: str            # OK, VAZIA, ERRO_API or SEM_RESPOSTA
    texto: str = ""
    do_cache: bool = False
    tokens_entrada: int = 0
    tokens_saida: int = 0
    erro: str = ""         # a short code such as "HTTP 401"; never the error text
    vinculo: dict = field(default_factory=dict)  # what this answer is bound to; see `vinculo()`
    modelo_servidor: str = ""                    # the model name the server reported, when it reports one


def sha_do_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _sha(*partes) -> str:
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def vinculo(modelo: Modelo | None, texto: str, sha_das_imagens: list[str], esquema: dict | None = None) -> dict:
    """What an answer is bound to. An answer stored under another binding is the answer to another question:
      imagens  the bytes of every image sent, in order;
      pedido   the text asked and the answer schema;
      modelo   where the model is served, the name asked for and the generation settings.
    The model part cannot see a server that swaps the weights behind the same address and name; for that,
    `modelo_servidor` records what the server said it was."""
    return {"imagens": _sha(sha_das_imagens), "pedido": _sha(texto, esquema),
            "modelo": _sha(modelo.endereco.rstrip("/"), modelo.nome, modelo.max_tokens, 0) if modelo else None}


def _codigo_do_erro(mensagem: str) -> str:
    """A short, safe code out of an error text. The text itself is dropped."""
    m = re.search(r"Error code:\s*(\d{3})|status[_ ]code[=: ]+(\d{3})|\b(4\d\d|5\d\d)\b", mensagem)
    if m:
        return "HTTP " + next(g for g in m.groups() if g)
    if re.search(r"connect|connection|timed? ?out|refused|unreachable|getaddrinfo", mensagem, re.I):
        return "sem conexão"
    return "falha na chamada"


def chamar(estudo: Estudo, modelo: Modelo, pedidos: list[Pedido], *, rodadas: int = 1, area: str = "execucao",
           esquema: dict | None = None) -> list[Resposta]:
    """Send every request `rodadas` times and return one Resposta per (request, round), in order."""
    if not destino_permitido(modelo.endereco, estudo.dados["destinos_permitidos"]):
        raise ErroDeUso(f"o modelo `{modelo.id}` fica em {modelo.endereco}, que não está entre os destinos aprovados "
                        "neste estudo.",
                        "os exames só podem ir para onde o estudo permitiu. Para aprovar outro endereço, crie um "
                        "estudo novo e informe o endereço na pergunta sobre destinos.")
    chave = chave_de(modelo, estudo.pasta)
    if chave is None:
        raise ErroDeUso(f"não achei a chave do modelo `{modelo.id}`.",
                        f"defina a variável de ambiente {modelo.chave_env}, ou escreva `{modelo.chave_env}=...` num "
                        "arquivo `.env` dentro da pasta do estudo.")
    if len({p.id for p in pedidos}) != len(pedidos):
        raise ValueError("request ids must be unique")

    os.environ["INSPECT_CACHE_DIR"] = str(estudo.saida / "cache")  # before Inspect is used
    from inspect_ai import Epochs, Task, eval as inspect_eval
    from inspect_ai.dataset import MemoryDataset, Sample
    from inspect_ai.log import read_eval_log
    from inspect_ai.model import CachePolicy, ChatMessageUser, ContentImage, ContentText, GenerateConfig, ResponseSchema, get_model
    from inspect_ai.solver import solver

    # the binding is computed here, from the bytes actually sent, whatever the caller believes about them
    vinculos = {p.id: vinculo(modelo, p.texto, [sha_do_arquivo(i) for i in p.imagens], esquema) for p in pedidos}

    @solver(name="radiobench_gerar")
    def gerar():
        async def resolver(state, generate):
            # Inspect keys its cache on the image PATH, not on its content. The binding goes into the cache
            # scope so that another image at the same path, or another prompt, is always a new call.
            return await generate(state, cache=CachePolicy(expiry=None, scopes={"vinculo": state.metadata["vinculo"]}))
        return resolver

    amostras = [Sample(id=p.id, metadata={"vinculo": _sha(vinculos[p.id])}, input=[ChatMessageUser(content=[
        ContentText(text=p.texto), *[ContentImage(image=str(Path(i).resolve())) for i in p.imagens]])]) for p in pedidos]
    config = GenerateConfig(temperature=0, max_tokens=modelo.max_tokens)
    if esquema is not None:
        config = GenerateConfig(temperature=0, max_tokens=modelo.max_tokens,
                                response_schema=ResponseSchema(name="resposta", json_schema=esquema))
    tarefa = Task(dataset=MemoryDataset(amostras), solver=gerar(),
                  epochs=Epochs(rodadas), config=config, name=f"radiobench-{area}")
    alvo = get_model(f"openai-api/radiobench/{modelo.nome}", base_url=modelo.endereco, api_key=chave, memoize=False)
    registros = estudo.saida / area / "registros"
    registros.mkdir(parents=True, exist_ok=True)
    log = inspect_eval(tarefa, model=alvo, log_dir=str(registros), display="none", score=False,
                       log_images=False, log_model_api=False, fail_on_error=False, log_level="error")[0]

    achadas: dict[tuple[str, int], Resposta] = {}
    try:
        completo = read_eval_log(log.location)
    except Exception:
        completo = None
    for s in (completo.samples if completo and completo.samples else []):
        modelo_ev = [e for e in s.events if e.event == "model"]
        uso_e = sum(u.input_tokens for u in (s.model_usage or {}).values())
        uso_s = sum(u.output_tokens for u in (s.model_usage or {}).values())
        texto = (s.output.completion if s.output else "") or ""
        if s.error:
            r = Resposta(str(s.id), s.epoch, ERRO_API, erro=_codigo_do_erro(s.error.message or ""))
        elif not texto.strip():
            r = Resposta(str(s.id), s.epoch, VAZIA, tokens_entrada=uso_e, tokens_saida=uso_s)
        else:
            r = Resposta(str(s.id), s.epoch, OK, texto, bool(modelo_ev) and all(getattr(e, "cache", None) == "read" for e in modelo_ev),
                         uso_e, uso_s, modelo_servidor=str(getattr(s.output, "model", "") or ""))
        r.vinculo = vinculos.get(r.pedido, {})
        achadas[(r.pedido, r.rodada)] = r
    return [achadas.get((p.id, n), Resposta(p.id, n, SEM_RESPOSTA, vinculo=vinculos[p.id]))
            for p in pedidos for n in range(1, rodadas + 1)]


def anotar(estudo: Estudo, comando: str, modelo: Modelo, respostas: list[Resposta]) -> dict:
    """Append one line to the study's diary: what ran, how many calls were new, what it cost. No content."""
    novas = [r for r in respostas if not r.do_cache and r.estado in (OK, VAZIA)]
    linha = {
        "quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "comando": comando,
        "modelo": modelo.id,
        "respostas": len(respostas),
        "chamadas_novas": len(novas),
        "do_cache": sum(r.do_cache for r in respostas),
        "erros": sum(r.estado in (ERRO_API, SEM_RESPOSTA) for r in respostas),
        "vazias": sum(r.estado == VAZIA for r in respostas),
        "tokens_entrada": sum(r.tokens_entrada for r in novas),
        "tokens_saida": sum(r.tokens_saida for r in novas),
    }
    linha["custo_usd"] = round(modelo.custo(linha["tokens_entrada"], linha["tokens_saida"]), 6)
    estudo.saida.mkdir(parents=True, exist_ok=True)
    with open(estudo.saida / "diario.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    return linha


def diario(estudo: Estudo) -> list[dict]:
    caminho = estudo.saida / "diario.jsonl"
    if not caminho.is_file():
        return []
    return [json.loads(l) for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]


def gasto(estudo: Estudo) -> float:
    return sum(l.get("custo_usd", 0) for l in diario(estudo))
