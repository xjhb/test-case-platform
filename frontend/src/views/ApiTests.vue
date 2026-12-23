<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiTestApi, projectApi, envApi, planApi, fetchAllTestcases } from '../api'
import { useDict } from '../composables/useDict'

const STAGES = ['SIT', 'UAT', 'PRE']
const stageLabel = (s) => (s === 'PRE' ? '预发版' : s)
const MASK = '***'

const tab = ref('cases')
const loading = ref(false)
const projects = ref([])
const projectId = ref(null)
const catalog = ref({ methods: [], body_types: [], auth_types: [], sources: [], ops: [], notes: [] })
const envs = ref([])
const plans = ref([])
const testcases = ref([])
const stats = ref(null)
const dict = useDict(projectId)

const severityOptions = computed(() => dict.labels('defect_severity'))
const priorityOptions = computed(() => dict.labels('defect_priority'))

// ---------- 接口用例 ----------
const cases = ref([])
const modules = ref([])
const caseFilter = reactive({ module: '', keyword: '', enabled: '' })
const selection = ref([])

async function loadCases() {
  if (!projectId.value) {
    cases.value = []
    return
  }
  loading.value = true
  try {
    const params = { project_id: projectId.value }
    if (caseFilter.module) params.module = caseFilter.module
    if (caseFilter.keyword.trim()) params.keyword = caseFilter.keyword.trim()
    if (caseFilter.enabled !== '') params.enabled = caseFilter.enabled === 'yes'
    cases.value = await apiTestApi.listCases(params)
  } finally {
    loading.value = false
  }
}

async function loadModules() {
  modules.value = projectId.value ? await apiTestApi.modules(projectId.value) : []
}

async function loadStats() {
  stats.value = projectId.value ? await apiTestApi.stats({ project_id: projectId.value, days: 7 }) : null
}

async function loadProjectScoped() {
  if (!projectId.value) return
  const [es, ps, tcs] = await Promise.all([
    envApi.list({ project_id: projectId.value }),
    planApi.list({ project_id: projectId.value }),
    fetchAllTestcases(projectId.value),
  ])
  envs.value = es.filter((e) => e.status !== '已停用')
  plans.value = ps
  testcases.value = tcs || []
}

async function reloadAll() {
  await Promise.all([loadCases(), loadModules(), loadStats(), loadProjectScoped()])
}

// ---------- 用例编辑 ----------
const kvRow = () => ({ key: '', value: '', enabled: true })
const assertRow = () => ({ source: 'status_code', expr: '', op: 'eq', expected: '', enabled: true })
const extractRow = () => ({ var: '', source: 'json', expr: '' })
const emptyCase = () => ({
  project_id: null, name: '', module: '', method: 'GET', path: '',
  headers: [], params: [], body_type: 'none', body: '',
  auth_type: 'none', auth_value: '', timeout_ms: 10000, expected_status: 200,
  assertions: [], extract: [], testcase_id: null, enabled: true, description: '',
})

const caseDialog = ref(false)
const caseSaving = ref(false)
const editingId = ref(null)
const form = reactive(emptyCase())
const authValueSet = ref(false)

const sourceMeta = (value) => catalog.value.sources.find((s) => s.value === value) || {}

function openCreate() {
  editingId.value = null
  authValueSet.value = false
  Object.assign(form, emptyCase(), { project_id: projectId.value, module: caseFilter.module || '' })
  caseDialog.value = true
}

async function openEdit(row) {
  const full = await apiTestApi.getCase(row.id)
  editingId.value = full.id
  authValueSet.value = !!full.auth_value_set
  Object.assign(form, emptyCase(), {
    ...full,
    headers: (full.headers || []).map((h) => ({ enabled: true, ...h })),
    params: (full.params || []).map((h) => ({ enabled: true, ...h })),
    assertions: (full.assertions || []).map((a) => ({ enabled: true, ...a })),
    extract: full.extract || [],
  })
  caseDialog.value = true
}

function pickAuthPlaceholder() {
  return {
    none: '',
    bearer: '粘贴 token,或写 ${变量名}',
    basic: '用户名:密码',
    header: '头名: 头值,例如 X-Auth: ${token}',
  }[form.auth_type] || ''
}

async function saveCase() {
  if (!form.name.trim()) {
    ElMessage.error('请填写用例名称')
    return
  }
  if (!form.path.trim()) {
    ElMessage.error('请填写接口地址')
    return
  }
  const payload = {
    ...form,
    name: form.name.trim(),
    headers: form.headers.filter((r) => r.key.trim()),
    params: form.params.filter((r) => r.key.trim()),
    assertions: form.assertions.filter((a) => a.source),
    extract: form.extract.filter((e) => e.var && e.var.trim()),
  }
  caseSaving.value = true
  try {
    if (editingId.value) {
      await apiTestApi.updateCase(editingId.value, payload)
    } else {
      await apiTestApi.createCase(payload)
    }
    caseDialog.value = false
    ElMessage.success('已保存')
    await Promise.all([loadCases(), loadModules(), loadStats()])
  } finally {
    caseSaving.value = false
  }
}

async function removeCase(row) {
  await ElMessageBox.confirm(`确定删除接口用例「${row.name}」?执行记录会一并删除。`, '提示', { type: 'warning' })
  const res = await apiTestApi.removeCase(row.id)
  const refs = res.referenced_by_scenarios || []
  ElMessage.success(refs.length ? `已删除,场景「${refs.join('、')}」里的该步骤会被跳过` : '已删除')
  await Promise.all([loadCases(), loadModules(), loadStats()])
}

