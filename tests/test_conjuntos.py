"""The test set stays closed: fixed split, standard built from the tuning set only, panel gated.

By the project's rule no exam and no report file is created here. The study is described by its own
records, written by hand with neutral codes: the list of checked exams and one record per exam
(a patient code and the digest of an image that does not exist).
"""
import json
import time

import pytest

from radiobench import estudo as est
from radiobench.avaliacao import conjuntos
from radiobench.cli import main
from radiobench.execucao import motor, rodar
from radiobench.padrao import comando as padrao_cmd
from radiobench.painel import gerar as painel
from radiobench.tela import ErroDeUso

PADRAO_BRUTO = {
    "id": "neutro", "versao": 1, "exame": "teste", "instrucao_modelo": "INSTRUCAO.",
    "outros_achados": {"campo": "outros_achados", "barra": True},
    "secoes": [{"id": "secao_1", "rotulo": "S1", "pergunta": "P1", "obrigatoria": True, "multipla": False, "opcoes": [
        {"id": "normal", "significado": "N1", "frases": ["FRASE NORMAL 1."], "barra": False},
        {"id": "achado_b", "significado": "B", "frases": ["FRASE B."], "barra": True}]}],
}
LIMPA = '{"secao_1": "normal", "outros_achados": []}'


def registrar_exames(e, exames, pacientes=None):
    """What `radiobench conferir` leaves behind, by hand: the checked list and one record per exam."""
    e.saida.mkdir(exist_ok=True)
    (e.saida / "conferencia.json").write_text(json.dumps({
        "estudo_hash": e.hash, "incidencia": "PA",
        "detalhe": [{"id": x, "fora": [], "bloqueios": []} for x in exames]}), encoding="utf-8")
    for x in exames:
        ficha = e.saida / "imagens" / x / "exame.json"
        ficha.parent.mkdir(parents=True, exist_ok=True)
        ficha.write_text(json.dumps({"paciente": (pacientes or {}).get(x),
                                     "imagens": [{"incidencia": "PA", "nivel3": {"sha256": "digital-" + x}}]}), encoding="utf-8")


@pytest.fixture
def estudo(tmp_path):
    e = est.criar(tmp_path, {"nome": "rx-01"})
    exames = [f"E{i:03d}" for i in range(60)]
    registrar_exames(e, exames, {x: f"p{i // 2}" for i, x in enumerate(exames)})  # two exams per patient
    return e


def test_divisao_e_fixada_uma_vez_e_um_exame_nunca_muda_de_conjunto(estudo):
    d = conjuntos.fixar(estudo)
    exames = sorted(d["divisao"])
    assert set(d["divisao"].values()) == {"ajuste", "teste"} and set(d["por"].values()) == {"paciente"}
    assert all(d["divisao"][exames[i]] == d["divisao"][exames[i + 1]] for i in range(0, 60, 2))
    # later the patient codes change (or vanish) and new exams arrive: nobody already placed moves
    registrar_exames(estudo, exames + ["N001", "N002"], {x: "outro-" + x for x in exames})
    depois = conjuntos.fixar(estudo)
    assert all(depois["divisao"][x] == d["divisao"][x] for x in exames)
    assert {"N001", "N002"} <= set(depois["divisao"]) and depois["por"]["N001"] == "exame"
    assert conjuntos.do_conjunto(estudo, "ajuste") + conjuntos.do_conjunto(estudo, "teste") != []


def test_sem_conferir_ou_sem_imagem_preparada_nao_ha_divisao(tmp_path):
    e = est.criar(tmp_path, {"nome": "rx-01"})
    with pytest.raises(ErroDeUso, match="ainda não foram conferidos"):
        conjuntos.fixar(e)
    registrar_exames(e, ["E1"])
    (e.saida / "imagens" / "E1" / "exame.json").unlink()
    with pytest.raises(ErroDeUso, match="ainda não foram preparadas"):
        conjuntos.fixar(e)


