<script setup lang="ts">
import brandMark from '@/assets/brand-mark.svg'
import readingOil from '@/assets/reading-oil-1200.webp'
import readingOilSmall from '@/assets/reading-oil-640.webp'

defineProps<{ title: string }>()
</script>

<template>
  <main class="auth-page">
    <div class="auth-panel">
      <div class="auth-visual">
        <img :src="readingOil" :srcset="`${readingOilSmall} 640w, ${readingOil} 1200w`"
          sizes="(max-width: 740px) 100vw, 50vw" alt="" class="study-art" width="1200" height="1200" />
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
  background: #fbf9fa;
  color: #2d2234;
  font-family: var(--font-sans);
}

.auth-panel {
  width: min(100%, 1040px);
  min-height: 600px;
  display: grid;
  grid-template-columns: 1.25fr 1fr;
  overflow: hidden;
  border: 1px solid #e5dce6;
  border-radius: var(--radius-lg);
  background: #fff;
  box-shadow: var(--content-shadow);
}

.auth-visual {
  position: relative;
  overflow: hidden;
  background: #e4878b;
}

.study-art {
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
  color: #973760;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: .04em;
}

h1 {
  margin: 20px 0 0;
  font-size: var(--heading-size);
  line-height: 1.25;
  font-weight: 700;
}

@media (max-width: 740px) {
  .auth-page { padding: 16px; }
  .auth-panel { min-height: 0; max-width: 480px; grid-template-columns: minmax(0, 1fr); }
  .auth-visual { aspect-ratio: 10 / 7; }
  .auth-content { padding: 27px 24px; }
  .auth-heading { margin-bottom: 20px; }
  .auth-brand img { width: 32px; height: 32px; }
  h1 { margin-top: 14px; }
}
.study-art { animation: settle 450ms var(--out); }
.auth-heading { animation: rise 300ms var(--out); }
.auth-content-inner :deep(form > *) { animation: rise 340ms var(--out) 60ms backwards; }
.auth-content-inner :deep(form > :nth-child(2)) { animation-delay: 105ms; }
.auth-content-inner :deep(form > :nth-child(n+3)) { animation-delay: 150ms; }
</style>
