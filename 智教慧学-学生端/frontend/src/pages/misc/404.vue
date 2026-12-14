<template>
  <main class="not-found-page aly-font">
    <section class="not-found-card aly-panel">
      <img :src="brandMark" width="45" height="45" alt="一人一课" />
      <h1>页面未找到</h1>
      <RouterLink :to="STUDENT_HOME" class="aly-btn">返回学习首页</RouterLink>
    </section>
  </main>
</template>

<script setup lang="ts">
import { STUDENT_HOME } from '@/router/paths'
import brandMark from '@/assets/brand-mark.svg'
</script>

<style scoped>
.not-found-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 16px;
  background: var(--bg-primary);
}

.not-found-card {
  display: grid;
  justify-items: start;
  gap: 17px;
  width: min(100%, 420px);
  padding: 33px;
}

h1 {
  color: var(--text-primary);
  font-size: var(--heading-size);
  font-weight: 750;
}
.not-found-card { animation: settle 320ms var(--out); }
.not-found-card .aly-btn { animation: rise 240ms var(--out) 100ms backwards; }
</style>
