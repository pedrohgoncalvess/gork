# Changelog

Este documento reúne as notas de cada versão do Gork. O formato está no [guia de versões](docs/releases.md).

## [0.8.0] - 2026-12-29

### Adicionado

- Figurinhas com áudio (`!sticker` com vídeo ou áudio marcado por `!tag`) agora ajustam a velocidade do áudio junto do parâmetro `:speed` (usando encadeamento de filtros `atempo` no FFmpeg), mantendo a velocidade original do áudio em efeitos puramente visuais como `rotation` e `explosion`.

### Corrigido

- O comando `!picture` passa a ignorar menções ao próprio Gork (por ID, telefone com ou sem o nono dígito brasileiro e LID), enviando apenas a foto dos demais usuários mencionados ou informando que ninguém foi mencionado quando só o Gork é citado.

## [0.7.0] - 2026-12-27

### Adicionado

- Nova opção **Responder citações de mídia** (`reply_to_media_quote`, desativada por padrão) configurável por grupo e por contato no painel administrativo (**Acessos → Grupos** e **Acessos → Usuários**, no botão **Gerenciar**). Quando desativada, o Gork não responde a mensagens comuns que citam mídias enviadas por ele (imagem, vídeo, figurinha, áudio ou documento), mas continua executando normalmente comandos que atuam sobre a mídia citada (`!sticker`, `!image`, `!video`, `!describe`, `!deactivate`, `!tag`, `!transcribe` e `!favorite`) ou menções diretas em grupos. Requer a migração `20261227_01_ReplyToMediaQuote`.

### Corrigido

- Comandos explícitos avulsos enviados em grupos (como `!video`, `!sticker` ou `!resume`) sem mencionar o Gork ou responder a uma mensagem dele não são mais executados automaticamente.

## [0.6.2] - 2026-12-27

### Corrigido

- Imagens de referência enviadas na geração de vídeo (`!video`, citações, `!tag`, menções e encadeamento) com largura ou altura abaixo de 320px agora recebem upscale proporcional automático para evitar recusas de resolução mínima nos provedores (como o Alibaba Wan 3.0).

## [0.6.1] - 2026-12-27

### Corrigido

- Falhas assíncronas durante a geração de vídeo na OpenRouter agora registram o código e o detalhe do erro devolvido pelo provedor (com modelo e `job_id`, sem incluir o prompt) e respondem no WhatsApp citando a mensagem original com um motivo mais claro (segurança, privacidade, mídia de referência ou timeout).

## [0.6.0] - 2026-12-26

### Adicionado

- O comando `!tag` agora aceita imagens e vídeos (anexados ou citados) para uso como referência no próximo `!video` (ou pedido de vídeo em texto), seguindo o mesmo comportamento por usuário de última marcação do `!tag` com áudio: consumo após o envio bem-sucedido, liberação em caso de falha e proteção contra uso concorrente.
- O comando `!model` passa a exibir o modelo de vídeo (`video-generation`) em uso na conversa, junto dos modelos de texto, áudio e imagem.

## [0.5.0] - 2026-12-26

### Adicionado

- Encadeamento de artefatos entre ações no mesmo turno (`save_as`, `from_artifact` e `deliver`), permitindo usar uma imagem gerada diretamente em `sticker`, `video` ou `describe` sem precisar enviar o passo intermediário.
- `generate_sticker` passa a suportar efeitos animados (`effect`, `speed`, `size` e `duration`), enviando a figurinha gerada pelo pipeline animado.
- Figurinhas de citação de texto com foto de perfil recebem o selo GTS (Gork Trust Seal) e metadados EXIF configuráveis (`:metadata`, `:pack` e `:author`), com descrição automática opcional.
- Painel administrativo passa a listar modelos ativos da OpenRouter com alertas, totais de créditos, gráficos de consumo por modelo/grupo e filtros de uso.
- Mensagens em grupo sinalizam explicitamente ao agente quando são direcionadas ao Gork.

### Alterado

- Mensagens com mídia e legenda agora exibem o marcador `[Media: ...]` junto da legenda no contexto conversacional, e citações de mensagens enviadas enquanto o Gork estava offline preservam a mídia e a legenda recebidas no webhook.
- WAHA/GOWS atualizado para a versão `2026.11.1` e busca de tweets ajustada para GraphQL com registro de falhas de download.

### Corrigido

- Responder citando um comando `!image` anterior (como `@gork faça o que ele pediu`) agora executa o pedido de imagem citado, preserva suas menções (`@me` resolvido para o autor original), recupera a foto citada ou da mensagem pai (2 saltos) e faz fallback para o S3 quando a referência do WAHA não está mais disponível.
- Assets estáticos do painel administrativo recebem cache-busting para evitar JavaScript desatualizado.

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
