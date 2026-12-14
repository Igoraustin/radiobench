"""The locked study, the questions and the messages. No network.

By the project's rule these tests create no exam and no report file, real or invented. Everything that
depends on images or reports (`radiobench conferir`) is verified with real exams inside the institution.
"""
from pathlib import Path

import pytest

from radiobench import estudo as est
from radiobench.assistente import perguntas
from radiobench.cli import main
from radiobench.entrada import conferir as conf
from radiobench.tela import ErroDeUso


@pytest.fixture
def pasta(tmp_path):
    """An empty study folder, created with the suggested answers."""
    p = tmp_path / "estudo-teste"
    p.mkdir()
    assert main(["--pasta", str(p), "novo-estudo", "--padrao"]) == 0
    return p


def rodar(pasta: Path, *args) -> int:
    return main(["--pasta", str(pasta), *args])


# ---- the four-step screen --------------------------------------------------------------------------

def test_sem_estudo_mostra_como_comecar(tmp_path, capsys):
    assert rodar(tmp_path) == 0
    out = capsys.readouterr().out
    assert "radiobench novo-estudo" in out and "COMECE_AQUI.md" in out


def test_estudo_novo_mostra_os_quatro_passos(pasta, capsys):
    capsys.readouterr()
    assert rodar(pasta) == 0
    out = capsys.readouterr().out
    assert "ESTUDO estudo-teste" in out
    assert "[x] 1. Testes escolhidos   triagem, pré-laudo" in out
    assert "[ ] 2. Necessário          ainda não conferido" in out
    assert "[ ] 3. Rodar" in out and "[ ] 4. Resultado" in out
    assert "radiobench conferir" in out
    assert rodar(pasta, "status") == 0


def test_estudo_cria_as_pastas_e_o_protocolo(pasta):
    assert (pasta / "entrada" / "exames").is_dir() and (pasta / "saida" / "trava.json").is_file()
    texto = (pasta / est.PROTOCOLO).read_text(encoding="utf-8")
    assert "concordância com o laudo, não acurácia" in texto
    assert "O radiologista sempre assina" in texto
    assert est.carregar(pasta).hash in texto


def test_varios_testes_no_mesmo_estudo(tmp_path, capsys):
    assert rodar(tmp_path, "novo-estudo", "--padrao", "--nome", "rx-01",
                 "--testes", "triagem,pre_laudo,comparacao,estabilidade") == 0
    capsys.readouterr()
    assert rodar(tmp_path) == 0
    assert "triagem, pré-laudo, comparação, estabilidade" in capsys.readouterr().out


# ---- the lock --------------------------------------------------------------------------------------

def test_estudo_alterado_depois_de_travado_e_recusado(pasta, capsys):
    arquivo = pasta / est.ARQUIVO
    arquivo.write_text(arquivo.read_text(encoding="utf-8").replace("risco_maximo_pct: 3.0", "risco_maximo_pct: 10.0"),
                       encoding="utf-8")
    assert rodar(pasta) == 2
    err = capsys.readouterr().err
    assert "alterado depois de travado" in err and "O que fazer" in err


def test_estudo_sem_trava_e_recusado(tmp_path, capsys):
    (tmp_path / est.ARQUIVO).write_text("nome: escrito-a-mao\n", encoding="utf-8")
    assert rodar(tmp_path) == 2
    assert "não tem trava" in capsys.readouterr().err


def test_novo_estudo_nao_sobrescreve(pasta, capsys):
    assert rodar(pasta, "novo-estudo", "--padrao") == 2
    assert "já existe um estudo travado" in capsys.readouterr().err
    assert rodar(pasta, "novo-estudo", "--padrao", "--refazer", "--risco", "5") == 0
    assert est.carregar(pasta).dados["risco_maximo_pct"] == 5


def test_estudo_que_ja_rodou_nao_pode_ser_refeito(pasta, capsys):
    (pasta / "saida" / "execucao").mkdir()
    assert rodar(pasta, "novo-estudo", "--padrao", "--refazer") == 2
    assert "já rodou modelos" in capsys.readouterr().err


def test_respostas_invalidas_sao_recusadas(tmp_path):
    assert rodar(tmp_path, "novo-estudo", "--padrao", "--nome", "com espaço") == 2
    assert rodar(tmp_path, "novo-estudo", "--padrao", "--testes", "triagem,inexistente") == 2
    assert rodar(tmp_path, "novo-estudo", "--padrao", "--destino", "servidor-sem-http") == 2
    assert rodar(tmp_path, "novo-estudo", "--padrao", "--risco", "80") == 2
    assert not est.existe(tmp_path)


