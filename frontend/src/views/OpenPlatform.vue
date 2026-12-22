<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { openApi, projectApi } from '../api'

const tab = ref('tokens')
const loading = ref(false)
const saving = ref(false)
const catalog = ref({ scopes: [], events: [], signature_rule: '', headers: [], auth_headers: [] })
const projects = ref([])

const fmtTime = (s) => (s ? s.replace('T', ' ') : '-')
const eventOptions = computed(() => [...catalog.value.events, { event: 'ping', label: '连通性测试' }])
const eventLabel = (e) => (e === 'ping' ? '连通性测试' : eventOptions.value.find((x) => x.event === e)?.label || e)
const scopeLabel = (s) => catalog.value.scopes.find((x) => x.scope === s)?.label || s
const STATUS_TYPE = { success: 'success', failed: 'danger', pending: 'info' }
const STATUS_LABEL = { success: '成功', failed: '失败', pending: '待投递' }
const statusType = (s) => STATUS_TYPE[s] || 'info'

async function confirmBox(message, title) {
  try {
    await ElMessageBox.confirm(message, title, { type: 'warning' })
    return true
  } catch {
    return false
  }
}

// ---------- 明文展示(令牌 / 签名密钥只显示一次) ----------
const secretDialog = ref(false)
const secretInfo = reactive({ title: '', secret: '', note: '' })

function showSecret(title, secret, note = '') {
  Object.assign(secretInfo, { title, secret, note })
  secretDialog.value = true
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {}
  const ta = document.createElement('textarea')
  ta.value = text
  ta.style.position = 'fixed'
  ta.style.opacity = '0'
  document.body.appendChild(ta)
  ta.select()
  let ok = false
  try {
    ok = document.execCommand('copy')
  } catch {}
  document.body.removeChild(ta)
  return ok
}

async function copySecret() {
  if (await copyText(secretInfo.secret)) ElMessage.success('已复制')
  else ElMessage.warning('复制失败,请手动选中复制')
}

// ---------- API 令牌 ----------
const tokens = ref([])
const tokenDialog = ref(false)
const tokenForm = reactive({ name: '', project_id: null, scopes: ['read'], expires_in_days: null })

async function loadTokens() {
  loading.value = true
  try {
    tokens.value = await openApi.listTokens()
  } finally {
    loading.value = false
  }
}

function openTokenCreate() {
  Object.assign(tokenForm, { name: '', project_id: null, scopes: ['read'], expires_in_days: null })
  tokenDialog.value = true
}

async function submitToken() {
  if (!tokenForm.name.trim()) {
    ElMessage.warning('请填写令牌名称')
    return
  }
  if (!tokenForm.scopes.length) {
    ElMessage.warning('至少选择一项权限')
    return
  }
  saving.value = true
  try {
    const payload = { name: tokenForm.name.trim(), project_id: tokenForm.project_id || null, scopes: [...tokenForm.scopes] }
    if (tokenForm.expires_in_days) payload.expires_in_days = Number(tokenForm.expires_in_days)
    const out = await openApi.createToken(payload)
    tokenDialog.value = false
    showSecret('API 令牌已创建', out.token, '令牌明文只显示这一次,关闭后无法再查看;请立即复制并保存到 CI/密钥管理系统中。')
    await loadTokens()
  } finally {
    saving.value = false
  }
}

async function revokeToken(row) {
  if (!(await confirmBox(`吊销后使用「${row.name}」的调用将立即返回 401,确定吊销?`, '吊销令牌'))) return
  await openApi.revokeToken(row.id)
  ElMessage.success('已吊销')
  await loadTokens()
}

async function removeToken(row) {
  if (!(await confirmBox(`删除后无法恢复,持有「${row.name}」的调用将立即失效。确定删除?`, '删除令牌'))) return
  await openApi.removeToken(row.id)
  ElMessage.success('已删除')
  await loadTokens()
}

// ---------- Webhook 订阅 ----------
const webhooks = ref([])
const webhookFilter = reactive({ project_id: null })
const webhookDialog = ref(false)
const editingWebhook = ref(null)
const webhookForm = reactive({ name: '', project_id: null, url: '', events: [], secret: '', enabled: true })
const testingId = ref(null)
const retryingId = ref(null)

async function loadWebhooks() {
  const params = {}
  if (webhookFilter.project_id) params.project_id = webhookFilter.project_id
  webhooks.value = await openApi.listWebhooks(params)
}

