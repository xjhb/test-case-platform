from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Table, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(64), default="")
    role: Mapped[str] = mapped_column(String(16), default="member")  # admin / member
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # 外包人员信息字段
    employee_no: Mapped[str] = mapped_column(String(64), default="", index=True)  # 员工编号
    category: Mapped[str] = mapped_column(String(32), default="")  # 员工类别
    room: Mapped[str] = mapped_column(String(64), default="")  # 室
    group_name: Mapped[str] = mapped_column("group", String(64), default="")  # 组(列名group是保留字)
    join_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 入职时间
    vendor: Mapped[str] = mapped_column(String(128), default="")  # 供应商名称
    system_name: Mapped[str] = mapped_column(String(128), default="")  # 系统名称
    terminal_no: Mapped[str] = mapped_column(String(64), default="", index=True)  # 终端号
    employment_status: Mapped[str] = mapped_column(String(16), default="在职")  # 在职状态
    password_updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())  # 密码最后更新时间
    # 是否必须修改密码(管理员重置后置1,改密成功后清零)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    
    # 个人信息字段
    email: Mapped[str] = mapped_column(String(128), default="")  # 邮箱
    phone: Mapped[str] = mapped_column(String(32), default="")  # 手机号


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # 新增字段
    project_no: Mapped[str] = mapped_column(String(64), default="")  # 项目编号
    level: Mapped[str] = mapped_column(String(32), default="")  # 项目等级
    project_type: Mapped[str] = mapped_column(String(64), default="")  # 项目类型
    test_manager: Mapped[str] = mapped_column(String(64), default="")  # 测试经理
    tech_manager: Mapped[str] = mapped_column(String(64), default="")  # 技术经理
    sa: Mapped[str] = mapped_column(String(64), default="")  # SA
    is_key_project: Mapped[bool] = mapped_column(Boolean, default=False)  # 是否重点项目
    is_started: Mapped[bool] = mapped_column(Boolean, default=False)  # 启动状态
    starred: Mapped[bool] = mapped_column(Boolean, default=False)  # 关注(星标)
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("project_templates.id", ondelete="SET NULL"), nullable=True, index=True
    )  # 创建时套用的模板,仅作溯源记录
    default_sit_days: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 项目级SIT默认天数,空则取全局配置
    default_uat_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    default_pre_days: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TestCase(Base):
    __tablename__ = "testcases"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    module: Mapped[str] = mapped_column(String(128), default="")
    title: Mapped[str] = mapped_column(String(255), index=True)
    precondition: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(8), default="P1")  # P0/P1/P2/P3
    status: Mapped[str] = mapped_column(String(16), default="未执行")  # 未执行/通过/失败/阻塞
    review_status: Mapped[str] = mapped_column(String(16), default="草稿")  # 草稿/评审中/已批准/已驳回
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_comment: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("testcase_folders.id", ondelete="SET NULL"), nullable=True, index=True)  # 所属文件夹


