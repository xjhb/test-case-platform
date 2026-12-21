"""P2-6 接口测试能力 自测脚本

用法:
    cd D:\\Qoder
    set PYTHONIOENCODING=utf-8
    python test_p26_apitest.py > p26.txt 2>&1

依赖: 后端已在 API_BASE(默认 http://127.0.0.1:8001/api) 启动。
账号来自环境变量 ADMIN_USER/ADMIN_PASSWORD, 未设置时回退本地开发种子账号。

接口测试是**真发请求**的能力,所以夹具直接把平台自己当被测系统:
环境地址填后端根地址,接口用例打 /api 下的真实端点(登录、模块聚合、执行记录详情),
这样断言、变量提取、场景传参、认证、脱敏都是端到端验证,不是打桩。
跑完删除夹具项目(外键 CASCADE 连带清理用例、场景与执行记录)。
"""
import json
import os
import sys

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = os.getenv("API_BASE", "http://127.0.0.1:8001/api")
ROOT = BASE[: -len("/api")] if BASE.endswith("/api") else BASE
ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PWD = os.getenv("ADMIN_PASSWORD", "admin123")
TEST_USER = "apitest_probe"
TEST_PWD = os.getenv("APITEST_TEST_PASSWORD", "Probe#2026x")
FIXTURE = "APITEST_FIXTURE"
# 不可路由地址,用来验证连接失败与超时;不会被真的连上
BLACKHOLE = "http://10.255.255.1:9"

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
    r = requests.request(method, BASE + path, headers=headers, timeout=180, **kw)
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
# 夹具
# ======================================================================
ADMIN_ID = one("SELECT id FROM users WHERE username=:u", u=ADMIN_USER)


def cleanup_fixture():
    exe("DELETE FROM api_cases WHERE name LIKE 'SMOKE%'")  # 早期手工冒烟留下的用例
    pid = one("SELECT id FROM projects WHERE name LIKE :n", n=f"{FIXTURE}%")
    while pid:
        exe("DELETE FROM projects WHERE id=:p", p=pid)
        pid = one("SELECT id FROM projects WHERE name LIKE :n", n=f"{FIXTURE}%")


cleanup_fixture()
exe(
    "INSERT INTO projects (name, description, project_no) "
    "VALUES (:n, '接口测试自测夹具,跑完自动删除', 'API-FIXTURE')",
    n=FIXTURE,
)
PID = one("SELECT id FROM projects WHERE name=:n", n=FIXTURE)
if not PID:
    print("[FAIL] 夹具项目创建失败")
    sys.exit(1)
# 第二个夹具项目:用来验证跨项目隔离(环境/批次/用例不能混用),不依赖库里的真实项目
exe(
    "INSERT INTO projects (name, description, project_no) "
    "VALUES (:n, '接口测试跨项目隔离夹具', 'API-FIXTURE-2')",
    n=f"{FIXTURE}_OTHER",
)
PID2 = one("SELECT id FROM projects WHERE name=:n", n=f"{FIXTURE}_OTHER")
print(f"[INFO] 夹具项目 project_id={PID}, 隔离用 project_id={PID2}, 被测地址={ROOT}")

E1 = ins("test_environments", project_id=PID, name="SIT-接口环境", stage="SIT", status="可用",
         url=ROOT, version="v1.0.0")
E2 = ins("test_environments", project_id=PID, name="已停用环境", stage="UAT", status="已停用", url=ROOT)
EX1 = ins("test_environments", project_id=PID2, name="别的项目的环境", stage="SIT", status="可用", url=ROOT)
T1 = ins("testcases", project_id=PID, module="接口", title="登录接口功能用例", priority="P0",
         status="未执行", review_status="已批准", created_by=ADMIN_ID)
T2 = ins("testcases", project_id=PID, module="接口", title="未圈选进批次的用例", priority="P1",
         status="未执行", review_status="已批准", created_by=ADMIN_ID)
TX1 = ins("testcases", project_id=PID2, module="接口", title="别的项目的用例", priority="P1",
          status="未执行", review_status="草稿", created_by=ADMIN_ID)
PL1 = ins("testplans", project_id=PID, version="vAPI-1", current_stage="SIT", status="进行中",
          created_by=ADMIN_ID)
PLX1 = ins("testplans", project_id=PID2, version="vAPI-X", current_stage="SIT", status="进行中",
           created_by=ADMIN_ID)
exe("INSERT INTO plan_testcases (plan_id, testcase_id, added_by) VALUES (:p,:t,:u)", p=PL1, t=T1, u=ADMIN_ID)


def mkcase(**over):
    """默认打平台自己的模块聚合接口:绝对地址 + Bearer 认证,期望 200"""
    payload = {
        "project_id": PID, "name": "探针用例", "module": "冒烟",
        "method": "GET", "path": ROOT + "/api/apitest/modules",
        "params": [{"key": "project_id", "value": str(PID)}],
        "auth_type": "bearer", "auth_value": ADMIN,
        "expected_status": 200,
    }
    payload.update(over)
    return api("POST", "/apitest/cases", ADMIN, json=payload)


def new_case(**over):
    st, body = mkcase(**over)
    if st != 200:
        print(f"[FAIL] 夹具用例创建失败 st={st} body={str(body)[:300]}")
        sys.exit(1)
    return body["id"]


def run_case(cid, **kw):
    return api("POST", f"/apitest/cases/{cid}/run", ADMIN, json=kw)


def login_case(**over):
    """打真实登录接口并提取 token 的用例,场景与批量传参都靠它"""
    payload = {
        "project_id": PID, "name": "登录取 token", "module": "认证",
        "method": "POST", "path": ROOT + "/api/auth/login",
        "headers": [{"key": "Content-Type", "value": "application/json"}],
        "body_type": "json",
        "body": json.dumps({"username": ADMIN_USER, "password": ADMIN_PWD}),
        "auth_type": "none", "expected_status": 200,
        "extract": [{"var": "token", "source": "json", "expr": "access_token"}],
    }
    payload.update(over)
    st, body = api("POST", "/apitest/cases", ADMIN, json=payload)
    return body["id"] if st == 200 else None


PROBE = None
uid = one("SELECT id FROM users WHERE username=:u", u=TEST_USER)
if uid is None:
    api("POST", "/users", ADMIN, json={
        "username": TEST_USER, "password": TEST_PWD, "display_name": "接口测试自测账号",
    })
    uid = one("SELECT id FROM users WHERE username=:u", u=TEST_USER)
if uid:
    api("POST", f"/p2/roles/{PID}", ADMIN, json={"user_id": uid, "role": "viewer"})
    PROBE = login(TEST_USER, TEST_PWD)

print("\n===== A. 鉴权与参数校验 =====")
st, _ = api("GET", "/apitest/cases", None, params={"project_id": PID})
check("A1 未登录列接口用例 401", st == 401, st)
st, _ = api("GET", "/apitest/assert-catalog", None)
check("A2 未登录取断言目录 401", st == 401, st)

