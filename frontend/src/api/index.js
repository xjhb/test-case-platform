import axios from 'axios'
import { ElMessage } from 'element-plus'

const request = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

// 请求拦截:自动带上 JWT
request.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截:统一错误处理 + 401 跳登录
request.interceptors.response.use(
  (response) => response.data,
  (error) => {
    const status = error.response?.status
    const msg = error.response?.data?.detail || error.message || '请求失败'
    if (status === 401) {
      localStorage.removeItem('token')
      localStorage.removeItem('user')
      localStorage.removeItem('login_info')
      if (location.hash !== '#/login') {
        location.hash = '#/login'
      }
    }
    // 428 = 密码已被重置,后端要求先改密。
    // 此时 MainLayout 已弹出不可关闭的改密窗口,这里不再重复弹错误提示,避免刷屏。
    if (status !== 428) {
      ElMessage.error(msg)
    }
    return Promise.reject(error)
  }
)

// ---- 认证 ----
export const authApi = {
  login: (data) => request.post('/auth/login', data),
  me: () => request.get('/auth/me'),
  register: (data) => request.post('/auth/register', data),
  changePassword: (data) => request.post('/auth/change-password', data),
  updateProfile: (data) => request.put('/auth/profile', data),
}

// ---- 项目 ----
export const projectApi = {
  list: () => request.get('/projects'),
  create: (data) => request.post('/projects', data),
  update: (id, data) => request.put(`/projects/${id}`, data),
  remove: (id) => request.delete(`/projects/${id}`),
  toggleStar: (id) => request.patch(`/projects/${id}/star`),
}

// ---- 测试用例 ----
export const testcaseApi = {
  list: (params) => request.get('/testcases', { params }),
  stats: (params) => request.get('/testcases/stats', { params }),
  create: (data) => request.post('/testcases', data),
  get: (id) => request.get(`/testcases/${id}`),
  update: (id, data) => request.put(`/testcases/${id}`, data),
  remove: (id) => request.delete(`/testcases/${id}`),
  submitReview: (id, reviewerId) => request.post(`/testcases/${id}/submit-review`, { reviewer_id: reviewerId ?? null }),
  approve: (id, comment = '') => request.post(`/testcases/${id}/approve`, { comment }),
  reject: (id, comment) => request.post(`/testcases/${id}/reject`, { comment }),
  traceability: (id) => request.get(`/testcases/${id}/traceability`),
  steps: (id) => request.get(`/testcases/${id}/steps`),
  saveSteps: (id, steps) => request.put(`/testcases/${id}/steps`, steps),
}

// 后端 page_size 上限为 200,逐页拉取项目下全部用例(供选择器使用)
export async function fetchAllTestcases(projectId) {
  const items = []
  for (let page = 1; ; page++) {
    const res = await testcaseApi.list({ project_id: projectId, page, page_size: 200 })
    const batch = res.items || []
    items.push(...batch)
    if (!batch.length || items.length >= (res.total ?? 0)) return items
  }
}

// ---- 测试计划(版本/轮次) ----
export const planApi = {
  list: (params) => request.get('/plans', { params }),
  create: (data) => request.post('/plans', data),
  progress: (id) => request.get(`/plans/${id}/progress`),
  advance: (id, targetStage, opts = {}) =>
    request.post(`/plans/${id}/advance`, {
      target_stage: targetStage || null,
      force: !!opts.force,
      reason: opts.reason || '',
    }),
  complete: (id, opts = {}) =>
    request.post(`/plans/${id}/complete`, { force: !!opts.force, reason: opts.reason || '' }),
  reopen: (id) => request.post(`/plans/${id}/reopen`),
  remove: (id) => request.delete(`/plans/${id}`),
  updateStageTimes: (id, data) => request.put(`/plans/${id}/stage-times`, data),
  countdown: (id, stage) => request.get(`/plans/${id}/countdown`, { params: stage ? { stage } : {} }),
  calendar: (params) => request.get('/plans/calendar', { params }),
  cases: (id) => request.get(`/plans/${id}/cases`),
  setCases: (id, testcaseIds, mode = 'replace') => request.post(`/plans/${id}/cases`, { testcase_ids: testcaseIds, mode }),
}

