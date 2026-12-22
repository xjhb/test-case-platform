"""出向 Webhook:平台事件发生时,按订阅向外部地址 POST 带签名的 JSON。

投递在后台线程执行,任何失败只写进投递记录与后端日志,不影响业务事务。
接收方用订阅密钥对「X-TC-Timestamp + '.' + 请求体」做 HMAC-SHA256,与
X-TC-Signature(格式 sha256=<hex>)比对即可确认来源与完整性。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import time
import uuid
from datetime import datetime

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from .apitest import ApiTestError, guard_url
from .database import SessionLocal
from .models import WebhookDelivery, WebhookSubscription

log = logging.getLogger("uvicorn.error")

TIMEOUT_SECONDS = 8
MAX_RESPONSE_CHARS = 1000

# 可订阅的业务事件;ping 只用于「测试」按钮,不能被订阅
EVENTS: dict[str, str] = {
    "defect.created": "缺陷创建",
    "defect.status_changed": "缺陷状态变更",
    "run.failed": "用例执行失败",
    "stage.advanced": "阶段推进",
    "plan.completed": "计划完成",
}
PING_EVENT = "ping"
SUBSCRIBABLE = tuple(EVENTS)


def sign(secret: str, timestamp: str, body: str) -> str:
    """HMAC-SHA256(secret, timestamp + '.' + body),带上时间戳防止旧报文被重放"""
    mac = hmac.new(secret.encode("utf-8"), f"{timestamp}.{body}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"sha256={mac}"


def build_payload(event: str, project_id: int, data: dict) -> str:
    return json.dumps(
        {
            "id": uuid.uuid4().hex,
            "event": event,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "project_id": project_id,
            "data": data,
        },
        ensure_ascii=False,
    )


def _subscribed(sub: WebhookSubscription, event: str) -> bool:
    try:
        events = json.loads(sub.events or "[]")
    except Exception:
        return False
    return isinstance(events, list) and event in events


def enqueue(db: Session, project_id: int, event: str, data: dict, event_id: str = "") -> list[int]:
    """给项目下订阅了该事件的启用 Webhook 各建一条待投递记录(会提交事务),返回投递记录 id"""
    subs = list(
        db.execute(
            select(WebhookSubscription).where(
                WebhookSubscription.project_id == project_id,
                WebhookSubscription.enabled == True,  # noqa: E712
            )
        ).scalars()
    )
    targets = [s for s in subs if _subscribed(s, event)]
    if not targets:
        return []
    payload = build_payload(event, project_id, data)
    ids: list[int] = []
    for sub in targets:
        d = WebhookDelivery(
            webhook_id=sub.id,
            project_id=project_id,
            event=event,
            event_id=event_id or json.loads(payload)["id"],
            payload=payload,
            status="pending",
        )
        db.add(d)
        db.flush()
        ids.append(d.id)
    db.commit()
    return ids


def _spawn(ids: list[int]) -> None:
    threading.Thread(target=_deliver_many, args=(ids,), daemon=True).start()


def dispatch(db: Session, project_id: int, event: str, data: dict) -> list[int]:
    """广播一个事件:有订阅才落投递记录,并起后台线程发送。须在业务事务提交之后调用。"""
    ids = enqueue(db, project_id, event, data)
    if ids:
        _spawn(ids)
    return ids


def dispatch_many(db: Session, project_id: int, event: str, items: list[dict]) -> list[int]:
    """同一事件的多条数据(如批量执行里的多条失败):共用一次事件 id,只起一个投递线程"""
    event_id = uuid.uuid4().hex
    ids: list[int] = []
    for data in items:
        ids += enqueue(db, project_id, event, data, event_id=event_id)
    if ids:
        _spawn(ids)
    return ids


def _deliver_many(ids: list[int]) -> None:
    for did in ids:
        try:
            deliver(did)
        except Exception as e:  # 线程里的异常不能外抛
            log.warning("Webhook 投递异常 #%s: %s", did, e)


def deliver(delivery_id: int) -> dict | None:
    """真正发出一次 POST 并把结果写回投递记录;返回最新投递状态摘要"""
    with SessionLocal() as db:
        d = db.get(WebhookDelivery, delivery_id)
        if not d:
            return None
        sub = db.get(WebhookSubscription, d.webhook_id)
        if not sub:
            d.status = "failed"
            d.error = "订阅已被删除"
            db.commit()
            return _brief(d)

        ts = str(int(time.time()))
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "TestCasePlatform-Webhook/1.0",
            "X-TC-Event": d.event,
            "X-TC-Delivery": str(d.id),
            "X-TC-Timestamp": ts,
            "X-TC-Signature": sign(sub.secret or "", ts, d.payload),
        }
        d.attempts = (d.attempts or 0) + 1
        started = time.monotonic()
        code: int | None = None
        text = ""
        err = ""
        try:
            guard_url(sub.url)
            resp = requests.post(
                sub.url,
                data=d.payload.encode("utf-8"),
                headers=headers,
                timeout=TIMEOUT_SECONDS,
                allow_redirects=False,
            )
            code = resp.status_code
            text = (resp.text or "")[:MAX_RESPONSE_CHARS]
            if not (200 <= code < 300):
                err = f"HTTP {code}"
        except ApiTestError as e:
            err = str(e)
        except requests.RequestException as e:
            err = f"请求失败:{str(e)[:200]}"
        d.duration_ms = int((time.monotonic() - started) * 1000)
        d.response_code = code
        d.response_body = text
        d.error = err[:500]
        d.status = "success" if (code is not None and 200 <= code < 300) else "failed"
        if d.status == "success":
            d.delivered_at = datetime.now()
        db.commit()
        return _brief(d)


def _brief(d: WebhookDelivery) -> dict:
    return {
        "id": d.id,
        "webhook_id": d.webhook_id,
        "event": d.event,
        "status": d.status,
        "attempts": d.attempts,
        "response_code": d.response_code,
        "response_body": d.response_body,
        "error": d.error,
        "duration_ms": d.duration_ms,
        "delivered_at": d.delivered_at.isoformat(sep=" ", timespec="seconds") if d.delivered_at else None,
    }


def send_ping(db: Session, sub: WebhookSubscription) -> dict:
    """给订阅发一条 ping,用于保存前/后验证地址可达与签名可用(同步执行,返回结果)"""
    d = WebhookDelivery(
        webhook_id=sub.id,
        project_id=sub.project_id,
        event=PING_EVENT,
        event_id=uuid.uuid4().hex,
        payload=build_payload(PING_EVENT, sub.project_id, {"message": "这是一条连通性测试消息"}),
        status="pending",
    )
    db.add(d)
    db.commit()
    out = deliver(d.id) or {}
    db.expire_all()
    return out