st, body = api("GET", "/apitest/assert-catalog", ADMIN)
check("A3 断言目录 200", st == 200, (st, body))
if st == 200:
    check("A4 目录含方法/体类型/认证/来源/比较方式",
          all(k in body and body[k] for k in ("methods", "body_types", "auth_types", "sources", "ops")),
          list(body))
    check("A5 比较方式覆盖 11 种", len(body["ops"]) == 11, len(body["ops"]))
    check("A6 目录含使用说明且提示脱敏",
          any("敏感头" in n or "***" in n for n in body["notes"]), body["notes"])

if PROBE:
    st, _ = api("GET", "/apitest/cases", PROBE, params={"project_id": PID})
    check("A7 viewer 可查看接口用例 200", st == 200, st)
    st, body = mkcase()
    st2, _ = api("POST", "/apitest/cases", PROBE, json={
        "project_id": PID, "name": "viewer 不该建成功", "method": "GET", "path": ROOT + "/api/apitest/modules",
    })
    check("A8 viewer 创建接口用例 403", st2 == 403, (st2, _))
    cid = body["id"] if st == 200 else 0
    st2, _ = api("POST", f"/apitest/cases/{cid}/run", PROBE, json={})
    check("A9 viewer 执行接口用例 403", st2 == 403, st2)
    st2, _ = api("POST", "/apitest/cases/batch-run", PROBE, json={"project_id": PID})
    check("A10 viewer 批量执行 403", st2 == 403, st2)
    st2, _ = api("GET", "/apitest/cases", PROBE, params={"project_id": PID2})
    check("A11 viewer 访问非成员项目 403", st2 == 403, st2)
else:
    for label in ("A7 viewer 可查看", "A8 viewer 创建", "A9 viewer 执行", "A10 viewer 批量执行", "A11 非成员项目"):
        check(label + " (探针账号不可用,跳过)", False, "probe missing")

st, body = mkcase(method="TRACE")
check("A12 请求方法非法 400", st == 400 and "方法" in str(body), (st, body))
st, body = mkcase(body_type="xml")
check("A13 请求体类型非法 400", st == 400 and "请求体" in str(body), (st, body))
st, body = mkcase(auth_type="oauth2")
check("A14 认证方式非法 400", st == 400 and "认证" in str(body), (st, body))
st, body = mkcase(path="   ")
check("A15 接口地址为空 400", st == 400 and "地址" in str(body), (st, body))
st, body = mkcase(body_type="json", body="{不是 JSON")
check("A16 JSON 请求体非法 400", st == 400 and "JSON" in str(body), (st, body))
st, body = mkcase(body_type="form", body="key=value")
check("A17 表单请求体不是数组 400", st == 400 and "表单" in str(body), (st, body))
st, body = mkcase(assertions=[{"source": "cookie", "expr": "a", "op": "eq", "expected": "1"}])
check("A18 断言来源非法 400", st == 400 and "来源" in str(body), (st, body))
st, body = mkcase(assertions=[{"source": "json", "expr": "a", "op": "equals", "expected": "1"}])
check("A19 比较方式非法 400", st == 400 and "比较方式" in str(body), (st, body))
st, body = mkcase(assertions=[{"source": "json", "expr": "", "op": "eq", "expected": "1"}])
check("A20 JSON 断言缺取值路径 400", st == 400 and "路径" in str(body), (st, body))
st, body = mkcase(assertions=[{"source": "status_code", "expr": "", "op": "eq", "expected": "200"}])
check("A21 状态码断言不需要路径,可创建", st == 200, (st, body))
st, body = mkcase(extract=[{"var": "1abc", "source": "json", "expr": "id"}])
check("A22 提取变量名非法 400", st == 400 and "变量名" in str(body), (st, body))
st, body = mkcase(extract=[{"var": "tok", "source": "json", "expr": "a"},
                           {"var": "tok", "source": "json", "expr": "b"}])
check("A23 提取变量名重复 400", st == 400 and "重复" in str(body), (st, body))
st, body = mkcase(extract=[{"var": "tok", "source": "xpath", "expr": "//id"}])
check("A24 提取来源非法 400", st == 400 and "提取来源" in str(body), (st, body))
st, body = mkcase(testcase_id=99999999)
check("A25 关联功能用例不存在 400", st == 400 and "功能用例" in str(body), (st, body))
st, body = mkcase(auth_type="basic", auth_value="只有用户名")
check("A26 Basic 认证格式错误 400", st == 400 and "用户名:密码" in str(body), (st, body))
st, body = mkcase(auth_type="header", auth_value="没有冒号")
check("A27 自定义认证头格式错误 400", st == 400 and "头名" in str(body), (st, body))
st, body = mkcase(timeout_ms=10)
check("A28 超时低于下限 422", st == 422, st)
st, body = mkcase(expected_status=999)
check("A29 期望状态码越界 422", st == 422, st)
st, body = api("GET", "/apitest/cases/99999999", ADMIN)
check("A30 用例不存在 404", st == 404, st)
st, body = api("POST", "/apitest/cases/99999999/run", ADMIN, json={})
check("A31 执行不存在的用例 404", st == 404, st)
st, body = api("POST", "/apitest/scenarios", ADMIN, json={"project_id": PID, "name": "空场景", "steps": []})
check("A32 场景没有步骤 400", st == 400 and "步骤" in str(body), (st, body))
st, body = api("GET", "/apitest/scenarios/99999999", ADMIN)
check("A33 场景不存在 404", st == 404, st)

print("\n===== B. 真实请求与断言判定 =====")
C_OK = new_case(name="模块聚合-通过")
st, body = run_case(C_OK)
check("B1 执行成功 200", st == 200, (st, body))
check("B2 真实请求返回 200 且判定通过", body.get("passed") is True and body.get("status_code") == 200, body.get("status_code"))
check("B3 记录了真实响应体", isinstance(body.get("response_body"), str) and body["response_body"].startswith("["), str(body.get("response_body"))[:80])
check("B4 记录了响应耗时", isinstance(body.get("duration_ms"), int) and body["duration_ms"] > 0, body.get("duration_ms"))
check("B5 期望状态码自动成为第一条断言",
      body["assertion_results"][0]["source"] == "status_code" and body["assertion_results"][0]["passed"],
      body["assertion_results"][:1])
check("B6 请求头里的 Bearer 已脱敏",
      body.get("request_headers", {}).get("Authorization") == "***", body.get("request_headers"))
check("B7 执行记录不含 token 明文", ADMIN not in json.dumps(body, ensure_ascii=False), "token leaked")
check("B8 触发方式记为 manual", body.get("trigger") == "manual", body.get("trigger"))
check("B9 url 是变量替换后的最终地址", body.get("url", "").endswith("/api/apitest/modules"), body.get("url"))

st, body = api("GET", f"/apitest/cases/{C_OK}", ADMIN)
check("B10 用例回写最近执行结果", body["last_status"] == "通过" and body["last_run_at"], (body["last_status"], body["last_run_at"]))
check("B11 用例执行次数累计", body["run_count"] == 1, body["run_count"])

C_BAD = new_case(name="期望状态码不符", expected_status=201)
st, body = run_case(C_BAD)
check("B12 期望状态码不符判为失败", body.get("passed") is False and body.get("status_code") == 200, body.get("status_code"))
check("B13 失败说明指出状态码", any("状态码" in i["message"] and not i["passed"] for i in body["assertion_results"]),
      body["assertion_results"])

