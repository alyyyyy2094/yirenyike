import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'

import App from './App.vue'
import router from './router'
// aly 风格主题（需在挂载前应用，避免主题闪烁）
import './theme'
import '@fontsource/quicksand/400.css'
import '@fontsource/quicksand/500.css'
import '@fontsource/quicksand/600.css'
import '@fontsource/quicksand/700.css'
import '@fontsource/inconsolata/400.css'
import '@fontsource/inconsolata/600.css'
import './styles/aly.scss'
import './assets/index.css'
import 'element-plus/dist/index.css'
// EP 暗色变量：配合 html.dark（theme.ts 切换），残余 EP 组件融入深色主题
import 'element-plus/theme-chalk/dark/css-vars.css'
import 'highlight.js/styles/vs2015.css'
import 'katex/dist/katex.min.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.use(ElementPlus)
app.mount('#app')

// localStorage跨标签页共享；其他标签页切号时销毁整个旧页面及其异步工作。
window.addEventListener('storage', event => {
  if (event.key === 'token' || event.key === null) window.location.replace(localStorage.getItem('token') ? '/student/home' : '/login')
})