watch(() => webhookFilter.project_id, loadWebhooks)

function openWebhookCreate() {
  editingWebhook.value = null
  Object.assign(webhookForm, {
    name: '',
    project_id: webhookFilter.project_id || projects.value[0]?.id || null,
    url: '',
    events: [],
    secret: '',
    enabled: true,
  })
  webhookDialog.value = true
}

function openWebhookEdit(row) {
  editingWebhook.value = row
  Object.assign(webhookForm, {
    name: row.name,
    project_id: row.project_id,
    url: row.url,
    events: [...row.events],
    secret: '',
    enabled: row.enabled,
  })
  webhookDialog.value = true
}

async function submitWebhook() {
  if (!webhookForm.name.trim()) {
    ElMessage.warning('请填写订阅名称')
    return
  }
  if (!webhookForm.project_id) {
    ElMessage.warning('请选择项目')
    return
  }
  if (!webhookForm.url.trim()) {
    ElMessage.warning('请填写接收地址')
    return
  }
  if (!webhookForm.events.length) {
    ElMessage.warning('至少订阅一个事件')
    return
  }
  saving.value = true
  try {
    if (editingWebhook.value) {
      await openApi.updateWebhook(editingWebhook.value.id, {
        name: webhookForm.name.trim(),
        url: webhookForm.url.trim(),
        events: [...webhookForm.events],
        enabled: webhookForm.enabled,
      })
      ElMessage.success('已保存')
      webhookDialog.value = false
    } else {
      const payload = {
        name: webhookForm.name.trim(),
        project_id: webhookForm.project_id,
        url: webhookForm.url.trim(),
        events: [...webhookForm.events],
        enabled: webhookForm.enabled,
      }
      if (webhookForm.secret.trim()) payload.secret = webhookForm.secret.trim()
      const out = await openApi.createWebhook(payload)
      webhookDialog.value = false
      showSecret('Webhook 订阅已创建', out.secret, '这是签名密钥,接收方用它验证请求头 X-TC-Signature。密钥只显示这一次,请交给接收方保存。')
    }
    await Promise.all([loadWebhooks(), loadDeliveries()])
  } finally {
    saving.value = false
  }
}

async function testHook(row) {
  testingId.value = row.id
  try {
    const out = await openApi.testWebhook(row.id)
    if (out.status === 'success') {
      ElMessage.success(`连通正常:对方返回 HTTP ${out.response_code},耗时 ${out.duration_ms}ms`)
    } else {
      const body = out.response_body ? ` | 响应:${String(out.response_body).slice(0, 80)}` : ''
      ElMessage.error(`测试未通过:${out.error || `HTTP ${out.response_code}`}${body}`)
    }
    await Promise.all([loadWebhooks(), loadDeliveries()])
  } finally {
    testingId.value = null
  }
}

async function rotateSecret(row) {
  if (!(await confirmBox(`轮换后旧密钥立即失效,接收方需改用新密钥验签。确定轮换「${row.name}」的密钥?`, '轮换签名密钥'))) return
  const out = await openApi.rotateSecret(row.id)
  showSecret('新的签名密钥', out.secret, '新密钥只显示这一次,请立即更新接收方的验签配置。')
}

async function toggleHook(row) {
  try {
    await openApi.updateWebhook(row.id, { enabled: row.enabled })
    ElMessage.success(row.enabled ? '已启用' : '已停用')
  } catch {
    row.enabled = !row.enabled
  }
}

async function removeWebhook(row) {
  if (!(await confirmBox(`删除订阅「${row.name}」会同时清除其全部投递记录,且无法恢复。确定删除?`, '删除 Webhook 订阅'))) return
  await openApi.removeWebhook(row.id)
  ElMessage.success('已删除')
  await Promise.all([loadWebhooks(), loadDeliveries()])
}

// ---------- 投递记录 ----------
const deliveries = ref([])
const deliveryFilter = reactive({ webhook_id: null, status: '', event: '' })
const deliveryDrawer = ref(false)
const deliveryDetail = ref(null)

async function loadDeliveries() {
  const params = { limit: 200 }
  if (deliveryFilter.webhook_id) params.webhook_id = deliveryFilter.webhook_id
  if (deliveryFilter.status) params.status = deliveryFilter.status
  if (deliveryFilter.event) params.event = deliveryFilter.event
  deliveries.value = await openApi.listDeliveries(params)
}

