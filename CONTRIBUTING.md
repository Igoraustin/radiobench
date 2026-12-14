# Como contribuir

Contribuições são bem-vindas: correção de defeito, melhoria de texto, método novo.

## A regra que não tem exceção

**Nenhum dado clínico entra neste repositório, nem em pedido de ajuda.** Isso vale para o código, os testes, os exemplos, as mensagens de commit, as *issues* e os *pull requests*.

Não envie, em nenhuma forma:

- imagem de exame, mesmo recortada ou anonimizada;
- texto de laudo, mesmo um trecho;
- arquivo gerado por um estudo (`inventario.txt`, `para_revisar.txt`, `compilado.json`, `respostas.jsonl`, o painel);
- nome de paciente, de médico ou de instituição, endereço de servidor ou chave de API.

Para relatar um defeito, descreva o que você fez e copie a mensagem do programa. As mensagens do RadioBench trazem só contagens e códigos. Se a mensagem mostrar algo que não deveria, isso é um defeito grave: avise sem copiar o conteúdo.

## Antes de enviar

1. Instale com as ferramentas de teste: `pip install ".[dev]"`.
2. Rode os testes: `python -m pytest`. Eles não usam a rede.
3. Teste novo segue a regra do projeto: não cria arquivo de exame nem de laudo, real ou inventado. Use rótulos neutros, como `secao_1` e `achado_a`.

O [AGENTS.md](AGENTS.md) traz as regras de código, que valem para pessoas e para assistentes de IA.

## O que tende a ser recusado

- Exame ou laudo de exemplo, mesmo sintético.
- Código que envie dado para fora do endereço aprovado no estudo.
- Mudança que deixe um exame ir para DRAFT sem uma resposta válida e limpa de cada rodada.
- Dependência nova pesada, sem necessidade clara.
