"""Step 2, third part: is each model of the study reachable? One short text question, no exam involved.

A model that already answered once is not called again: the answer comes from the study's cache.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from radiobench import modelos as mod
from radiobench.estudo import Estudo
from radiobench.execucao import motor

PERGUNTA = "Responda apenas com a palavra: ok"
OK, DESTINO_RECUSADO, SEM_CHAVE, NAO_RESPONDEU = "ok", "destino_recusado", "sem_chave", "nao_respondeu"

O_QUE_FAZER = {
    DESTINO_RECUSADO: "o endereço não está entre os destinos aprovados no estudo. Para aprovar outro endereço, crie um "
                      "estudo novo e informe-o na pergunta sobre destinos",
    SEM_CHAVE: "defina a variável de ambiente da chave, ou escreva-a num arquivo `.env` dentro da pasta do estudo",
    NAO_RESPONDEU: "confira o endereço, o nome do modelo e a chave no modelos.yaml, e se o servidor está no ar",
}


@dataclass
class Conexao:
    modelo: str
    estado: str
    detalhe: str = ""
    do_cache: bool = False


def testar(estudo: Estudo) -> list[Conexao]:
    """One Conexao per configured model. Makes at most one new call per model, and none to a refused address."""
    resultado = []
    for m in mod.carregar(estudo.pasta):
        if not mod.destino_permitido(m.endereco, estudo.dados["destinos_permitidos"]):
            resultado.append(Conexao(m.id, DESTINO_RECUSADO, m.endereco))
            continue
        if mod.chave_de(m, estudo.pasta) is None:
            resultado.append(Conexao(m.id, SEM_CHAVE, m.chave_env or ""))
            continue
        respostas = motor.chamar(estudo, m, [motor.Pedido("conexao", PERGUNTA)], area="conexao")
        motor.anotar(estudo, "conferir", m, respostas)
        r = respostas[0]
        if r.estado == motor.OK:
            resultado.append(Conexao(m.id, OK, do_cache=r.do_cache))
        else:
            resultado.append(Conexao(m.id, NAO_RESPONDEU, r.erro or "resposta vazia"))
    return resultado


def texto(conexoes: list[Conexao], precisa: int) -> list[str]:
    """Lines for the terminal. `precisa` is how many working models the chosen tests need."""
    linhas = ["MODELOS"]
    if not conexoes:
        return linhas + ["  Nenhum modelo configurado.",
                         "     O que fazer: abra o arquivo modelos.yaml na pasta do estudo e preencha um bloco por "
                         "modelo. O passo a passo está em COMO_ADICIONAR_MODELO.md."]
    for c in conexoes:
        if c.estado == OK:
            linhas.append(f"  ok      {c.modelo}" + ("  (já tinha respondido antes; não chamei de novo)" if c.do_cache else "  (respondeu)"))
        else:
            motivo = {DESTINO_RECUSADO: f"recusado, fica em {c.detalhe}", SEM_CHAVE: f"sem chave ({c.detalhe})",
                      NAO_RESPONDEU: f"não respondeu ({c.detalhe})"}[c.estado]
            linhas.append(f"  FALTA   {c.modelo}: {motivo}")
            linhas.append(f"     O que fazer: {O_QUE_FAZER[c.estado]}.")
    bons = sum(c.estado == OK for c in conexoes)
    if bons < precisa:
        linhas.append(f"  Os testes escolhidos precisam de {precisa} modelo(s) funcionando; há {bons}.")
    return linhas


def para_gravar(conexoes: list[Conexao]) -> list[dict]:
    return [asdict(c) for c in conexoes]