watch(
  () => [deliveryFilter.webhook_id, deliveryFilter.status, deliveryFilter.event],
  () => loadDeliveries()
)

function pretty(text) {
  try {
    return JSON.stringify(JSON.parse(text), null, 2)
  } catch {
    return text || ''
  }
}

async function openDelivery(row) {
  deliveryDetail.value = await openApi.getDelivery(row.id)
  deliveryDrawer.value = true
}

async function retryDelivery(row) {
  retryingId.value = row.id
  try {
    const out = await openApi.retryDelivery(row.id)
    if (out.status === 'success') ElMessage.success(`重新投递成功:HTTP ${out.response_code}`)
    else ElMessage.error(`重新投递仍失败:${out.error || `HTTP ${out.response_code}`}`)
    await Promise.all([loadDeliveries(), loadWebhooks()])
    if (deliveryDrawer.value && deliveryDetail.value && deliveryDetail.value.id === row.id) {
      deliveryDetail.value = await openApi.getDelivery(row.id)
    }
  } finally {
    retryingId.value = null
  }
}

onMounted(async () => {
  try {
    const [cat, ps] = await Promise.all([openApi.catalog(), projectApi.list()])
    catalog.value = cat
    projects.value = ps
    await Promise.all([loadTokens(), loadWebhooks(), loadDeliveries()])
  } catch {
    /* 响应拦截器已提示 */
  }
})
</script>