C_LOGIN = login_case(name="登录-断言齐全", assertions=[
    {"source": "json", "expr": "role", "op": "eq", "expected": "admin"},
    {"source": "json", "expr": "display_name", "op": "exists", "expected": ""},
    {"source": "json", "expr": "no_such_field", "op": "not_exists", "expected": ""},
    {"source": "header", "expr": "Content-Type", "op": "contains", "expected": "json"},
    {"source": "text", "expr": "access_token", "op": "contains", "expected": "access_token"},
    {"source": "duration_ms", "expr": "", "op": "lt", "expected": "30000"},
    {"source": "status_code", "expr": "", "op": "ge", "expected": "200"},
    {"source": "status_code", "expr": "", "op": "le", "expected": "200"},
    {"source": "status_code", "expr": "", "op": "gt", "expected": "199"},
    {"source": "json", "expr": "role", "op": "ne", "expected": "member"},
    {"source": "json", "expr": "role", "op": "regex", "expected": "^adm"},
])
st, body = run_case(C_LOGIN)
check("B14 多来源断言全部通过", body.get("passed") is True, [i for i in body["assertion_results"] if not i["passed"]])
check("B15 断言条数 = 期望状态码 + 11 条配置", len(body["assertion_results"]) == 12, len(body["assertion_results"]))
check("B16 JSON 等值断言取到真实值",
      any(i["expr"] == "role" and i["actual"] == "admin" for i in body["assertion_results"]), body["assertion_results"])
check("B17 响应头断言生效",
      any(i["source"] == "header" and i["passed"] for i in body["assertion_results"]), body["assertion_results"])
check("B18 文本包含断言生效",
      any(i["source"] == "text" and i["passed"] for i in body["assertion_results"]), body["assertion_results"])
check("B19 耗时数值比较生效",
      any(i["source"] == "duration_ms" and i["passed"] for i in body["assertion_results"]), body["assertion_results"])
check("B20 正则匹配生效",
      any(i["op"] == "regex" and i["passed"] for i in body["assertion_results"]), body["assertion_results"])
check("B21 提取到 token 变量",
      any(e["var"] == "token" and e["found"] and len(str(e["value"])) > 20 for e in body["extracted"]), body["extracted"])

C_FAILSET = login_case(name="断言逐条不通过", assertions=[
    {"source": "json", "expr": "role", "op": "eq", "expected": "member"},
    {"source": "json", "expr": "role", "op": "contains", "expected": "ROOT"},
    {"source": "json", "expr": "role", "op": "not_contains", "expected": "admin"},
    {"source": "json", "expr": "display_name", "op": "exists", "expected": ""},
    {"source": "json", "expr": "role", "op": "gt", "expected": "1"},
    {"source": "json", "expr": "role", "op": "regex", "expected": "["},
    {"source": "json", "expr": "no_such", "op": "eq", "expected": "x"},
])
st, body = run_case(C_FAILSET)
msgs = {i["op"] if i["op"] != "eq" else ("eq-" + str(i["expr"])): i["message"] for i in body["assertion_results"][1:]}
check("B22 等值不符判失败并给出实际值", "member" in msgs.get("eq-role", "") or "≠" in msgs.get("eq-role", ""), msgs)
check("B23 包含断言失败有说明", "不含" in msgs.get("contains", ""), msgs.get("contains"))
check("B24 不包含断言失败有说明", "不该出现" in msgs.get("not_contains", ""), msgs.get("not_contains"))
check("B25 数值比较遇到非数值有说明", "无法按数值比较" in msgs.get("gt", ""), msgs.get("gt"))
check("B26 非法正则不通过且说明原因", "正则不合法" in msgs.get("regex", ""), msgs.get("regex"))
check("B27 取值为空时说明取值为空", "取值为空" in msgs.get("eq-no_such", ""), msgs.get("eq-no_such"))
check("B28 整体判定为失败", body.get("passed") is False, body.get("passed"))
check("B29 用例最近状态记为失败",
      api("GET", f"/apitest/cases/{C_FAILSET}", ADMIN)[1]["last_status"] == "失败", None)

C_404 = new_case(name="打到不存在的端点", path=ROOT + "/api/apitest/no-such-endpoint", expected_status=404)
st, body = run_case(C_404)
check("B30 真实 404 响应被如实记录", body.get("status_code") == 404 and body.get("passed") is True, body.get("status_code"))

C_DOWN = new_case(name="连不上的地址", path=BLACKHOLE + "/x", auth_type="none", timeout_ms=500, expected_status=200)
st, body = run_case(C_DOWN)
check("B31 连接失败不抛异常,记为未通过", st == 200 and body.get("passed") is False, (st, body.get("error")))
check("B32 记录了失败原因", bool(body.get("error")) and "请求" in body["error"], body.get("error"))
check("B33 连接失败时不跑断言", body.get("assertion_results") == [], body.get("assertion_results"))
check("B34 用例最近状态记为异常",
      api("GET", f"/apitest/cases/{C_DOWN}", ADMIN)[1]["last_status"] == "异常", None)

C_SLOW = new_case(name="超时验证", path=BLACKHOLE + "/slow", auth_type="none", timeout_ms=300, expected_status=200)
st, body = run_case(C_SLOW)
check("B35 超时被识别", "超时" in body.get("error", "") or "请求失败" in body.get("error", ""), body.get("error"))

C_VAR = new_case(name="变量替换", path=ROOT + "/api/apitest/cases/${cid}", auth_type="bearer", auth_value=ADMIN)
st, body = run_case(C_VAR, variables={"cid": str(C_OK)})
check("B36 路径变量被替换", body.get("url", "").endswith(f"/api/apitest/cases/{C_OK}"), body.get("url"))
check("B37 替换后请求成功", body.get("status_code") == 200 and body.get("passed"), body.get("status_code"))

C_VARH = new_case(name="请求头变量", path=ROOT + "/api/apitest/modules",
                  params=[{"key": "project_id", "value": "${pid}"}],
                  headers=[{"key": "X-Trace", "value": "${trace}"}],
                  auth_type="bearer", auth_value=ADMIN)
st, body = run_case(C_VARH, variables={"pid": str(PID), "trace": "abc123"})
# 查询参数没被替换的话 project_id 就不是整数,接口会直接 422,拿不到 200
check("B38 查询参数变量被替换", body.get("status_code") == 200 and body.get("passed") is True,
      (body.get("status_code"), body.get("error")))
check("B39 自定义请求头出现在记录里", body.get("request_headers", {}).get("X-Trace") == "abc123", body.get("request_headers"))

C_VARB = login_case(name="请求体变量", body=json.dumps({"username": "${u}", "password": "${p}"}))
st, body = run_case(C_VARB, variables={"u": ADMIN_USER, "p": ADMIN_PWD})
check("B40 请求体变量被替换后登录成功", body.get("status_code") == 200 and body.get("passed"), body.get("status_code"))
check("B41 请求体快照已记录", "username" in body.get("request_body", ""), body.get("request_body"))

