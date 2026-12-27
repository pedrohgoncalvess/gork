from datetime import datetime, timezone
import hashlib
import secrets
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import func, select

from api.admin import connection, store
from api.admin import synchronization
from api.admin.dependencies import get_db
from api.admin.schemas import SyncInput, TestSettings
from services.setup import settings, save_test_settings
from services.model_capabilities import agent_output
from services.openrouter_catalog import get_available_openrouter_ids, search_openrouter_models
from api.admin.auth import COOKIE_NAME, SESSION_SECONDS, create_session, csrf_token, password, require_admin
from api.admin.schemas import (AgentInput, BlacklistInput, CommandInput, GroupInput, GroupSettings,
                               Login, OverrideInput, PairingCode, UserInput, UserSettings, WhitelistInput)
from database.models.base import BlackList, Group, User, WhiteList
from database.models.manager import Agent, DisabledCommand, Model, ModelConversation
from database.operations.base import GroupRepository, UserRepository
from external.waha.base import request as waha_request, segment, waha_session
from agents.init import init_agents


STATIC_DIR = Path(__file__).parent / "static"
router = APIRouter(prefix="/admin", tags=["Administration"])
api = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])


def _asset_version() -> str:
    digest = hashlib.sha256()
    for name in ("tokens.css", "app.css", "basic.css", "app.js"):
        asset = STATIC_DIR / name
        if asset.is_file():
            digest.update(asset.read_bytes())
    return digest.hexdigest()[:12]


@router.get("", include_in_schema=False)
@router.get("/", include_in_schema=False)
async def panel():
    version = _asset_version()
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    for name in ("tokens.css", "app.css", "basic.css", "app.js"):
        html = html.replace(f'/admin/assets/{name}"', f'/admin/assets/{name}?v={version}"')
    return HTMLResponse(html, headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    })


@router.post("/api/login")
async def login(data: Login, request: Request):
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Origem inválida.")
    if not secrets.compare_digest(data.password.encode(), password().encode()):
        raise HTTPException(401, "Senha incorreta.")
    session = create_session()
    response = JSONResponse({"csrf_token": csrf_token(session)}, headers={"Cache-Control": "no-store"})
    response.set_cookie(COOKIE_NAME, session, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.url.scheme == "https", samesite="strict", path="/admin")
    return response


@api.get("/session")
async def session(session: str = Depends(require_admin)):
    return JSONResponse({"csrf_token": csrf_token(session)}, headers={"Cache-Control": "no-store"})


@api.post("/logout")
async def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE_NAME, path="/admin")
    return response


@api.get("/connection")
async def status():
    return JSONResponse(await connection.connection_status(), headers={"Cache-Control": "no-store"})


@api.post("/connection/start")
async def start():
    return await connection.start_connection()


@api.get("/connection/qr")
async def qr():
    return Response(await connection.qr_image(), media_type="image/png", headers={"Cache-Control": "no-store"})


@api.post("/connection/code")
async def code(data: PairingCode):
    return JSONResponse(await connection.pairing_code(data.phone_number), headers={"Cache-Control": "no-store"})


@api.get("/overview")
async def overview(db=Depends(get_db)):
    counts = {}
    for key, model, filters in (
        ("users", User, []), ("groups", Group, []), ("agents", Agent, []),
        ("allowed", WhiteList, [WhiteList.deleted_at.is_(None)]),
        ("blocked", BlackList, [BlackList.deleted_at.is_(None)]),
    ):
        counts[key] = await db.scalar(select(func.count()).select_from(model).where(*filters))
    return counts


@api.get("/settings")
async def runtime_settings(db=Depends(get_db)):
    return await settings(db)


@api.put("/settings/test")
async def test_settings(data: TestSettings, db=Depends(get_db)):
    return await save_test_settings(data.test_mode, data.test_number, db)


@api.get("/sync")
async def sync_status():
    return {"job": await synchronization.latest()}


