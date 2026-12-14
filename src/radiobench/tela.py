"""Terminal output that never crashes on a Windows console and reads the same in any terminal."""
from __future__ import annotations

import sys


class ErroDeUso(Exception):
    """A problem the user can fix. `fazer` says what to do next, in plain words."""

    def __init__(self, mensagem: str, fazer: str = ""):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.fazer = fazer


def preparar_saida() -> None:
    """Characters the console cannot show become '?' instead of raising."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass


def _cabe(texto: str) -> bool:
    try:
        texto.encode(sys.stdout.encoding or "ascii")
        return True
    except Exception:
        return False


def barra(feito: int, total: int, largura: int = 20) -> str:
    """Progress bar: block characters when the terminal has them, '#' and '-' otherwise."""
    cheio, vazio = ("█", "░") if _cabe("█░") else ("#", "-")
    n = 0 if total <= 0 else min(largura, round(largura * feito / total))
    return cheio * n + vazio * (largura - n)


def caixa(feito: bool) -> str:
    return "[x]" if feito else "[ ]"


def mostrar_erro(erro: ErroDeUso) -> None:
    print(f"\nNÃO DEU: {erro.mensagem}", file=sys.stderr)
    if erro.fazer:
        print(f"O que fazer: {erro.fazer}", file=sys.stderr)
