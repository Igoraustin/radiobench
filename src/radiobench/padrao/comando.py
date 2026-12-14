"""`radiobench padrao`: build and check the institution's report standard from its own reports.

    <study>/padrao/padrao.json      curated by a radiologist (the only file edited by hand)
    <study>/padrao/compilado.json   generated: canonical phrases, counts, coverage
    <study>/padrao/relatorio.md     generated: coverage and round trip, counts only
    <study>/padrao/inventario.txt   generated on request: every distinct report line with its frequency

The inventory and the list of uncovered lines contain report text. They are written inside the study
folder and never printed.

The standard is built from the reports of the TUNING set only. The reports of the test set are not read
here: a standard shaped while looking at them would no longer be tested on unseen exams.
"""
from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path

from radiobench.entrada import conferir as conf
from radiobench.estudo import Estudo
from radiobench.padrao import motor as P
from radiobench.tela import ErroDeUso

PASTA = "padrao"


def caminho(estudo: Estudo, nome: str = "padrao.json") -> Path:
    return estudo.pasta / PASTA / nome


def linhas_dos_laudos(estudo: Estudo) -> dict[str, list[str]]:
    return {e: P.linhas_do_laudo(t) for e, t in conf.ler_laudos(estudo.entrada).items()}


def laudos_do_ajuste(estudo: Estudo) -> tuple[dict[str, list[str]], int]:
    """(reports of the tuning set, number of test-set exams left unread)."""
    from radiobench.avaliacao import conjuntos
    divisao = conjuntos.fixar(estudo)["divisao"]
    todos = linhas_dos_laudos(estudo)
    return ({e: l for e, l in todos.items() if divisao.get(e) == conjuntos.AJUSTE},
            sum(c == conjuntos.TESTE for c in divisao.values()))


def inventario(estudo: Estudo) -> tuple[Path, int, int, int]:
    """Write every distinct report line of the tuning set with its frequency.
    Returns (file, reports read, distinct lines, test-set exams left unread)."""
    laudos, de_teste = laudos_do_ajuste(estudo)
    if not laudos:
        raise ErroDeUso("não há laudos na entrada para fazer o inventário.",
                        "coloque os laudos em `entrada/` (veja COMO_COLOCAR_EXAMES.md) e rode de novo.")
    contagem = collections.Counter(l for rep in laudos.values() for l in rep)
    destino = caminho(estudo, "inventario.txt")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("".join(f"{n}\t{linha}\n" for linha, n in contagem.most_common()), encoding="utf-8")
    return destino, len(laudos), len(contagem), de_teste


def compilar(estudo: Estudo) -> dict:
    """Compile padrao.json against the study's reports. Returns counts for the terminal (no report text)."""
    origem = caminho(estudo)
    if not origem.is_file():
        raise ErroDeUso(f"não achei o padrão de laudo em {origem}.",
                        "o padrão é escrito por um radiologista a partir dos laudos da instituição. Comece com "
                        "`radiobench padrao --inventario` e siga o COMO_CRIAR_PADRAO.md.")
    try:
        padrao = P.carregar(origem)
    except (P.PadraoError, json.JSONDecodeError, KeyError, TypeError) as e:
        raise ErroDeUso(f"o padrao.json tem problema: {e}.", "corrija o arquivo e rode `radiobench padrao` de novo.") from e
    laudos, de_teste = laudos_do_ajuste(estudo)
    c = P.compilar(padrao, list(laudos.values()))
    volta = P.ida_e_volta(c, list(laudos.values()))
    cob = c["_cobertura"]
    com_sobra = sum(bool(P.laudo_para_escolhas(c, rep)[1]) for rep in laudos.values())
    opcoes = [(s["id"], o) for s in c["secoes"] for o in s["opcoes"]]
    resumo = {
        "id": c["id"], "versao": c["versao"], "hash": hashlib.sha256(origem.read_bytes()).hexdigest(),
        "laudos": cob["laudos"], "linhas": cob["linhas"], "linhas_cobertas": cob["linhas_cobertas"],
        "laudos_inteiros_cobertos": cob["laudos"] - com_sobra,
        "opcoes": len(opcoes), "opcoes_vistas_nos_laudos": sum(o["_n"] > 0 for _, o in opcoes),
        "opcoes_que_barram": sum(bool(o.get("barra")) for _, o in opcoes),
        "ida_e_volta": volta["contagem"], "trocas_de_grafia": len(volta["trocas_de_grafia"]),
        "exames_de_teste_nao_lidos": de_teste,
    }
    c["_resumo"] = resumo
    caminho(estudo, "compilado.json").write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
    caminho(estudo, "prompt.txt").write_text(P.prompt(c), encoding="utf-8")
    caminho(estudo, "esquema.json").write_text(json.dumps(P.esquema(c), ensure_ascii=False, indent=2), encoding="utf-8")
    # details with report text go to a file of the study folder, never to the screen
    detalhes = ["# Linhas de laudo sem opção no padrão (com frequência)\n"]
    detalhes += [f"{n}\t{linha}" for linha, n in cob["_linhas_sem_opcao"].items()]
    detalhes += ["", "# Trocas de grafia que a ida e volta faria (de -> para, vezes)\n"]
    detalhes += [f"{t['n']}\t{t['de']}  ->  {t['para']}" for t in volta["trocas_de_grafia"]]
    caminho(estudo, "para_revisar.txt").write_text("\n".join(detalhes) + "\n", encoding="utf-8")
    caminho(estudo, "relatorio.md").write_text(relatorio(resumo, c), encoding="utf-8")
    return resumo