class TestPlan(Base):
    __tablename__ = "testplans"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version: Mapped[str] = mapped_column(String(64))  # 版本/轮次,如 v1.0
    current_stage: Mapped[str] = mapped_column(String(8), default="SIT")  # SIT/UAT/PRE
    status: Mapped[str] = mapped_column(String(16), default="进行中")  # 进行中/已完成
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # 三阶段时间限制
    sit_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sit_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    uat_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    uat_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    pre_start: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    pre_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TestRun(Base):
    __tablename__ = "testruns"

    id: Mapped[int] = mapped_column(primary_key=True)
    testcase_id: Mapped[int] = mapped_column(ForeignKey("testcases.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("testplans.id", ondelete="CASCADE"), index=True, nullable=True)
    stage: Mapped[str] = mapped_column(String(8), default="SIT")  # SIT/UAT/PRE
    status: Mapped[str] = mapped_column(String(16))  # 通过/失败/阻塞
    remark: Mapped[str] = mapped_column(Text, default="")
    screenshot: Mapped[str] = mapped_column(String(500), default="")  # 通过时的成功截图URL
    executed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    executed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    round_id: Mapped[int | None] = mapped_column(ForeignKey("test_rounds.id", ondelete="SET NULL"), nullable=True, index=True)  # 所属轮次
    duration_seconds: Mapped[int | None] = mapped_column(nullable=True)  # 执行耗时(秒),自动化回传
    env_id: Mapped[int | None] = mapped_column(ForeignKey("test_environments.id", ondelete="SET NULL"), nullable=True, index=True)  # 执行环境


# ===================== 计划-用例 圈选范围(快照) =====================
class PlanTestCase(Base):
    """计划实际纳入的用例集合。统计分母以此为准;未圈选时回退到项目全部用例。"""
    __tablename__ = "plan_testcases"

    plan_id: Mapped[int] = mapped_column(ForeignKey("testplans.id", ondelete="CASCADE"), primary_key=True)
    testcase_id: Mapped[int] = mapped_column(ForeignKey("testcases.id", ondelete="CASCADE"), primary_key=True, index=True)
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ===================== 测试环境台账 =====================
class TestEnvironment(Base):
    """项目下的测试环境。执行记录归属到具体环境,便于区分机器、版本与问题定位。"""
    __tablename__ = "test_environments"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    stage: Mapped[str] = mapped_column(String(8), default="SIT")  # 主要服务的阶段 SIT/UAT/PRE
    status: Mapped[str] = mapped_column(String(16), default="可用")  # 可用/占用中/维护中/已停用
    url: Mapped[str] = mapped_column(String(500), default="")  # 访问地址
    version: Mapped[str] = mapped_column(String(64), default="")  # 部署版本
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    remark: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# ===================== 阶段准入/准出门禁 =====================
class StageGate(Base):
    """按项目+阶段配置的门禁规则,阶段推进与计划完成时强制校验。"""
    __tablename__ = "stage_gates"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(8))  # SIT/UAT/PRE
    kind: Mapped[str] = mapped_column(String(8))  # 准入/准出
    rule: Mapped[str] = mapped_column(String(32))  # 规则键,见 app/gates.py
    threshold: Mapped[int] = mapped_column(default=0)  # 阈值(百分比或条数)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# ===================== 结构化用例步骤 =====================
class TestCaseStep(Base):
    """用例步骤(逐步给出操作与预期结果)"""
    __tablename__ = "testcase_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    testcase_id: Mapped[int] = mapped_column(ForeignKey("testcases.id", ondelete="CASCADE"), index=True)
    step_no: Mapped[int] = mapped_column(Integer, default=1)
    action: Mapped[str] = mapped_column(Text, default="")  # 操作步骤
    expected: Mapped[str] = mapped_column(Text, default="")  # 预期结果
    data: Mapped[str] = mapped_column(Text, default="")  # 测试数据(参数化占位)


class StepResult(Base):
    """执行时逐步骤的实际结果;整条用例状态由步骤结果推导"""
    __tablename__ = "testcase_step_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("testruns.id", ondelete="CASCADE"), index=True)
    step_id: Mapped[int] = mapped_column(ForeignKey("testcase_steps.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="未执行")  # 通过/失败/阻塞/未执行
    actual: Mapped[str] = mapped_column(Text, default="")  # 实际结果
    screenshot: Mapped[str] = mapped_column(String(500), default="")


# 成员-项目 多对多分配表(成员只能看到分配给自己的项目)
user_projects = Table(
    "user_projects",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("project_id", ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
)


class OperationLog(Base):
    __tablename__ = "operation_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(64), default="")  # 冗余存用户名,避免用户删除后日志无主
    action: Mapped[str] = mapped_column(String(32), index=True)  # 登录/创建/编辑/删除/执行/推进/导入/导出/分配
    target: Mapped[str] = mapped_column(String(128), default="")  # 操作对象描述,如"用例#12"
    detail: Mapped[str] = mapped_column(Text, default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    # 防篡改哈希链:见 app/audit.py
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    row_hash: Mapped[str] = mapped_column(String(64), default="", index=True)


class AuditChainState(Base):
    """链头单行表:记录最后一条日志的哈希,写入时靠它的行锁串行化并发的日志追加。"""

    __tablename__ = "audit_chain_state"

    id: Mapped[int] = mapped_column(primary_key=True)  # 恒为 1
    last_log_id: Mapped[int] = mapped_column(default=0)
    head_hash: Mapped[str] = mapped_column(String(64), default="")
    log_count: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SystemConfig(Base):
    __tablename__ = "system_config"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_timeout_minutes: Mapped[int] = mapped_column(default=30)  # 登录超时(分钟)
    password_expire_days: Mapped[int] = mapped_column(default=30)  # 密码有效期(天)
    password_remind_days: Mapped[int] = mapped_column(default=10)  # 到期前提醒天数
    default_sit_days: Mapped[int] = mapped_column(default=7)  # SIT默认天数
    default_uat_days: Mapped[int] = mapped_column(default=5)  # UAT默认天数
    default_pre_days: Mapped[int] = mapped_column(default=3)  # PRE默认天数
    stage_remind_days: Mapped[int] = mapped_column(default=3)  # 阶段到期前提醒天数
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))  # 团队名称
    system: Mapped[str] = mapped_column(String(128), default="")  # 所属系统
    description: Mapped[str] = mapped_column(Text, default="")  # 团队说明
    leader_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # 团队负责人
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# 团队-成员 多对多(成员额外有部门字段)
team_members = Table(
    "team_members",
    Base.metadata,
    Column("team_id", ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("department", String(128), default=""),  # 部门
)


class Defect(Base):
    __tablename__ = "defects"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16), default="一般", server_default="一般")  # 致命/严重/一般/提示
    priority: Mapped[str] = mapped_column(String(8), default="P1")  # P0/P1/P2/P3
    status: Mapped[str] = mapped_column(String(16), default="新建")  # 新建/处理中/已修复/已验证/关闭/重新打开
    testcase_id: Mapped[int | None] = mapped_column(ForeignKey("testcases.id", ondelete="SET NULL"), nullable=True, index=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("testplans.id", ondelete="SET NULL"), nullable=True, index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("testruns.id", ondelete="SET NULL"), nullable=True, index=True)  # 关联执行记录
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id"))  # 提交人
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # 指派人
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DefectAttachment(Base):
    """缺陷附件(日志、截图、文档等),文件落在 uploads/defects 下"""

    __tablename__ = "defect_attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    defect_id: Mapped[int] = mapped_column(ForeignKey("defects.id", ondelete="CASCADE"), index=True)
    stored_name: Mapped[str] = mapped_column(String(255))  # 磁盘上的文件名
    original_name: Mapped[str] = mapped_column(String(255))  # 上传时的原始文件名
    content_type: Mapped[str] = mapped_column(String(128), default="")
    size: Mapped[int] = mapped_column(default=0)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TestCaseVersion(Base):
    __tablename__ = "testcase_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    testcase_id: Mapped[int] = mapped_column(ForeignKey("testcases.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(default=1)  # 版本号
    module: Mapped[str] = mapped_column(String(128), default="")
    title: Mapped[str] = mapped_column(String(255))
    precondition: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(8), default="P1")
    changed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    change_summary: Mapped[str] = mapped_column(String(255), default="")  # 修改说明


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)  # 接收人
    type: Mapped[str] = mapped_column(String(32), index=True)  # defect_assigned / defect_verify / review_assigned / review_result / stage_expiring
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(255), default="")  # 前端跳转链接
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    push_result: Mapped[str] = mapped_column(String(255), default="")  # 外部通道投递结果,空表示尚未投递或未启用
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class TestReport(Base):
    __tablename__ = "test_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("testplans.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(8), default="SIT")  # SIT/UAT/PRE
    title: Mapped[str] = mapped_column(String(255))
    total_cases: Mapped[int] = mapped_column(default=0)
    passed_cases: Mapped[int] = mapped_column(default=0)
    failed_cases: Mapped[int] = mapped_column(default=0)
    blocked_cases: Mapped[int] = mapped_column(default=0)
    unexecuted_cases: Mapped[int] = mapped_column(default=0)
    pass_rate: Mapped[float] = mapped_column(default=0.0)
    defect_count: Mapped[int] = mapped_column(default=0)
    critical_defects: Mapped[int] = mapped_column(default=0)
    generated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    generated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    summary: Mapped[str] = mapped_column(Text, default="")  # 报告总结(JSON格式存储详细数据)


