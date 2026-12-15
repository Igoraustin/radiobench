# O método, e por que ele é assim

O RadioBench responde a uma pergunta: **para que parte dos exames um modelo pode preparar um pré-laudo, com que risco?** O radiologista sempre assina.

## Como um exame é julgado

O modelo preenche um formulário gerado do padrão de laudo da instituição, em duas rodadas independentes. O RadioBench, e não o modelo, decide a fila e escreve o texto.

Um exame só vai para **DRAFT** com prova positiva: uma resposta válida de cada rodada planejada, e todas sem nada que retenha. Qualquer outra situação retém o exame, com o motivo:

| Estado | O que aconteceu |
|---|---|
| DRAFT | todas as rodadas válidas e limpas |
| Retido por achado | alguma rodada marcou uma opção que retém, ou um achado fora do padrão |
| Retido por incerteza | alguma rodada marcou `incerto` |
| Resposta inválida | código desconhecido, campo faltando, chave repetida, resposta vazia ou cortada |
| Falha de chamada | a API deu erro, ou uma rodada não foi feita |

Não há correção automática de resposta. Um código escrito errado retém o exame.

O pré-laudo de um exame em DRAFT é o da primeira rodada, mais as linhas crônicas que qualquer rodada viu. Uma rodada só pode acrescentar linha crônica; nunca tira nem troca um achado.

## O que o painel mede

- **Cobertura:** a parte dos exames que vai para DRAFT.
- **Risco:** entre os exames em DRAFT, a parte cujo laudo original tem um achado que deveria ter retido o exame.
- Sensibilidade, especificidade, VPN e VPP, como apoio.

Um modelo que retém tudo tem sensibilidade perfeita e não serve para nada. Por isso cobertura e risco aparecem juntos, e o painel compara o risco com o limite escolhido no estudo.

**A referência é o laudo original**, lido pelo próprio padrão. Contra um laudo, os números medem concordância com o laudo, não acurácia diagnóstica. O laudo original também erra.

## A releitura cega

A referência principal é o laudo original, e contra ele o painel mede concordância. Nos exames em que modelo e laudo discordam, só uma terceira leitura diz quem acertou. O `radiobench releitura` organiza essa leitura:

- **Quem entra na lista.** Todo exame em que algum modelo liberou e o laudo tem achado; todo exame em que algum modelo reteve e o laudo é normal; todo exame cujo laudo tem linha fora do padrão; e até 15 exames sorteados de cada lado em que modelo e laudo concordam (os dois normais, os dois com achado).
- **Por que os concordantes.** Uma lista só de casos duvidosos avisa o leitor de que há algo errado em cada um. Com os concordantes misturados em ordem sorteada, a leitura é cega de verdade. Eles também mostram com que frequência modelo e laudo erram juntos.
- **O que o leitor responde.** O mesmo formulário do modelo, lido pelo mesmo leitor estrito. As três opiniões (laudo, modelo, releitura) são comparadas código com código.
- **O que o painel mostra.** Para cada situação, quantos casos foram relidos e em quantos a releitura viu achado que retém. Esses números valem só para os casos relidos.
- **Conjunto de teste.** A lista inclui exames de teste, sem dizer quais. O resultado da releitura neles só aparece depois que o teste é aberto.

## Cuidados embutidos

**Olhar duas vezes.** Um modelo de linguagem pode mudar de resposta sozinho, mesmo com temperatura zero. Rodar duas vezes e reter o exame se qualquer rodada retiver transforma essa instabilidade em margem de segurança. O painel mostra em quantos exames o modelo mudou de decisão.

**Dois denominadores.** Resposta inválida e falha de chamada retêm o exame, mas não são acerto do modelo. O painel mostra a sensibilidade no sistema completo e só nos exames que o modelo respondeu.

**Encaminhar não é descrever.** Um exame pode ficar retido pelo motivo errado. O painel mostra, por achado, quantas vezes o modelo reteve o exame e quantas marcou a opção certa.

**O texto fixo como base.** Em muitos serviços, poucos textos cobrem a maioria dos laudos. Um modelo só se paga como redator se o pré-laudo dele coincidir com o laudo original mais vezes do que o texto fixo mais comum. O texto fixo é o laudo inteiro mais frequente no conjunto de ajuste. No conjunto de teste ele é usado como está, sem escolher de novo: é um texto decidido antes de ver os laudos do teste.

