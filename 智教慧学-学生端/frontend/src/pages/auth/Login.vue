<template>
  <main class="login-wrapper">
    <div class="form-container">
      <header class="login-heading">
        <span class="brand">一人一课</span>
        <h1>登录</h1>
      </header>
      <form class="form" :aria-busy="loading" @submit.prevent="handleLogin">
        <span class="input-span">
          <label for="email" class="label">邮箱</label>
          <input
            type="email"
            name="email"
            id="email"
            v-model="email"
            autocomplete="username"
            inputmode="email"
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
            autocomplete="current-password"
            required
          />
        </span>
        <p v-if="loginError" class="login-error" role="alert">{{ loginError }}</p>
        <button class="submit" type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
        <span class="span">还没有账号？<router-link :to="{ path: '/register', query: { redirect: route.query.redirect } }">注册</router-link></span>
      </form>
    </div>
  </main>
</template>

<script setup lang="ts">
import { onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { ElMessage } from 'element-plus'
import request from '@/utils/request'
import { safeReturnPath } from '@/utils/authRedirect'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

const email = ref('')
const password = ref('')
const loading = ref(false)
const loginError = ref('')
let disposed = false
onScopeDispose(() => { disposed = true })
watch([email, password], () => { loginError.value = '' })

const handleLogin = async () => {
  if (loading.value) return
  if (!email.value || !password.value) {
    ElMessage.warning('请填写邮箱和密码')
    return
  }

  loading.value = true
  loginError.value = ''
  const previousToken = authStore.token
  const destination = safeReturnPath(route.query.redirect)
  try {
    const res: any = await request.post('/auth/login', {
      email: email.value.trim(),
      password: password.value,
      user_type: 'student',
    })

    if (disposed || authStore.token !== previousToken) return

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
    await router.replace(destination)
  } catch (err: any) {
    if (disposed || authStore.token !== previousToken) return
    const status = err?.response?.status
    const detail = err?.response?.data?.detail
    loginError.value = !err?.response ? '无法连接登录服务，请检查网络后重试。'
      : status >= 500 ? '登录服务暂时不可用，请稍后重试。'
      : typeof detail === 'string' ? detail : '邮箱或密码错误，请检查后重试。'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
@import './auth-form.css';
</style>
