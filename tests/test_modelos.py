"""Models, the destination lock and the engine, against a fake model on this machine (loopback only).

Only short text questions are sent here: no image, no exam, no report.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from radiobench import estudo as est, modelos as mod
from radiobench.cli import main
from radiobench.execucao import conexao, motor
from radiobench.tela import ErroDeUso

CHAVE = "segredo-de-teste-123"
FALSA = "sk-" + "abc" * 8  # looks like a key; built here so no key-shaped text sits in the repository


class Falso(BaseHTTPRequestHandler):
    """Speaks the OpenAI chat format. The model name chooses the behaviour."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        self.server.chamadas.append(corpo["model"])
        self.server.autorizacoes.add(self.headers.get("Authorization", ""))
        nome = corpo["model"]
        pergunta = json.dumps(corpo["messages"])
        if nome == "sem-autorizacao" or "QUEBRA" in pergunta:
            status, dados = (401 if nome == "sem-autorizacao" else 400), {"error": {"message": "recusado", "type": "erro"}}
        else:
            conteudo = "" if nome == "vazio" else "ok"
            status, dados = 200, {"id": "x", "object": "chat.completion", "created": 0, "model": nome,
                                  "choices": [{"index": 0, "finish_reason": "stop",
                                               "message": {"role": "assistant", "content": conteudo}}],
                                  "usage": {"prompt_tokens": 11, "completion_tokens": 2, "total_tokens": 13}}
        bruto = json.dumps(dados).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)


@pytest.fixture
def servidor():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    s.chamadas, s.autorizacoes = [], set()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setenv("CHAVE_DE_TESTE", CHAVE)
    p = tmp_path / "estudo-teste"
    p.mkdir()
    assert main(["--pasta", str(p), "novo-estudo", "--padrao"]) == 0
    return p


def configurar(pasta: Path, servidor, *nomes, extra: str = "") -> None:
    blocos = "".join(f"  - id: {n}\n    endereco: http://127.0.0.1:{servidor.server_port}/v1\n    nome: {n}\n"
                     f"    chave_env: CHAVE_DE_TESTE\n{extra}" for n in nomes)
    (pasta / mod.ARQUIVO).write_text("modelos:\n" + blocos, encoding="utf-8")


# ---- modelos.yaml ----------------------------------------------------------------------------------

def test_arquivo_recem_criado_nao_tem_modelo(pasta):
    assert (pasta / mod.ARQUIVO).is_file() and mod.carregar(pasta) == []


def test_modelo_bem_escrito(pasta):
    (pasta / mod.ARQUIVO).write_text(
        "modelos:\n  - id: a\n    endereco: http://localhost:8000/v1/\n    nome: org/modelo\n    chave_env: K\n"
        "    preco_entrada_usd_por_milhao: 0.5\n    preco_saida_usd_por_milhao: 2\n", encoding="utf-8")
    m = mod.carregar(pasta)[0]
    assert (m.id, m.endereco, m.nome, m.chave_env) == ("a", "http://localhost:8000/v1", "org/modelo", "K")
    assert m.custo(1_000_000, 500_000) == 1.5


@pytest.mark.parametrize("texto, trecho", [
    ("modelos:\n  - id: a\n    nome: x\n", "falta `endereco`"),
    ("modelos:\n  - id: a\n    endereco: servidor\n    nome: x\n", "http://"),
    ("modelos:\n  - id: a\n    endereco: http://h/v1\n    nome: x\n  - id: a\n    endereco: http://h/v1\n    nome: y\n", "mais de uma vez"),
    ("modelos:\n  - id: a\n    endereco: http://h/v1\n    nome: x\n    chave: " + FALSA + "\n", "chave escrita no arquivo"),
    ("modelos: [1, 2]\n", "lista de blocos"),
    ("modelos:\n  - id: a\n   nome: [\n", "fora do formato"),
])
def test_modelo_mal_escrito_diz_o_que_esta_errado(pasta, texto, trecho):
    (pasta / mod.ARQUIVO).write_text(texto, encoding="utf-8")
    with pytest.raises(ErroDeUso) as e:
        mod.carregar(pasta)
    assert trecho in e.value.mensagem and FALSA not in e.value.mensagem


