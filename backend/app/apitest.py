"""接口测试执行器:把 ApiCase 变成一次真实 HTTP 请求,并给出逐条断言结论。

这里只做"发请求 + 判定",不涉及权限与落库(见 routers/apitest.py)。
请求内容里的 ${var} 在执行前用变量表替换;path 以 / 开头时拼到所选环境的 url 上,
所以同一条接口用例换个环境就能打到另一套系统。
"""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import urlparse

import requests

# 云厂商元数据地址,拿到就能读到实例凭证,一律不允许从平台发起请求
_DEFAULT_BLOCKED = "169.254.169.254,fd00:ec2::254,metadata.google.internal,100.100.100.200"
BLOCKED_HOSTS = {h.strip().lower() for h in os.getenv("APITEST_BLOCKED_HOSTS", _DEFAULT_BLOCKED).split(",") if h.strip()}

MAX_RESPONSE_BYTES = int(os.getenv("APITEST_MAX_RESPONSE_BYTES", "2097152"))  # 2MB,超出只留前面一段
MAX_TIMEOUT_SECONDS = 120
VAR_RE = re.compile(r"\$\{([^}]+)\}")

# 落库和展示都要脱敏的头,接口用例里的凭证不应出现在执行记录中
SENSITIVE_HEADERS = {
    "authorization", "proxy-authorization", "cookie", "set-cookie",
    "x-api-key", "api-key", "apikey", "token", "x-token", "access-token", "secret",
}
# 凭证一律以这个占位符出库;更新时收到它表示"没改",保留库里原值
MASK = "***"

METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS")
BODY_TYPES = ("none", "json", "form", "raw")
AUTH_TYPES = ("none", "bearer", "basic", "header")
ASSERT_SOURCES = ("status_code", "header", "json", "text", "duration_ms")
ASSERT_OPS = ("eq", "ne", "contains", "not_contains", "regex", "gt", "ge", "lt", "le", "exists", "not_exists")


class ApiTestError(Exception):
    """执行前的配置问题(地址非法、JSON 不合法等),由路由转成 400"""


def loads(text: str, default):
    try:
        value = json.loads(text) if text else default
    except Exception:
        return default
    return value if isinstance(value, type(default)) else default


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def render(text: str, variables: dict) -> str:
    """把 ${var} 替换成变量值。未定义的变量原样保留,便于在结果里看出漏传了哪个。"""
    if not text:
        return ""
    return VAR_RE.sub(lambda m: str(variables[m.group(1).strip()]) if m.group(1).strip() in variables else m.group(0), text)


def kv_rows(text: str) -> list[dict]:
    """[{key,value,enabled}] → 生效的键值对列表"""
    out = []
    for row in loads(text, []):
        if not isinstance(row, dict):
            continue
        if row.get("enabled") is False:
            continue
        key = str(row.get("key", "")).strip()
        if key:
            out.append((key, str(row.get("value", ""))))
    return out


def mask_headers(headers: dict) -> dict:
    return {k: (MASK if k.lower() in SENSITIVE_HEADERS else v) for k, v in headers.items()}


def resolve_url(path: str, env_url: str, variables: dict) -> str:
    """相对路径拼环境地址,绝对地址原样使用;两种写法都支持 ${var}"""
    path = render((path or "").strip(), variables)
    if not path:
        raise ApiTestError("接口地址为空")
    if re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*://", path):
        # 带了协议头就按绝对地址处理,非法协议交给 guard_url 给出准确原因
        url = path
    else:
        base = render((env_url or "").strip(), variables).rstrip("/")
        if not base:
            raise ApiTestError(f"接口地址「{path}」是相对路径,请选择一个配置了访问地址的测试环境")
        if not re.match(r"^https?://", base, re.IGNORECASE):
            raise ApiTestError(f"环境访问地址「{base}」不是 http(s) 地址")
        url = base + (path if path.startswith("/") else "/" + path)
    guard_url(url)
    return url


def guard_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ApiTestError(f"只支持 http/https 请求,收到「{parsed.scheme or '未知协议'}」")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ApiTestError("接口地址里缺少主机名")
    if host in BLOCKED_HOSTS:
        raise ApiTestError(f"主机「{host}」在禁止访问名单内(云元数据地址),平台不会向它发起请求")


def _json_lookup(data, expr: str):
    """按 a.b[0].c 取值,取不到返回 None。支持前缀 $. 与纯下标 [0]"""
    expr = (expr or "").strip()
    if expr.startswith("$."):
        expr = expr[2:]
    cur = data
    for token in re.findall(r"[^.\[\]]+|\[\d+\]", expr):
        if token.startswith("["):
            idx = int(token[1:-1])
            if not isinstance(cur, list) or idx >= len(cur):
                return None
            cur = cur[idx]
        else:
            if not isinstance(cur, dict) or token not in cur:
                return None
            cur = cur[token]
    return cur