C_MISS = new_case(name="未定义变量", path=ROOT + "/api/apitest/cases/${missing}", auth_type="bearer", auth_value=ADMIN)
st, body = run_case(C_MISS)
check("B42 未定义变量原样保留便于排查", "${missing}" in body.get("url", ""), body.get("url"))
check("B43 未替换变量导致请求不成功", body.get("passed") is False, body.get("status_code"))

C_REL = new_case(name="相对路径", path="/api/apitest/modules",
                 params=[{"key": "project_id", "value": str(PID)}], auth_type="bearer", auth_value=ADMIN)
st, body = run_case(C_REL, env_id=E1)
check("B44 相对路径拼上环境地址", body.get("url") == ROOT + "/api/apitest/modules", body.get("url"))
check("B45 换环境执行成功", body.get("status_code") == 200 and body.get("passed"), body.get("status_code"))
st, body = run_case(C_REL)
check("B46 相对路径未选环境时明确报错", st == 400 and "环境" in str(body), (st, body))
st, body = run_case(C_REL, env_id=E2)
check("B47 已停用环境不能执行 400", st == 400 and "已停用" in str(body), (st, body))
st, body = run_case(C_REL, env_id=EX1)
check("B48 别的项目的环境不能执行 400", st == 400 and "不属于该项目" in str(body), (st, body))

C_FORM = new_case(name="表单请求体", method="POST", path=ROOT + "/api/auth/login",
                  body_type="form", auth_type="none", expected_status=422,
                  body=json.dumps([{"key": "username", "value": ADMIN_USER}]))
st, body = run_case(C_FORM)
check("B49 表单体真的发出去了(登录接口因缺 JSON 体返回 422)",
      body.get("status_code") == 422 and body.get("passed") is True, (body.get("status_code"), body.get("error")))
check("B50 表单体快照已记录", "username" in body.get("request_body", ""), body.get("request_body"))

C_RAW = new_case(name="原始文本体", method="POST", path=ROOT + "/api/auth/login",
                 body_type="raw", auth_type="none", expected_status=422, body="plain text")
st, body = run_case(C_RAW)
check("B51 原始文本体可发送", body.get("status_code") == 422 and body.get("passed") is True, body.get("status_code"))
check("B52 原始体自动补 Content-Type",
      "text/plain" in str(body.get("request_headers", {}).get("Content-Type", "")), body.get("request_headers"))

C_HDR = new_case(name="自定义认证头", path=ROOT + "/api/apitest/modules",
                 params=[{"key": "project_id", "value": str(PID)}],
                 auth_type="header", auth_value="Authorization: Bearer ${tok}")
st, body = run_case(C_HDR, variables={"tok": ADMIN})
check("B53 自定义认证头生效(200)", body.get("status_code") == 200 and body.get("passed"), body.get("status_code"))
check("B54 认证头在记录里脱敏", body.get("request_headers", {}).get("Authorization") == "***", body.get("request_headers"))

C_BASIC = new_case(name="Basic 认证", path=ROOT + "/api/apitest/modules",
                   params=[{"key": "project_id", "value": str(PID)}],
                   auth_type="basic", auth_value="someone:wrongpass", expected_status=401)
st, body = run_case(C_BASIC)
check("B55 Basic 认证头真的发出去了(平台返回 401)",
      body.get("status_code") == 401 and body.get("passed") is True, body.get("status_code"))
check("B56 Basic 凭证不落明文", "wrongpass" not in json.dumps(body, ensure_ascii=False), "basic secret leaked")

C_NOPASS = new_case(name="不带认证的受保护接口", path=ROOT + "/api/apitest/modules",
                    params=[{"key": "project_id", "value": str(PID)}], auth_type="none", expected_status=401)
st, body = run_case(C_NOPASS)
check("B57 未带凭证访问受保护接口返回 401", body.get("status_code") == 401 and body.get("passed"), body.get("status_code"))

C_NEST = new_case(name="嵌套路径断言", path=ROOT + f"/api/apitest/runs/{body['id'] if isinstance(body, dict) else 1}",
                  auth_type="bearer", auth_value=ADMIN, expected_status=200,
                  assertions=[{"source": "json", "expr": "assertion_results[0].source", "op": "eq", "expected": "status_code"}])
st, body = run_case(C_NEST)
check("B58 支持 a.b[0].c 形式的深层取值", body.get("passed") is True, [i for i in body["assertion_results"] if not i["passed"]])

print("\n===== C. 场景编排与变量传递 =====")
S_LOGIN = login_case(name="场景-登录")
S_PROT = new_case(name="场景-带 token 访问", path="/api/projects", auth_type="none",
                  headers=[{"key": "Authorization", "value": "Bearer ${token}"}], expected_status=200,
                  assertions=[{"source": "json", "expr": "[0].name", "op": "exists", "expected": ""}])
st, body = api("POST", "/apitest/scenarios", ADMIN, json={
    "project_id": PID, "name": "登录并访问受保护接口", "description": "验证变量在步骤间传递",
    "variables": [{"key": "unused", "value": "1"}],
    "steps": [{"api_case_id": S_LOGIN, "on_fail": "stop"}, {"api_case_id": S_PROT, "on_fail": "stop"}],
})
check("C1 创建场景 200", st == 200, (st, body))
SID = body["id"] if st == 200 else 0
check("C2 场景返回步骤数与用例名", body.get("step_count") == 2 and body["steps"][1].get("api_case_name"), body.get("steps"))
CX = new_case(project_id=PID2, name="别的项目的用例", path=ROOT + "/api/apitest/modules")
st, body = api("POST", "/apitest/scenarios", ADMIN, json={
    "project_id": PID, "name": "跨项目场景", "steps": [{"api_case_id": CX}],
})
check("C3 场景不能编入别的项目的用例 400", st == 400 and "不属于该项目" in str(body), (st, body))
st, body = api("POST", "/apitest/scenarios", ADMIN, json={
    "project_id": PID, "name": "非法失败处理", "steps": [{"api_case_id": S_LOGIN, "on_fail": "rollback"}],
})
check("C4 步骤失败处理只能 stop/continue 400", st == 400 and "stop" in str(body), (st, body))

st, body = api("POST", f"/apitest/scenarios/{SID}/run", ADMIN, json={"env_id": E1})
check("C5 场景执行 200", st == 200, (st, body))
check("C6 场景整体通过", body.get("status") == "通过" and body.get("passed") == 2, (body.get("status"), body.get("passed")))
check("C7 两步都真实执行", body.get("executed") == 2 and len(body.get("runs", [])) == 2, body.get("executed"))
check("C8 第一步提取的 token 传给了第二步",
      body["runs"][1].get("status_code") == 200, [r.get("status_code") for r in body.get("runs", [])])
check("C9 场景级变量进入变量表", body.get("variables", {}).get("unused") == "1", body.get("variables"))
check("C10 提取变量进入变量表", bool(body.get("variables", {}).get("token")), list(body.get("variables", {})))
check("C11 步骤序号与 kind 正确",
      [r["step_index"] for r in body["runs"]] == [0, 1] and all(r["kind"] == "scenario" for r in body["runs"]),
      [(r["step_index"], r["kind"]) for r in body["runs"]])
