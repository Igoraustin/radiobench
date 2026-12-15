"""The decision between DRAFT and held, on a standard made of neutral labels.

By the project's rule there is no report text here: sections are "secao_1", options are "achado_a",
phrases are "FRASE A". Model answers are typed by hand. No file of exam or report is created.
"""
import json

import pytest

from radiobench.avaliacao import metricas as met
from radiobench.metodos import formulario as form
from radiobench.padrao import motor as P

PADRAO = P.compilar({
    "id": "neutro", "versao": 1, "exame": "teste",
    "instrucao_modelo": "INSTRUCAO.",
    "lado": {"valores": {"direita": {"adjetivo": "DIR"}, "esquerda": {"adjetivo": "ESQ"}}},
    "outros_achados": {"campo": "outros_achados", "barra": True},
    "secoes": [
        {"id": "secao_1", "rotulo": "S1", "pergunta": "P1", "obrigatoria": True, "multipla": False, "opcoes": [
            {"id": "normal", "significado": "N1", "frases": ["FRASE NORMAL 1."], "barra": False},
            {"id": "achado_a", "significado": "A", "frases": ["FRASE A."], "barra": False, "cronico": True},
            {"id": "achado_b", "significado": "B", "frases": ["FRASE B {lado:adjetivo}."], "barra": True, "lado": True},
        ]},
        {"id": "secao_2", "rotulo": "S2", "pergunta": "P2", "obrigatoria": True, "multipla": True, "opcoes": [
            {"id": "normal", "significado": "N2", "frases": ["FRASE NORMAL 2."], "barra": False},
            {"id": "achado_c", "significado": "C", "frases": ["FRASE C."], "barra": True},
            {"id": "achado_d", "significado": "D", "frases": ["FRASE D."], "barra": False, "cronico": True},
        ]},
    ],
}, [])
PADRAO["_resumo"] = {"hash": "h"}

LIMPA = '{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": []}'
COM_CRONICO = '{"secao_1": "achado_a", "secao_2": ["achado_d"], "outros_achados": []}'
COM_ACHADO = '{"secao_1": "achado_b_direita", "secao_2": ["normal"], "outros_achados": []}'


def rodada(texto, estado="ok"):
    return {"estado": estado, "texto": texto}


# ---- the prompt never tells the policy -------------------------------------------------------------

def test_prompt_nao_menciona_a_politica_nem_as_frases():
    prompt = P.prompt(PADRAO)
    assert "barra" not in prompt.lower() and "FRASE" not in prompt
    assert "achado_b_direita ou achado_b_esquerda" in prompt and "incerto" in prompt
    outra = P.aplicar_politica(PADRAO, {"barra": {"secao_1.achado_b": False}})
    assert P.prompt(outra) == prompt  # another policy asks the model exactly the same thing


# ---- strict reading --------------------------------------------------------------------------------

@pytest.mark.parametrize("texto, trecho", [
    ("", "sem JSON"),
    ("não sei responder", "sem JSON"),
    ("{}", "sem resposta"),
    ("null", "sem JSON"),
    ('{"secao_1": "normal", "secao_2": ["normal"]', "sem JSON"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [],}', "JSON inválido"),
    ('{"secao_1": "achado_z", "secao_2": ["normal"], "outros_achados": []}', "id desconhecido"),
    ('{"secao_1": "Normal", "secao_2": ["normal"], "outros_achados": []}', "id desconhecido"),
    ('{"secao_1": "achado_b", "secao_2": ["normal"], "outros_achados": []}', "id desconhecido"),  # side is required
    ('{"secao_2": ["normal"], "outros_achados": []}', "secao_1: sem resposta"),
    ('{"secao_1": ["normal"], "secao_2": ["normal"], "outros_achados": []}', "esperava um id"),
    ('{"secao_1": "normal", "secao_2": [], "outros_achados": []}', "vazia"),
    ('{"secao_1": "normal", "secao_2": ["normal", "achado_c"], "outros_achados": []}', "exclusiva"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [], "extra": 1}', "campo desconhecido"),
    ('{"secao_1": "achado_b_direita", "secao_1": "normal", "secao_2": ["normal"], "outros_achados": []}', "chave repetida"),
    ('{"secao_1": "normal", "secao_2": ["normal"]}', "outros_achados: sem resposta"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": null}', "outros_achados: sem resposta"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": "nada"}', "outros_achados: esperava lista"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [{}]}', "item fora do formato"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [null]}', "item fora do formato"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": ["X"]}', "item fora do formato"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [{"secao": "secao_9", "descricao": "X"}]}', "item fora do formato"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [{"secao": "secao_1", "descricao": ""}]}', "item fora do formato"),
    ('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [{"secao": "secao_1", "descricao": "X", "a": 1}]}', "item fora do formato"),
    ('{"secao_1": "normal", "secao_2": "normal", "outros_achados": []}', "secao_2: esperava lista"),
    ('{"secao_1": 1, "secao_2": ["normal"], "outros_achados": []}', "id que não é texto"),
    ('{"secao_1": "normal", "secao_2": [["normal"]], "outros_achados": []}', "id que não é texto"),
    ('{"secao_1": null, "secao_2": ["normal"], "outros_achados": []}', "secao_1: sem resposta"),
    ('[]', "sem JSON"),
    ('{}', "sem resposta"),
])
def test_resposta_com_defeito_e_invalida_e_nunca_vai_para_draft(texto, trecho):
    lida = P.ler_texto(PADRAO, texto)
    assert any(trecho in p for p in lida["problemas"]), lida["problemas"]
    assert form.julgar_rodada(PADRAO, "ok", texto)["estado"] == form.INVALIDA
    assert form.julgar_exame(PADRAO, [rodada(texto), rodada(LIMPA)])["estado"] == "INVALIDA"
    assert form.julgar_exame(PADRAO, [rodada(LIMPA), rodada(texto)])["estado"] == "INVALIDA"


