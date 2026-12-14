"""The `radiobench` command. With no arguments it shows where the study is and the next step."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from radiobench import __version__, andamento, estudo as est, modelos as mod
from radiobench.assistente import perguntas
from radiobench.avaliacao import conjuntos
from radiobench.entrada import conferir as conf
from radiobench.execucao import conexao, rodar
from radiobench.imagem import converter as conv
from radiobench.padrao import comando as padrao_cmd
from radiobench.avaliacao import releitura
from radiobench.painel import gerar as painel
from radiobench.painel import leitura
from radiobench.tela import ErroDeUso, barra, mostrar_erro, preparar_saida


def cmd_status(args) -> int:
    pasta = Path(args.pasta)
    if not est.existe(pasta):
        print(f"RadioBench {__version__}\n")
        print("Não há estudo nesta pasta.\n")
        print("Para começar: crie uma pasta para o estudo, entre nela e rode `radiobench novo-estudo`.")
        print("O passo a passo está em COMECE_AQUI.md.")
        return 0
    print(andamento.tela(est.carregar(pasta)))
    return 0


def cmd_novo_estudo(args) -> int:
    pasta = Path(args.pasta)
    if est.existe(pasta) and not args.refazer:
        raise ErroDeUso("já existe um estudo travado nesta pasta.",
                        "para outro estudo, use outra pasta. Para refazer as respostas deste, antes de rodar "
                        "qualquer modelo, use `radiobench novo-estudo --refazer`.")
    dadas = {}
    if args.nome is not None:
        dadas["nome"] = args.nome
    if args.testes is not None:
        dadas["testes"] = [t for t in args.testes.replace(" ", "").split(",") if t]
    if args.referencia is not None:
        dadas["referencia"] = args.referencia
    if args.risco is not None:
        dadas["risco_maximo_pct"] = args.risco
    if args.destino is not None:
        dadas["destinos_permitidos"] = [d for d in args.destino if d.lower() != "local"]
    if args.teto is not None:
        dadas["teto_custo_usd"] = args.teto
    if "nome" not in dadas and args.padrao:
        dadas["nome"] = pasta.resolve().name if est.validar({**est.PADRAO, "nome": pasta.resolve().name}) == [] \
            else est.PADRAO["nome"]
    respostas = perguntas.perguntar(dadas, aceitar_padrao=args.padrao)
    e = est.criar(pasta, respostas, refazer=args.refazer)
    mod.escrever_modelo_do_arquivo(pasta)
    print(f"\nEstudo {e.nome} criado e travado.")
    print(f"  Respostas:  {pasta / est.ARQUIVO}")
    print(f"  Protocolo:  {pasta / est.PROTOCOLO}  (em palavras, para a reunião e para o artigo)")
    print(f"  Modelos:    {pasta / mod.ARQUIVO}  (preencha com os modelos que vai testar)")
    print(f"\nPróximo passo: coloque os exames em `{e.entrada / 'exames'}`, preencha o {mod.ARQUIVO} e rode "
          "`radiobench conferir`.")
    return 0


def _progresso(rotulo: str = ""):
    """Progress callback: one line redrawn on a terminal, one line every 10% when the output is a file."""
    ao_vivo = sys.stdout.isatty()
    ultimo = [-1]

    def avancar(feito: int, total: int) -> None:
        decimo = 10 * feito // max(1, total)
        if ao_vivo:
            print(f"\r  {rotulo}{barra(feito, total)}  {feito}/{total}", end="", flush=True)
            if feito >= total:
                print()
        elif decimo != ultimo[0] or feito >= total:
            ultimo[0] = decimo
            print(f"  {rotulo}{barra(feito, total)}  {feito}/{total}", flush=True)
    return avancar


def cmd_conferir(args) -> int:
    e = est.carregar(Path(args.pasta))
    mod.escrever_modelo_do_arquivo(e.pasta)  # a study made by an older version has no modelos.yaml yet
    # 1. exams and reports
    resultado, imagens = None, None
    try:
        resultado = conf.conferir(e.entrada, e.dados["incidencia"])
    except ErroDeUso as sem_exames:
        print(f"CONFERÊNCIA    estudo {e.nome}\n\nEXAMES\n  {sem_exames.mensagem}\n     O que fazer: {sem_exames.fazer}")
    else:
        if resultado.pode_seguir:  # with identification in any exam nothing is converted
            exames = {x.id: {v: e.entrada / "exames" / x.id / nome for v, nome in x.arquivos.items()}
                      for x in resultado.usaveis}
            print(f"Preparando as imagens de {len(exames)} exame(s). Exame já convertido não é refeito.")
            imagens = conv.converter_todos(e.pasta, exames, ao_avancar=_progresso())
            por_id = {x.id: x for x in resultado.exames}
            for exame, motivo in imagens["falhas"].items():
                por_id[exame].fora.append(motivo)
            imagens["espaco_bytes"] = conv.espaco_usado(e.pasta)
            print()
        print(conf.texto(resultado, e.nome, imagens))
    exames_ok = bool(resultado and resultado.pode_seguir)

    # 2. models: one short text question each, never an exam
    precisa = 2 if "comparacao" in e.dados["testes"] else 1
    conexoes = conexao.testar(e)
    print("\n" + "\n".join(conexao.texto(conexoes, precisa)))
    modelos_ok = sum(c.estado == conexao.OK for c in conexoes) >= precisa

    # 3. the report standard
    padrao_ok, padrao_txt = padrao_cmd.situacao(e)
    print("\nPADRÃO DE LAUDO")
    if padrao_ok:
        print(f"  ok      {padrao_txt}")
    else:
        print(f"  FALTA   {padrao_txt}")
        print("     O que fazer: " + ("rode `radiobench padrao`." if "sem padrão" not in padrao_txt else
              "o padrão é escrito por um radiologista a partir dos laudos. Comece com `radiobench padrao --inventario` "
              "e siga o COMO_CRIAR_PADRAO.md."))

    pode = exames_ok and modelos_ok and padrao_ok
    conf.gravar(e.saida, resultado, estudo_hash=e.hash, entrada=e.entrada, imagens=imagens,
                modelos=conexao.para_gravar(conexoes), pode_seguir=pode, padrao=padrao_txt if padrao_ok else None)
    if exames_ok:
        # fix, once, which exams are the tuning set and which are the test set (by patient when known)
        divisao = conjuntos.fixar(e)["divisao"]
        n_teste = sum(c == conjuntos.TESTE for c in divisao.values())
        print(f"\nCONJUNTOS\n  ok      {len(divisao) - n_teste} exame(s) de ajuste e {n_teste} de teste. "
              "Os de teste ficam reservados para a confirmação final.")
    print()
    if pode:
        print(f"RESULTADO: pode seguir, com {len(resultado.usaveis)} exame(s) e "
              f"{sum(c.estado == conexao.OK for c in conexoes)} modelo(s).")
        print("\nPróximo passo: `radiobench rodar`.")
    else:
        falta = []
        if resultado and resultado.bloqueados:
            falta.append("resolver a identificação nos exames")
        elif not exames_ok:
            falta.append("ter pelo menos um exame pronto")
        if not modelos_ok:
            falta.append(f"ter {precisa} modelo(s) funcionando")
        if not padrao_ok:
            falta.append("ter o padrão de laudo compilado")
        print("RESULTADO: ainda não pode seguir. Falta " + " e ".join(falta) + ". Depois rode `radiobench conferir` de novo.")
    return 0 if pode else 1


def cmd_padrao(args) -> int:
    e = est.carregar(Path(args.pasta))
    if args.inventario:
        arquivo, laudos, linhas, de_teste = padrao_cmd.inventario(e)
        print(f"Inventário feito: {laudos} laudos do conjunto de ajuste, {linhas} linhas diferentes.")
        print(f"  Os {de_teste} exames do conjunto de teste ficaram de fora: os laudos deles não são lidos aqui.")
        print(f"  Arquivo: {arquivo}")
        print("  Ele contém texto de laudo: não copie para fora desta máquina.")
        print("\nPróximo passo: um radiologista escreve o padrao.json a partir do inventário (COMO_CRIAR_PADRAO.md).")
        return 0
    r = padrao_cmd.compilar(e)
    print(f"PADRÃO DE LAUDO    {r['id']} versão {r['versao']}\n")
    print(f"  Laudos lidos                {r['laudos']} (conjunto de ajuste; {r['exames_de_teste_nao_lidos']} exames de teste sem ler)")
    print(f"  Cobertura por linha         {r['linhas_cobertas']} de {r['linhas']}")
    print(f"  Cobertura por laudo         {r['laudos_inteiros_cobertos']} de {r['laudos']} laudos inteiros no padrão")
    print(f"  Cobertura por opção         {r['opcoes_vistas_nos_laudos']} de {r['opcoes']} opções aparecem nos laudos")
    print(f"  Opções que retêm o exame    {r['opcoes_que_barram']}")
    print(f"  Ida e volta                 {r['ida_e_volta']}")
    print(f"\n  Relatório: {padrao_cmd.caminho(e, 'relatorio.md')}")
    print(f"  Para o radiologista revisar (contém texto de laudo): {padrao_cmd.caminho(e, 'para_revisar.txt')}")
    print("\nPróximo passo: `radiobench conferir`.")
    return 0


def cmd_rodar(args) -> int:
    e = est.carregar(Path(args.pasta))
    padrao, imagens, planos = rodar.preparar(e)
    print(rodar.texto_do_plano(e, planos))
    if not any(p.chamadas_novas for p in planos):
        print("\nNada a rodar: todas as respostas já estão guardadas.\n\nPróximo passo: `radiobench painel`.")
        return 0
    if not args.sim:
        sem_terminal = ErroDeUso("este comando pede confirmação, e aqui não há um terminal para responder.",
                                 "confira o plano acima e rode `radiobench rodar --sim`.")
        if not sys.stdin.isatty():
            raise sem_terminal
        try:
            resposta = input("\nContinuar? [s/N]: ").strip().lower()
        except EOFError:  # on Windows the null device says it is a terminal
            raise sem_terminal from None
        if resposta not in ("s", "sim"):
            print("Não rodei nada.")
            return 0
    print()
    avancar = {}

    def progresso(modelo: str, feito: int, total: int) -> None:
        avancar.setdefault(modelo, _progresso(f"{modelo}  "))(feito, total)
    resumo = rodar.executar(e, padrao, imagens, planos, progresso)
    dados = painel.calcular(e)
    print("\nRESULTADO DA EXECUÇÃO")
    for m, x in dados["modelos"].items():
        aj, todos = x["medidas"]["ajuste"]["estados"], x["medidas"]["todos"]["estados"]
        print(f"  {m}: no conjunto de ajuste, DRAFT {aj['DRAFT']} | retido por achado {aj['RETIDO']} | por incerteza {aj['INCERTO']}")
        print(f"  {' ' * len(m)}  em todos os exames, resposta inválida {todos['INVALIDA']} | falha de chamada {todos['ERRO_API']}")
    print(f"  Gasto do estudo: US$ {dados['gasto_usd']:.2f} de US$ {dados['teto_usd']:.2f}.")
    if resumo["parou_no_teto"]:
        print("\nPAREI: o teto de custo do estudo foi atingido. O que já rodou está guardado.")
        print("O que fazer: para continuar com um teto maior, crie um estudo novo com outro teto.")
        return 1
    if any(x["medidas"]["todos"]["estados"]["ERRO_API"] for x in dados["modelos"].values()):
        print("\nHouve falhas de chamada. Rode `radiobench rodar` de novo: só o que falhou é tentado outra vez.")
    print("\nPróximo passo: `radiobench painel`.")
    return 0


def cmd_painel(args) -> int:
    e = est.carregar(Path(args.pasta))
    if args.vivo:
        return _painel_vivo(e, args.porta)
    if args.abrir_teste:
        dados = painel.calcular(e)
        print(f"ABRIR O CONJUNTO DE TESTE    {dados['tamanhos']['teste']} exames reservados\n")
        print("  Abra uma vez só, quando o modelo, o padrão de laudo e a política já estiverem escolhidos.")
        print("  A abertura fica registrada no estudo e aparece no painel. Não dá para desfazer.")
        if not args.sim:
            sem_terminal = ErroDeUso("este comando pede confirmação, e aqui não há um terminal para responder.",
                                     "se é isso mesmo, rode `radiobench painel --abrir-teste --sim`.")
            if not sys.stdin.isatty():
                raise sem_terminal
            try:
                resposta = input("\nAbrir o conjunto de teste? [s/N]: ").strip().lower()
            except EOFError:  # on Windows the null device says it is a terminal
                raise sem_terminal from None
            if resposta not in ("s", "sim"):
                print("Não abri. O conjunto de teste continua fechado.")
                return 0
        novo, modelos, _ = painel.abrir_teste(e)
        print(("\nConjunto de teste aberto para: " if novo else "\nO conjunto de teste já estava aberto para: ") + ", ".join(modelos) + ".")
    destino, dados = painel.gerar(e)
    print(f"Painel gerado: {destino}")
    if dados["tamanhos"]["teste"] and not any(dados["teste_aberto"].values()):
        print(f"Ele mostra o conjunto de ajuste. O conjunto de teste ({dados['tamanhos']['teste']} exames) continua fechado.")
    print("Ele só tem números e códigos de exame. Abra no navegador.")
    if not dados["completo"]:
        print("Atenção: a execução ainda não terminou, então os números são parciais.")
    return 0


def _painel_vivo(e, porta: int) -> int:
    """A page on this machine only, rebuilt at every refresh. While the run is not finished it shows
    progress, failures and cost, and hides the clinical metrics."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Pagina(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            try:
                dados = painel.calcular(est.carregar(e.pasta))
                corpo = painel.pagina(dados, so_andamento=not dados["completo"], atualizar_s=10)
            except ErroDeUso as erro:
                corpo = painel._moldura(f"<h1>RadioBench</h1><p>{erro.mensagem}</p><p>{erro.fazer}</p>", 10)
            bruto = corpo.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(bruto)))
            self.end_headers()
            self.wfile.write(bruto)

    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Pagina)  # loopback only: not reachable from other machines
    print(f"Painel vivo em http://127.0.0.1:{servidor.server_port}  (só nesta máquina; atualiza a cada 10 s)")
    print("Para parar, aperte Ctrl+C.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nPainel vivo encerrado.")
    return 0