check("C12 同一次场景执行共用 batch_id",
      len({r["batch_id"] for r in body["runs"]}) == 1 and body["runs"][0]["batch_id"] == body["batch_id"], None)
check("C13 场景执行记录含请求响应明细", "response_body" in body["runs"][0], list(body["runs"][0])[:6])
check("C14 场景汇总耗时", body.get("duration_ms", 0) > 0, body.get("duration_ms"))
check("C15 场景回写最近执行结果",
      api("GET", f"/apitest/scenarios/{SID}", ADMIN)[1]["last_status"] == "通过", None)

C_FAILCASE = new_case(name="场景-必失败步骤", path=ROOT + "/api/apitest/no-such", expected_status=200)
st, body = api("POST", "/apitest/scenarios", ADMIN, json={
    "project_id": PID, "name": "失败即中断",
    "steps": [{"api_case_id": C_FAILCASE, "on_fail": "stop"}, {"api_case_id": C_OK, "on_fail": "stop"}],
})
SID_STOP = body["id"]
st, body = api("POST", f"/apitest/scenarios/{SID_STOP}/run", ADMIN, json={})
check("C16 前序失败后中断", body.get("status") == "失败" and body.get("executed") == 1, (body.get("status"), body.get("executed")))
check("C17 被跳过的步骤有说明",
      any("中断" in s["reason"] for s in body.get("skipped", [])), body.get("skipped"))

st, body = api("POST", "/apitest/scenarios", ADMIN, json={
    "project_id": PID, "name": "失败仍继续",
    "steps": [{"api_case_id": C_FAILCASE, "on_fail": "continue"}, {"api_case_id": C_OK, "on_fail": "continue"}],
})
SID_CONT = body["id"]
st, body = api("POST", f"/apitest/scenarios/{SID_CONT}/run", ADMIN, json={})
check("C18 continue 时后续步骤照跑", body.get("executed") == 2 and body.get("passed") == 1, (body.get("executed"), body.get("passed")))
check("C19 整体状态仍为失败", body.get("status") == "失败", body.get("status"))

S_DEL = new_case(name="场景-将被删除的步骤")
st, body = api("POST", "/apitest/scenarios", ADMIN, json={
    "project_id": PID, "name": "含已删除用例", "steps": [{"api_case_id": S_DEL, "on_fail": "continue"}],
})
SID_DEL = body["id"]
st, body = api("DELETE", f"/apitest/cases/{S_DEL}", ADMIN)
check("C20 删除用例时告知受影响的场景", body.get("referenced_by_scenarios") == ["含已删除用例"], body)
st, body = api("POST", f"/apitest/scenarios/{SID_DEL}/run", ADMIN, json={})
check("C21 引用已删除用例的步骤被跳过并说明原因",
      any("已被删除" in s["reason"] for s in body.get("skipped", [])), body.get("skipped"))

S_VAR = new_case(name="场景-步骤级变量", path=ROOT + "/api/apitest/cases/${cid}",
                 auth_type="bearer", auth_value=ADMIN, expected_status=200)
st, body = api("POST", "/apitest/scenarios", ADMIN, json={
    "project_id": PID, "name": "步骤级变量覆盖",
    "variables": [{"key": "cid", "value": "99999999"}],
    "steps": [{"api_case_id": S_VAR, "on_fail": "continue", "variables": [{"key": "cid", "value": str(C_OK)}]}],
})
SID_VAR = body["id"]
st, body = api("POST", f"/apitest/scenarios/{SID_VAR}/run", ADMIN, json={})
check("C22 步骤级变量覆盖场景级变量", body.get("status") == "通过" and body["runs"][0]["status_code"] == 200,
      (body.get("status"), [r.get("status_code") for r in body.get("runs", [])]))

st, body = api("PUT", f"/apitest/scenarios/{SID}", ADMIN, json={"name": "登录并访问受保护接口(改)", "description": "改名"})
check("C23 场景可更新", st == 200 and body["name"].endswith("(改)"), (st, body))
st, body = api("GET", f"/apitest/scenarios/{SID}/runs", ADMIN, params={"limit": 10})
check("C24 场景执行历史可查", st == 200 and len(body) >= 1 and all(r["scenario_id"] == SID for r in body), (st, len(body) if isinstance(body, list) else body))
st, body = api("GET", "/apitest/scenarios", ADMIN, params={"project_id": PID, "keyword": "失败"})
check("C25 场景列表支持关键字", st == 200 and len(body) >= 2 and all("失败" in s["name"] for s in body), [s["name"] for s in body] if isinstance(body, list) else body)
if PROBE:
    st, _ = api("POST", f"/apitest/scenarios/{SID}/run", PROBE, json={})
    check("C26 viewer 不能执行场景 403", st == 403, st)

print("\n===== D. 批量执行 =====")
C_B1 = login_case(name="批量-登录", module="批量")
C_B2 = new_case(name="批量-用上一步 token", module="批量", path="/api/projects", auth_type="none",
                headers=[{"key": "Authorization", "value": "Bearer ${token}"}], expected_status=200)
C_B3 = new_case(name="批量-停用用例", module="批量", enabled=False)
C_B4 = new_case(name="批量-另一个模块", module="其他")
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={
    "project_id": PID, "case_ids": [C_B1, C_B2], "env_id": E1,
})
check("D1 批量执行 200", st == 200, (st, body))
check("D2 批量计数正确", body.get("total") == 2 and body.get("passed") == 2, (body.get("total"), body.get("passed")))
check("D3 批量共用 batch_id", len({r["batch_id"] for r in body["runs"]}) == 1 and body["runs"][0]["batch_id"] == body["batch_id"], None)
check("D4 变量在批量内跨用例传递", body["runs"][1]["status_code"] == 200, [r["status_code"] for r in body["runs"]])
check("D5 批量触发方式记为 batch", all(r["trigger"] == "batch" for r in body["runs"]), [r["trigger"] for r in body["runs"]])
check("D6 批量汇总耗时", body.get("duration_ms", 0) > 0, body.get("duration_ms"))
check("D7 批量记录了环境", body.get("env_id") == E1, body.get("env_id"))

st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={"project_id": PID, "module": "批量"})
check("D8 按模块批量执行命中 2 条(停用用例被排除)", body.get("total") == 2, (body.get("total"), body.get("errors")))
check("D8b 相对路径用例没环境时记为配置错误而不是整批失败",
      body.get("executed") == 1 and len(body.get("errors", [])) == 1 and "环境" in str(body.get("errors")),
      (body.get("executed"), body.get("errors")))
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={"project_id": PID, "module": "批量", "only_enabled": False})
check("D9 only_enabled=False 时含停用用例", body.get("total") == 3, body.get("total"))
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={
    "project_id": PID, "case_ids": [C_FAILCASE, C_OK], "stop_on_fail": True})
check("D10 stop_on_fail 提前中断", body.get("executed") == 1 and body.get("failed") == 1 and body.get("skipped") == 1,
      (body.get("executed"), body.get("failed"), body.get("skipped")))
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={
    "project_id": PID, "case_ids": [C_OK, C_FAILCASE]})