def test_json_dentro_de_cerca_de_codigo_e_aceito():
    assert P.ler_texto(PADRAO, "```json\n" + LIMPA + "\n```")["problemas"] == []


# ---- the fail-safe decision ------------------------------------------------------------------------

def test_draft_so_com_todas_as_rodadas_limpas():
    j = form.julgar_exame(PADRAO, [rodada(LIMPA), rodada(LIMPA)])
    assert j["estado"] == "DRAFT" and j["pre_laudo"] == "FRASE NORMAL 1.\nFRASE NORMAL 2."


@pytest.mark.parametrize("rodadas, estado", [
    ([rodada(LIMPA), rodada(COM_ACHADO)], "RETIDO"),
    ([rodada(COM_ACHADO), rodada(LIMPA)], "RETIDO"),
    ([rodada(LIMPA), rodada("", "erro_api")], "ERRO_API"),      # one round failed: never "as if it were clean"
    ([rodada("", "erro_api"), rodada(LIMPA)], "ERRO_API"),
    ([rodada(LIMPA), rodada("", "sem_resposta")], "ERRO_API"),
    ([rodada(LIMPA), rodada("", "vazia")], "INVALIDA"),
    ([rodada(LIMPA), None], "ERRO_API"),                        # no stored answer for round 2
    ([rodada(LIMPA)], "ERRO_API"),                              # only one round was done
    ([], "ERRO_API"),
    ([rodada(LIMPA), rodada('{"secao_1": "incerto", "secao_2": ["normal"], "outros_achados": []}')], "INCERTO"),
    ([rodada(LIMPA), rodada('{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [{"secao": "secao_1", "descricao": "X"}]}')], "RETIDO"),
    ([rodada(COM_ACHADO), rodada("", "erro_api")], "RETIDO"),   # a finding is reported even when the other round failed
])
def test_qualquer_coisa_diferente_de_tudo_limpo_retem(rodadas, estado):
    j = form.julgar_exame(PADRAO, rodadas)
    assert j["estado"] == estado and j["pre_laudo"] is None


def test_tres_rodadas_planejadas_exigem_tres_respostas():
    assert form.julgar_exame(PADRAO, [rodada(LIMPA), rodada(LIMPA)], planejadas=3)["estado"] == "ERRO_API"
    assert form.julgar_exame(PADRAO, [rodada(LIMPA)] * 3, planejadas=3)["estado"] == "DRAFT"


def test_linhas_cronicas_de_qualquer_rodada_entram_no_pre_laudo():
    j = form.julgar_exame(PADRAO, [rodada(LIMPA), rodada(COM_CRONICO)])
    assert j["estado"] == "DRAFT" and j["pre_laudo"] == "FRASE A.\nFRASE D."
    j = form.julgar_exame(PADRAO, [rodada(COM_CRONICO), rodada(LIMPA)])
    assert j["pre_laudo"] == "FRASE A.\nFRASE D."
    assert not j["mudou_entre_rodadas"]
    assert form.julgar_exame(PADRAO, [rodada(LIMPA), rodada(COM_ACHADO)])["mudou_entre_rodadas"]


# ---- policy ----------------------------------------------------------------------------------------

