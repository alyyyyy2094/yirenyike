import { defineStore } from 'pinia'
import { ref } from 'vue'
import { useKnowledgeStore } from './knowledge'
import { useLearningStore } from './learning'
import { changeAccountSession } from '@/utils/accountSession'

export interface UserInfo {
  id: number
  name: string
  email: string | null
  gender: string | null
  stu_level: string | null
  role: 'student'
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(localStorage.getItem('token'))
  const user = ref<UserInfo | null>(null)
  const sessionVersion = ref(0)

  function setToken(newToken: string) {
    if (token.value !== newToken) {
      sessionVersion.value += 1
      user.value = null
      useKnowledgeStore().clearAccountState()
      useLearningStore().clearAccountState()
      changeAccountSession(newToken)
    }
    token.value = newToken
    localStorage.setItem('token', newToken)
  }

  function setUser(userInfo: UserInfo) {
    user.value = userInfo
  }

  function logout() {
    sessionVersion.value += 1
    useKnowledgeStore().clearAccountState()
    useLearningStore().clearAccountState()
    changeAccountSession(null)
    token.value = null
    user.value = null
    localStorage.removeItem('token')
    localStorage.removeItem('userRole')
  }

  return { token, user, sessionVersion, setToken, setUser, logout }
})