@api.post("/sync", status_code=202)
async def start_sync(data: SyncInput):
    return {"job": await synchronization.start(data)}


@api.get("/directory/{kind}")
async def directory(kind: Literal["user", "group"], q: str = Query("", max_length=100),
                    offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), db=Depends(get_db)):
    return await store.directory(db, kind, q, offset, limit)


@api.post("/users", status_code=201)
async def create_user(data: UserInput, db=Depends(get_db)):
    phone = data.phone_number.removeprefix("+") if data.phone_number else None
    lid = data.lid.removesuffix("@lid") if data.lid else phone
    item = await UserRepository(db).find_or_create(lid=lid, phone_number=phone, name=data.name)
    return {"id": item.id}


@api.post("/groups", status_code=201)
async def create_group(data: GroupInput, db=Depends(get_db)):
    item = await GroupRepository(db).find_or_create(group_jid=data.group_jid.removesuffix("@g.us"), name=data.name)
    return {"id": item.id}


@api.post("/groups/sync")
async def sync_groups(db=Depends(get_db)):
    async with connection.provider_errors():
        payload = await waha_request("GET", f"/api/{segment(waha_session)}/groups")
    entries = payload if isinstance(payload, list) else [dict(value, id=value.get("id") or key)
        for key, value in payload.items() if isinstance(value, dict)]
    imported = 0
    for entry in entries:
        identifier = entry.get("id") or entry.get("JID")
        if not isinstance(identifier, str) or not identifier.endswith("@g.us"):
            continue
        name = entry.get("subject") or entry.get("Name") or entry.get("name") or (entry.get("GroupName") or {}).get("Name")
        await GroupRepository(db).find_or_create(group_jid=identifier.removesuffix("@g.us"), name=name)
        imported += 1
    return {"imported": imported}


@api.put("/whitelist/{kind}/{identifier}")
async def whitelist(kind: Literal["user", "group"], identifier: int, data: WhitelistInput, db=Depends(get_db)):
    return await store.set_whitelist(db, kind, identifier, data.allowed, data.is_admin)


@api.patch("/groups/{identifier}")
async def group_settings(identifier: int, data: GroupSettings, db=Depends(get_db)):
    item = await store.get_entity(db, Group, identifier, lock=True)
    item.auto_message = data.auto_message
    if data.reply_to_media_quote is not None:
        item.reply_to_media_quote = data.reply_to_media_quote
    await db.commit()
    return {
        "auto_message": item.auto_message,
        "reply_to_media_quote": item.reply_to_media_quote,
    }


@api.patch("/users/{identifier}")
async def user_settings(identifier: int, data: UserSettings, db=Depends(get_db)):
    item = await store.get_entity(db, User, identifier, lock=True)
    item.reply_to_media_quote = data.reply_to_media_quote
    await db.commit()
    return {"reply_to_media_quote": item.reply_to_media_quote}


@api.get("/blacklist")
async def blacklist(db=Depends(get_db)):
    result = await db.execute(select(BlackList.id, BlackList.user_id, BlackList.features,
                                    User.name, User.phone_number, User.src_id).join(User, User.id == BlackList.user_id)
                              .where(BlackList.deleted_at.is_(None)).order_by(BlackList.id.desc()))
    return [dict(row) for row in result.mappings()]


@api.put("/blacklist")
async def save_blacklist(data: BlacklistInput, db=Depends(get_db)):
    return await store.save_blacklist(db, data)


@api.delete("/blacklist/{user_id}")
async def remove_blacklist(user_id: int, db=Depends(get_db)):
    await store.get_entity(db, User, user_id, lock=True)
    rows = (await db.execute(select(BlackList).where(BlackList.user_id == user_id, BlackList.deleted_at.is_(None)))).scalars().all()
    for row in rows:
        row.deleted_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