# ---- where exams may go ----------------------------------------------------------------------------

def test_esta_maquina_e_rede_interna_sao_sempre_permitidas():
    for endereco in ("http://localhost:8000/v1", "http://127.0.0.1:1/v1", "http://10.0.0.5/v1", "http://192.168.1.20:8000/v1"):
        assert mod.destino_permitido(endereco, [])


def test_endereco_de_fora_so_com_aprovacao():
    fora = "https://api.exemplo.test/v1"
    assert not mod.destino_permitido(fora, [])
    assert mod.destino_permitido(fora, ["https://api.exemplo.test"])
    assert not mod.destino_permitido(fora, ["https://outro.exemplo.test"])
    assert not mod.destino_permitido("http://api.exemplo.test/v1", ["https://api.exemplo.test"])      # other scheme
    assert not mod.destino_permitido("https://api.exemplo.test:8443/v1", ["https://api.exemplo.test"])  # other port
    assert not mod.destino_permitido("http://servidor-interno/v1", [])  # a name may point anywhere
    assert not mod.destino_permitido("http://8.8.8.8/v1", [])


def test_motor_recusa_destino_nao_aprovado_sem_chamar(pasta):
    m = mod.Modelo("fora", "https://api.exemplo.test/v1", "x")
    with pytest.raises(ErroDeUso) as e:
        motor.chamar(est.carregar(pasta), m, [motor.Pedido("p", "oi")])
    assert "não está entre os destinos aprovados" in e.value.mensagem
    assert not (pasta / "saida" / "execucao").exists()


# ---- connection test in step 2 ---------------------------------------------------------------------

def test_conferir_testa_o_modelo_uma_vez_so(pasta, servidor, capsys):
    configurar(pasta, servidor, "bom")
    capsys.readouterr()
    assert main(["--pasta", str(pasta), "conferir"]) == 1  # no exam yet, so the study cannot go on
    out = capsys.readouterr().out
    assert "ok      bom  (respondeu)" in out and "Falta ter pelo menos um exame pronto e ter o padrão de laudo compilado." in out
    assert servidor.chamadas == ["bom"] and servidor.autorizacoes == {f"Bearer {CHAVE}"}

    assert main(["--pasta", str(pasta), "conferir"]) == 1
    assert "já tinha respondido antes; não chamei de novo" in capsys.readouterr().out
    assert servidor.chamadas == ["bom"]  # still one call

    diario = motor.diario(est.carregar(pasta))
    assert [(l["chamadas_novas"], l["do_cache"]) for l in diario] == [(1, 0), (0, 1)]
    assert not (pasta / "saida" / "execucao").exists()  # a connection test does not count as running the study


def test_modelo_que_recusa_aparece_com_o_que_fazer_e_sem_vazar_nada(pasta, servidor, capsys):
    configurar(pasta, servidor, "sem-autorizacao")
    capsys.readouterr()
    assert main(["--pasta", str(pasta), "conferir"]) == 1
    saida = capsys.readouterr()
    assert "FALTA   sem-autorizacao: não respondeu (HTTP 401)" in saida.out and "O que fazer" in saida.out
    guardado = "".join(p.read_text(encoding="utf-8", errors="replace")
                       for p in (pasta / "saida").rglob("*") if p.suffix in {".json", ".jsonl"})
    for segredo in (CHAVE, conexao.PERGUNTA):
        assert segredo not in saida.out and segredo not in saida.err and segredo not in guardado
    assert main(["--pasta", str(pasta), "conferir"]) == 1
    assert len(servidor.chamadas) == 2  # an error is never kept as an answer: it is tried again


def test_modelo_sem_chave_nao_e_chamado(pasta, servidor, capsys, monkeypatch):
    configurar(pasta, servidor, "bom")
    monkeypatch.delenv("CHAVE_DE_TESTE")
    capsys.readouterr()
    assert main(["--pasta", str(pasta), "conferir"]) == 1
    assert "FALTA   bom: sem chave (CHAVE_DE_TESTE)" in capsys.readouterr().out and servidor.chamadas == []
    (pasta / ".env").write_text(f"CHAVE_DE_TESTE={CHAVE}\n", encoding="utf-8")  # the study's own .env also works
    assert main(["--pasta", str(pasta), "conferir"]) == 1
    assert servidor.chamadas == ["bom"]


