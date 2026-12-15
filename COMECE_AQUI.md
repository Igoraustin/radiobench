# Comece aqui

Um estudo tem quatro passos, sempre nesta ordem. A qualquer momento, o comando `radiobench`, sozinho, mostra em que passo você está e o que fazer em seguida.

O RadioBench trabalha só com os exames reais da instituição, já anonimizados. Ele não traz exames de exemplo.

## Passo 1. Escolher os testes

Crie uma pasta para o estudo, fora do repositório (o RadioBench recusa uma pasta que esteja dentro de um repositório git), entre nela e rode:

```
radiobench novo-estudo
```

Ele faz seis perguntas. Cada uma tem uma sugestão entre colchetes; para aceitar, aperte Enter.

1. O nome do estudo.
2. Quais testes você quer. Pode marcar vários:
   - triagem: o modelo separa o exame normal do alterado?
   - pré-laudo: o texto do modelo bate com o laudo?
   - comparação: modelo A contra modelo B, nos mesmos exames;
   - estabilidade: o modelo muda de resposta sozinho?
3. Com o que comparar. Nesta versão, a comparação é sempre com o laudo original.
4. O risco máximo aceito: de cada 100 exames liberados para pré-laudo, quantos no máximo podem ter um achado importante.
5. Para onde os exames podem ir: só modelos locais, ou os endereços das APIs aprovadas.
6. O teto de gasto com chamadas de modelo.

As respostas ficam em `estudo.yaml`, travadas. O arquivo `protocolo.md` diz o mesmo em palavras.

Errou uma resposta? Antes de rodar qualquer modelo, use `radiobench novo-estudo --refazer`.

## Passo 2. Juntar o necessário

São três coisas:

- **os exames e os laudos**, em `entrada/`, como explica o [COMO_COLOCAR_EXAMES.md](COMO_COLOCAR_EXAMES.md);
- **os modelos**, no arquivo `modelos.yaml`, como explica o [COMO_ADICIONAR_MODELO.md](COMO_ADICIONAR_MODELO.md);
- **o padrão de laudo** da instituição, em `padrao/padrao.json`, como explica o [COMO_CRIAR_PADRAO.md](COMO_CRIAR_PADRAO.md). É a parte que pede um radiologista. Depois de escrito, rode `radiobench padrao`.

Depois rode:

```
radiobench conferir
```

Ele conta os exames, prepara as imagens, faz uma pergunta curta de texto a cada modelo e confere o padrão. Mostra tudo o que falta de uma vez, com o que fazer em cada caso. O que já foi feito não é refeito, então rodar de novo é rápido.

Para os exames há três situações:

- **Pode seguir:** os exames prontos entram no estudo.
- **Ficam fora:** exames sem imagem ou sem laudo não entram, e o resto segue. Corrija e confira de novo quando quiser.
- **Pare:** se algum DICOM tiver identificação do paciente ou do local, o estudo não roda até isso ser resolvido.

Se você acrescentar ou tirar exames depois, o `radiobench` avisa que a entrada mudou e pede para conferir de novo.

## Passo 3. Rodar

```
radiobench rodar
```

Antes de gastar, ele mostra o plano e pede confirmação:

```
O QUE VAI RODAR    método: formulário, 2 rodadas por exame

  modelo-a: 600 chamadas novas de 600 (0 já feitas); custo ainda desconhecido (aparece depois do primeiro lote)

  Gasto até agora: US$ 0.00. Teto do estudo: US$ 20.00.

Continuar? [s/N]:
```

Enquanto roda, uma barra mostra o andamento. Em outra janela, `radiobench` mostra a mesma barra.

- **Pode interromper.** O que já respondeu fica guardado. Rode `radiobench rodar` de novo e ele continua de onde parou.
- **Falhou alguma chamada?** Rode de novo: só o que falhou é tentado outra vez. O provedor pode cobrar pela tentativa que falhou.
- **Teto de custo.** O custo é uma estimativa, feita com os preços do `modelos.yaml`. A execução confere o gasto a cada 20 exames e para antes do lote que passaria do teto, então o gasto pode passar um pouco dele. Modelo sem preço informado não tem teto.

## Passo 4. Ver o resultado

```
radiobench painel
```

Ele gera `saida/painel.html`. Abra no navegador. O painel só tem números e códigos de exame: nenhuma imagem, nenhum texto de laudo. O [METODO.md](METODO.md) explica cada número.

**O painel mostra o conjunto de ajuste.** Parte dos exames (30%, se você aceitou a sugestão) fica reservada como conjunto de teste, e o resultado dela fica fechado. Compare modelos, ajuste o padrão e simule políticas olhando só o ajuste. Quando tudo estiver escolhido, abra o teste uma vez:

```
radiobench painel --abrir-teste
```

A abertura fica registrada no estudo e aparece no painel. Se depois dela você mudar o padrão, acrescentar um modelo ou apontar o mesmo apelido para outro modelo, o teste fecha de novo, e o painel avisa. Ele também mostra quantas vezes o teste foi aberto.

Para acompanhar enquanto roda, use `radiobench painel --vivo`. Ele abre uma página só nesta máquina, que se atualiza sozinha. Enquanto a execução não termina, ela mostra andamento, falhas e custo, e esconde as métricas.

## Depois: releitura cega dos casos duvidosos

O painel compara o modelo com o laudo original. Quando os dois discordam, ele não sabe quem está certo. Para saber, um radiologista relê esses exames sem ver o laudo nem a resposta do modelo:

```
radiobench releitura
```

O comando monta a lista e abre uma página só nesta máquina. A página mostra um exame por vez: a imagem, com zoom, brilho, contraste e inversão, e o mesmo formulário que o modelo preenche.

- **A lista mistura dois tipos de caso:** todos os exames em que modelo e laudo discordam, e uma amostra sorteada dos exames em que concordam. A ordem é sorteada. Assim quem lê não sabe por que cada exame está ali.
- **Pode parar e voltar.** Cada leitura fica gravada. Rode o comando de novo e ele continua do próximo.
- **Quem lê.** De preferência, não quem assinou o laudo original. E sempre nesta página, nunca no PACS, onde o laudo aparece.

Depois de ler, rode `radiobench painel`. Ele ganha a parte "Releitura cega", que mostra, em cada tipo de discordância, quantas vezes a releitura viu achado.

## Depois: testar outra política

Para ver o que mudaria se um achado deixasse de reter o exame, sem chamar nenhum modelo:

```
radiobench simular --criar-politica
radiobench simular --politica politica.yaml
```

A simulação usa só o conjunto de ajuste.

## Se algo der errado

Toda mensagem de erro tem duas partes: o que aconteceu e o que fazer. Se a segunda parte não resolver, o defeito é do RadioBench: abra uma ocorrência no repositório, sem colar nenhum dado de exame.
