"""P2-7 开放平台(API 令牌 + 出向 Webhook)自测脚本

用法:
    cd D:\\Qoder
    set PYTHONIOENCODING=utf-8
    python test_p27_openapi.py > p27.txt 2>&1

依赖: 后端已在 API_BASE(默认 http://127.0.0.1:8001/api) 启动。
账号来自环境变量 ADMIN_USER/ADMIN_PASSWORD, 未设置时回退本地开发种子账号。

出向 Webhook 用脚本内起的本地 HTTP 接收端(127.0.0.1 随机端口)做端到端验证:
真实业务动作(建缺陷/改状态/手工执行失败/阶段推进/完成/开放接口回写)触发后台投递后,
校验投递记录、请求头与 HMAC 签名;用切换接收端返回码验证失败记录与重试。
跑完删除夹具项目(外键 CASCADE 连带清理用例/批次/缺陷/订阅/投递/项目令牌)与临时账号。
"""
import hashlib
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = os.getenv("API_BASE", "http://127.0.0.1:8001/api")
ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PWD = os.getenv("ADMIN_PASSWORD", "admin123")
FIXTURE = "OPENAPI_FIXTURE"
MEMBER_USER = "p27_member"
MEMBER_PWD = os.getenv("P27_MEMBER_PASSWORD", "Probe#2026x")
CUSTOM_SECRET = "p27-custom-secret"

ok = 0
fail = 0


def check(label, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"[OK]   {label}")
    else:
        fail += 1
        print(f"[FAIL] {label} -> {str(extra)[:400]}")


def api(method, path, token=None, **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = requests.request(method, BASE + path, headers=headers, timeout=60, **kw)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text


def open_call(method, path, token=None, header="bearer", **kw):
    """令牌方式调用 /api/open/v1/*;header=bearer 用 Authorization,apikey 用 X-API-Key"""
    headers = {}
    if token:
        if header == "apikey":
            headers["X-API-Key"] = token
        else:
            headers["Authorization"] = f"Bearer {token}"
    r = requests.request(method, BASE + "/open/v1" + path, headers=headers, timeout=60, **kw)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text


def login(user=ADMIN_USER, pwd=ADMIN_PWD):
    st, body = api("POST", "/auth/login", json={"username": user, "password": pwd})
    return body.get("access_token") if isinstance(body, dict) else None


ADMIN = login()
if not ADMIN:
    print("[FAIL] 管理员登录失败,后端未启动或凭据不对")
    sys.exit(1)

BACKEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)  # app.database 从 backend/.env 读取连接配置
from sqlalchemy import text  # noqa: E402
from app.database import engine  # noqa: E402


def q(sql, **binds):
    with engine.connect() as c:
        return c.execute(text(sql), binds).all()


def one(sql, **binds):
    rows = q(sql, **binds)
    return rows[0][0] if rows else None


def exe(sql, **binds):
    with engine.begin() as c:
        return c.execute(text(sql), binds)


def ins(table, **cols):
    """插入一行并返回自增ID;按 INFORMATION_SCHEMA 自动补齐没有默认值的必填列"""
    meta = q("""
        SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, COLUMN_DEFAULT, EXTRA
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :t
    """, t=table)
    values = dict(cols)
    for name, dtype, nullable, default, extra in meta:
        if name in values or nullable == "YES" or default is not None:
            continue
        if "auto_increment" in (extra or ""):
            continue
        if dtype in ("datetime", "timestamp"):
            values[name] = "2026-11-10 10:00:00"
        elif dtype in ("int", "bigint", "smallint", "tinyint", "decimal", "float", "double"):
            values[name] = 0
        else:
            values[name] = ""
    keys = ", ".join(f"`{k}`" for k in values)
    binds = ", ".join(f":{k}" for k in values)
    exe(f"INSERT INTO {table} ({keys}) VALUES ({binds})", **values)
    return one(f"SELECT MAX(id) FROM {table}")


# ======================================================================
# 夹具 + 本地 Webhook 接收端
# ======================================================================
ADMIN_ID = one("SELECT id FROM users WHERE username=:u", u=ADMIN_USER)


def cleanup_fixture():
    exe("DELETE FROM api_tokens WHERE name LIKE 'P27%'")
    exe("DELETE FROM webhook_subscriptions WHERE name LIKE 'P27%'")
    pid = one("SELECT id FROM projects WHERE name LIKE :n", n=f"{FIXTURE}%")
    while pid:
        exe("DELETE FROM projects WHERE id=:p", p=pid)
        pid = one("SELECT id FROM projects WHERE name LIKE :n", n=f"{FIXTURE}%")
    uid = one("SELECT id FROM users WHERE username=:u", u=MEMBER_USER)
    if uid:
        exe("DELETE FROM users WHERE id=:u", u=uid)


cleanup_fixture()
exe(
    "INSERT INTO projects (name, description, project_no) "
    "VALUES (:n, '开放平台自测夹具,跑完自动删除', 'OPENAPI-FIXTURE')",
    n=FIXTURE,
)
PID = one("SELECT id FROM projects WHERE name=:n", n=FIXTURE)
exe(
    "INSERT INTO projects (name, description, project_no) "
    "VALUES (:n, '开放平台跨项目隔离夹具', 'OPENAPI-FIXTURE-2')",
    n=f"{FIXTURE}_OTHER",
)
PID2 = one("SELECT id FROM projects WHERE name=:n", n=f"{FIXTURE}_OTHER")
if not PID or not PID2:
    print("[FAIL] 夹具项目创建失败")
    sys.exit(1)

T1 = ins("testcases", project_id=PID, module="开放", title="P27 登录功能验证", priority="P0",
         status="未执行", review_status="已批准", created_by=ADMIN_ID)
