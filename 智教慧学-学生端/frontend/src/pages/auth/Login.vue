<template>
  <div class="login-wrapper">
    <!-- Letter Glitch Background -->
    <LetterGlitch class="background-glitch" />

    <!-- Login Form -->
    <div class="form-container">
      <form class="form" @submit.prevent="handleLogin">
        <h2 class="title">智教慧学 · 学生端</h2>

        <span class="input-span">
          <label for="email" class="label">邮箱</label>
          <input
            type="email"
            name="email"
            id="email"
            v-model="email"
            required
          />
        </span>
        <span class="input-span">
          <label for="password" class="label">密码</label>
          <input
            type="password"
            name="password"
            id="password"
            v-model="password"
            required
          />
        </span>
        <input class="submit" type="submit" value="登 录" :disabled="loading" />
        <span class="span">还没有账号？<router-link to="/register">注册</router-link></span>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { ElMessage } from 'element-plus'
import LetterGlitch from '@/components/LetterGlitch.vue'
import request from '@/utils/request'

const router = useRouter()
const authStore = useAuthStore()

const email = ref('')
const password = ref('')
const loading = ref(false)

const handleLogin = async () => {
  if (!email.value || !password.value) {
    ElMessage.warning('请填写邮箱和密码')
    return
  }

  loading.value = true
  try {
    const res: any = await request.post('/auth/login', {
      email: email.value,
      password: password.value,
      user_type: 'student',
    })

    console.log('Login response:', res)

    // 保存 token 和用户完整信息（包括从后端返回的姓名和邮箱）
    authStore.setToken(res.access_token)
    authStore.setUser({
      id: res.user_id,
      name: res.user_name || email.value.split('@')[0],
      email: res.user_email || email.value,
      gender: null,
      stu_level: res.stu_level ?? null,
      role: 'student',
    })

    ElMessage.success('登录成功')
    await router.push('/student/home')
  } catch (err: any) {
    const msg = err?.response?.data?.detail || '邮箱或密码错误'
    ElMessage.error(msg)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
/* 样式与注册页共享，见 auth-form.css（@import 相对于本文件解析） */
@import './auth-form.css';
</style>
