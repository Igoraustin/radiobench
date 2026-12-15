"""Step 4: the results panel, one HTML file. Numbers and exam codes only: never an image, never report text.

Everything is recomputed from the stored answers, so generating the panel again, or simulating another
policy, calls no model.
"""
from __future__ import annotations

import html
import itertools
from datetime import datetime

import yaml

from radiobench import __version__
from radiobench import modelos as mod
from radiobench.avaliacao import conjuntos
from radiobench.avaliacao import metricas as met
from radiobench.avaliacao import releitura
from radiobench.entrada import conferir as conf
from radiobench.estudo import Estudo
from radiobench.execucao import motor, rodar
from radiobench.metodos import formulario
from radiobench.padrao import comando as padrao_cmd
from radiobench.padrao import motor as P
from radiobench.tela import ErroDeUso

CONJUNTOS = [("ajuste", "Conjunto de ajuste"), ("teste", "Conjunto de teste")]


def ler_politica(caminho) -> dict:
    try:
        dados = yaml.safe_load(open(caminho, encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ErroDeUso(f"não consegui ler a política em {caminho} ({str(e).splitlines()[0]}).",
                        "confira o caminho e o formato; `radiobench simular --criar-politica` gera um arquivo pronto.") from e
    if not isinstance(dados, dict) or not isinstance(dados.get("barra", {}), dict):
        raise ErroDeUso("o arquivo de política está fora do formato.",
                        "use `radiobench simular --criar-politica` para gerar um arquivo no formato certo.")
    return dados


def calcular(estudo: Estudo, politica: dict | None = None) -> dict:
    """Every number of the panel. With `politica`, the same stored answers are judged under another policy."""
    base = padrao_cmd.carregar_compilado(estudo)
    try:
        padrao = P.aplicar_politica(base, politica)
    except P.PadraoError as e:
        raise ErroDeUso(str(e) + ".", "confira os nomes no arquivo de política; eles têm a forma `secao.opcao`.") from e
    resumo = conf.ler(estudo.saida) or {}
    fixo = conjuntos.fixar(estudo)  # the split is fixed once; an exam never changes set
    conj, exames = fixo["divisao"], sorted(fixo["divisao"])
    guardadas = rodar.respostas_guardadas(estudo)
    modelos = sorted({m for (m, _, _) in guardadas})
    if not exames or not modelos:
        raise ErroDeUso("ainda não há respostas de modelo para mostrar.", "rode `radiobench rodar` primeiro.")
    ref = met.referencia(padrao, padrao_cmd.linhas_dos_laudos(estudo))
    grupos = {"todos": exames, "ajuste": [e for e in exames if conj[e] == "ajuste"],
              "teste": [e for e in exames if conj[e] == "teste"]}
    # A stored answer counts only if it is bound to the image, the prompt and the model configuration of today.
    digitais = rodar.digitais_das_imagens(estudo, exames, resumo.get("incidencia", ""))
    configurados = {m.id: m for m in mod.carregar(estudo.pasta)}
    julgados, ignoradas, configuracao = {}, {}, {}
    for m in modelos:
        esperados = rodar.vinculos_esperados(base, configurados.get(m), digitais)
        aceita = lambda e, d, esp=esperados, cm=m in configurados: e in esp and rodar.vale(d, esp[e], conferir_modelo=cm)
        julgados[m] = met.julgar_modelo(padrao, m, exames, guardadas, aceita)
        ignoradas[m] = sum(1 for (mid, e, _), d in guardadas.items() if mid == m and e in conj and not aceita(e, d))
        configuracao[m] = rodar.configuracao_efetiva(
            [d for (mid, e, _), d in guardadas.items() if mid == m and e in conj and aceita(e, d)])
    diario = motor.diario(estudo)
    estado = rodar.ler_estado(estudo) or {"modelos": {}}
    # blind re-reading: what the reader saw in the exams read again, judged under the same policy
    lista_releitura = releitura.ler_lista(estudo) or []
    relidos = releitura.achados_da_releitura(estudo, padrao)
    # the fixed text the pre-report is compared with is chosen in the tuning set and used as it is in the test set
    texto_fixo = met.texto_mais_comum(ref, grupos["ajuste"])
    por_modelo = {}
    for m in modelos:
        linhas = [l for l in diario if l["modelo"] == m and l["comando"] == "rodar"]
        por_modelo[m] = {
            "medidas": {g: met.medir(julgados[m], ref, ex, texto_fixo) for g, ex in grupos.items()},
            "custo_usd": round(sum(l["custo_usd"] for l in linhas), 4),
            "chamadas_novas": sum(l["chamadas_novas"] for l in linhas),
            "segundos": estado["modelos"].get(m, {}).get("segundos"),
            "andamento": estado["modelos"].get(m),
            "ignoradas": ignoradas[m], "configurado": m in configurados,
            "nomes_no_servidor": sorted({d.get("modelo_servidor") for (mid, _, _), d in guardadas.items()
                                         if mid == m and d.get("modelo_servidor")}),
        }
    return {
        "estudo": estudo.nome, "hash": estudo.hash, "versao": __version__,
        "padrao": f"{base['id']} v{base['versao']}", "politica_simulada": bool(politica),
        "referencia": estudo.dados["referencia"], "risco_maximo": float(estudo.dados["risco_maximo_pct"]) / 100,
        "rodadas": formulario.RODADAS, "tamanhos": {g: len(ex) for g, ex in grupos.items()},
        "positivos": {g: sum(ref[e]["positivo"] for e in ex if e in ref) for g, ex in grupos.items()},
        "modelos": por_modelo,
        "divisao_por": ("paciente" if exames and all(v == "paciente" for v in fixo["por"].values()) else
                        "exame" if all(v == "exame" for v in fixo["por"].values()) else "mista"),
        # the test set is shown for a model only after it was opened for this standard and for this model
        # as it is configured today: the same alias pointed to another model is closed again
        "teste_aberto": {m: conjuntos.aberto_para(estudo, base["_resumo"]["hash"], m, configuracao[m]) for m in modelos},
        "_configuracao": configuracao,
        "releitura": {"lista": len(lista_releitura), "lidos": sum(e in relidos for e in lista_releitura),
                      "por_modelo": {m: {g: releitura.contar(julgados[m], ref, relidos, grupos[g]) for g in ("ajuste", "teste")}
                                     for m in modelos}},
        "aberturas": conjuntos.aberturas(estudo),
        "comparacoes": [{"a": a, "b": b, "conjunto": g, **met.comparar(julgados[a], julgados[b], ref, grupos[g])}
                        for a, b in itertools.combinations(modelos, 2) for g in ("ajuste", "teste") if grupos[g]],
        "gasto_usd": round(motor.gasto(estudo), 4), "teto_usd": float(estudo.dados["teto_custo_usd"]),
        "completo": rodar.completo(estudo),
        "_julgados": julgados, "_ref": ref, "_grupos": grupos,
    }


def _pct(t: dict, casas: int = 0) -> str:
    if t["valor"] is None:
        return "não se aplica"
    ic = f" ({t['ic'][0] * 100:.{casas}f}–{t['ic'][1] * 100:.{casas}f})" if t["ic"] else ""
    return f"{t['valor'] * 100:.{casas}f}%{ic} <span class=n>{t['k']}/{t['n']}</span>"


def _veredito(risco: dict, limite: float) -> str:
    if risco["valor"] is None:
        return "<span class=neutro>sem exames em DRAFT</span>"
    if risco["valor"] > limite:
        return "<span class=ruim>acima do limite</span>"
    if risco["ic"] and risco["ic"][1] > limite:
        return "<span class=atencao>dentro do limite, mas o intervalo passa dele</span>"
    return "<span class=bom>dentro do limite</span>"


def _tabela(cabecalho: list[str], linhas: list[list[str]]) -> str:
    th = "".join(f"<th>{c}</th>" for c in cabecalho)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in linhas)
    return f"<div class=rolar><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>"


def pagina(d: dict, *, so_andamento: bool = False, atualizar_s: int = 0) -> str:
    """The HTML. With `so_andamento`, clinical metrics are hidden: only progress, failures and cost."""
    e = html.escape
    partes = [f"<h1>RadioBench · estudo {e(d['estudo'])}</h1>"]
    aviso_ref = "Referência: o laudo original. Os números medem <b>concordância com o laudo</b>, não acurácia diagnóstica."
    rl = d["releitura"]
    if rl["lista"]:
        aviso_ref += (f" Releitura cega: {rl['lidos']} de {rl['lista']} casos lidos; o resultado dela aparece nos detalhes, "
                      "só para os casos relidos.")
    elif d["referencia"] != "laudo_original":
        aviso_ref += (" <span class=atencao>O estudo pediu leitura cega de radiologista e ela ainda não foi feita: "
                      "rode <code>radiobench releitura</code>. Até lá, a referência é só o laudo original.</span>")
    partes.append(f"<p class=meta>{aviso_ref}<br>Padrão de laudo: {e(d['padrao'])} · método: formulário, {d['rodadas']} rodadas"
                  f" · {d['tamanhos']['todos']} exames: {d['tamanhos']['ajuste']} de ajuste e {d['tamanhos']['teste']} de teste · "
                  f"trava do estudo <code>{d['hash'][:12]}</code> · gerado em {datetime.now():%d/%m/%Y %H:%M} · RadioBench {d['versao']}</p>")
    if d["politica_simulada"]:
        partes.append("<p class=atencao><b>Simulação:</b> estes números usam uma política diferente da do padrão. "
                      "Nenhum modelo foi chamado de novo.</p>")
    if not d["completo"]:
        partes.append("<p class=atencao>A execução ainda não terminou: os números abaixo são parciais.</p>")

    andamento = []
    for m, x in d["modelos"].items():
        a = x["andamento"] or {}
        est = x["medidas"]["todos"]["estados"]
        andamento.append([e(m), f"{a.get('feito', '?')}/{a.get('total', '?')}", str(est["INVALIDA"]), str(est["ERRO_API"]),
                          str(x["chamadas_novas"]), f"US$ {x['custo_usd']:.2f}",
                          f"{x['segundos'] / max(1, a.get('feito') or 1):.1f} s" if x.get("segundos") else "—"])
    partes.append("<h2>Andamento e custo</h2>" + _tabela(
        ["Modelo", "Exames", "Respostas inválidas", "Falhas de chamada", "Chamadas pagas", "Custo", "Tempo por exame"], andamento))
    partes.append(f"<p class=meta>Gasto do estudo: US$ {d['gasto_usd']:.2f} de um teto de US$ {d['teto_usd']:.2f}.</p>")
    for m, x in d["modelos"].items():
        if x["ignoradas"]:
            partes.append(f"<p class=atencao>{e(m)}: {x['ignoradas']} resposta(s) guardada(s) não contam, porque foram dadas "
                          "para outra imagem, outro prompt ou outra configuração deste modelo. Rode <code>radiobench rodar</code> "
                          "para refazê-las.</p>")
        if not x["configurado"]:
            partes.append(f"<p class=meta>{e(m)} não está mais no <code>modelos.yaml</code>: as respostas dele são mostradas "
                          "como foram guardadas, sem conferir a configuração do modelo.</p>")
        if len(x["nomes_no_servidor"]) > 1:
            partes.append(f"<p class=atencao>{e(m)}: o servidor se identificou com nomes diferentes ao longo da execução "
                          f"({e(', '.join(x['nomes_no_servidor']))}). O modelo servido pode ter sido trocado.</p>")

    if so_andamento:
        partes.append("<p class=meta>As métricas aparecem quando a execução terminar. Enquanto roda, o painel mostra só "
                      "andamento, falhas e custo, para que o resultado não influencie decisões no meio do caminho.</p>")
        return _moldura("".join(partes), atualizar_s)

    limite = d["risco_maximo"]
    aberto = d["teste_aberto"]
    n_teste = d["tamanhos"]["teste"]
    # which models are shown in each set: every model in the tuning set; in the test set only the opened ones
    visiveis = {"ajuste": list(d["modelos"]), "teste": [m for m in d["modelos"] if aberto.get(m)] if n_teste else []}

    if n_teste and not visiveis["teste"]:
        partes.append(f"<p class=meta><b>Conjunto de teste: {n_teste} exames, fechado.</b> Tudo abaixo é do conjunto de ajuste. "
                      "Quando o modelo, o padrão e a política estiverem escolhidos, abra o teste com "
                      "<code>radiobench painel --abrir-teste</code>. A abertura fica registrada.</p>")
        if d["aberturas"]:
            partes.append(f"<p class=atencao>O conjunto de teste já foi aberto {len(d['aberturas'])} vez(es) neste estudo e "
                          "fechou de novo, porque o padrão de laudo, o prompt ou a configuração do modelo mudou depois da "
                          "abertura. Abrir outra vez enfraquece a confirmação.</p>")
    elif n_teste:
        vezes = len(d["aberturas"])
        partes.append(f"<p class=meta><b>Conjunto de teste aberto</b> para: {e(', '.join(visiveis['teste']))}. "
                      f"Aberturas registradas neste estudo: {vezes}.</p>")
        if vezes > 1:
            partes.append("<p class=atencao>O conjunto de teste já foi aberto mais de uma vez neste estudo. Cada abertura a "
                          "mais, depois de mudar modelo, padrão ou política, enfraquece a confirmação: o teste deixa de ser "
                          "de exames nunca vistos.</p>")
        fechados = [m for m in d["modelos"] if not aberto.get(m)]
        if fechados:
            partes.append(f"<p class=meta>Ainda fechado para: {e(', '.join(fechados))}.</p>")
    else:
        partes.append("<p class=meta>Este estudo não reservou conjunto de teste: todos os exames são de ajuste.</p>")

    for chave, titulo in CONJUNTOS:
        if not d["tamanhos"][chave] or not visiveis[chave]:
            continue
        linhas = []
        for m in visiveis[chave]:
            v = d["modelos"][m]["medidas"][chave]
            linhas.append([e(m), _pct(v["cobertura"]), _pct(v["risco"], 1), _veredito(v["risco"], limite), _pct(v["sensibilidade"]),
                           _pct(v["especificidade"]), _pct(v["vpn"], 1), _pct(v["vpp"])])
        partes.append(f"<h2>{titulo} <span class=n>{d['tamanhos'][chave]} exames, {d['positivos'][chave]} com achado que retém</span></h2>")
        partes.append(_tabela(["Modelo", "Cobertura (vai para DRAFT)", "Risco entre os liberados",
                               f"Limite de {limite * 100:g}%", "Sensibilidade", "Especificidade", "VPN", "VPP"], linhas))
    if d["divisao_por"] != "paciente":
        partes.append("<p class=atencao>Os exames não trazem identificação de paciente"
                      + (" em parte dos casos" if d["divisao_por"] == "mista" else "")
                      + ": a divisão entre ajuste e teste foi feita por exame. Se um mesmo paciente tiver mais de um exame, "
                      "ele pode estar nos dois conjuntos.</p>")
    partes.append("<p class=meta>Entre parênteses, o intervalo de confiança de 95%. O vencedor do conjunto de ajuste só vale "
                  "depois de confirmado no conjunto de teste. Quanto mais modelos e métodos comparados nos mesmos exames, "
                  "maior a chance de um deles ganhar por acaso.</p>")

    for chave, titulo in CONJUNTOS:
        if not d["tamanhos"][chave] or not visiveis[chave]:
            continue
        medidas = {m: d["modelos"][m]["medidas"][chave] for m in visiveis[chave]}
        partes.append(f"<h2>Detalhes · {titulo.lower()}</h2>")

        linhas = [[e(m)] + [str(v["estados"][s]) for s in formulario.ESTADOS]
                  + [_pct(v["sensibilidade_so_respondidos"]), _pct(v["estabilidade"])] for m, v in medidas.items()]
        partes.append("<h3>O que aconteceu com cada exame</h3>" + _tabela(
            ["Modelo", "DRAFT", "Retido por achado", "Retido por incerteza", "Resposta inválida", "Falha de chamada",
             "Sensibilidade só nos respondidos", "Mudou de decisão entre rodadas"], linhas))
        partes.append("<p class=meta>Resposta inválida e falha de chamada retêm o exame, mas não são acerto do modelo. Por isso a "
                      "sensibilidade aparece duas vezes: no sistema completo (acima) e só nos exames que o modelo respondeu.</p>")

        linhas = [[e(m), _pct(v["texto_identico"]), _pct(v["texto_fixo_identico"])] for m, v in medidas.items()]
        partes.append("<h3>Texto do pré-laudo, nos exames que foram para DRAFT</h3>" + _tabela(
            ["Modelo", "Pré-laudo do modelo idêntico ao laudo original", "Texto fixo (o laudo mais comum do conjunto de ajuste) idêntico ao laudo original"], linhas))
        partes.append("<p class=meta>O laudo original entra já escrito com as frases canônicas do padrão. O texto fixo é o laudo "
                      "inteiro mais frequente no conjunto de ajuste, e é o mesmo nos dois conjuntos: no teste ele não é "
                      "escolhido de novo. Um modelo só se paga como redator se superar o texto fixo.</p>")

        for m, v in medidas.items():
            if v["por_achado"]:
                linhas = [[e(a), str(x["exames"]), f"{x['encaminhou_certo']}/{x['exames']}",
                           "—" if x["descreveu_certo"] is None else f"{x['descreveu_certo']}/{x['exames']}"] for a, x in v["por_achado"].items()]
                partes.append(f"<h3>Por achado do laudo original · {e(m)}</h3>" + _tabela(
                    ["Achado (seção.opção)", "Exames", "Encaminhou certo (reteve)", "Descreveu certo (marcou a mesma opção)"], linhas))
        partes.append("<p class=meta>Encaminhar certo e descrever certo são coisas diferentes: um exame pode ficar retido pelo "
                      "motivo errado.</p>")

        pares = [c for c in d["comparacoes"] if c["conjunto"] == chave and c["a"] in medidas and c["b"] in medidas]
        if pares:
            linhas = [[f"{e(c['a'])} × {e(c['b'])}", str(c["exames"]), f"{c['perdidos_so_por_a']} × {c['perdidos_so_por_b']}",
                       "—" if c["p_sensibilidade"] is None else f"{c['p_sensibilidade']:.2f}",
                       f"{c['liberados_so_por_a']} × {c['liberados_so_por_b']}",
                       "—" if c["p_cobertura"] is None else f"{c['p_cobertura']:.2f}"] for c in pares]
            partes.append("<h3>Comparação pareada, nos mesmos exames</h3>" + _tabela(
                ["Modelos (A × B)", "Exames", "Exames com achado que só A × só B liberou", "p (McNemar)",
                 "Exames que só A × só B mandou para DRAFT", "p (McNemar)"], linhas))

        for m, v in medidas.items():
            partes.append(f"<h3>Exames com achado que foram para DRAFT · {e(m)} <span class=n>{len(v['perdidos'])}</span></h3>"
                          f"<p class=ids>{e(', '.join(v['perdidos'])) or 'nenhum'}</p>")

        for m in medidas:
            cont = rl["por_modelo"][m][chave]
            if not any(x["relidos"] for x in cont.values()):
                continue
            quando_ve = {"liberou_laudo_achado": "o modelo deixou passar um achado",
                         "reteve_laudo_normal": "o modelo viu algo que o laudo não citou",
                         "liberou_laudo_normal": "modelo e laudo deixaram passar",
                         "reteve_laudo_achado": "achado confirmado"}
            quando_nao = {"liberou_laudo_achado": "a releitura não confirmou o achado do laudo",
                          "reteve_laudo_normal": "alarme falso do modelo",
                          "liberou_laudo_normal": "normal confirmado",
                          "reteve_laudo_achado": "a releitura não confirmou o achado do laudo"}
            linhas = [[e(texto), str(cont[c]["relidos"]), f"{cont[c]['viu_achado']} <span class=n>{quando_ve[c]}</span>",
                       f"{cont[c]['relidos'] - cont[c]['viu_achado']} <span class=n>{quando_nao[c]}</span>"]
                      for c, _, _, texto in releitura.SITUACOES]
            partes.append(f"<h3>Releitura cega · {e(m)}</h3>" + _tabela(
                ["Situação", "Casos relidos", "Releitura viu achado que retém", "Releitura não viu"], linhas))
            passou = cont["liberou_laudo_achado"]["exames_com_achado"] + cont["liberou_laudo_normal"]["exames_com_achado"]
            partes.append(f"<p class=ids>Liberados pelo modelo em que a releitura viu achado ({len(passou)}): "
                          f"{e(', '.join(sorted(passou))) or 'nenhum'}</p>")
        if any(any(x["relidos"] for x in rl["por_modelo"][m][chave].values()) for m in medidas):
            partes.append("<p class=meta>A releitura é de um radiologista que não viu o laudo original nem a resposta do modelo. "
                          "Estes números valem só para os casos relidos, que são os duvidosos e uma amostra dos demais: "
                          "não são a taxa de acerto do modelo em todos os exames.</p>")
    return _moldura("".join(partes), atualizar_s)


def _moldura(corpo: str, atualizar_s: int) -> str:
    meta = f'<meta http-equiv="refresh" content="{atualizar_s}">' if atualizar_s else ""
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">{meta}
<meta name="viewport" content="width=device-width, initial-scale=1"><title>RadioBench</title><style>
body{{font:15px/1.5 system-ui,Segoe UI,Arial,sans-serif;margin:24px auto;max-width:1100px;padding:0 16px;color:#1c1c1c}}
h1{{font-size:22px}} h2{{font-size:17px;margin-top:32px}} h3{{font-size:15px;margin-top:22px}} table{{border-collapse:collapse;width:100%;margin:8px 0}}
th,td{{border:1px solid #d5d5d5;padding:6px 9px;text-align:left;vertical-align:top}} th{{background:#f3f3f3;font-weight:600}}
.meta{{color:#555;font-size:13.5px}} .n{{color:#777;font-size:12.5px;font-weight:400}} code{{background:#f3f3f3;padding:1px 4px}}
.bom{{color:#176b2c;font-weight:600}} .ruim{{color:#a61b1b;font-weight:600}} .atencao{{color:#8a5a00;font-weight:600}}
.rolar{{overflow-x:auto}} .neutro{{color:#555}} .ids{{font-family:Consolas,monospace;font-size:13px;word-break:break-word}}
</style></head><body>{corpo}</body></html>"""


def abrir_teste(estudo: Estudo) -> tuple[bool, list[str], int]:
    """Open the test set for the standard and the models of today, and record it.
    Returns (was anything new opened?, models, number of test exams)."""
    dados = calcular(estudo)
    if not dados["tamanhos"]["teste"]:
        raise ErroDeUso("este estudo não reservou conjunto de teste.", "não há o que abrir: todos os exames são de ajuste.")
    if not dados["completo"]:
        raise ErroDeUso("a execução ainda não terminou.",
                        "termine com `radiobench rodar` antes de abrir o conjunto de teste: ele deve ser aberto uma vez, "
                        "com tudo pronto.")
    padrao_hash = padrao_cmd.carregar_compilado(estudo)["_resumo"]["hash"]
    modelos = sorted(dados["modelos"])
    return (conjuntos.abrir_teste(estudo, padrao_hash, {m: dados["_configuracao"][m] for m in modelos}),
            modelos, dados["tamanhos"]["teste"])


def lista_de_releitura(estudo: Estudo) -> tuple[list[str], bool]:
    """The re-reading list, made now if it does not exist yet. Returns (list, was it created now?)."""
    existente = releitura.ler_lista(estudo)
    if existente is not None:
        return existente, False
    dados = calcular(estudo)
    if not dados["completo"]:
        raise ErroDeUso("a execução ainda não terminou.",
                        "a lista de releitura é feita uma vez só, com todos os modelos já rodados: termine com `radiobench rodar`.")
    return releitura.criar_lista(estudo, dados["_julgados"], dados["_ref"], dados["_grupos"]["todos"])


def gerar(estudo: Estudo, *, so_andamento: bool = False):
    dados = calcular(estudo)
    destino = estudo.saida / "painel.html"
    destino.write_text(pagina(dados, so_andamento=so_andamento), encoding="utf-8")
    return destino, dados


def modelo_de_politica(estudo: Estudo) -> str:
    """A policy file listing every option with the flag it has today, ready to be edited."""
    pol = P.politica_de(padrao_cmd.carregar_compilado(estudo))
    linhas = ["# Política: o que retém um exame. Troque true por false (ou o contrário) e rode",
              "#   radiobench simular --politica <este arquivo>",
              "# Nenhum modelo é chamado: as respostas guardadas são julgadas de novo.", "",
              f"outros_achados: {str(pol['outros_achados']).lower()}   # achado fora do padrão retém o exame?", "", "barra:"]
    linhas += [f"  {chave}: {str(valor).lower()}" for chave, valor in pol["barra"].items()]
    return "\n".join(linhas) + "\n"


def simular(estudo: Estudo, politica: dict) -> str:
    """Text table: coverage and risk today and under another policy, and what the new policy lets through."""
    hoje, novo = calcular(estudo), calcular(estudo, politica)
    ajuste = set(hoje["_grupos"]["ajuste"])
    L = ["SIMULAÇÃO DE POLÍTICA    nenhum modelo foi chamado", "",
         f"  Só o conjunto de ajuste entra nesta conta: {len(ajuste)} de {hoje['tamanhos']['todos']} exames. "
         "O conjunto de teste fica reservado.",
         f"  Exames com achado que retém: {hoje['positivos']['ajuste']} hoje, {novo['positivos']['ajuste']} na política nova.", ""]
    for m in hoje["modelos"]:
        a, b = hoje["modelos"][m]["medidas"]["ajuste"], novo["modelos"][m]["medidas"]["ajuste"]
        f = lambda t, c=0: "não se aplica" if t["valor"] is None else f"{t['valor'] * 100:.{c}f}% ({t['k']}/{t['n']})"
        L += [f"  {m}", f"     cobertura (vai para DRAFT)   hoje {f(a['cobertura'])}   ->  nova {f(b['cobertura'])}",
              f"     risco entre os liberados     hoje {f(a['risco'], 1)}   ->  nova {f(b['risco'], 1)}"]
        # exams that hold a finding under today's policy and would be released by the new one
        soltos = [e for e, j in novo["_julgados"][m].items() if e in ajuste and j["estado"] == formulario.DRAFT
                  and hoje["_ref"].get(e, {}).get("positivo") and hoje["_julgados"][m][e]["estado"] != formulario.DRAFT]
        por_achado: dict[str, int] = {}
        for e in soltos:
            for achado in hoje["_ref"][e]["achados"]:
                por_achado[achado] = por_achado.get(achado, 0) + 1
        L.append(f"     exames com achado (pela política de hoje) que a nova passa a liberar: {len(soltos)}")
        L += [f"        {achado}: {n}" for achado, n in sorted(por_achado.items(), key=lambda x: -x[1])]
        L.append("")
    L.append("Escolhida a política, confirme-a uma vez no conjunto de teste (no painel).")
    return "\n".join(L)