// ---------- 执行 ----------
const runDialog = ref(false)
const running = ref(false)
const runTarget = ref(null) // {kind:'case'|'scenario'|'batch', id}
const runForm = reactive({ env_id: null, plan_id: null, stage: 'SIT', variables: [], stop_on_fail: false, only_enabled: true })
const batchSummary = ref(null)

function openRun(kind, id, name) {
  runTarget.value = { kind, id, name }
  batchSummary.value = null
  Object.assign(runForm, { env_id: envs.value[0]?.id || null, plan_id: null, stage: 'SIT', variables: [], stop_on_fail: false, only_enabled: true })
  runDialog.value = true
}

function variablesObject() {
  const out = {}
  runForm.variables.forEach((r) => {
    if (r.key && r.key.trim()) out[r.key.trim()] = String(r.value ?? '')
  })
  return out
}

const runDialogTitle = computed(() => {
  const t = runTarget.value
  if (!t) return ''
  if (t.kind === 'batch') return `批量执行接口用例 - ${t.name}`
  return `执行${t.kind === 'scenario' ? '场景' : '接口用例'} - ${t.name}`
})

async function submitRun() {
  const payload = {
    env_id: runForm.env_id || null,
    plan_id: runForm.plan_id || null,
    stage: runForm.stage,
    variables: variablesObject(),
  }
  running.value = true
  try {
    const t = runTarget.value
    if (t.kind === 'case') {
      const run = await apiTestApi.runCase(t.id, payload)
      runDialog.value = false
      openRunDetail(run)
    } else if (t.kind === 'scenario') {
      const res = await apiTestApi.runScenario(t.id, payload)
      runDialog.value = false
      ElMessage[res.status === '通过' ? 'success' : 'error'](
        `场景${res.status}:共 ${res.total_steps} 步,执行 ${res.executed} 步,通过 ${res.passed} 步`,
      )
      openScenarioResult(res)
    } else {
      const body = { ...payload, project_id: projectId.value, stop_on_fail: runForm.stop_on_fail, only_enabled: runForm.only_enabled }
      if (t.id === 'selection') body.case_ids = selection.value.map((c) => c.id)
      else if (t.id === 'module') body.module = caseFilter.module
      const res = await apiTestApi.batchRun(body)
      batchSummary.value = res
      if (res.runs && res.runs.length) openRunDetail(res.runs[res.runs.length - 1])
    }
    await Promise.all([loadCases(), loadStats()])
    if (tab.value === 'runs') await loadRuns()
  } finally {
    running.value = false
  }
}

// ---------- 批量 ----------
function openBatch(mode) {
  if (mode === 'selection' && !selection.value.length) {
    ElMessage.warning('请先勾选要执行的接口用例')
    return
  }
  if (mode === 'module' && !caseFilter.module) {
    ElMessage.warning('请先在筛选里选择一个模块')
    return
  }
  openRun('batch', mode, mode === 'selection' ? `已选 ${selection.value.length} 条` : `模块「${caseFilter.module}」`)
}

// ---------- 场景 ----------
const scenarios = ref([])
const scenarioKeyword = ref('')
const scenarioDialog = ref(false)
const scenarioSaving = ref(false)
const editingScenarioId = ref(null)
const scenarioForm = reactive({ project_id: null, name: '', description: '', variables: [], steps: [], enabled: true })

async function loadScenarios() {
  if (!projectId.value) {
    scenarios.value = []
    return
  }
  const params = { project_id: projectId.value }
  if (scenarioKeyword.value.trim()) params.keyword = scenarioKeyword.value.trim()
  scenarios.value = await apiTestApi.listScenarios(params)
}

function openScenarioCreate() {
  editingScenarioId.value = null
  Object.assign(scenarioForm, {
    project_id: projectId.value, name: '', description: '', variables: [], steps: [{ api_case_id: null, name: '', on_fail: 'stop', variables: [] }], enabled: true,
  })
  scenarioDialog.value = true
}

async function openScenarioEdit(row) {
  const full = await apiTestApi.getScenario(row.id)
  editingScenarioId.value = full.id
  Object.assign(scenarioForm, {
    project_id: full.project_id, name: full.name, description: full.description,
    variables: full.variables || [], enabled: full.enabled,
    steps: (full.steps || []).map((s) => ({
      api_case_id: s.api_case_id, name: s.name || '', on_fail: s.on_fail || 'stop', variables: s.variables || [],
    })),
  })
  scenarioDialog.value = true
}

async function saveScenario() {
  if (!scenarioForm.name.trim()) {
    ElMessage.error('请填写场景名称')
    return
  }
  const steps = scenarioForm.steps.filter((s) => s.api_case_id)
  if (!steps.length) {
    ElMessage.error('至少要有一个步骤')
    return
  }
  const payload = {
    project_id: scenarioForm.project_id,
    name: scenarioForm.name.trim(),
    description: scenarioForm.description,
    enabled: scenarioForm.enabled,
    variables: scenarioForm.variables.filter((v) => v.key && v.key.trim()),
    steps: steps.map((s) => ({
      api_case_id: s.api_case_id, name: s.name || '', on_fail: s.on_fail || 'stop',
      variables: (s.variables || []).filter((v) => v.key && v.key.trim()),
    })),
  }
  scenarioSaving.value = true
  try {
    if (editingScenarioId.value) await apiTestApi.updateScenario(editingScenarioId.value, payload)
    else await apiTestApi.createScenario(payload)
    scenarioDialog.value = false
    ElMessage.success('已保存')
    await Promise.all([loadScenarios(), loadStats()])
  } finally {
    scenarioSaving.value = false
  }
}