def test_modelo_fora_dos_destinos_nao_e_chamado(pasta, capsys):
    (pasta / mod.ARQUIVO).write_text("modelos:\n  - id: fora\n    endereco: https://api.exemplo.test/v1\n    nome: x\n",
                                     encoding="utf-8")
    capsys.readouterr()
    assert main(["--pasta", str(pasta), "conferir"]) == 1
    assert "FALTA   fora: recusado, fica em https://api.exemplo.test/v1" in capsys.readouterr().out


def test_comparacao_precisa_de_dois_modelos(tmp_path, servidor, capsys, monkeypatch):
    monkeypatch.setenv("CHAVE_DE_TESTE", CHAVE)
    assert main(["--pasta", str(tmp_path), "novo-estudo", "--padrao", "--nome", "rx-01", "--testes", "triagem,comparacao"]) == 0
    configurar(tmp_path, servidor, "bom")
    capsys.readouterr()
    assert main(["--pasta", str(tmp_path), "conferir"]) == 1
    out = capsys.readouterr().out
    assert "precisam de 2 modelo(s) funcionando; há 1" in out and "ter 2 modelo(s) funcionando" in out


def test_status_mostra_exames_e_modelos(pasta, servidor, capsys):
    configurar(pasta, servidor, "bom")
    main(["--pasta", str(pasta), "conferir"])
    capsys.readouterr()
    assert main(["--pasta", str(pasta)]) == 0
    assert "[ ] 2. Necessário          nenhum exame pronto | 1 modelo(s) ok | sem padrão de laudo" in capsys.readouterr().out


# ---- the engine ------------------------------------------------------------------------------------

def test_motor_devolve_uma_resposta_por_pedido_e_rodada(pasta, servidor):
    configurar(pasta, servidor, "bom", extra="    preco_entrada_usd_por_milhao: 1000\n    preco_saida_usd_por_milhao: 5000\n")
    e, m = est.carregar(pasta), mod.carregar(pasta)[0]
    pedidos = [motor.Pedido("a", "pergunta um"), motor.Pedido("b", "QUEBRA"), motor.Pedido("c", "pergunta tres")]
    r = motor.chamar(e, m, pedidos, rodadas=2)
    assert [(x.pedido, x.rodada, x.estado) for x in r] == [
        ("a", 1, "ok"), ("a", 2, "ok"), ("b", 1, "erro_api"), ("b", 2, "erro_api"), ("c", 1, "ok"), ("c", 2, "ok")]
    assert r[2].erro == "HTTP 400" and r[2].texto == "" and "QUEBRA" not in r[2].erro
    assert len(servidor.chamadas) == 6 and not any(x.do_cache for x in r)
    linha = motor.anotar(e, "teste", m, r)
    assert (linha["chamadas_novas"], linha["erros"], linha["tokens_entrada"], linha["tokens_saida"]) == (4, 2, 44, 8)
    assert linha["custo_usd"] == pytest.approx((44 * 1000 + 8 * 5000) / 1e6) == motor.gasto(e)

    de_novo = motor.chamar(e, m, pedidos, rodadas=2)
    assert [x.do_cache for x in de_novo] == [True, True, False, False, True, True]
    assert len(servidor.chamadas) == 8  # only the two failed ones were tried again
    assert (pasta / "saida" / "cache").is_dir() and (pasta / "saida" / "execucao" / "registros").is_dir()


def test_resposta_vazia_tem_estado_proprio(pasta, servidor):
    configurar(pasta, servidor, "vazio")
    r = motor.chamar(est.carregar(pasta), mod.carregar(pasta)[0], [motor.Pedido("a", "oi")])
    assert r[0].estado == "vazia" and r[0].texto == ""


