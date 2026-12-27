import re
from services.params import SPACED_CUT_PATTERN
from datetime import datetime, timedelta


COMMANDS = [
    ("@Gork", "Interação genérica. _[Menção necessária apenas quando em grupos]_", "interaction", []),
    ("!status", "Verifica se o Gork está disponível.", "utility", []),
    ("!help", "Mostra os comandos e seus parâmetros. Aceita filtros por categoria ou comando.", "utility", []),
    ("!version", "Mostra a tag da versão do Gork em execução.", "utility", []),
    ("!change-log", "Lista as notas de todas as versões publicadas.", "utility", [
        (":version", "Mostra só uma versão. Use a versão completa ou omita o primeiro número para usar o major atual.", [("0.2.1", "Versão completa"), ("2.1", "Versão 0.2.1 em um build da série 0.x")]),
    ]),
    ("!ban", "Abre votação para banimento temporário. Exige Gork admin, ao menos 1/3 dos membros sem o Gork e mínimo de 3 votantes; maioria decide. Empate não aprova. Encerra antes se todos votarem. Use !ban @usuário.", "utility", [
        (":time", "Duração do banimento; padrão 30 minutos, máximo 3 horas.", [("3hr", "3 horas"), ("30min", "30 minutos"), ("120", "120 minutos"), ("1:30", "1 hora e 30 minutos")]),
        (":expiration", "Prazo da votação em minutos; mínimo 5, padrão 10, máximo 20.", [("5", "5 minutos"), ("10", "10 minutos"), ("20", "20 minutos")]),
    ]),
    ("!unban", "Abre votação para remover um banimento ativo (1 vez por banimento). Outros membros usam !unban @usuário; a própria pessoa banida usa !unban @me. Exige Gork admin, ao menos 1/3 dos membros sem o Gork e mínimo de 3 votantes; maioria decide. Empate não aprova. Encerra antes se todos votarem.", "utility", [
        (":expiration", "Prazo da votação em minutos; mínimo 3, padrão 5, máximo 10.", [("3", "3 minutos"), ("5", "5 minutos"), ("10", "10 minutos")]),
    ]),
    ("!audio", "Gera áudio com o texto informado. Use :voice=nome para clonar uma voz do catálogo. _[Adicione !english para falar em inglês]_", "audio", [
        (":voice", "Voz do catálogo. Ex: !audio :voice=bolsonaro Olá, tá ok? Sem o parâmetro, usa a voz padrão.", []),
    ]),
    ("!resume", "Faz um resumo das últimas 30 mensagens. _[Ignora o restante da mensagem]_", "utility", []),
    ("!search", "Pesquisa na internet. Peça um resumo, imagens da web ou vídeos do YouTube por descrição.", "search", []),
    ("!model", "Mostra o modelo sendo utilizado.", "search", []),
    ("!picture", "Envia a foto dos usuários mencionados", "image", []),
    ("!deactivate", "Deixa a foto em preto e branco com o rodapé Deactivated account. Responda a uma foto ou use !deactivate @usuário. Sem foto ou menção, usa uma foto aleatória.", "image", []),
    ("!tag", "Marque um áudio (para !sticker :audio) ou uma imagem/vídeo (para !video) para usar no próximo comando. Responda à mídia com !tag.", "audio", []),
    (
        "!sticker",
        "Cria uma figurinha a partir de mídia, texto citado ou link do YouTube (incluindo Shorts). Figurinhas feitas respondendo a uma mensagem de texto recebem o selo *GTS* (Gork Trust Seal) no canto inferior direito — uma pílula pequena semitransparente que comprova que a frase foi realmente enviada por aquela pessoa com a foto de perfil dela. _[Use | para separar as legendas de cima e de baixo]_",
        "image",
        [
            (":no-background", "Remove fundo da imagem ou video.", [("t", "Verdadeiro"),]),
            (":no-color", "Deixa a imagem ou vídeo em preto e branco.", [("t", "Verdadeiro"),]),
            (":random", "Usa uma imagem aleatória", [("t", "Verdadeiro"),]),
            (":fill", "Preenche todo o tamanho do sticker cortando o excesso da imagem.", [("true", "Verdadeiro"),]),
            (":direction", "Ativa o preenchimento e escolhe qual região do recorte preservar; o padrão é o centro.", [("top", "Cima"), ("bottom", "Baixo"), ("left", "Esquerda"), ("right", "Direita"), ("top-left", "Cima e esquerda"), ("top-right", "Cima e direita"), ("bottom-left", "Baixo e esquerda"), ("bottom-right", "Baixo e direita")]),
            (":url", "Usa um link do Twitter/X ou do YouTube como fonte da figurinha.", [("https://x.com/usuario/status/12345", "Link do post"),]),
            (":text", "A legenda da mídia enviada ou citada no WhatsApp entra por padrão. Use :text=f para ignorá-la. Uma legenda escrita na resposta ainda pode ser usada. No X/Twitter, :text=t inclui o texto do post.", [("f", "Ignora a legenda da mídia no WhatsApp. Também aceita false, n, no e 0"), ("t", "Inclui o texto do post do X/Twitter")]),
            (":tweet", "Cria um cartão de tweet com autor, avatar, texto e foto. Use !sticker :tweet <link> ou !sticker :tweet=<link>; também aceita posts só de texto.", [("t", "Verdadeiro"),]),
            (":effect", "Adiciona um efeito e transforma imagens estáticas em figurinhas animadas.", [
                ("explosion", "Explosão ActionVFX repetida no centro da imagem/vídeo"),
                ("nuclear-bomb", "Explosão nuclear sobreposta à imagem/vídeo"),
                ("breathing", "Efeito de respiração (infla e desinfla)"),
                ("rotation", "Efeito de rotação (360 graus)"),
                ("bulge", "Efeito de balão/infla"),
                ("pinch", "Efeito de pinça/implode"),
                ("swirl", "Efeito de redemoinho"),
                ("wave", "Efeito de ondas"),
                ("fisheye", "Efeito olho de peixe"),
            ]),
            (":audio", "Usa seu áudio marcado ou a faixa do vídeo. Desligado por padrão.", [("true", "Cria uma figurinha com som")]),
            (":cut", "Aplica o mesmo recorte ao vídeo e ao áudio. Aceita segundos ou minuto:segundo.", [("43-46", "Corta de 43s a 46s"), ("1:00-1:05", "Corta de 1min a 1min05s"), ("43-", "Corta a partir de 43s até o limite"), ("-46", "Corta os segundos anteriores a 46s")]),
            (":cut-video", "Recorta só o vídeo, com os mesmos formatos de :cut.", [("2-5", "Recorta o vídeo")]),
            (":cut-audio", "Recorta só o áudio, com os mesmos formatos de :cut.", [("0:12-0:15", "Recorta o áudio")]),
            (":speed", "Altera a velocidade da figurinha animada. Com rotation, define a quantidade de voltas; com explosion, define quantas vezes a explosão se repete.", [("2.0", "2 voltas com rotation ou 2 explosões com explosion"), ("10", "10 explosões durante o sticker com explosion"), ("0.5", "Metade da velocidade nos demais efeitos")]),
            (":size", "Multiplica o tamanho da área do bulge ou da explosão; padrão 1, de 0.1 a 3.", [("0.5", "Metade do tamanho"), ("2", "Dobro do tamanho")]),
            (":duration", "Duração da figurinha com explosion em segundos (0.1 a 7); padrão 3 para imagem e até 6 para vídeo. Com :cut, respeita o limite do recorte e a duração da mídia.", [("2", "Dois segundos"), ("5", "Cinco segundos")]),
            (":blur", "Aplica desfoque à imagem do sticker (0 a 100).", [("50", "Desfoque médio (50)"), ("100", "Desfoque máximo (100)")]),
            (":resize", "Redimensiona a imagem para virar figurinha, mantendo a proporção. (Se for só :resize, ajusta para o tamanho padrão).", [("t", "Verdadeiro")]),
            (":dead", "Cria uma lápide com a foto e o texto da mensagem citada.", [("t", "Verdadeiro"),]),
            (":metadata", "Controla os metadados EXIF da figurinha (ativo por padrão). Use :metadata ou :metadata=false para enviar sem metadados e sem gerar descrição.", [("false", "Desativa metadados e descrição automática")]),
            (":pack", "Define o nome do pacote nos metadados (padrão: Gork). Ao informar, não gera descrição automática.", [("\"Meu Pack\"", "Nome do pacote")]),
            (":author", "Define o autor/descrição nos metadados (padrão: descrição gerada automaticamente). Ao informar, não gera descrição automática.", [("\"Minha descrição\"", "Texto do autor/descrição")]),
        ]
    ),
    ("!english", "", "hidden", []),
    ("!remember", "Cria um lembrete para o dia, hora e tópico solicitado. _[Ex: Lembrete para comentar amanhã as 4 da tarde]_", "reminder", []),
    ("!transcribe", "Transcreve um áudio. _[Ignora o restante da mensagem]_", "audio", []),
    ("!image", "Gera ou modifica uma imagem mencionada. _[Mencione alguém para adicionar a foto de perfil ao contexto de criação. Adicione @me na mensagem e sua foto vai ser mencionada no contexto.]_", "image", []),
    (
        "!video",
        "Gera um vídeo de até 10 segundos. _[Cite uma mídia, marque uma imagem ou vídeo com !tag, ou mencione alguém/@me para adicionar referências.]_",
        "video",
        [
            (":duration", "Duração em segundos; padrão 5, máximo 10.", [("5", "Cinco segundos"), ("10", "Dez segundos")]),
            (":audio", "Gera áudio junto do vídeo; desativado por padrão.", [("t", "Verdadeiro")]),
            (":quality", "Qualidade solicitada; padrão é a menor suportada pelo modelo.", [("480", "480p"), ("720", "720p"), ("1080", "1080p"), ("2k", "2K"), ("4k", "4K")]),
        ],
    ),
    (
        "!usage",
        "Gera relatório de uso de grupos e usuários.",
        "search",
        [
            (":user", "Filtra por parte do nome do usuário no grupo.", [("\"Maria Silva\"", "Nome completo ou parcial")]),
            (":when", "Define a janela histórica.", [("7d", "Sete dias"), ("3w", "Três semanas"), ("2m", "Dois meses")]),
            (":granularity", "Agrupa o relatório; padrão: dia/24h.", [("d", "Dia"), ("w", "Semana"), ("m", "Mês")]),
        ],
    ),
    ("!describe", "Descreve uma imagem.", "image", []),
    ("!gallery", "Lista as imagens enviadas. _[Filtros podem ser feitos com termos ou datas]_", "image", []),
    ("!favorite", "Favorita uma mensagem.", "utility", []),
    ("!list", "", "hidden", []),
    ("!remove", "", "hidden", []),
    ("!twitter", "Baixa e envia o vídeo ou a primeira imagem de um link do X/Twitter. _[Ex: !twitter https://x.com/usuario/status/12345]_", "media", []),
    ("!instagram", "Baixa reels do Instagram e envia. _[Ex: !instagram https://www.instagram.com/reel/XXXXXXXX]_", "media", []),
    ("!youtube", "Baixa e envia vídeos e Shorts do YouTube em MP4. _[Use !youtube <link>]_", "media", []),
    (
        "!philo",
        "Gera uma imagem filosófica com a frase quotada (ou texto da mensagem) sobreposta à foto do filósofo escolhido.",
        "image",
        [
            (
                ":quote",
                "Escolhe o filósofo. Omita para seleção aleatória.",
                [
                    ("socrates", "Sócrates (470–399 a.C.)"),
                    ("platao", "Platão (428–348 a.C.)"),
                    ("aristoteles", "Aristóteles (384–322 a.C.)"),
                    ("nietzsche", "Nietzsche (1844–1900 d.C.)"),
                    ("tales_mileto", "Tales de Mileto (624–546 a.C.)"),
                ],
            ),
        ],
    ),
]

