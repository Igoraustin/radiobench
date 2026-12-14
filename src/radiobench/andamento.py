"""Where the study is in its four steps, and what to do next. Reads saved results; runs nothing."""
from __future__ import annotations

from dataclasses import dataclass

from radiobench import __version__
from radiobench.avaliacao import releitura
from radiobench.entrada import conferir as conf
from radiobench.estudo import TESTES, Estudo
from radiobench.execucao import rodar
from radiobench.tela import barra, caixa

NOMES_CURTOS = {"triagem": "triagem", "pre_laudo": "pré-laudo", "comparacao": "comparação", "estabilidade": "estabilidade"}


@dataclass
class Passo:
    numero: int
    titulo: str
    feito: bool
    detalhe: str


def passos(estudo: Estudo) -> tuple[list[Passo], str, list[str]]:
    """The four steps with their state, and the next thing to do."""
    assert set(estudo.dados["testes"]) <= set(TESTES)
    lista = [Passo(1, "Testes escolhidos", True, ", ".join(NOMES_CURTOS[t] for t in estudo.dados["testes"]))]

    resumo = conf.ler(estudo.saida)
    if resumo is None:
        lista.append(Passo(2, "Necessário", False, "ainda não conferido"))
        proximo = "coloque os exames em `entrada/exames/`, preencha o modelos.yaml e rode `radiobench conferir`."
    elif resumo.get("estudo_hash") != estudo.hash or resumo.get("entrada") != conf.impressao_digital(estudo.entrada):
        lista.append(Passo(2, "Necessário", False, "a entrada mudou desde a última conferência"))
        proximo = "rode `radiobench conferir` de novo."
    else:
        partes = []
        if resumo.get("bloqueados"):
            partes.append(f"{resumo['bloqueados']} exame(s) com identificação")
        elif not resumo.get("exames_ok"):
            partes.append("nenhum exame pronto")
        else:
            partes.append(f"{resumo['prontos']} exames prontos" + (f" ({resumo['fora']} fora)" if resumo.get("fora") else ""))
        n = resumo.get("modelos_ok", 0)
        partes.append(f"{n} modelo(s) ok" if n else "nenhum modelo funcionando")
        partes.append("padrão ok" if resumo.get("padrao") else "sem padrão de laudo")
        feito = bool(resumo.get("pode_seguir"))
        lista.append(Passo(2, "Necessário", feito, " | ".join(partes)))
        proximo = "rode `radiobench rodar`." if feito else "rode `radiobench conferir` para ver o que falta."

    passo2 = lista[-1].feito
    estado = rodar.ler_estado(estudo) if passo2 else None
    linhas_da_barra = []
    if not estado:
        lista.append(Passo(3, "Rodar", False, ""))
    else:
        feito3 = rodar.completo(estudo)
        resumo3 = ", ".join(f"{m} {x['feito']}/{x['total']}" for m, x in estado["modelos"].items())
        lista.append(Passo(3, "Rodar", feito3, resumo3 + f" | US$ {estado.get('gasto_usd', 0):.2f}"))
        linhas_da_barra = [f"      {m:<24} {barra(x['feito'], x['total'])}  {x['feito']}/{x['total']}"
                           + ("  rodando" if x["rodando"] else "") for m, x in estado["modelos"].items()]
        proximo = "rode `radiobench painel`." if feito3 else "rode `radiobench rodar` para continuar de onde parou."
    tem_painel = (estudo.saida / "painel.html").is_file() and bool(estado)
    lista.append(Passo(4, "Resultado", tem_painel, "saida/painel.html" if tem_painel else ""))
    if tem_painel and rodar.completo(estudo):
        proximo = ("abra `saida/painel.html` no navegador. Para testar outra política: `radiobench simular --criar-politica`. "
                   "Para a confirmação final: `radiobench painel --abrir-teste`.")
    return lista, proximo, linhas_da_barra


def tela(estudo: Estudo) -> str:
    lista, proximo, linhas_da_barra = passos(estudo)
    linhas = [f"RadioBench {__version__}", f"ESTUDO {estudo.nome}    pasta: {estudo.pasta.resolve()}", ""]
    for p in lista:
        linhas.append(f"{caixa(p.feito)} {p.numero}. {p.titulo:<20}{p.detalhe}".rstrip())
        if p.numero == 3:
            linhas += linhas_da_barra
    _, lidos, total = releitura.proximo(estudo)
    if total:
        linhas.append(f"    Releitura cega         {barra(lidos, total)}  {lidos}/{total} lidos"
                      + ("" if lidos == total else "   (continue com `radiobench releitura`)"))
    linhas += ["", f"Próximo passo: {proximo}"]
    return "\n".join(linhas)