def test_outra_politica_muda_a_decisao_sem_mudar_a_resposta():
    solta_b = P.aplicar_politica(PADRAO, {"barra": {"secao_1.achado_b": False}})
    j = form.julgar_exame(solta_b, [rodada(COM_ACHADO), rodada(COM_ACHADO)])
    assert j["estado"] == "DRAFT" and j["pre_laudo"] == "FRASE B DIR.\nFRASE NORMAL 2."
    prende_a = P.aplicar_politica(PADRAO, {"barra": {"secao_1.achado_a": True}})
    assert form.julgar_exame(prende_a, [rodada(COM_CRONICO), rodada(LIMPA)])["estado"] == "RETIDO"
    assert P.politica_de(PADRAO)["barra"]["secao_1.achado_b"] is True  # the original is untouched
    with pytest.raises(P.PadraoError):
        P.aplicar_politica(PADRAO, {"barra": {"secao_9.nada": True}})


def test_politica_pode_soltar_outros_achados():
    texto = '{"secao_1": "normal", "secao_2": ["normal"], "outros_achados": [{"secao": "secao_1", "descricao": "X"}]}'
    solta = P.aplicar_politica(PADRAO, {"outros_achados": False})
    assert form.julgar_exame(solta, [rodada(texto), rodada(texto)])["estado"] == "DRAFT"


# ---- the numbers -----------------------------------------------------------------------------------

def test_wilson_e_mcnemar():
    lo, hi = met.wilson(9, 10)
    assert 0.59 < lo < 0.60 and 0.98 < hi < 0.99
    assert met.wilson(0, 0) is None and met.taxa(0, 0)["valor"] is None
    assert met.mcnemar_exato(0, 0) is None
    assert met.mcnemar_exato(2, 4) == pytest.approx(0.6875)
    assert met.mcnemar_exato(0, 6) == pytest.approx(0.03125)


def test_referencia_e_medidas():
    # the "reports" are the standard's own placeholder phrases
    laudos = {
        "E1": ["FRASE NORMAL 1.", "FRASE NORMAL 2."],
        "E2": ["FRASE A.", "FRASE NORMAL 2."],
        "E3": ["FRASE B DIR.", "FRASE NORMAL 2."],          # holds
        "E4": ["FRASE NORMAL 1.", "FRASE C."],              # holds
        "E5": ["FRASE NORMAL 1.", "LINHA FORA DO PADRAO."],  # holds: not in the standard
        "E6": ["FRASE NORMAL 1.", "FRASE NORMAL 2."],
    }
    ref = met.referencia(PADRAO, laudos)
    assert [ref[e]["positivo"] for e in laudos] == [False, False, True, True, True, False]
    assert ref["E3"]["achados"] == ["secao_1.achado_b"] and ref["E5"]["achados"] == ["fora_do_padrao"]
    assert ref["E5"]["texto"] is None and ref["E2"]["texto"] == "FRASE A.\nFRASE NORMAL 2."

    guardadas = {}
    def guarda(exame, r1, r2):
        for n, t in ((1, r1), (2, r2)):
            guardadas[("m", exame, n)] = {"estado": "ok" if t else "erro_api", "texto": t, "padrao": "h"}
    guarda("E1", LIMPA, LIMPA)            # DRAFT, right
    guarda("E2", LIMPA, LIMPA)            # DRAFT, right decision, missed the chronic line
    guarda("E3", COM_ACHADO, COM_ACHADO)  # held, described right
    guarda("E4", LIMPA, LIMPA)            # DRAFT, wrong: a finding was released
    guarda("E5", COM_ACHADO, LIMPA)       # held, for another reason
    guarda("E6", LIMPA, "")               # held by a failed call
    julgados = met.julgar_modelo(PADRAO, "m", list(laudos), guardadas)
    assert [julgados[e]["estado"] for e in laudos] == ["DRAFT", "DRAFT", "RETIDO", "DRAFT", "RETIDO", "ERRO_API"]
    m = met.medir(julgados, ref, list(laudos))
    assert (m["cobertura"]["k"], m["cobertura"]["n"]) == (3, 6)
    assert (m["risco"]["k"], m["risco"]["n"]) == (1, 3) and m["perdidos"] == ["E4"]
    assert (m["sensibilidade"]["k"], m["sensibilidade"]["n"]) == (2, 3)
    assert (m["especificidade"]["k"], m["especificidade"]["n"]) == (2, 3)
    assert m["estados"] == {"DRAFT": 3, "RETIDO": 2, "INCERTO": 0, "INVALIDA": 0, "ERRO_API": 1}
    assert m["respondidos"] == 5 and (m["estabilidade"]["k"], m["estabilidade"]["n"]) == (1, 5)
    assert (m["texto_identico"]["k"], m["texto_identico"]["n"]) == (1, 3)  # E1 equal; E2 lost its chronic line; E4 differs
    # the fixed text is chosen outside, in the tuning set, and used as given; without one it does not apply
    assert m["texto_fixo_identico"]["n"] == 0 and m["texto_fixo_identico"]["valor"] is None
    assert met.texto_mais_comum(ref, ["E1", "E2", "E6"]) == ref["E1"]["texto"] and met.texto_mais_comum(ref, ["E5"]) is None
    assert met.texto_mais_comum(ref, ["E4", "E2"]) == ref["E2"]["texto"]  # a tie: the first in exam order
    fixo = met.medir(julgados, ref, list(laudos), ref["E2"]["texto"])["texto_fixo_identico"]
    assert (fixo["k"], fixo["n"]) == (1, 3)  # only E2, although another text is more frequent in these exams
    assert m["por_achado"]["secao_1.achado_b"] == {"exames": 1, "encaminhou_certo": 1, "descreveu_certo": 1}
    assert m["por_achado"]["secao_2.achado_c"] == {"exames": 1, "encaminhou_certo": 0, "descreveu_certo": 0}
    assert m["por_achado"]["fora_do_padrao"] == {"exames": 1, "encaminhou_certo": 1, "descreveu_certo": None}

    # an answer made under another version of the standard does not count
    guardadas[("m", "E1", 1)]["padrao"] = "outro"
    assert met.julgar_modelo(PADRAO, "m", ["E1"], guardadas)["E1"]["estado"] == "ERRO_API"