def _header_lookup(headers: dict, expr: str):
    target = (expr or "").strip().lower()
    for k, v in headers.items():
        if k.lower() == target:
            return v
    return None


def _to_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except Exception:
        return None


def compare(op: str, actual, expected) -> tuple[bool, str]:
    """返回 (是否通过, 说明)。说明用于在界面上解释为什么失败。"""
    if op == "exists":
        return actual is not None, "字段存在" if actual is not None else "字段不存在"
    if op == "not_exists":
        return actual is None, "字段不存在" if actual is None else f"字段存在,值为 {actual!r}"
    if actual is None:
        return False, "取值为空,无法比较"
    if op in ("eq", "ne"):
        left, right = _to_number(actual), _to_number(expected)
        equal = (left == right) if (left is not None and right is not None) else (str(actual) == str(expected))
        if op == "eq":
            return equal, "相等" if equal else f"实际 {actual!r} ≠ 期望 {expected!r}"
        return not equal, "不相等" if not equal else f"实际 {actual!r} 与期望相同"
    text = str(actual)
    if op == "contains":
        return str(expected) in text, "包含" if str(expected) in text else f"{text[:200]!r} 不含 {expected!r}"
    if op == "not_contains":
        return str(expected) not in text, "不包含" if str(expected) not in text else f"含有不该出现的 {expected!r}"
    if op == "regex":
        try:
            hit = re.search(str(expected), text) is not None
        except re.error as e:
            return False, f"正则不合法: {e}"
        return hit, "匹配" if hit else f"{text[:200]!r} 不匹配 /{expected}/"
    if op in ("gt", "ge", "lt", "le"):
        left, right = _to_number(actual), _to_number(expected)
        if left is None or right is None:
            return False, f"无法按数值比较: 实际 {actual!r}, 期望 {expected!r}"
        ok = {"gt": left > right, "ge": left >= right, "lt": left < right, "le": left <= right}[op]
        return ok, f"{left} {op} {right} {'成立' if ok else '不成立'}"
    return False, f"不支持的比较方式「{op}」"


def build_request(case, env, variables: dict) -> dict:
    """组装 requests 调用参数。配置有问题直接抛 ApiTestError,不发请求。"""
    method = (case.method or "GET").upper()
    if method not in METHODS:
        raise ApiTestError(f"不支持的请求方法「{case.method}」")
    env_url = getattr(env, "url", "") if env is not None else ""
    url = resolve_url(case.path, env_url, variables)

    headers = {k: render(v, variables) for k, v in kv_rows(case.headers)}
    params = {k: render(v, variables) for k, v in kv_rows(case.params)}

    auth_value = render(case.auth_value or "", variables)
    auth = None
    auth_type = case.auth_type or "none"
    if auth_type == "bearer":
        if auth_value:
            headers.setdefault("Authorization", f"Bearer {auth_value}")
    elif auth_type == "basic":
        if ":" not in auth_value:
            raise ApiTestError("Basic 认证要写成 用户名:密码")
        user, _, password = auth_value.partition(":")
        auth = (user, password)
    elif auth_type == "header":
        if ":" not in auth_value:
            raise ApiTestError("自定义认证头要写成 头名: 头值")
        name, _, value = auth_value.partition(":")
        headers[name.strip()] = value.strip()
    elif auth_type != "none":
        raise ApiTestError(f"不支持的认证方式「{auth_type}」")

    body_type = case.body_type or "none"
    raw_body = render(case.body or "", variables)
    kwargs: dict = {}
    sent_body = ""
    if method not in ("GET", "HEAD", "OPTIONS") or body_type not in ("none", ""):
        if body_type == "json":
            if raw_body.strip():
                try:
                    kwargs["json"] = json.loads(raw_body)
                except Exception as e:
                    raise ApiTestError(f"请求体不是合法 JSON: {e}")
                sent_body = raw_body
        elif body_type == "form":
            form = {k: render(v, variables) for k, v in kv_rows(case.body)}
            kwargs["data"] = form
            sent_body = dumps(form)
        elif body_type == "raw":
            kwargs["data"] = raw_body.encode("utf-8")
            headers.setdefault("Content-Type", "text/plain; charset=utf-8")
            sent_body = raw_body
        elif body_type != "none":
            raise ApiTestError(f"不支持的请求体类型「{body_type}」")

    timeout_ms = int(case.timeout_ms or 10000)
    timeout_ms = max(200, min(timeout_ms, MAX_TIMEOUT_SECONDS * 1000))

    return {
        "method": method,
        "url": url,
        "headers": headers,
        "params": params,
        "auth": auth,
        "timeout": timeout_ms / 1000.0,
        "kwargs": kwargs,
        "request_body": sent_body[:MAX_RESPONSE_BYTES],
        "expected_status": int(case.expected_status or 0),
        "variables": variables,
        "assertions": [a for a in loads(case.assertions, []) if isinstance(a, dict) and a.get("enabled") is not False],
        "extract": [e for e in loads(case.extract, []) if isinstance(e, dict) and str(e.get("var", "")).strip()],
    }


