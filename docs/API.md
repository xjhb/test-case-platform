# 测管平台 API 接口文档

> 基础地址: `http://<your-server>:8000`
> 认证方式: Bearer Token (登录后获取)
> 接口文档(运行时): `http://<your-server>:8000/docs`

---

## 目录

- [1. 认证模块 `/api/auth`](#1-认证模块)
- [2. 项目管理 `/api/projects`](#2-项目管理)
- [3. 测试用例 `/api/testcases`](#3-测试用例)
- [4. 用例版本 `/api/testcases/{id}/versions`](#4-用例版本)
- [5. 测试计划 `/api/plans`](#5-测试计划)
- [6. 测试执行 `/api/runs`](#6-测试执行)
- [7. 缺陷管理 `/api/defects`](#7-缺陷管理)
- [8. 需求管理 `/api/requirements`](#8-需求管理)
- [9. 统计看板 `/api/stats`](#9-统计看板)
- [10. 测试报告 `/api/reports`](#10-测试报告)
- [11. 通知 `/api/notifications`](#11-通知)
- [12. 成员管理 `/api/users`](#12-成员管理)
- [13. 团队管理 `/api/teams`](#13-团队管理)
- [14. 操作日志 `/api/logs`](#14-操作日志)
- [15. 系统配置 `/api/system`](#15-系统配置)
- [16. 文件上传 `/api/uploads`](#16-文件上传)
- [17. 用例导入 `/api/imports`](#17-用例导入)
- [18. P2 功能 `/api/p2`](#18-p2-功能)
- [19. 外部集成 `/api/integrations`](#19-外部集成)
- [20. 自动化集成 `/api/automation`](#20-自动化集成)
- [21. 我的待办 `/api/todo`](#21-我的待办)
- [22. 测试环境 `/api/environments`](#22-测试环境)
- [23. 阶段门禁 `/api/gates`](#23-阶段门禁)
- [24. 数据字典 `/api/dict`](#24-数据字典)
- [25. 项目模板 `/api/project-templates`](#25-项目模板)
- [26. 数据血缘与影响分析 `/api/lineage`](#26-数据血缘与影响分析)
- [27. 接口测试 `/api/apitest`](#27-接口测试)
- [28. 开放平台 `/api/open`](#28-开放平台)

---

## 1. 认证模块

**前缀**: `/api/auth`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `/login` | 用户登录，返回 JWT Token | 公开 |
| GET | `/me` | 获取当前登录用户信息 | 已登录 |
| POST | `/change-password` | 修改密码 | 已登录 |
| POST | `/register` | 注册新用户 | Admin |

### POST /api/auth/login

**请求体**:
```json
{
  "username": "admin",
  "password": "admin123"
}
```

**响应**:
```json
{
  "access_token": "eyJ...",
  "role": "admin",
  "display_name": "管理员",
  "must_change_password": false,
  "password_expiring": false,
  "password_days_left": 30,
  "password_expired": false
}
```

---

## 2. 项目管理

**前缀**: `/api/projects`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 获取项目列表 | 已登录 |
| POST | `` | 创建项目 | Admin |
| GET | `/{id}` | 获取项目详情 | 项目成员 |
| PUT | `/{id}` | 更新项目 | Admin |
| PATCH | `/{id}/star` | 切换关注星标 | 项目成员 |
| DELETE | `/{id}` | 删除项目 | Admin |

### 创建项目时套用模板

`POST /api/projects` 额外接受 `template_id` 与三个阶段天数字段:

```json
{ "name": "核心系统改造", "project_no": "P2026-01", "template_id": 1,
  "default_sit_days": 12, "default_uat_days": 5, "default_pre_days": null }
```

- `template_id` 省略时使用标记为默认的模板;传 `0` 表示明确不套用任何模板;传不存在的 ID → `400 项目模板不存在`
- 模板里的门禁、自定义字段、标签、字典项按 [25. 项目模板](#25-项目模板) 的套用规则写入本项目
- 三个阶段天数取值范围 1-365,留空(`null`)表示跟随全局阶段配置;显式传入的天数覆盖模板天数

`PUT /api/projects/{id}` 支持 `"template_id": null`(或 `0`)解除模板来源记录,只清来源,不动已经套用到项目里的配置。
被项目记录的模板不允许删除,解除来源后才能删掉模板,历史项目的配置不受影响。

---

## 3. 测试用例

**前缀**: `/api/testcases`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 用例列表(分页/筛选) | 已登录 |
| POST | `` | 创建用例 | 项目成员 |
| GET | `/export` | 导出用例 Excel | 项目成员 |
| GET | `/stats` | 用例统计 | 已登录 |
| GET | `/{id}` | 用例详情 | 项目成员 |
| PUT | `/{id}` | 更新用例 | 项目成员 |
| DELETE | `/{id}` | 删除用例 | 项目成员 |
| POST | `/{id}/submit-review` | 提交评审,body 可传 `{"reviewer_id": 12}` 指定评审人(不传则通知测试负责人/项目经理) | 项目成员 |
| POST | `/{id}/approve` | 批准用例 | 项目成员 |
| POST | `/{id}/reject` | 驳回用例 | 项目成员 |

### GET /api/testcases (查询参数)

| 参数 | 类型 | 说明 |
|------|------|------|
| project_id | int | 项目ID |
| plan_id | int | 计划ID |
| stage | string | 阶段(SIT/UAT/PRE) |
| status | string | 执行状态 |
| priority | string | 优先级(P0/P1/P2/P3) |
| review_status | string | 评审状态 |
| keyword | string | 关键字搜索 |
| all_stages | bool | 返回三阶段状态 |
| page | int | 页码(默认1) |
| page_size | int | 每页条数(默认20) |

---

## 4. 用例版本

**前缀**: `/api/testcases/{testcase_id}/versions`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 版本列表 | 项目成员 |
| GET | `/{version_id}` | 版本详情 | 项目成员 |
| POST | `/{version_id}/rollback` | 回滚到指定版本 | 项目成员 |

---

## 5. 测试计划

**前缀**: `/api/plans`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 计划列表 | 已登录 |
| POST | `` | 创建计划 | 项目成员 |
| GET | `/calendar` | 日历视图 | 已登录 |
| GET | `/{id}/progress` | 计划进度 | 项目成员 |
| POST | `/{id}/advance` | 推进阶段(校验阶段门禁) | 项目成员;强制推进需 Admin |
| POST | `/{id}/complete` | 标记计划完成(校验当前阶段准出门禁) | 项目成员;强制完成需 Admin |
| POST | `/{id}/reopen` | 重新打开已完成计划 | 项目成员 |
| GET | `/{id}/cases` | 计划圈选的用例范围 | 项目成员 |
| POST | `/{id}/cases` | 圈选/追加/清空用例范围 | 项目成员 |
| PUT | `/{id}/stage-times` | 修改阶段时间 | 项目成员 |
| GET | `/{id}/countdown` | 阶段倒计时 | 项目成员 |
| DELETE | `/{id}` | 删除计划 | 项目成员 |

### 阶段说明

- **SIT**: 系统集成测试
- **UAT**: 用户验收测试
- **PRE**: 预发布测试

> `DELETE /{id}` 会级联清除该计划的执行记录、逐步结果、轮次和报告,
> 并把关联缺陷的 `plan_id` 置空;不会留下无法归属的孤儿数据。

---

## 6. 测试执行

**前缀**: `/api/runs`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `` | 创建执行记录 | 项目成员 |
| GET | `` | 执行记录列表 | 项目成员 |

### POST /api/runs

**请求体**:
```json
{
  "testcase_id": 1,
  "plan_id": 1,
  "stage": "SIT",
  "status": "通过",
  "remark": "执行通过",
  "screenshot": "/uploads/xxx.png",
  "env_id": 3
}
```

- `env_id` 可选,指定执行环境(见 [22. 测试环境](#22-测试环境));
  环境不存在、不属于计划所在项目或已停用 → `400`
- `GET /api/runs?testcase_id&plan_id&env_id` 支持按环境过滤,响应回显 `env_id`、`env_name`

---

## 7. 缺陷管理

**前缀**: `/api/defects`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 缺陷列表(分页/筛选) | 已登录 |
| POST | `` | 创建缺陷(初始状态固定为 `新建`) | 项目成员 |
| GET | `/status-flow` | 缺陷状态机流转表 | 已登录 |
| GET | `/stats/summary` | 缺陷统计 | 已登录 |
| GET | `/{id}` | 缺陷详情(含 `attachment_count`) | 项目成员 |
| PUT | `/{id}` | 更新缺陷(状态受状态机约束) | 项目成员 |
| DELETE | `/{id}` | 删除缺陷(级联清理附件记录与磁盘文件) | Admin |
| GET | `/{id}/traceability` | 缺陷来源追溯(用例/执行记录/计划) | 项目成员 |
| GET | `/{id}/attachments` | 附件列表(新→旧) | 项目成员 |
| POST | `/{id}/attachments` | 上传附件(multipart `file`) | 项目成员 |
| GET | `/attachments/{attId}/download` | 下载附件(RFC 5987 文件名) | 项目成员 |
| DELETE | `/attachments/{attId}` | 删除附件 | 上传者本人或 Admin |

### 缺陷状态机

状态集合: `新建` / `处理中` / `已修复` / `已验证` / `关闭` / `重新打开`

`GET /api/defects/status-flow` 返回的 `transitions` 为唯一事实来源,前端「流转」下拉按当前状态只渲染合法目标:

| 当前状态 | 允许流转到 |
|----------|------------|
| 新建 | 处理中、关闭 |
| 处理中 | 已修复、关闭 |
| 已修复 | 已验证、重新打开 |
| 已验证 | 关闭、重新打开 |
| 关闭 | 重新打开 |
| 重新打开 | 处理中、已修复、关闭 |

规则说明:

- 非法流转返回 `400`,响应 `detail` 会列出当前状态的可选目标,例如 `缺陷状态不能从 已修复 直接流转到 关闭,当前可选: 已验证, 重新打开`。
- `admin` 可强制流转到任意合法状态值(用于误操作纠正),普通成员只能按上表流转。
- 同状态提交视为无操作,直接放行。
- 时间戳维护: 进入 `已修复` 写 `resolved_at`;进入 `关闭` 写 `closed_at`;进入 `重新打开` 或退回 `处理中` 时清空 `resolved_at` 与 `closed_at`。
- 通知联动: `已修复` 时通知提单人验证,`重新打开` 时通知处理人;严重程度或优先级命中数据字典「计入紧急」标记的额外推送群机器人(见 24. 数据字典)。

### 缺陷附件

- 存储目录: `backend/app/uploads/defects/`,文件名重写为 `uuid.hex + 白名单扩展名`,原始文件名保存在数据库并在下载时还原。
- 单文件上限 20MB;扩展名白名单: `png/jpg/jpeg/gif/webp/txt/log/csv/json/xml/har/pdf/doc/docx/xls/xlsx/zip/rar/7z`,不在名单内或空文件返回 `400`。
- 图片附件的 `url` 字段为 `/uploads/defects/{存储名}`,可直接预览;其余文件走 `download` 接口以还原中文文件名。
- `can_delete` 由后端判定(仅上传者本人或 admin),前端据此显示删除按钮。
- 上传成功返回附件对象并写操作日志;删除附件会同时删除磁盘文件。

### 严重程度

`致命` / `严重` / `一般` / `提示`

优先级: `P0` / `P1` / `P2` / `P3`

> 以上为数据字典的内置默认取值，实际可配置项与「计入紧急」标记以 `GET /api/dict/options?dict_key=...` 为准（见 24. 数据字典）；
> 接口写入时按字典校验，创建缺陷未传 `severity` 时默认 `一般`。

---

## 8. 需求管理

**前缀**: `/api/requirements`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 需求列表 | 已登录 |
| POST | `` | 创建需求 | 项目成员 |
| GET | `/coverage/matrix` | 需求覆盖率矩阵 | 项目成员 |
| GET | `/{id}` | 需求详情 | 项目成员 |
| PUT | `/{id}` | 更新需求 | 项目成员 |
| DELETE | `/{id}` | 删除需求 | 项目成员 |
| POST | `/{id}/testcases` | 关联测试用例 | 项目成员 |
| GET | `/{id}/testcases` | 获取关联用例 | 项目成员 |
| DELETE | `/{id}/testcases/{tcid}` | 取消关联 | 项目成员 |

---

## 9. 统计看板

**前缀**: `/api/stats`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/dashboard` | 数据看板总览 | 已登录 |
| GET | `/trends/pass-rate` | 通过率趋势 | 已登录 |
| GET | `/trends/defect-convergence` | 缺陷收敛曲线 | 已登录 |
| GET | `/workload/distribution` | 人员工作量分布 | 已登录 |

---

## 10. 测试报告

**前缀**: `/api/reports`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/list` | 报告列表(`project_id`/`plan_id` 筛选) | 已登录 |
| POST | `/generate` | 生成报告 | 项目成员 |
| GET | `/plan/{plan_id}/export` | 导出计划报告 Excel | 项目成员 |
| GET | `/plan/{plan_id}/export-pdf` | 导出计划报告 PDF | 项目成员 |
| GET | `/{id}` | 报告详情 | 项目成员 |
| GET | `/{id}/export` | 导出报告 Excel | 项目成员 |
| GET | `/{id}/export-pdf` | 导出报告 PDF | 项目成员 |
| DELETE | `/{id}` | 删除报告 | Admin |

> PDF 由后端 `reportlab` 直接生成(不依赖浏览器或 Office),中文字体内嵌,
> 收件方无需安装字体。版式与字体回退规则见 [导出格式说明](导出格式说明.md)。
> 两个导出接口都会写操作日志(`导出`),文件名按 RFC 5987 编码以支持中文版本名。

---

## 11. 通知

**前缀**: `/api/notifications`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 通知列表(分页/筛选,返回 `{total, items}`) | 已登录 |
| GET | `/unread-count` | 未读数量 | 已登录 |
| POST | `/mark-read` | 标记已读(传 `ids` 批量,不传则全部) | 已登录 |
| POST | `/scan-stage` | 立即扫描阶段到期提醒 | Admin |
| DELETE | `/{id}` | 删除通知 | 已登录 |

### GET /api/notifications (查询参数)

| 参数 | 类型 | 说明 |
|------|------|------|
| is_read | bool | 已读/未读筛选 |
| type | string | 通知类型(见下表) |
| page | int | 页码(默认1) |
| size | int | 每页条数(默认20,最大100) |

### 通知类型与触发点

| 类型 | 触发时机 | 收件人 | 跳转链接 |
|------|---------|--------|---------|
| `defect_assigned` | 新建/改派缺陷 | 被指派人(不通知操作人自己) | `/defects?focus={id}` |
| `defect_verify` | 缺陷置为「已修复」或「重新打开」 | 报告人 / 当前指派人 | `/defects?focus={id}` |
| `review_assigned` | 用例提交评审 | 指定评审人;未指定则项目上的测试负责人/项目经理 | `/testcases?project_id={pid}&focus={id}` |
| `review_result` | 用例评审通过或被驳回 | 用例创建人 | `/testcases?project_id={pid}&focus={id}` |
| `stage_expiring` | SIT/UAT/PRE 结束前 N 天,后端启动时及每 6 小时自动扫描 | 批次负责人 + 测试负责人/项目经理 | `/plans?project_id={pid}&focus={id}&stage={SIT}` |

> 站内信始终写入并随业务事务提交;邮件与群机器人属于外部通道,在后台线程尽力投递,
> 投递结果只记录到 `push_result` 字段,失败不影响业务接口。
> 只有 `broadcast=true` 的场景(缺陷严重程度或优先级命中数据字典「计入紧急」标记、阶段到期提醒)
> 才会推送到群机器人,避免群消息刷屏。
> 同一天同一计划的同一阶段只会产生一条到期提醒,可重复调用 `/scan-stage` 验证幂等。

`POST /api/notifications/scan-stage` 返回:

```json
{
  "remind_days": 3,
  "scanned_plans": 4,
  "created": 2,
  "skipped": 2,
  "message": "扫描 4 个进行中计划,新增 2 条到期提醒"
}
```

---

## 12. 成员管理

**前缀**: `/api/users`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 用户列表 | Admin |
| GET | `/options` | 在职成员下拉列表(id/username/display_name),供缺陷指派、用例评审选择 | 已登录 |
| GET | `/staff` | 外包人员列表 | Admin |
| GET | `/me/projects` | 我的项目 | 已登录 |
| POST | `` | 创建用户 | Admin |
| PUT | `/{id}` | 更新用户 | Admin |
| PUT | `/{id}/projects` | 分配项目 | Admin |
| POST | `/{id}/reset-password` | 重置密码 | Admin |
| DELETE | `/{id}` | 删除用户 | Admin |

---

## 13. 团队管理

**前缀**: `/api/teams`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 团队列表 | 已登录 |
| POST | `` | 创建团队 | Admin |
| PUT | `/{id}` | 更新团队 | Admin |
| DELETE | `/{id}` | 删除团队 | Admin |
| GET | `/{id}/members` | 团队成员列表 | 已登录 |
| POST | `/{id}/members` | 添加成员 | Admin |
| DELETE | `/{id}/members/{uid}` | 移除成员 | Admin |
| GET | `/users/list` | 可选用户列表 | Admin |

---

## 14. 操作日志

**前缀**: `/api/logs`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 日志列表(分页/筛选),每条附带 `row_hash`/`prev_hash` | Admin |
| GET | `/actions` | 操作类型列表 | Admin |
| GET | `/integrity` | 只读校验哈希链完整性,支持 `from_id`/`to_id` 分段 | Admin |
| POST | `/integrity/verify` | 同上,但这次校验本身写入日志(`action=校验`) | Admin |
| GET | `/state` | 链头概况:已入链条数、末条 id、链头哈希、盐来源 | Admin |
| GET | `/anchor?date=YYYY-MM-DD` | 按自然日聚合的锚定哈希,用于对外存证 | Admin |

### 防篡改机制

每条日志写入时计算 `row_hash = SHA-256(盐 + prev_hash + 本条内容)`,前一条的哈希存在 `prev_hash`,
串成一条链;链头(最后一条的哈希)单独记在 `audit_chain_state` 单行表,并靠它的行锁串行化并发写入,
保证并发场景不会裂链。参与哈希的字段是 `id / username / action / target / detail / ip / created_at`;
不含 `user_id`——删除用户时外键会把历史日志的 `user_id` 置空,那是正常级联,不算篡改。

盐取自配置 `AUDIT_SECRET`,留空时回退复用 `SECRET_KEY`(`/state` 与 `/integrity` 的 `salt_source` 会说明用的是哪个);
只拿到数据库写权限的人不知道盐,无法整链重算,所以生产环境应单独配置并长期保留该密钥,
轮换 `SECRET_KEY` 会让历史链校验失败。

历史数据在启动迁移时自动回填哈希,只能保证回填之后的可验证性:回填前已被删改的记录无从追溯。
平台不提供日志的修改与删除接口,日志只能增长。

### 校验响应

```json
GET /api/logs/integrity?from_id=100&to_id=2000
{
  "checked": 1901, "ok": false, "from_id": 100, "to_id": 2000,
  "head_hash": "de529339…", "log_count": 1944, "truncated": false,
  "salt_source": "secret_key",
  "issues": [
    { "id": 137, "kind": "内容被篡改", "reason": "按当前字段重算的哈希与存储值不一致,内容或时间被改过" },
    { "id": 240, "kind": "链断裂", "reason": "前序哈希对不上:该位置之前的记录被删除、插入或重排" },
    { "id": 28990, "kind": "未入链", "reason": "该行还没有哈希,无法证明未被改动" },
    { "id": 28973, "kind": "链头不符", "reason": "链头记录的最后哈希与末条日志不一致:末尾记录被删改,或写入时没更新链头" }
  ]
}
```

`ok=true` 表示逐条重算全部通过。异常明细最多返回 50 条(`truncated=true` 说明被截断);
`from_id` 起点之前的记录不在本次结论内,但会自动接上它的前序哈希,所以分段校验也能给出可信结论。

### 锚定值

```json
GET /api/logs/anchor?date=2026-11-10
{ "date": "2026-11-10", "count": 283, "first_id": 1692, "last_id": 28974,
  "anchor": "a1b2c3…(64 位)" }
```

把当日所有日志的 `row_hash` 依次串接后再取一次 SHA-256,得到一个与条数、顺序、内容都绑定的单值,
适合抄录到工单/周报/第三方存证;次日比对同一个值即可确认当天日志未被改动。
日期格式非法或该日不存在(如 `2026-02-30`)返回 400。

---

## 15. 系统配置

**前缀**: `/api/system`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/config` | 获取系统配置 | 已登录 |
| PUT | `/config` | 更新系统配置 | Admin |

### 配置项

| 字段 | 说明 | 默认值 |
|------|------|--------|
| session_timeout_minutes | 登录超时(分钟) | 30 |
| password_expire_days | 密码有效期(天) | 30 |
| password_remind_days | 密码到期提醒(天) | 10 |
| default_sit_days | SIT 默认天数 | 7 |
| default_uat_days | UAT 默认天数 | 5 |
| default_pre_days | PRE 默认天数 | 3 |
| stage_remind_days | 阶段结束前 N 天到期提醒,0 表示关闭 | 3 |

---

## 16. 文件上传

**前缀**: `/api/uploads`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `/image` | 上传图片 | 已登录 |

**支持格式**: png, jpg, jpeg, gif, webp
**大小限制**: 10MB

---

## 17. 用例导入

**前缀**: `/api/imports`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/template` | 下载导入模板 | 已登录 |
| POST | `` | 导入用例 | 项目成员 |

**支持格式**: xlsx, csv

---

## 18. P2 功能

**前缀**: `/api/p2`

### RBAC 项目角色

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/roles/{project_id}` | 项目角色列表 | 项目成员 |
| POST | `/roles/{project_id}` | 分配角色 | 项目管理 |
| DELETE | `/roles/{project_id}/{user_id}` | 移除角色 | 项目管理 |

**角色类型**: `manager` / `test_lead` / `tester` / `viewer`

### 用例目录树

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/folders/{project_id}` | 文件夹树 | 项目成员 |
| POST | `/folders` | 创建文件夹 | 可编辑 |
| PUT | `/folders/{id}` | 更新文件夹 | 可编辑 |
| DELETE | `/folders/{id}` | 删除文件夹 | 可编辑 |
| POST | `/testcases/{id}/move` | 移动用例到文件夹 | 可编辑 |

### 标签

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/tags/{project_id}` | 标签列表 | 项目成员 |
| POST | `/tags` | 创建标签 | 可编辑 |
| DELETE | `/tags/{id}` | 删除标签 | 可编辑 |
| POST | `/testcases/{id}/tags` | 分配标签 | 可编辑 |
| GET | `/testcases/{id}/tags` | 用例标签 | 项目成员 |

### 自定义字段

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/custom-fields/{project_id}` | 字段列表 | 项目成员 |
| POST | `/custom-fields` | 创建字段 | 项目管理 |
| DELETE | `/custom-fields/{id}` | 删除字段 | 项目管理 |
| GET | `/testcases/{id}/custom-fields` | 用例字段值 | 项目成员 |
| POST | `/testcases/{id}/custom-fields` | 设置字段值 | 可编辑 |

### 测试轮次

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/rounds/{plan_id}` | 轮次列表 | 项目成员 |
| POST | `/rounds` | 创建轮次 | 项目管理 |
| PUT | `/rounds/{id}/complete` | 完成轮次 | 项目管理 |

### 批量执行

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `/batch-execute` | 批量执行用例 | 可编辑 |

请求体 `items` 逐条写入执行记录;可选 `env_id` 把整批结果归属到某个测试环境
(须属于计划所在项目且未停用,否则 `400`),详见 [22. 测试环境](#22-测试环境)。

---

## 19. 外部集成

**前缀**: `/api/integrations`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `/webhook` | 接收外部回调,原始事件先落库再处理 | 平台登录令牌,或配置 `WEBHOOK_SECRET` 后用 `X-Webhook-Token` |
| GET | `/webhook-events` | 最近回调事件与处理结果 | 已登录 |
| POST | `/defect/sync` | 外部缺陷 upsert 到本平台(外部系统+外部ID 为唯一键) | 已登录 |
| POST | `/defect/{id}/push` | 推送本平台缺陷到 Jira/禅道 建工单 | 已登录 |
| GET | `/defect/{id}/links` | 缺陷已关联的外部工单 | 已登录 |
| POST | `/notify` | 发送到 钉钉/企业微信/飞书/邮件 | 已登录 |
| POST | `/automation/result` | 上报单条自动化结果(含耗时) | 已登录 |
| POST | `/cicd/trigger` | 触发 Jenkins/GitLab CI/GitHub Actions | 已登录 |
| GET | `/status` | 各通道是否已配置凭据(只返回变量名,不返回值) | 已登录 |
| POST | `/self-test` | 通道连通性自检 | Admin |

> 本节是外部系统调用本平台的**入向**接口;平台主动把业务事件推送到外部地址的
> **出向 Webhook** 见第 28 节。
> 集成凭据一律来自 `backend/.env` 或 Nacos,不提供在线录入。
> 未配置凭据的通道调用写接口返回 **503**,detail 中列出缺失的变量名;
> 远端不可达或返回错误返回 **502**。自检通道:邮件/CI/缺陷系统为只读探测,
> 钉钉/企业微信/飞书没有只读接口,自检会真实推送一条测试消息。

### 支持的外部系统

| 类型 | 系统 | 所需配置项 |
|------|------|-----------|
| 缺陷跟踪 | Jira | `JIRA_BASE_URL` `JIRA_USER` `JIRA_TOKEN` `JIRA_PROJECT_KEY` |
| 缺陷跟踪 | 禅道 | `ZENTAO_BASE_URL` `ZENTAO_ACCOUNT` `ZENTAO_PASSWORD` `ZENTAO_PRODUCT_ID` |
| 通知渠道 | 邮件 | `SMTP_HOST` `SMTP_USER` `SMTP_PASSWORD`(可选 `SMTP_PORT` `SMTP_FROM` `SMTP_SSL`) |
| 通知渠道 | 钉钉 | `DINGTALK_WEBHOOK_URL`(可选 `DINGTALK_SECRET` 加签) |
| 通知渠道 | 企业微信 | `WECOM_WEBHOOK_URL` |
| 通知渠道 | 飞书 | `FEISHU_WEBHOOK_URL` |
| CI/CD | Jenkins | `JENKINS_BASE_URL` `JENKINS_USER` `JENKINS_TOKEN` |
| CI/CD | GitLab CI | `GITLAB_BASE_URL` `GITLAB_TOKEN` |
| CI/CD | GitHub Actions | `GITHUB_TOKEN` |
| 回调鉴权 | - | `WEBHOOK_SECRET`(可选) |
| 通知开关 | - | `NOTIFY_EXTERNAL_ENABLED`(默认开;置 `0` 后站内信照常写入,不再调用邮件/群机器人) |
| 跳转拼接 | - | `PLATFORM_BASE_URL`(外部消息里的完整链接前缀,可选) |
| 自动化框架 | Selenium, Playwright, Cypress, JMeter | 通过 `/automation/result` 或 `/api/automation/batch` 回写 |

> `/status` 同时返回 `external_push_enabled`,前端「外部工具集成」页据此显示
> 「外部投递 已开启 / 已关闭(仅站内信)」。

---

## 20. 自动化集成

**前缀**: `/api/automation`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `/batch` | 批量提交自动化结果 | 已登录 |
| POST | `/import-xml` | 导入 JUnit XML 执行结果 | 项目成员 |
| GET | `/guide` | 集成指南 | 已登录 |

> 回写前必须先把用例纳入计划范围(`测试计划 → 用例范围`),
> 未圈选的用例会计入返回的 `errors`,不会生成执行记录。
> 未圈选任何用例的历史计划按"项目全部用例"处理。

### POST /api/automation/batch

**请求体**:
```json
{
  "plan_id": 1,
  "stage": "SIT",
  "framework": "Selenium",
  "build_number": "123",
  "env_id": 3,
  "results": [
    {
      "testcase_id": 10,
      "status": "通过",
      "remark": "自动化测试通过",
      "screenshot": "https://example.com/screenshot.png",
      "duration_seconds": 5
    }
  ]
}
```

`env_id` 可选,写入本批全部执行记录;须属于计划所在项目且未停用,否则整批拒绝(`400`)。

---

### POST /api/automation/import-xml

`multipart/form-data` 导入 CI 产出的 JUnit XML(标准 `testsuites/testsuite/testcase` 结构)。

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `files` | file[] | 是 | JUnit XML,单次最多 20 个,单个不超过 10MB |
| `plan_id` | int | 是 | 目标测试计划 |
| `stage` | string | 否 | SIT/UAT/PRE,默认 SIT |
| `framework` | string | 否 | 写入备注的框架名,缺省为 `JUnit` |
| `build_number` | string | 否 | CI 构建号,写入备注 `[Build#128]` |
| `env_id` | int | 否 | 执行环境 ID,须属于该计划所在项目且未停用 |
| `dry_run` | bool | 否 | true 时只解析与匹配,不落库 |

结果映射: `<failure>`/`<error>` → `失败`,`<skipped>` → `阻塞`,无子节点 → `通过`;
`time` 属性四舍五入写入 `duration_seconds`,失败信息写入 `remark`。

用例匹配规则(按顺序):
1. `testcase/@name` 与项目内用例标题做去空格、忽略大小写的精确匹配;
2. 名称中带平台编号时按 ID 匹配,支持 `TC-1024`、`case 1024`、`#1024` 等写法;
3. 命中后仍要求用例在计划圈选范围内,否则计入 `unmatched` 并给出原因。

**响应示例**:
```json
{
  "plan_id": 21, "stage": "SIT", "dry_run": false,
  "files": ["results.xml"], "total": 5, "matched": 3, "imported": 3,
  "by_status": {"通过": 1, "失败": 1, "阻塞": 1},
  "unmatched": [
    {"name": "XML导入探针不存在的用例", "classname": "com.demo.PayTest", "file": "results.xml", "status": "失败", "reason": "按用例标题和编号均未匹配到平台用例"},
    {"name": "用例#33", "file": "results.xml", "status": "通过", "testcase_id": 33, "reason": "用例#33 不属于计划#21的用例范围"}
  ],
  "unmatched_total": 2, "file_errors": [], "suites": [{"name": "登录模块", "tests": 3}]
}
```

> 每次导入都新增执行记录(与 `/batch` 一致,保留 Rerun 历史);
> 用例的 `status` 字段同步为该次导入的结果,与手工执行口径保持一致。
> 前端「自动化集成」页提供上传入口,可先「解析预览」确认匹配率再正式导入。

---

## 21. 我的待办

**前缀**: `/api/todo`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/summary` | 当前用户的待办聚合 | 已登录 |

聚合的六类待办(全部只读,统计口径与各自模块一致):

| 字段 | 含义 | 判定条件 |
|------|------|---------|
| `review_cases` | 待我评审的用例 | `reviewer_id = 我` 且 评审状态为 评审中 |
| `rejected_cases` | 被驳回、需我修改的用例 | `created_by = 我` 且 评审状态为 已驳回 |
| `my_defects` | 指派给我的未修复缺陷 | `assignee_id = 我` 且 状态在 新建/处理中/重新打开 |
| `verify_defects` | 待我验证的缺陷 | `reporter_id = 我` 且 状态为 已修复 |
| `my_plans` | 我负责的批次进度 | 批次进行中且(我是创建人 或 我在该项目为 测试负责人/项目经理) |
| `pending_cases` | 负责批次当前阶段待执行用例 | 批次范围内还没有该阶段执行记录的用例 |

**响应示例**:
```json
{
  "review_cases": [{ "id": 77, "title": "...", "project_id": 1, "project_name": "test1", "priority": "P0", "submitted_at": "2026-11-05 09:40", "link": "/testcases?project_id=1&focus=77" }],
  "rejected_cases": [{ "id": 78, "title": "...", "comment": "预期结果缺失,请补充", "link": "/testcases?project_id=1&focus=78" }],
  "my_defects": [{ "id": 45, "title": "...", "severity": "致命", "status": "新建", "link": "/defects?focus=45" }],
  "verify_defects": [{ "id": 46, "title": "...", "resolved_at": "2026-11-05 09:40", "link": "/defects?focus=46" }],
  "my_plans": [{ "id": 20, "project_id": 1, "project_name": "test1", "version": "v1.0", "current_stage": "UAT", "stage_end": "2026-11-10 10:47", "remain_days": 5, "overdue": false, "total": 12, "pending": 3, "failed": 0, "link": "/plans?project_id=1&focus=20&stage=UAT" }],
  "pending_cases": [{ "id": 15, "title": "...", "plan_id": 7, "plan_version": "v1", "stage": "UAT", "priority": "P0", "link": "/plans?project_id=9&focus=7&stage=UAT" }],
  "unread_notifications": 3,
  "counts": { "review_cases": 1, "rejected_cases": 1, "my_defects": 1, "verify_defects": 1, "pending_cases": 8, "my_plans": 3 },
  "total": 12,
  "plan_scanned": false
}
```

> 每条待办都带 `link`,即前端路由的深链参数,点击后直接落到对应页面并展开详情。
> 数据按当前用户可访问的项目过滤,非所属项目的缺陷/用例不会出现在待办里。
> `counts` 是真实总数,列表每类最多返回 50 条;批次最多统计 20 个,
> 达到上限时 `plan_scanned = true`,前端会提示仅统计最近的批次。
> 待执行的判定与 `GET /api/plans/{id}/progress` 同源:以计划圈选范围(未圈选回退项目全部用例)
> 为分母,按该阶段最近一次执行结果是否为空计算。

---

## 22. 测试环境

**前缀**: `/api/environments`

环境按项目维护,执行记录(`testruns.env_id`)可归属到具体环境,用于按环境统计与执行追溯。

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 环境列表 `?project_id&stage&status` | 项目成员 |
| POST | `` | 新建环境 | 项目成员 |
| PUT | `/{id}` | 修改环境(项目不可变更) | 项目成员 |
| DELETE | `/{id}` | 删除环境(被执行记录引用时拒绝) | 项目成员 |
| GET | `/{id}/runs` | 环境下的执行记录 `?plan_id&page_size` | 项目成员 |

### 字段说明

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `project_id` | int | 是 | 所属项目,新建后不可更改 |
| `name` | string | 是 | 环境名称,同项目内唯一 |
| `stage` | string | 否 | 主要阶段 `SIT`/`UAT`/`PRE`,默认 SIT |
| `status` | string | 否 | `可用`/`占用中`/`维护中`/`已停用`,默认 可用 |
| `url` | string | 否 | 访问地址,如 `http://<your-server>:8080/core` |
| `version` | string | 否 | 部署版本 |
| `owner_id` | int | 否 | 负责人用户 ID,须为在职成员 |
| `remark` | string | 否 | 备注 |

列表与详情额外返回 `owner_name`、`run_count`(该环境执行记录数)、
`failed_count`(其中状态为失败或阻塞的条数)。

### 约束

- 阶段、状态取值非法 → `400 阶段只能是: SIT / UAT / PRE`
- 同项目重名 → `400 该项目下环境名称已存在`
- 执行时指定的环境不存在、不属于计划所在项目、或状态为 `已停用` → `400`
- 已被执行记录引用的环境不能删除 →
  `400 该环境已被 3 条执行记录引用,请改为「已停用」而不是删除,以保留执行追溯链`
- 环境记录 `执行`/`新增`/`编辑`/`删除` 操作日志,执行日志的 detail 中带 `环境:<名称>`

---

## 23. 阶段门禁

**前缀**: `/api/gates`

按项目配置阶段准入/准出规则。推进阶段时校验「当前阶段准出 + 目标阶段准入」,
标记完成时校验「当前阶段准出」;未配置规则表示不限制。

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/rules` | 规则目录(前端渲染配置项) | 已登录 |
| GET | `` | 项目门禁列表 `?project_id&stage&kind` | 项目成员 |
| POST | `` | 新建门禁规则 | 项目成员 |
| PUT | `/{id}` | 修改阈值/阶段/类型/启停 | 项目成员 |
| DELETE | `/{id}` | 删除门禁规则 | 项目成员 |
| GET | `/check` | 校验计划门禁 `?plan_id&stage&kind` | 项目成员 |

### 规则清单

| key | 含义 | 方向 |
|-----|------|------|
| `case_total_min` | 纳入用例数不少于(条) | `>=` |
| `executed_rate_min` | 执行率不低于(%) | `>=` |
| `pass_rate_min` | 通过率不低于(%) | `>=` |
| `failed_max` | 失败用例不超过(条) | `<=` |
| `blocked_max` | 阻塞用例不超过(条) | `<=` |
| `pending_max` | 未执行用例不超过(条) | `<=` |
| `review_approved_min` | 评审通过率不低于(%) | `>=` |
| `open_defects_max` | 未关闭缺陷不超过(个) | `<=` |
| `open_critical_defects_max` | 未关闭紧急缺陷不超过(个)；紧急口径由字典 `defect_severity` 的「计入紧急」项决定 | `<=` |

指标口径与 `GET /api/plans/{id}/progress` 完全一致:分母是计划圈选的用例(未圈选回退项目全部用例),
执行结果取该阶段每条用例的最近一次记录;缺陷统计覆盖本计划或本范围内用例。

### POST /api/plans/{id}/advance

**请求体**:
```json
{ "target_stage": "UAT", "force": false, "reason": "" }
```

- 门禁未达标且 `force=false` → `400 门禁未达标:[UAT·准入] 通过率不低于 >= 95%,实际 66.7%`
- 门禁未达标且 `force=true`:非管理员 → `403`;`reason` 为空 → `400`
- 强制推进成功时 `forced=true`,操作日志记录未达标明细与理由

**响应**:
```json
{ "id": 30, "current_stage": "UAT", "status": "进行中", "forced": true,
  "gate": { "passed": false, "failures": "[SIT·准出] 通过率不低于 >= 100%,实际 66.7%" } }
```

### POST /api/plans/{id}/complete

请求体同上(只需 `force`/`reason`),按当前阶段准出校验;`/{id}/reopen` 把已完成计划退回进行中并留痕。

---

## 24. 数据字典

**前缀**: `/api/dict`

字典**类型**由代码固定,字典**取值**在后台可维护,用来替代原先散落在前后端的硬编码枚举。
取值分两层:`project_id` 为空是全局默认项(仅管理员维护),项目下同名 `label` 的项覆盖全局项
(包括把 `enabled=false` 用来隐藏某个内置项)。内置默认项永远作为兜底,删不掉也改不了名。

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/types` | 类型目录:`configurable` 可维护 + `locked` 固定口径及原因 | 已登录 |
| GET | `/options` | 单个类型的启用项 `?dict_key&project_id`(下拉框取值) | 项目成员 |
| GET | `/effective` | 一次取回全部类型有效项 `?project_id`(省略则按全局口径,前端缓存 60s) | 项目成员 |
| GET | `` | 配置页视图 `?dict_key&project_id`,含停用项与来源标记 | 项目成员 |
| POST | `` | 新增选项 | 全局=Admin;项目=Tester+ |
| PUT | `/{item_id}` | 改名/色值/排序/启停/计入紧急 | 全局=Admin;项目=Tester+ |
| DELETE | `/{item_id}` | 删除自定义选项(内置项返回 400) | 全局=Admin;项目=Tester+ |

### 可维护类型

| key | 名称 | mode | 计入紧急 | 内置默认项 |
|-----|------|------|----------|------------|
| `case_priority` | 用例优先级 | validate | 是 | P0 / P1 / P2 / P3 |
| `case_module` | 用例模块 | suggest | 否 | 登录 / 交易 / 退款 / 报表 |
| `defect_severity` | 缺陷严重程度 | validate | 是 | 致命 / 严重 / 一般 / 提示 |
| `defect_priority` | 缺陷优先级 | validate | 是 | P0 / P1 / P2 / P3 |
| `requirement_priority` | 需求优先级 | validate | 否 | 高 / 中 / 低 |

`mode=validate` 的写入(新建/编辑用例、需求、缺陷)会校验取值,非法值报
`400 优先级只能是: P0、P1、P2、P3`;历史数据里已存在的旧值靠 `current=` 逃生,不至于改一条记录就被拦下。
`mode=suggest` 只做提示不做拦截(模块名允许自由填写)。
`is_urgent` 取代了原先写死的"致命/严重/P0/P1"集合,哪些算紧急由字典项决定,影响缺陷列表的紧急标记、通知广播与门禁统计。
`case_priority` 中排序最前的启用项即统计口径里的「最高优先级」,数据看板的严重缺陷占比按它取分母,不再写死 `P0`。

### 固定口径(只读)

| key | 名称 | 不能配置的原因 |
|-----|------|----------------|
| `stage` | 测试阶段 SIT/UAT/PRE | 阶段推进、门禁规则、报告分阶段统计均按此固定顺序取数 |
| `run_status` | 执行结果 未执行/通过/失败/阻塞 | 通过率、执行率与准出门禁直接按这几个值聚合 |
| `review_status` | 用例评审状态 | 评审计数与「已批准」门禁条件依赖固定状态串 |
| `defect_status` | 缺陷状态 | 缺陷状态机与待办、通知路由依赖这组状态及其流转关系 |

### 示例

```http
POST /api/dict
{ "dict_key": "case_priority", "project_id": 3, "label": "P0-冒烟", "color": "danger",
  "sort_order": 0, "is_urgent": true, "remark": "核心链路" }
```

```json
// GET /api/dict/effective?project_id=3  (节选)
{ "case_priority": [
    { "id": null, "label": "P0", "color": "danger", "sort_order": 1,
      "enabled": true, "is_urgent": true, "builtin": true, "source": "default" },
    { "id": 81, "label": "P0-冒烟", "color": "danger", "sort_order": 0,
      "enabled": true, "is_urgent": true, "builtin": false, "source": "project" } ] }
```

`GET /api/dict` 与 `/effective` 的读取范围只有「全局行 + 本项目行」,不会把其他项目的自定义项串过来;
传 `project_id` 时要求是该项目的成员。

---

## 25. 项目模板

**前缀**: `/api/project-templates`

一个模板打包五类配置:阶段天数 `stage_days`、门禁规则 `gates`、自定义字段 `custom_fields`、
标签 `tags`、字典项 `dict_items`。新建项目时选择模板即自动套用,已有项目也可手动套用。

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `` | 模板列表(默认模板排最前) | 已登录 |
| POST | `` | 新建模板 | Admin |
| PUT | `/{id}` | 编辑模板 | Admin |
| DELETE | `/{id}` | 删除模板 | Admin |
| POST | `/{id}/apply?project_id=` | 套用到已有项目 | 该项目 Tester+ |
| GET | `/collect/{project_id}` | 把现有项目配置导出成模板草稿 | 该项目成员 |

### 套用是幂等的

`apply` 按签名去重,重复套用不会堆叠配置,只补齐缺少的部分;响应返回各项写入条数与跳过条数:

```json
{ "template_id": 1, "project_id": 3, "stage_days": 1, "gates": 2, "custom_fields": 0,
  "tags": 1, "dict_items": 3, "skipped": 4 }
```

去重签名:门禁按 `(stage, kind, rule)`,自定义字段按名称,标签按名称,字典项按 `(dict_key, label)`;
阶段天数只在项目当前值与模板不同时才写。套进来的字典项落在**该项目**的 `dict_items` 行(`builtin=false`),
不影响全局默认项。

### 校验与来源记录

- `stage_days` 的 key 只能是 `SIT/UAT/PRE`,值为 1-365 的整数
- `gates` 的 `stage/kind/rule` 必须在门禁规则目录内,阈值不能为负
- `dict_items` 的 `dict_key` 必须是已登记的字典类型,`label` 不能为空
- 模板名称唯一;`is_default=true` 的模板全库只有一个,设置新默认会自动取消旧的
- `projects.template_id` 记录来源。被引用的模板不允许删除,先 `PUT /api/projects/{id} {"template_id": 0}` 解除来源
- 默认模板被删除时,剩余模板中 ID 最小的自动接位;服务启动时若发现没有任何默认模板也会补上,避免新建项目失去默认套用来源

---

## 26. 数据血缘与影响分析

**前缀**: `/api/lineage`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/graph` | 血缘关系图(六类节点,逐层展开) | 项目成员 |
| GET | `/roots` | 图起点候选列表(按类型+关键字) | 项目成员 |
| GET | `/impact` | 影响分析(修改/删除某对象会牵连什么) | 项目成员 |
| GET | `/overview` | 项目血缘体检(覆盖率与断链清单) | 项目成员 |

四个接口都是只读的:不写业务数据,也不写操作日志,因此不会推进审计哈希链。
血缘关系全部直读业务表(`requirement_testcases` / `plan_testcases` / `testruns` / `defects`),
不另建血缘表,所以不会出现血缘与业务数据对不上的情况。

### 血缘图

```
GET /api/lineage/graph?project_id=1&root_type=testcase&root_id=15&depth=2&max_nodes=300
```

| 参数 | 说明 |
|------|------|
| `project_id` | 必填 |
| `root_type` | `requirement/testcase/plan/run/defect/environment`;与 `root_id` 必须同时给,否则 400 |
| `root_id` | 起点对象 ID |
| `depth` | 展开层数 0-5,默认 2 |
| `max_nodes` | 节点上限 10-2000,默认 300 |

不给 `root_type/root_id` 时返回**项目全景图**:项目内所有对象都作为起点,
否则孤儿用例、无批次的执行记录、无来源的缺陷会悄悄从图上消失。
起点顺序即截断优先级(需求 → 批次 → 用例 → 执行记录 → 缺陷 → 环境),
超出 `max_nodes` 时截断并置 `truncated=true`,被截断节点不会留下悬空边。

```json
{
  "project_id": 1, "root": "tc:15", "depth": 2, "max_nodes": 300, "truncated": false,
  "categories": [{"name": "需求"}, {"name": "用例"}, {"name": "批次"},
                 {"name": "执行记录"}, {"name": "缺陷"}, {"name": "环境"}],
  "counts": {"requirement": 2, "testcase": 3, "plan": 2, "run": 4, "defect": 3, "environment": 1},
  "nodes": [{"id": "tc:15", "type": "testcase", "type_label": "用例", "category": 1,
             "name": "开户成功流程",
             "info": {"模块": "客户", "优先级": "P0", "结果": "失败", "评审": "已批准"}}],
  "links": [{"source": "req:7", "target": "tc:15", "type": "覆盖"}]
}
```

- 节点 `id` 为 `类型前缀:ID`,前缀分别是 `req/tc/plan/run/def/env`;`links` 用这个 `id` 引用节点
- 边方向统一为业务流向:需求 —覆盖→ 用例 —执行→ 执行记录 —产生→ 缺陷;
  批次 —圈选→ 用例,执行记录 —归属→ 批次,执行记录 —运行于→ 环境,用例/批次 —关联→ 缺陷
- 返回的是**节点集上的诱导子图**:同一批节点之间已存在的其它关系也会一并画出
  (例如 `depth=1` 从用例出发时,执行记录与批次之间的「归属」边也会出现)
- 跨项目对象一律丢弃:用别的项目的用例 ID 当根节点,返回空节点集而不是 403,避免探测他项目数据

图上只画**已落库的显式关联**。未圈选范围的批次按项目全部用例隐式覆盖(见「计划用例范围」口径),
这种隐式关系不进图(否则每个批次会连到项目里所有用例,图直接糊成一团),只在影响分析里提示。

### 起点候选

```
GET /api/lineage/roots?project_id=1&type=testcase&keyword=开户&limit=200
```

`type` 为六类之一,非法值 400。`keyword` 对需求(标题/编号)、用例(标题/模块)、缺陷(标题)生效,
批次、执行记录、环境不过关键字。返回 `{"type_label": "用例", "items": [{"id": 15, "name": "...", "note": "P0 / 失败"}]}`。

### 影响分析

```
GET /api/lineage/impact?project_id=1&type=testcase&id=15&change=modify
```

`type` 只能是 `requirement/testcase/plan/environment/defect`(执行记录本身不可改删,传 `run` 返回 400);
`change` 为 `modify`(默认)/`delete`,两者的处置建议不同。对象不存在或不属于该项目一律 404。

```json
{
  "root": {"id": "tc:15", "type": "testcase", "name": "开户成功流程", "info": {}},
  "change": "modify", "change_label": "修改", "project_id": 1,
  "critical_severities": ["致命", "严重"],
  "risk": {"level": "medium", "label": "中", "reason": "1 个进行中批次、0 个未关闭缺陷会受影响"},
  "summary": [{"label": "关联需求", "value": 2}, {"label": "受影响批次", "value": 2}],
  "sections": [{
    "key": "plans", "title": "受影响批次", "level": "danger",
    "note": "以下批次的统计分母与通过率都包含该用例",
    "count": 2, "shown": 2,
    "items": [{"id": 18, "name": "批次 v1.0", "note": "SIT / 进行中(未圈选范围,隐式覆盖)",
               "link": "/plans?project_id=1&focus=18"}],
    "action": "进行中的批次需要重新执行该用例,已完成批次的历史结论应保留原样"
  }],
  "suggestion": ["修改后请在进行中的批次里重新执行该用例,旧结果不代表新版本"]
}
```

- `level` 取 `danger/warning/info`,`risk.level` 取 `high/medium/low`(`label` 为高/中/低)
- 每个分组最多列 50 条(`shown`),`count` 始终是真实总数
- `items[].link` 为前端路由:用例/批次/缺陷带 `project_id` 与 `focus` 参数可直接定位到行,
  需求与环境只给菜单路径(这两个视图不支持 focus),执行记录没有独立视图故为空串
- 「计入紧急」的严重程度集合 `critical_severities` 由数据字典决定(见 §24),未配置时回退 `致命/严重`

各类型根对象的分组:

| type | 分组 `key` |
|------|-----------|
| `testcase` | `requirements` / `plans` / `runs` / `defects` / `environments` |
| `requirement` | `testcases` / `plans` / `runs` / `defects` |
| `plan` | `testcases` / `runs` / `defects` / `rounds` / `environments` |
| `environment` | `runs` / `testcases` / `plans` / `defects` |
| `defect` | `testcase` / `run` / `plan` / `requirements` |

口径要点:

- 用例的「受影响批次」= 显式圈选该用例的批次 + **未圈选范围**的批次(后者按项目全部用例隐式覆盖),
  隐式覆盖的批次在 `note` 里标注
- 用例的「关联缺陷」= 直接挂在用例上的 + 由该用例执行记录产生的,按缺陷 ID 去重
- 批次影响分析会附带当前阶段准出门禁结论(`summary` 里的 `<阶段> 准出门禁`,取值 达标/未达标/未配置)
- 未关闭缺陷的判定与门禁一致:`status != 关闭`
- 缺陷只挂了执行记录时,来源用例与所属批次从执行记录回溯,避免影响分析与来源弹窗显示为空

### 血缘体检

```
GET /api/lineage/overview?project_id=1
```

```json
{
  "project_id": 1,
  "counts": {"requirement": 2, "testcase": 3, "plan": 2, "run": 4, "defect": 4, "environment": 2},
  "coverage": {"covered_requirements": 2, "requirement_coverage": 100.0,
               "linked_testcases": 2, "testcase_link_rate": 66.7, "orphan_defects": 1},
  "gaps": [{"level": "warning", "text": "1 个缺陷没有来源用例/执行记录/批次,追溯链断裂"}]
}
```

体检会报出五类断链:需求无用例覆盖(`warning`)、用例未关联需求(`info`)、
缺陷无来源(`warning`)、批次未圈选范围(`info`)、执行记录未归属环境(`info`)。
一项都没有时返回单条 `level=success` 的「追溯关系完整,没有发现断链」。
`orphan_defects` 只统计用例、执行记录、批次三者全空的缺陷。

### 与既有追溯接口的关系

`/api/testcases/{id}/traceability`、`/api/defects/{id}/traceability`、需求覆盖率矩阵行内的
`traceability` 仍然保留,给列表页弹窗用;血缘接口在其之上做整图与影响面分析,两者口径一致:
用例追溯的缺陷集合同样包含「仅挂执行记录」的缺陷,缺陷追溯同样会从执行记录回溯用例与批次
(响应里带 `via_run: true` 标记)。

---

## 27. 接口测试

**前缀**: `/api/apitest`

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/assert-catalog` | 取值来源/比较方式/请求体类型等编辑器目录 | 登录用户 |
| GET | `/cases` | 接口用例列表(按模块/关键字/启用筛选) | 项目成员 |
| GET | `/modules` | 该项目已用过的模块名及用例数 | 项目成员 |
| POST | `/cases` | 新建接口用例 | 可编辑 |
| GET | `/cases/{id}` | 用例详情(认证信息脱敏) | 项目成员 |
| PUT | `/cases/{id}` | 修改接口用例 | 可编辑 |
| DELETE | `/cases/{id}` | 删除接口用例 | 可编辑 |
| POST | `/cases/{id}/run` | 执行单条用例 | 可编辑 |
| POST | `/cases/batch-run` | 批量执行(按 ID 列表或按模块) | 可编辑 |
| GET | `/cases/{id}/runs` | 该用例的历史执行记录 | 项目成员 |
| GET | `/scenarios` | 场景列表 | 项目成员 |
| POST | `/scenarios` | 新建场景(步骤编排) | 可编辑 |
| GET | `/scenarios/{id}` | 场景详情 | 项目成员 |
| PUT | `/scenarios/{id}` | 修改场景 | 可编辑 |
| DELETE | `/scenarios/{id}` | 删除场景 | 可编辑 |
| POST | `/scenarios/{id}/run` | 按步骤顺序执行场景 | 可编辑 |
| GET | `/scenarios/{id}/runs` | 该场景的历史执行记录 | 项目成员 |
| GET | `/runs` | 执行记录列表(多维筛选) | 项目成员 |
| GET | `/runs/{id}` | 执行记录详情(含请求响应快照) | 项目成员 |
| GET | `/stats` | 接口测试统计与趋势 | 项目成员 |
| POST | `/runs/{id}/to-defect` | 失败记录一键转缺陷 | 可编辑 |

执行是**真发 HTTP 请求**(见 `backend/app/apitest.py`),不是模拟。三张表:`api_cases`、
`api_scenarios`、`api_runs`,由 `Base.metadata.create_all` 自动建。

### 变量与地址

- 请求地址、请求头、查询参数、请求体、认证信息、断言路径与期望值里都可以写 `${变量名}`,执行时替换
- 变量来源:执行时传入的 `variables`、场景级 `variables`、步骤级 `variables`,以及上一步「变量提取」的结果;
  优先级为后者覆盖前者,批量执行与场景内按顺序传递
- 变量名需匹配 `^[A-Za-z_][A-Za-z0-9_]{0,63}$`
- 地址以 `/` 开头时拼到所选测试环境的访问地址上;写完整 `http(s)://` 地址则直连
- 只允许 http/https,且必须带主机名;云元数据等内网地址默认拦截(`APITEST_BLOCKED_HOSTS` 可配)

### 断言与提取

`assertions[]` 每项:`source`(`status_code`/`duration_ms`/`header`/`json`/`text`)、`expr`(取值路径,
如 `data.list[0].name`)、`op`(`eq`/`ne`/`contains`/`not_contains`/`regex`/`gt`/`ge`/`lt`/`le`/
`exists`/`not_exists`)、`expected`、`enabled`。

**期望状态码始终参与判定**,额外断言任一条不通过整条用例即失败。
`extract[]` 每项:`var`、`source`、`expr`、`enabled`,提取结果写入本次执行的变量表。

### 执行接口用例

```
POST /api/apitest/cases/{id}/run
```

```json
{ "env_id": 3, "variables": {"userId": "1001"}, "plan_id": 18, "stage": "SIT" }
```

| 字段 | 说明 |
|------|------|
| `env_id` | 测试环境;地址写完整可不选 |
| `variables` | 执行期变量,覆盖用例里的占位符 |
| `plan_id` | 测试批次;**与 `testcase_id` 同时具备时回写一条功能执行记录** |
| `stage` | `SIT`/`UAT`/`PRE`,默认 SIT |

用例若关联了功能用例(`testcase_id`)且指定了 `plan_id`,执行结果会写成一条 `TestRun`,
进入既有的通过率、测试报告与阶段门禁口径,而不是自成一套数字。回写的 `run_id` 在执行记录里可见。

返回执行记录详情(含 `request_headers`/`request_body`/`response_headers`/`response_body`)。

### 批量执行

```
POST /api/apitest/cases/batch-run
```

```json
{
  "project_id": 1, "case_ids": [121, 122], "only_enabled": true, "module": "",
  "env_id": null, "variables": {}, "plan_id": null, "stage": "SIT", "stop_on_fail": false
}
```

- `case_ids` 最多 100 条;**给了 `case_ids` 就按调用方给的顺序执行**(批量内变量按序传递,不能重排),
  不给则按 `module` 圈选并按模块+ID 排序
- `only_enabled` 默认 true,停用用例直接跳过
- `stop_on_fail` 为 true 时遇到第一条失败即中断,后续用例计入 `skipped`

```json
{
  "batch_id": "a54a5f80b8084494", "total": 2, "executed": 2,
  "passed": 2, "failed": 0, "skipped": 0, "errors": [],
  "env_id": null, "duration_ms": 813, "runs": [ ... ]
}
```

`total` 是命中条数,`executed` 是真正发出的条数,差额进 `errors`(配置错误,如环境不存在)或 `skipped`。

### 场景编排

`steps[]` 每项:`api_case_id`、`name`、`on_fail`(`stop` 中断 / `continue` 继续)、`variables[]`。
最多 50 步;步骤里的用例必须属于同一项目,否则 400。

`POST /api/apitest/scenarios/{id}/run` 按顺序执行,上一步提取的变量自动带入下一步:

```json
{
  "batch_id": "0f5b1ec7056046f2", "scenario_id": 16, "name": "登录场景", "status": "通过",
  "total_steps": 3, "executed": 2, "passed": 2, "failed": 0,
  "skipped": [{"step_index": 2, "api_case_id": 130, "reason": "前序步骤失败,已中断"}],
  "variables": {"token": "***"}, "duration_ms": 4432, "runs": [ ... ]
}
```

步骤引用的用例已被删除时记入 `skipped`(原因「接口用例已被删除」)并继续,不算执行失败。
场景的 `last_status`/`last_run_at` 同步更新。

### 执行记录

```
GET /api/apitest/runs?project_id=1&kind=case&passed=false&api_case_id=121&scenario_id=16&batch_id=xxx&env_id=3&days=7&limit=100
```

| 参数 | 说明 |
|------|------|
| `kind` | `case` 单用例 / `scenario` 场景步骤,空为全部 |
| `passed` | `true`/`false`,不传为全部 |
| `api_case_id` | 只看某条用例的历史(列表页「历史」按钮走这个) |
| `scenario_id` / `batch_id` / `env_id` | 按场景、批次号、环境收窄 |
| `days` | 0-365,0 为不限,默认 0 |
| `limit` | 1-500,默认 50 |

列表项不含请求响应正文;`GET /runs/{id}` 才返回完整快照。

### 脱敏口径

- `Authorization`、`Cookie`、`token` 等敏感请求头在执行记录里一律存为 `***`
- 用例的认证信息(Bearer/Basic/自定义头的值)**查询时也只返回 `***`**,并附 `auth_value_set: true`
  表示库里确有值;更新时原样回传 `***` 即表示「不修改」,保留原值,避免脱敏占位符把真凭证覆盖掉
- 响应体最多保存 2MB(`MAX_RESPONSE_BYTES`),超出截断

这条口径是闭环的:因为查询接口本身也不回显凭证,所以「调本系统接口」的接口用例执行记录里
同样不会出现 token 明文。

### 统计

```
GET /api/apitest/stats?project_id=1&days=7
```

```json
{
  "cases": {"total": 12, "enabled": 10, "never_run": 3},
  "scenarios": 2,
  "runs": {"total": 80, "passed": 62, "pass_rate": 77.5, "avg_duration_ms": 210},
  "recent": {"total": 30, "passed": 25, "pass_rate": 83.3},
  "latest_pass_rate": 83.3,
  "trend": [{"date": "2026-11-10", "total": 12, "passed": 10}],
  "top_failures": [{"name": "开户接口", "count": 4}]
}
```

`runs.pass_rate` 是历次通过率,`latest_pass_rate` 是**每条用例只取最近一次结果**的通过率,
口径与功能用例通过率一致。统计里的通过数一律用整数计数聚合,不能对布尔列直接求和。

### 失败转缺陷

```
POST /api/apitest/runs/{id}/to-defect
```

```json
{ "title": "开户接口 接口测试未通过", "severity": "严重", "priority": "P1",
  "assignee_id": 5, "description": "补充说明" }
```

`severity`/`priority` 留空时取数据字典里该项目的**常规档位**(不是首项),并校验取值合法;
通过的记录转缺陷返回 400。生成的缺陷描述自动带上接口、状态码、耗时、未通过断言(最多 10 条)、
请求体与响应体快照,以及来源执行记录编号,开发不必再问一遍。

---

## 28. 开放平台

开放平台分两套入口:

| 前缀 | 鉴权 | 用途 |
|------|------|------|
| `/api/open/v1` | API 令牌(`tcpat_` 开头) | 供 CI、脚本、外部系统读取项目数据、回写执行结果 |
| `/api/open` | 管理员登录会话 | 后台「开放平台」页使用:管理令牌、Webhook 订阅与投递记录 |

三张表 `api_tokens`、`webhook_subscriptions`、`webhook_deliveries` 由 `Base.metadata.create_all` 自动建。
`/api/open/*` 管理接口全部要求管理员,非 admin 返回 403。

### 28.1 API 令牌

令牌明文形如 `tcpat_<随机串>`,**只在创建响应里返回一次**;库里只存 SHA-256 摘要,列表只回显前 12 位前缀与状态。
调用 `/api/open/v1/*` 时二选一携带:

```
Authorization: Bearer tcpat_xxxxxxxx
```

```
X-API-Key: tcpat_xxxxxxxx
```

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/api/open/catalog` | 能力目录:权限项、可订阅事件、令牌/密钥前缀、签名头与规则 | Admin |
| GET | `/api/open/tokens` | 令牌列表(不含明文) | Admin |
| POST | `/api/open/tokens` | 创建令牌,响应一次性返回明文 `token` | Admin |
| POST | `/api/open/tokens/{id}/revoke` | 吊销令牌(不可恢复,重复吊销 400) | Admin |
| DELETE | `/api/open/tokens/{id}` | 删除令牌(立即失效),返回 `{ok, message}` | Admin |

```
POST /api/open/tokens
```

```json
{ "name": "CI 读写", "project_id": 3, "scopes": ["read", "write"], "expires_in_days": 30 }
```

| 字段 | 说明 |
|------|------|
| `name` | 必填,1-100 字 |
| `project_id` | 绑定项目;不传为「全部项目」 |
| `scopes` | `read`:读取项目、用例、批次、缺陷与执行记录;`write`:回写执行结果;至少一项,未知权限 400 |
| `expires_in_days` | 有效期 1-3650 天;不传为永不过期 |

列表项字段:`id`、`name`、`project_id`、`project_name`、`token_prefix`、`scopes`、`status`(`有效`/`已吊销`/`已过期`)、
`created_by`、`created_by_name`、`created_at`、`expires_at`、`last_used_at`、`revoked_at`;仅创建响应额外含 `token` 明文。

鉴权失败统一 401,`detail` 区分原因:`缺少访问令牌: 请使用 Authorization: Bearer <token> 或 X-API-Key 请求头`、
`访问令牌无效`、`访问令牌已吊销`、`访问令牌已过期`、`访问令牌所属项目已不存在`。
权限不足 403:`访问令牌缺少权限「write」(回写执行结果)`;访问绑定项目之外的项目 403:
`访问令牌仅限项目#3,不能访问项目#4`。每次通过鉴权都会刷新 `last_used_at`。

创建、吊销、删除令牌均写入操作日志(创建/吊销/删除API令牌)。

### 28.2 开放接口(令牌)

**前缀**: `/api/open/v1`

| 方法 | 路径 | 说明 | 所需权限 |
|------|------|------|------|
| GET | `/me` | 当前令牌信息:名称、前缀、绑定项目、权限、有效期、最近使用时间 | 有效令牌即可 |
| GET | `/projects` | 令牌可见的项目列表(绑定项目时只含该项目) | read |
| GET | `/projects/{project_id}/testcases` | 用例列表,分页返回 `{total, page, page_size, items}` | read |
| GET | `/projects/{project_id}/plans` | 测试计划(批次)列表 | read |
| GET | `/projects/{project_id}/defects` | 缺陷列表 | read |
| GET | `/projects/{project_id}/runs` | 执行记录列表(附用例标题、环境名、执行人姓名) | read |
| POST | `/projects/{project_id}/runs` | 回写执行结果 | write |

读接口查询参数:

| 接口 | 参数 |
|------|------|
| `testcases` | `keyword`(标题模糊)、`module`、`status`、`review_status`、`page`(默认 1)、`page_size`(1-200,默认 50);按 id 倒序 |
| `plans` | 无;按 id 倒序 |
| `defects` | `status`、`severity`、`priority`、`keyword`(标题模糊)、`limit`(1-500,默认 100);按 id 倒序 |
| `runs` | `plan_id`、`stage`、`status`、`days`(0-3650,0 不限)、`limit`(1-500,默认 100);按 id 倒序 |

项目不存在返回 404;绑定项目的令牌访问其他项目返回 403。

#### 回写执行结果

```
POST /api/open/v1/projects/{project_id}/runs
```

```json
{
  "plan_id": 18, "stage": "SIT", "env_id": 3, "framework": "pytest", "build_number": "B-27",
  "results": [
    {"testcase_id": 101, "status": "通过", "remark": "冒烟通过", "screenshot": "", "duration_seconds": 12},
    {"testcase_id": 102, "status": "失败", "remark": "断言失败"}
  ]
}
```

| 字段 | 说明 |
|------|------|
| `plan_id` | 必填,须属于路径里的项目(否则 400),且未完成(否则 400) |
| `stage` | `SIT`/`UAT`/`PRE`;留空取计划当前阶段 |
| `env_id` | 测试环境,须属于该项目且未停用;不传不归属环境 |
| `framework` / `build_number` | 写入执行备注前缀 `[framework] [Build#xx]`,并记入操作日志 |
| `results[]` | 1-500 条:`testcase_id`、`status`(`通过`/`失败`/`阻塞`)、`remark`、`screenshot`、`duration_seconds`、`executed_at`(ISO 时间,缺省当前时间) |

校验与落库复用 `/api/automation/batch` 同一套逻辑(`apply_results`):用例不存在、不属于该项目、未纳入计划用例范围、状态非法
都不落库,逐条计入 `errors`(最多返回 20 条);写入的执行记录 `executed_by` 为令牌创建人(创建人已停用时 400);
同步更新用例当前状态,计入通过率、报告与阶段门禁口径。失败条目会触发 `run.failed` Webhook(`run_source` 为「自动化回写」),
一次请求的多条失败共用一个事件 id。成功写入后记操作日志「开放接口提交」。

```json
{ "plan_id": 18, "stage": "SIT", "total": 2, "success": 1, "failed": 1, "errors": ["用例#999: 未纳入计划#18的用例范围"] }
```

### 28.3 出向 Webhook

平台在业务事件发生时,按项目下的订阅向外部地址 **POST** 带签名的 JSON。投递在后台线程执行,任何失败只落投递记录,不影响业务事务。
(第 19 节 `/api/integrations/webhook` 是外部调本平台的**入向**回调,两者不是一回事。)

| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| GET | `/api/open/webhooks` | 订阅列表,可按 `project_id` 筛选;含各订阅投递统计 | Admin |
| POST | `/api/open/webhooks` | 新建订阅,响应一次性返回明文 `secret` | Admin |
| PUT | `/api/open/webhooks/{id}` | 修改名称/地址/事件/启停(不能改项目与密钥) | Admin |
| DELETE | `/api/open/webhooks/{id}` | 删除订阅及其全部投递记录,返回 `{ok, message}` | Admin |
| POST | `/api/open/webhooks/{id}/rotate-secret` | 轮换签名密钥,新密钥只返回一次 `{id, secret}` | Admin |
| POST | `/api/open/webhooks/{id}/test` | 同步发一条 `ping` 并返回投递结果 | Admin |
| GET | `/api/open/webhooks/deliveries` | 投递记录列表 | Admin |
| GET | `/api/open/webhooks/deliveries/{id}` | 投递详情(含完整请求体与目标地址) | Admin |
| POST | `/api/open/webhooks/deliveries/{id}/retry` | 重新投递一次(同步执行并返回最新结果) | Admin |

```
POST /api/open/webhooks
```

```json
{ "name": "缺陷群机器人", "project_id": 3, "url": "https://bot.example.com/hook", "events": ["defect.created"], "secret": "", "enabled": true }
```

| 字段 | 说明 |
|------|------|
| `name` | 必填,1-100 字 |
| `project_id` | 所属项目,必填 |
| `url` | http/https 且带主机名,最长 500;云元数据等内网地址拦截(`APITEST_BLOCKED_HOSTS`) |
| `events` | 至少一个可订阅事件,未知事件 400(见下表) |
| `secret` | 留空自动生成 `whsec_` 开头的密钥;手填需 8-128 字符 |
| `enabled` | 默认 true;停用后不再产生新投递 |

订阅列表项:`id`、`name`、`project_id`、`project_name`、`url`、`events`、`enabled`、`secret_masked`(`***`,不返回明文)、
`has_secret`、`delivery_total`、`delivery_success`、`delivery_failed`、`last_status`、`last_delivery_at`、`created_at`、`updated_at`;
仅创建响应额外含 `secret` 明文。新建/编辑/删除/轮换密钥/测试/重试均写操作日志。

#### 可订阅事件

| 事件 | 触发时机 | `data` 字段 |
|------|---------|-------------|
| `defect.created` | 新建缺陷 | `defect_id`、`title`、`severity`、`priority`、`status`、`project_id`、`testcase_id`、`plan_id`、`assignee_id`、`reporter_id` |
| `defect.status_changed` | 缺陷状态实际发生变化 | 同 `defect.created`,另加 `from_status`、`to_status`、`operator` |
| `run.failed` | 手工执行、自动化批量回写或开放接口回写出现「失败」结果 | `run_source`(`手工执行`/`自动化回写`)、`testcase_id`、`testcase_title`、`plan_id`、`plan_version`、`stage`、`remark`(≤500 字)、`env`;手工执行另带 `run_id` |
| `stage.advanced` | 阶段推进(含强制推进) | `plan_id`、`plan_version`、`from_stage`、`to_stage`、`forced`、`gate_passed`、`operator` |
| `plan.completed` | 计划完成(含强制完成) | `plan_id`、`plan_version`、`stage`、`forced`、`gate_passed`、`operator` |

`ping` 为「测试」按钮专用事件(`data` 为 `{"message": "这是一条连通性测试消息"}`),不可订阅。

#### 请求格式与签名

投递报文:

```json
{ "id": "0f5b1ec7056046f2a54a5f80b8084494", "event": "run.failed", "created_at": "2026-12-22T10:00:00", "project_id": 3, "data": { } }
```

| 请求头 | 说明 |
|--------|------|
| `X-TC-Event` | 事件名,如 `run.failed`;测试为 `ping` |
| `X-TC-Delivery` | 投递记录编号 |
| `X-TC-Timestamp` | 发送时的 Unix 秒级时间戳 |
| `X-TC-Signature` | `sha256=hex(HMAC_SHA256(secret, X-TC-Timestamp + "." + 请求体原文))` |
| `User-Agent` | `TestCasePlatform-Webhook/1.0` |

- 请求体为 UTF-8 JSON 原文,签名针对原文计算,接收方应先取原始字节再解析
- 接收方用订阅密钥重算签名并做常量时间比较;可自行校验 `X-TC-Timestamp` 与当前时间差以拒绝重放
- 不跟随重定向(`3xx` 记为失败);连接与读取超时 8 秒;对方返回 2xx 记为成功,否则记为失败并记录 `HTTP <状态码>`
- 对方响应体最多留存 1000 字符

#### 投递记录

```
GET /api/open/webhooks/deliveries?webhook_id=5&project_id=3&event=run.failed&status=failed&limit=100
```

| 参数 | 说明 |
|------|------|
| `webhook_id` / `project_id` | 按订阅、项目收窄 |
| `event` | 事件名;`ping` 可筛出连通性测试 |
| `status` | `success` 成功 / `failed` 失败 / `pending` 待投递 |
| `limit` | 1-500,默认 100 |

列表项:`id`、`webhook_id`、`webhook_name`、`project_id`、`event`、`event_id`(同一次事件广播共用,批量失败的 `run.failed` 共用一个)、
`status`、`attempts`、`response_code`、`response_body`、`error`、`duration_ms`、`created_at`、`delivered_at`、`payload`(前 2000 字符);
详情接口返回完整 `payload` 与订阅当前 `url`。

重试 `POST /api/open/webhooks/deliveries/{id}/retry` 按订阅**当前**密钥与地址同步再发一次,`attempts` 累加,
成功写入 `delivered_at`;`pending` / `success` / `failed` 均可重试。订阅或投递记录不存在返回 404。
删除订阅会级联删除其全部投递记录。

---

## 通用说明

### 认证

所有需要认证的接口需在请求头中携带 Token:

```
Authorization: Bearer <access_token>
```

### 错误响应

```json
{
  "detail": "错误描述"
}
```

### 分页响应

```json
{
  "total": 100,
  "page": 1,
  "page_size": 20,
  "items": [...]
}
```

### 权限说明

| 角色 | 说明 |
|------|------|
| admin | 管理员，所有权限 |
| member | 普通成员，受项目权限控制 |
| manager | 项目管理角色 |
| test_lead | 测试负责人角色 |
| tester | 测试执行角色 |
| viewer | 只读角色 |
