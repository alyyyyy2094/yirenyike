<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Pencil, X } from 'lucide-vue-next'
import { fetchCurrentUser, updateProfile, type UpdateProfileData } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import { accountSnapshot, accountStorageKey, isCurrentAccount } from '@/utils/accountSession'

const auth = useAuthStore()
const dialog = ref<HTMLDialogElement | null>(null)
const saving = ref(false)
const error = ref('')
const name = computed(() => auth.user?.name || '学习者')
const form = reactive({ stu_name: '', stu_email: '', stu_gender: '', stu_pwd: '', motto: '' })
const mottoKey = accountStorageKey('chuma_user_motto')

function fillForm() {
  form.stu_name = auth.user?.name ?? ''
  form.stu_email = auth.user?.email ?? ''
  form.stu_gender = auth.user?.gender ?? ''
  form.stu_pwd = ''
  form.motto = mottoKey ? localStorage.getItem(mottoKey) ?? '' : ''
}

async function openEditor() {
  error.value = ''
  if (!auth.user) {
    const account = accountSnapshot()
    try {
      const profile = await fetchCurrentUser()
      if (!isCurrentAccount(account)) return
      auth.setUser({ ...profile, role: 'student' })
    } catch {
      ElMessage.error('个人资料读取失败，请重试')
      return
    }
  }
  fillForm()
  dialog.value?.showModal()
}

function closeEditor() {
  if (!saving.value) dialog.value?.close()
}

async function save() {
  const account = accountSnapshot()
  if (!isCurrentAccount(account) || saving.value) return
  saving.value = true
  error.value = ''
  const data: UpdateProfileData = {
    stu_name: form.stu_name.trim() || undefined,
    stu_email: form.stu_email.trim() || undefined,
    stu_gender: form.stu_gender || undefined,
    stu_pwd: form.stu_pwd || undefined,
  }
  try {
    const profile = await updateProfile(data)
    if (!isCurrentAccount(account)) return
    if (mottoKey) localStorage.setItem(mottoKey, form.motto)
    if (auth.user) {
      auth.setUser({
        ...auth.user,
        name: profile.stu_name || data.stu_name || auth.user.name,
        email: profile.stu_email ?? data.stu_email ?? auth.user.email,
        gender: profile.stu_gender ?? data.stu_gender ?? auth.user.gender,
      })
    }
    dialog.value?.close()
    ElMessage.success('个人信息已保存')
  } catch (exception) {
    if (!isCurrentAccount(account)) return
    const detail = (exception as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
    error.value = typeof detail === 'string' ? detail : '保存失败，请检查后重试。'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <button class="profile-trigger" type="button" aria-label="编辑个人信息" @click="openEditor">
    <span class="avatar" aria-hidden="true">{{ name.trim().charAt(0).toUpperCase() }}</span>
    <span class="account-name">{{ name }}</span><Pencil :size="13" />
  </button>
  <Teleport to="body">
    <dialog ref="dialog" class="profile-dialog" aria-label="编辑个人信息" @click.self="closeEditor" @cancel="saving && $event.preventDefault()">
      <form @submit.prevent="save">
        <header>
          <div><h2>编辑个人信息</h2><p v-if="auth.user?.stu_level">学习评级 {{ auth.user.stu_level }}</p></div>
          <button type="button" class="close" aria-label="关闭个人信息" :disabled="saving" @click="closeEditor"><X :size="20" /></button>
        </header>
        <label>姓名<input v-model="form.stu_name" type="text" autocomplete="name" required /></label>
        <label>邮箱<input v-model="form.stu_email" type="email" autocomplete="email" /></label>
        <label>性别<select v-model="form.stu_gender">
          <option value="">请选择</option><option>男</option><option>女</option><option>保密</option>
        </select></label>
        <label>新密码<input v-model="form.stu_pwd" type="password" autocomplete="new-password" placeholder="留空则保持原密码" /></label>
        <label>座右铭<textarea v-model="form.motto" rows="2" maxlength="100" /></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <footer>
          <button type="button" class="aly-btn-ghost" :disabled="saving" @click="closeEditor">取消</button>
          <button type="submit" class="aly-btn" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>

<style scoped lang="scss">
.profile-trigger { min-width: 0; flex: 1; display: flex; align-items: center; gap: 7px; color: var(--text-primary); padding: 4px; border-radius: var(--radius-sm); }
.profile-trigger:hover { background: var(--accent-soft); }
.profile-trigger svg { flex-shrink: 0; color: var(--text-tertiary); }
.avatar { flex: 0 0 34px; height: 34px; display: grid; place-items: center; border-radius: 50%; font-weight: 720; background: var(--accent-soft); color: var(--color-primary); }
.account-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; font-weight: 660; }
.profile-dialog { position: fixed; inset: 0; margin: auto; width: min(448px, calc(100% - 24px)); max-height: calc(100dvh - 24px); overflow: auto; border: 1px solid var(--bg-divider); border-radius: var(--radius-lg); background: var(--bg-secondary); color: var(--text-primary); font-family: var(--font-sans); }
.profile-dialog::backdrop { background: var(--page-scrim); }
form { padding: clamp(17px, 4vw, 25px); display: grid; gap: 12px; }
header,footer { display: flex; align-items: start; justify-content: space-between; gap: 12px; }
h2 { font-size: 21px; font-weight: 730; }
header p { color: var(--text-tertiary); font-size: 13px; }
.close { padding: 5px; }
label { display: grid; gap: 5px; font-size: 14px; }
label :is(input,select,textarea) { width: 100%; min-height: 40px; padding: 7px 10px; border: 1px solid var(--border-strong); border-radius: var(--radius-sm); background: var(--bg-primary); color: var(--text-primary); }
.error { color: var(--red); font-size: 13px; }
footer { justify-content: end; }
</style>