async function removeScenario(row) {
  await ElMessageBox.confirm(`确定删除场景「${row.name}」?`, '提示', { type: 'warning' })
  await apiTestApi.removeScenario(row.id)
  ElMessage.success('已删除')
  await Promise.all([loadScenarios(), loadStats()])
}

// ---------- 执行记录 ----------
const runs = ref([])
// case_id/case_name 只由用例行的「历史」按钮写入,用于把执行记录收窄到单条用例
const runFilter = reactive({ kind: '', passed: '', days: 7, case_id: null, case_name: '' })

async function loadRuns() {
  if (!projectId.value) {
    runs.value = []
    return
  }
  loading.value = true
  try {
    const params = { project_id: projectId.value, limit: 100, days: Number(runFilter.days) || 0 }
    if (runFilter.kind) params.kind = runFilter.kind
    if (runFilter.passed !== '') params.passed = runFilter.passed === 'yes'
    if (runFilter.case_id) params.api_case_id = runFilter.case_id
    runs.value = await apiTestApi.listRuns(params)
  } finally {
    loading.value = false
  }
}

function showCaseHistory(row) {
  runFilter.kind = ''
  runFilter.case_id = row.id
  runFilter.case_name = row.name
  tab.value = 'runs'
  loadRuns()
}

function clearCaseHistory() {
  runFilter.case_id = null
  runFilter.case_name = ''
  loadRuns()
}

const detailVisible = ref(false)
const detail = ref(null)
const scenarioResult = ref(null)

async function openRunDetail(row) {
  detail.value = await apiTestApi.getRun(row.id)
  scenarioResult.value = null
  detailVisible.value = true
}

function openScenarioResult(res) {
  scenarioResult.value = res
  detail.value = null
  detailVisible.value = true
}

const headerEntries = (obj) => Object.entries(obj || {})

// ---------- 转缺陷 ----------
const defectDialog = ref(false)
const defectSaving = ref(false)
const defectForm = reactive({ title: '', severity: '', priority: '', description: '' })
let defectRunId = null

function openDefect(row) {
  defectRunId = row.id
  Object.assign(defectForm, {
    title: `${row.name} 接口测试未通过`,
    // 接口失败不等于致命故障,默认取字典里的常规档位而不是首项
    severity: dict.pick('defect_severity', '严重'),
    priority: dict.pick('defect_priority', 'P1'),
    description: '',
  })
  defectDialog.value = true
}

async function submitDefect() {
  if (!defectForm.title.trim()) {
    ElMessage.error('请填写缺陷标题')
    return
  }
  defectSaving.value = true
  try {
    const res = await apiTestApi.toDefect(defectRunId, { ...defectForm, title: defectForm.title.trim() })
    defectDialog.value = false
    ElMessage.success(`已创建缺陷#${res.id}`)
  } finally {
    defectSaving.value = false
  }
}

const methodTag = (m) => ({ GET: 'success', POST: 'primary', PUT: 'warning', DELETE: 'danger', PATCH: 'warning' }[m] || 'info')
const statusTag = (s) => ({ 通过: 'success', 失败: 'danger', 异常: 'warning' }[s] || 'info')
const prettyJson = (text) => {
  if (!text) return ''
  try {
    return JSON.stringify(JSON.parse(text), null, 2)
  } catch {
    return text
  }
}

watch(projectId, async () => {
  caseFilter.module = ''
  caseFilter.keyword = ''
  selection.value = []
  // 用例 id 属于上一个项目,切项目时必须清掉,否则会拿别的项目的 id 去查
  runFilter.case_id = null
  runFilter.case_name = ''
  await reloadAll()
  if (tab.value === 'scenarios') await loadScenarios()
  if (tab.value === 'runs') await loadRuns()
})
watch(() => [caseFilter.module, caseFilter.enabled], loadCases)
watch(scenarioKeyword, loadScenarios)
watch(() => [runFilter.kind, runFilter.passed, runFilter.days], loadRuns)
watch(tab, async (t) => {
  if (t === 'scenarios' && !scenarios.value.length) await loadScenarios()
  if (t === 'runs' && !runs.value.length) await loadRuns()
})

onMounted(async () => {
  const [ps, cat] = await Promise.all([projectApi.list(), apiTestApi.catalog()])
  projects.value = Array.isArray(ps) ? ps : ps.items || []
  catalog.value = cat
  if (projects.value.length) projectId.value = projects.value[0].id
  else await reloadAll()
})
</script>

