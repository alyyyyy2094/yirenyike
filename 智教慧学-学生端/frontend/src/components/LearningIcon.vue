<script lang="ts">
const glyphs = {
  home: 'M3.5 10.5 12 3l8.5 7.5M5.5 9v11.5h4.25v-6h4.5v6h4.25V9',
  status: 'M4 4v16h16M8 15l4-5 3 2 4-6m-3 0h3v3',
  route: 'M5.5 18.5h7a3 3 0 0 0 0-6h-1a3 3 0 0 1 0-6H16m-10.5 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM16 3.5h4.5v6H16z',
  evidence: 'M7 4h10a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm-2 12.5h14M9 8h6m-6 4h4',
  workbench: 'M5 4.5h14a1.5 1.5 0 0 1 1.5 1.5v10a1.5 1.5 0 0 1-1.5 1.5h-8l-5 3v-3H5a1.5 1.5 0 0 1-1.5-1.5V6A1.5 1.5 0 0 1 5 4.5Zm2 4.5 2.5 2.5L7 14m5.5 0H17',
  library: 'M4.5 5h4v14h-4zm4 0h4v14h-4zm5.5 1 3.6-1.1 4 13-3.6 1.1zM4.5 15.5h8',
  graph: 'M9.7 6.8 6.1 10m7.9-3.1 3.8 2.9m-1.3 4.3-3.6 3.5m-3.8.1-2.8-3.2m1-2.4 8.6-.2M14.3 5.8a2.3 2.3 0 1 1-4.6 0 2.3 2.3 0 0 1 4.6 0ZM7 12a2.3 2.3 0 1 1-4.6 0A2.3 2.3 0 0 1 7 12Zm14.4-.2a2.3 2.3 0 1 1-4.6 0 2.3 2.3 0 0 1 4.6 0Zm-8.1 7.4a2.3 2.3 0 1 1-4.6 0 2.3 2.3 0 0 1 4.6 0Z',
  practice: 'M4 5.5h16v13H4zm3 4 1.5 1.5 2.5-3m2 2h4m-10 5h3m3 0h4',
  mistakes: 'M4 3.5h11l4 4v5M15 3.5v4h4M4 3.5V20h7m-3-8h5m-5 4h2m8.5-1v3m0 2v.25m3-2.25a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  chat: 'M5 4.5h14a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5h-7l-6 4v-4H5A1.5 1.5 0 0 1 3.5 15V6A1.5 1.5 0 0 1 5 4.5Zm7 3 1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1z',
  runtime: 'M9 3.5h6m-5 0V9l-5 8.4a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3L14 9V3.5M7.5 14h9m-5 3h.1m3-1h.1',
  methods: 'M4 5h16v14H4zM8 9l5 3-5 3zm7 2h2m-2 3h2',
  rescue: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-5.5 0a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0ZM5.6 5.6l4 4m4.8 4.8 4 4m0-12.8-4 4m-4.8 4.8-4 4',
  review: 'M20.5 10a8.5 8.5 0 1 0-1.3 7.1M21 4.5v6h-6M12 8v4l2.5 1.5',
  stuck: 'M5.5 4h13v16l-6.5-3.7L5.5 20zm4.6 4.3a2.1 2.1 0 0 1 4 1c0 1.5-2.1 1.6-2.1 2.7m0 2v.1',
  preferences: 'M4 6h5m4 0h7M4 12h9m4 0h3M4 18h3m4 0h9M9 4h4v4H9zm4 6h4v4h-4zm-6 6h4v4H7z',
}

export type LearningIconName = keyof typeof glyphs
</script>

<script setup lang="ts">
defineProps<{ name: LearningIconName }>()
</script>

<template>
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">
    <path :d="glyphs[name]" />
  </svg>
</template>
