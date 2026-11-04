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
        <span class="span">还没有账号？<router-link to="/register">注册</router-link></span>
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
/* 登录页独立样式，避免影响仍使用共享样式的注册页。 */
.login-wrapper {
  min-height: 100vh;
  min-height: 100svh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  box-sizing: border-box;
  background: #fcf8fa;
  color: #342d31;
  font-family: 'PingFang SC', 'Microsoft YaHei', system-ui, sans-serif;
}
.form-container {
  width: 100%;
  max-width: 400px;
  padding: 36px;
  box-sizing: border-box;
  background: #fff;
  border: 1px solid #eee5e9;
  border-radius: 10px;
}
.login-heading { margin-bottom: 30px; }
.brand { color: #a54368; font-size: 15px; font-weight: 600; letter-spacing: .06em; }
h1 { margin: 14px 0 0; color: #342d31; font-size: 26px; line-height: 1.4; font-weight: 600; }
.form { display: flex; flex-direction: column; gap: 22px; }
.input-span { display: flex; flex-direction: column; gap: 9px; }
.label { color: #52474d; font-size: 13px; font-weight: 500; }
.form input {
  width: 100%;
  min-height: 44px;
  padding: 11px 12px;
  box-sizing: border-box;
  border: 1px solid #dfd7dc;
  border-radius: 6px;
  background: #fff;
  color: #342d31;
  font: inherit;
  font-size: 15px;
  line-height: 1.4;
}
.form input:focus-visible { outline: 2px solid #cc4a7c; outline-offset: 2px; }
.submit {
  min-height: 44px;
  margin-top: 2px;
  padding: 11px 16px;
  border: 1px solid #c74477;
  border-radius: 6px;
  background: #c74477;
  color: #fff;
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}
.submit:hover:not(:disabled) { background: #ad3564; border-color: #ad3564; }
.submit:focus-visible, .span a:focus-visible { outline: 2px solid #a33460; outline-offset: 3px; }
.submit:disabled { opacity: .6; cursor: wait; }
.login-error { margin: 0; color: #a32949; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.span { margin-top: 2px; text-align: center; color: #766770; font-size: 13px; line-height: 1.7; }
.span a { margin-left: 6px; color: #a33460; text-underline-offset: 3px; }
.span a:hover { text-decoration: underline; }
@media (max-width: 480px) {
  .login-wrapper { padding: 24px 16px; }
  .form-container { padding: 28px 24px; }
}
</style>
