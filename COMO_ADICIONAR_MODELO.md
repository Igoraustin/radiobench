# Como adicionar um modelo

Os modelos de um estudo ficam no arquivo `modelos.yaml`, na pasta do estudo. O `radiobench novo-estudo` já cria esse arquivo com um exemplo comentado.

Serve qualquer servidor que fale o formato da API da OpenAI. Isso inclui modelos locais servidos por vLLM ou Ollama e a maioria dos fornecedores.

## Um bloco por modelo

```yaml
modelos:
  - id: modelo-local
    endereco: http://localhost:8000/v1
    nome: nome-do-modelo-no-servidor

  - id: modelo-de-fornecedor
    endereco: https://api.fornecedor.exemplo/v1
    nome: organizacao/nome-do-modelo
    chave_env: CHAVE_DO_FORNECEDOR
    preco_entrada_usd_por_milhao: 0.50
    preco_saida_usd_por_milhao: 2.00
```

- **id:** um apelido curto, sem espaço. É o nome que aparece nos resultados.
- **endereco:** onde o modelo atende.
- **nome:** como o servidor chama o modelo.
- **chave_env:** o **nome** da variável de ambiente que guarda a chave. Modelo local sem chave não precisa.
- **preços:** opcionais. Com eles, o RadioBench estima o custo (tokens informados pelo servidor vezes estes preços) e para antes de passar do teto do estudo. Sem eles, o modelo roda sem conta de custo e sem teto.

## A chave nunca fica no arquivo

O `modelos.yaml` guarda só o nome da variável. A chave em si fica em um destes dois lugares:

- numa variável de ambiente do sistema; ou
- num arquivo `.env` dentro da pasta do estudo, com uma linha `CHAVE_DO_FORNECEDOR=...`.

Se você escrever a chave no `modelos.yaml`, o RadioBench recusa o arquivo.

## Para onde os exames podem ir

No passo 1 você respondeu para onde os exames podem ir. O RadioBench obedece a essa resposta:

- modelo nesta máquina (`localhost`) ou em endereço numérico da rede interna é sempre aceito;
- qualquer outro endereço só é aceito se estiver na lista de destinos aprovados do estudo. Um nome de servidor interno, como `http://servidor-ia/v1`, também precisa estar na lista, porque um nome pode apontar para qualquer lugar.

Um modelo fora da lista não é chamado, nem para teste. Para aprovar outro endereço, crie um estudo novo.

## Testar

```
radiobench conferir
```

Ele faz **uma pergunta curta de texto** a cada modelo, sem nenhum exame, e mostra quem respondeu. Um modelo que já respondeu uma vez não é chamado de novo. Um modelo que falhou é tentado outra vez na próxima conferência.

O teste comparação precisa de pelo menos dois modelos funcionando. Os outros precisam de um.

## O que fica gravado

- As respostas dos modelos ficam em `saida/cache/`, dentro da pasta do estudo. Uma resposta guardada não é pedida de novo enquanto a imagem, o prompt e a configuração do modelo forem os mesmos.
- O arquivo `saida/diario.jsonl` anota cada execução: quando, qual modelo, quantas chamadas novas, quantas vieram do cache e o custo.
- As imagens dos exames não entram nos registros do RadioBench.