// ---- 文件上传 ----
export const uploadApi = {
  // el-upload 用:返回上传地址
  imageUrl: '/api/uploads/image',
  // 手动上传图片,返回 { url, filename }
  image: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return request.post('/uploads/image', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
}

// ---- 用例导入 ----
export const importApi = {
  // 模板下载地址(带 token 需手动处理,这里返回 url 供 a 标签或 fetch 用)
  templateUrl: '/api/imports/template',
  importFile: (projectId, file) => {
    const formData = new FormData()
    formData.append('file', file)
    return request.post(`/imports?project_id=${projectId}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
}

// ---- 成员管理 ----
export const userApi = {
  list: () => request.get('/users'),
  options: () => request.get('/users/options'),
  listStaff: (params) => request.get('/users/staff', { params }),
  create: (data) => request.post('/users', data),
  update: (id, data) => request.put(`/users/${id}`, data),
  assignProjects: (id, projectIds) =>
    request.put(`/users/${id}/projects`, { project_ids: projectIds }),
  remove: (id) => request.delete(`/users/${id}`),
  resetPassword: (id) => request.post(`/users/${id}/reset-password`),
  myProjects: () => request.get('/users/me/projects'),
}

// ---- 测试报告 ----
export const reportApi = {
  exportPlan: (planId) => `/api/reports/plan/${planId}/export`,
  exportPlanPdf: (planId) => `/api/reports/plan/${planId}/export-pdf`,
  generate: (planId, stage) => request.post('/reports/generate', null, { params: { plan_id: planId, stage } }),
  list: (params) => request.get('/reports/list', { params }),
  get: (id) => request.get(`/reports/${id}`),
  exportGenerated: (id) => `/api/reports/${id}/export`,
  remove: (id) => request.delete(`/reports/${id}`),
}

// ---- 阶段门禁 ----
export const gateApi = {
  rules: () => request.get('/gates/rules'),
  list: (params) => request.get('/gates', { params }),
  create: (data) => request.post('/gates', data),
  update: (id, data) => request.put(`/gates/${id}`, data),
  remove: (id) => request.delete(`/gates/${id}`),
  check: (planId, stage, kind) => request.get('/gates/check', { params: { plan_id: planId, stage, kind } }),
}

// ---- 测试环境 ----
export const envApi = {
  list: (params) => request.get('/environments', { params }),
  create: (data) => request.post('/environments', data),
  update: (id, data) => request.put(`/environments/${id}`, data),
  remove: (id) => request.delete(`/environments/${id}`),
  runs: (id, params) => request.get(`/environments/${id}/runs`, { params }),
}

// ---- 数据字典 ----
export const dictApi = {
  types: () => request.get('/dict/types'),
  options: (params) => request.get('/dict/options', { params }),
  effective: (params) => request.get('/dict/effective', { params }),
  list: (params) => request.get('/dict', { params }),
  create: (data) => request.post('/dict', data),
  update: (id, data) => request.put(`/dict/${id}`, data),
  remove: (id) => request.delete(`/dict/${id}`),
}

// ---- 项目模板 ----
export const templateApi = {
  list: () => request.get('/project-templates'),
  create: (data) => request.post('/project-templates', data),
  update: (id, data) => request.put(`/project-templates/${id}`, data),
  remove: (id) => request.delete(`/project-templates/${id}`),
  apply: (id, projectId) => request.post(`/project-templates/${id}/apply`, null, { params: { project_id: projectId } }),
  collect: (projectId) => request.get(`/project-templates/collect/${projectId}`),
}

// ---- 缺陷管理 ----
export const defectApi = {
  list: (params) => request.get('/defects', { params }),
  create: (data) => request.post('/defects', data),
  get: (id) => request.get(`/defects/${id}`),
  update: (id, data) => request.put(`/defects/${id}`, data),
  remove: (id) => request.delete(`/defects/${id}`),
  stats: (params) => request.get('/defects/stats/summary', { params }),
  traceability: (id) => request.get(`/defects/${id}/traceability`),
  statusFlow: () => request.get('/defects/status-flow'),
  attachments: (id) => request.get(`/defects/${id}/attachments`),
  uploadAttachment: (id, file) => {
    const fd = new FormData()
    fd.append('file', file)
    return request.post(`/defects/${id}/attachments`, fd, { headers: { 'Content-Type': 'multipart/form-data' } })
  },
  deleteAttachment: (attId) => request.delete(`/defects/attachments/${attId}`),
  downloadAttachment: (attId) => request.get(`/defects/attachments/${attId}/download`, { responseType: 'blob' }),
}

// ---- 通知 ----
export const notificationApi = {
  list: (params) => request.get('/notifications', { params }),
  unreadCount: () => request.get('/notifications/unread-count'),
  markRead: (data) => request.post('/notifications/mark-read', data),
  remove: (id) => request.delete(`/notifications/${id}`),
  scanStage: () => request.post('/notifications/scan-stage'),
}

// ---- 我的待办 ----
export const todoApi = {
  summary: () => request.get('/todo/summary'),
}

// ---- 用例版本 ----
export const versionApi = {
  list: (testcaseId) => request.get(`/testcases/${testcaseId}/versions`),
  get: (testcaseId, versionId) => request.get(`/testcases/${testcaseId}/versions/${versionId}`),
  rollback: (testcaseId, versionId) => request.post(`/testcases/${testcaseId}/versions/${versionId}/rollback`),
}

// ---- 自动化集成 ----
export const automationApi = {
  batchSubmit: (data) => request.post('/automation/batch', data),
  guide: () => request.get('/automation/guide'),
  importXml: (formData) => request.post('/automation/import-xml', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
  }),
}

// ---- 需求管理 ----
export const requirementApi = {
  list: (params) => request.get('/requirements', { params }),
  create: (data) => request.post('/requirements', data),
  get: (id) => request.get(`/requirements/${id}`),
  update: (id, data) => request.put(`/requirements/${id}`, data),
  remove: (id) => request.delete(`/requirements/${id}`),
  linkTestcases: (id, testcaseIds) => request.post(`/requirements/${id}/testcases`, testcaseIds),
  unlinkTestcase: (reqId, tcId) => request.delete(`/requirements/${reqId}/testcases/${tcId}`),
  getTestcases: (id) => request.get(`/requirements/${id}/testcases`),
  coverageMatrix: (projectId) => request.get('/requirements/coverage/matrix', { params: { project_id: projectId } }),
}

// ---- 测试执行 ----
export const runApi = {
  create: (data) => request.post('/runs', data),
  list: (testcaseId, planId, envId) =>
    request.get('/runs', { params: { testcase_id: testcaseId, plan_id: planId, env_id: envId || undefined } }),
  stepResults: (runId) => request.get(`/runs/${runId}/step-results`),
}

// ---- 团队管理 ----
export const teamApi = {
  list: () => request.get('/teams'),
  create: (data) => request.post('/teams', data),
  update: (id, data) => request.put(`/teams/${id}`, data),
  remove: (id) => request.delete(`/teams/${id}`),
  members: (id) => request.get(`/teams/${id}/members`),
  addMember: (id, data) => request.post(`/teams/${id}/members`, data),
  removeMember: (id, uid) => request.delete(`/teams/${id}/members/${uid}`),
  usersForSelect: () => request.get('/teams/users/list'),
}

// ---- 后台管理 ----
export const systemApi = {
  getConfig: () => request.get('/system/config'),
  updateConfig: (data) => request.put('/system/config', data),
}

// ---- 操作日志 ----
export const logApi = {
  list: (params) => request.get('/logs', { params }),
  actions: () => request.get('/logs/actions'),
  integrity: (params) => request.get('/logs/integrity', { params }),
  verify: (params) => request.post('/logs/integrity/verify', null, { params }),
  state: () => request.get('/logs/state'),
  anchor: (date) => request.get('/logs/anchor', { params: { date } }),
}

// ---- 驾驶舱统计 ----
export const statsApi = {
  dashboard: (params) => request.get('/stats/dashboard', { params }),
  passRateTrends: (params) => request.get('/stats/trends/pass-rate', { params }),
  defectConvergence: (params) => request.get('/stats/trends/defect-convergence', { params }),
  workloadDistribution: (params) => request.get('/stats/workload/distribution', { params }),
}

// ---- P2: RBAC / 文件夹 / 标签 / 自定义字段 / 轮次 / 批量执行 ----
export const p2Api = {
  // RBAC 项目角色
  listRoles: (pid) => request.get(`/p2/roles/${pid}`),
  assignRole: (pid, data) => request.post(`/p2/roles/${pid}`, data),
  removeRole: (pid, userId) => request.delete(`/p2/roles/${pid}/${userId}`),

  // 文件夹
  listFolders: (pid) => request.get(`/p2/folders/${pid}`),
  createFolder: (data) => request.post('/p2/folders', data),
  updateFolder: (fid, data) => request.put(`/p2/folders/${fid}`, data),
  deleteFolder: (fid) => request.delete(`/p2/folders/${fid}`),
  moveTestcase: (tcid, folderId) => request.post(`/p2/testcases/${tcid}/move`, null, { params: { folder_id: folderId } }),

  // 标签
  listTags: (pid) => request.get(`/p2/tags/${pid}`),
  createTag: (data) => request.post('/p2/tags', data),
  deleteTag: (tagId) => request.delete(`/p2/tags/${tagId}`),
  assignTags: (tcid, tagIds) => request.post(`/p2/testcases/${tcid}/tags`, { tag_ids: tagIds }),
  getTestcaseTags: (tcid) => request.get(`/p2/testcases/${tcid}/tags`),

  // 自定义字段
  listCustomFields: (pid) => request.get(`/p2/custom-fields/${pid}`),
  createCustomField: (data) => request.post('/p2/custom-fields', data),
  deleteCustomField: (fieldId) => request.delete(`/p2/custom-fields/${fieldId}`),
  getTestcaseCustomFields: (tcid) => request.get(`/p2/testcases/${tcid}/custom-fields`),
  setTestcaseCustomFields: (tcid, values) => request.post(`/p2/testcases/${tcid}/custom-fields`, values),

  // 测试轮次
  listRounds: (planId) => request.get(`/p2/rounds/${planId}`),
  createRound: (data) => request.post('/p2/rounds', data),
  completeRound: (rid) => request.put(`/p2/rounds/${rid}/complete`),

  // 批量执行
  batchExecute: (data) => request.post('/p2/batch-execute', data),
}

// ---- 外部集成 ----
export const integrationApi = {
  // 通道配置状态与连通性自检
  status: () => request.get('/integrations/status'),
  selfTest: (target) => request.post('/integrations/self-test', { target }),

  // Webhook
  receiveWebhook: (data) => request.post('/integrations/webhook', data),
  webhookEvents: (limit = 50) => request.get('/integrations/webhook-events', { params: { limit } }),

  // 缺陷同步
  syncDefect: (data) => request.post('/integrations/defect/sync', data),
  pushDefect: (defectId, targetSystem) =>
    request.post(`/integrations/defect/${defectId}/push`, null, { params: { target_system: targetSystem } }),
  defectLinks: (defectId) => request.get(`/integrations/defect/${defectId}/links`),

  // 通知
  sendNotification: (data) => request.post('/integrations/notify', data),

  // 自动化测试
  reportAutomationResult: (data) => request.post('/integrations/automation/result', data),

  // CI/CD
  triggerPipeline: (data) => request.post('/integrations/cicd/trigger', data),
}

// ---- 数据血缘与影响分析 ----
export const lineageApi = {
  graph: (params) => request.get('/lineage/graph', { params }),
  roots: (params) => request.get('/lineage/roots', { params }),
  impact: (params) => request.get('/lineage/impact', { params }),
  overview: (projectId) => request.get('/lineage/overview', { params: { project_id: projectId } }),
}

// ---- 接口测试 ----
export const apiTestApi = {
  catalog: () => request.get('/apitest/assert-catalog'),
  stats: (params) => request.get('/apitest/stats', { params }),

  // 接口用例
  listCases: (params) => request.get('/apitest/cases', { params }),
  modules: (projectId) => request.get('/apitest/modules', { params: { project_id: projectId } }),
  getCase: (id) => request.get(`/apitest/cases/${id}`),
  createCase: (data) => request.post('/apitest/cases', data),
  updateCase: (id, data) => request.put(`/apitest/cases/${id}`, data),
  removeCase: (id) => request.delete(`/apitest/cases/${id}`),
  runCase: (id, data) => request.post(`/apitest/cases/${id}/run`, data),
  batchRun: (data) => request.post('/apitest/cases/batch-run', data),
  caseRuns: (id, params) => request.get(`/apitest/cases/${id}/runs`, { params }),

  // 场景编排
  listScenarios: (params) => request.get('/apitest/scenarios', { params }),
  getScenario: (id) => request.get(`/apitest/scenarios/${id}`),
  createScenario: (data) => request.post('/apitest/scenarios', data),
  updateScenario: (id, data) => request.put(`/apitest/scenarios/${id}`, data),
  removeScenario: (id) => request.delete(`/apitest/scenarios/${id}`),
  runScenario: (id, data) => request.post(`/apitest/scenarios/${id}/run`, data),
  scenarioRuns: (id, params) => request.get(`/apitest/scenarios/${id}/runs`, { params }),

  // 执行记录
  listRuns: (params) => request.get('/apitest/runs', { params }),
  getRun: (id) => request.get(`/apitest/runs/${id}`),
  toDefect: (id, data) => request.post(`/apitest/runs/${id}/to-defect`, data),
}

// ---- 开放平台(API 令牌 / Webhook 订阅 / 投递记录) ----
export const openApi = {
  catalog: () => request.get('/open/catalog'),

  listTokens: () => request.get('/open/tokens'),
  createToken: (data) => request.post('/open/tokens', data),
  revokeToken: (id) => request.post(`/open/tokens/${id}/revoke`),
  removeToken: (id) => request.delete(`/open/tokens/${id}`),

  listWebhooks: (params) => request.get('/open/webhooks', { params }),
  createWebhook: (data) => request.post('/open/webhooks', data),
  updateWebhook: (id, data) => request.put(`/open/webhooks/${id}`, data),
  removeWebhook: (id) => request.delete(`/open/webhooks/${id}`),
  rotateSecret: (id) => request.post(`/open/webhooks/${id}/rotate-secret`),
  testWebhook: (id) => request.post(`/open/webhooks/${id}/test`),

  listDeliveries: (params) => request.get('/open/webhooks/deliveries', { params }),
  getDelivery: (id) => request.get(`/open/webhooks/deliveries/${id}`),
  retryDelivery: (id) => request.post(`/open/webhooks/deliveries/${id}/retry`),
}

// ---- 测试用例导出(浏览器直接下载,需手动带 token) ----
export const testcaseExportUrl = (projectId) => `/api/testcases/export?project_id=${projectId}`

export default request
