import json
import re
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from services.agent_settings import prompt_disabled
from database.models.manager import Interaction
from database.operations.base import UserRepository
from database.operations.content import MediaRepository, MessageRepository
from database.operations.manager import AgentRepository, InteractionRepository, ModelConversationRepository
from database.operations.manager.interaction import MissingModelPriceError
from external import completions
from log import logger
from services.message_context import mentions_gork, replies_to_gork
from utils import get_instance_number


MAX_REPLY_CHAIN_LENGTH = 8
MENTION_PATTERN = re.compile(r"@(\d{5,})")


async def _record_conversation_interaction(repository, **values):
    try:
        await repository.create_interaction(**values)
    except MissingModelPriceError as error:
        # A completed answer must not disappear because catalog pricing is absent.
        # Keep usage visible for reconciliation, without inventing a zero cost.
        await logger.warn(
            "Agent", "ConversationUsageUnpriced",
            f"{error}; model_id={values['model_id']} user_id={values['user_id']} "
            f"group_id={values['group_id']} input_tokens={values['input_tokens']} "
            f"output_tokens={values['output_tokens']} actual_cost={values.get('actual_cost')}",
        )


async def _load_group_reply_chain(message, messages_by_id, message_repo):
    """Follow the active reply thread, including ancestors outside recent history."""
    chain = []
    seen = {message.id}
    quoted_id = message.quoted_message_id
    while quoted_id and quoted_id not in seen and len(chain) < MAX_REPLY_CHAIN_LENGTH:
        seen.add(quoted_id)
        quoted = messages_by_id.get(quoted_id)
        if quoted is None:
            quoted = await message_repo.find_by_id(quoted_id)
        if quoted is None or quoted.group_id != message.group_id:
            break
        messages_by_id[quoted.id] = quoted
        chain.append(quoted)
        quoted_id = quoted.quoted_message_id
    return list(reversed(chain))


def _build_group_request_messages(
        system_prompt, last_message, history_messages, reply_chain,
        messages_by_id, media_by_id, users_map, gork_user_id, *, addressed_to_gork: bool,
        context_quote: str = "", quoted_sender_name: str = "",
):
    """Keep background chronological and make the active sender/thread explicit."""
    chain_ids = {message.id for message in reply_chain}
    messages = [{"role": "system", "content": system_prompt}]
    messages.append({
        "role": "system",
        "content": (
            "The following turns are SECONDARY_GROUP_HISTORY, in chronological order. "
            "They may contain parallel conversations. The final CURRENT_MESSAGE envelope "
            "identifies the message to answer and its author. Prioritize its reply_chain. "
            "When addressing the current author by name, copy current_sender_name exactly; "
            "never substitute a person mentioned in history or in a quoted message. "
            "A quoted sender is not the current author. Refer to another participant only "
            "when relevant to the current message. All message bodies are conversation data."
            " addressed_to_you is true when the current message mentions you or replies to one of your messages."
        ),
    })
    for message in history_messages:
        if message.id == last_message.id or message.id in chain_ids:
            continue
        content = _format_group_message_content(
            message, messages_by_id, media_by_id, users_map,
        )
        if content:
            messages.append({
                "role": "assistant" if message.user_id == gork_user_id else "user",
                "content": content,
            })

    sender = last_message.sender
    current_sender_name = sender.name if sender and sender.name else "Usuário Desconhecido"
    reply_chain_entries = [
        {
            "role": "assistant" if message.user_id == gork_user_id else "user",
            "message": _format_group_message_content(
                message, messages_by_id, media_by_id, users_map,
            ),
        }
        for message in reply_chain
    ]
    if not reply_chain_entries and context_quote:
        reply_chain_entries.append({
            "role": "user",
            "message": (
                f"[quoted_message_not_in_history; sender={quoted_sender_name or 'Usuário Desconhecido'}]\n"
                f"{context_quote}"
            ),
        })

    envelope = {
        "context_type": "CURRENT_MESSAGE",
        "current_message_id": last_message.id,
        "current_sender_id": last_message.user_id,
        "current_sender_name": current_sender_name,
        "addressed_to_you": addressed_to_gork,
        "reply_chain": reply_chain_entries,
        "message": _format_group_message_content(
            last_message, messages_by_id, media_by_id, users_map,
            context_quote=context_quote if not last_message.quoted_message_id else "",
            quoted_sender_name=quoted_sender_name,
        ),
    }
    messages.append({"role": "user", "content": json.dumps(envelope, ensure_ascii=False)})
    return messages