def _read_body(resp) -> tuple[str, bool]:
    chunks, total = [], 0
    for chunk in resp.iter_content(8192):
        if not chunk:
            continue
        chunks.append(chunk)
        total += len(chunk)
        if total >= MAX_RESPONSE_BYTES:
            break
    raw = b"".join(chunks)
    encoding = resp.encoding or "utf-8"
    try:
        return raw.decode(encoding, errors="replace"), total >= MAX_RESPONSE_BYTES
    except LookupError:
        return raw.decode("utf-8", errors="replace"), total >= MAX_RESPONSE_BYTES


def send(req: dict) -> dict:
    """真正发请求。网络异常不抛出,转成 error 字段,由调用方记为「异常」。"""
    started = time.perf_counter()
    try:
        with requests.request(
            req["method"], req["url"], headers=req["headers"], params=req["params"],
            auth=req["auth"], timeout=req["timeout"], stream=True, allow_redirects=True, **req["kwargs"],
        ) as resp:
            text, truncated = _read_body(resp)
            duration = int((time.perf_counter() - started) * 1000)
            try:
                parsed = json.loads(text) if text.strip() else None
            except Exception:
                parsed = None
            return {
                "status_code": resp.status_code,
                "headers": dict(resp.headers),
                "text": text,
                "json": parsed,
                "duration_ms": duration,
                "truncated": truncated,
                "error": "",
            }
    except requests.exceptions.Timeout:
        return {"status_code": None, "headers": {}, "text": "", "json": None,
                "duration_ms": int((time.perf_counter() - started) * 1000), "truncated": False,
                "error": f"请求超时(超过 {req['timeout']} 秒)"}
    except requests.exceptions.RequestException as e:
        return {"status_code": None, "headers": {}, "text": "", "json": None,
                "duration_ms": int((time.perf_counter() - started) * 1000), "truncated": False,
                "error": f"请求失败: {type(e).__name__}: {e}"[:2000]}


def pick(source: str, expr: str, result: dict):
    """按来源取值,取不到返回 None"""
    if source == "status_code":
        return result.get("status_code")
    if source == "duration_ms":
        return result.get("duration_ms")
    if source == "header":
        return _header_lookup(result.get("headers") or {}, expr)
    if source == "json":
        data = result.get("json")
        return None if data is None else _json_lookup(data, expr)
    if source == "text":
        if not expr:
            return result.get("text")
        m = re.search(expr, result.get("text") or "")
        if not m:
            return None
        return m.group(1) if m.groups() else m.group(0)
    return None


def evaluate(req: dict, result: dict) -> tuple[bool, list[dict], list[dict]]:
    """返回 (整体是否通过, 断言明细, 提取明细)。

    期望状态码始终作为第一条断言参与判定;配置了断言就逐条判,任一不通过即失败。
    请求本身失败(超时/连不上)时不再跑断言,直接算异常。
    """
    items: list[dict] = []
    if result.get("error"):
        return False, items, []

    variables = req.get("variables") or {}
    expected = req.get("expected_status") or 0
    if expected:
        ok, msg = compare("eq", result.get("status_code"), expected)
        items.append({"source": "status_code", "expr": "", "op": "eq", "expected": expected,
                      "actual": result.get("status_code"), "passed": ok, "message": f"状态码{msg}"})

    for a in req.get("assertions") or []:
        source = str(a.get("source", "json"))
        expr = render(str(a.get("expr", "")), variables)
        op = str(a.get("op", "eq"))
        expected_value = render(str(a.get("expected", "")), variables)
        if source not in ASSERT_SOURCES:
            items.append({"source": source, "expr": expr, "op": op, "expected": a.get("expected"),
                          "actual": None, "passed": False, "message": f"不支持的断言来源「{source}」"})
            continue
        if op not in ASSERT_OPS:
            items.append({"source": source, "expr": expr, "op": op, "expected": a.get("expected"),
                          "actual": None, "passed": False, "message": f"不支持的比较方式「{op}」"})
            continue
        actual = pick(source, expr, result)
        ok, msg = compare(op, actual, expected_value)
        items.append({"source": source, "expr": expr, "op": op, "expected": a.get("expected"),
                      "actual": actual if not isinstance(actual, (dict, list)) else dumps(actual)[:500],
                      "passed": ok, "message": msg})

    extracted = []
    for e in req.get("extract") or []:
        source = str(e.get("source", "json"))
        expr = render(str(e.get("expr", "")), variables)
        value = pick(source, expr, result) if source in ASSERT_SOURCES else None
        extracted.append({"var": str(e.get("var", "")).strip(), "source": source, "expr": expr,
                          "value": value if not isinstance(value, (dict, list)) else dumps(value),
                          "found": value is not None})

    return all(i["passed"] for i in items), items, extracted