**Ajuste e teste separados, por paciente.** Parte dos pacientes fica reservada para o teste. Escolha e ajuste no conjunto de ajuste; confirme uma vez no conjunto de teste. Quanto mais variantes comparadas nos mesmos exames, maior a chance de uma ganhar por acaso. A divisão é feita uma vez, na conferência dos exames, e fica gravada: um exame nunca muda de conjunto. O conjunto de teste fica lacrado de três modos. O padrão de laudo é montado só com os laudos do conjunto de ajuste. A simulação de política usa só o conjunto de ajuste. E o painel mostra só o conjunto de ajuste, até alguém abrir o teste com `radiobench painel --abrir-teste`. Cada abertura fica registrada com a data, o padrão, os modelos e a configuração de cada modelo (endereço, nome pedido, limite de resposta e prompt). Ela vale para aquele padrão e aqueles modelos, como estavam configurados: mudou o padrão, entrou um modelo novo ou o mesmo apelido passou a apontar para outro modelo, o teste fecha de novo. O painel mostra quantas aberturas houve, porque cada abertura a mais enfraquece a confirmação. Quando os exames não trazem identificação de paciente, a divisão é feita por exame, e o painel avisa.

**Regras travadas antes.** As respostas do estudo e o padrão de laudo recebem uma impressão digital antes de qualquer modelo rodar. Mudar depois é detectado.

**A política fora do prompt.** O modelo descreve; o código decide. Assim dá para perguntar "e se este achado não retivesse?" sem chamar o modelo de novo. Cuidado ao simular: se o modelo usa uma opção como gaveta para outro achado, soltar essa opção solta os dois. A simulação mostra quais achados do laudo passam a ser liberados.

**Não refazer o que já foi respondido.** Uma resposta guardada é reaproveitada enquanto a imagem, o prompt e a configuração do modelo forem os mesmos. Rodar de novo só pede o que falta. Uma chamada que falhou é tentada outra vez, e o provedor pode ter cobrado pela tentativa que falhou.

**Teto de custo, por estimativa.** O custo que o RadioBench mostra é uma conta dele: os tokens que o servidor informou, multiplicados pelos preços escritos no `modelos.yaml`. A fatura do provedor pode ser diferente. A execução confere o gasto a cada lote de 20 exames e para antes do lote que, pelo custo médio por chamada até ali, passaria do teto. Como é uma estimativa, o gasto pode passar um pouco do teto. Modelo sem preço informado roda sem essa conta e sem teto.

**Cada resposta presa ao que foi perguntado.** Toda resposta guardada leva a impressão digital do conteúdo da imagem, do prompt e da configuração do modelo (endereço, nome e limite de resposta). Se a imagem de um exame for trocada, ou se o mesmo apelido passar a apontar para outro modelo, as respostas antigas deixam de contar: não são reaproveitadas na execução nem entram no painel. O que isso não enxerga é um servidor que troca o modelo por trás do mesmo endereço e do mesmo nome. Para esse caso, o RadioBench guarda o nome que o servidor informou em cada resposta e o painel avisa se ele mudar.

**Resposta fora do formato nunca vale.** A resposta do modelo é lida ao pé da letra. Campo ausente, valor nulo, texto onde era lista, item vazio ou identificador desconhecido tornam a resposta inválida, e o exame fica retido.

## O que esta versão ainda não faz

- A releitura cega tem um leitor só, sem segundo leitor nem desempate.
- A releitura cobre os casos duvidosos e uma amostra dos demais. O painel mostra contagens só nesses casos; ele ainda não estima, a partir da amostra, o risco corrigido para todos os exames.
- A lista de releitura é feita uma vez. Se um modelo entrar depois, as discordâncias novas dele não entram na lista.
- Na página de releitura, o leitor vê a mesma imagem de 8 bits que o modelo recebeu, com brilho e contraste. Não é uma estação diagnóstica, e não há ajuste de janela sobre os tons originais.
- O lacre do conjunto de teste é uma disciplina registrada, não um cofre. Os modelos rodam em todos os exames de uma vez, e as respostas do conjunto de teste ficam guardadas na pasta do estudo. O RadioBench não as mostra antes da abertura, mas não impede que alguém abra o arquivo.
- Tem um método só, o formulário em duas rodadas, e manda a mesma imagem nas duas.
- Não mede antes se o modelo é estável para decidir se uma rodada bastaria.
- Não calcula AUC, porque o formulário responde sim ou não, e não uma pontuação.
- O controle de qualidade de imagem só marca baixa resolução e imagem em branco.