def test_estudo_dentro_de_repositorio_git_e_recusado(tmp_path, capsys):
    (tmp_path / ".git").mkdir()
    dentro = tmp_path / "meus-estudos" / "rx-01"
    dentro.mkdir(parents=True)
    assert rodar(dentro, "novo-estudo", "--padrao", "--nome", "rx-01") == 2
    assert "repositório git" in capsys.readouterr().err
    assert not est.existe(dentro) and not (dentro / "entrada").exists()


def test_destino_local_significa_nenhuma_api(tmp_path):
    assert rodar(tmp_path, "novo-estudo", "--padrao", "--nome", "rx-01", "--destino", "local") == 0
    assert est.carregar(tmp_path).dados["destinos_permitidos"] == []


# ---- the questions ---------------------------------------------------------------------------------

def test_perguntas_enter_aceita_a_sugestao():
    respostas = perguntas.perguntar({}, aceitar_padrao=False, ler=lambda _: "", tem_terminal=True)
    assert respostas == est.PADRAO


def test_perguntas_varios_testes_e_destinos():
    dadas = iter(["rx-01", "1, 3,4", "2", "2,5", "https://api.exemplo.test/v1", "50"])
    r = perguntas.perguntar({}, aceitar_padrao=False, ler=lambda _: next(dadas), tem_terminal=True)
    assert r["nome"] == "rx-01"
    assert r["testes"] == ["triagem", "comparacao", "estabilidade"]
    assert r["referencia"] == "leitura_cega"
    assert r["risco_maximo_pct"] == 2.5
    assert r["destinos_permitidos"] == ["https://api.exemplo.test/v1"]
    assert r["teto_custo_usd"] == 50


def test_perguntas_repete_quando_nao_entende(capsys):
    dadas = iter(["rx-01", "9", "1", "", "", "", ""])
    r = perguntas.perguntar({}, aceitar_padrao=False, ler=lambda _: next(dadas), tem_terminal=True)
    assert r["testes"] == ["triagem"]
    assert "não é uma das opções" in capsys.readouterr().out


def test_perguntas_desiste_depois_de_tres_respostas_ruins():
    with pytest.raises(ErroDeUso) as e:
        perguntas.perguntar({"nome": "rx-01"}, aceitar_padrao=False, ler=lambda _: "abacaxi", tem_terminal=True)
    assert "três tentativas" in e.value.mensagem


def test_perguntas_nao_repete_o_que_ja_foi_dado():
    feitas = []

    def ler(texto):
        feitas.append(texto)
        return ""
    perguntas.perguntar({"nome": "rx-01", "testes": ["triagem"]}, aceitar_padrao=False, ler=ler, tem_terminal=True)
    assert len(feitas) == 4 and not any("Nome do estudo" in t for t in feitas)


def test_perguntas_sem_terminal_diz_o_que_fazer():
    with pytest.raises(ErroDeUso) as e:
        perguntas.perguntar({}, aceitar_padrao=False, tem_terminal=False)
    assert "--padrao" in e.value.fazer

    def fim(_):
        raise EOFError
    with pytest.raises(ErroDeUso):
        perguntas.perguntar({}, aceitar_padrao=False, ler=fim, tem_terminal=True)


# ---- messages that say what to do ------------------------------------------------------------------

def test_estudo_vazio_mostra_tudo_o_que_falta_de_uma_vez(pasta, capsys):
    capsys.readouterr()
    assert rodar(pasta, "conferir") == 1
    out = capsys.readouterr().out
    assert "não achei nenhum exame" in out and "COMO_COLOCAR_EXAMES.md" in out
    assert "Nenhum modelo configurado" in out and "COMO_ADICIONAR_MODELO.md" in out
    assert "FALTA   sem padrão de laudo" in out and "COMO_CRIAR_PADRAO.md" in out
    assert "ainda não pode seguir" in out
    capsys.readouterr()
    assert rodar(pasta) == 0
    assert "[ ] 2. Necessário          nenhum exame pronto | nenhum modelo funcionando | sem padrão de laudo" in capsys.readouterr().out


def test_comando_fora_de_um_estudo_diz_o_que_fazer(tmp_path, capsys):
    assert rodar(tmp_path, "conferir") == 2
    assert "não há estudo nesta pasta" in capsys.readouterr().err


@pytest.mark.parametrize("comando", ["rodar", "painel", "simular"])
def test_passos_3_e_4_dizem_o_que_falta_antes(pasta, capsys, comando):
    assert rodar(pasta, comando) == 2
    err = capsys.readouterr().err
    assert "NÃO DEU" in err and "O que fazer" in err


def test_forma_de_um_codigo():
    assert conf.forma("EX01-0042") == conf.forma("AB99-1234") == "AA99-9999"
    assert conf.forma("Normal") != conf.forma("EX01-0042")
    assert conf.forma("São") == "AAA"