# Keep the dispatch order when a message contains multiple exact commands.
_COMMAND_PRIORITY = (
    "ban", "unban", "status", "help", "version", "change-log", "model", "resume", "transcribe",
    "audio", "image", "describe", "deactivate", "sticker", "tag", "video",
    "remember", "usage", "gallery", "picture", "favorite", "twitter", "instagram",
    "youtube", "philo", "search", "english", "list", "remove",
)
_COMMAND_RANK = {name: index for index, name in enumerate(_COMMAND_PRIORITY)}
_MODIFIERS = {"english", "list", "remove"}
# Moderation commands also pass through an exact-match filter before dispatch.
_EXACT_ONLY = _MODIFIERS | {"ban", "unban"}
_SPACE_DELIMITED = {"audio", "ban", "unban", "deactivate", "tag", "version", "youtube"} | _MODIFIERS
_COMMAND_TOKEN = re.compile(r"(?<!\S)![a-zA-Z][\w-]*(?=\s|$|[.,!?;:)\]}])")


def _edit_distance(source: str, target: str) -> int:
    """Count insertions, deletions, substitutions and adjacent transpositions."""
    previous = list(range(len(target) + 1))
    before_previous = previous
    for i, source_char in enumerate(source, 1):
        current = [i]
        for j, target_char in enumerate(target, 1):
            distance = min(current[j - 1] + 1, previous[j] + 1,
                           previous[j - 1] + (source_char != target_char))
            if i > 1 and j > 1 and source[i - 2] == target_char and source_char == target[j - 2]:
                distance = min(distance, before_previous[j - 2] + 1)
            current.append(distance)
        before_previous, previous = previous, current
    return previous[-1]