def test_padrao_so_le_os_laudos_do_conjunto_de_ajuste(estudo, monkeypatch):
    """The report lines are handed in here (neutral labels), not read from files."""
    divisao = conjuntos.fixar(estudo)["divisao"]
    de_teste = {x for x, c in divisao.items() if c == "teste"}
    todos = {x: ["FRASE NORMAL 1."] if x not in de_teste else ["LINHA SO DO TESTE."] for x in divisao}
    todos["FORA-DO-ESTUDO"] = ["LINHA DE EXAME QUE NAO ESTA NO ESTUDO."]
    monkeypatch.setattr(padrao_cmd, "linhas_dos_laudos", lambda e: todos)
    laudos, n_teste = padrao_cmd.laudos_do_ajuste(estudo)
    assert set(laudos) == set(divisao) - de_teste and n_teste == len(de_teste)
    arquivo, lidos, linhas, n = padrao_cmd.inventario(estudo)
    assert (lidos, linhas, n) == (len(divisao) - len(de_teste), 1, len(de_teste))
    assert "TESTE" not in arquivo.read_text(encoding="utf-8") and "FORA" not in arquivo.read_text(encoding="utf-8")
    padrao_cmd.caminho(estudo).write_text(json.dumps(PADRAO_BRUTO), encoding="utf-8")
    r = padrao_cmd.compilar(estudo)
    assert r["laudos"] == len(divisao) - len(de_teste) and r["exames_de_teste_nao_lidos"] == len(de_teste)
    escrito = "".join(p.read_text(encoding="utf-8") for p in padrao_cmd.caminho(estudo).parent.iterdir())
    assert "LINHA SO DO TESTE" not in escrito


@pytest.fixture
def rodado(estudo, monkeypatch):
    """The same study with a compiled standard and two clean rounds stored for every exam, for model `m`."""
    monkeypatch.setattr(padrao_cmd, "linhas_dos_laudos", lambda e: {})
    padrao_cmd.caminho(estudo).parent.mkdir()
    padrao_cmd.caminho(estudo).write_text(json.dumps(PADRAO_BRUTO), encoding="utf-8")
    padrao_cmd.compilar(estudo)
    padrao = padrao_cmd.carregar_compilado(estudo)
    exames = sorted(conjuntos.fixar(estudo)["divisao"])
    vinc = rodar.vinculos_esperados(padrao, None, rodar.digitais_das_imagens(estudo, exames, "PA"))
    for x in exames:
        rodar.guardar(estudo, "m", [motor.Resposta(x, n, "ok", LIMPA, vinculo=vinc[x]) for n in (1, 2)], padrao["_resumo"]["hash"])
    rodar._gravar_estado(estudo, "m", len(exames), len(exames), time.time(), rodando=False)
    return estudo


def test_painel_mostra_so_o_ajuste_ate_o_teste_ser_aberto(rodado, capsys):
    pasta = str(rodado.pasta)
    assert main(["--pasta", pasta, "painel"]) == 0
    html = (rodado.saida / "painel.html").read_text(encoding="utf-8")
    assert "Conjunto de ajuste" in html and "fechado" in html and "<h2>Conjunto de teste" not in html
    assert "continua fechado" in capsys.readouterr().out
    assert conjuntos.aberturas(rodado) == []

    assert main(["--pasta", pasta, "painel", "--abrir-teste"]) == 2          # no terminal: asks for --sim, opens nothing
    assert conjuntos.aberturas(rodado) == []
    assert main(["--pasta", pasta, "painel", "--abrir-teste", "--sim"]) == 0
    html = (rodado.saida / "painel.html").read_text(encoding="utf-8")
    assert "<h2>Conjunto de teste" in html and "Conjunto de teste aberto" in html and "Aberturas registradas neste estudo: 1" in html
    assert main(["--pasta", pasta, "painel", "--abrir-teste", "--sim"]) == 0  # opening again records nothing new
    registro = conjuntos.aberturas(rodado)
    assert len(registro) == 1 and list(registro[0]["modelos"]) == ["m"] and registro[0]["modelos"]["m"]


def test_abertura_vale_para_um_padrao_e_para_os_modelos_daquele_momento(rodado):
    h = padrao_cmd.carregar_compilado(rodado)["_resumo"]["hash"]
    c = painel.calcular(rodado)["_configuracao"]["m"]
    assert conjuntos.abrir_teste(rodado, h, {"m": c}) and not conjuntos.abrir_teste(rodado, h, {"m": c})
    assert conjuntos.aberto_para(rodado, h, "m", c)
    assert not conjuntos.aberto_para(rodado, "outro-padrao", "m", c)     # the standard changed: closed again
    assert not conjuntos.aberto_para(rodado, h, "modelo-novo", "c2")     # a model added later: closed for it
    assert not conjuntos.aberto_para(rodado, h, "m", "outra-config")     # the same alias, another model: closed
    assert not conjuntos.aberto_para(rodado, h, "m", None)               # no counted answer: nothing to open
    assert not conjuntos.abrir_teste(rodado, h, {"sem-resposta": None})  # and nothing is recorded for it
    assert conjuntos.abrir_teste(rodado, h, {"m": c, "modelo-novo": "c2"}) and len(conjuntos.aberturas(rodado)) == 2
    dados = painel.calcular(rodado)
    assert "mais de uma vez" in painel.pagina(dados)