<template>
  <div>
    <div class="page-header">
      <h2>接口测试</h2>
      <el-select v-model="projectId" style="width: 220px" placeholder="选择项目">
        <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
      </el-select>
    </div>

    <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px"
              title="接口用例直接发真实 HTTP 请求并按断言判定;关联功能用例并指定测试批次后,执行结果会回写成一条功能执行记录,进入通过率、报告与阶段门禁的同一套口径。认证信息与敏感请求头一律脱敏留存。" />

    <el-row v-if="stats" :gutter="12" class="metrics-row" style="margin-bottom: 12px">
      <el-col :span="4"><el-card shadow="never"><div class="metric"><b>{{ stats.cases.total }}</b><span>接口用例</span></div></el-card></el-col>
      <el-col :span="4"><el-card shadow="never"><div class="metric"><b>{{ stats.cases.never_run }}</b><span>从未执行</span></div></el-card></el-col>
      <el-col :span="4"><el-card shadow="never"><div class="metric"><b>{{ stats.scenarios }}</b><span>场景</span></div></el-card></el-col>
      <el-col :span="4"><el-card shadow="never"><div class="metric"><b>{{ stats.runs.total }}</b><span>执行次数</span></div></el-card></el-col>
      <el-col :span="4"><el-card shadow="never"><div class="metric"><b>{{ stats.runs.pass_rate }}%</b><span>历次通过率</span></div></el-card></el-col>
      <el-col :span="4"><el-card shadow="never"><div class="metric"><b>{{ stats.latest_pass_rate }}%</b><span>最近结果通过率</span></div></el-card></el-col>
    </el-row>

    <el-tabs v-model="tab">
      <el-tab-pane label="接口用例" name="cases">
        <el-form :inline="true" style="margin-bottom: 8px">
          <el-form-item label="模块">
            <el-select v-model="caseFilter.module" clearable placeholder="全部" style="width: 160px">
              <el-option v-for="m in modules" :key="m.module" :label="`${m.module || '未分组'}(${m.count})`" :value="m.module" />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="caseFilter.enabled" style="width: 110px">
              <el-option label="全部" value="" />
              <el-option label="启用" value="yes" />
              <el-option label="停用" value="no" />
            </el-select>
          </el-form-item>
          <el-form-item label="关键字">
            <el-input v-model="caseFilter.keyword" clearable placeholder="名称/地址/模块" style="width: 200px"
                      @keyup.enter="loadCases" @clear="loadCases" />
          </el-form-item>
          <el-form-item>
            <el-button @click="loadCases">查询</el-button>
            <el-button type="primary" @click="openCreate" :disabled="!projectId">新建用例</el-button>
            <el-button @click="openBatch('selection')" :disabled="!selection.length">执行已选({{ selection.length }})</el-button>
            <el-button @click="openBatch('module')" :disabled="!caseFilter.module">执行本模块</el-button>
          </el-form-item>
        </el-form>

        <el-table :data="cases" v-loading="loading" border stripe empty-text="该项目还没有接口用例"
                  @selection-change="(v) => (selection = v)">
          <el-table-column type="selection" width="42" />
          <el-table-column prop="name" label="用例名称" min-width="180" show-overflow-tooltip />
          <el-table-column label="方法" width="90">
            <template #default="{ row }"><el-tag :type="methodTag(row.method)" size="small">{{ row.method }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="path" label="接口地址" min-width="240" show-overflow-tooltip />
          <el-table-column prop="module" label="模块" width="120" show-overflow-tooltip />
          <el-table-column label="关联功能用例" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">{{ row.testcase_title || '-' }}</template>
          </el-table-column>
          <el-table-column label="最近结果" width="100">
            <template #default="{ row }">
              <el-tag v-if="row.last_status" :type="statusTag(row.last_status)" size="small">{{ row.last_status }}</el-tag>
              <span v-else class="muted">未执行</span>
            </template>
          </el-table-column>
          <el-table-column prop="run_count" label="执行次数" width="90" />
          <el-table-column label="启用" width="70">
            <template #default="{ row }">
              <el-tag :type="row.enabled ? 'success' : 'info'" size="small">{{ row.enabled ? '是' : '否' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="200" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openRun('case', row.id, row.name)">执行</el-button>
              <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button link @click="showCaseHistory(row)">历史</el-button>
              <el-button link type="danger" @click="removeCase(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="场景编排" name="scenarios">
        <el-form :inline="true" style="margin-bottom: 8px">
          <el-form-item label="关键字">
            <el-input v-model="scenarioKeyword" clearable placeholder="场景名称" style="width: 200px" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="openScenarioCreate" :disabled="!projectId">新建场景</el-button>
          </el-form-item>
        </el-form>
        <el-table :data="scenarios" border stripe empty-text="还没有接口场景">
          <el-table-column prop="name" label="场景名称" min-width="200" show-overflow-tooltip />
          <el-table-column prop="step_count" label="步骤数" width="90" />
          <el-table-column prop="description" label="说明" min-width="200" show-overflow-tooltip />
          <el-table-column label="最近结果" width="100">
            <template #default="{ row }">
              <el-tag v-if="row.last_status" :type="statusTag(row.last_status)" size="small">{{ row.last_status }}</el-tag>
              <span v-else class="muted">未执行</span>
            </template>
          </el-table-column>
          <el-table-column prop="last_run_at" label="最近执行" width="170" />
          <el-table-column label="操作" width="200" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openRun('scenario', row.id, row.name)">执行</el-button>
              <el-button link type="primary" @click="openScenarioEdit(row)">编辑</el-button>
              <el-button link type="danger" @click="removeScenario(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="执行记录" name="runs">
        <el-form :inline="true" style="margin-bottom: 8px">
          <el-form-item label="类型">
            <el-select v-model="runFilter.kind" style="width: 120px">
              <el-option label="全部" value="" />
              <el-option label="单用例" value="case" />
              <el-option label="场景步骤" value="scenario" />
            </el-select>
          </el-form-item>
          <el-form-item label="结果">
            <el-select v-model="runFilter.passed" style="width: 110px">
              <el-option label="全部" value="" />
              <el-option label="通过" value="yes" />
              <el-option label="未通过" value="no" />
            </el-select>
          </el-form-item>
          <el-form-item label="时间范围">
            <el-select v-model="runFilter.days" style="width: 120px">
              <el-option label="不限" :value="0" />
              <el-option label="近 7 天" :value="7" />
              <el-option label="近 30 天" :value="30" />
              <el-option label="近 90 天" :value="90" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="runFilter.case_id">
            <el-tag closable type="warning" @close="clearCaseHistory">只看用例:{{ runFilter.case_name }}</el-tag>
          </el-form-item>
        </el-form>
        <el-table :data="runs" v-loading="loading" border stripe empty-text="暂无执行记录">
          <el-table-column prop="executed_at" label="执行时间" width="170" />
          <el-table-column prop="name" label="名称" min-width="180" show-overflow-tooltip />
          <el-table-column label="方法" width="90">
            <template #default="{ row }"><el-tag :type="methodTag(row.method)" size="small">{{ row.method }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="url" label="请求地址" min-width="240" show-overflow-tooltip />
          <el-table-column prop="status_code" label="状态码" width="90" />
          <el-table-column prop="duration_ms" label="耗时(ms)" width="100" />
          <el-table-column label="结果" width="90">
            <template #default="{ row }">
              <el-tag :type="row.passed ? 'success' : 'danger'" size="small">{{ row.passed ? '通过' : '未通过' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="trigger" label="触发" width="90" />
          <el-table-column label="操作" width="160" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openRunDetail(row)">详情</el-button>
              <el-button link type="warning" @click="openDefect(row)" :disabled="row.passed">转缺陷</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <!-- 用例编辑 -->
    <el-dialog v-model="caseDialog" :title="editingId ? '编辑接口用例' : '新建接口用例'" width="900px" top="6vh">
      <el-tabs>
        <el-tab-pane label="请求">
          <el-form label-width="100px">
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="用例名称"><el-input v-model="form.name" placeholder="例如:登录取 token" /></el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="模块">
                  <el-select v-model="form.module" filterable allow-create default-first-option clearable
                             placeholder="选择或输入新模块" style="width: 100%">
                    <el-option v-for="m in modules" :key="m.module" :label="m.module" :value="m.module" />
                  </el-select>
                </el-form-item>
              </el-col>
            </el-row>
            <el-form-item label="接口地址">
              <el-input v-model="form.path" placeholder="完整地址 http(s)://<your-server>/api/xxx,或以 / 开头由测试环境拼出">
                <template #prepend>
                  <el-select v-model="form.method" style="width: 100px">
                    <el-option v-for="m in catalog.methods" :key="m" :label="m" :value="m" />
                  </el-select>
                </template>
              </el-input>
            </el-form-item>
            <el-form-item label="查询参数">
              <div class="kv-list">
                <div v-for="(row, i) in form.params" :key="i" class="kv-row">
                  <el-checkbox v-model="row.enabled" />
                  <el-input v-model="row.key" placeholder="参数名" style="width: 200px" />
                  <el-input v-model="row.value" placeholder="参数值,可写 ${变量名}" />
                  <el-button link type="danger" @click="form.params.splice(i, 1)">删除</el-button>
                </div>
                <el-button link type="primary" @click="form.params.push(kvRow())">+ 添加参数</el-button>
              </div>
            </el-form-item>
            <el-form-item label="请求头">
              <div class="kv-list">
                <div v-for="(row, i) in form.headers" :key="i" class="kv-row">
                  <el-checkbox v-model="row.enabled" />
                  <el-input v-model="row.key" placeholder="头名" style="width: 200px" />
                  <el-input v-model="row.value" placeholder="头值,可写 ${变量名}" />
                  <el-button link type="danger" @click="form.headers.splice(i, 1)">删除</el-button>
                </div>
                <el-button link type="primary" @click="form.headers.push(kvRow())">+ 添加请求头</el-button>
              </div>
            </el-form-item>
            <el-form-item label="请求体">
              <el-radio-group v-model="form.body_type" size="small">
                <el-radio-button v-for="b in catalog.body_types" :key="b.value" :value="b.value">{{ b.label }}</el-radio-button>
              </el-radio-group>
              <el-input v-if="form.body_type !== 'none'" v-model="form.body" type="textarea" :rows="5"
                        :placeholder="form.body_type === 'json' ? '{&quot;key&quot;: &quot;${变量名}&quot;}' : '请求体内容'" />
            </el-form-item>
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="认证方式">
                  <el-select v-model="form.auth_type" style="width: 100%">
                    <el-option v-for="a in catalog.auth_types" :key="a.value" :label="a.label" :value="a.value" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item v-if="form.auth_type !== 'none'" label="认证信息">
                  <el-input v-model="form.auth_value" :placeholder="pickAuthPlaceholder()" show-password type="password" />
                  <div v-if="authValueSet" class="hint">已保存的凭证不回显(显示为 {{ MASK }}),不修改就保持原样</div>
                </el-form-item>
              </el-col>
            </el-row>
            <el-row :gutter="12">
              <el-col :span="8">
                <el-form-item label="超时(ms)"><el-input-number v-model="form.timeout_ms" :min="200" :max="120000" :step="500" style="width: 100%" /></el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="期望状态码"><el-input-number v-model="form.expected_status" :min="0" :max="599" style="width: 100%" /></el-form-item>
              </el-col>
              <el-col :span="8">
                <el-form-item label="启用"><el-switch v-model="form.enabled" /></el-form-item>
              </el-col>
            </el-row>
          </el-form>
        </el-tab-pane>

        <el-tab-pane :label="`断言与提取(${form.assertions.length}/${form.extract.length})`">
          <div class="section-title">断言(期望状态码始终参与判定,以下任一条不通过即失败)</div>
          <el-table :data="form.assertions" border size="small" empty-text="还没有断言">
            <el-table-column label="启用" width="60">
              <template #default="{ row }"><el-checkbox v-model="row.enabled" /></template>
            </el-table-column>
            <el-table-column label="取值来源" width="140">
              <template #default="{ row }">
                <el-select v-model="row.source" size="small">
                  <el-option v-for="s in catalog.sources" :key="s.value" :label="s.label" :value="s.value" />
                </el-select>
              </template>
            </el-table-column>
            <el-table-column label="取值路径" min-width="180">
              <template #default="{ row }">
                <el-input v-model="row.expr" size="small" :disabled="!sourceMeta(row.source).need_expr"
                          :placeholder="sourceMeta(row.source).expr_hint || '不需要'" />
              </template>
            </el-table-column>
            <el-table-column label="比较方式" width="130">
              <template #default="{ row }">
                <el-select v-model="row.op" size="small">
                  <el-option v-for="o in catalog.ops" :key="o.value" :label="o.label" :value="o.value" />
                </el-select>
              </template>
            </el-table-column>
            <el-table-column label="期望值" min-width="150">
              <template #default="{ row }">
                <el-input v-model="row.expected" size="small" :disabled="['exists', 'not_exists'].includes(row.op)" placeholder="可写 ${变量名}" />
              </template>
            </el-table-column>
            <el-table-column label="" width="70">
              <template #default="{ $index }"><el-button link type="danger" size="small" @click="form.assertions.splice($index, 1)">删除</el-button></template>
            </el-table-column>
          </el-table>
          <el-button link type="primary" style="margin-top: 6px" @click="form.assertions.push(assertRow())">+ 添加断言</el-button>

          <div class="section-title" style="margin-top: 16px">变量提取(提取结果可用于同批执行或场景后续步骤)</div>
          <el-table :data="form.extract" border size="small" empty-text="还没有提取规则">
            <el-table-column label="变量名" width="180">
              <template #default="{ row }"><el-input v-model="row.var" size="small" placeholder="如 token" /></template>
            </el-table-column>
            <el-table-column label="取值来源" width="150">
              <template #default="{ row }">
                <el-select v-model="row.source" size="small">
                  <el-option v-for="s in catalog.sources.filter((x) => x.value !== 'status_code' && x.value !== 'duration_ms')"
                             :key="s.value" :label="s.label" :value="s.value" />
                </el-select>
              </template>
            </el-table-column>
            <el-table-column label="取值路径" min-width="200">
              <template #default="{ row }"><el-input v-model="row.expr" size="small" placeholder="如 access_token 或 data.id" /></template>
            </el-table-column>
            <el-table-column label="" width="70">
              <template #default="{ $index }"><el-button link type="danger" size="small" @click="form.extract.splice($index, 1)">删除</el-button></template>
            </el-table-column>
          </el-table>
          <el-button link type="primary" style="margin-top: 6px" @click="form.extract.push(extractRow())">+ 添加提取</el-button>
        </el-tab-pane>

        <el-tab-pane label="关联与说明">
          <el-form label-width="100px">
            <el-form-item label="功能用例">
              <el-select v-model="form.testcase_id" clearable filterable placeholder="关联后,指定批次执行会回写一条功能执行记录" style="width: 100%">
                <el-option v-for="t in testcases" :key="t.id" :label="`#${t.id} ${t.title}`" :value="t.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="说明">
              <el-input v-model="form.description" type="textarea" :rows="4" placeholder="接口用途、前置条件、注意事项" />
            </el-form-item>
          </el-form>
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <el-button @click="caseDialog = false">取消</el-button>
        <el-button type="primary" :loading="caseSaving" @click="saveCase">保存</el-button>
      </template>
    </el-dialog>

    <!-- 执行 -->
    <el-dialog v-model="runDialog" :title="runDialogTitle" width="640px">
      <el-alert v-if="runTarget?.kind === 'batch' && batchSummary" type="success" :closable="false" style="margin-bottom: 10px"
                :title="`命中 ${batchSummary.total} 条,执行 ${batchSummary.executed} 条:通过 ${batchSummary.passed}、未通过 ${batchSummary.failed}、配置错误 ${batchSummary.errors.length}`" />
      <el-form label-width="90px">
        <el-form-item label="测试环境">
          <el-select v-model="runForm.env_id" clearable placeholder="地址写完整可不选" style="width: 100%">
            <el-option v-for="e in envs" :key="e.id" :label="`${e.name}(${stageLabel(e.stage)}) ${e.url || ''}`" :value="e.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="测试批次">
          <el-select v-model="runForm.plan_id" clearable placeholder="不选则不回写功能执行记录" style="width: 100%">
            <el-option v-for="p in plans" :key="p.id" :label="`${p.version}(${stageLabel(p.current_stage)})`" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="阶段">
          <el-radio-group v-model="runForm.stage">
            <el-radio-button v-for="s in STAGES" :key="s" :value="s">{{ stageLabel(s) }}</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="runTarget?.kind === 'batch'" label="选项">
          <el-checkbox v-model="runForm.only_enabled">只执行启用用例</el-checkbox>
          <el-checkbox v-model="runForm.stop_on_fail">遇到失败即中断</el-checkbox>
        </el-form-item>
        <el-form-item label="执行变量">
          <div class="kv-list">
            <div v-for="(row, i) in runForm.variables" :key="i" class="kv-row">
              <el-input v-model="row.key" placeholder="变量名" style="width: 180px" />
              <el-input v-model="row.value" placeholder="变量值" />
              <el-button link type="danger" @click="runForm.variables.splice(i, 1)">删除</el-button>
            </div>
            <el-button link type="primary" @click="runForm.variables.push({ key: '', value: '' })">+ 添加变量</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template v-if="batchSummary">
        <div class="section-title">配置错误</div>
        <el-table v-if="batchSummary.errors.length" :data="batchSummary.errors" border size="small">
          <el-table-column prop="name" label="用例" width="180" show-overflow-tooltip />
          <el-table-column prop="error" label="原因" min-width="240" show-overflow-tooltip />
        </el-table>
        <div v-else class="muted">无</div>
      </template>
      <template #footer>
        <el-button @click="runDialog = false">关闭</el-button>
        <el-button type="primary" :loading="running" @click="submitRun">
          {{ runTarget?.kind === 'batch' ? '开始批量执行' : '执行' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 场景编辑 -->
    <el-dialog v-model="scenarioDialog" :title="editingScenarioId ? '编辑场景' : '新建场景'" width="860px" top="6vh">
      <el-form label-width="90px">
        <el-row :gutter="12">
          <el-col :span="16"><el-form-item label="场景名称"><el-input v-model="scenarioForm.name" placeholder="例如:登录后查询项目列表" /></el-form-item></el-col>
          <el-col :span="8"><el-form-item label="启用"><el-switch v-model="scenarioForm.enabled" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="说明"><el-input v-model="scenarioForm.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="场景变量">
          <div class="kv-list">
            <div v-for="(row, i) in scenarioForm.variables" :key="i" class="kv-row">
              <el-checkbox v-model="row.enabled" />
              <el-input v-model="row.key" placeholder="变量名" style="width: 180px" />
              <el-input v-model="row.value" placeholder="变量值" />
              <el-button link type="danger" @click="scenarioForm.variables.splice(i, 1)">删除</el-button>
            </div>
            <el-button link type="primary" @click="scenarioForm.variables.push({ key: '', value: '', enabled: true })">+ 添加变量</el-button>
          </div>
        </el-form-item>
      </el-form>
      <div class="section-title">步骤(按顺序执行,上一步提取的变量自动带入下一步)</div>
      <el-table :data="scenarioForm.steps" border size="small" empty-text="还没有步骤">
        <el-table-column type="expand">
          <template #default="{ row }">
            <div class="kv-list" style="padding: 8px 16px">
              <div class="muted" style="margin-bottom: 4px">步骤级变量:同名时覆盖场景变量</div>
              <div v-for="(v, i) in row.variables" :key="i" class="kv-row">
                <el-input v-model="v.key" placeholder="变量名" size="small" style="width: 180px" />
                <el-input v-model="v.value" placeholder="变量值" size="small" />
                <el-button link type="danger" size="small" @click="row.variables.splice(i, 1)">删除</el-button>
              </div>
              <el-button link type="primary" size="small" @click="row.variables.push({ key: '', value: '' })">+ 添加步骤变量</el-button>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="#" type="index" width="50" />
        <el-table-column label="接口用例" min-width="260">
          <template #default="{ row }">
            <el-select v-model="row.api_case_id" filterable placeholder="选择接口用例" size="small" style="width: 100%">
              <el-option v-for="c in cases" :key="c.id" :label="`${c.name}(${c.method})`" :value="c.id" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="失败处理" width="130">
          <template #default="{ row }">
            <el-select v-model="row.on_fail" size="small">
              <el-option label="中断后续" value="stop" />
              <el-option label="继续执行" value="continue" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="" width="120">
          <template #default="{ $index }">
            <el-button link size="small" :disabled="$index === 0" @click="scenarioForm.steps.splice($index - 1, 0, scenarioForm.steps.splice($index, 1)[0])">上移</el-button>
            <el-button link type="danger" size="small" @click="scenarioForm.steps.splice($index, 1)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-button link type="primary" style="margin-top: 6px"
                 @click="scenarioForm.steps.push({ api_case_id: null, name: '', on_fail: 'stop', variables: [] })">+ 添加步骤</el-button>
      <template #footer>
        <el-button @click="scenarioDialog = false">取消</el-button>
        <el-button type="primary" :loading="scenarioSaving" @click="saveScenario">保存</el-button>
      </template>
    </el-dialog>

    <!-- 执行详情 -->
    <el-drawer v-model="detailVisible" :title="detail ? `执行详情 - ${detail.name}` : '场景执行结果'" size="60%">
      <template v-if="scenarioResult">
        <el-descriptions :column="3" border size="small" style="margin-bottom: 12px">
          <el-descriptions-item label="场景">{{ scenarioResult.name }}</el-descriptions-item>
          <el-descriptions-item label="结果">
            <el-tag :type="statusTag(scenarioResult.status)" size="small">{{ scenarioResult.status }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="耗时">{{ scenarioResult.duration_ms }} ms</el-descriptions-item>
          <el-descriptions-item label="步骤">共 {{ scenarioResult.total_steps }} 步 / 执行 {{ scenarioResult.executed }} 步</el-descriptions-item>
          <el-descriptions-item label="通过/未通过">{{ scenarioResult.passed }} / {{ scenarioResult.failed }}</el-descriptions-item>
          <el-descriptions-item label="批次号">{{ scenarioResult.batch_id }}</el-descriptions-item>
        </el-descriptions>
        <el-alert v-if="scenarioResult.skipped.length" type="warning" :closable="false" style="margin-bottom: 10px"
                  :title="`跳过 ${scenarioResult.skipped.length} 步:${scenarioResult.skipped.map((s) => s.reason).join(';')}`" />
        <el-table :data="scenarioResult.runs" border size="small">
          <el-table-column label="#" width="50">
            <template #default="{ row }">{{ row.step_index + 1 }}</template>
          </el-table-column>
          <el-table-column prop="name" label="用例" min-width="160" show-overflow-tooltip />
          <el-table-column prop="status_code" label="状态码" width="80" />
          <el-table-column prop="duration_ms" label="耗时(ms)" width="90" />
          <el-table-column label="结果" width="80">
            <template #default="{ row }">
              <el-tag :type="row.passed ? 'success' : 'danger'" size="small">{{ row.passed ? '通过' : '未通过' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="" width="80">
            <template #default="{ row }"><el-button link type="primary" size="small" @click="openRunDetail(row)">详情</el-button></template>
          </el-table-column>
        </el-table>
      </template>

      <template v-else-if="detail">
        <el-descriptions :column="3" border size="small" style="margin-bottom: 12px">
          <el-descriptions-item label="结果">
            <el-tag :type="detail.passed ? 'success' : 'danger'" size="small">{{ detail.passed ? '通过' : '未通过' }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="状态码">{{ detail.status_code ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="耗时">{{ detail.duration_ms }} ms</el-descriptions-item>
          <el-descriptions-item label="请求" :span="3">{{ detail.method }} {{ detail.url }}</el-descriptions-item>
          <el-descriptions-item label="触发方式">{{ detail.trigger }}</el-descriptions-item>
          <el-descriptions-item label="执行时间">{{ detail.executed_at }}</el-descriptions-item>
          <el-descriptions-item label="批次号">{{ detail.batch_id || '-' }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.run_id" label="功能执行记录" :span="3">已回写 TestRun#{{ detail.run_id }}</el-descriptions-item>
        </el-descriptions>

        <el-alert v-if="detail.error" type="error" :closable="false" :title="detail.error" style="margin-bottom: 12px" />

        <div class="section-title">断言判定</div>
        <el-table :data="detail.assertion_results" border size="small" empty-text="连接失败时不执行断言">
          <el-table-column label="结果" width="70">
            <template #default="{ row }">
              <el-tag :type="row.passed ? 'success' : 'danger'" size="small">{{ row.passed ? '通过' : '未通过' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="source" label="来源" width="110" />
          <el-table-column prop="expr" label="路径" min-width="120" show-overflow-tooltip />
          <el-table-column prop="op" label="比较" width="100" />
          <el-table-column prop="expected" label="期望" min-width="110" show-overflow-tooltip />
          <el-table-column prop="actual" label="实际" min-width="110" show-overflow-tooltip />
          <el-table-column prop="message" label="说明" min-width="180" show-overflow-tooltip />
        </el-table>

        <template v-if="detail.extracted.length">
          <div class="section-title">提取变量</div>
          <el-table :data="detail.extracted" border size="small">
            <el-table-column prop="var" label="变量名" width="160" />
            <el-table-column prop="source" label="来源" width="120" />
            <el-table-column prop="expr" label="路径" min-width="140" />
            <el-table-column label="是否取到" width="90">
              <template #default="{ row }">{{ row.found ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column prop="value" label="值" min-width="180" show-overflow-tooltip />
          </el-table>
        </template>

        <el-row :gutter="12" style="margin-top: 12px">
          <el-col :span="12">
            <div class="section-title">请求头(敏感头已脱敏)</div>
            <el-descriptions :column="1" border size="small">
              <el-descriptions-item v-for="[k, v] in headerEntries(detail.request_headers)" :key="k" :label="k">{{ v }}</el-descriptions-item>
            </el-descriptions>
            <div class="section-title">请求体</div>
            <pre class="code">{{ prettyJson(detail.request_body) || '(无)' }}</pre>
          </el-col>
          <el-col :span="12">
            <div class="section-title">响应头</div>
            <el-descriptions :column="1" border size="small">
              <el-descriptions-item v-for="[k, v] in headerEntries(detail.response_headers)" :key="k" :label="k">{{ v }}</el-descriptions-item>
            </el-descriptions>
            <div class="section-title">响应体</div>
            <pre class="code">{{ prettyJson(detail.response_body) || '(无)' }}</pre>
          </el-col>
        </el-row>

        <div style="margin-top: 12px; text-align: right">
          <el-button type="warning" :disabled="detail.passed" @click="openDefect(detail)">转缺陷</el-button>
        </div>
      </template>
    </el-drawer>

    <!-- 转缺陷 -->
    <el-dialog v-model="defectDialog" title="接口执行失败转缺陷" width="560px">
      <el-form label-width="90px">
        <el-form-item label="缺陷标题"><el-input v-model="defectForm.title" /></el-form-item>
        <el-form-item label="严重程度">
          <el-select v-model="defectForm.severity" style="width: 100%">
            <el-option v-for="s in severityOptions" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="defectForm.priority" style="width: 100%">
            <el-option v-for="p in priorityOptions" :key="p" :label="p" :value="p" />
          </el-select>
        </el-form-item>
        <el-form-item label="补充说明">
          <el-input v-model="defectForm.description" type="textarea" :rows="3"
                    placeholder="接口地址、断言结论、请求与响应快照会自动写入缺陷描述" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="defectDialog = false">取消</el-button>
        <el-button type="primary" :loading="defectSaving" @click="submitDefect">创建缺陷</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.page-header h2 {
  margin: 0;
  font-size: 20px;
  margin-right: auto;
}
.metric {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}
.metric b {
  font-size: 20px;
}
.metric span {
  font-size: 12px;
  color: #909399;
}
.muted {
  color: #909399;
  font-size: 12px;
}
.hint {
  font-size: 12px;
  color: #909399;
  line-height: 1.4;
}
.section-title {
  font-weight: 600;
  font-size: 13px;
  margin: 8px 0 6px;
}
.kv-list {
  width: 100%;
}
.kv-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.code {
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  border-radius: 4px;
  padding: 8px;
  font-size: 12px;
  max-height: 260px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
  margin: 0;
}
@media (max-width: 768px) {
  .metrics-row .el-col {
    flex: 0 0 50% !important;
    max-width: 50% !important;
    margin-bottom: 8px;
  }
}
</style>
