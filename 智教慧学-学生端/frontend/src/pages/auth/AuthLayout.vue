<script setup lang="ts">
import brandMark from '@/assets/brand-mark.svg'
import studyByWindow from '@/assets/study-by-window.webp'

defineProps<{ title: string }>()
</script>

<template>
  <main class="auth-page">
    <div class="auth-panel">
      <div class="auth-visual">
        <img :src="studyByWindow" alt="" class="study-photo" width="1254" height="1254" />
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
  background: #f7f3ef;
  color: #302633;
  font-family: var(--font-sans);
}

.auth-panel {
  width: min(100%, 1040px);
  min-height: 600px;
  display: grid;
  grid-template-columns: 1.12fr 1fr;
  overflow: hidden;
  border: 1px solid #e9dfd9;
  border-radius: 22px;
  background: #fffdfd;
  box-shadow: 0 20px 60px -30px #4c312a45;
}

.auth-visual {
  position: relative;
  overflow: hidden;
  background: #675148;
}

.study-photo {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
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
  .auth-visual { height: clamp(132px, 40vw, 184px); }
  .study-photo { object-position: center 46%; }
  .auth-content { padding: 27px 24px; }
  .auth-heading { margin-bottom: 20px; }
  .auth-brand img { width: 32px; height: 32px; }
  h1 { margin-top: 14px; }
}
</style>
