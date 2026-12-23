<script setup>
import { ref, reactive, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAuthStore } from '../stores/auth'
import { systemApi, notificationApi } from '../api'
import SideMenu from './SideMenu.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const unreadCount = ref(0)
let pollTimer = null

// ---- 窄屏(≤768px)用抽屉承载侧边菜单 ----
const isMobile = ref(false)
const mobileNavOpen = ref(false)
let mediaQuery = null
function onMediaChange(e) {
  isMobile.value = e.matches
}
watch(() => route.fullPath, () => {
  mobileNavOpen.value = false
})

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
  mediaQuery = window.matchMedia('(max-width: 768px)')
  isMobile.value = mediaQuery.matches
  mediaQuery.addEventListener('change', onMediaChange)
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
  if (mediaQuery) mediaQuery.removeEventListener('change', onMediaChange)
  ;['mousemove', 'keydown', 'click', 'scroll'].forEach((evt) => {
    window.removeEventListener(evt, resetIdle)
  })
})
</script>

<template>
  <el-container class="layout">
    <el-aside v-if="!isMobile" width="220px" class="aside">
      <div class="logo">测管平台</div>
      <SideMenu />
    </el-aside>
    <el-container class="body-col">
      <el-header class="header">
        <div class="header-left">
          <el-button v-if="isMobile" class="nav-toggle" text @click="mobileNavOpen = true">
            <el-icon :size="20"><Expand /></el-icon>
          </el-button>
          <div class="title">{{ $route.meta.title || '' }}</div>
        </div>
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
    <el-drawer
      v-model="mobileNavOpen"
      direction="ltr"
      size="240px"
      :with-header="false"
      class="mobile-nav-drawer"
    >
      <div class="logo">测管平台</div>
      <SideMenu @select="mobileNavOpen = false" />
    </el-drawer>
  </el-container>
</template>

<style scoped>
.layout {
  height: 100vh;
  height: 100dvh;
}
.body-col {
  min-width: 0;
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
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.nav-toggle {
  padding: 6px 8px;
  margin-left: -6px;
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
@media (max-width: 768px) {
  .header {
    padding: 0 10px;
  }
  .header .title {
    font-size: 16px;
  }
  .header .name {
    max-width: 76px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .user-dropdown {
    padding: 4px 2px;
  }
  .notification-badge {
    margin-right: 2px;
  }
  .main {
    padding: 10px;
  }
}
</style>
