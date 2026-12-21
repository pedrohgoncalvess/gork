"""Credit consumption analytics aggregated by time, model, and group."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import case, desc, func, select

from api.admin.dependencies import get_db
from database.models.base import Group, User
from database.models.manager import Agent, Interaction, Model, ModelPrice
from external.openrouter import get_credits
from log import logger

router = APIRouter()

USAGE_TIMEZONE = "America/Sao_Paulo"
USAGE_TZ = ZoneInfo(USAGE_TIMEZONE)


def _cost_expression():
    return case(
        (Interaction.actual_cost.is_not(None), Interaction.actual_cost),
        else_=(
            Interaction.input_tokens * func.coalesce(ModelPrice.prompt_price, 0)
            + func.coalesce(Interaction.output_tokens, 0) * func.coalesce(ModelPrice.completion_price, 0)
            + func.coalesce(ModelPrice.request_price, 0)
        ),
    )


def _tokens_expression():
    return Interaction.input_tokens + func.coalesce(Interaction.output_tokens, 0)


def _normalize_day(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


async def _fetch_openrouter_credits() -> dict | None:
    try:
        data = await get_credits()
    except Exception as error:
        await logger.warn("Usage", "OpenRouterCreditsFailed", str(error))
        return None
    if not isinstance(data, dict):
        return None
    total_credits = data.get("total_credits")
    total_usage = data.get("total_usage")
    if total_credits is None and total_usage is None:
        return None
    credits_val = float(total_credits or 0)
    usage_val = float(total_usage or 0)
    return {
        "total_credits": round(credits_val, 6),
        "total_usage": round(usage_val, 6),
        "remaining": round(max(0.0, credits_val - usage_val), 6),
    }


@router.get("/usage")
async def credit_usage(
    days: int = Query(30, ge=1, le=365),
    group_id: int | None = Query(None, gt=0),
    user_id: int | None = Query(None, gt=0),
    agent_id: int | None = Query(None, gt=0),
    db=Depends(get_db),
):
    today = datetime.now(USAGE_TZ).date()
    start_day = today - timedelta(days=days - 1)
    start_dt = datetime.combine(start_day, time.min, tzinfo=USAGE_TZ)
    end_dt = datetime.combine(today + timedelta(days=1), time.min, tzinfo=USAGE_TZ)

    cost_expr = _cost_expression()
    tokens_expr = _tokens_expression()
    window_filters = [
        Interaction.inserted_at >= start_dt,
        Interaction.inserted_at < end_dt,
    ]

    scoped_filters = list(window_filters)
    if group_id is not None:
        scoped_filters.append(Interaction.group_id == group_id)
    if user_id is not None:
        scoped_filters.append(Interaction.user_id == user_id)
    if agent_id is not None:
        scoped_filters.append(Interaction.agent_id == agent_id)

    day_bucket = func.date(func.timezone(USAGE_TIMEZONE, Interaction.inserted_at))
    daily_stmt = (
        select(
            day_bucket.label("day"),
            func.coalesce(func.sum(cost_expr), 0).label("cost"),
            func.count(Interaction.id).label("interactions"),
            func.coalesce(func.sum(tokens_expr), 0).label("tokens"),
        )
        .join(ModelPrice, Interaction.model_price_id == ModelPrice.id)
        .where(*scoped_filters)
        .group_by(day_bucket)
        .order_by(day_bucket)
    )
    daily_rows = (await db.execute(daily_stmt)).all()
    daily_map = {
        _normalize_day(row.day): {
            "cost": float(row.cost or 0),
            "interactions": int(row.interactions or 0),
            "tokens": int(row.tokens or 0),
        }
        for row in daily_rows
    }

    daily = []
    total_cost = 0.0
    total_interactions = 0
    total_tokens = 0
    for offset in range(days):
        current_day = start_day + timedelta(days=offset)
        bucket = daily_map.get(current_day, {"cost": 0.0, "interactions": 0, "tokens": 0})
        cost = round(bucket["cost"], 6)
        total_cost += bucket["cost"]
        total_interactions += bucket["interactions"]
        total_tokens += bucket["tokens"]
        daily.append(
            {
                "date": current_day.isoformat(),
                "cost": cost,
                "interactions": bucket["interactions"],
                "tokens": bucket["tokens"],
            }
        )

    model_stmt = (
        select(
            Model.id.label("model_id"),
            Model.name.label("model_name"),
            Model.openrouter_id.label("openrouter_id"),
            func.coalesce(func.sum(cost_expr), 0).label("cost"),
            func.count(Interaction.id).label("interactions"),
            func.coalesce(func.sum(tokens_expr), 0).label("tokens"),
        )
        .join(ModelPrice, Interaction.model_price_id == ModelPrice.id)
        .join(Model, ModelPrice.model_id == Model.id)
        .where(*scoped_filters)
        .group_by(Model.id, Model.name, Model.openrouter_id)
        .order_by(desc("cost"), Model.name)
    )
    model_rows = (await db.execute(model_stmt)).all()
    models_total = sum(float(row.cost or 0) for row in model_rows)
    by_model = []
    for row in model_rows:
        cost_val = float(row.cost or 0)
        share = round((cost_val / models_total) * 100, 2) if models_total > 0 else 0.0
        by_model.append(
            {
                "model_id": row.model_id,
                "model_name": row.model_name or row.openrouter_id,
                "openrouter_id": row.openrouter_id,
                "cost": round(cost_val, 6),
                "interactions": int(row.interactions or 0),
                "tokens": int(row.tokens or 0),
                "share": share,
            }
        )

    group_filters = list(window_filters)
    if user_id is not None:
        group_filters.append(Interaction.user_id == user_id)
    if agent_id is not None:
        group_filters.append(Interaction.agent_id == agent_id)

    group_stmt = (
        select(
            Interaction.group_id.label("group_id"),
            func.coalesce(func.sum(cost_expr), 0).label("cost"),
            func.count(Interaction.id).label("interactions"),
            func.coalesce(func.sum(tokens_expr), 0).label("tokens"),
        )
        .join(ModelPrice, Interaction.model_price_id == ModelPrice.id)
        .where(*group_filters)
        .group_by(Interaction.group_id)
        .order_by(desc("cost"), Interaction.group_id)
    )
    group_rows = (await db.execute(group_stmt)).all()

    group_ids = [row.group_id for row in group_rows if row.group_id is not None]
    if group_id is not None and group_id not in group_ids:
        group_ids.append(group_id)
    group_names: dict[int, str] = {}
    if group_ids:
        names_result = await db.execute(
            select(Group.id, Group.name, Group.src_id).where(Group.id.in_(group_ids))
        )
        for gid, name, src_id in names_result.all():
            group_names[gid] = name or src_id or f"Grupo #{gid}"

    all_groups_total = sum(float(row.cost or 0) for row in group_rows)
    by_group = []
    active_groups = 0
    for row in group_rows:
        cost_val = float(row.cost or 0)
        is_dm = row.group_id is None
        if not is_dm:
            active_groups += 1
        share = round((cost_val / all_groups_total) * 100, 2) if all_groups_total > 0 else 0.0
        by_group.append(
            {
                "group_id": row.group_id,
                "group_name": "Conversas privadas (DM)" if is_dm else group_names.get(row.group_id, f"Grupo #{row.group_id}"),
                "is_dm": is_dm,
                "cost": round(cost_val, 6),
                "interactions": int(row.interactions or 0),
                "tokens": int(row.tokens or 0),
                "share": share,
            }
        )

    user_ids_stmt = (
        select(Interaction.user_id)
        .where(*window_filters)
        .group_by(Interaction.user_id)
    )
    active_user_ids = [uid for (uid,) in (await db.execute(user_ids_stmt)).all() if uid is not None]
    if user_id is not None and user_id not in active_user_ids:
        active_user_ids.append(user_id)
    filter_users = []
    if active_user_ids:
        users_result = await db.execute(
            select(User.id, User.name, User.phone_number, User.src_id).where(User.id.in_(active_user_ids))
        )
        for uid, name, phone, src_id in users_result.all():
            filter_users.append({"id": uid, "name": name or phone or src_id or f"Usuário #{uid}"})
        filter_users.sort(key=lambda item: (item["name"].casefold(), item["id"]))

    agents_result = await db.execute(select(Agent.id, Agent.name).order_by(Agent.name))
    filter_agents = [{"id": aid, "name": name} for aid, name in agents_result.all()]

    filter_groups = [
        {"id": gid, "name": group_names.get(gid, f"Grupo #{gid}")}
        for gid in sorted(set(group_ids), key=lambda gid: (group_names.get(gid, "").casefold(), gid))
    ]

    openrouter_credits = await _fetch_openrouter_credits()

    payload = {
        "days": days,
        "start_date": start_day.isoformat(),
        "end_date": today.isoformat(),
        "group_id": group_id,
        "user_id": user_id,
        "agent_id": agent_id,
        "currency": "USD",
        "openrouter": openrouter_credits,
        "summary": {
            "total_cost": round(total_cost, 6),
            "average_daily_cost": round(total_cost / days, 6) if days else 0.0,
            "total_interactions": total_interactions,
            "total_tokens": total_tokens,
            "active_groups": active_groups,
            "active_models": len(by_model),
        },
        "daily": daily,
        "by_model": by_model,
        "by_group": by_group,
        "filters": {
            "groups": filter_groups,
            "users": filter_users,
            "agents": filter_agents,
        },
    }
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})