def cmd_releitura(args) -> int:
    e = est.carregar(Path(args.pasta))
    lista, nova = painel.lista_de_releitura(e)
    _, lidos, total = releitura.proximo(e)
    print(("Lista de releitura criada: " if nova else "Lista de releitura: ") + f"{total} exames, {lidos} já lidos.")
    print("  Ela junta os exames em que modelo e laudo discordam com uma amostra sorteada dos demais, em ordem sorteada.")
    print("  Quem lê não vê o laudo original, nem a resposta do modelo, nem por que o exame está na lista.")
    if args.criar:
        print("\nPróximo passo: `radiobench releitura` abre a página de leitura.")
        return 0
    servidor = leitura.servir(e, padrao_cmd.carregar_compilado(e), args.porta)  # loopback only
    print(f"\nPágina de leitura em http://127.0.0.1:{servidor.server_port}  (só nesta máquina)")
    print("Pode parar e voltar depois: as leituras ficam gravadas. Para parar, aperte Ctrl+C.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        _, lidos, total = releitura.proximo(e)
        print(f"\nPágina encerrada. {lidos} de {total} lidos. Para ver o resultado: `radiobench painel`.")
    return 0


def cmd_simular(args) -> int:
    e = est.carregar(Path(args.pasta))
    if args.criar_politica:
        destino = e.pasta / "politica.yaml"
        if destino.exists():
            raise ErroDeUso(f"já existe um arquivo {destino}.", "edite esse arquivo, ou apague-o para gerar outro.")
        destino.write_text(painel.modelo_de_politica(e), encoding="utf-8")
        print(f"Criei {destino} com a política de hoje.")
        print("Troque true por false nas opções que quer testar e rode `radiobench simular --politica politica.yaml`.")
        return 0
    if not args.politica:
        raise ErroDeUso("faltou dizer qual política simular.",
                        "use `radiobench simular --criar-politica` para gerar um arquivo, edite-o e rode "
                        "`radiobench simular --politica politica.yaml`.")
    print(painel.simular(e, painel.ler_politica(args.politica)))
    return 0


def montar() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="radiobench",
        description="Avalia modelos de IA para laudo com os exames da própria instituição. "
                    "Sem argumentos, mostra onde o estudo está e qual é o próximo passo.")
    p.add_argument("--pasta", default=".", help="pasta do estudo (padrão: a pasta atual)")
    p.add_argument("--versao", action="version", version=f"RadioBench {__version__}")
    sub = p.add_subparsers(dest="comando", metavar="comando")

    sub.add_parser("status", help="mostra onde o estudo está (igual a rodar sem argumentos)").set_defaults(f=cmd_status)

    ne = sub.add_parser("novo-estudo", help="passo 1: escolhe os testes e trava o estudo")
    ne.add_argument("--padrao", action="store_true", help="aceita todas as sugestões, sem perguntar")
    ne.add_argument("--refazer", action="store_true", help="refaz as respostas (só antes de rodar modelos)")
    ne.add_argument("--nome", help="nome do estudo, sem espaço nem acento")
    ne.add_argument("--testes", help="testes separados por vírgula: " + ", ".join(est.TESTES))
    ne.add_argument("--referencia", choices=list(est.REFERENCIAS))
    ne.add_argument("--risco", type=float, help="risco máximo aceito entre os liberados, em %%")
    ne.add_argument("--destino", action="append", help="endereço de API aprovado (repita a opção), ou `local`")
    ne.add_argument("--teto", type=float, help="teto de custo do estudo, em US$")
    ne.set_defaults(f=cmd_novo_estudo)

    sub.add_parser("conferir", help="passo 2: confere exames, modelos e padrão, e diz o que falta").set_defaults(f=cmd_conferir)

    ro = sub.add_parser("rodar", help="passo 3: roda os modelos; mostra o plano e o custo antes")
    ro.add_argument("--sim", action="store_true", help="não pede confirmação")
    ro.set_defaults(f=cmd_rodar)

    pa = sub.add_parser("painel", help="passo 4: gera o painel de resultados (um arquivo HTML)")
    pa.add_argument("--vivo", action="store_true", help="abre uma página nesta máquina que se atualiza sozinha")
    pa.add_argument("--porta", type=int, default=8750, help="porta do painel vivo (padrão: 8750)")
    pa.add_argument("--abrir-teste", action="store_true",
                    help="abre o conjunto de teste, reservado para a confirmação final; a abertura fica registrada")
    pa.add_argument("--sim", action="store_true", help="com --abrir-teste: não pede confirmação")
    pa.set_defaults(f=cmd_painel)

    pd = sub.add_parser("padrao", help="monta e confere o padrão de laudo da instituição")
    pd.add_argument("--inventario", action="store_true", help="lista as frases dos laudos com a frequência")
    pd.set_defaults(f=cmd_padrao)

    rl = sub.add_parser("releitura", help="releitura cega por um radiologista: os casos duvidosos e uma amostra dos demais")
    rl.add_argument("--criar", action="store_true", help="só monta a lista, sem abrir a página de leitura")
    rl.add_argument("--porta", type=int, default=8760, help="porta da página de leitura (padrão: 8760)")
    rl.set_defaults(f=cmd_releitura)

    si = sub.add_parser("simular", help="julga as respostas guardadas com outra política, sem chamar modelo")
    si.add_argument("--politica", help="arquivo de política a simular")
    si.add_argument("--criar-politica", action="store_true", help="cria politica.yaml com a política de hoje")
    si.set_defaults(f=cmd_simular)
    return p


def main(argv: list[str] | None = None) -> int:
    preparar_saida()
    args = montar().parse_args(argv)
    try:
        return (args.f if args.comando else cmd_status)(args)
    except ErroDeUso as erro:
        mostrar_erro(erro)
        return 2
    except KeyboardInterrupt:
        print("\nCancelado. Nada foi alterado.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
