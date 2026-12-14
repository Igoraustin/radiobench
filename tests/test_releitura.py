"""Blind re-reading: which exams are read again, the reading page and what the panel counts.

No exam and no report file is created. The study is described by hand-written records with neutral codes,
and the readings are typed here as a reader would tick the form.
"""
import json
import time

import pytest

from radiobench import estudo as est
from radiobench.avaliacao import conjuntos, releitura
from radiobench.cli import main
from radiobench.execucao import motor, rodar
from radiobench.metodos import formulario as form
from radiobench.padrao import comando as padrao_cmd
from radiobench.padrao import motor as P
from radiobench.painel import gerar as painel
from radiobench.painel import leitura
from radiobench.tela import ErroDeUso

PADRAO_BRUTO = {
    "id": "neutro", "versao": 1, "exame": "teste", "instrucao_modelo": "INSTRUCAO.",
    "lado": {"valores": {"direita": {"adjetivo": "DIR"}, "esquerda": {"adjetivo": "ESQ"}}},
    "outros_achados": {"campo": "outros_achados", "barra": True},
    "secoes": [
        {"id": "secao_1", "rotulo": "S1", "pergunta": "PERGUNTA 1", "obrigatoria": True, "multipla": False, "opcoes": [
            {"id": "normal", "significado": "SIGNIFICADO NORMAL", "frases": ["FRASE NORMAL 1."], "barra": False},
            {"id": "achado_b", "significado": "SIGNIFICADO B", "frases": ["FRASE B {lado:adjetivo}."], "barra": True, "lado": True}]},
        {"id": "secao_2", "rotulo": "S2", "pergunta": "PERGUNTA 2", "obrigatoria": False, "multipla": True, "opcoes": [
            {"id": "achado_c", "significado": "SIGNIFICADO C", "frases": ["FRASE C."], "barra": True}]},
    ],
}
LIMPA = '{"secao_1": "normal", "secao_2": [], "outros_achados": []}'
ACHADO = '{"secao_1": "achado_b_direita", "secao_2": [], "outros_achados": []}'


def j(estado):
    return {"estado": estado}


def r(positivo, achados=()):
    return {"positivo": positivo, "achados": list(achados)}


# ---- which exams are read again --------------------------------------------------------------------

def test_grupo_de_cada_exame():
    ref = {"A": r(True), "B": r(False), "C": r(True, ["fora_do_padrao"]), "D": r(False), "E": r(True), "F": r(False)}
    um = {"m": {"A": j("DRAFT"), "B": j("RETIDO"), "C": j("RETIDO"), "D": j("DRAFT"), "E": j("INCERTO"), "F": j("INVALIDA")}}
    assert [releitura.grupo(x, um, ref) for x in "ABCDEF"] == [
        releitura.LIBEROU_COM_ACHADO, releitura.RETEVE_SEM_ACHADO, releitura.FORA_DO_PADRAO,
        releitura.CONCORDA_NORMAL, releitura.CONCORDA_ACHADO, releitura.SEM_OPINIAO]
    # with two models, one disagreeing with the report is enough
    dois = {"m": {"D": j("DRAFT")}, "n": {"D": j("RETIDO")}}
    assert releitura.grupo("D", dois, ref) == releitura.RETEVE_SEM_ACHADO


def test_lista_tem_todos_os_duvidosos_e_controles_sorteados_e_e_sempre_a_mesma():
    exames = [f"E{i:03d}" for i in range(200)]
    ref = {x: r(i % 5 == 0) for i, x in enumerate(exames)}                       # 40 with a finding
    jul = {"m": {x: j("DRAFT" if i % 5 != 0 or i % 50 == 0 else "RETIDO") for i, x in enumerate(exames)}}
    jul["m"]["E001"] = j("RETIDO")                                               # one normal exam held
    duvidosos = {x for x in exames if releitura.grupo(x, jul, ref) in releitura.DUVIDOSOS}
    assert duvidosos == {"E000", "E050", "E100", "E150", "E001"}
    lista = releitura.escolher(jul, ref, exames, "semente")
    assert duvidosos <= set(lista) and len(lista) == len(set(lista)) == 5 + 15 + 15
    assert lista == releitura.escolher(jul, ref, exames, "semente") != releitura.escolher(jul, ref, exames, "outra")
    assert lista != sorted(lista)                                                # the order tells nothing
    grupos = [releitura.grupo(x, jul, ref) for x in lista]
    assert grupos.count(releitura.CONCORDA_NORMAL) == 15 and grupos.count(releitura.CONCORDA_ACHADO) == 15


# ---- a study with stored answers -------------------------------------------------------------------