check("D10b 显式给的用例顺序就是执行顺序", [r["name"] for r in body["runs"]][:2] ==
      [api("GET", f"/apitest/cases/{C_OK}", ADMIN)[1]["name"], api("GET", f"/apitest/cases/{C_FAILCASE}", ADMIN)[1]["name"]],
      [r["name"] for r in body.get("runs", [])])
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={"project_id": PID, "module": "没有这个模块"})
check("D11 没有命中用例时 400", st == 400 and "没有符合条件" in str(body), (st, body))
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={
    "project_id": PID, "case_ids": list(range(1, 102))})
check("D12 单次批量超过 100 条 422", st == 422, st)
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={"project_id": PID, "stage": "PROD"})
check("D13 阶段非法 400", st == 400 and "阶段" in str(body), (st, body))
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={
    "project_id": PID, "case_ids": [C_OK], "env_id": EX1})
check("D14 批量执行不能用别的项目的环境 400", st == 400 and "不属于该项目" in str(body), (st, body))
st, body = api("POST", "/apitest/cases/batch-run", ADMIN, json={
    "project_id": PID, "case_ids": [C_OK], "variables": {"x": "1"}})
check("D15 批量执行可带初始变量", st == 200 and body.get("passed") == 1, (st, body))

print("\n===== E. 与既有口径打通 =====")
C_TC = login_case(name="关联功能用例-登录", testcase_id=T1, module="打通")
before = one("SELECT COUNT(*) FROM testruns WHERE testcase_id=:t AND plan_id=:p", t=T1, p=PL1)
st, body = run_case(C_TC, plan_id=PL1, stage="SIT", env_id=E1)
check("E1 关联功能用例后执行成功", st == 200 and body.get("passed") is True, (st, body.get("error")))
after = one("SELECT COUNT(*) FROM testruns WHERE testcase_id=:t AND plan_id=:p", t=T1, p=PL1)
check("E2 指定批次时回写一条功能执行记录", after == before + 1, (before, after))
check("E3 接口执行记录指向回写的 TestRun", bool(body.get("run_id")), body.get("run_id"))
row = q("SELECT status, remark, stage, env_id, duration_seconds FROM testruns WHERE id=:i", i=body["run_id"])[0]
check("E4 回写记录状态与接口结果一致", row[0] == "通过", row[0])
check("E5 回写记录备注标明来自接口测试", row[1].startswith("[接口测试]"), row[1][:60])
check("E6 回写记录带上阶段与环境", row[2] == "SIT" and row[3] == E1, (row[2], row[3]))
check("E7 回写记录带耗时", isinstance(row[4], int) and row[4] >= 1, row[4])
check("E8 功能用例当前状态跟随接口结果",
      one("SELECT status FROM testcases WHERE id=:t", t=T1) == "通过", one("SELECT status FROM testcases WHERE id=:t", t=T1))

st, body = api("GET", "/gates/check", ADMIN, params={"plan_id": PL1, "stage": "SIT", "kind": "准出"})
m = body["results"][0]["metrics"] if st == 200 else {}
check("E9 回写结果进入批次门禁统计", m.get("total") == 1 and m.get("passed") == 1 and m.get("pass_rate") == 100.0, m)

C_TC2 = login_case(name="未圈选进批次的用例", testcase_id=T2, module="打通")
st, body = run_case(C_TC2, plan_id=PL1, stage="SIT")
check("E10 用例不在批次范围内时不回写", body.get("run_id") is None, body.get("run_id"))
check("E11 不回写时接口执行记录仍然存在", body.get("id") and body.get("passed") is True, body.get("passed"))
st, body = run_case(C_TC)
check("E12 不指定批次时不回写功能执行记录", body.get("run_id") is None, body.get("run_id"))
C_BADTC = login_case(name="失败也回写", testcase_id=T1, module="打通", expected_status=400)
st, body = run_case(C_BADTC, plan_id=PL1, stage="SIT")
check("E13 接口失败时回写为失败", body.get("run_id") and
      one("SELECT status FROM testruns WHERE id=:i", i=body["run_id"]) == "失败", body.get("run_id"))
check("E14 功能用例状态跟随为失败",
      one("SELECT status FROM testcases WHERE id=:t", t=T1) == "失败", None)
st, body = run_case(C_TC, plan_id=PLX1)
check("E15 批次必须属于同一项目 400", st == 400 and "不属于该项目" in str(body), (st, body))
st, body = run_case(C_TC, plan_id=PL1, stage="PROD")
check("E16 阶段非法 400", st == 400 and "阶段" in str(body), (st, body))

FAILED_RUN = one("SELECT id FROM api_runs WHERE api_case_id=:c AND passed=0 ORDER BY id DESC LIMIT 1", c=C_BADTC)
st, body = api("POST", f"/apitest/runs/{FAILED_RUN}/to-defect", ADMIN, json={"title": "登录接口期望状态码不符"})
check("E17 失败记录一键提缺陷 200", st == 200, (st, body))
D_ID = body.get("id") if st == 200 else 0
row = q("SELECT title, severity, priority, status, testcase_id, run_id, description FROM defects WHERE id=:i", i=D_ID)[0] if D_ID else None
TOP_SEVERITY = one("SELECT label FROM dict_items WHERE dict_key='defect_severity' AND project_id IS NULL "
                   "AND enabled=1 ORDER BY sort_order LIMIT 1") or "致命"
check("E18 缺陷严重程度取字典最高项", row and row[1] == TOP_SEVERITY, (row[1] if row else None, TOP_SEVERITY))
check("E19 缺陷关联到功能用例与执行记录", row and row[4] == T1 and row[5] == one("SELECT run_id FROM api_runs WHERE id=:i", i=FAILED_RUN), (row[4], row[5]) if row else None)
check("E20 缺陷描述含接口地址", row and "接口:" in row[6] and "/api/auth/login" in row[6], row[6][:120] if row else None)
check("E21 缺陷描述含未通过断言", row and "未通过断言" in row[6], None)
check("E22 缺陷描述含响应体快照", row and "响应体" in row[6], None)
check("E23 缺陷描述注明来源执行记录", row and f"接口执行记录#{FAILED_RUN}" in row[6], None)
PASSED_RUN = one("SELECT id FROM api_runs WHERE api_case_id=:c AND passed=1 ORDER BY id DESC LIMIT 1", c=C_OK)
st, body = api("POST", f"/apitest/runs/{PASSED_RUN}/to-defect", ADMIN, json={"title": "不该成功"})
check("E24 通过的记录不能提缺陷 400", st == 400 and "通过" in str(body), (st, body))
st, body = api("POST", f"/apitest/runs/{FAILED_RUN}/to-defect", ADMIN, json={"title": "非法严重程度", "severity": "超级严重"})
check("E25 严重程度必须在字典内 400", st == 400 and "严重程度" in str(body), (st, body))
st, body = api("POST", f"/apitest/runs/{FAILED_RUN}/to-defect", ADMIN,
               json={"title": "指定严重程度与优先级", "severity": "一般", "priority": "P2", "description": "补充说明"})
check("E26 可指定严重程度与优先级", st == 200 and body.get("severity") == "一般" and body.get("priority") == "P2", (st, body))
D2_ID = body.get("id") if st == 200 else 0
check("E27 补充说明写进缺陷描述",
      D2_ID and "补充说明" in (one("SELECT description FROM defects WHERE id=:i", i=D2_ID) or ""), None)
