<script setup lang="ts">
import brandMark from '@/assets/brand-mark.svg'
import dataStructures from '@/assets/data-structures.svg'

defineProps<{ title: string }>()
</script>

<template>
  <main class="auth-page">
    <div class="auth-panel">
      <div class="auth-illustration">
        <img :src="dataStructures" alt="" class="structure-art" />
        <div class="illustration-copy">
          <p class="course-title">数据结构</p>
          <p class="course-tools">知识图谱 · 题目练习 · 学习路线</p>
        </div>
      </div>
      <section class="auth-content" aria-labelledby="auth-title">
        <div class="auth-content-inner">
          <header class="auth-heading">
            <div class="auth-brand"><img :src="brandMark" alt="" width="40" height="40" />一人一课</div>
            <h1 id="auth-title">{{ title }}</h1>
          </header>
          <slot />
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.auth-page {
  min-height: 100vh;
  min-height: 100svh;
  display: grid;
  place-items: center;
  padding: 32px 24px;
  background: radial-gradient(ellipse at 12% 2%, #f2e3f1, transparent 58%), #faf5f7;
  color: #302633;
  font-family: var(--font-sans);
}

.auth-panel {
  width: min(100%, 1040px);
  min-height: 600px;
  display: grid;
  grid-template-columns: 1.12fr 1fr;
  overflow: hidden;
  border: 1px solid #eddee8;
  border-radius: 26px;
  background: #fffdfd;
  box-shadow: 0 20px 60px -28px #6334514d;
}

.auth-illustration {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  background: linear-gradient(145deg, #2a1d31, #38213a 70%, #241a2d);
  color: #fff1f8;
}

.structure-art {
  position: absolute;
  inset: auto 0 0;
  width: 100%;
  height: 90%;
  object-fit: cover;
  object-position: center bottom;
  pointer-events: none;
}

.illustration-copy {
  position: relative;
  padding: 52px 44px;
}

.course-title {
  margin: 0;
  font-size: clamp(36px, 4.5vw, 60px);
  font-weight: 700;
  line-height: 1.14;
  letter-spacing: .025em;
}

.course-tools {
  margin: 15px 0 0;
  color: #e7c5e1;
  font-size: 14px;
  line-height: 1.5;
}

.auth-content {
  display: grid;
  place-items: center;
  min-width: 0;
  padding: 40px clamp(28px, 4.5vw, 64px);
  color-scheme: light;
}

.auth-content-inner { width: min(100%, 360px); }
.auth-heading { margin-bottom: 24px; }

.auth-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #71345a;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: .04em;
}

h1 {
  margin: 20px 0 0;
  font-size: clamp(25px, 3vw, 34px);
  line-height: 1.25;
  font-weight: 700;
}

@media (max-width: 740px) {
  .auth-page { padding: 16px; }
  .auth-panel { min-height: 0; max-width: 480px; grid-template-columns: minmax(0, 1fr); border-radius: 20px; }
  .auth-illustration { display: flex; align-items: center; min-height: 132px; }
  .illustration-copy { padding: 22px 20px; }
  .course-title { font-size: 30px; }
  .course-tools { margin-top: 8px; font-size: 12px; }
  .structure-art {
    inset: 50% auto auto 44%;
    width: 74%;
    height: auto;
    transform: translateY(-54%);
    mask-image: linear-gradient(to right, transparent, #000 52%);
  }
  .auth-content { padding: 27px 24px; }
  .auth-heading { margin-bottom: 20px; }
  .auth-brand img { width: 32px; height: 32px; }
  h1 { margin-top: 14px; }
}
</style>