@pytest.fixture
def rodado(tmp_path, monkeypatch):
    """60 exams. Reports (handed in as lines, neutral labels): every 6th has finding B. Model `m` releases
    everything except E002, so it misses the 10 findings and holds one normal exam."""
    e = est.criar(tmp_path, {"nome": "rx-01", "teste_pct": 30})
    exames = [f"E{i:03d}" for i in range(60)]
    e.saida.mkdir(exist_ok=True)
    (e.saida / "conferencia.json").write_text(json.dumps({
        "estudo_hash": e.hash, "incidencia": "PA", "detalhe": [{"id": x, "fora": [], "bloqueios": []} for x in exames]}), encoding="utf-8")
    for x in exames:
        ficha = e.saida / "imagens" / x / "exame.json"
        ficha.parent.mkdir(parents=True)
        ficha.write_text(json.dumps({"paciente": "p-" + x, "imagens": [{"incidencia": "PA", "nivel3": {"sha256": "d-" + x}}]}), encoding="utf-8")
    laudos = {x: ["FRASE B DIR."] if i % 6 == 0 else ["FRASE NORMAL 1."] for i, x in enumerate(exames)}
    monkeypatch.setattr(padrao_cmd, "linhas_dos_laudos", lambda _: laudos)
    padrao_cmd.caminho(e).parent.mkdir()
    padrao_cmd.caminho(e).write_text(json.dumps(PADRAO_BRUTO), encoding="utf-8")
    padrao_cmd.compilar(e)
    padrao = padrao_cmd.carregar_compilado(e)
    vinc = rodar.vinculos_esperados(padrao, None, rodar.digitais_das_imagens(e, exames, "PA"))
    for x in exames:
        texto = ACHADO if x == "E002" else LIMPA
        rodar.guardar(e, "m", [motor.Resposta(x, n, "ok", texto, vinculo=vinc[x]) for n in (1, 2)], padrao["_resumo"]["hash"])
    rodar._gravar_estado(e, "m", 60, 60, time.time(), rodando=False)
    return e


def test_lista_so_depois_de_rodar_tudo_e_e_feita_uma_vez(rodado, capsys):
    rodar._gravar_estado(rodado, "m", 10, 60, time.time(), rodando=False)
    with pytest.raises(ErroDeUso, match="ainda não terminou"):
        painel.lista_de_releitura(rodado)
    rodar._gravar_estado(rodado, "m", 60, 60, time.time(), rodando=False)
    assert main(["--pasta", str(rodado.pasta), "releitura", "--criar"]) == 0
    saida = capsys.readouterr().out
    lista = releitura.ler_lista(rodado)
    assert "Lista de releitura criada: 26 exames, 0 já lidos" in saida   # 10 missed + 1 held normal + 15 controls
    assert {f"E{i:03d}" for i in range(0, 60, 6)} | {"E002"} <= set(lista)
    guardado = (rodado.saida / "releitura" / "lista.json").read_text(encoding="utf-8")
    assert "achado" not in guardado and "liberou" not in guardado          # the file gives no reason
    assert painel.lista_de_releitura(rodado) == (lista, False)             # made once
    assert main(["--pasta", str(rodado.pasta)]) == 0 and "Releitura cega" in capsys.readouterr().out


# ---- the reading page ------------------------------------------------------------------------------

def test_pagina_mostra_o_formulario_e_nada_que_quebre_a_cegueira(rodado):
    padrao = padrao_cmd.carregar_compilado(rodado)
    pagina = leitura.pagina_do_exame(padrao, "E000", 1, 26, 0, "ficha")
    for esperado in ("PERGUNTA 1", "SIGNIFICADO NORMAL", "SIGNIFICADO B · direita", "SIGNIFICADO B · esquerda",
                     "não dá para decidir", "PERGUNTA 2", 'name="s:secao_1" value="achado_b_direita"', "/imagem?e=E000"):
        assert esperado in pagina
    for proibido in ("FRASE", "barra", "DRAFT", "retém", "http://", "https://", "<script src"):
        assert proibido not in pagina, proibido      # no report phrase, no policy, nothing loaded from outside


