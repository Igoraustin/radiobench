# RadioBench

Teste modelos de IA para laudo radiológico com os exames, os laudos e os critérios da sua instituição.

O RadioBench é um programa de código aberto. Ele roda nos computadores da instituição e manda as imagens só para o modelo que a TI configurar, que pode ser um servidor interno. Assim os exames não precisam sair de lá.

Ele responde a perguntas práticas:

- Para que parte dos exames um modelo pode preparar um pré-laudo, e com que risco?
- Quais achados o modelo deixa passar?
- Entre dois modelos, qual vai melhor nos mesmos exames?
- O modelo dá a mesma resposta quando vê a mesma imagem duas vezes?
- O que muda se eu mudar o critério que retém um exame?
- Quanto custa rodar?

Os resultados vêm com intervalo de confiança, e a comparação entre modelos é pareada. Parte dos exames fica reservada para um teste final, fechado até você abrir. Os casos em que o modelo e o laudo discordam podem ser relidos às cegas por um radiologista.

Hoje ele funciona para RX de tórax, com um método. O que já foi verificado e o que ainda falta está logo abaixo.

> **Avisos**
> - É uma ferramenta de pesquisa e avaliação. Não é um produto médico.
> - O radiologista sempre assina o laudo.
> - Nenhum exame, laudo, resultado ou chave entra neste repositório.

## Em que pé está

Versão 0.4.1. Os quatro passos funcionam para RX de tórax, com um método: o modelo preenche um formulário, em duas rodadas.

| Passo | Comando | O que faz |
|---|---|---|
| 1. Escolher os testes | `radiobench novo-estudo` | Poucas perguntas, com resposta sugerida. Trava as regras do estudo. |
| 2. Juntar o necessário | `radiobench conferir` | Confere exames, laudos, modelos e padrão de laudo, e diz o que falta. |
| 3. Rodar | `radiobench rodar` | Mostra o plano e o custo estimado, pede confirmação e roda. Resposta já guardada não é pedida de novo. |
| 4. Ver o resultado | `radiobench painel` | Gera um arquivo HTML só com números e códigos de exame. Mostra o conjunto de ajuste; o de teste fica fechado até a confirmação final. |

**O que já foi verificado, e como.** O RadioBench foi conferido num lote real de 296 exames em PNG, com as respostas de um modelo guardadas de um estudo anterior: as 296 decisões saíram iguais, uma a uma. A execução completa foi conferida com exames reais e um modelo falso local.

**O que ainda não foi verificado com exame real:**

- a leitura de arquivos DICOM, tanto a checagem de identificação no cabeçalho quanto a conversão da imagem. Antes de confiar nele com DICOM, confira o resultado numa amostra;
- uma execução inteira contra um modelo de verdade, pela rede;
- o comportamento da rede dentro de um hospital. Confirme com o firewall que nada sai além do endereço do modelo.

O que ele ainda não faz está no fim do [METODO.md](METODO.md).

## Instalar

Precisa de Python 3.11 ou mais novo.

```
git clone https://github.com/Igoraustin/radiobench.git
cd radiobench
pip install .
```

## Começar

O RadioBench trabalha só com os exames reais da instituição, já anonimizados. Ele não traz exames de exemplo.

Crie uma pasta para o estudo, fora deste repositório (o RadioBench recusa uma pasta que esteja dentro de um repositório git), entre nela e rode:

```
radiobench novo-estudo
```

Daí em diante, o comando `radiobench`, sozinho, é o único que você precisa lembrar. Ele mostra onde o estudo está e qual é o próximo passo:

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

As respostas do passo 1 ficam travadas antes de qualquer modelo rodar. Assim as regras de um estudo não mudam depois que os resultados aparecem.

## Para ler depois

- [COMECE_AQUI.md](COMECE_AQUI.md): os quatro passos, um por um.
- [COMO_COLOCAR_EXAMES.md](COMO_COLOCAR_EXAMES.md): como organizar as imagens e os laudos.
- [COMO_ADICIONAR_MODELO.md](COMO_ADICIONAR_MODELO.md): como configurar os modelos e as chaves.
- [COMO_CRIAR_PADRAO.md](COMO_CRIAR_PADRAO.md): como escrever o padrão de laudo da instituição.
- [METODO.md](METODO.md): como um exame é julgado, o que o painel mede e por quê, e como funciona a releitura cega dos casos duvidosos (`radiobench releitura`).
- [CONTRIBUTING.md](CONTRIBUTING.md): como contribuir sem expor dado clínico.
- [CITATION.cff](CITATION.cff): como citar.
- [AGENTS.md](AGENTS.md): regras para quem programa aqui, pessoa ou assistente de IA.

## Por dentro

As chamadas aos modelos passam pelo [Inspect AI](https://inspect.aisi.org.uk), em versão fixa, com o registro de imagens desligado. O usuário não precisa conhecê-lo.

## Licença

MIT. Copyright (c) 2026 Igor Austin F Martins. Veja [LICENSE](LICENSE).