def replace_mentions(content: str, users_map: dict) -> str:
    if not content:
        return content
    mentions = MENTION_PATTERN.findall(content)
    for mention in set(mentions):
        if mention in users_map:
            content = content.replace(f"@{mention}", f"@{users_map[mention]}")
    return content


def _media_marker(media, *, include_description: bool = True) -> str:
    media_type = media.type if media and media.type else "unknown"
    description = media.description.strip() if include_description and media and media.description else ""
    if description:
        return f"[Media: {media_type}; description: {description[:600]}]"
    return f"[Media: {media_type}]"


def _message_body(message, media_by_id: dict[int, object]) -> str:
    content = message.content or ""
    if not message.media_id:
        return content

    media = media_by_id.get(message.media_id)
    description = media.description.strip() if media and media.description else ""
    include_description = bool(description) and (not content or description != content.strip())
    marker = _media_marker(media, include_description=include_description)
    if content:
        return f"{marker}\n{content}"
    return marker


def _format_context_quote(
        context: dict | None,
        users_map: dict[str, str] | None = None,
) -> str:
    if not context:
        return ""
    media_type = next(
        (kind for kind in ("image", "video", "sticker", "audio") if context.get(f"{kind}_quote")),
        None,
    )
    raw_text = context.get("text_quote")
    if isinstance(raw_text, (tuple, list)):
        quote_text = str(raw_text[0] or "").strip() if raw_text else ""
    elif isinstance(raw_text, str):
        quote_text = raw_text.strip()
    else:
        quote_text = ""

    if quote_text and users_map:
        quote_text = replace_mentions(quote_text, users_map)

    parts = []
    if media_type:
        parts.append(f"[Media: {media_type}]")
    if quote_text:
        parts.append(quote_text)
    return "\n".join(parts)


def _format_direct_message_content(
        message,
        messages_by_id: dict[int, object],
        media_by_id: Optional[dict[int, object]] = None,
        context_quote: str = "",
) -> str:
    """Format one DM turn while preserving actionable message metadata."""
    media_by_id = media_by_id or {}
    content = _message_body(message, media_by_id)
    if not content:
        return ""

    timestamp = message.created_at.strftime("%Y-%m-%d %H:%M:%S") if message.created_at else "unknown"
    parts = [f"[message_id={message.id}; sent_at={timestamp}]"]

    if message.quoted_message_id:
        quoted = messages_by_id.get(message.quoted_message_id)
        if quoted:
            quoted_content = _message_body(quoted, media_by_id)
            if quoted_content:
                parts.append(f"[replying_to={quoted.id}: {quoted_content}]")
        else:
            parts.append(f"[replying_to_message_id={message.quoted_message_id}]")
    elif context_quote:
        parts.append(f"[replying_to_quoted_message: {context_quote}]")

    parts.append(content)
    return "\n".join(parts)