def test_formulario_vira_a_mesma_resposta_do_modelo_e_passa_pela_leitura_estrita(rodado):
    padrao = padrao_cmd.carregar_compilado(rodado)
    painel.lista_de_releitura(rodado)
    exame = releitura.proximo(rodado)[0]
    marcou = {"s:secao_1": ["achado_b_esquerda"], "s:secao_2": ["achado_c"], "os:0": ["secao_2"], "od:0": ["  NOTA DO LEITOR  "], "od:1": [""]}
    resposta = leitura.resposta_do_formulario(padrao, marcou)
    assert resposta == {"secao_1": "achado_b_esquerda", "secao_2": ["achado_c"],
                        "outros_achados": [{"secao": "secao_2", "descricao": "NOTA DO LEITOR"}]}
    assert P.ler_resposta(padrao, resposta)["problemas"] == []
    # nothing ticked in a required section: not stored, and the reader is told
    vazia = leitura.resposta_do_formulario(padrao, {"s:secao_2": []})
    assert releitura.gravar_leitura(rodado, padrao, exame, vazia) == ["secao_1: sem resposta"]
    assert releitura.leituras(rodado) == {}
    assert releitura.gravar_leitura(rodado, padrao, "E-FORA-DA-LISTA", resposta) != []
    assert releitura.gravar_leitura(rodado, padrao, exame, resposta) == []
    assert releitura.proximo(rodado)[1:] == (1, 26) and releitura.proximo(rodado)[0] != exame
    # the reader corrects the same exam: the last reading is the one that counts
    assert releitura.gravar_leitura(rodado, padrao, exame, json.loads(LIMPA)) == []
    assert releitura.achados_da_releitura(rodado, padrao)[exame] is False and releitura.proximo(rodado)[1] == 1


def test_servidor_de_leitura_so_grava_formulario_vindo_da_propria_pagina(rodado):
    import threading
    import urllib.error
    import urllib.request
    padrao = padrao_cmd.carregar_compilado(rodado)
    painel.lista_de_releitura(rodado)
    s = leitura.servir(rodado, padrao, 0)
    assert s.server_address[0] == "127.0.0.1"                      # loopback only
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_port}"
    try:
        pagina = urllib.request.urlopen(base + "/").read().decode("utf-8")
        exame = releitura.proximo(rodado)[0]
        assert f"exame {exame}" in pagina and "caso 1 de 26" in pagina
        dados = f"exame={exame}&ficha=errada&s%3Asecao_1=normal".encode()
        with pytest.raises(urllib.error.HTTPError) as erro:
            urllib.request.urlopen(base + "/gravar", data=dados)
        assert erro.value.code == 403 and releitura.leituras(rodado) == {}
        ficha = pagina.split('name=ficha value="')[1].split('"')[0]
        urllib.request.urlopen(base + "/gravar", data=f"exame={exame}&ficha={ficha}&s%3Asecao_1=normal".encode())
        assert list(releitura.leituras(rodado)) == [exame]
        with pytest.raises(urllib.error.HTTPError) as erro:   # there is no image file in this test, and no path is guessed
            urllib.request.urlopen(base + "/imagem?e=..%2F..%2Festudo.yaml")
        assert erro.value.code == 404
    finally:
        s.shutdown()


# ---- what the panel counts -------------------------------------------------------------------------

def test_painel_conta_a_releitura_so_nos_casos_relidos(rodado):
    padrao = padrao_cmd.carregar_compilado(rodado)
    lista, _ = painel.lista_de_releitura(rodado)
    achado, limpa = json.loads(ACHADO), json.loads(LIMPA)
    # the reader confirms the finding in E000 and E006, sees nothing in E012, and sees nothing in the held normal E002
    for exame, resposta in (("E000", achado), ("E006", achado), ("E012", limpa), ("E002", limpa)):
        assert releitura.gravar_leitura(rodado, padrao, exame, resposta) == []
    d = painel.calcular(rodado)
    assert d["releitura"]["lista"] == 26 and d["releitura"]["lidos"] == 4
    soma = {c: sum(d["releitura"]["por_modelo"]["m"][g][c][k] for g in ("ajuste", "teste")) for c in
            ("liberou_laudo_achado", "reteve_laudo_normal") for k in ("relidos",)}
    assert soma == {"liberou_laudo_achado": 3, "reteve_laudo_normal": 1}
    viu = sorted(x for g in ("ajuste", "teste") for x in d["releitura"]["por_modelo"]["m"][g]["liberou_laudo_achado"]["exames_com_achado"])
    assert viu == ["E000", "E006"]
    html = painel.pagina(d)
    assert "Releitura cega" in html and "4 de 26 casos lidos" in html and "só para os casos relidos" in html
    # the closed test set stays closed for the re-reading too
    de_teste = set(conjuntos.do_conjunto(rodado, "teste"))
    ajuste = d["releitura"]["por_modelo"]["m"]["ajuste"]
    mostrados = {x for c in ajuste.values() for x in c["exames_com_achado"]}
    assert not mostrados & de_teste and all(x not in html for x in viu if x in de_teste)


def test_estudo_que_pediu_leitura_cega_e_ainda_nao_fez_e_avisado(rodado):
    d = painel.calcular(rodado)
    d["referencia"] = "as_duas"
    assert "radiobench releitura" in painel.pagina(d)