<template>
  <div>
    <div class="page-header">
      <h2>开放平台</h2>
    </div>

    <el-alert
      type="info"
      :closable="false"
      show-icon
      style="margin-bottom: 12px"
      title="外部 CI 与脚本可用 API 令牌调用只读接口并回写执行结果;平台事件(缺陷创建/状态变更、用例执行失败、阶段推进、计划完成)按 Webhook 订阅推送到接收地址,请求带 HMAC 签名。令牌与签名密钥只在创建/轮换时明文显示一次,其余位置一律脱敏。"
    />

    <el-tabs v-model="tab">
      <!-- ============ API 令牌 ============ -->
      <el-tab-pane label="API 令牌" name="tokens">
        <div class="toolbar">
          <span class="muted">
            接口前缀 <code>/api/open/v1</code>;鉴权头 <code>Authorization: Bearer &lt;token&gt;</code> 或
            <code>X-API-Key: &lt;token&gt;</code>;权限 read=读取,write=回写执行结果
          </span>
          <el-button type="primary" @click="openTokenCreate">新建令牌</el-button>
        </div>
        <el-table :data="tokens" v-loading="loading" border stripe empty-text="暂无令牌,点击右上角新建">
          <el-table-column prop="name" label="名称" min-width="140" />
          <el-table-column prop="project_name" label="适用范围" width="140" />
          <el-table-column label="权限" width="120">
            <template #default="{ row }">
              <el-tag
                v-for="s in row.scopes"
                :key="s"
                size="small"
                :type="s === 'write' ? 'warning' : 'primary'"
                style="margin-right: 4px"
                :title="scopeLabel(s)"
              >{{ s }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="令牌前缀" width="150">
            <template #default="{ row }"><code>{{ row.token_prefix }}…</code></template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === '有效' ? 'success' : row.status === '已过期' ? 'warning' : 'info'">
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="最近使用" width="160">
            <template #default="{ row }">{{ fmtTime(row.last_used_at) }}</template>
          </el-table-column>
          <el-table-column label="过期时间" width="160">
            <template #default="{ row }">{{ row.expires_at ? fmtTime(row.expires_at) : '永不过期' }}</template>
          </el-table-column>
          <el-table-column label="创建人" width="100">
            <template #default="{ row }">{{ row.created_by_name || '-' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button link type="warning" :disabled="row.status !== '有效'" @click="revokeToken(row)">吊销</el-button>
              <el-button link type="danger" @click="removeToken(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- ============ Webhook 订阅 ============ -->
      <el-tab-pane label="Webhook 订阅" name="webhooks">
        <el-form :inline="true" style="margin-bottom: 8px">
          <el-form-item label="项目">
            <el-select v-model="webhookFilter.project_id" clearable placeholder="全部项目" style="width: 200px">
              <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="openWebhookCreate">新建订阅</el-button>
          </el-form-item>
          <el-form-item>
            <span class="muted">签名规则:<code>{{ catalog.signature_rule }}</code></span>
          </el-form-item>
        </el-form>
        <el-table :data="webhooks" border stripe empty-text="暂无 Webhook 订阅">
          <el-table-column prop="name" label="名称" min-width="120" />
          <el-table-column prop="project_name" label="项目" width="120" />
          <el-table-column label="订阅事件" min-width="190">
            <template #default="{ row }">
              <el-tag v-for="e in row.events" :key="e" size="small" style="margin: 2px 4px 2px 0">{{ eventLabel(e) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="url" label="接收地址" min-width="200" show-overflow-tooltip />
          <el-table-column label="启用" width="70">
            <template #default="{ row }">
              <el-switch v-model="row.enabled" @change="toggleHook(row)" />
            </template>
          </el-table-column>
          <el-table-column label="投递 成功/失败" width="120">
            <template #default="{ row }">{{ row.delivery_success }} / {{ row.delivery_failed }}</template>
          </el-table-column>
          <el-table-column label="最近投递" width="110">
            <template #default="{ row }">
              <el-tag v-if="row.last_status" size="small" :type="statusType(row.last_status)">
                {{ STATUS_LABEL[row.last_status] || row.last_status }}
              </el-tag>
              <span v-else class="muted">尚未投递</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="250" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" :loading="testingId === row.id" @click="testHook(row)">测试</el-button>
              <el-button link @click="openWebhookEdit(row)">编辑</el-button>
              <el-button link type="warning" @click="rotateSecret(row)">轮换密钥</el-button>
              <el-button link type="danger" @click="removeWebhook(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- ============ 投递记录 ============ -->
      <el-tab-pane label="投递记录" name="deliveries">
        <el-form :inline="true" style="margin-bottom: 8px">
          <el-form-item label="订阅">
            <el-select v-model="deliveryFilter.webhook_id" clearable placeholder="全部" style="width: 170px">
              <el-option v-for="w in webhooks" :key="w.id" :label="w.name" :value="w.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="事件">
            <el-select v-model="deliveryFilter.event" clearable placeholder="全部" style="width: 150px">
              <el-option v-for="e in eventOptions" :key="e.event" :label="e.label" :value="e.event" />
            </el-select>
          </el-form-item>
          <el-form-item label="状态">
            <el-select v-model="deliveryFilter.status" clearable placeholder="全部" style="width: 110px">
              <el-option label="成功" value="success" />
              <el-option label="失败" value="failed" />
              <el-option label="待投递" value="pending" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button @click="loadDeliveries">刷新</el-button>
          </el-form-item>
        </el-form>
        <el-table :data="deliveries" border stripe empty-text="暂无投递记录">
          <el-table-column label="时间" width="160">
            <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
          </el-table-column>
          <el-table-column label="事件" width="130">
            <template #default="{ row }">{{ eventLabel(row.event) }}</template>
          </el-table-column>
          <el-table-column prop="webhook_name" label="订阅" min-width="130" />
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)">{{ STATUS_LABEL[row.status] || row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="attempts" label="次数" width="60" />
          <el-table-column label="响应码" width="80">
            <template #default="{ row }">{{ row.response_code ?? '-' }}</template>
          </el-table-column>
          <el-table-column label="耗时" width="80">
            <template #default="{ row }">{{ row.duration_ms }} ms</template>
          </el-table-column>
          <el-table-column prop="error" label="错误" min-width="180" show-overflow-tooltip />
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openDelivery(row)">详情</el-button>
              <el-button link type="warning" :loading="retryingId === row.id" @click="retryDelivery(row)">重试</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <!-- 新建令牌 -->
    <el-dialog v-model="tokenDialog" title="新建 API 令牌" width="540px">
      <el-form label-width="96px">
        <el-form-item label="名称" required>
          <el-input v-model="tokenForm.name" maxlength="100" placeholder="如: Jenkins 流水线" />
        </el-form-item>
        <el-form-item label="适用范围">
          <el-select v-model="tokenForm.project_id" clearable placeholder="全部项目" style="width: 100%">
            <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="权限" required>
          <el-checkbox-group v-model="tokenForm.scopes">
            <el-checkbox v-for="s in catalog.scopes" :key="s.scope" :value="s.scope">
              {{ s.scope }} · {{ s.label }}
            </el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item label="有效期(天)">
          <el-input-number
            v-model="tokenForm.expires_in_days"
            :min="1"
            :max="3650"
            :value-on-clear="null"
            controls-position="right"
            style="width: 160px"
          />
          <span class="muted" style="margin-left: 8px">留空表示永不过期</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="tokenDialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitToken">创建</el-button>
      </template>
    </el-dialog>

    <!-- 新建/编辑 Webhook -->
    <el-dialog v-model="webhookDialog" :title="editingWebhook ? '编辑 Webhook 订阅' : '新建 Webhook 订阅'" width="560px">
      <el-form label-width="96px">
        <el-form-item label="名称" required>
          <el-input v-model="webhookForm.name" maxlength="100" placeholder="如: 钉钉告警群" />
        </el-form-item>
        <el-form-item label="项目" required>
          <el-select v-model="webhookForm.project_id" :disabled="!!editingWebhook" style="width: 100%">
            <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="接收地址" required>
          <el-input v-model="webhookForm.url" placeholder="https://example.com/hooks/testcase" />
        </el-form-item>
        <el-form-item label="订阅事件" required>
          <el-checkbox-group v-model="webhookForm.events">
            <el-checkbox v-for="e in catalog.events" :key="e.event" :value="e.event">
              {{ e.label }}({{ e.event }})
            </el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item v-if="!editingWebhook" label="签名密钥">
          <el-input v-model="webhookForm.secret" placeholder="留空自动生成(whsec_ 开头);自定义需 8-128 字符" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="webhookForm.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="webhookDialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitWebhook">{{ editingWebhook ? '保存' : '创建' }}</el-button>
      </template>
    </el-dialog>

    <!-- 明文只显示一次 -->
    <el-dialog v-model="secretDialog" :title="secretInfo.title" width="600px">
      <el-alert type="warning" :closable="false" show-icon :title="secretInfo.note" style="margin-bottom: 10px" />
      <el-input :model-value="secretInfo.secret" readonly>
        <template #append>
          <el-button @click="copySecret">复制</el-button>
        </template>
      </el-input>
      <template #footer>
        <el-button type="primary" @click="secretDialog = false">我已保存</el-button>
      </template>
    </el-dialog>

    <!-- 投递详情 -->
    <el-drawer v-model="deliveryDrawer" :title="deliveryDetail ? `投递详情 #${deliveryDetail.id}` : '投递详情'" size="55%">
      <template v-if="deliveryDetail">
        <el-descriptions :column="2" border size="small" style="margin-bottom: 12px">
          <el-descriptions-item label="事件">{{ eventLabel(deliveryDetail.event) }}({{ deliveryDetail.event }})</el-descriptions-item>
          <el-descriptions-item label="订阅">{{ deliveryDetail.webhook_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="statusType(deliveryDetail.status)">
              {{ STATUS_LABEL[deliveryDetail.status] || deliveryDetail.status }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="发送次数">{{ deliveryDetail.attempts }}</el-descriptions-item>
          <el-descriptions-item label="响应码">{{ deliveryDetail.response_code ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="耗时">{{ deliveryDetail.duration_ms }} ms</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmtTime(deliveryDetail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="成功时间">{{ fmtTime(deliveryDetail.delivered_at) }}</el-descriptions-item>
          <el-descriptions-item label="接收地址" :span="2">{{ deliveryDetail.url || '-' }}</el-descriptions-item>
          <el-descriptions-item v-if="deliveryDetail.error" label="错误" :span="2">{{ deliveryDetail.error }}</el-descriptions-item>
        </el-descriptions>
        <div class="section-title">请求体</div>
        <pre class="code">{{ pretty(deliveryDetail.payload) }}</pre>
        <template v-if="deliveryDetail.response_body">
          <div class="section-title">响应体</div>
          <pre class="code">{{ deliveryDetail.response_body }}</pre>
        </template>
        <div style="margin-top: 12px">
          <el-button :loading="retryingId === deliveryDetail.id" @click="retryDelivery(deliveryDetail)">重新投递</el-button>
        </div>
      </template>
    </el-drawer>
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
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.muted {
  color: #909399;
  font-size: 12px;
}
.section-title {
  font-weight: 600;
  font-size: 13px;
  margin: 10px 0 6px;
}
.code {
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  border-radius: 4px;
  padding: 8px;
  font-size: 12px;
  max-height: 300px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
  margin: 0;
}
</style>