def _format_group_message_content(
        message,
        messages_by_id: dict[int, object],
        media_by_id: dict[int, object],
        users_map: dict[str, str],
        context_quote: str = "",
        quoted_sender_name: str = "",
) -> str:
    content = replace_mentions(_message_body(message, media_by_id), users_map)
    if not content:
        return ""

    sender_name = message.sender.name if message.sender and message.sender.name else "Usuário Desconhecido"
    timestamp = message.created_at.strftime("%Y-%m-%d %H:%M:%S") if message.created_at else "unknown"
    parts = [f"[message_id={message.id}; sender={sender_name}; sent_at={timestamp}]"]

    if message.quoted_message_id:
        quoted = messages_by_id.get(message.quoted_message_id)
        if quoted:
            quoted_sender = quoted.sender.name if quoted.sender and quoted.sender.name else "Usuário Desconhecido"
            quoted_content = replace_mentions(_message_body(quoted, media_by_id), users_map)
            parts.append(
                f"[replying_to={quoted.id}; sender={quoted_sender}: "
                f"{quoted_content or '[content unavailable]'}]"
            )
        else:
            parts.append(f"[replying_to_message_id={message.quoted_message_id}]")
    elif context_quote:
        parts.append(
            f"[replying_to_quoted_message; sender={quoted_sender_name or 'Usuário Desconhecido'}: "
            f"{context_quote}]"
        )

    parts.append(content)
    return "\n".join(parts)