class Requirement(Base):
    __tablename__ = "requirements"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    req_no: Mapped[str] = mapped_column(String(64), index=True)  # 需求编号
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(8), default="中")  # 高/中/低
    status: Mapped[str] = mapped_column(String(16), default="待处理")  # 待处理/进行中/已完成/已关闭
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# 需求-用例 多对多关系
requirement_testcases = Table(
    "requirement_testcases",
    Base.metadata,
    Column("requirement_id", ForeignKey("requirements.id", ondelete="CASCADE"), primary_key=True),
    Column("testcase_id", ForeignKey("testcases.id", ondelete="CASCADE"), primary_key=True),
)


# ===================== P2: RBAC 项目角色 =====================
class ProjectRole(Base):
    """项目级角色: manager(项目经理) / test_lead(测试负责人) / tester(测试员) / viewer(只读)"""
    __tablename__ = "project_roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="tester")  # manager / test_lead / tester / viewer


# ===================== P2: 系统角色定义 =====================
class RoleDefinition(Base):
    """系统级角色定义，由 admin 创建/管理，供所有项目使用"""
    __tablename__ = "role_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    role_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # 角色代码，如 manager/test_lead
    role_name: Mapped[str] = mapped_column(String(64))  # 角色名称，如 "测试经理"
    description: Mapped[str] = mapped_column(Text, default="")  # 角色描述
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)  # 是否系统内置角色（不可删除）
    sort_order: Mapped[int] = mapped_column(Integer, default=0)  # 排序
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# ===================== P2: 用例目录树 =====================
class TestCaseFolder(Base):
    __tablename__ = "testcase_folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("testcase_folders.id", ondelete="CASCADE"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ===================== P2: 测试轮次 =====================