def test_abertura_gravada_so_com_o_apelido_nao_vale_mais(rodado):
    """An opening written by a version that recorded the alias only says nothing about which model it was."""
    h = padrao_cmd.carregar_compilado(rodado)["_resumo"]["hash"]
    (rodado.saida / "teste_aberto.json").write_text(json.dumps([{"quando": "x", "padrao": h, "modelos": ["m"]}]), encoding="utf-8")
    dados = painel.calcular(rodado)
    assert dados["teste_aberto"] == {"m": False}
    assert "fechou de novo" in painel.pagina(dados)


def test_mesmo_apelido_apontado_para_outro_modelo_fecha_o_teste(rodado):
    pasta = str(rodado.pasta)
    assert main(["--pasta", pasta, "painel", "--abrir-teste", "--sim"]) == 0
    assert painel.calcular(rodado)["teste_aberto"] == {"m": True}
    # the same alias, the same exams, answered again by a model with another configuration
    padrao = padrao_cmd.carregar_compilado(rodado)
    exames = sorted(conjuntos.fixar(rodado)["divisao"])
    vinc = rodar.vinculos_esperados(padrao, None, rodar.digitais_das_imagens(rodado, exames, "PA"))
    for x in exames:
        outro = {**vinc[x], "modelo": "outra-configuracao"}
        rodar.guardar(rodado, "m", [motor.Resposta(x, n, "ok", LIMPA, vinculo=outro) for n in (1, 2)], padrao["_resumo"]["hash"])
    dados = painel.calcular(rodado)
    assert dados["teste_aberto"] == {"m": False}
    html = painel.pagina(dados)
    assert "<h2>Conjunto de teste" not in html and "fechou de novo" in html
    assert main(["--pasta", pasta, "painel", "--abrir-teste", "--sim"]) == 0  # opening again is a new record
    assert len(conjuntos.aberturas(rodado)) == 2 and painel.calcular(rodado)["teste_aberto"] == {"m": True}


def test_texto_fixo_e_escolhido_no_ajuste_e_nao_muda_no_teste(rodado, monkeypatch):
    """Tuning-set reports say one thing and test-set reports another: the fixed text is the tuning one in both."""
    divisao = conjuntos.fixar(rodado)["divisao"]
    monkeypatch.setattr(padrao_cmd, "linhas_dos_laudos",
                        lambda e: {x: ["FRASE NORMAL 1."] if c == "ajuste" else ["FRASE B."] for x, c in divisao.items()})
    medidas = painel.calcular(rodado)["modelos"]["m"]["medidas"]
    n_ajuste, n_teste = (sum(c == g for c in divisao.values()) for g in ("ajuste", "teste"))
    assert (medidas["ajuste"]["texto_fixo_identico"]["k"], medidas["ajuste"]["texto_fixo_identico"]["n"]) == (n_ajuste, n_ajuste)
    assert (medidas["teste"]["texto_fixo_identico"]["k"], medidas["teste"]["texto_fixo_identico"]["n"]) == (0, n_teste)


def test_teste_nao_abre_antes_de_a_execucao_terminar(rodado):
    rodar._gravar_estado(rodado, "m", 10, 60, time.time(), rodando=False)
    with pytest.raises(ErroDeUso, match="ainda não terminou"):
        painel.abrir_teste(rodado)
    assert conjuntos.aberturas(rodado) == []


def test_simulacao_usa_so_o_conjunto_de_ajuste(rodado):
    n_ajuste = len(conjuntos.do_conjunto(rodado, "ajuste"))
    texto = painel.simular(rodado, {"barra": {"secao_1.achado_b": False}})
    assert f"{n_ajuste} de 60 exames" in texto and "conjunto de teste fica reservado" in texto