T2 = ins("testcases", project_id=PID, module="开放", title="P27 下单流程验证", priority="P1",
         status="未执行", review_status="已批准", created_by=ADMIN_ID)
TX = ins("testcases", project_id=PID2, module="开放", title="别的项目的用例", priority="P1",
         status="未执行", review_status="已批准", created_by=ADMIN_ID)
PL1 = ins("testplans", project_id=PID, version="vP27-1", current_stage="SIT", status="进行中",
          created_by=ADMIN_ID)
PL2 = ins("testplans", project_id=PID, version="vP27-2", current_stage="SIT", status="进行中",
          created_by=ADMIN_ID)
PLD = ins("testplans", project_id=PID, version="vP27-3", current_stage="PRE", status="已完成",
          created_by=ADMIN_ID)
PLX = ins("testplans", project_id=PID2, version="vP27-X", current_stage="SIT", status="进行中",
          created_by=ADMIN_ID)
exe("INSERT INTO plan_testcases (plan_id, testcase_id, added_by) VALUES (:p,:t,:u)", p=PL1, t=T1, u=ADMIN_ID)
exe("INSERT INTO plan_testcases (plan_id, testcase_id, added_by) VALUES (:p,:t,:u)", p=PL2, t=T1, u=ADMIN_ID)
exe("INSERT INTO plan_testcases (plan_id, testcase_id, added_by) VALUES (:p,:t,:u)", p=PL2, t=T2, u=ADMIN_ID)


class Receiver(BaseHTTPRequestHandler):
    """本地 Webhook 接收端:记录收到的每个请求,可切换返回码模拟下游故障"""
    records = []
    code = 200
    reply = b"ok"

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode("utf-8", errors="replace")
        Receiver.records.append({"path": self.path, "headers": dict(self.headers.items()), "body": body})
        self.send_response(Receiver.code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(Receiver.reply)))
        self.end_headers()
        self.wfile.write(Receiver.reply)

    def log_message(self, *args):
        pass


SRV = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
RECV_URL = f"http://127.0.0.1:{SRV.server_address[1]}/hook"
threading.Thread(target=SRV.serve_forever, daemon=True).start()
print(f"[INFO] 夹具项目 project_id={PID}, 隔离用 project_id={PID2}, Webhook 接收端={RECV_URL}")


def get_h(headers, name):
    low = name.lower()
    for k, v in headers.items():
        if k.lower() == low:
            return v
    return None


def verify_sig(rec, secret):
    """按文档规则独立验签:sha256=hex(HMAC_SHA256(secret, X-TC-Timestamp + '.' + 请求体原文))"""
    ts = get_h(rec["headers"], "x-tc-timestamp") or ""
    sig = get_h(rec["headers"], "x-tc-signature") or ""
    if not ts or not sig:
        return False
    expect = "sha256=" + hmac.new(secret.encode("utf-8"), f"{ts}.{rec['body']}".encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expect)


def delivery_rows(**params):
    st, body = api("GET", "/open/webhooks/deliveries", ADMIN, params=params)
    return body if st == 200 and isinstance(body, list) else []


def max_did():
    return one("SELECT COALESCE(MAX(id),0) FROM webhook_deliveries WHERE project_id=:p", p=PID) or 0


def wait_new(before, event, webhook_id=None, count=1, timeout=15):
    """等后台投递线程把 id>before 的该事件投递跑完(状态不再是 pending)"""
    deadline = time.time() + timeout
    found = []
    while time.time() < deadline:
        params = {"event": event, "limit": 200}
        if webhook_id:
            params["webhook_id"] = webhook_id
        found = [x for x in delivery_rows(**params)
                 if x["id"] > before and x.get("project_id") == PID and x["status"] != "pending"]
        if len(found) >= count:
            break
        time.sleep(0.25)
    if count > 1:
        return found
    return found[0] if found else None


# ======================================================================
print("\n===== A. 管理端鉴权与越权 =====")
st, cat = api("GET", "/open/catalog", ADMIN)
check("A1 能力目录返回(权限项/事件/签名规则/请求头)",
      st == 200 and {s["scope"] for s in cat.get("scopes", [])} == {"read", "write"}
      and len(cat.get("events", [])) == 5
      and cat.get("token_prefix") == "tcpat_" and cat.get("secret_prefix") == "whsec_"
      and cat.get("signature_header") == "X-TC-Signature" and "HMAC" in cat.get("signature_rule", ""), cat)
st, body = api("GET", "/open/tokens")
check("A2 未登录访问管理端接口 401", st == 401, body)
st, body = open_call("GET", "/me")
check("A3 无令牌访问开放接口 401 且提示缺少令牌", st == 401 and "缺少访问令牌" in str(body.get("detail", "")), body)
st, body = open_call("GET", "/me", "tcpat_not_a_real_token_000000000000")
check("A4 伪造令牌访问开放接口 401", st == 401 and "无效" in str(body.get("detail", "")), body)

st, mem = api("POST", "/auth/register", ADMIN, json={"username": MEMBER_USER, "password": MEMBER_PWD, "display_name": "P27 临时成员"})
check("A5 创建临时成员账号", st == 200 and isinstance(mem, dict) and mem.get("username") == MEMBER_USER, (st, mem))
MEMBER = login(MEMBER_USER, MEMBER_PWD) if st == 200 else None
check("A6 临时成员登录成功", bool(MEMBER), None)
st, body = api("GET", "/open/tokens", MEMBER)
check("A7 非管理员不能查看令牌列表 403", st == 403, body)
st, body = api("POST", "/open/tokens", MEMBER, json={"name": "P27-越权", "scopes": ["read"]})
check("A8 非管理员不能创建令牌 403", st == 403, body)
st, body = api("GET", "/open/webhooks", MEMBER)
check("A9 非管理员不能查看 Webhook 订阅 403", st == 403, body)
st, body = api("POST", "/open/webhooks", MEMBER, json={"name": "P27-越权", "project_id": PID, "url": RECV_URL, "events": ["defect.created"]})
check("A10 非管理员不能创建 Webhook 订阅 403", st == 403, body)

