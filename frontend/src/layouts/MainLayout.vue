<script setup>
import { ref, reactive, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAuthStore } from '../stores/auth'
import { systemApi, notificationApi } from '../api'

const router = useRouter()
const auth = useAuthStore()
const unreadCount = ref(0)
let pollTimer = null

async function loadUnreadCount() {
  try {
    const res = await notificationApi.unreadCount()
    unreadCount.value = res.count || 0
  } catch (e) { /* ignore */ }
}

// ---- 无操作自动登出 ----
let idleTimer = null
const timeoutMinutes = ref(30)

function resetIdle() {
  if (idleTimer) clearTimeout(idleTimer)
  idleTimer = setTimeout(doIdleLogout, timeoutMinutes.value * 60 * 1000)
}

function doIdleLogout() {
  auth.logout()
  ElMessage.warning('长时间未操作,已自动退出登录')
  router.push({ name: 'login' })
}

function logout() {
  auth.logout()
  router.push({ name: 'login' })
}

function handleUserMenu(command) {
  if (command === 'password') {
    router.push({ name: 'profile' })
  } else if (command === 'logout') {
    logout()
  }
}

// ---- 登录后密码状态提醒 ----
function checkPasswordExpiring() {
  const data = JSON.parse(localStorage.getItem('login_info') || '{}')
  // 管理员重置过密码:后端已拦截所有业务接口,这里必须强制改密
  if (data.must_change_password) {
    ElMessageBox.alert(
      '您的密码已被管理员重置,请立即修改密码后再继续使用系统。',
      '必须修改密码',
      {
        confirmButtonText: '立即修改',
        type: 'error',
        showClose: false,
        closeOnClickModal: false,
        closeOnPressEscape: false,
      }
    ).then(() => router.push({ name: 'profile' }))
    return
  }
  if (data.password_expired) {
    ElMessageBox.alert('您的密码已过期,请修改密码后继续使用', '密码已过期', {
      confirmButtonText: '去修改',
      type: 'error',
      showClose: false,
    }).then(() => router.push({ name: 'profile' }))
  } else if (data.password_expiring) {
    ElMessageBox.alert(
      `您的密码将在 ${data.password_days_left} 天后到期,请尽快修改密码`,
      '密码即将到期',
      { confirmButtonText: '知道了', type: 'warning' }
    )
  }
}

onMounted(async () => {
  try {
    const cfg = await systemApi.getConfig()
    timeoutMinutes.value = cfg.session_timeout_minutes
  } catch (e) {
    // 获取配置失败用默认值
  }
  resetIdle()
  ;['mousemove', 'keydown', 'click', 'scroll'].forEach((evt) => {
    window.addEventListener(evt, resetIdle, { passive: true })
  })
  checkPasswordExpiring()
  loadUnreadCount()
  pollTimer = setInterval(loadUnreadCount, 60000)
})

onBeforeUnmount(() => {
  if (idleTimer) clearTimeout(idleTimer)
  if (pollTimer) clearInterval(pollTimer)
  ;['mousemove', 'keydown', 'click', 'scroll'].forEach((evt) => {
    window.removeEventListener(evt, resetIdle)
  })
})
</script>

