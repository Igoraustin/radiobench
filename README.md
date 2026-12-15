# RadioBench

Avaliação de modelos de inteligência artificial para laudo radiológico, com os exames, os laudos e os critérios da própria instituição.

O RadioBench é um programa de código aberto. É executado nos computadores da instituição e envia as imagens apenas ao modelo configurado pela equipe de TI, que pode ser um servidor interno. Dessa forma, os exames não precisam sair da instituição.

O programa responde a perguntas práticas:

- Para que parcela dos exames um modelo pode preparar um pré-laudo, e com que risco?
- Quais achados o modelo deixa de apontar?
- Entre dois modelos, qual tem melhor desempenho nos mesmos exames?
- O modelo dá a mesma resposta ao avaliar a mesma imagem duas vezes?
- O que muda quando se altera o critério que retém um exame?
- Qual é o custo da execução?

Os resultados são apresentados com intervalo de confiança, e a comparação entre modelos é pareada. Parte dos exames fica reservada para um teste final, que permanece fechado até ser aberto pelo responsável pelo estudo. Os casos em que o modelo e o laudo discordam podem ser relidos às cegas por um radiologista.

> **Avisos**
> - Ferramenta de pesquisa e avaliação. Não é um produto médico.
> - O radiologista sempre assina o laudo.
> - Nenhum exame, laudo, resultado ou chave de acesso é incluído neste repositório.

## Estado atual

Versão 0.4.1, em fase experimental. O fluxo completo está implementado para radiografia de tórax, com um método de avaliação: o modelo preenche um formulário, em duas rodadas.

| Passo | Comando | Função |
|---|---|---|
| 1. Escolher os testes | `radiobench novo-estudo` | Registra as regras do estudo a partir de poucas perguntas, com resposta sugerida, e as trava. |
| 2. Juntar o necessário | `radiobench conferir` | Verifica exames, laudos, modelos e padrão de laudo, e lista as pendências. |
| 3. Rodar | `radiobench rodar` | Apresenta o plano e o custo estimado, solicita confirmação e executa. Respostas já armazenadas não são solicitadas novamente. |
| 4. Ver o resultado | `radiobench painel` | Gera um arquivo HTML que contém apenas números e códigos de exame. Apresenta o conjunto de ajuste; o conjunto de teste permanece fechado até a confirmação final. |

### Verificação realizada

O programa foi verificado com um lote real de 296 exames em formato PNG, a partir das respostas de um modelo armazenadas em um estudo anterior: as 296 decisões foram reproduzidas, uma a uma. A execução completa foi verificada com exames reais e um modelo simulado, executado localmente.

### Verificação pendente

Os itens abaixo ainda não foram verificados com exames reais:

- Leitura de arquivos DICOM, o que inclui a checagem de identificação no cabeçalho e a conversão da imagem. Recomenda-se conferir o resultado em uma amostra antes do uso com DICOM.
- Execução completa com um modelo real, pela rede.
- Comportamento da rede em ambiente hospitalar. Recomenda-se confirmar, no firewall, que não há tráfego além do endereço do modelo.

As funções ainda não implementadas estão listadas ao final do [METODO.md](METODO.md).

## Instalação

Requer Python 3.11 ou mais recente.

```
git clone https://github.com/Igoraustin/radiobench.git
cd radiobench
pip install .
```

## Primeiros passos

O RadioBench trabalha apenas com os exames reais da instituição, já anonimizados. Não acompanha exames de exemplo.

Crie uma pasta para o estudo, fora deste repositório (o RadioBench recusa uma pasta que esteja dentro de um repositório git), entre nela e execute:

```
radiobench novo-estudo
```

A partir daí, o comando `radiobench`, sem argumentos, mostra a situação do estudo e indica o próximo passo:

```
ESTUDO rx-torax-01

[x] 1. Testes escolhidos   triagem, pré-laudo
[x] 2. Necessário          300 exames prontos | 2 modelo(s) ok | padrão ok
[ ] 3. Rodar               modelo-a 120/300 | US$ 1.84
      modelo-a               ████████░░░░░░░░░░░░  120/300
[ ] 4. Resultado

Próximo passo: rode `radiobench rodar` para continuar de onde parou.
```

O passo a passo completo está no [COMECE_AQUI.md](COMECE_AQUI.md).

## Como funciona um estudo

Cada estudo é uma pasta, fora deste repositório:

```
meu-estudo/
  estudo.yaml     as respostas do passo 1, travadas
  protocolo.md    o mesmo, em palavras
  modelos.yaml    os modelos que serão testados
  padrao/         o padrão de laudo da instituição
  entrada/        os exames e os laudos
  saida/          o que o RadioBench gera, inclusive o painel
```

As respostas do passo 1 são travadas antes da execução de qualquer modelo. Dessa forma, as regras de um estudo não mudam depois que os resultados são conhecidos.

## Documentação

- [COMECE_AQUI.md](COMECE_AQUI.md): os quatro passos, um por um.
- [COMO_COLOCAR_EXAMES.md](COMO_COLOCAR_EXAMES.md): como organizar as imagens e os laudos.
- [COMO_ADICIONAR_MODELO.md](COMO_ADICIONAR_MODELO.md): como configurar os modelos e as chaves.
- [COMO_CRIAR_PADRAO.md](COMO_CRIAR_PADRAO.md): como escrever o padrão de laudo da instituição.
- [METODO.md](METODO.md): como um exame é julgado, o que o painel mede e por quê, e como funciona a releitura cega dos casos duvidosos (`radiobench releitura`).
- [CONTRIBUTING.md](CONTRIBUTING.md): como contribuir sem expor dado clínico.
- [CITATION.cff](CITATION.cff): como citar.
- [AGENTS.md](AGENTS.md): regras para quem programa aqui, pessoa ou assistente de IA.

## Implementação

As chamadas aos modelos são feitas por meio do [Inspect AI](https://inspect.aisi.org.uk), em versão fixa, com o registro de imagens desativado. O usuário não precisa conhecê-lo.

## Licença

MIT. Copyright (c) 2026 Igor Austin F Martins. Consulte [LICENSE](LICENSE).