def test_medidas_sem_denominador_nao_quebram():
    m = met.medir({}, {}, [])
    assert m["cobertura"]["valor"] is None and m["sensibilidade"]["valor"] is None and m["risco"]["valor"] is None


def test_comparacao_pareada():
    ref = {f"E{i}": {"positivo": i <= 3} for i in range(1, 7)}
    a = {f"E{i}": {"estado": "DRAFT" if i in (1, 4, 5) else "RETIDO"} for i in range(1, 7)}
    b = {f"E{i}": {"estado": "DRAFT" if i in (2, 3, 4) else "RETIDO"} for i in range(1, 7)}
    c = met.comparar(a, b, ref, list(ref))
    assert (c["perdidos_so_por_a"], c["perdidos_so_por_b"]) == (1, 2)
    assert (c["liberados_so_por_a"], c["liberados_so_por_b"]) == (2, 2)


def test_divisao_ajuste_teste_e_por_paciente_e_sempre_a_mesma(tmp_path):
    from radiobench import estudo as est
    e = est.criar(tmp_path, {"nome": "rx-01"})
    exames = [f"E{i:03d}" for i in range(200)]
    pacientes = {x: f"p{i // 2}" for i, x in enumerate(exames)}  # two exams per patient
    c = met.conjuntos(e, exames, pacientes)
    assert c == met.conjuntos(e, exames, pacientes)
    assert all(c[exames[i]] == c[exames[i + 1]] for i in range(0, 200, 2))  # a patient never sits in both sets
    assert 35 < sum(v == "teste" for v in c.values()) < 85                    # about 30%
    assert json.dumps(c)  # plain data


def test_respostas_guardadas_a_ultima_vale(tmp_path):
    from radiobench import estudo as est
    from radiobench.execucao import motor, rodar
    e = est.criar(tmp_path, {"nome": "rx-01"})
    rodar.guardar(e, "m", [motor.Resposta("E1", 1, "erro_api", erro="HTTP 500"), motor.Resposta("E1", 2, "ok", LIMPA)], "h")
    rodar.guardar(e, "m", [motor.Resposta("E1", 1, "ok", LIMPA)], "h")  # tried again later and it worked
    g = rodar.respostas_guardadas(e)
    assert len(g) == 2 and g[("m", "E1", 1)]["estado"] == "ok"
    assert met.julgar_modelo(PADRAO, "m", ["E1"], g)["E1"]["estado"] == "DRAFT"
    assert not rodar.completo(e) and rodar.ler_estado(e) is None


def test_resposta_de_outro_vinculo_conta_como_sem_resposta(tmp_path):
    """A stored answer that was given for another image, prompt or model is not this exam's answer."""
    from radiobench import estudo as est
    from radiobench.execucao import motor, rodar
    e = est.criar(tmp_path, {"nome": "rx-01"})
    certo, outro = {"imagens": "i1", "pedido": "p", "modelo": "m"}, {"imagens": "i2", "pedido": "p", "modelo": "m"}
    rodar.guardar(e, "m", [motor.Resposta("E1", 1, "ok", LIMPA, vinculo=certo), motor.Resposta("E1", 2, "ok", LIMPA, vinculo=outro)], "h")
    g = rodar.respostas_guardadas(e)
    aceita = lambda exame, linha: rodar.vale(linha, certo)
    assert met.julgar_modelo(PADRAO, "m", ["E1"], g)["E1"]["estado"] == "DRAFT"            # without the check: the old defect
    assert met.julgar_modelo(PADRAO, "m", ["E1"], g, aceita)["E1"]["estado"] == "ERRO_API"  # round 2 does not count
