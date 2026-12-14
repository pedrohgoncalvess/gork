# Changelog

Este documento reúne as notas de cada versão do Gork. O formato está no [guia de versões](docs/releases.md).

## [0.4.1] - 2026-12-14

### Adicionado

- Áudios recebidos são transcritos no arquivamento, o que permite buscar pelas palavras faladas mesmo quando a mensagem não recebe uma resposta.
- Documentos passam a ser encontrados pelo texto extraído localmente de PDFs com texto selecionável, DOCX, XLSX, PPTX e arquivos de texto.
- Um utilitário preenche o índice de figurinhas arquivadas usando OCR local ou o provedor visual configurado.

### Alterado

- Figurinhas animadas são descritas a partir de até três quadros e a descrição inclui a transcrição do texto legível.
- A busca de mídia reaproveita pontuações de textos repetidos e elimina comparações que não podem alcançar o limiar de relevância.

### Corrigido

- Anexos duplicados com indexação incompleta voltam a ser processados quando chegam novamente.
- Falhas nas ferramentas de busca de mídia registram o tipo do erro sem incluir a consulta ou o conteúdo do arquivo.

## [0.4.0] - 2026-12-13

### Adicionado

- A busca na web envia imagens como anexos no WhatsApp e inclui a fonte na legenda. Para memes e cenas específicas, o Gork confere os detalhes visíveis e o texto das imagens candidatas.
- O Gork encontra vídeos no YouTube por descrição e apresenta os links dos resultados.
- Documentos do WhatsApp passam a ser arquivados e podem ser encontrados pelo nome ou pela legenda.
- Novas figurinhas estáticas recebem descrições que incluem o texto legível para facilitar a busca.

### Alterado

- As buscas de mídia e as pesquisas na web compartilham um aviso escrito pelo agente e enviado uma vez antes da primeira busca. O agente pode refinar a consulta a partir dos resultados.
- A busca de mídias armazenadas filtra candidatos pouco relevantes e pode apresentar até três opções.

### Corrigido

- Uma busca sem resultado confiável deixa de encaminhar um anexo recente do histórico como se fosse a mídia pedida.

## [0.3.0] - 2026-12-12

### Adicionado

- `!change-log` lista as notas de versões publicadas e aceita o filtro `:version`.
- `!help` aceita filtros por categoria ou comando, como `:image` e `:sticker`.
- `!sticker :text=f` permite ignorar a legenda original de mídias enviadas ou citadas no WhatsApp.

### Alterado

- Os comandos corrigem erros de digitação próximos, com prioridade para a grafia exata.

### Corrigido

- `!sticker` funciona com capitalização mista, como `!sTicKer`, e o comando é removido da legenda mesmo quando é corrigido automaticamente.
- `!sticker :tweet` usa a foto de perfil do autor fornecida pelo X.

## [0.2.1] - 2026-11-29

### Adicionado

- `!version` mostra a tag da versão do Gork em execução, com um link para ela no GitHub.
- `!youtube` baixa vídeos e Shorts do YouTube. `!sticker` também aceita links do YouTube como fonte.