# ======================================================================
print("\n===== B. API 令牌创建与参数校验 =====")
st, tA = api("POST", "/open/tokens", ADMIN, json={"name": "P27-CI读写", "project_id": PID, "scopes": ["read", "write"], "expires_in_days": 7})
TA = tA.get("token", "") if isinstance(tA, dict) else ""
check("B1 创建项目限定读写令牌,一次性返回明文",
      st == 200 and TA.startswith("tcpat_") and len(TA) > 30 and tA.get("token_prefix") == TA[:12], tA)
check("B2 令牌状态/权限/范围/过期时间/创建人正确",
      tA.get("status") == "有效" and sorted(tA.get("scopes", [])) == ["read", "write"]
      and tA.get("project_id") == PID and tA.get("project_name") == FIXTURE and bool(tA.get("expires_at"))
      and bool(tA.get("created_by_name")), tA)
TA_ID = tA["id"]
st, tB = api("POST", "/open/tokens", ADMIN, json={"name": "P27-CI只读", "scopes": ["read"]})
TB = tB.get("token", "") if isinstance(tB, dict) else ""
check("B3 创建不限项目的全局只读令牌",
      st == 200 and TB.startswith("tcpat_") and tB.get("project_id") is None and tB.get("project_name") == "全部项目"
      and tB.get("expires_at") is None, tB)
TB_ID = tB["id"]
st, lst = api("GET", "/open/tokens", ADMIN)
hit = next((x for x in lst if x["id"] == TA_ID), None) if isinstance(lst, list) else None
check("B4 令牌列表不回显明文,只给前缀",
      st == 200 and hit is not None and "token" not in hit and hit["token_prefix"] == TA[:12] and hit.get("created_by_name"), hit)
check("B5 库里只存 SHA-256 摘要,不存明文",
      one("SELECT COUNT(*) FROM api_tokens WHERE token_hash=:h", h=hashlib.sha256(TA.encode()).hexdigest()) == 1
      and one("SELECT COUNT(*) FROM api_tokens WHERE token_hash=:h OR token_prefix=:h", h=TA) == 0, None)
for label, payload in [
    ("B6 名称为空被拒 400", {"name": "   ", "scopes": ["read"]}),
    ("B7 未知权限被拒 400", {"name": "P27-bad", "scopes": ["admin"]}),
    ("B8 权限为空被拒 400", {"name": "P27-bad", "scopes": []}),
    ("B9 有效期越界被拒 400", {"name": "P27-bad", "scopes": ["read"], "expires_in_days": 0}),
    ("B10 项目不存在被拒 400", {"name": "P27-bad", "scopes": ["read"], "project_id": 99999999}),
]:
    st, body = api("POST", "/open/tokens", ADMIN, json=payload)
    check(label, st == 400, (st, body))

# ======================================================================
print("\n===== C. 令牌只读接口 =====")
st, me = open_call("GET", "/me", TA)
check("C1 Bearer 令牌 /me 返回自身信息",
      st == 200 and me.get("name") == "P27-CI读写" and sorted(me.get("scopes", [])) == ["read", "write"]
      and me.get("project_id") == PID, me)
check("C2 调用后 last_used_at 已写入", bool(me.get("last_used_at")) and bool(me.get("expires_at")), me)
st, me2 = open_call("GET", "/me", TA, header="apikey")
check("C3 X-API-Key 头与 Bearer 等效", st == 200 and me2.get("name") == "P27-CI读写", me2)

st, ps = open_call("GET", "/projects", TA)
check("C4 项目限定令牌只看到所属项目", st == 200 and [p["id"] for p in ps] == [PID], ps)
st, ps2 = open_call("GET", "/projects", TB)
check("C5 全局令牌看到多个项目", st == 200 and len(ps2) >= 2 and any(p["id"] == PID for p in ps2),
      len(ps2) if isinstance(ps2, list) else ps2)
st, body = open_call("GET", f"/projects/{PID2}/testcases", TA)
check("C6 项目限定令牌跨项目访问 403", st == 403 and "仅限项目" in str(body.get("detail", "")), body)
st, body = open_call("GET", "/projects/99999999/testcases", TB)
check("C7 项目不存在返回 404", st == 404, body)

st, tcs = open_call("GET", f"/projects/{PID}/testcases", TA)
check("C8 用例列表总数与条数正确", st == 200 and tcs.get("total") == 2 and len(tcs.get("items", [])) == 2, tcs)
item0 = tcs["items"][0] if st == 200 and tcs.get("items") else {}
check("C9 用例字段齐全",
      all(k in item0 for k in ("id", "title", "module", "priority", "status", "review_status",
                               "precondition", "steps", "expected", "updated_at")), item0)
st, tcs2 = open_call("GET", f"/projects/{PID}/testcases", TA, params={"keyword": "登录"})
check("C10 关键字筛选生效", st == 200 and tcs2.get("total") == 1 and tcs2["items"][0]["id"] == T1, tcs2)
st, tcs3 = open_call("GET", f"/projects/{PID}/testcases", TA, params={"page": 1, "page_size": 1})
check("C11 分页生效(total 仍为 2, 本页 1 条)",
      st == 200 and tcs3.get("total") == 2 and len(tcs3.get("items", [])) == 1, tcs3)

st, plans = open_call("GET", f"/projects/{PID}/plans", TA)
check("C12 批次列表含夹具批次",
      st == 200 and any(x["id"] == PL1 and x["current_stage"] == "SIT" and x["status"] == "进行中" for x in plans), plans)
