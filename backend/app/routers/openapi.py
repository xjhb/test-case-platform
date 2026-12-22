"""开放平台:API 令牌(供 CI/脚本以令牌调用只读与回写接口)与出向 Webhook 订阅。

两套入口:
- /api/open/v1/*   令牌鉴权(Authorization: Bearer <token> 或 X-API-Key 头),按 read/write 权限校验
- /api/open/*      管理员会话鉴权,管理令牌、Webhook 订阅与投递记录

令牌明文只在创建时返回一次,库里只存 SHA-256 摘要;Webhook 签名密钥同样只在创建/轮换时返回一次,
列表与详情只回显脱敏值。出向投递逻辑见 app/webhooks.py。
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import webhooks
from ..apitest import ApiTestError, guard_url
from ..database import get_db
from ..deps import require_admin
from ..logger import log_op
from ..models import (
    ApiToken,
    Defect,
    Project,
    TestCase,
    TestEnvironment,
    TestPlan,
    TestRun,
    User,
    WebhookDelivery,
    WebhookSubscription,
)
from .automation import apply_results
from .runs import resolve_env

router = APIRouter(prefix="/api/open/v1", tags=["开放接口"])
admin_router = APIRouter(prefix="/api/open", tags=["开放平台管理"], dependencies=[Depends(require_admin)])

SCOPES: dict[str, str] = {"read": "读取项目、用例、批次、缺陷与执行记录", "write": "回写执行结果"}
TOKEN_HEAD = "tcpat_"
SECRET_HEAD = "whsec_"
STAGES = ("SIT", "UAT", "PRE")
SECRET_MASK = "***"
AUTH_HEADERS = {"WWW-Authenticate": "Bearer"}


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ===================== 令牌鉴权 =====================
class Principal:
    def __init__(self, token: ApiToken):
        self.token = token
        self.name = token.name
        self.project_id = token.project_id
        self.created_by = token.created_by
        try:
            scopes = json.loads(token.scopes or "[]")
        except Exception:
            scopes = []
        self.scopes = set(scopes) if isinstance(scopes, list) else set()


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    """从 Authorization: Bearer 或 X-API-Key 头解析令牌并校验有效性"""
    raw = ""
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        raw = auth[7:].strip()
    if not raw:
        raw = (request.headers.get("x-api-key") or "").strip()
    if not raw:
        raise HTTPException(401, "缺少访问令牌: 请使用 Authorization: Bearer <token> 或 X-API-Key 请求头", headers=AUTH_HEADERS)
    tok = db.execute(select(ApiToken).where(ApiToken.token_hash == _hash_token(raw))).scalar_one_or_none()
    if not tok:
        raise HTTPException(401, "访问令牌无效", headers=AUTH_HEADERS)
    if tok.revoked_at:
        raise HTTPException(401, "访问令牌已吊销")
    if tok.expires_at and tok.expires_at < datetime.now():
        raise HTTPException(401, "访问令牌已过期")
    if tok.project_id is not None and db.get(Project, tok.project_id) is None:
        raise HTTPException(401, "访问令牌所属项目已不存在")
    tok.last_used_at = datetime.now()
    db.commit()
    return Principal(tok)


def _need(p: Principal, scope: str) -> None:
    if scope not in p.scopes:
        raise HTTPException(403, f"访问令牌缺少权限「{scope}」({SCOPES.get(scope, scope)})")


def _project_ok(db: Session, p: Principal, project_id: int) -> Project:
    proj = db.get(Project, project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    if p.project_id is not None and p.project_id != project_id:
        raise HTTPException(403, f"访问令牌仅限项目#{p.project_id},不能访问项目#{project_id}")
    return proj


# ===================== 开放接口(令牌) =====================
@router.get("/me")
def open_me(p: Principal = Depends(get_principal)):
    """当前令牌自身信息,接入时先用它确认令牌可用与权限范围"""
    tok = p.token
    return {
        "name": tok.name,
        "token_prefix": tok.token_prefix,
        "project_id": tok.project_id,
        "scopes": sorted(p.scopes),
        "expires_at": _iso(tok.expires_at),
        "created_at": _iso(tok.created_at),
        "last_used_at": _iso(tok.last_used_at),
    }


@router.get("/projects")
def open_projects(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _need(p, "read")
    st = select(Project).order_by(Project.id)
    if p.project_id is not None:
        st = st.where(Project.id == p.project_id)
    rows = list(db.execute(st).scalars())
    return [
        {"id": x.id, "name": x.name, "project_no": x.project_no, "description": x.description,
         "is_started": x.is_started, "starred": x.starred, "created_at": _iso(x.created_at)}
        for x in rows
    ]


@router.get("/projects/{project_id}/testcases")
def open_testcases(
    project_id: int,
    keyword: str | None = None,
    module: str | None = None,
    status: str | None = None,
    review_status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    _need(p, "read")
    _project_ok(db, p, project_id)
    conds = [TestCase.project_id == project_id]
    if keyword and keyword.strip():
        conds.append(TestCase.title.like(f"%{keyword.strip()}%"))
    if module:
        conds.append(TestCase.module == module)
    if status:
        conds.append(TestCase.status == status)
    if review_status:
        conds.append(TestCase.review_status == review_status)
    total = db.execute(select(func.count(TestCase.id)).where(*conds)).scalar() or 0
    rows = list(
        db.execute(
            select(TestCase).where(*conds).order_by(TestCase.id.desc())
            .offset((page - 1) * page_size).limit(page_size)
        ).scalars()
    )
    return {
        "total": int(total), "page": page, "page_size": page_size,
        "items": [
            {"id": c.id, "title": c.title, "module": c.module, "priority": c.priority,
             "status": c.status, "review_status": c.review_status,
             "precondition": c.precondition, "steps": c.steps, "expected": c.expected,
             "updated_at": _iso(c.updated_at)}
            for c in rows
        ],
    }


@router.get("/projects/{project_id}/plans")
def open_plans(project_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _need(p, "read")
    _project_ok(db, p, project_id)
    rows = list(
        db.execute(select(TestPlan).where(TestPlan.project_id == project_id).order_by(TestPlan.id.desc())).scalars()
    )
    return [
        {"id": x.id, "version": x.version, "status": x.status, "current_stage": x.current_stage,
         "sit_start": _iso(x.sit_start), "sit_end": _iso(x.sit_end),
         "uat_start": _iso(x.uat_start), "uat_end": _iso(x.uat_end),
         "pre_start": _iso(x.pre_start), "pre_end": _iso(x.pre_end),
         "created_at": _iso(x.created_at)}
        for x in rows
    ]


@router.get("/projects/{project_id}/defects")
def open_defects(
    project_id: int,
    status: str | None = None,
    severity: str | None = None,
    priority: str | None = None,
    keyword: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    _need(p, "read")
    _project_ok(db, p, project_id)
    conds = [Defect.project_id == project_id]
    if status:
        conds.append(Defect.status == status)
    if severity:
        conds.append(Defect.severity == severity)
    if priority:
        conds.append(Defect.priority == priority)
    if keyword and keyword.strip():
        conds.append(Defect.title.like(f"%{keyword.strip()}%"))
    rows = list(
        db.execute(select(Defect).where(*conds).order_by(Defect.id.desc()).limit(limit)).scalars()
    )
    return [
        {"id": d.id, "title": d.title, "severity": d.severity, "priority": d.priority,
         "status": d.status, "testcase_id": d.testcase_id, "plan_id": d.plan_id, "run_id": d.run_id,
         "assignee_id": d.assignee_id, "reporter_id": d.reporter_id,
         "created_at": _iso(d.created_at), "updated_at": _iso(d.updated_at),
         "resolved_at": _iso(d.resolved_at), "closed_at": _iso(d.closed_at)}
        for d in rows
    ]


@router.get("/projects/{project_id}/runs")
def open_runs(
    project_id: int,
    plan_id: int | None = None,
    stage: str | None = None,
    status: str | None = None,
    days: int = Query(0, ge=0, le=3650),
    limit: int = Query(100, ge=1, le=500),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    _need(p, "read")
    _project_ok(db, p, project_id)
    st = (
        select(TestRun, TestCase.title, TestEnvironment.name, User.display_name, User.username)
        .join(TestCase, TestRun.testcase_id == TestCase.id)
        .outerjoin(TestEnvironment, TestRun.env_id == TestEnvironment.id)
        .outerjoin(User, TestRun.executed_by == User.id)
        .where(TestCase.project_id == project_id)
    )
    if plan_id:
        st = st.where(TestRun.plan_id == plan_id)
    if stage:
        st = st.where(TestRun.stage == stage)
    if status:
        st = st.where(TestRun.status == status)
    if days:
        st = st.where(TestRun.executed_at >= datetime.now() - timedelta(days=days))
    rows = db.execute(st.order_by(TestRun.id.desc()).limit(limit)).all()
    return [
        {"id": r.id, "testcase_id": r.testcase_id, "testcase_title": title,
         "plan_id": r.plan_id, "stage": r.stage, "status": r.status, "remark": r.remark,
         "env_id": r.env_id, "env_name": env_name or "",
         "duration_seconds": r.duration_seconds,
         "executed_by_id": r.executed_by, "executed_by_name": dname or uname or "",
         "executed_at": _iso(r.executed_at)}
        for r, title, env_name, dname, uname in rows
    ]


class OpenResultItem(BaseModel):
    testcase_id: int
    status: str = Field(description="通过/失败/阻塞")
    remark: str = ""
    screenshot: str = ""
    duration_seconds: int | None = None
    executed_at: str | None = None


class OpenRunReport(BaseModel):
    plan_id: int
    stage: str = ""  # 留空按计划当前阶段
    env_id: int | None = None
    framework: str = ""
    build_number: str = ""
    results: list[OpenResultItem] = Field(min_length=1, max_length=500)


@router.post("/projects/{project_id}/runs")
def open_report_runs(
    project_id: int,
    payload: OpenRunReport,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """回写执行结果:与 /api/automation/batch 同一套校验与落库逻辑,写 TestRun 并同步用例当前状态"""
    _need(p, "write")
    _project_ok(db, p, project_id)
    creator = db.get(User, p.created_by) if p.created_by else None
    if not creator or not creator.is_active:
        raise HTTPException(400, "令牌创建人已不存在或已停用,无法回写执行记录")

    plan = db.get(TestPlan, payload.plan_id)
    if not plan:
        raise HTTPException(404, "测试计划不存在")
    if plan.project_id != project_id:
        raise HTTPException(400, f"测试计划#{plan.id}不属于项目#{project_id}")
    if plan.status == "已完成":
        raise HTTPException(400, "测试计划已完成,无法继续回写执行结果")

    stage = (payload.stage or plan.current_stage or "").upper()
    if stage not in STAGES:
        raise HTTPException(400, f"阶段只能是 {'/'.join(STAGES)}")
    env = resolve_env(db, plan, payload.env_id)

    result, failed_items = apply_results(
        db, plan, payload.results,
        stage=stage, env=env,
        framework=payload.framework, build_number=payload.build_number,
        executed_by=creator.id,
    )
    db.commit()
    log_op(
        db, None, "开放接口提交", target=f"计划#{plan.id} {plan.version}",
        detail=f"令牌「{p.name}」: 成功{result.success}条,失败{result.failed}条"
               + (f" | {payload.framework}" if payload.framework else "")
               + (f" Build#{payload.build_number}" if payload.build_number else ""),
    )
    if failed_items:
        webhooks.dispatch_many(db, plan.project_id, "run.failed", failed_items)
    return {
        "plan_id": plan.id, "stage": stage,
        "total": result.total, "success": result.success, "failed": result.failed,
        "errors": result.errors,
    }


# ===================== 管理端:目录与序列化 =====================
def _user_names(db: Session, ids) -> dict[int, str]:
    clean = {i for i in ids if i}
    if not clean:
        return {}
    return {u.id: (u.display_name or u.username) for u in db.execute(select(User).where(User.id.in_(clean))).scalars()}


@admin_router.get("/catalog")
def open_catalog():
    """开放平台能力目录:权限项、可订阅事件、令牌与密钥前缀,前端不写死枚举"""
    return {
        "scopes": [{"scope": k, "label": v} for k, v in SCOPES.items()],
        "events": [{"event": k, "label": v} for k, v in webhooks.EVENTS.items()],
        "token_prefix": TOKEN_HEAD,
        "secret_prefix": SECRET_HEAD,
        "signature_header": "X-TC-Signature",
        "signature_rule": "sha256=hex(HMAC_SHA256(secret, X-TC-Timestamp + '.' + 请求体原文))",
        "headers": ["X-TC-Event", "X-TC-Delivery", "X-TC-Timestamp", "X-TC-Signature"],
        "auth_headers": ["Authorization: Bearer <token>", "X-API-Key: <token>"],
        "events_note": "ping 为订阅测试事件,不可订阅",
    }


# ---------- 令牌 ----------
def _token_status(t: ApiToken) -> str:
    if t.revoked_at:
        return "已吊销"
    if t.expires_at and t.expires_at < datetime.now():
        return "已过期"
    return "有效"


def _token_out(t: ApiToken, project_name: str = "", creator_name: str = "") -> dict:
    return {
        "id": t.id, "name": t.name,
        "project_id": t.project_id, "project_name": project_name or ("全部项目" if t.project_id is None else ""),
        "token_prefix": t.token_prefix,
        "scopes": json.loads(t.scopes or "[]"),
        "status": _token_status(t),
        "created_by": t.created_by, "created_by_name": creator_name,
        "created_at": _iso(t.created_at), "expires_at": _iso(t.expires_at),
        "last_used_at": _iso(t.last_used_at), "revoked_at": _iso(t.revoked_at),
    }


class TokenCreate(BaseModel):
    name: str
    project_id: int | None = None
    scopes: list[str] = Field(default_factory=lambda: ["read"])
    expires_in_days: int | None = None


@admin_router.get("/tokens")
def list_tokens(db: Session = Depends(get_db)):
    rows = list(db.execute(select(ApiToken).order_by(ApiToken.id.desc())).scalars())
    pids = {t.project_id for t in rows if t.project_id}
    pnames = {p.id: p.name for p in db.execute(select(Project).where(Project.id.in_(pids))).scalars()} if pids else {}
    unames = _user_names(db, [t.created_by for t in rows])
    return [_token_out(t, pnames.get(t.project_id, ""), unames.get(t.created_by, "")) for t in rows]


@admin_router.post("/tokens")
def create_token(payload: TokenCreate, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(400, "令牌名称不能为空")
    if len(name) > 100:
        raise HTTPException(400, "令牌名称不能超过 100 字")
    scopes: list[str] = []
    for s in payload.scopes or []:
        s = (s or "").strip()
        if s and s not in scopes:
            scopes.append(s)
    if not scopes:
        raise HTTPException(400, f"至少选择一项权限: {'/'.join(SCOPES)}")
    bad = [s for s in scopes if s not in SCOPES]
    if bad:
        raise HTTPException(400, f"未知权限: {', '.join(bad)}; 可选: {', '.join(SCOPES)}")
    if payload.project_id is not None and not db.get(Project, payload.project_id):
        raise HTTPException(400, "所选项目不存在")
    expires_at = None
    if payload.expires_in_days is not None:
        if payload.expires_in_days < 1 or payload.expires_in_days > 3650:
            raise HTTPException(400, "有效期需在 1-3650 天之间")
        expires_at = datetime.now() + timedelta(days=payload.expires_in_days)

    raw = TOKEN_HEAD + secrets.token_urlsafe(24)
    t = ApiToken(
        project_id=payload.project_id, name=name, token_prefix=raw[:12],
        token_hash=_hash_token(raw), scopes=json.dumps(scopes), created_by=current.id, expires_at=expires_at,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    log_op(db, current, "创建API令牌", target=f"令牌#{t.id} {name}",
           detail=f"权限:{','.join(scopes)} | 范围:{'项目#' + str(t.project_id) if t.project_id else '全部项目'}"
                  + (f" | 有效期至 {_iso(expires_at)}" if expires_at else ""))
    pname = db.get(Project, t.project_id).name if t.project_id else ""
    out = _token_out(t, pname, current.display_name or current.username)
    out["token"] = raw  # 明文只在这里返回一次
    return out


@admin_router.post("/tokens/{token_id}/revoke")
def revoke_token(token_id: int, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    t = db.get(ApiToken, token_id)
    if not t:
        raise HTTPException(404, "令牌不存在")
    if t.revoked_at:
        raise HTTPException(400, "令牌已吊销,无需重复操作")
    t.revoked_at = datetime.now()
    db.commit()
    db.refresh(t)
    log_op(db, current, "吊销API令牌", target=f"令牌#{t.id} {t.name}")
    pname = db.get(Project, t.project_id).name if t.project_id else ""
    return _token_out(t, pname, "")


@admin_router.delete("/tokens/{token_id}")
def delete_token(token_id: int, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    t = db.get(ApiToken, token_id)
    if not t:
        raise HTTPException(404, "令牌不存在")
    name = t.name
    db.delete(t)
    db.commit()
    log_op(db, current, "删除API令牌", target=f"令牌#{token_id} {name}")
    return {"ok": True, "message": "令牌已删除,持有该令牌的调用立即失效"}


# ---------- Webhook 订阅 ----------
def _check_url(url: str) -> str:
    url = (url or "").strip()
    if len(url) > 500:
        raise HTTPException(400, "Webhook 地址不能超过 500 字符")
    try:
        guard_url(url)
    except ApiTestError as e:
        raise HTTPException(400, f"Webhook 地址不合法: {e}")
    return url


def _clean_events(events: list[str]) -> list[str]:
    out: list[str] = []
    for e in events or []:
        e = (e or "").strip()
        if e and e not in out:
            out.append(e)
    if not out:
        raise HTTPException(400, "至少订阅一个事件")
    bad = [e for e in out if e not in webhooks.SUBSCRIBABLE]
    if bad:
        raise HTTPException(400, f"不支持的事件: {', '.join(bad)}; 可选: {', '.join(webhooks.SUBSCRIBABLE)}")
    return out


def _delivery_brief(d: WebhookDelivery, webhook_name: str = "") -> dict:
    return {
        "id": d.id, "webhook_id": d.webhook_id, "webhook_name": webhook_name,
        "project_id": d.project_id, "event": d.event, "event_id": d.event_id,
        "status": d.status, "attempts": d.attempts,
        "response_code": d.response_code, "response_body": d.response_body,
        "error": d.error, "duration_ms": d.duration_ms,
        "created_at": _iso(d.created_at), "delivered_at": _iso(d.delivered_at),
    }


def _webhook_out(db: Session, w: WebhookSubscription, project_name: str = "") -> dict:
    total = db.execute(select(func.count(WebhookDelivery.id)).where(WebhookDelivery.webhook_id == w.id)).scalar() or 0
    succ = db.execute(
        select(func.count(WebhookDelivery.id)).where(WebhookDelivery.webhook_id == w.id, WebhookDelivery.status == "success")
    ).scalar() or 0
    last = db.execute(
        select(WebhookDelivery).where(WebhookDelivery.webhook_id == w.id).order_by(WebhookDelivery.id.desc()).limit(1)
    ).scalar_one_or_none()
    return {
        "id": w.id, "name": w.name, "project_id": w.project_id, "project_name": project_name,
        "url": w.url, "events": json.loads(w.events or "[]"),
        "enabled": w.enabled,
        "secret_masked": SECRET_MASK if w.secret else "",
        "has_secret": bool(w.secret),
        "delivery_total": int(total), "delivery_success": int(succ),
        "delivery_failed": int(total) - int(succ),
        "last_status": last.status if last else "",
        "last_delivery_at": _iso(last.delivered_at or last.created_at) if last else None,
        "created_at": _iso(w.created_at), "updated_at": _iso(w.updated_at),
    }


def _project_names(db: Session, ids) -> dict[int, str]:
    clean = {i for i in ids if i}
    if not clean:
        return {}
    return {p.id: p.name for p in db.execute(select(Project).where(Project.id.in_(clean))).scalars()}


class WebhookCreate(BaseModel):
    name: str
    project_id: int
    url: str
    events: list[str] = Field(min_length=1)
    secret: str = ""
    enabled: bool = True


class WebhookUpdate(BaseModel):
    name: str | None = None
    url: str | None = None
    events: list[str] | None = None
    enabled: bool | None = None


@admin_router.get("/webhooks")
def list_webhooks(project_id: int | None = None, db: Session = Depends(get_db)):
    st = select(WebhookSubscription).order_by(WebhookSubscription.id.desc())
    if project_id:
        st = st.where(WebhookSubscription.project_id == project_id)
    rows = list(db.execute(st).scalars())
    pnames = _project_names(db, [w.project_id for w in rows])
    return [_webhook_out(db, w, pnames.get(w.project_id, "")) for w in rows]


@admin_router.post("/webhooks")
def create_webhook(payload: WebhookCreate, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(400, "订阅名称不能为空")
    if len(name) > 100:
        raise HTTPException(400, "订阅名称不能超过 100 字")
    proj = db.get(Project, payload.project_id)
    if not proj:
        raise HTTPException(400, "所选项目不存在")
    url = _check_url(payload.url)
    events = _clean_events(payload.events)
    secret = (payload.secret or "").strip()
    if secret:
        if len(secret) < 8 or len(secret) > 128:
            raise HTTPException(400, "签名密钥长度需在 8-128 字符之间")
    else:
        secret = SECRET_HEAD + secrets.token_urlsafe(24)

    w = WebhookSubscription(
        project_id=proj.id, name=name, url=url, events=json.dumps(events),
        secret=secret, enabled=payload.enabled, created_by=current.id,
    )
    db.add(w)
    db.commit()
    db.refresh(w)
    log_op(db, current, "创建Webhook", target=f"订阅#{w.id} {name}",
           detail=f"项目:{proj.name} | 地址:{url} | 事件:{','.join(events)}")
    out = _webhook_out(db, w, proj.name)
    out["secret"] = secret  # 明文只在这里返回一次
    return out


@admin_router.put("/webhooks/{webhook_id}")
def update_webhook(webhook_id: int, payload: WebhookUpdate, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    w = db.get(WebhookSubscription, webhook_id)
    if not w:
        raise HTTPException(404, "Webhook 订阅不存在")
    changes = []
    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise HTTPException(400, "订阅名称不能为空")
        if len(name) > 100:
            raise HTTPException(400, "订阅名称不能超过 100 字")
        w.name = name
        changes.append("名称")
    if payload.url is not None:
        w.url = _check_url(payload.url)
        changes.append("地址")
    if payload.events is not None:
        w.events = json.dumps(_clean_events(payload.events))
        changes.append("事件")
    if payload.enabled is not None:
        w.enabled = payload.enabled
        changes.append("启用" if payload.enabled else "停用")
    db.commit()
    db.refresh(w)
    log_op(db, current, "编辑Webhook", target=f"订阅#{w.id} {w.name}", detail="; ".join(changes) or "无变更")
    return _webhook_out(db, w, _project_names(db, [w.project_id]).get(w.project_id, ""))


@admin_router.delete("/webhooks/{webhook_id}")
def delete_webhook(webhook_id: int, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    w = db.get(WebhookSubscription, webhook_id)
    if not w:
        raise HTTPException(404, "Webhook 订阅不存在")
    name = w.name
    db.delete(w)
    db.commit()
    log_op(db, current, "删除Webhook", target=f"订阅#{webhook_id} {name}")
    return {"ok": True, "message": "订阅及其投递记录已删除"}


@admin_router.post("/webhooks/{webhook_id}/rotate-secret")
def rotate_webhook_secret(webhook_id: int, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    w = db.get(WebhookSubscription, webhook_id)
    if not w:
        raise HTTPException(404, "Webhook 订阅不存在")
    w.secret = SECRET_HEAD + secrets.token_urlsafe(24)
    db.commit()
    db.refresh(w)
    log_op(db, current, "轮换Webhook密钥", target=f"订阅#{w.id} {w.name}")
    return {"id": w.id, "secret": w.secret}  # 新密钥只返回一次


@admin_router.post("/webhooks/{webhook_id}/test")
def test_webhook(webhook_id: int, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    """发一条 ping 并同步返回投递结果,用于保存前验证地址可达"""
    w = db.get(WebhookSubscription, webhook_id)
    if not w:
        raise HTTPException(404, "Webhook 订阅不存在")
    out = webhooks.send_ping(db, w)
    log_op(db, current, "测试Webhook", target=f"订阅#{w.id} {w.name}",
           detail=f"结果:{out.get('status')} 响应码:{out.get('response_code')} {out.get('error') or ''}".strip())
    return out


@admin_router.get("/webhooks/deliveries")
def list_deliveries(
    webhook_id: int | None = None,
    project_id: int | None = None,
    event: str | None = None,
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    conds = []
    if webhook_id:
        conds.append(WebhookDelivery.webhook_id == webhook_id)
    if project_id:
        conds.append(WebhookDelivery.project_id == project_id)
    if event:
        conds.append(WebhookDelivery.event == event)
    if status:
        conds.append(WebhookDelivery.status == status)
    rows = list(db.execute(select(WebhookDelivery).where(*conds).order_by(WebhookDelivery.id.desc()).limit(limit)).scalars())
    names = {w.id: w.name for w in db.execute(
        select(WebhookSubscription).where(WebhookSubscription.id.in_({d.webhook_id for d in rows}))
    ).scalars()} if rows else {}
    out = []
    for d in rows:
        item = _delivery_brief(d, names.get(d.webhook_id, ""))
        item["payload"] = (d.payload or "")[:2000]
        out.append(item)
    return out


@admin_router.get("/webhooks/deliveries/{delivery_id}")
def get_delivery(delivery_id: int, db: Session = Depends(get_db)):
    d = db.get(WebhookDelivery, delivery_id)
    if not d:
        raise HTTPException(404, "投递记录不存在")
    w = db.get(WebhookSubscription, d.webhook_id)
    item = _delivery_brief(d, w.name if w else "")
    item["payload"] = d.payload or ""
    item["url"] = w.url if w else ""
    return item


@admin_router.post("/webhooks/deliveries/{delivery_id}/retry")
def retry_delivery(delivery_id: int, db: Session = Depends(get_db), current: User = Depends(require_admin)):
    """重新投递一次(同步执行并返回最新结果)"""
    d = db.get(WebhookDelivery, delivery_id)
    if not d:
        raise HTTPException(404, "投递记录不存在")
    webhooks.deliver(delivery_id)
    db.expire_all()
    d = db.get(WebhookDelivery, delivery_id)
    w = db.get(WebhookSubscription, d.webhook_id)
    log_op(db, current, "重试Webhook投递", target=f"投递#{d.id} {d.event}",
           detail=f"结果:{d.status} 响应码:{d.response_code} 第{d.attempts}次 {d.error or ''}".strip())
    item = _delivery_brief(d, w.name if w else "")
    item["payload"] = d.payload or ""
    return item
