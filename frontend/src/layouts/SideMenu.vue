<script setup>
import { useAuthStore } from '../stores/auth'

defineEmits(['select'])

const auth = useAuthStore()
</script>

<template>
  <el-menu
    :default-active="$route.path"
    router
    background-color="#001529"
    text-color="#c9d1d9"
    active-text-color="#ffffff"
    @select="$emit('select')"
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
</template>