st, defs = open_call("GET", f"/projects/{PID}/defects", TA)
check("C13 缺陷列表可读(初始为空)", st == 200 and defs == [], defs)
st, runs0 = open_call("GET", f"/projects/{PID}/runs", TA)
check("C14 执行记录可读(初始为空)", st == 200 and runs0 == [], runs0)

# ======================================================================
print("\n===== D. Webhook 订阅管理与 ping 签名 =====")
st, body = api("POST", "/open/webhooks", ADMIN, json={"name": "P27-坏协议", "project_id": PID, "url": "ftp://127.0.0.1/hook", "events": ["defect.created"]})
check("D1 非 http(s) 地址被拒 400", st == 400 and "地址" in str(body.get("detail", "")), body)
st, body = api("POST", "/open/webhooks", ADMIN, json={"name": "P27-云元数据", "project_id": PID, "url": "http://169.254.169.254/latest/meta-data", "events": ["defect.created"]})
check("D2 云元数据地址被拒 400", st == 400 and "禁止访问" in str(body.get("detail", "")), body)
st, body = api("POST", "/open/webhooks", ADMIN, json={"name": "P27-坏事件", "project_id": PID, "url": RECV_URL, "events": ["foo.bar"]})
check("D3 未知事件被拒 400", st == 400 and "不支持的事件" in str(body.get("detail", "")), body)
st, body = api("POST", "/open/webhooks", ADMIN, json={"name": "P27-空事件", "project_id": PID, "url": RECV_URL, "events": []})
check("D4 空事件列表被拒 422", st == 422, (st, body))
st, body = api("POST", "/open/webhooks", ADMIN, json={"name": "P27-短密钥", "project_id": PID, "url": RECV_URL, "events": ["defect.created"], "secret": "short"})
check("D5 自定义密钥过短被拒 400", st == 400, body)
st, body = api("POST", "/open/webhooks", ADMIN, json={"name": "P27-无项目", "project_id": 99999999, "url": RECV_URL, "events": ["defect.created"]})
check("D6 项目不存在被拒 400", st == 400, body)

ALL_EVENTS = ["defect.created", "defect.status_changed", "run.failed", "stage.advanced", "plan.completed"]
st, w1 = api("POST", "/open/webhooks", ADMIN, json={"name": "P27主订阅", "project_id": PID, "url": RECV_URL, "events": ALL_EVENTS})
SEC1 = w1.get("secret", "") if isinstance(w1, dict) else ""
check("D7 创建全事件订阅,一次性返回自动生成的密钥",
      st == 200 and SEC1.startswith("whsec_") and len(SEC1) > 24 and w1.get("enabled") is True
      and set(w1.get("events", [])) == set(ALL_EVENTS), w1)
W1 = w1["id"]

st, wl = api("GET", "/open/webhooks", ADMIN, params={"project_id": PID})
hit = next((x for x in wl if x["id"] == W1), None) if isinstance(wl, list) else None
check("D8 订阅列表只给脱敏标记不回显密钥",
      st == 200 and hit is not None and "secret" not in hit and hit.get("secret_masked") == "***"
      and hit.get("has_secret") is True and hit.get("project_name") == FIXTURE, hit)

Receiver.records.clear()
st, ping1 = api("POST", f"/open/webhooks/{W1}/test", ADMIN)
rec = Receiver.records[-1] if Receiver.records else None
check("D9 测试订阅同步返回 ping 投递成功",
      st == 200 and ping1.get("status") == "success" and ping1.get("response_code") == 200
      and ping1.get("event") == "ping" and ping1.get("attempts") == 1, ping1)
check("D10 接收端收到 ping,带事件/投递号/时间戳/签名/UA 头",
      rec is not None and rec["path"] == "/hook"
      and get_h(rec["headers"], "x-tc-event") == "ping"
      and get_h(rec["headers"], "x-tc-delivery") == str(ping1.get("id"))
      and (get_h(rec["headers"], "x-tc-timestamp") or "").isdigit()
      and (get_h(rec["headers"], "user-agent") or "").startswith("TestCasePlatform-Webhook/"),
      rec["headers"] if rec else None)
check("D11 ping 报文可读且签名可用密钥验证",
      rec is not None and verify_sig(rec, SEC1) and json.loads(rec["body"]).get("event") == "ping",
      rec["body"] if rec else None)

st, rot = api("POST", f"/open/webhooks/{W1}/rotate-secret", ADMIN)
SEC2 = rot.get("secret", "") if isinstance(rot, dict) else ""
check("D12 轮换密钥返回新密钥且与旧的不同", st == 200 and SEC2.startswith("whsec_") and SEC2 != SEC1, rot)

st, up = api("PUT", f"/open/webhooks/{W1}", ADMIN, json={"name": "P27主订阅", "events": ALL_EVENTS, "enabled": True})
check("D13 编辑订阅回显正常且不含密钥",
      st == 200 and up.get("secret_masked") == "***" and "secret" not in up
      and set(up.get("events", [])) == set(ALL_EVENTS), up)

st, ping2 = api("POST", f"/open/webhooks/{W1}/test", ADMIN)
rec2 = Receiver.records[-1]
check("D14 轮换后新密钥签名生效,旧密钥验签失败",
      ping2.get("status") == "success" and verify_sig(rec2, SEC2) and not verify_sig(rec2, SEC1), ping2)

st, w2 = api("POST", "/open/webhooks", ADMIN, json={"name": "P27自定义密钥", "project_id": PID, "url": RECV_URL, "events": ["defect.created"], "secret": CUSTOM_SECRET})
check("D15 自定义密钥按原样保存并仅在创建时返回", st == 200 and w2.get("secret") == CUSTOM_SECRET, w2)
W2 = w2["id"]
st, wl2 = api("GET", "/open/webhooks", ADMIN, params={"project_id": PID})
hit2 = next((x for x in wl2 if x["id"] == W2), None) if isinstance(wl2, list) else None
check("D16 自定义密钥订阅在列表中同样脱敏",
      hit2 is not None and hit2.get("secret_masked") == "***" and hit2.get("has_secret") is True, hit2)