def _command_matches(text: str):
    for token in _COMMAND_TOKEN.finditer(text):
        name = token[0][1:].lower()
        space_delimited = token.end() == len(text) or text[token.end()].isspace()
        yield token, name, space_delimited


def resolve_command(text: str | None) -> tuple[str | None, str]:
    """Return the selected command and text with its typo corrected, if any."""
    text = text or ""
    exact = []
    typos = []
    for token, name, space_delimited in _command_matches(text):
        if name in _COMMAND_RANK:
            if space_delimited or name not in _SPACE_DELIMITED:
                exact.append((name, token))
        elif len(name) >= 3 and name.isascii() and name.isalpha():
            typos.append((name, token, space_delimited))

    primary = [match for match in exact if match[0] not in _MODIFIERS]
    if primary:
        name, token = min(primary, key=lambda match: _COMMAND_RANK[match[0]])
    else:
        corrections = []
        for typo, token, space_delimited in typos:
            candidates = []
            for candidate in _COMMAND_PRIORITY:
                limit = 2 if len(candidate) >= 6 else 1
                if candidate in _EXACT_ONLY or abs(len(typo) - len(candidate)) > limit:
                    continue
                if candidate in _SPACE_DELIMITED and not space_delimited:
                    continue
                distance = _edit_distance(typo, candidate)
                if distance <= limit:
                    candidates.append((distance, candidate))
            candidates.sort()
            if candidates and (len(candidates) == 1 or candidates[0][0] < candidates[1][0]):
                distance, candidate = candidates[0]
                corrections.append((distance, _COMMAND_RANK[candidate], candidate, token))
        if corrections:
            _, _, name, token = min(corrections, key=lambda match: match[:2])
        elif exact:
            name, token = min(exact, key=lambda match: _COMMAND_RANK[match[0]])
        else:
            return None, text

    if token[0].lower() == "!" + name:
        return name, text
    return name, text[:token.start()] + "!" + name + text[token.end():]


