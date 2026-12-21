"""接口测试:接口用例管理、场景编排、真实执行与结果留痕。

执行是真发 HTTP 请求(见 app/apitest.py),不是模拟。接口用例可以关联一条功能用例,
执行时按需回写一条 TestRun,让接口结果进入既有的通过率、报告与阶段门禁口径,
而不是自成一套没人看的数字。
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case as sql_case, func, select
from sqlalchemy.orm import Session

from .. import apitest, dictionaries
from ..apitest import ApiTestError
from ..database import get_db
from ..deps import get_current_user, require_can_edit, require_project_access
from ..logger import log_op
from ..models import (
    ApiCase,
    ApiRun,
    ApiScenario,
    Defect,
    TestEnvironment,
    TestPlan,
    TestCase,
    TestRun,
    User,
)
from ..scope import in_scope

router = APIRouter(prefix="/api/apitest", tags=["接口测试"], dependencies=[Depends(get_current_user)])

VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
STAGES = ("SIT", "UAT", "PRE")
MAX_BATCH_CASES = 100
MAX_SCENARIO_STEPS = 50
# sum(布尔列) 在 SQLAlchemy 里会按布尔类型回收结果(25 变成 True),统计一律走整数计数
PASSED_COUNT = func.sum(sql_case((ApiRun.passed.is_(True), 1), else_=0))


# ===================== 工具 =====================
def _env(db: Session, project_id: int, env_id: int | None) -> TestEnvironment | None:
    if not env_id:
        return None
    env = db.get(TestEnvironment, env_id)
    if not env:
        raise HTTPException(status_code=400, detail="测试环境不存在")
    if env.project_id != project_id:
        raise HTTPException(status_code=400, detail=f"环境「{env.name}」不属于该项目")
    if env.status == "已停用":
        raise HTTPException(status_code=400, detail=f"环境「{env.name}」已停用,不能在其上执行")
    return env


def _plan(db: Session, project_id: int, plan_id: int | None) -> TestPlan | None:
    if not plan_id:
        return None
    plan = db.get(TestPlan, plan_id)
    if not plan:
        raise HTTPException(status_code=400, detail="测试批次不存在")
    if plan.project_id != project_id:
        raise HTTPException(status_code=400, detail=f"批次「{plan.version}」不属于该项目")
    return plan


def _case(db: Session, case_id: int, current: User) -> ApiCase:
    case = db.get(ApiCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail="接口用例不存在")
    require_project_access(case.project_id, db, current)
    return case


def _scenario(db: Session, scenario_id: int, current: User) -> ApiScenario:
    sc = db.get(ApiScenario, scenario_id)
    if not sc:
        raise HTTPException(status_code=404, detail="接口场景不存在")
    require_project_access(sc.project_id, db, current)
    return sc


def _stamp(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


def _to_int(value, default: int = 0) -> int:
    """场景步骤存在 JSON 里,api_case_id 可能是字符串,统一转成整数再比较"""
    try:
        return int(str(value).strip())
    except Exception:
        return default


def _case_out(db: Session, c: ApiCase) -> dict:
    tc = db.get(TestCase, c.testcase_id) if c.testcase_id else None
    runs = db.execute(
        select(func.count(ApiRun.id)).where(ApiRun.api_case_id == c.id)
    ).scalar_one()
    return {
        "id": c.id, "project_id": c.project_id, "name": c.name, "module": c.module,
        "method": c.method, "path": c.path,
        "headers": apitest.loads(c.headers, []), "params": apitest.loads(c.params, []),
        "body_type": c.body_type, "body": c.body,
        "auth_type": c.auth_type,
        "auth_value": apitest.MASK if c.auth_value else "",
        "auth_value_set": bool(c.auth_value),
        "timeout_ms": c.timeout_ms, "expected_status": c.expected_status,
        "assertions": apitest.loads(c.assertions, []), "extract": apitest.loads(c.extract, []),
        "testcase_id": c.testcase_id, "testcase_title": tc.title if tc else "",
        "enabled": c.enabled, "description": c.description,
        "created_at": _stamp(c.created_at), "updated_at": _stamp(c.updated_at),
        "last_run_at": _stamp(c.last_run_at), "last_status": c.last_status,
        "run_count": runs,
    }


def _run_out(r: ApiRun, detail: bool = False) -> dict:
    out = {
        "id": r.id, "project_id": r.project_id, "kind": r.kind,
        "api_case_id": r.api_case_id, "scenario_id": r.scenario_id,
        "step_index": r.step_index, "batch_id": r.batch_id,
        "name": r.name, "method": r.method, "url": r.url, "env_id": r.env_id,
        "testcase_id": r.testcase_id, "run_id": r.run_id,
        "status_code": r.status_code, "duration_ms": r.duration_ms,
        "passed": r.passed, "error": r.error, "trigger": r.trigger,
        "executed_by": r.executed_by, "executed_at": _stamp(r.executed_at),
        "assertion_results": apitest.loads(r.assertion_results, []),
        "extracted": apitest.loads(r.extracted, []),
    }
    if detail:
        out["request_headers"] = apitest.loads(r.request_headers, {})
        out["request_body"] = r.request_body
        out["response_headers"] = apitest.loads(r.response_headers, {})
        out["response_body"] = r.response_body
    return out


# ===================== 执行 =====================
def _execute(
    db: Session, case: ApiCase, env: TestEnvironment | None, variables: dict,
    current: User, trigger: str, batch_id: str, kind: str = "case",
    scenario_id: int | None = None, step_index: int = 0,
    plan: TestPlan | None = None, stage: str = "SIT",
) -> tuple[ApiRun, dict]:
    """跑一条接口用例:发请求、判断言、落执行记录,必要时回写一条功能执行记录"""
    try:
        req = apitest.build_request(case, env, variables)
    except ApiTestError as e:
        raise HTTPException(status_code=400, detail=str(e))

    result = apitest.send(req)
    passed, items, extracted = apitest.evaluate(req, result)
    for item in extracted:
        if item["found"]:
            variables[item["var"]] = item["value"]

    status = "通过" if passed else ("异常" if result["error"] else "失败")
    run = ApiRun(
        project_id=case.project_id, kind=kind, api_case_id=case.id, scenario_id=scenario_id,
        step_index=step_index, batch_id=batch_id, name=case.name, method=req["method"], url=req["url"],
        env_id=env.id if env else None, testcase_id=case.testcase_id,
        status_code=result["status_code"],
        request_headers=apitest.dumps(apitest.mask_headers(req["headers"])),
        request_body=req["request_body"][:20000],
        response_headers=apitest.dumps(result["headers"]),
        response_body=result["text"][:20000],
        duration_ms=result["duration_ms"], passed=passed, error=result["error"],
        assertion_results=apitest.dumps(items), extracted=apitest.dumps(extracted),
        trigger=trigger, executed_by=current.id,
    )

    # 关联了功能用例且指定了批次时,把接口结果同步成一条 TestRun,统计口径与手工执行一致
    remark = f"[接口测试] {req['method']} {req['url']} → {status}"
    if result["status_code"]:
        remark += f"(HTTP {result['status_code']}, {result['duration_ms']}ms)"
    failed_items = [i for i in items if not i["passed"]]
    if failed_items:
        remark += ";未通过断言: " + " | ".join(i["message"] for i in failed_items[:5])
    if result["error"]:
        remark += f";{result['error']}"
    remark = remark[:2000]

    if case.testcase_id and plan:
        tc = db.get(TestCase, case.testcase_id)
        if tc and tc.project_id == case.project_id and in_scope(db, plan, tc.id):
            tc_run = TestRun(
                testcase_id=tc.id, plan_id=plan.id, stage=stage,
                status="通过" if passed else "失败",
                remark=remark, executed_by=current.id,
                duration_seconds=max(1, result["duration_ms"] // 1000),
                env_id=env.id if env else None,
            )
            db.add(tc_run)
            db.flush()
            run.run_id = tc_run.id
            tc.status = "通过" if passed else "失败"

    db.add(run)
    case.last_run_at = datetime.now()
    case.last_status = status
    db.flush()
    return run, {"variables": variables, "passed": passed, "status": status, "remark": remark}


# ===================== 断言目录 =====================
@router.get("/assert-catalog")
def assert_catalog():
    """前端编辑器用的取值来源与比较方式目录"""
    return {
        "methods": list(apitest.METHODS),
        "body_types": [
            {"value": "none", "label": "无请求体"},
            {"value": "json", "label": "JSON"},
            {"value": "form", "label": "表单 (x-www-form-urlencoded)"},
            {"value": "raw", "label": "原始文本"},
        ],
        "auth_types": [
            {"value": "none", "label": "无认证"},
            {"value": "bearer", "label": "Bearer Token"},
            {"value": "basic", "label": "Basic 用户名:密码"},
            {"value": "header", "label": "自定义认证头 (头名: 头值)"},
        ],
        "sources": [
            {"value": "status_code", "label": "HTTP 状态码", "need_expr": False},
            {"value": "duration_ms", "label": "响应耗时(毫秒)", "need_expr": False},
            {"value": "header", "label": "响应头", "need_expr": True, "expr_hint": "Content-Type"},
            {"value": "json", "label": "响应 JSON 字段", "need_expr": True, "expr_hint": "data.user.id 或 data.list[0].name"},
            {"value": "text", "label": "响应文本(正则)", "need_expr": False, "expr_hint": "留空取全文,填正则则取首个匹配(可用分组)"},
        ],
        "ops": [
            {"value": "eq", "label": "等于"}, {"value": "ne", "label": "不等于"},
            {"value": "contains", "label": "包含"}, {"value": "not_contains", "label": "不包含"},
            {"value": "regex", "label": "正则匹配"},
            {"value": "gt", "label": "大于"}, {"value": "ge", "label": "大于等于"},
            {"value": "lt", "label": "小于"}, {"value": "le", "label": "小于等于"},
            {"value": "exists", "label": "存在"}, {"value": "not_exists", "label": "不存在"},
        ],
        "notes": [
            "请求地址、请求头、参数、请求体、认证信息里都可以写 ${变量名},执行时替换",
            "断言的取值路径与期望值同样支持 ${变量名},可以直接拿上一步提取的值来判",
            "地址以 / 开头时,自动拼到所选测试环境的访问地址上;写完整 http(s) 地址则直连",
            "期望状态码始终参与判定;额外的断言任一条不通过,整条用例即失败",
            "提取的变量可用于同一次批量执行或场景后续步骤",
            "Authorization、Cookie、token 等敏感头在执行记录里一律显示为 ***,不会明文留存",
            "认证信息(Bearer/Basic/自定义头的值)查询时也只返回 ***,编辑时原样回传即表示不修改",
            f"响应体最多保存 {apitest.MAX_RESPONSE_BYTES // 1024}KB,超出部分截断",
        ],
    }


# ===================== 接口用例 =====================
class AssertionIn(BaseModel):
    source: str = "json"
    expr: str = ""
    op: str = "eq"
    expected: str = ""
    enabled: bool = True


class ExtractIn(BaseModel):
    var: str
    source: str = "json"
    expr: str = ""
    enabled: bool = True


class KvIn(BaseModel):
    key: str
    value: str = ""
    enabled: bool = True


class ApiCaseIn(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=200)
    module: str = ""
    method: str = "GET"
    path: str = ""
    headers: list[KvIn] = []
    params: list[KvIn] = []
    body_type: str = "none"
    body: str = ""
    auth_type: str = "none"
    auth_value: str = ""
    timeout_ms: int = Field(default=10000, ge=200, le=120000)
    expected_status: int = Field(default=200, ge=0, le=599)
    assertions: list[AssertionIn] = []
    extract: list[ExtractIn] = []
    testcase_id: int | None = None
    enabled: bool = True
    description: str = ""


def _validate_case(db: Session, payload: ApiCaseIn, current: User) -> None:
    require_project_access(payload.project_id, db, current)
    if payload.method.upper() not in apitest.METHODS:
        raise HTTPException(status_code=400, detail=f"不支持的请求方法「{payload.method}」")
    if payload.body_type not in apitest.BODY_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的请求体类型「{payload.body_type}」")
    if payload.auth_type not in apitest.AUTH_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的认证方式「{payload.auth_type}」")
    if not payload.path.strip():
        raise HTTPException(status_code=400, detail="接口地址不能为空")
    if payload.body_type == "json" and payload.body.strip():
        try:
            json.loads(payload.body)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"请求体不是合法 JSON: {e}")
    if payload.body_type == "form":
        try:
            rows = json.loads(payload.body) if payload.body.strip() else []
        except Exception:
            raise HTTPException(status_code=400, detail="表单请求体必须是 [{key,value,enabled}] 形式的 JSON")
        if not isinstance(rows, list):
            raise HTTPException(status_code=400, detail="表单请求体必须是数组")
    if payload.auth_type == "basic" and payload.auth_value and ":" not in payload.auth_value:
        raise HTTPException(status_code=400, detail="Basic 认证要写成 用户名:密码")
    if payload.auth_type == "header" and payload.auth_value and ":" not in payload.auth_value:
        raise HTTPException(status_code=400, detail="自定义认证头要写成 头名: 头值")
    for a in payload.assertions:
        if a.source not in apitest.ASSERT_SOURCES:
            raise HTTPException(status_code=400, detail=f"不支持的断言来源「{a.source}」")
        if a.op not in apitest.ASSERT_OPS:
            raise HTTPException(status_code=400, detail=f"不支持的比较方式「{a.op}」")
        if a.source in ("header", "json") and not a.expr.strip() and a.op in ("eq", "ne", "contains", "not_contains", "regex", "gt", "ge", "lt", "le"):
            raise HTTPException(status_code=400, detail="响应头/JSON 字段断言必须填写取值路径")
    seen = set()
    for e in payload.extract:
        if not VAR_NAME_RE.match(e.var.strip()):
            raise HTTPException(status_code=400, detail=f"变量名「{e.var}」只能由字母、数字、下划线组成且不以数字开头")
        if e.var.strip() in seen:
            raise HTTPException(status_code=400, detail=f"变量名「{e.var}」重复")
        seen.add(e.var.strip())
        if e.source not in apitest.ASSERT_SOURCES:
            raise HTTPException(status_code=400, detail=f"不支持的提取来源「{e.source}」")
    if payload.testcase_id:
        tc = db.get(TestCase, payload.testcase_id)
        if not tc:
            raise HTTPException(status_code=400, detail="关联的功能用例不存在")
        if tc.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail="关联的功能用例不属于该项目")


def _apply_case(case: ApiCase, payload: ApiCaseIn) -> None:
    case.name = payload.name.strip()
    case.module = payload.module.strip()
    case.method = payload.method.upper()
    case.path = payload.path.strip()
    case.headers = apitest.dumps([r.model_dump() for r in payload.headers])
    case.params = apitest.dumps([r.model_dump() for r in payload.params])
    case.body_type = payload.body_type
    case.body = payload.body
    case.auth_type = payload.auth_type
    case.auth_value = payload.auth_value
    case.timeout_ms = payload.timeout_ms
    case.expected_status = payload.expected_status
    case.assertions = apitest.dumps([a.model_dump() for a in payload.assertions])
    case.extract = apitest.dumps([{**e.model_dump(), "var": e.var.strip()} for e in payload.extract])
    case.testcase_id = payload.testcase_id
    case.enabled = payload.enabled
    case.description = payload.description


@router.get("/cases")
def list_cases(
    project_id: int = Query(...),
    module: str = Query(""),
    keyword: str = Query(""),
    enabled: bool | None = Query(None),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_project_access(project_id, db, current)
    stmt = select(ApiCase).where(ApiCase.project_id == project_id)
    if module:
        stmt = stmt.where(ApiCase.module == module)
    if enabled is not None:
        stmt = stmt.where(ApiCase.enabled == enabled)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(ApiCase.name.like(like) | ApiCase.path.like(like) | ApiCase.module.like(like))
    cases = list(db.execute(stmt.order_by(ApiCase.module, ApiCase.id)).scalars())
    return [_case_out(db, c) for c in cases]


@router.get("/modules")
def list_modules(project_id: int = Query(...), current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(project_id, db, current)
    rows = db.execute(
        select(ApiCase.module, func.count(ApiCase.id))
        .where(ApiCase.project_id == project_id)
        .group_by(ApiCase.module)
        .order_by(ApiCase.module)
    ).all()
    return [{"module": m or "", "count": n} for m, n in rows]


@router.post("/cases")
def create_case(payload: ApiCaseIn, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate_case(db, payload, current)
    require_can_edit(payload.project_id, db, current)
    case = ApiCase(project_id=payload.project_id, created_by=current.id)
    _apply_case(case, payload)
    db.add(case)
    db.commit()
    db.refresh(case)
    log_op(db, current, "新增", target=f"接口用例#{case.id}", detail=f"{case.method} {case.path} ({case.name})")
    return _case_out(db, case)


class ApiCaseUpdate(BaseModel):
    name: str | None = None
    module: str | None = None
    method: str | None = None
    path: str | None = None
    headers: list[KvIn] | None = None
    params: list[KvIn] | None = None
    body_type: str | None = None
    body: str | None = None
    auth_type: str | None = None
    auth_value: str | None = None
    timeout_ms: int | None = Field(default=None, ge=200, le=120000)
    expected_status: int | None = Field(default=None, ge=0, le=599)
    assertions: list[AssertionIn] | None = None
    extract: list[ExtractIn] | None = None
    testcase_id: int | None = None
    enabled: bool | None = None
    description: str | None = None
    clear_testcase: bool = False


@router.get("/cases/{case_id}")
def get_case(case_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _case_out(db, _case(db, case_id, current))


@router.put("/cases/{case_id}")
def update_case(
    case_id: int, payload: ApiCaseUpdate,
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    case = _case(db, case_id, current)
    require_can_edit(case.project_id, db, current)
    data = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if k != "clear_testcase"}
    if data.get("auth_value") == apitest.MASK:
        # 出库的凭证是脱敏占位符,原样回传表示"没改",保留库里原值
        data.pop("auth_value")
    if payload.clear_testcase:
        data["testcase_id"] = None
    merged = ApiCaseIn(
        project_id=case.project_id,
        name=data.get("name", case.name),
        module=data.get("module", case.module),
        method=data.get("method", case.method),
        path=data.get("path", case.path),
        headers=data.get("headers", apitest.loads(case.headers, [])),
        params=data.get("params", apitest.loads(case.params, [])),
        body_type=data.get("body_type", case.body_type),
        body=data.get("body", case.body),
        auth_type=data.get("auth_type", case.auth_type),
        auth_value=data.get("auth_value", case.auth_value),
        timeout_ms=data.get("timeout_ms", case.timeout_ms),
        expected_status=data.get("expected_status", case.expected_status),
        assertions=data.get("assertions", apitest.loads(case.assertions, [])),
        extract=data.get("extract", apitest.loads(case.extract, [])),
        testcase_id=data.get("testcase_id", case.testcase_id),
        enabled=data.get("enabled", case.enabled),
        description=data.get("description", case.description),
    )
    _validate_case(db, merged, current)
    _apply_case(case, merged)
    db.commit()
    log_op(db, current, "修改", target=f"接口用例#{case.id}", detail=f"{case.method} {case.path} ({case.name})")
    return _case_out(db, case)


@router.delete("/cases/{case_id}")
def delete_case(case_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = _case(db, case_id, current)
    require_can_edit(case.project_id, db, current)
    scenarios = list(db.execute(select(ApiScenario).where(ApiScenario.project_id == case.project_id)).scalars())
    # 场景步骤是 JSON,删除用例不会自动摘掉它;告知用户哪些场景受影响,执行时该步会被跳过
    used_by = [
        s.name for s in scenarios
        if any(_to_int(st.get("api_case_id")) == case.id
               for st in apitest.loads(s.steps, []) if isinstance(st, dict))
    ]
    name = case.name
    db.delete(case)
    db.commit()
    log_op(db, current, "删除", target=f"接口用例#{case_id}", detail=name)
    return {"ok": True, "referenced_by_scenarios": used_by}


# ===================== 执行接口用例 =====================
class RunCaseIn(BaseModel):
    env_id: int | None = None
    variables: dict[str, str] = {}
    plan_id: int | None = None
    stage: str = "SIT"


@router.post("/cases/{case_id}/run")
def run_case(
    case_id: int, payload: RunCaseIn,
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    case = _case(db, case_id, current)
    require_can_edit(case.project_id, db, current)
    if payload.stage not in STAGES:
        raise HTTPException(status_code=400, detail="阶段只能是 SIT/UAT/PRE")
    env = _env(db, case.project_id, payload.env_id)
    plan = _plan(db, case.project_id, payload.plan_id)
    run, info = _execute(
        db, case, env, dict(payload.variables), current, "manual", uuid.uuid4().hex[:16],
        plan=plan, stage=payload.stage,
    )
    db.commit()
    log_op(db, current, "执行", target=f"接口用例#{case.id}",
           detail=f"{info['status']} HTTP {run.status_code or '-'} {run.duration_ms}ms")
    return _run_out(run, detail=True)


class BatchRunIn(BaseModel):
    project_id: int
    case_ids: list[int] = Field(default_factory=list, max_length=MAX_BATCH_CASES)
    only_enabled: bool = True
    module: str = ""
    env_id: int | None = None
    variables: dict[str, str] = {}
    plan_id: int | None = None
    stage: str = "SIT"
    stop_on_fail: bool = False


@router.post("/cases/batch-run")
def batch_run(payload: BatchRunIn, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_project_access(payload.project_id, db, current)
    require_can_edit(payload.project_id, db, current)
    if payload.stage not in STAGES:
        raise HTTPException(status_code=400, detail="阶段只能是 SIT/UAT/PRE")

    stmt = select(ApiCase).where(ApiCase.project_id == payload.project_id)
    if payload.case_ids:
        stmt = stmt.where(ApiCase.id.in_(payload.case_ids))
    if payload.module:
        stmt = stmt.where(ApiCase.module == payload.module)
    if payload.only_enabled:
        stmt = stmt.where(ApiCase.enabled == True)  # noqa: E712
    if payload.case_ids:
        # 显式给的顺序就是执行顺序:批量内变量按序传递,不能按模块重排
        cases = list(db.execute(stmt).scalars())
        order = {cid: i for i, cid in enumerate(payload.case_ids)}
        cases.sort(key=lambda c: order[c.id])
    else:
        cases = list(db.execute(stmt.order_by(ApiCase.module, ApiCase.id)).scalars())
    if not cases:
        raise HTTPException(status_code=400, detail="没有符合条件的接口用例")
    if len(cases) > MAX_BATCH_CASES:
        raise HTTPException(status_code=400, detail=f"单次最多执行 {MAX_BATCH_CASES} 条,当前命中 {len(cases)} 条")

    env = _env(db, payload.project_id, payload.env_id)
    plan = _plan(db, payload.project_id, payload.plan_id)
    batch_id = uuid.uuid4().hex[:16]
    variables = dict(payload.variables)
    runs, errors = [], []

    for idx, case in enumerate(cases):
        try:
            run, info = _execute(db, case, env, variables, current, "batch", batch_id,
                                 step_index=idx, plan=plan, stage=payload.stage)
            runs.append(run)
            if payload.stop_on_fail and not info["passed"]:
                break
        except HTTPException as e:
            errors.append({"case_id": case.id, "name": case.name, "error": str(e.detail)})

    db.commit()
    passed = sum(1 for r in runs if r.passed)
    skipped = len(cases) - len(runs) - len(errors)
    log_op(db, current, "批量执行", target=f"项目#{payload.project_id}",
           detail=f"接口用例 {len(runs)} 条: 通过 {passed}, 未通过 {len(runs) - passed}, 配置错误 {len(errors)}")
    return {
        "batch_id": batch_id, "total": len(cases), "executed": len(runs),
        "passed": passed, "failed": len(runs) - passed, "skipped": skipped,
        "errors": errors, "env_id": env.id if env else None,
        "duration_ms": sum(r.duration_ms for r in runs),
        "runs": [_run_out(r) for r in runs],
    }


@router.get("/cases/{case_id}/runs")
def case_runs(
    case_id: int, limit: int = Query(20, ge=1, le=200),
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    case = _case(db, case_id, current)
    rows = db.execute(
        select(ApiRun).where(ApiRun.api_case_id == case.id)
        .order_by(ApiRun.executed_at.desc(), ApiRun.id.desc()).limit(limit)
    ).scalars()
    return [_run_out(r) for r in rows]


# ===================== 场景编排 =====================
class ScenarioStepIn(BaseModel):
    api_case_id: int
    name: str = ""
    on_fail: str = "stop"  # stop/continue
    variables: list[KvIn] = []


class ScenarioIn(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    variables: list[KvIn] = []
    steps: list[ScenarioStepIn] = Field(default_factory=list, max_length=MAX_SCENARIO_STEPS)
    enabled: bool = True


class ScenarioUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    variables: list[KvIn] | None = None
    steps: list[ScenarioStepIn] | None = None
    enabled: bool | None = None


def _validate_scenario(db: Session, payload: ScenarioIn, current: User) -> None:
    require_project_access(payload.project_id, db, current)
    if not payload.steps:
        raise HTTPException(status_code=400, detail="场景至少要有一个步骤")
    for step in payload.steps:
        if step.on_fail not in ("stop", "continue"):
            raise HTTPException(status_code=400, detail="失败处理只能是 stop(中断) 或 continue(继续)")
        case = db.get(ApiCase, step.api_case_id)
        if not case:
            raise HTTPException(status_code=400, detail=f"接口用例#{step.api_case_id} 不存在")
        if case.project_id != payload.project_id:
            raise HTTPException(status_code=400, detail=f"接口用例「{case.name}」不属于该项目,不能编入场景")
    for row in payload.variables:
        if not VAR_NAME_RE.match(row.key.strip()):
            raise HTTPException(status_code=400, detail=f"变量名「{row.key}」只能由字母、数字、下划线组成且不以数字开头")


def _scenario_out(db: Session, s: ApiScenario) -> dict:
    steps = [st for st in apitest.loads(s.steps, []) if isinstance(st, dict)]
    ids = [_to_int(st.get("api_case_id")) for st in steps]
    ids = [i for i in ids if i]
    names = {}
    if ids:
        for cid, cname in db.execute(select(ApiCase.id, ApiCase.name).where(ApiCase.id.in_(ids))).all():
            names[cid] = cname
    return {
        "id": s.id, "project_id": s.project_id, "name": s.name, "description": s.description,
        "variables": apitest.loads(s.variables, []),
        "steps": [{**st, "api_case_name": names.get(_to_int(st.get("api_case_id")), "")} for st in steps],
        "enabled": s.enabled, "created_at": _stamp(s.created_at), "updated_at": _stamp(s.updated_at),
        "last_run_at": _stamp(s.last_run_at), "last_status": s.last_status,
        "step_count": len(steps),
    }


@router.get("/scenarios")
def list_scenarios(
    project_id: int = Query(...), keyword: str = Query(""),
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    require_project_access(project_id, db, current)
    stmt = select(ApiScenario).where(ApiScenario.project_id == project_id)
    if keyword:
        stmt = stmt.where(ApiScenario.name.like(f"%{keyword.strip()}%"))
    rows = list(db.execute(stmt.order_by(ApiScenario.id.desc())).scalars())
    return [_scenario_out(db, s) for s in rows]


@router.post("/scenarios")
def create_scenario(payload: ScenarioIn, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate_scenario(db, payload, current)
    require_can_edit(payload.project_id, db, current)
    sc = ApiScenario(
        project_id=payload.project_id, name=payload.name.strip(), description=payload.description,
        variables=apitest.dumps([r.model_dump() for r in payload.variables]),
        steps=apitest.dumps([s.model_dump() for s in payload.steps]),
        enabled=payload.enabled, created_by=current.id,
    )
    db.add(sc)
    db.commit()
    db.refresh(sc)
    log_op(db, current, "新增", target=f"接口场景#{sc.id}", detail=f"{sc.name}({len(payload.steps)} 步)")
    return _scenario_out(db, sc)


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _scenario_out(db, _scenario(db, scenario_id, current))


@router.put("/scenarios/{scenario_id}")
def update_scenario(
    scenario_id: int, payload: ScenarioUpdate,
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    sc = _scenario(db, scenario_id, current)
    require_can_edit(sc.project_id, db, current)
    data = payload.model_dump(exclude_unset=True)
    merged = ScenarioIn(
        project_id=sc.project_id,
        name=data.get("name", sc.name),
        description=data.get("description", sc.description),
        variables=data.get("variables", apitest.loads(sc.variables, [])),
        steps=data.get("steps", apitest.loads(sc.steps, [])),
        enabled=data.get("enabled", sc.enabled),
    )
    _validate_scenario(db, merged, current)
    sc.name = merged.name.strip()
    sc.description = merged.description
    sc.variables = apitest.dumps([r.model_dump() for r in merged.variables])
    sc.steps = apitest.dumps([s.model_dump() for s in merged.steps])
    sc.enabled = merged.enabled
    db.commit()
    log_op(db, current, "修改", target=f"接口场景#{sc.id}", detail=f"{sc.name}({len(merged.steps)} 步)")
    return _scenario_out(db, sc)


@router.delete("/scenarios/{scenario_id}")
def delete_scenario(scenario_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sc = _scenario(db, scenario_id, current)
    require_can_edit(sc.project_id, db, current)
    name = sc.name
    db.delete(sc)
    db.commit()
    log_op(db, current, "删除", target=f"接口场景#{scenario_id}", detail=name)
    return {"ok": True}


@router.post("/scenarios/{scenario_id}/run")
def run_scenario(
    scenario_id: int, payload: RunCaseIn,
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    sc = _scenario(db, scenario_id, current)
    require_can_edit(sc.project_id, db, current)
    if payload.stage not in STAGES:
        raise HTTPException(status_code=400, detail="阶段只能是 SIT/UAT/PRE")
    steps = [s for s in apitest.loads(sc.steps, []) if isinstance(s, dict) and s.get("api_case_id")]
    if not steps:
        raise HTTPException(status_code=400, detail="场景没有可执行的步骤")

    env = _env(db, sc.project_id, payload.env_id)
    plan = _plan(db, sc.project_id, payload.plan_id)
    batch_id = uuid.uuid4().hex[:16]
    variables = {str(r.get("key", "")).strip(): str(r.get("value", "")) for r in apitest.loads(sc.variables, []) if r.get("key")}
    variables.update(payload.variables)

    runs, skipped = [], []
    status = "通过"
    for idx, step in enumerate(steps):
        case = db.get(ApiCase, _to_int(step["api_case_id"]))
        if not case:
            skipped.append({"step_index": idx, "api_case_id": step["api_case_id"], "reason": "接口用例已被删除"})
            continue
        for row in step.get("variables") or []:
            if isinstance(row, dict) and row.get("key"):
                variables[str(row["key"]).strip()] = str(row.get("value", ""))
        run, info = _execute(db, case, env, variables, current, "scenario", batch_id,
                             kind="scenario", scenario_id=sc.id, step_index=idx, plan=plan, stage=payload.stage)
        runs.append(run)
        if not info["passed"]:
            status = "失败"
            if str(step.get("on_fail", "stop")) == "stop":
                skipped.extend({"step_index": i, "api_case_id": steps[i].get("api_case_id"), "reason": "前序步骤失败,已中断"}
                               for i in range(idx + 1, len(steps)))
                break

    sc.last_run_at = datetime.now()
    sc.last_status = status
    db.commit()
    passed = sum(1 for r in runs if r.passed)
    log_op(db, current, "执行", target=f"接口场景#{sc.id}",
           detail=f"{sc.name}: {status},共 {len(steps)} 步,执行 {len(runs)} 步,通过 {passed}")
    return {
        "batch_id": batch_id, "scenario_id": sc.id, "name": sc.name, "status": status,
        "total_steps": len(steps), "executed": len(runs), "passed": passed, "failed": len(runs) - passed,
        "skipped": skipped, "variables": variables,
        "duration_ms": sum(r.duration_ms for r in runs),
        "runs": [_run_out(r, detail=True) for r in runs],
    }


@router.get("/scenarios/{scenario_id}/runs")
def scenario_runs(
    scenario_id: int, limit: int = Query(20, ge=1, le=200),
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    sc = _scenario(db, scenario_id, current)
    rows = db.execute(
        select(ApiRun).where(ApiRun.scenario_id == sc.id)
        .order_by(ApiRun.executed_at.desc(), ApiRun.id.desc()).limit(limit)
    ).scalars()
    return [_run_out(r) for r in rows]


# ===================== 执行记录与统计 =====================
@router.get("/runs")
def list_runs(
    project_id: int = Query(...),
    kind: str = Query(""),
    passed: bool | None = Query(None),
    api_case_id: int | None = Query(None),
    scenario_id: int | None = Query(None),
    batch_id: str = Query(""),
    env_id: int | None = Query(None),
    days: int = Query(0, ge=0, le=365),
    limit: int = Query(50, ge=1, le=500),
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    require_project_access(project_id, db, current)
    stmt = select(ApiRun).where(ApiRun.project_id == project_id)
    if kind:
        stmt = stmt.where(ApiRun.kind == kind)
    if passed is not None:
        stmt = stmt.where(ApiRun.passed == passed)
    if api_case_id:
        stmt = stmt.where(ApiRun.api_case_id == api_case_id)
    if scenario_id:
        stmt = stmt.where(ApiRun.scenario_id == scenario_id)
    if batch_id:
        stmt = stmt.where(ApiRun.batch_id == batch_id)
    if env_id:
        stmt = stmt.where(ApiRun.env_id == env_id)
    if days:
        stmt = stmt.where(ApiRun.executed_at >= datetime.now() - timedelta(days=days))
    rows = list(db.execute(stmt.order_by(ApiRun.executed_at.desc(), ApiRun.id.desc()).limit(limit)).scalars())
    return [_run_out(r) for r in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    run = db.get(ApiRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    require_project_access(run.project_id, db, current)
    return _run_out(run, detail=True)


@router.get("/stats")
def stats(
    project_id: int = Query(...), days: int = Query(7, ge=1, le=90),
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    require_project_access(project_id, db, current)
    since = datetime.now() - timedelta(days=days)

    total_cases = db.execute(select(func.count(ApiCase.id)).where(ApiCase.project_id == project_id)).scalar_one()
    enabled_cases = db.execute(
        select(func.count(ApiCase.id)).where(ApiCase.project_id == project_id, ApiCase.enabled == True)  # noqa: E712
    ).scalar_one()
    scenario_count = db.execute(select(func.count(ApiScenario.id)).where(ApiScenario.project_id == project_id)).scalar_one()

    runs = db.execute(
        select(func.count(ApiRun.id), PASSED_COUNT, func.avg(ApiRun.duration_ms))
        .where(ApiRun.project_id == project_id)
    ).one()
    recent = db.execute(
        select(func.count(ApiRun.id), PASSED_COUNT)
        .where(ApiRun.project_id == project_id, ApiRun.executed_at >= since)
    ).one()

    # 每条用例只取最近一次结果,口径与功能用例通过率一致
    latest = db.execute(
        select(ApiRun.api_case_id, ApiRun.passed)
        .where(ApiRun.project_id == project_id, ApiRun.kind == "case", ApiRun.api_case_id.isnot(None))
        .order_by(ApiRun.api_case_id, ApiRun.executed_at.desc(), ApiRun.id.desc())
    ).all()
    seen, latest_pass = set(), 0
    for cid, ok in latest:
        if cid in seen:
            continue
        seen.add(cid)
        latest_pass += 1 if ok else 0

    by_day = db.execute(
        select(func.date(ApiRun.executed_at), func.count(ApiRun.id), PASSED_COUNT)
        .where(ApiRun.project_id == project_id, ApiRun.executed_at >= since)
        .group_by(func.date(ApiRun.executed_at)).order_by(func.date(ApiRun.executed_at))
    ).all()

    failures = db.execute(
        select(ApiRun.name, func.count(ApiRun.id))
        .where(ApiRun.project_id == project_id, ApiRun.passed == False, ApiRun.executed_at >= since)  # noqa: E712
        .group_by(ApiRun.name).order_by(func.count(ApiRun.id).desc()).limit(10)
    ).all()

    never_run = db.execute(
        select(func.count(ApiCase.id)).where(ApiCase.project_id == project_id, ApiCase.last_run_at.is_(None))
    ).scalar_one()

    return {
        "project_id": project_id,
        "days": days,
        "cases": {"total": total_cases, "enabled": enabled_cases, "never_run": never_run},
        "scenarios": scenario_count,
        "runs": {
            "total": runs[0] or 0, "passed": int(runs[1] or 0),
            "pass_rate": round(int(runs[1] or 0) * 100.0 / runs[0], 1) if runs[0] else 0.0,
            "avg_duration_ms": int(runs[2] or 0),
        },
        "recent": {
            "total": recent[0] or 0, "passed": int(recent[1] or 0),
            "pass_rate": round(int(recent[1] or 0) * 100.0 / recent[0], 1) if recent[0] else 0.0,
        },
        "latest_pass_rate": round(latest_pass * 100.0 / len(seen), 1) if seen else 0.0,
        "trend": [{"date": str(d), "total": int(t or 0), "passed": int(p or 0)} for d, t, p in by_day],
        "top_failures": [{"name": n, "count": int(c)} for n, c in failures],
    }


# ===================== 失败一键提缺陷 =====================
class ToDefectIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    severity: str = ""
    priority: str = ""
    assignee_id: int | None = None
    description: str = ""


@router.post("/runs/{run_id}/to-defect")
def run_to_defect(
    run_id: int, payload: ToDefectIn,
    current: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """把一条失败的接口执行记录转成缺陷,描述里带上请求响应快照,免得开发再问一遍"""
    run = db.get(ApiRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="执行记录不存在")
    require_project_access(run.project_id, db, current)
    require_can_edit(run.project_id, db, current)

    severity = payload.severity.strip() or dictionaries.top_label(db, "defect_severity", run.project_id) or "一般"
    dictionaries.check_400(db, "defect_severity", severity, run.project_id)
    priority = payload.priority.strip() or dictionaries.top_label(db, "defect_priority", run.project_id) or "P1"
    dictionaries.check_400(db, "defect_priority", priority, run.project_id)

    if run.passed:
        raise HTTPException(status_code=400, detail="这条执行记录是通过的,不需要提缺陷")

    failed = [i for i in apitest.loads(run.assertion_results, []) if not i.get("passed")]
    parts = [
        f"接口: {run.method} {run.url}",
        f"结果: HTTP {run.status_code or '-'} · {run.duration_ms}ms · {run.error or '断言未通过'}",
    ]
    if failed:
        parts.append("未通过断言:")
        parts.extend(f"- [{i.get('source')} {i.get('expr') or ''}] {i.get('message')}" for i in failed[:10])
    if run.request_body:
        parts.append(f"请求体:\n{run.request_body[:2000]}")
    if run.response_body:
        parts.append(f"响应体:\n{run.response_body[:4000]}")
    if payload.description.strip():
        parts.insert(1, payload.description.strip())
    parts.append(f"来源: 接口执行记录#{run.id}" + (f"(场景步骤 {run.step_index + 1})" if run.kind == "scenario" else ""))

    defect = Defect(
        title=payload.title.strip(),
        description="\n\n".join(parts),
        severity=severity, priority=priority, status="新建",
        testcase_id=run.testcase_id, run_id=run.run_id,
        project_id=run.project_id, reporter_id=current.id, assignee_id=payload.assignee_id,
    )
    db.add(defect)
    db.commit()
    db.refresh(defect)
    log_op(db, current, "新增", target=f"缺陷#{defect.id}", detail=f"由接口执行记录#{run.id} 转出: {defect.title}")
    return {"id": defect.id, "title": defect.title, "severity": defect.severity, "priority": defect.priority,
            "testcase_id": defect.testcase_id, "run_id": defect.run_id}