class TestRound(Base):
    """计划下的测试轮次(第1轮/第2轮/回归轮等)"""
    __tablename__ = "test_rounds"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("testplans.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))  # 如 "第1轮" / "回归轮"
    round_number: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(16), default="进行中")  # 进行中/已完成
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ===================== P2: 标签系统 =====================
class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64), index=True)
    color: Mapped[str] = mapped_column(String(16), default="#409EFF")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# 用例-标签 多对多
testcase_tags = Table(
    "testcase_tags",
    Base.metadata,
    Column("testcase_id", ForeignKey("testcases.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


# ===================== P2: 自定义字段 =====================
class CustomField(Base):
    """项目级自定义字段定义"""
    __tablename__ = "custom_fields"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))  # 字段名
    field_type: Mapped[str] = mapped_column(String(16), default="text")  # text / select / number / date
    options: Mapped[str] = mapped_column(Text, default="")  # select类型的选项(JSON数组)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class CustomFieldValue(Base):
    """用例的自定义字段值"""
    __tablename__ = "custom_field_values"

    id: Mapped[int] = mapped_column(primary_key=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("custom_fields.id", ondelete="CASCADE"), index=True)
    testcase_id: Mapped[int] = mapped_column(ForeignKey("testcases.id", ondelete="CASCADE"), index=True)
    value: Mapped[str] = mapped_column(Text, default="")


# ===================== 外部集成:回调事件与外部缺陷映射 =====================
class WebhookEvent(Base):
    """外部系统回调原始记录:先落库再处理,避免事件丢失"""
    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32), index=True)  # jenkins/jira/zentao/gitlab/github
    event_type: Mapped[str] = mapped_column(String(64), default="")
    external_key: Mapped[str] = mapped_column(String(128), default="", index=True)  # 外部主键,便于幂等
    payload: Mapped[str] = mapped_column(Text, default="")  # 原始 JSON
    handle_result: Mapped[str] = mapped_column(String(32), default="已接收")  # 已建缺陷/已更新/未识别/已忽略
    handle_note: Mapped[str] = mapped_column(Text, default="")
    received_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class DefectExternal(Base):
    """本地缺陷与外部系统(Jira/禅道)工单的对应关系"""
    __tablename__ = "defect_external_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    defect_id: Mapped[int] = mapped_column(ForeignKey("defects.id", ondelete="CASCADE"), index=True)
    system: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(128), index=True)
    external_url: Mapped[str] = mapped_column(String(500), default="")
    synced_status: Mapped[str] = mapped_column(String(32), default="")
    synced_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