# ======================================================================
print("\n===== E. 令牌回写执行结果 =====")
st, body = open_call("POST", f"/projects/{PID}/runs", TB, json={"plan_id": PL1, "results": [{"testcase_id": T1, "status": "通过"}]})
check("E1 只读令牌回写被拒 403", st == 403 and "缺少权限" in str(body.get("detail", "")), body)
st, body = open_call("POST", f"/projects/{PID}/runs", TA, json={"plan_id": PL1, "stage": "BAD", "results": [{"testcase_id": T1, "status": "通过"}]})
check("E2 非法阶段被拒 400", st == 400 and "阶段" in str(body.get("detail", "")), body)
st, body = open_call("POST", f"/projects/{PID}/runs", TA, json={"plan_id": PLX, "results": [{"testcase_id": T1, "status": "通过"}]})
check("E3 使用别的项目的批次被拒 400", st == 400 and "不属于" in str(body.get("detail", "")), body)
st, body = open_call("POST", f"/projects/{PID}/runs", TA, json={"plan_id": PLD, "results": [{"testcase_id": T1, "status": "通过"}]})
check("E4 已完成批次不可回写 400", st == 400 and "已完成" in str(body.get("detail", "")), body)
st, body = open_call("POST", f"/projects/{PID2}/runs", TA, json={"plan_id": PLX, "results": [{"testcase_id": TX, "status": "通过"}]})
check("E5 项目限定令牌向别的项目回写被拒 403", st == 403, body)
st, body = open_call("POST", f"/projects/{PID}/runs", TA, json={"plan_id": PL1, "results": []})
check("E6 空结果列表被拒 422", st == 422, (st, body))

st, rep = open_call("POST", f"/projects/{PID}/runs", TA, json={
    "plan_id": PL1, "framework": "pytest", "build_number": "B-27",
    "results": [
        {"testcase_id": T1, "status": "通过", "remark": "开放接口回写通过", "duration_seconds": 12},
        {"testcase_id": T2, "status": "失败", "remark": "不在批次范围"},
    ],
})
check("E7 回写 2 条:1 成功,范围外 1 条被拒并给出原因",
      st == 200 and rep.get("total") == 2 and rep.get("success") == 1 and rep.get("failed") == 1
      and any("未纳入" in e for e in rep.get("errors", [])), rep)
check("E8 未指定阶段默认取批次当前阶段 SIT", rep.get("stage") == "SIT" and rep.get("plan_id") == PL1, rep)
row = q("SELECT stage, status, executed_by, remark, duration_seconds FROM testruns WHERE plan_id=:p AND testcase_id=:t ORDER BY id DESC LIMIT 1", p=PL1, t=T1)
row = row[0] if row else None
check("E9 执行记录落库(阶段/结果/执行人=令牌创建人/备注带框架与构建号/耗时)",
      row is not None and row[0] == "SIT" and row[1] == "通过" and row[2] == ADMIN_ID
      and "pytest" in row[3] and "B-27" in row[3] and row[4] == 12, row)
check("E10 用例当前状态同步为 通过", one("SELECT status FROM testcases WHERE id=:t", t=T1) == "通过", None)
check("E11 范围外用例没有写入执行记录", one("SELECT COUNT(*) FROM testruns WHERE testcase_id=:t", t=T2) == 0, None)

st, runs1 = open_call("GET", f"/projects/{PID}/runs", TA, params={"plan_id": PL1})
check("E12 执行记录接口能看到回写记录并带用例标题与执行人",
      st == 200 and len(runs1) == 1 and runs1[0]["testcase_id"] == T1
      and runs1[0]["testcase_title"] == "P27 登录功能验证" and runs1[0]["status"] == "通过"
      and bool(runs1[0]["executed_by_name"]), runs1)

# 回写一条失败结果 → 触发 run.failed 事件
before = max_did()
st, rep2 = open_call("POST", f"/projects/{PID}/runs", TA, json={
    "plan_id": PL1, "stage": "UAT", "framework": "pytest", "build_number": "B-28",
    "results": [{"testcase_id": T1, "status": "失败", "remark": "开放接口回写失败"}],
})
check("E13 回写失败结果(显式阶段 UAT)成功",
      st == 200 and rep2.get("success") == 1 and rep2.get("failed") == 0 and rep2.get("stage") == "UAT", rep2)
dl = wait_new(before, "run.failed", W1)
pl = json.loads(dl["payload"]) if dl else {}
check("E14 开放接口回写的失败触达 run.failed 订阅",
      dl is not None and dl["status"] == "success" and pl.get("event") == "run.failed"
      and pl.get("data", {}).get("testcase_id") == T1 and pl.get("data", {}).get("run_source") == "自动化回写"
      and pl.get("data", {}).get("plan_id") == PL1 and pl.get("data", {}).get("stage") == "UAT", pl)

# ======================================================================
print("\n===== F. 业务事件投递(真实业务动作触发) =====")
Receiver.records.clear()
before = max_did()
st, d1 = api("POST", "/defects", ADMIN, json={"project_id": PID, "title": "P27 探针缺陷", "severity": "致命", "priority": "P0"})
D1 = d1.get("id") if isinstance(d1, dict) else None
check("F1 创建夹具缺陷成功", st == 200 and bool(D1) and d1.get("status") == "新建", d1)

