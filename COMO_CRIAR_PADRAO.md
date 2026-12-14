# Como criar o padrão de laudo

O padrão de laudo é um arquivo só, `padrao/padrao.json`, na pasta do estudo. Ele é escrito por um radiologista da instituição, a partir dos laudos dela. Cada instituição tem o seu: as frases de uma não servem para outra.

Ele diz três coisas:

1. **O que o modelo responde:** uma pergunta curta por estrutura, com opções de código fixo.
2. **Como a instituição escreve (estilo):** as frases que ela usa para cada opção.
3. **O que retém um exame (política):** quais opções impedem o exame de ir para DRAFT.

O modelo nunca vê as frases nem a política. Ele só responde códigos, e o RadioBench escreve o pré-laudo com a frase da instituição. Por isso dá para mudar a política depois sem chamar o modelo de novo.

## Passo a passo

**1. Veja as frases que os laudos usam.** Com os laudos já em `entrada/`:

```
radiobench padrao --inventario
```

Isso cria `padrao/inventario.txt`, com cada linha de laudo e quantas vezes aparece. O arquivo contém texto de laudo: não copie para fora da máquina.

Rode `radiobench conferir` antes: é ele que prepara as imagens e separa os exames em conjunto de ajuste e conjunto de teste. O inventário e a conferência do padrão leem só os laudos do conjunto de ajuste. Os laudos do conjunto de teste ficam sem ler, para que o padrão seja testado em exames que não ajudaram a montá-lo.

**2. Escreva o `padrao/padrao.json`.** O formato, com nomes de exemplo:

```json
{
  "id": "nome-do-padrao", "versao": 1, "exame": "nome do exame",
  "instrucao_modelo": "Texto que vem antes das perguntas.",
  "lado": {"valores": {"direita": {"adjetivo": "direito"}, "esquerda": {"adjetivo": "esquerdo"}}},
  "outros_achados": {"campo": "outros_achados", "barra": true},
  "secoes": [
    {"id": "secao_1", "rotulo": "Nome da estrutura", "pergunta": "Pergunta ao modelo",
     "obrigatoria": true, "multipla": false,
     "opcoes": [
       {"id": "normal", "significado": "o que o modelo lê", "frases": ["Frase do serviço para o normal."], "barra": false},
       {"id": "achado_a", "significado": "...", "frases": ["Frase do serviço.", "Outra grafia da mesma frase."],
        "barra": false, "cronico": true},
       {"id": "achado_b", "significado": "...", "frases": ["Frase com lado {lado:adjetivo}."], "barra": true, "lado": true}
     ]}
  ]
}
```

Para cada opção:

- **id:** um código curto. Use `normal` para o normal.
- **significado:** o que o modelo lê para decidir. Descreva o que marcar, não o que evitar.
- **frases:** todas as grafias que a instituição usa para essa opção. A mais frequente vira a frase oficial; para escolher outra, use `frase_fixa`.
- **barra:** `true` se essa opção retém o exame.
- **cronico:** `true` para achado crônico que pode constar de um pré-laudo, como uma alteração degenerativa.
- **lado:** `true` se a frase tem lado. O modelo responde `achado_b_direita` ou `achado_b_esquerda`.

Toda seção ganha sozinha a opção `incerto`, que retém o exame. O campo `outros_achados` recebe o que nenhuma opção descreve; ele nunca vira texto de laudo e, por padrão, retém o exame.

**3. Compile e confira.**

```
radiobench padrao
```

Ele mostra:

- **cobertura por linha:** quantas linhas dos laudos têm opção no padrão;
- **cobertura por laudo:** quantos laudos estão inteiros no padrão;
- **cobertura por opção:** quantas opções aparecem de fato nos laudos;
- **ida e volta:** cada laudo é convertido em respostas e escrito de novo. "mudou_grafia" são sinônimos trocados pela frase oficial.

As linhas sem opção e as trocas de grafia ficam em `padrao/para_revisar.txt`, para o radiologista aprovar. Repita os passos 2 e 3 até estar certo.

**4. Siga para o `radiobench conferir`.**

## Cuidados que vieram da prática

- Não ponha exemplo de achado no texto para o modelo. Modelo copia exemplo.
- Não ponha frase de cautela geral, como "marque só quando tiver certeza". Isso faz o modelo deixar passar achado.
- Cobertura alta por linha não basta: um achado raro pode ser justamente a linha que ficou de fora. Confira a cobertura por laudo e leia o `para_revisar.txt`.
- Se você alterar o `padrao.json` depois de rodar modelos, as respostas antigas deixam de valer para o padrão novo.

## Mudar só a política

Para testar "e se este achado não retivesse o exame?", não mexa no padrão:

```
radiobench simular --criar-politica
radiobench simular --politica politica.yaml
```

O primeiro comando cria um arquivo com a política de hoje. Troque `true` por `false` onde quiser, e o segundo mostra a cobertura e o risco com a política nova, sem chamar nenhum modelo.