# ===================== P2-3: 数据字典 =====================
class DictItem(Base):
    """可配置枚举项:project_id 为空表示全局默认项,项目级同名项覆盖全局项"""

    __tablename__ = "dict_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    dict_key: Mapped[str] = mapped_column(String(32), index=True)  # case_priority/case_module/...
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    label: Mapped[str] = mapped_column(String(64))  # 选项文本,同时是入库值
    color: Mapped[str] = mapped_column(String(16), default="")  # 标签色:danger/warning/success/info/primary
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    is_urgent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # 计入"紧急"口径
    builtin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # 内置默认项,不可删除
    remark: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# ===================== P2-3: 项目模板 =====================
class ProjectTemplate(Base):
    """新建项目时可套用的默认配置包:阶段天数、门禁、自定义字段、标签、字典项"""

    __tablename__ = "project_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    stage_days: Mapped[str] = mapped_column(String(64), default="")  # JSON: {"SIT":7,"UAT":5,"PRE":3}
    gates: Mapped[str] = mapped_column(Text, default="")  # JSON: [{stage,kind,rule,threshold}]
    custom_fields: Mapped[str] = mapped_column(Text, default="")  # JSON: [{name,field_type,options,required}]
    tags: Mapped[str] = mapped_column(Text, default="")  # JSON: [{name,color}]
    dict_items: Mapped[str] = mapped_column(Text, default="")  # JSON: [{dict_key,label,color,sort_order,is_urgent}]
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# ===================== P2-6: 接口测试 =====================
class ApiCase(Base):
    """接口用例:一条可重复执行的 HTTP 请求 + 断言 + 变量提取。

    请求内容里的 ${var} 在执行时用变量表替换;path 以 / 开头时拼到所选环境的 url 上。
    """

    __tablename__ = "api_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    module: Mapped[str] = mapped_column(String(64), default="", index=True)  # 业务分组,如 账户服务
    method: Mapped[str] = mapped_column(String(8), default="GET")
    path: Mapped[str] = mapped_column(String(500), default="")  # 绝对地址或以 / 开头的相对路径
    headers: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [{key,value,enabled}]
    params: Mapped[str] = mapped_column(Text, default="[]")  # JSON: query 参数 [{key,value,enabled}]
    body_type: Mapped[str] = mapped_column(String(16), default="none")  # none/json/form/raw
    body: Mapped[str] = mapped_column(Text, default="")
    auth_type: Mapped[str] = mapped_column(String(16), default="none")  # none/bearer/basic/header
    auth_value: Mapped[str] = mapped_column(Text, default="")  # 支持 ${var},界面与日志一律脱敏
    timeout_ms: Mapped[int] = mapped_column(Integer, default=10000)
    expected_status: Mapped[int] = mapped_column(Integer, default=200)
    assertions: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [{source,expr,op,expected,enabled}]
    extract: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [{var,source,expr}]
    testcase_id: Mapped[int | None] = mapped_column(
        ForeignKey("testcases.id", ondelete="SET NULL"), nullable=True, index=True
    )  # 关联功能用例:执行时可回写一条 TestRun,让接口结果进入既有统计与门禁口径
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(16), default="")  # 通过/失败/异常