dl1 = wait_new(before, "defect.created", W1)
dl2 = wait_new(before, "defect.created", W2)
p1 = json.loads(dl1["payload"]) if dl1 else {}
check("F2 defect.created 投递成功且带订阅名",
      dl1 is not None and dl1["status"] == "success" and dl1["response_code"] == 200
      and dl1.get("webhook_name") == "P27主订阅", dl1)
check("F3 报文含事件/项目/缺陷明细",
      p1.get("event") == "defect.created" and p1.get("project_id") == PID and len(p1.get("id", "")) == 32
      and p1.get("data", {}).get("defect_id") == D1 and p1.get("data", {}).get("severity") == "致命"
      and p1.get("data", {}).get("title") == "P27 探针缺陷", p1)
check("F4 第二个订阅同样收到,两个投递共享 event_id",
      dl2 is not None and dl2["status"] == "success" and dl2.get("webhook_name") == "P27自定义密钥"
      and dl2.get("event_id") == dl1.get("event_id"), dl2)
recs = Receiver.records
rec_a = next((r for r in recs if get_h(r["headers"], "x-tc-delivery") == str(dl1["id"])), None) if dl1 else None
rec_b = next((r for r in recs if get_h(r["headers"], "x-tc-delivery") == str(dl2["id"])), None) if dl2 else None
check("F5 接收端收到的请求体与投递记录报文一致",
      rec_a is not None and json.loads(rec_a["body"]) == json.loads(dl1["payload"]),
      rec_a["body"][:200] if rec_a else None)
check("F6 接收端请求用当前密钥验签通过(轮换后的新密钥)",
      rec_a is not None and verify_sig(rec_a, SEC2), rec_a["headers"] if rec_a else None)
check("F7 第二个订阅用自定义密钥验签通过",
      rec_b is not None and verify_sig(rec_b, CUSTOM_SECRET), rec_b["headers"] if rec_b else None)

before = max_did()
st, d1u = api("PUT", f"/defects/{D1}", ADMIN, json={"status": "处理中"})
check("F8 缺陷状态流转 新建→处理中", st == 200 and d1u.get("status") == "处理中", d1u)
dl = wait_new(before, "defect.status_changed", W1)
p = json.loads(dl["payload"]) if dl else {}
check("F9 defect.status_changed 投递成功并带 from/to/operator",
      dl is not None and dl["status"] == "success" and p.get("data", {}).get("defect_id") == D1
      and p.get("data", {}).get("from_status") == "新建" and p.get("data", {}).get("to_status") == "处理中"
      and bool(p.get("data", {}).get("operator")), p)
cnt_w2 = one("SELECT COUNT(*) FROM webhook_deliveries WHERE webhook_id=:w AND event='defect.status_changed' AND id>:b", w=W2, b=before)
check("F10 未订阅该事件的订阅不产生投递记录", cnt_w2 == 0, cnt_w2)

before = max_did()
st, run1 = api("POST", "/runs", ADMIN, json={"testcase_id": T1, "plan_id": PL1, "stage": "SIT", "status": "失败", "remark": "P27 手工执行失败"})
check("F11 手工执行失败结果落库", st == 200 and run1.get("status") == "失败" and run1.get("id"), run1)
dl = wait_new(before, "run.failed", W1)
p = json.loads(dl["payload"]) if dl else {}
check("F12 run.failed 已投递(手工执行:来源/用例/阶段/备注)",
      dl is not None and dl["status"] == "success" and p.get("data", {}).get("run_source") == "手工执行"
      and p.get("data", {}).get("testcase_id") == T1 and p.get("data", {}).get("stage") == "SIT"
      and "手工执行失败" in p.get("data", {}).get("remark", ""), p)

before = max_did()
st, adv = api("POST", f"/plans/{PL1}/advance", ADMIN, json={"target_stage": "UAT"})
check("F13 阶段推进 SIT→UAT", st == 200 and adv.get("current_stage") == "UAT", adv)
dl = wait_new(before, "stage.advanced", W1)
p = json.loads(dl["payload"]) if dl else {}
check("F14 stage.advanced 投递成功并带 from/to/operator/gate_passed",
      dl is not None and dl["status"] == "success" and p.get("data", {}).get("plan_id") == PL1
      and p.get("data", {}).get("from_stage") == "SIT" and p.get("data", {}).get("to_stage") == "UAT"
      and p.get("data", {}).get("gate_passed") is True and bool(p.get("data", {}).get("operator")), p)

before = max_did()
st, comp = api("POST", f"/plans/{PL1}/complete", ADMIN, json={})
check("F15 标记批次完成", st == 200 and comp.get("status") == "已完成", comp)
dl = wait_new(before, "plan.completed", W1)
p = json.loads(dl["payload"]) if dl else {}
check("F16 plan.completed 投递成功并带批次/阶段/门禁结论",
      dl is not None and dl["status"] == "success" and p.get("data", {}).get("plan_id") == PL1
      and p.get("data", {}).get("stage") == "UAT" and p.get("data", {}).get("gate_passed") is True
      and bool(p.get("data", {}).get("operator")), p)

before = max_did()
st, rep3 = open_call("POST", f"/projects/{PID}/runs", TA, json={
    "plan_id": PL2, "stage": "SIT", "framework": "pytest", "build_number": "B-29",
    "results": [
        {"testcase_id": T1, "status": "失败", "remark": "开放接口-失败1"},
        {"testcase_id": T2, "status": "失败", "remark": "开放接口-失败2"},
        {"testcase_id": T1, "status": "阻塞", "remark": "开放接口-阻塞"},
    ],
})
check("F17 开放接口批量回写 3 条(2 失败 1 阻塞)",
      st == 200 and rep3.get("total") == 3 and rep3.get("success") == 3 and rep3.get("failed") == 0, rep3)