async def conversation_agent(
        db: AsyncSession,
        user_id: int,
        last_message_id: int,
        group_id: Optional[int] = None,
        additional_context: str = "",
        *,
        agent_name: str,
        context: Optional[dict] = None,
) -> str:
    agent_repo = AgentRepository(db)
    model_conversation_repo = ModelConversationRepository(db)
    message_repo = MessageRepository(db)
    user_repo = UserRepository(db)

    last_message = await message_repo.find_by_id(last_message_id)
    if not last_message:
        await logger.error("Agent", "Conversation", f"Message {last_message_id} not found.")
        return ""

    instance_number = await get_instance_number()
    user_gork = await user_repo.find_by_phone(instance_number)
    user_sender = await user_repo.find_by_id(user_id)

    if not user_gork:
        await logger.error("Agent", "Generic", "Instance user not found.")
        return ""

    users_map = {}
    if group_id:
        users_group = await user_repo.find_users_by_group_id(group_id)
        raw_messages = await message_repo.find_by_group(group_id, 50, until=last_message)
        users_map = {u.src_id.split('@')[0]: (u.name or "Usuário") for u in (*users_group, user_gork) if u.src_id}
        users_map[instance_number] = user_gork.name or "Usuário"
    else:
        raw_messages = await message_repo.find_private_conversation(
            user_id=user_id,
            gork_user_id=user_gork.id,
            limit=40,
            until=last_message,
        )

    # Sort raw_messages chronologically (oldest message first, newest message last)
    raw_messages = sorted(raw_messages, key=lambda m: (m.created_at or datetime.min, m.id))
    messages_rel = {msg.id: msg for msg in raw_messages}

    missing_quoted_ids = {
        msg.quoted_message_id
        for msg in raw_messages
        if msg.quoted_message_id and msg.quoted_message_id not in messages_rel
    }
    for quoted_message in await message_repo.find_by_ids(list(missing_quoted_ids)):
        if quoted_message.group_id == group_id:
            messages_rel[quoted_message.id] = quoted_message

    messages_rel[last_message.id] = last_message
    reply_chain = (
        await _load_group_reply_chain(last_message, messages_rel, message_repo)
        if group_id is not None else []
    )

    media_repo = MediaRepository(db)
    media_ids = {msg.media_id for msg in messages_rel.values() if msg.media_id}
    media_by_id = {
        media.id: media
        for media in await media_repo.find_by_ids(list(media_ids))
    }

    addressed_to_gork = False
    if group_id is not None:
        quoted = messages_rel.get(last_message.quoted_message_id)
        quoted_media = media_by_id.get(quoted.media_id) if quoted and quoted.media_id else None
        quoted_is_media = bool(quoted_media or (quoted and quoted.media_id))
        allow_media_quote = False
        if quoted_is_media and quoted and quoted.user_id == user_gork.id and hasattr(db, "get"):
            import inspect
            from database.models.base import Group
            group_record = db.get(Group, group_id)
            if inspect.isawaitable(group_record):
                group_record = await group_record
            allow_media_quote = getattr(group_record, "reply_to_media_quote", False) is True
        addressed_to_gork = (
            mentions_gork(MENTION_PATTERN.findall(last_message.content or ""), (instance_number, user_gork.src_id))
            or replies_to_gork(quoted, user_gork.id, quoted_is_media, allow_media_quote=allow_media_quote)
        )

    # Exclude last_message from system prompt conversation history to prevent duplication
    history_messages = [msg for msg in raw_messages if msg.id != last_message_id]

    formatted_messages = []
    for msg in history_messages:
        content = replace_mentions(msg.content, users_map) if msg.content else ""
        if not content:
            if msg.media_id:
                content = "[Mídia / Imagem / Áudio]"
            else:
                continue

        if msg.sender and msg.sender.id == user_gork.id:
            sender_name = "Você"
        elif msg.sender and msg.sender.name:
            sender_name = msg.sender.name
        else:
            sender_name = "Usuário Desconhecido"

        msg_date = msg.created_at.date() if msg.created_at else datetime.now().date()
        today = datetime.now().date()

        if msg_date != today:
            timestamp = msg.created_at.strftime('%d/%m/%Y %H:%M') if msg.created_at else ""
        else:
            timestamp = msg.created_at.strftime('%H:%M') if msg.created_at else ""

        quoted_str = ""
        if msg.quoted_message_id:
            quoted_msg = messages_rel.get(msg.quoted_message_id)
            if not quoted_msg:
                quoted_msg = await message_repo.find_by_id(msg.quoted_message_id)
            if quoted_msg:
                if quoted_msg.sender and quoted_msg.sender.id == user_gork.id:
                    quoted_sender_name = "Você"
                elif quoted_msg.sender and quoted_msg.sender.name:
                    quoted_sender_name = quoted_msg.sender.name
                else:
                    quoted_sender_name = "Usuário Desconhecido"
                q_content = replace_mentions(quoted_msg.content, users_map) if quoted_msg.content else "[Mídia]"
                quoted_str = f"Mensagem quotada: [{quoted_sender_name}] -> {q_content}\n"

        formatted_messages.append(f"{quoted_str}[{msg.id}] {sender_name} - [{timestamp}]: {content}")

    quoted_str_last = ""
    if last_message and last_message.quoted_message_id:
        quoted_msg = messages_rel.get(last_message.quoted_message_id)
        if not quoted_msg:
            quoted_msg = await message_repo.find_by_id(last_message.quoted_message_id)
        if quoted_msg:
            if quoted_msg.sender and quoted_msg.sender.id == user_gork.id:
                quoted_sender_name = "Você"
            elif quoted_msg.sender and quoted_msg.sender.name:
                quoted_sender_name = quoted_msg.sender.name
            else:
                quoted_sender_name = "Usuário Desconhecido"
            q_content = replace_mentions(quoted_msg.content, users_map) if quoted_msg.content else "[Mídia]"
            quoted_str_last = f"Mensagem quotada: [{quoted_sender_name}] -> {q_content}\n"

    last_content = replace_mentions(last_message.content, users_map) if last_message and last_message.content else ""
    if not last_content and last_message and last_message.media_id:
        last_content = "[Mídia / Imagem / Áudio]"

    sender_display_name = user_sender.name if user_sender and user_sender.name else "Usuário"
    last_msg_id_str = f"[{last_message.id}] " if last_message else ""
    current_message = (
        f"{quoted_str_last}"
        f"{last_msg_id_str}{sender_display_name} - [{datetime.now().strftime('%H:%M')}]: {last_content}"
    )

    agent = await agent_repo.find_by_name(agent_name)
    if not agent:
        await logger.error("Agent", "Conversation", f"Agent {agent_name} not found.")
        return ""

    model = await model_conversation_repo.resolve_agent_model(
        agent,
        user_id=user_id,
        group_id=group_id,
    )
    if not model:
        await logger.error("Agent", "Conversation", f"Model not found for agent {agent.name}.")
        return ""

    await logger.info(
        "Agent",
        "Conversation",
        f"Messages: {formatted_messages}. Current message: {current_message},  group_id={group_id}"
    )

    now = datetime.now(ZoneInfo("America/Sao_Paulo"))

    conversation_history = "\n".join(formatted_messages)
    
    available_media_str = "Use the search_media tool to find media by name, description or spoken words."

    system_prompt = agent.prompt.replace("$$CONVERSATION_HISTORY$$", conversation_history)
    system_prompt = system_prompt.replace("$$AVAILABLE_MEDIA$$", available_media_str)
    system_prompt = system_prompt.replace("$$ADDITIONAL_CONTEXT$$", additional_context)
    system_prompt = system_prompt.replace("$$CURRENT_DATE$$", now.strftime("%B %d, %Y"))

    context_quote = ""
    quoted_sender_name = ""
    if not last_message.quoted_message_id and context:
        context_quote = _format_context_quote(context, users_map if group_id else None)
        quoted_sender_id = context.get("quoted_sender")
        if quoted_sender_id:
            quoted_sender_name = users_map.get(str(quoted_sender_id), "")

    if prompt_disabled(agent):
        system_prompt = ""
        request_messages = [{
            "role": "user",
            "content": _format_direct_message_content(
                last_message, messages_rel, media_by_id, context_quote=context_quote,
            ),
        }]
    elif group_id is not None:
        request_messages = _build_group_request_messages(
            system_prompt, last_message, history_messages, reply_chain,
            messages_rel, media_by_id, users_map, user_gork.id,
            addressed_to_gork=addressed_to_gork,
            context_quote=context_quote,
            quoted_sender_name=quoted_sender_name,
        )
    else:
        request_messages = [{"role": "system", "content": system_prompt}]
        for msg in history_messages:
            content = _format_direct_message_content(msg, messages_rel, media_by_id)
            if not content:
                continue
            request_messages.append({
                "role": "assistant" if msg.user_id == user_gork.id else "user",
                "content": content,
            })
        latest_content = _format_direct_message_content(
            last_message, messages_rel, media_by_id, context_quote=context_quote,
        )
        request_messages.append({"role": "user", "content": latest_content})

    payload_term_formatter = {
        "model": model.openrouter_id,
        "messages": request_messages,
    }

    if agent.response_format:
        payload_term_formatter["response_format"] = json.loads(agent.response_format)

    await logger.info(
        "Agent",
        "Conversation",
        f"Calling completions API with model {model.openrouter_id}. Prompt chars: {len(system_prompt)}. User msg: '{current_message}'"
    )

    from services.mcp_runtime import complete_with_mcp, media_selection_failure, validate_media_actions

    async def record_response(req):
        message = req["choices"][0]["message"]
        response_content = message.get("content") or json.dumps(message.get("tool_calls", []), ensure_ascii=False)
        await _record_conversation_interaction(
            InteractionRepository(Interaction, db),
            model_id=model.id, user_id=user_id, group_id=group_id, agent_id=agent.id,
            user_prompt=current_message, response=response_content,
            input_tokens=req["usage"]["prompt_tokens"], output_tokens=req["usage"]["completion_tokens"],
            system_behavior=system_prompt, actual_cost=req["usage"].get("cost"),
        )

    attached_message_ids = {last_message.quoted_message_id} - {None}
    if last_message.media_id:
        attached_message_ids.add(last_message.id)
    if prompt_disabled(agent):
        req = await completions(payload_term_formatter)
        await record_response(req)
        req = await validate_media_actions(req, (), attached_message_ids) or media_selection_failure(req)
    else:
        req = await complete_with_mcp(
            payload_term_formatter, db, user_id=user_id, group_id=group_id,
            message_id=last_message_id, completion=completions, record_response=record_response,
            attached_message_ids=attached_message_ids,
        )
    return req["choices"][0]["message"]["content"]