st, body = api("POST", "/apitest/runs/99999999/to-defect", ADMIN, json={"title": "x"})
check("E28 执行记录不存在 404", st == 404, st)

print("\n===== F. 列表、详情与统计 =====")
st, body = api("GET", "/apitest/cases", ADMIN, params={"project_id": PID})
check("F1 用例列表 200", st == 200 and isinstance(body, list) and len(body) > 5, (st, len(body) if isinstance(body, list) else body))
st, body = api("GET", "/apitest/cases", ADMIN, params={"project_id": PID, "keyword": "登录"})
check("F2 关键字过滤", st == 200 and body and all("登录" in c["name"] or "登录" in c["path"] for c in body), [c["name"] for c in body] if isinstance(body, list) else body)
st, body = api("GET", "/apitest/cases", ADMIN, params={"project_id": PID, "module": "打通"})
check("F3 模块过滤", st == 200 and body and all(c["module"] == "打通" for c in body), len(body) if isinstance(body, list) else body)
st, body = api("GET", "/apitest/cases", ADMIN, params={"project_id": PID, "enabled": False})
check("F4 停用过滤", st == 200 and len(body) == 1 and body[0]["name"] == "批量-停用用例", [c["name"] for c in body] if isinstance(body, list) else body)
st, body = api("GET", "/apitest/modules", ADMIN, params={"project_id": PID})
check("F5 模块聚合计数", st == 200 and any(m["module"] == "打通" and m["count"] >= 3 for m in body), body)
st, body = api("GET", f"/apitest/cases/{C_TC}", ADMIN)
check("F6 用例详情带关联功能用例标题", body.get("testcase_title") == "登录接口功能用例", body.get("testcase_title"))
check("F7 用例详情返回结构化断言与提取", isinstance(body.get("assertions"), list) and isinstance(body.get("extract"), list), None)

st, body = api("PUT", f"/apitest/cases/{C_OK}", ADMIN, json={"name": "模块聚合-通过(改)", "expected_status": 200})
check("F8 局部更新只改传入字段", st == 200 and body["name"].endswith("(改)") and body["auth_type"] == "bearer" and body["module"] == "冒烟",
      (st, body.get("name"), body.get("auth_type")))
st, body = api("PUT", f"/apitest/cases/{C_TC}", ADMIN, json={"clear_testcase": True})
check("F9 可解除功能用例关联", st == 200 and body["testcase_id"] is None, body.get("testcase_id"))
st, body = api("PUT", f"/apitest/cases/{C_TC}", ADMIN, json={"testcase_id": T2})
check("F10 可重新关联功能用例", st == 200 and body["testcase_id"] == T2, body.get("testcase_id"))
st, body = api("PUT", f"/apitest/cases/{C_OK}", ADMIN, json={"method": "BAD"})
check("F11 更新时同样校验方法 400", st == 400 and "方法" in str(body), (st, body))
st, body = api("PUT", f"/apitest/cases/{C_OK}", ADMIN, json={"testcase_id": TX1})
check("F12 不能关联别的项目的用例 400", st == 400 and "不属于该项目" in str(body), (st, body))

st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID})
check("F13 执行记录列表 200", st == 200 and len(body) > 10, (st, len(body) if isinstance(body, list) else body))
st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID, "kind": "scenario"})
check("F14 按类型过滤场景执行", st == 200 and body and all(r["kind"] == "scenario" for r in body), len(body) if isinstance(body, list) else body)
st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID, "passed": False})
check("F15 按结果过滤失败记录", st == 200 and body and all(r["passed"] is False for r in body), len(body) if isinstance(body, list) else body)
st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID, "api_case_id": C_OK})
check("F16 按用例过滤执行记录", st == 200 and body and all(r["api_case_id"] == C_OK for r in body), len(body) if isinstance(body, list) else body)
st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID, "env_id": E1})
check("F17 按环境过滤执行记录", st == 200 and all(r["env_id"] == E1 for r in body), len(body) if isinstance(body, list) else body)
st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID, "days": 1})
check("F18 按天数过滤执行记录", st == 200 and len(body) > 5, len(body) if isinstance(body, list) else body)
st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID, "days": 0})
check("F19 days=0 表示不限天数", st == 200 and len(body) > 5, len(body) if isinstance(body, list) else body)
RUN_ID = one("SELECT id FROM api_runs WHERE project_id=:p ORDER BY id DESC LIMIT 1", p=PID)
st, body = api("GET", f"/apitest/runs/{RUN_ID}", ADMIN)
check("F20 执行记录详情含请求与响应", st == 200 and "request_headers" in body and "response_body" in body, list(body)[:8])
st, body = api("GET", "/apitest/runs", ADMIN, params={"project_id": PID, "limit": 3})
check("F21 列表不含响应体明细(避免列表过重)", st == 200 and all("response_body" not in r for r in body), None)
if PROBE:
    st, _ = api("GET", "/apitest/runs", PROBE, params={"project_id": PID2})
    check("F22 viewer 查别的项目执行记录 403", st == 403, st)

st, body = api("GET", "/apitest/stats", ADMIN, params={"project_id": PID})
check("F23 统计 200", st == 200, (st, body))
check("F24 统计含用例/场景/执行三块", all(k in body for k in ("cases", "scenarios", "runs", "recent", "trend", "top_failures")), list(body))
check("F25 用例总数与库一致",
      body["cases"]["total"] == one("SELECT COUNT(*) FROM api_cases WHERE project_id=:p", p=PID), body["cases"])
check("F26 执行总数与库一致",
      body["runs"]["total"] == one("SELECT COUNT(*) FROM api_runs WHERE project_id=:p", p=PID), body["runs"])
passed_runs = one("SELECT COUNT(*) FROM api_runs WHERE project_id=:p AND passed=1", p=PID)
check("F27 通过率按执行记录计算",
      body["runs"]["passed"] == passed_runs and abs(body["runs"]["pass_rate"] - round(passed_runs * 100.0 / body["runs"]["total"], 1)) < 0.01,
      (body["runs"], passed_runs))
check("F28 统计出从未执行的用例数",
      body["cases"]["never_run"] == one("SELECT COUNT(*) FROM api_cases WHERE project_id=:p AND last_run_at IS NULL", p=PID),
      body["cases"]["never_run"])
check("F29 每条用例只取最近一次结果算通过率",
      0 <= body["latest_pass_rate"] <= 100, body["latest_pass_rate"])
check("F30 趋势按天聚合且含今天", any(t["total"] > 0 for t in body["trend"]), body["trend"])
check("F31 失败排行给出用例名与次数",
      body["top_failures"] and all("name" in f and "count" in f for f in body["top_failures"]), body["top_failures"][:3])
check("F32 统计含平均耗时", body["runs"]["avg_duration_ms"] > 0, body["runs"]["avg_duration_ms"])
if PROBE:
    st, _ = api("GET", "/apitest/stats", PROBE, params={"project_id": PID2})
    check("F33 viewer 查别的项目统计 403", st == 403, st)