dls = wait_new(before, "run.failed", W1, count=2)
check("F18 两条失败各触发一条 run.failed 投递且都成功",
      len(dls) == 2 and all(x["status"] == "success" for x in dls), dls)
eids = {x.get("event_id") for x in dls}
check("F19 同一批失败共享一个 event_id", len(eids) == 1 and len(next(iter(eids), "")) == 32, eids)
tids = {json.loads(x["payload"]).get("data", {}).get("testcase_id") for x in dls}
check("F20 两条失败明细分别对应两条用例", tids == {T1, T2}, tids)
n_rf = one("SELECT COUNT(*) FROM webhook_deliveries WHERE webhook_id=:w AND event='run.failed' AND id>:b", w=W1, b=before)
check("F21 阻塞结果不触发 run.failed(仅 2 条)", n_rf == 2, n_rf)

st, _ = api("PUT", f"/open/webhooks/{W2}", ADMIN, json={"enabled": False})
check("F22 停用第二个订阅", st == 200, None)
before = max_did()
st, d2 = api("POST", "/defects", ADMIN, json={"project_id": PID, "title": "P27 停用期间缺陷"})
check("F23 停用期间创建缺陷仍成功", st == 200 and d2.get("id"), d2)
dl = wait_new(before, "defect.created", W1)
check("F24 启用的订阅照常收到", dl is not None and dl["status"] == "success", dl)
time.sleep(0.4)
cnt_w2 = one("SELECT COUNT(*) FROM webhook_deliveries WHERE webhook_id=:w AND id>:b", w=W2, b=before)
check("F25 停用的订阅不再产生投递记录", cnt_w2 == 0, cnt_w2)

st, _ = api("PUT", f"/open/webhooks/{W2}", ADMIN, json={"enabled": True})
Receiver.code = 500
before = max_did()
st, d3 = api("POST", "/defects", ADMIN, json={"project_id": PID, "title": "P27 重试缺陷"})
check("F26 恢复订阅并让接收端返回 500", st == 200 and d3.get("id"), d3)
dl = wait_new(before, "defect.created", W2)
check("F27 接收端 500 时投递记为失败并留错误与响应码",
      dl is not None and dl["status"] == "failed" and dl["response_code"] == 500
      and "500" in (dl.get("error") or "") and dl["attempts"] == 1 and not dl.get("delivered_at"), dl)

Receiver.code = 200
st, rt = api("POST", f"/open/webhooks/deliveries/{dl['id']}/retry", ADMIN)
check("F28 同步重试后投递成功:attempts=2 且记录送达时间",
      st == 200 and rt.get("status") == "success" and rt.get("response_code") == 200
      and rt.get("attempts") == 2 and bool(rt.get("delivered_at")), rt)

# W1 也被这次 500 打到,把它的失败记录一并重试成功,保持数据干净
st, w1f = api("GET", "/open/webhooks/deliveries", ADMIN, params={"webhook_id": W1, "status": "failed"})
if st == 200 and isinstance(w1f, list) and w1f:
    api("POST", f"/open/webhooks/deliveries/{w1f[0]['id']}/retry", ADMIN)
st, wl = api("GET", "/open/webhooks", ADMIN, params={"project_id": PID})
row1 = next((x for x in wl if x["id"] == W1), None) if isinstance(wl, list) else None
row2 = next((x for x in wl if x["id"] == W2), None) if isinstance(wl, list) else None
check("F29 重试后订阅统计:失败清零,成功计数与最后状态正确",
      row1 is not None and row2 is not None
      and row1["delivery_failed"] == 0 and row1["delivery_success"] >= 10 and row1["last_status"] == "success"
      and row2["delivery_failed"] == 0 and row2["delivery_success"] == 2 and row2["last_status"] == "success",
      (row1 and {k: row1[k] for k in ("delivery_total", "delivery_success", "delivery_failed", "last_status")},
       row2 and {k: row2[k] for k in ("delivery_total", "delivery_success", "delivery_failed", "last_status")}))

st, fl = api("GET", "/open/webhooks/deliveries", ADMIN, params={"webhook_id": W1, "event": "ping"})
check("F30 投递记录按订阅+事件筛选(ping 两条)",
      st == 200 and len(fl) == 2 and all(x["event"] == "ping" and x["webhook_id"] == W1
                                          and x.get("webhook_name") == "P27主订阅" for x in fl),
      fl if st != 200 else [(x["id"], x["event"]) for x in fl])
w1_deliv_id = fl[0]["id"] if st == 200 and isinstance(fl, list) and fl else None
st, fl2 = api("GET", "/open/webhooks/deliveries", ADMIN, params={"webhook_id": W1, "event": "run.failed"})
check("F31 投递记录按事件筛选(run.failed 共 4 条)",
      st == 200 and len(fl2) == 4 and all(x["event"] == "run.failed" for x in fl2), len(fl2) if st == 200 else fl2)
st, fl3 = api("GET", "/open/webhooks/deliveries", ADMIN, params={"project_id": PID, "status": "failed"})
check("F32 重试后已无失败投递", st == 200 and fl3 == [], fl3)
st, det = api("GET", f"/open/webhooks/deliveries/{dl['id']}", ADMIN)
det_payload = json.loads(det.get("payload", "{}")) if isinstance(det, dict) else {}
check("F33 投递详情含完整报文/接收地址/重试次数",
      st == 200 and det.get("url") == RECV_URL and det.get("attempts") == 2
      and det_payload.get("event") == "defect.created" and det_payload.get("data", {}).get("title") == "P27 重试缺陷",
      det if st != 200 else {"url": det.get("url"), "attempts": det.get("attempts")})
st, body = api("GET", "/open/webhooks/deliveries/99999999", ADMIN)
check("F34 投递记录不存在 404", st == 404, body)
st, body = api("POST", "/open/webhooks/deliveries/99999999/retry", ADMIN)
check("F35 重试不存在的投递 404", st == 404, body)