def relatorio(r: dict, c: dict) -> str:
    L = [f"# Padrão de laudo {r['id']} (versão {r['versao']})", "",
         f"- Laudos lidos: {r['laudos']}, todos do conjunto de ajuste "
         f"({r.get('exames_de_teste_nao_lidos', 0)} exames do conjunto de teste ficaram sem ler)",
         f"- Cobertura por linha: {r['linhas_cobertas']} de {r['linhas']} linhas têm opção no padrão",
         f"- Cobertura por laudo: {r['laudos_inteiros_cobertos']} de {r['laudos']} laudos estão inteiros no padrão",
         f"- Cobertura por opção: {r['opcoes_vistas_nos_laudos']} de {r['opcoes']} opções aparecem nos laudos",
         f"- Opções que retêm o exame: {r['opcoes_que_barram']}",
         f"- Ida e volta (laudo -> respostas -> laudo): {r['ida_e_volta']}",
         "", "As linhas sem opção e as trocas de grafia estão em `para_revisar.txt`, nesta pasta.", "",
         "## Opções e quantas vezes aparecem nos laudos", "",
         "| Seção | Opção | Retém o exame | Crônica | Vezes |", "|---|---|---|---|---|"]
    for s in c["secoes"]:
        for o in s["opcoes"]:
            L.append(f"| {s['id']} | {o['id']} | {'sim' if o.get('barra') else 'não'} | "
                     f"{'sim' if o.get('cronico') else 'não'} | {o['_n']} |")
    return "\n".join(L) + "\n"


def carregar_compilado(estudo: Estudo) -> dict:
    """The compiled standard, refusing one that is older than the curated file."""
    origem, comp = caminho(estudo), caminho(estudo, "compilado.json")
    if not origem.is_file() or not comp.is_file():
        raise ErroDeUso("este estudo ainda não tem padrão de laudo compilado.",
                        "rode `radiobench padrao`. Se ainda não existe um padrao.json, veja o COMO_CRIAR_PADRAO.md.")
    c = json.loads(comp.read_text(encoding="utf-8"))
    if c.get("_resumo", {}).get("hash") != hashlib.sha256(origem.read_bytes()).hexdigest():
        raise ErroDeUso("o padrao.json foi alterado depois de compilado.",
                        "rode `radiobench padrao` de novo. Se o estudo já rodou modelos com o padrão antigo, as "
                        "respostas antigas deixam de valer para o padrão novo.")
    return c


def situacao(estudo: Estudo) -> tuple[bool, str]:
    """(ready?, short text) for the status screen and for `conferir`."""
    if not caminho(estudo).is_file():
        return False, "sem padrão de laudo"
    try:
        c = carregar_compilado(estudo)
    except ErroDeUso as e:
        return False, "padrão não compilado" if "ainda não tem" in e.mensagem else "padrão alterado depois de compilado"
    return True, f"padrão {c['id']} v{c['versao']}"
