<template>
  <div class="login-wrapper">
    <!-- Letter Glitch Background（与登录页同款） -->
    <LetterGlitch class="background-glitch" />

    <div class="form-container">
      <form class="form" @submit.prevent="handleRegister">
        <h2 class="title">注册学生账号</h2>

        <span class="input-span">
          <label for="stu_name" class="label">姓名</label>
          <input type="text" name="stu_name" id="stu_name" v-model="stuName" required />
        </span>
        <span class="input-span">
          <label for="email" class="label">邮箱（登录用）</label>
          <input type="email" name="email" id="email" v-model="email" required />
        </span>
        <span class="input-span">
          <label for="password" class="label">密码</label>
          <input type="password" name="password" id="password" v-model="password" required minlength="6" />
        </span>
        <span class="input-span">
          <label for="gender" class="label">性别（可选）</label>
          <select name="gender" id="gender" v-model="gender" class="select-input">
            <option value="">不填写</option>
            <option value="男">男</option>
            <option value="女">女</option>
            <option value="保密">保密</option>
          </select>
        </span>
        <input class="submit" type="submit" value="注 册" :disabled="loading" />
        <span class="span">已有账号？<router-link to="/login">去登录</router-link></span>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import LetterGlitch from '@/components/LetterGlitch.vue'
import request from '@/utils/request'

const router = useRouter()

const stuName = ref('')
const email = ref('')
const password = ref('')
const gender = ref('')
const loading = ref(false)

const handleRegister = async () => {
  if (!stuName.value.trim() || !email.value.trim() || !password.value) {
    ElMessage.warning('请填写姓名、邮箱和密码')
    return
  }
  if (password.value.length < 6) {
    ElMessage.warning('密码至少 6 位')
    return
  }

  loading.value = true
  try {
    await request.post('/auth/register/student', {
      stu_name: stuName.value.trim(),
      stu_email: email.value.trim(),
      stu_pwd: password.value,
      stu_gender: gender.value || null,
    })
    ElMessage.success('注册成功，请登录')
    await router.push('/login')
  } catch (err: any) {
    const detail = err?.response?.data?.detail
    let msg = '注册失败，请重试'
    if (typeof detail === 'string') msg = detail
    else if (Array.isArray(detail) && detail.length > 0) msg = detail.map((d: any) => d.msg || JSON.stringify(d)).join('；')
    ElMessage.error(msg)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
/* 与登录页共享样式（@import 相对于本文件解析） */
@import './auth-form.css';
</style>