# ======================================================================
print("\n===== G. 令牌生命周期(过期/吊销/删除) =====")
st, tC = api("POST", "/open/tokens", ADMIN, json={"name": "P27-过期演示", "project_id": PID, "scopes": ["read"]})
TC = tC.get("token", "") if isinstance(tC, dict) else ""
TC_ID = tC.get("id") if isinstance(tC, dict) else None
check("G1 创建用于过期测试的令牌", st == 200 and TC.startswith("tcpat_") and TC_ID, tC)
exe("UPDATE api_tokens SET expires_at = NOW() - INTERVAL 1 DAY WHERE id=:i", i=TC_ID)
st, body = open_call("GET", "/me", TC)
check("G2 过期令牌调用 401(提示已过期)", st == 401 and "过期" in str(body.get("detail", "")), body)
st, tl = api("GET", "/open/tokens", ADMIN)
rowc = next((x for x in tl if x["id"] == TC_ID), None) if isinstance(tl, list) else None
check("G3 列表把过期令牌标为 已过期", rowc is not None and rowc["status"] == "已过期", rowc)

st, rv = api("POST", f"/open/tokens/{TA_ID}/revoke", ADMIN)
check("G4 吊销令牌 200 并记录吊销时间", st == 200 and rv.get("status") == "已吊销" and bool(rv.get("revoked_at")), rv)
st, body = open_call("GET", "/me", TA)
check("G5 吊销后令牌立即失效 401", st == 401 and "吊销" in str(body.get("detail", "")), body)
st, body = api("POST", f"/open/tokens/{TA_ID}/revoke", ADMIN)
check("G6 重复吊销 400", st == 400, body)

st, dt = api("DELETE", f"/open/tokens/{TC_ID}", ADMIN)
check("G7 删除令牌 200", st == 200 and dt.get("ok") is True, dt)
check("G8 删除后库里无该令牌,原明文调用 401",
      one("SELECT COUNT(*) FROM api_tokens WHERE id=:i", i=TC_ID) == 0
      and open_call("GET", "/me", TC)[0] == 401, None)
st, body = api("DELETE", "/open/tokens/99999999", ADMIN)
check("G9 删除不存在的令牌 404", st == 404, body)
st, body = api("POST", "/open/tokens/99999999/revoke", ADMIN)
check("G10 吊销不存在的令牌 404", st == 404, body)
st, body = api("PUT", "/open/webhooks/99999999", ADMIN, json={"name": "x"})
check("G11 编辑不存在的订阅 404", st == 404, body)
st, body = api("POST", "/open/webhooks/99999999/test", ADMIN)
check("G12 测试不存在的订阅 404", st == 404, body)
st, body = api("POST", "/open/webhooks/99999999/rotate-secret", ADMIN)
check("G13 轮换不存在订阅的密钥 404", st == 404, body)
st, _ = open_call("GET", "/projects", TB)
check("G14 其他令牌不受影响", st == 200, st)

# ======================================================================
print("\n===== H. 删除订阅与夹具清理 =====")
st, dd = api("DELETE", f"/open/webhooks/{W1}", ADMIN)
check("H1 删除订阅 200", st == 200 and dd.get("ok") is True, dd)
check("H2 订阅的投递记录随外键级联清除",
      one("SELECT COUNT(*) FROM webhook_deliveries WHERE webhook_id=:w", w=W1) == 0, None)
st, body = api("DELETE", f"/open/webhooks/{W1}", ADMIN)
check("H3 重复删除订阅 404", st == 404, body)
if w1_deliv_id:
    st, body = api("GET", f"/open/webhooks/deliveries/{w1_deliv_id}", ADMIN)
    check("H4 已删订阅的投递详情 404", st == 404, body)
else:
    check("H4 已删订阅的投递详情 404", False, "未取到 W1 投递记录 id")
st, _ = api("DELETE", f"/open/webhooks/{W2}", ADMIN)

cleanup_fixture()
check("H5 夹具项目已删除", one("SELECT COUNT(*) FROM projects WHERE name LIKE :n", n=f"{FIXTURE}%") == 0, None)
check("H6 夹具的令牌/订阅/投递已级联清理",
      one("SELECT COUNT(*) FROM webhook_subscriptions WHERE project_id=:p", p=PID) == 0
      and one("SELECT COUNT(*) FROM webhook_deliveries WHERE project_id=:p", p=PID) == 0
      and one("SELECT COUNT(*) FROM api_tokens WHERE project_id=:p", p=PID) == 0, None)
check("H7 夹具用例/执行记录/缺陷已级联清理",
      one("SELECT COUNT(*) FROM testcases WHERE project_id=:p", p=PID) == 0
      and one("SELECT COUNT(*) FROM testruns WHERE testcase_id IN (:a, :b)", a=T1, b=T2) == 0
      and one("SELECT COUNT(*) FROM defects WHERE project_id=:p", p=PID) == 0, None)
check("H8 临时成员与全局令牌已清理",
      one("SELECT COUNT(*) FROM users WHERE username=:u", u=MEMBER_USER) == 0
      and one("SELECT COUNT(*) FROM api_tokens WHERE name LIKE 'P27%'") == 0
      and one("SELECT COUNT(*) FROM webhook_subscriptions WHERE name LIKE 'P27%'") == 0, None)
check("H9 无孤儿投递记录",
      one("SELECT COUNT(*) FROM webhook_deliveries d LEFT JOIN webhook_subscriptions s ON d.webhook_id=s.id WHERE s.id IS NULL") == 0, None)

print(f"\n===== 结果: 通过 {ok} / 失败 {fail} =====")
sys.exit(0 if fail == 0 else 1)