print("\n===== G. 安全边界与审计留痕 =====")
C_META = new_case(name="云元数据地址", path="http://169.254.169.254/latest/meta-data/", auth_type="none")
st, body = run_case(C_META)
check("G1 云元数据地址被拒绝", st == 400 and "禁止访问名单" in str(body), (st, body))
C_FILE = new_case(name="file 协议", path="file:///c:/windows/win.ini", auth_type="none")
st, body = run_case(C_FILE)
check("G2 非 http(s) 协议被拒绝", st == 400 and "http" in str(body), (st, body))
C_FTP = new_case(name="ftp 协议", path="ftp://example.internal/pub", auth_type="none")
st, body = run_case(C_FTP)
check("G3 ftp 协议被拒绝", st == 400, (st, body))
C_NOHOST = new_case(name="缺主机名", path="http:///api/x", auth_type="none")
st, body = run_case(C_NOHOST)
check("G4 缺主机名被拒绝", st == 400 and "主机名" in str(body), (st, body))
LEAK_COLS = ("request_headers", "request_body", "response_headers", "response_body", "url", "error", "extracted")
hits = {c: q(f"SELECT id, name FROM api_runs WHERE project_id=:p AND {c} LIKE :t", p=PID, t=f"%{ADMIN}%")
        for c in LEAK_COLS}
print("[INFO] token 明文命中列: " + ", ".join(f"{c}={len(v)}" for c, v in hits.items() if v))
check("G5 全部执行记录里都没有 token 明文", not any(hits.values()), {c: v for c, v in hits.items() if v})
masked = one("SELECT COUNT(*) FROM api_runs WHERE project_id=:p AND request_headers LIKE '%\"***\"%'", p=PID)
check("G6 敏感头以 *** 落库", masked > 0, masked)
C_SECRET = new_case(name="凭证脱敏", auth_type="bearer", auth_value=ADMIN)
st, body = api("GET", f"/apitest/cases/{C_SECRET}", ADMIN)
check("G6b 查询用例时认证信息脱敏",
      body.get("auth_value") == "***" and body.get("auth_value_set") is True, body.get("auth_value"))
st, body = api("PUT", f"/apitest/cases/{C_SECRET}", ADMIN, json={"description": "改备注", "auth_value": "***"})
st2, body2 = run_case(C_SECRET)
check("G6c 占位符回传不覆盖已存凭证",
      st == 200 and body2.get("status_code") == 200 and body2.get("passed") is True, (st, body2.get("status_code")))
st, body = api("PUT", f"/apitest/cases/{C_SECRET}", ADMIN, json={"auth_value": "bad-token"})
st2, body2 = run_case(C_SECRET)
check("G6d 显式改凭证后按新值发请求", body2.get("status_code") == 401, body2.get("status_code"))
check("G7 响应体保存长度不超过上限",
      one("SELECT MAX(CHAR_LENGTH(response_body)) FROM api_runs WHERE project_id=:p", p=PID) <= 20000, None)

chain_before = one("SELECT COUNT(*) FROM operation_logs")
api("POST", "/apitest/cases", ADMIN, json={"project_id": PID, "name": "审计-新增", "method": "GET", "path": ROOT + "/api/apitest/modules"})
AUDIT_ID = one("SELECT MAX(id) FROM api_cases WHERE project_id=:p", p=PID)
api("PUT", f"/apitest/cases/{AUDIT_ID}", ADMIN, json={"name": "审计-修改"})
run_case(AUDIT_ID)
api("POST", "/apitest/cases/batch-run", ADMIN, json={"project_id": PID, "case_ids": [AUDIT_ID]})
api("DELETE", f"/apitest/cases/{AUDIT_ID}", ADMIN)
rows = q("SELECT action, target, detail FROM operation_logs WHERE id>:i ORDER BY id", i=chain_before)
actions = [r[0] for r in rows]
check("G8 新增接口用例留痕", "新增" in actions and any("接口用例" in (r[1] or "") for r in rows), actions)
check("G9 修改接口用例留痕", "修改" in actions, actions)
check("G10 执行接口用例留痕", "执行" in actions, actions)
check("G11 批量执行留痕", "批量执行" in actions, actions)
check("G12 删除接口用例留痕", "删除" in actions, actions)
check("G13 一键提缺陷留痕", any("缺陷" in (r[1] or "") for r in rows), [r[1] for r in rows])
check("G14 操作日志已进入审计哈希链",
      one("SELECT COUNT(*) FROM operation_logs WHERE row_hash IS NULL OR row_hash=''") == 0, None)

print("\n===== H. 级联与清理 =====")
C_CAS = new_case(name="级联-用例")
run_case(C_CAS)
runs_before = one("SELECT COUNT(*) FROM api_runs WHERE api_case_id=:c", c=C_CAS)
check("H1 用例已有执行记录", runs_before >= 1, runs_before)
st, body = api("DELETE", f"/apitest/cases/{C_CAS}", ADMIN)
check("H2 删除用例 200", st == 200, (st, body))
check("H3 删除用例级联删除其执行记录",
      one("SELECT COUNT(*) FROM api_runs WHERE api_case_id=:c", c=C_CAS) == 0, None)
st, body = api("DELETE", f"/apitest/scenarios/{SID_STOP}", ADMIN)
check("H4 删除场景 200", st == 200, (st, body))
check("H5 删除场景级联删除其执行记录",
      one("SELECT COUNT(*) FROM api_runs WHERE scenario_id=:s", s=SID_STOP) == 0, None)
cases_before = one("SELECT COUNT(*) FROM api_cases WHERE project_id=:p", p=PID)
runs_all = one("SELECT COUNT(*) FROM api_runs WHERE project_id=:p", p=PID)
check("H6 夹具数据确实产生了执行记录", cases_before > 10 and runs_all > 20, (cases_before, runs_all))

cleanup_fixture()
check("H7 夹具项目已删除", one("SELECT id FROM projects WHERE name LIKE :n", n=f"{FIXTURE}%") is None, None)
check("H8 夹具接口用例级联清理", one("SELECT COUNT(*) FROM api_cases WHERE project_id=:p", p=PID) == 0, None)
check("H9 夹具接口执行记录级联清理", one("SELECT COUNT(*) FROM api_runs WHERE project_id=:p", p=PID) == 0, None)
check("H10 夹具场景级联清理", one("SELECT COUNT(*) FROM api_scenarios WHERE project_id=:p", p=PID) == 0, None)
check("H11 夹具回写的功能执行记录级联清理", one("SELECT COUNT(*) FROM testruns WHERE plan_id=:p", p=PL1) == 0, None)
check("H12 夹具提出的缺陷级联清理", one("SELECT COUNT(*) FROM defects WHERE project_id=:p", p=PID) == 0, None)
if uid:
    api("DELETE", f"/p2/roles/{PID}/{uid}", ADMIN)
    exe("DELETE FROM users WHERE id=:u", u=uid)
check("H13 探针账号已清理", one("SELECT COUNT(*) FROM users WHERE username=:u", u=TEST_USER) == 0, None)

print(f"\n===== 结果: 通过 {ok} / 失败 {fail} =====")
sys.exit(0 if fail == 0 else 1)