<template>
  <el-container class="layout">
    <el-aside width="220px" class="aside">
      <div class="logo">测管平台</div>
      <el-menu
        :default-active="$route.path"
        router
        background-color="#001529"
        text-color="#c9d1d9"
        active-text-color="#ffffff"
      >
        <el-menu-item index="/dashboard">
          <el-icon><DataAnalysis /></el-icon>
          <span>驾驶舱</span>
        </el-menu-item>
        <el-menu-item index="/todo">
          <el-icon><Bell /></el-icon>
          <span>我的待办</span>
        </el-menu-item>
        <el-sub-menu index="func-test">
          <template #title>
            <el-icon><FolderOpened /></el-icon>
            <span>功能测试管理</span>
          </template>
          <el-menu-item index="/projects">
            <el-icon><Folder /></el-icon>
            <span>测试项目</span>
          </el-menu-item>
          <el-menu-item index="/project-templates">
            <el-icon><Files /></el-icon>
            <span>项目模板</span>
          </el-menu-item>
          <el-menu-item index="/settings/dict">
            <el-icon><Notebook /></el-icon>
            <span>数据字典</span>
          </el-menu-item>
          <el-menu-item index="/plans">
            <el-icon><Tickets /></el-icon>
            <span>项目批次</span>
          </el-menu-item>
          <el-menu-item index="/environments">
            <el-icon><Monitor /></el-icon>
            <span>测试环境</span>
          </el-menu-item>
          <el-menu-item index="/gates">
            <el-icon><Lock /></el-icon>
            <span>阶段门禁</span>
          </el-menu-item>
          <el-menu-item index="/calendar">
            <el-icon><Calendar /></el-icon>
            <span>测试日历</span>
          </el-menu-item>
          <el-menu-item index="/requirements">
            <el-icon><List /></el-icon>
            <span>需求管理</span>
          </el-menu-item>
          <el-menu-item index="/testcases">
            <el-icon><Document /></el-icon>
            <span>测试需求</span>
          </el-menu-item>
          <el-menu-item index="/lineage">
            <el-icon><Share /></el-icon>
            <span>数据血缘</span>
          </el-menu-item>
        </el-sub-menu>
        <el-menu-item index="/defects">
          <el-icon><WarningFilled /></el-icon>
          <span>缺陷管理</span>
        </el-menu-item>
        <el-menu-item index="/reports">
          <el-icon><DocumentChecked /></el-icon>
          <span>测试报告</span>
        </el-menu-item>
        <el-menu-item index="/automation">
          <el-icon><Connection /></el-icon>
          <span>自动化集成</span>
        </el-menu-item>
        <el-menu-item index="/apitests">
          <el-icon><Promotion /></el-icon>
          <span>接口测试</span>
        </el-menu-item>
        <el-menu-item v-if="auth.role === 'admin'" index="/integrations">
          <el-icon><Link /></el-icon>
          <span>外部工具集成</span>
        </el-menu-item>
        <el-sub-menu v-if="auth.role === 'admin'" index="outsourcing">
          <template #title>
            <el-icon><UserFilled /></el-icon>
            <span>外包管理</span>
          </template>
          <el-menu-item index="/users">
            <el-icon><User /></el-icon>
            <span>外包人员管理</span>
          </el-menu-item>
          <el-menu-item index="/teams">
            <el-icon><UserFilled /></el-icon>
            <span>团队管理</span>
          </el-menu-item>
        </el-sub-menu>
        <el-sub-menu v-if="auth.role === 'admin'" index="settings">
          <template #title>
            <el-icon><Setting /></el-icon>
            <span>后台管理</span>
          </template>
          <el-menu-item index="/logs">
            <el-icon><List /></el-icon>
            <span>操作日志</span>
          </el-menu-item>
          <el-menu-item index="/settings/security">
            <el-icon><Lock /></el-icon>
            <span>安全登录</span>
          </el-menu-item>
          <el-menu-item index="/settings/stage">
            <el-icon><Calendar /></el-icon>
            <span>阶段时间配置</span>
          </el-menu-item>
          <el-menu-item index="/open-platform">
            <el-icon><Connection /></el-icon>
            <span>开放平台</span>
          </el-menu-item>
        </el-sub-menu>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header class="header">
        <div class="title">{{ $route.meta.title || '' }}</div>
        <div class="user">
          <el-badge :value="unreadCount" :hidden="unreadCount === 0" class="notification-badge">
            <el-button text @click="router.push('/notifications')">
              <el-icon><Bell /></el-icon>
            </el-button>
          </el-badge>
          <el-dropdown @command="handleUserMenu">
            <span class="user-dropdown">
              <span class="name">{{ auth.displayName }}</span>
              <el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="password">个人账户设置</el-dropdown-item>
                <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.layout {
  height: 100vh;
}
.aside {
  background: #001529;
}
.logo {
  height: 60px;
  color: #fff;
  font-size: 20px;
  font-weight: bold;
  display: flex;
  align-items: center;
  justify-content: center;
  letter-spacing: 2px;
}
.header {
  background: #fff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #eee;
}
.header .title {
  font-size: 18px;
  font-weight: 600;
}
.header .user {
  display: flex;
  align-items: center;
  gap: 10px;
}
.user-dropdown {
  display: inline-flex;
  align-items: center;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 4px;
  transition: background-color 0.2s;
}
.user-dropdown:hover {
  background-color: #f5f7fa;
}
.header .name {
  font-size: 14px;
  color: #606266;
}
.notification-badge {
  margin-right: 8px;
}
.notification-badge .el-badge__content {
  z-index: 10;
}
.main {
  background: #f0f2f5;
}
</style>