@api.get("/agents")
async def agents(db=Depends(get_db)):
    result = await db.execute(select(Agent.id, Agent.name, Agent.prompt, Agent.model_id,
                                    Agent.model_managed, Agent.prompt_managed, Agent.disable_system_prompt, Model.name.label("model_name"),
                                    Model.openrouter_id).join(Model, Model.id == Agent.model_id).order_by(Agent.name))
    available_ids = await get_available_openrouter_ids()
    return [
        dict(
            row,
            output_modality=agent_output(row["name"]),
            model_available=None if available_ids is None else (row["openrouter_id"].strip() in available_ids),
        )
        for row in result.mappings()
    ]


@api.patch("/agents/{identifier}")
async def save_agent(identifier: int, data: AgentInput, db=Depends(get_db)):
    return await store.save_agent(db, identifier, data)


@api.post("/agents/{identifier}/reset")
async def reset_agent(identifier: int, db=Depends(get_db)):
    agent = await store.get_entity(db, Agent, identifier, lock=True)
    agent.model_managed, agent.prompt_managed = False, False
    agent.disable_system_prompt = False
    await db.commit()
    await init_agents()
    return {"ok": True}


@api.get("/models")
async def models(
    q: str = Query("", max_length=200),
    output_modality: Literal["text", "image", "audio", "video"] | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    refresh: bool = Query(False),
):
    try:
        return await search_openrouter_models(
            q=q,
            output_modality=output_modality,
            limit=limit,
            force_refresh=refresh,
        )
    except Exception:
        raise HTTPException(502, "Não foi possível consultar os modelos no OpenRouter.") from None


@api.get("/overrides")
async def overrides(db=Depends(get_db)):
    result = await db.execute(select(ModelConversation.id, ModelConversation.agent_id,
        ModelConversation.model_id, ModelConversation.user_id, ModelConversation.group_id,
        Agent.name.label("agent_name"), Model.name.label("model_name"), Model.openrouter_id,
        User.name.label("user_name"), Group.name.label("group_name"))
        .join(Agent, Agent.id == ModelConversation.agent_id).join(Model, Model.id == ModelConversation.model_id)
        .outerjoin(User, User.id == ModelConversation.user_id).outerjoin(Group, Group.id == ModelConversation.group_id)
        .order_by(ModelConversation.id.desc()))
    available_ids = await get_available_openrouter_ids()
    return [
        dict(
            row,
            model_available=None if available_ids is None else (row["openrouter_id"].strip() in available_ids),
        )
        for row in result.mappings()
    ]


@api.post("/overrides")
async def save_override(data: OverrideInput, db=Depends(get_db)):
    return await store.save_override(db, data)


@api.delete("/overrides/{identifier}")
async def remove_override(identifier: int, db=Depends(get_db)):
    await store.remove_override(db, identifier)
    return {"ok": True}


@api.get("/commands")
async def commands(db=Depends(get_db)):
    result = await db.execute(select(DisabledCommand.id, DisabledCommand.command, DisabledCommand.user_id,
        DisabledCommand.group_id, DisabledCommand.message, DisabledCommand.disabled_until,
        User.name.label("user_name"), Group.name.label("group_name"))
        .outerjoin(User, User.id == DisabledCommand.user_id).outerjoin(Group, Group.id == DisabledCommand.group_id)
        .where(DisabledCommand.deleted_at.is_(None)).order_by(DisabledCommand.id.desc()))
    return {"catalog": store.commands_catalog(), "rules": [dict(row) for row in result.mappings()]}


@api.post("/commands", status_code=201)
async def create_command(data: CommandInput, db=Depends(get_db)):
    return await store.save_command(db, data)


@api.put("/commands/{identifier}")
async def update_command(identifier: int, data: CommandInput, db=Depends(get_db)):
    return await store.save_command(db, data, identifier)


@api.delete("/commands/{identifier}")
async def remove_command(identifier: int, db=Depends(get_db)):
    row = await store.get_entity(db, DisabledCommand, identifier, lock=True)
    row.deleted_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


from api.admin.bans import router as bans_router
from api.admin.usage import router as usage_router

api.include_router(bans_router)
api.include_router(usage_router)
router.include_router(api)
