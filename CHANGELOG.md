# Changelog

Este documento reúne as notas de cada versão do Gork. O formato está no [guia de versões](docs/releases.md).

## [0.3.0] - 2026-12-12

### Adicionado

- `!change-log` lista as notas de versões publicadas e aceita o filtro `:version`.
- `!help` aceita filtros por categoria ou comando, como `:image` e `:sticker`.
- `!sticker :text=f` permite ignorar a legenda original de mídias enviadas ou citadas no WhatsApp.

### Alterado

- Os comandos aceitam maiúsculas e minúsculas e corrigem erros de digitação próximos, com prioridade para a grafia exata.

### Corrigido

- O nome de `!sticker` é removido da legenda mesmo quando é digitado com capitalização mista ou corrigido automaticamente.
- `!sticker :tweet` usa a foto de perfil do autor fornecida pelo X.

## [0.2.1] - 2026-11-29

### Adicionado

- `!version` mostra a tag da versão do Gork em execução, com um link para ela no GitHub.
- `!youtube` baixa vídeos e Shorts do YouTube. `!sticker` também aceita links do YouTube como fonte.
