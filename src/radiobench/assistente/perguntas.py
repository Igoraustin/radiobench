"""Step 1: the few questions of a new study. Every question has a suggested answer; Enter accepts it."""
from __future__ import annotations

import sys
from typing import Callable

from radiobench.estudo import PADRAO, REFERENCIAS, TESTES
from radiobench.tela import ErroDeUso

TENTATIVAS = 3
SEM_TERMINAL = ErroDeUso(
    "este comando faz perguntas, e aqui não há um terminal para responder.",
    "use `radiobench novo-estudo --padrao` para aceitar as sugestões, ou dê as respostas na linha de comando "
    "(veja `radiobench novo-estudo --help`).")


def _perguntar(texto: str, padrao: str, converter: Callable[[str], object], ler: Callable[[str], str]):
    """Ask until the answer converts; an empty answer takes the suggestion."""
    for _ in range(TENTATIVAS):
        try:
            resposta = ler(f"{texto} [{padrao}]: ").strip() or padrao
        except EOFError:
            raise SEM_TERMINAL from None
        try:
            return converter(resposta)
        except ValueError as e:
            print(f"  Não entendi: {e}")
    raise ErroDeUso("não consegui entender a resposta depois de três tentativas.",
                    "rode `radiobench novo-estudo` de novo; para aceitar a sugestão, só aperte Enter.")


def _menu(opcoes: dict[str, str]) -> str:
    return "\n".join(f"   {i}. {texto}" for i, texto in enumerate(opcoes.values(), 1))


def _varios(opcoes: dict[str, str]) -> Callable[[str], list[str]]:
    chaves = list(opcoes)

    def converter(resposta: str) -> list[str]:
        escolhidos = []
        for parte in resposta.replace(";", ",").replace(" ", ",").split(","):
            if not parte:
                continue
            if parte in opcoes:
                chave = parte
            elif parte.isdigit() and 1 <= int(parte) <= len(chaves):
                chave = chaves[int(parte) - 1]
            else:
                raise ValueError(f"'{parte}' não é uma das opções; use os números de 1 a {len(chaves)}, separados por vírgula")
            if chave not in escolhidos:
                escolhidos.append(chave)
        if not escolhidos:
            raise ValueError("escolha pelo menos uma opção")
        return escolhidos
    return converter


def _um(opcoes: dict[str, str]) -> Callable[[str], str]:
    def converter(resposta: str) -> str:
        escolhidos = _varios(opcoes)(resposta)
        if len(escolhidos) != 1:
            raise ValueError("escolha só uma opção")
        return escolhidos[0]
    return converter


def _numero(resposta: str) -> float:
    try:
        return float(resposta.replace("%", "").replace(",", "."))
    except ValueError:
        raise ValueError("escreva só o número, por exemplo 3") from None


def _destinos(resposta: str) -> list[str]:
    if resposta.strip().lower() in ("", "local", "so local", "só local", "nenhum"):
        return []
    return [d for d in resposta.replace(";", ",").replace(" ", ",").split(",") if d]


def _indices(opcoes: dict[str, str], chaves: list[str]) -> str:
    return ",".join(str(list(opcoes).index(c) + 1) for c in chaves)


def perguntar(dadas: dict, *, aceitar_padrao: bool, ler: Callable[[str], str] = input,
              tem_terminal: bool | None = None) -> dict:
    """Answers of a new study. `dadas` are answers already given on the command line and are never asked.

    With `aceitar_padrao` nothing is asked. Without a terminal (script, AI assistant) asking is impossible,
    so the command must say `--padrao` or give every answer as a flag.
    """
    respostas = {**PADRAO, **dadas}
    faltam = [k for k in ("nome", "testes", "referencia", "risco_maximo_pct", "destinos_permitidos", "teto_custo_usd")
              if k not in dadas]
    if aceitar_padrao or not faltam:
        return respostas
    if tem_terminal is None:
        tem_terminal = sys.stdin.isatty()
    if not tem_terminal:
        raise SEM_TERMINAL

    print("\nNOVO ESTUDO. Para aceitar a sugestão entre colchetes, só aperte Enter.\n")
    if "nome" in faltam:
        respostas["nome"] = _perguntar("1. Nome do estudo (sem espaço nem acento)", PADRAO["nome"], str, ler)
    if "testes" in faltam:
        print("\n2. Quais testes você quer fazer? Pode marcar vários, separados por vírgula.")
        print(_menu(TESTES))
        respostas["testes"] = _perguntar("   Testes", _indices(TESTES, PADRAO["testes"]), _varios(TESTES), ler)
    if "referencia" in faltam:
        print("\n3. Com o que as respostas do modelo serão comparadas? (Esta versão só lê o laudo original; as outras")
        print("   opções ficam registradas no protocolo do estudo.)")
        print(_menu(REFERENCIAS))
        respostas["referencia"] = _perguntar("   Referência", _indices(REFERENCIAS, [PADRAO["referencia"]]),
                                             _um(REFERENCIAS), ler)
    if "risco_maximo_pct" in faltam:
        print("\n4. De cada 100 exames liberados para pré-laudo, quantos no máximo podem ter um achado importante?")
        respostas["risco_maximo_pct"] = _perguntar("   Risco máximo (%)", f"{PADRAO['risco_maximo_pct']:g}", _numero, ler)
    if "destinos_permitidos" in faltam:
        print("\n5. Para onde os exames podem ir? Escreva `local` se os modelos rodam só nesta máquina ou rede,")
        print("   ou o endereço de cada API aprovada, separados por vírgula.")
        respostas["destinos_permitidos"] = _perguntar("   Destinos", "local", _destinos, ler)
    if "teto_custo_usd" in faltam:
        print("\n6. Qual é o gasto máximo com chamadas de modelo neste estudo?")
        respostas["teto_custo_usd"] = _perguntar("   Teto (US$)", f"{PADRAO['teto_custo_usd']:g}", _numero, ler)
    return respostas
