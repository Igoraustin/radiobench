# Regras para quem programa aqui

Valem para pessoas e para assistentes de IA (Claude Code, Codex e outros).

## Dados

- Este repositório é público. Nenhum exame, laudo, resultado, chave, nome de instituição ou endereço de servidor entra nele, nem em teste, nem em exemplo, nem em mensagem de commit.
- Os estudos ficam em pastas fora do repositório.
- O RadioBench não usa exames inventados, nem no uso nem nos testes. O que depende de imagem ou de laudo se verifica com exames reais, dentro da instituição, e o resultado dessa verificação não vem para cá.
- Nunca imprima nem grave o texto de um laudo ou o valor de um campo que identifica alguém. Mostre códigos de exame e nomes de campo.

## Não retestar

- Nunca rode `radiobench rodar` sem ordem explícita do responsável pelo estudo.
- Quando perguntarem como está a análise, rode `radiobench` (ou `radiobench status`) e mostre a saída como veio.
- Antes de qualquer análise, leia o que já foi gravado em `saida/`. Uma pergunta sobre resultado se responde pelo que já rodou.
- Mudar política, métrica ou painel não chama modelo: use `radiobench painel` e `radiobench simular`.
- A releitura cega é feita por um radiologista, na página do `radiobench releitura`. Um assistente de IA nunca preenche uma leitura nem grava em `saida/releitura/`.
- O conjunto de teste fica fechado. Nunca rode `radiobench painel --abrir-teste` sem ordem explícita do responsável pelo estudo, e não leia as respostas dos exames de teste direto nos arquivos de `saida/`.
- O texto que vai ao modelo nunca menciona a política. O modelo descreve; o código decide.

## Código

- Os testes daqui não usam a rede e não criam arquivo de exame nem de laudo: `python -m pytest`. Eles cobrem o estudo travado, as perguntas, as mensagens, os modelos (com um modelo falso local e só texto) e a decisão de DRAFT (com um padrão de rótulos neutros, sem texto de laudo).
- Rode só os testes da parte que você alterou; a bateria completa, antes de entregar.
- Mensagens para o usuário em português, com duas partes: o que aconteceu e o que fazer. Erro que o usuário pode corrigir é `ErroDeUso`.
- Nomes de funções e comentários no código em inglês.
- Simplicidade é requisito: quem usa só precisa lembrar do comando `radiobench`. Opção nova entra com valor sugerido e não aparece nos quatro passos se não for necessária.
- A leitura da resposta de um modelo é estrita. Na dúvida, o exame fica retido: ausência, erro ou resposta inválida nunca liberam um exame.
