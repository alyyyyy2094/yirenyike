<script setup lang="ts">
/**
 * aly 空态插画 —— 内联 SVG 几何图形，粉调点缀，双主题自适应。
 * 不依赖外部图片资源；用于空态面板，替代纯文字/emoji。
 */
withDefaults(defineProps<{ name?: 'graph' | 'notes' | 'chat' | 'box' }>(), { name: 'box' })
</script>

<template>
  <svg viewBox="0 0 220 130" class="aly-illo" aria-hidden="true">
    <!-- 地面柔影 -->
    <ellipse cx="110" cy="112" rx="76" ry="9" class="illo-shadow" />

    <!-- 知识图谱：节点 + 连边，一个 accent 实心节点 -->
    <g v-if="name === 'graph'" class="illo-stroke">
      <path d="M60 78 L110 44 L160 78 M110 44 L110 96 M60 78 L160 78" />
      <circle cx="60" cy="78" r="11" />
      <circle cx="160" cy="78" r="11" />
      <circle cx="110" cy="96" r="9" />
      <circle cx="110" cy="44" r="13" class="illo-accent" />
    </g>

    <!-- 笔记文档：折角页 + 行线 + accent 高亮 -->
    <g v-else-if="name === 'notes'" class="illo-stroke">
      <path d="M66 24 h58 l22 22 v56 a6 6 0 0 1 -6 6 H72 a6 6 0 0 1 -6 -6 V30 a6 6 0 0 1 6 -6z" />
      <path d="M124 24 v22 h22" />
      <path d="M82 66 h44 M82 80 h44 M82 94 h28" />
      <path d="M82 48 h20" class="illo-accent-line" />
    </g>

    <!-- 对话气泡：圆角气泡 + 三点 + 小气泡 -->
    <g v-else-if="name === 'chat'" class="illo-stroke">
      <path d="M52 38 a12 12 0 0 1 12 -12 h72 a12 12 0 0 1 12 12 v30 a12 12 0 0 1 -12 12 h-48 l-20 18 v-18 h-4 a12 12 0 0 1 -12 -12z" />
      <circle cx="90" cy="53" r="4" class="illo-accent" />
      <circle cx="110" cy="53" r="4" />
      <circle cx="130" cy="53" r="4" />
      <path d="M156 84 h20 a10 10 0 0 1 10 10 v10 a10 10 0 0 1 -10 10 h-6 l-12 10 v-10 h-2 a10 10 0 0 1 -10 -10 v-10 a10 10 0 0 1 10 -10z" />
    </g>

    <!-- 通用空盒：敞口箱体 -->
    <g v-else class="illo-stroke">
      <path d="M66 58 l44 -20 44 20 v36 l-44 20 -44 -20z" />
      <path d="M66 58 l44 20 44 -20 M110 78 v36" />
      <path d="M66 58 l-14 -10 44 -20 14 10 M154 58 l14 -10 -44 -20 -14 10" />
      <circle cx="110" cy="34" r="5" class="illo-accent" />
    </g>
  </svg>
</template>

<style scoped lang="scss">
.aly-illo {
  width: 210px;
  height: auto;
  color: var(--text-tertiary);
  opacity: 0.9;
}

.illo-stroke {
  fill: none;
  stroke: currentColor;
  stroke-width: 2.4;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.illo-accent {
  fill: var(--color-primary);
  stroke: none;
}

.illo-accent-line {
  stroke: var(--color-primary);
  stroke-width: 3.4;
}

.illo-shadow {
  fill: currentColor;
  opacity: 0.1;
  stroke: none;
}
</style>