def test_cada_estudo_tem_o_seu_cache(tmp_path, servidor, monkeypatch):
    monkeypatch.setenv("CHAVE_DE_TESTE", CHAVE)
    for nome in ("um", "dois"):
        p = tmp_path / nome
        p.mkdir()
        assert main(["--pasta", str(p), "novo-estudo", "--padrao"]) == 0
        configurar(p, servidor, "bom")
        motor.chamar(est.carregar(p), mod.carregar(p)[0], [motor.Pedido("a", "mesma pergunta")])
        assert (p / "saida" / "cache").is_dir()
    assert len(servidor.chamadas) == 2  # the second study did not reuse the first study's answer


# ---- every answer is bound to what was asked and to whom --------------------------------------------

def test_vinculo_muda_com_imagem_pedido_e_modelo():
    a = mod.Modelo("apelido", "http://127.0.0.1:1/v1", "modelo-um")
    v = motor.vinculo(a, "pergunta", ["sha-1"])
    assert motor.vinculo(a, "pergunta", ["sha-1"]) == v
    outra_imagem, outro_pedido = motor.vinculo(a, "pergunta", ["sha-2"]), motor.vinculo(a, "outra pergunta", ["sha-1"])
    assert outra_imagem["imagens"] != v["imagens"] and outra_imagem["pedido"] == v["pedido"]
    assert outro_pedido["pedido"] != v["pedido"] and outro_pedido["imagens"] == v["imagens"]
    assert motor.vinculo(a, "pergunta", ["sha-1"], {"type": "object"})["pedido"] != v["pedido"]
    # same alias, another model behind it: name, address or generation settings
    for trocado in (mod.Modelo("apelido", "http://127.0.0.1:1/v1", "modelo-dois"),
                    mod.Modelo("apelido", "http://127.0.0.1:2/v1", "modelo-um"),
                    mod.Modelo("apelido", "http://127.0.0.1:1/v1", "modelo-um", max_tokens=100)):
        assert motor.vinculo(trocado, "pergunta", ["sha-1"])["modelo"] != v["modelo"]
    assert motor.vinculo(None, "pergunta", ["sha-1"])["modelo"] is None


def test_resposta_traz_o_vinculo_e_o_nome_que_o_servidor_deu(pasta, servidor):
    configurar(pasta, servidor, "bom")
    e, m = est.carregar(pasta), mod.carregar(pasta)[0]
    r = motor.chamar(e, m, [motor.Pedido("a", "pergunta um"), motor.Pedido("b", "QUEBRA")])
    assert r[0].vinculo == motor.vinculo(m, "pergunta um", []) and r[0].modelo_servidor == "bom"
    assert r[1].estado == "erro_api" and r[1].vinculo == motor.vinculo(m, "QUEBRA", [])


def test_mesmo_apelido_com_outro_modelo_atras_nao_reaproveita_resposta(pasta, servidor):
    """The reviewer's case: the institution keeps the alias and changes the model it points to."""
    from radiobench.execucao import rodar
    def configurar_apelido(nome):
        (pasta / mod.ARQUIVO).write_text(
            f"modelos:\n  - id: apelido\n    endereco: http://127.0.0.1:{servidor.server_port}/v1\n    nome: {nome}\n"
            "    chave_env: CHAVE_DE_TESTE\n", encoding="utf-8")
        return mod.carregar(pasta)[0]
    e = est.carregar(pasta)
    antes = configurar_apelido("bom")
    r1 = motor.chamar(e, antes, [motor.Pedido("E1", "pergunta")])
    rodar.guardar(e, antes.id, r1, "h")
    depois = configurar_apelido("outro-bom")
    linha = rodar.respostas_guardadas(e)[("apelido", "E1", 1)]
    assert rodar.vale(linha, motor.vinculo(antes, "pergunta", []))
    assert not rodar.vale(linha, motor.vinculo(depois, "pergunta", []))      # not the new model's answer
    assert rodar.vale(linha, motor.vinculo(depois, "pergunta", []), conferir_modelo=False)
    assert not rodar.vale({"estado": "ok", "texto": "x"}, motor.vinculo(antes, "pergunta", []))  # no binding: never valid
    r2 = motor.chamar(e, depois, [motor.Pedido("E1", "pergunta")])
    assert servidor.chamadas == ["bom", "outro-bom"] and not r2[0].do_cache and r2[0].modelo_servidor == "outro-bom"