async def is_message_too_old(timestamp: int, max_minutes: int = 20) -> bool:
    created_at = datetime.fromtimestamp(timestamp)
    return created_at < (datetime.now() - timedelta(minutes=max_minutes))


def clean_text(text: str | None, remove_mentions: bool = True) -> str:
    if not text:
        return ""
    _, treated_text = resolve_command(text)
    for token, name, space_delimited in reversed(list(_command_matches(treated_text))):
        if name in _COMMAND_RANK and (space_delimited or name not in _SPACE_DELIMITED):
            treated_text = treated_text[:token.start()] + treated_text[token.end():]
    treated_text = re.sub(r"@gork", "", treated_text, flags=re.IGNORECASE)

    if remove_mentions:
        treated_text = re.compile(r'@\d{6,15}').sub('', treated_text)
    treated_text = re.sub(SPACED_CUT_PATTERN, '', treated_text, flags=re.IGNORECASE)
    treated_text = re.compile(r'''\s*:[a-zA-Z-]+(?:=(?:"[^"]*"|'[^']*'|\S+))?''').sub('', treated_text)
    return treated_text.strip()


def has_explicit_command(text: str | None) -> bool:
    return get_explicit_command_feature(text) is not None


def get_explicit_command_feature(text: str | None) -> str | None:
    return resolve_command(text)[0]
