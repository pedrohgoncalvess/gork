import re
from services.params import SPACED_CUT_PATTERN
from datetime import datetime, timedelta


COMMANDS = [
    ("@Gork", "Interação genérica. _[Menção necessária apenas quando em grupos]_", "interaction", []),
    ("!status", "Verifica se o Gork está disponível.", "utility", []),
    ("!help", "Mostra os comandos disponíveis. _[Ignora o restante da mensagem]_", "utility", []),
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
    ("!search", "Faz uma pesquisa por termo na internet e retorna um resumo.", "search", []),
    ("!model", "Mostra o modelo sendo utilizado.", "search", []),
    ("!picture", "Envia a foto dos usuários mencionados", "image", []),
    ("!deactivate", "Deixa a foto em preto e branco com o rodapé Deactivated account. Responda a uma foto ou use !deactivate @usuário. Sem foto ou menção, usa uma foto aleatória.", "image", []),
    ("!tag", "Marque um áudio para usar na sua próxima figurinha com :audio. Responda ao áudio com !tag.", "audio", []),
    (
        "!sticker",
        "Cria um sticker com base em uma imagem e texto fornecido. _[Use | como separador de top/bottom]_ \n_(Obs: Mensagens quotadas com !sticker será criado um sticker da mensagem com a foto de perfil de quem enviou)_",
        "image",
        [
            (":no-background", "Remove fundo da imagem ou video.", [("t", "Verdadeiro"),]),
            (":no-color", "Deixa a imagem ou vídeo em preto e branco.", [("t", "Verdadeiro"),]),
            (":random", "Usa uma imagem aleatória", [("t", "Verdadeiro"),]),
            (":fill", "Preenche todo o tamanho do sticker cortando o excesso da imagem.", [("true", "Verdadeiro"),]),
            (":direction", "Ativa o preenchimento e escolhe qual região do recorte preservar; o padrão é o centro.", [("top", "Cima"), ("bottom", "Baixo"), ("left", "Esquerda"), ("right", "Direita"), ("top-left", "Cima e esquerda"), ("top-right", "Cima e direita"), ("bottom-left", "Baixo e esquerda"), ("bottom-right", "Baixo e direita")]),
            (":url", "Usa uma URL do Twitter/X como fonte do sticker.", [("https://x.com/usuario/status/12345", "Link do post"),]),
            (":text", "Usa o texto do post do Twitter/X como legenda do sticker.", [("t", "Verdadeiro"),]),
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
        ]
    ),
    ("!english", "", "hidden", []),
    ("!remember", "Cria um lembrete para o dia, hora e tópico solicitado. _[Ex: Lembrete para comentar amanhã as 4 da tarde]_", "reminder", []),
    ("!transcribe", "Transcreve um áudio. _[Ignora o restante da mensagem]_", "audio", []),
    ("!image", "Gera ou modifica uma imagem mencionada. _[Mencione alguém para adicionar a foto de perfil ao contexto de criação. Adicione @me na mensagem e sua foto vai ser mencionada no contexto.]_", "image", []),
    (
        "!video",
        "Gera um vídeo de até 10 segundos. _[Mencione alguém ou use @me para adicionar fotos de referência.]_",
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
    (
        "!trapo",
        "Gera um trapo de torcida com a frase nas cores do time. A frase é quebrada sozinha entre as faixas de cima e de baixo. _[Use | para escolher onde quebra. Também funciona citando uma mensagem]_",
        "image",
        [
            (":time", "Escolhe o time; padrão Grêmio. Aceita nome ou apelido, e :<time> direto também funciona.", [
                ("gremio", "Grêmio"),
                ("inter", "Internacional"),
                ("corinthians", "Corinthians"),
                ("flamengo", "Flamengo"),
                ("\"sao paulo\"", "São Paulo"),
            ]),
        ],
    ),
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

async def is_message_too_old(timestamp: int, max_minutes: int = 20) -> bool:
    created_at = datetime.fromtimestamp(timestamp)
    return created_at < (datetime.now() - timedelta(minutes=max_minutes))


def clean_text(text: str | None, remove_mentions: bool = True) -> str:
    if not text:
        return ""
    treated_text = text.strip()
    for command, _, _, _ in COMMANDS:
        treated_text = treated_text.replace(command, "")

    if remove_mentions:
        treated_text = re.compile(r'@\d{6,15}').sub('', treated_text)
    treated_text = re.sub(SPACED_CUT_PATTERN, '', treated_text, flags=re.IGNORECASE)
    treated_text = re.compile(r'\s*:[a-zA-Z-]+(?:=\S+)?').sub('', treated_text)
    return treated_text.strip()


def has_explicit_command(text: str | None) -> bool:
    if not text:
        return False
    return get_explicit_command_feature(text) is not None


def get_explicit_command_feature(text: str | None) -> str | None:
    if not text:
        return None
    lowered_text = text.lower()
    for command, _, _, _ in COMMANDS:
        if command == "!tag" and not re.search(r"(?<!\S)!tag(?=\s|$)", lowered_text):
            continue
        if command.startswith("!") and command.lower() in lowered_text:
            return command.removeprefix("!").lower()
    return None
