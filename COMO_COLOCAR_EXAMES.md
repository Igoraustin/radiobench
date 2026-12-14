# Como colocar exames e laudos

Tudo fica na pasta `entrada/` do estudo, fora do repositório.

## Uma pasta por exame

```
entrada/
  exames/
    EX0001/
      pa.dcm
      perfil.dcm     (opcional)
      laudo.txt
    EX0002/
      pa.dcm
      laudo.txt
```

- **O nome da pasta é o código do exame.** Use um código que não identifique o paciente. Não use o número do prontuário nem o número do pedido.
- **Imagem:** DICOM (`.dcm`) é o melhor. PNG ou JPG também são aceitos.
- **Incidência:** no DICOM ela é lida do cabeçalho. Em PNG ou JPG, e quando o cabeçalho não informa, vale o nome do arquivo: `pa`, `ap` ou `perfil`.
- **Laudo:** um arquivo `laudo.txt` com o texto do laudo, em UTF-8.

## Laudos em uma planilha, se preferir

Em vez de um `laudo.txt` por pasta, você pode pôr todos os laudos em `entrada/laudos.csv`, com duas colunas:

```
id;laudo
EX0001;"Texto do laudo do primeiro exame."
EX0002;"Texto do laudo do segundo exame."
```

O `id` tem que ser igual ao nome da pasta do exame. Se um exame tiver os dois, vale o `laudo.txt`.

## Antes de colocar: anonimização

Os exames precisam chegar **já anonimizados**. O `radiobench conferir` não anonimiza; ele só confere e recusa o que encontrar.

O que ele confere no cabeçalho do DICOM: nome do paciente, data de nascimento, endereço, telefone, outros identificadores, nomes de médicos e operadores, nome e endereço da instituição, nome da estação e número do pedido. Qualquer um desses campos preenchido faz o estudo parar.

O que ele **não** confere, e continua sendo responsabilidade de quem prepara os dados:

- nome ou registro escrito **em cima da imagem**. Ele só avisa quando o próprio DICOM declara que há texto gravado;
- nomes de pessoas **dentro do texto do laudo**;
- PNG e JPG, que não têm cabeçalho para conferir.

## O que acontece com as imagens

O `radiobench conferir` prepara as imagens em `saida/imagens/`, sem alterar o que está em `entrada/`:

- **De um DICOM** ele gera duas imagens: uma com os valores originais em 16 bits, sem janela aplicada e no tamanho original, e outra em 8 bits, com a janela do próprio exame, que é a que o modelo recebe.
- **Um PNG de 8 bits** já está pronto para o modelo e é usado como veio, sem cópia.
- Cada exame ganha uma ficha (`exame.json`) com tamanhos, incidência e a impressão digital de cada arquivo. A ficha não guarda nome, data nem o número do paciente.

Se o DICOM vier comprimido (JPEG ou JPEG 2000) e a conversão falhar, instale os decodificadores:

```
pip install pylibjpeg pylibjpeg-libjpeg pylibjpeg-openjpeg
```

## Depois de colocar

```
radiobench conferir
```

Ele mostra quantos exames estão prontos e, para cada problema, quais exames e o que fazer.