class ApiScenario(Base):
    """接口场景:按顺序执行多条接口用例,前一步提取的变量传给后一步"""

    __tablename__ = "api_scenarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    variables: Mapped[str] = mapped_column(Text, default="[]")  # JSON: 场景级初始变量 [{key,value}]
    steps: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [{api_case_id,name,on_fail,variables}]
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(16), default="")


class ApiRun(Base):
    """接口执行记录:请求与响应快照、逐条断言结论、提取到的变量"""

    __tablename__ = "api_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="case")  # case/scenario
    api_case_id: Mapped[int | None] = mapped_column(
        ForeignKey("api_cases.id", ondelete="CASCADE"), nullable=True, index=True
    )
    scenario_id: Mapped[int | None] = mapped_column(
        ForeignKey("api_scenarios.id", ondelete="CASCADE"), nullable=True, index=True
    )
    step_index: Mapped[int] = mapped_column(Integer, default=0)  # 场景内的第几步
    batch_id: Mapped[str] = mapped_column(String(40), default="", index=True)  # 同一次批量/场景执行的分组标识
    name: Mapped[str] = mapped_column(String(200), default="")
    method: Mapped[str] = mapped_column(String(8), default="")
    url: Mapped[str] = mapped_column(String(1000), default="")  # 变量替换后的最终地址
    env_id: Mapped[int | None] = mapped_column(
        ForeignKey("test_environments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    testcase_id: Mapped[int | None] = mapped_column(
        ForeignKey("testcases.id", ondelete="SET NULL"), nullable=True, index=True
    )
    run_id: Mapped[int | None] = mapped_column(
        ForeignKey("testruns.id", ondelete="SET NULL"), nullable=True
    )  # 同步回写的功能执行记录
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request_headers: Mapped[str] = mapped_column(Text, default="")  # JSON,敏感头已脱敏
    request_body: Mapped[str] = mapped_column(Text, default="")
    response_headers: Mapped[str] = mapped_column(Text, default="")  # JSON
    response_body: Mapped[str] = mapped_column(Text, default="")  # 截断保存,见 apitest.MAX_RESPONSE_CHARS
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", index=True)
    error: Mapped[str] = mapped_column(Text, default="")  # 连接失败/超时等异常信息
    assertion_results: Mapped[str] = mapped_column(Text, default="[]")  # JSON: 逐条断言的实际值与结论
    extracted: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [{var,source,expr,value,found}]
    trigger: Mapped[str] = mapped_column(String(16), default="manual")  # manual/batch/scenario/api
    executed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


# ===================== P2-7: 开放接口令牌与出向 Webhook =====================
class ApiToken(Base):
    """开放接口访问令牌:明文只在创建时返回一次,库里只存 SHA-256 摘要"""

    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )  # 为空表示不限定项目(可读全部项目)
    name: Mapped[str] = mapped_column(String(100))
    token_prefix: Mapped[str] = mapped_column(String(20), default="")  # 明文前几位,界面上用来认令牌
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    scopes: Mapped[str] = mapped_column(Text, default="[]")  # JSON: ["read","write"]
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class WebhookSubscription(Base):
    """出向 Webhook 订阅:平台事件发生时向该地址 POST 带签名的 JSON"""

    __tablename__ = "webhook_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(String(128), default="")  # HMAC 签名密钥,接口只回显脱敏值
    events: Mapped[str] = mapped_column(Text, default="[]")  # JSON: 订阅的事件名列表
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class WebhookDelivery(Base):
    """出向 Webhook 投递记录:每次事件投递一条,失败可重试"""

    __tablename__ = "webhook_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    webhook_id: Mapped[int] = mapped_column(
        ForeignKey("webhook_subscriptions.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    event: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str] = mapped_column(String(64), default="")  # 同一次事件广播给多个订阅时相同
    payload: Mapped[str] = mapped_column(Text, default="")  # 实际发送的请求体原文
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/success/failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    response_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_body: Mapped[str] = mapped_column(Text, default="")  # 截断保留前 1000 字符
    error: Mapped[str] = mapped_column(String(500), default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
