import { ref } from 'vue'

/**
 * 教学视图的“跟随讲解 / 自由探索”模式。
 * 学生手动拖动进度后暂停自动跟随；点击“回到讲解”恢复并回到最近一次讲解定位的帧。
 */
export function useLessonMode(seekTo: (index: number) => void) {
  const follow = ref(true)
  const lastAnchor = ref(0)
  const previewIndex = ref<number | null>(null)

  function anchorSeek(index: number, force = false) {
    lastAnchor.value = Math.max(0, index)
    if (follow.value || force) seekTo(lastAnchor.value)
  }
  function manual() {
    follow.value = false
    previewIndex.value = null
  }
  function preview(index: number | null) {
    previewIndex.value = index
  }
  function resume() {
    follow.value = true
    previewIndex.value = null
    seekTo(lastAnchor.value)
  }
  function toggle() {
    if (follow.value) follow.value = false
    else resume()
  }
  return { follow, lastAnchor, previewIndex, anchorSeek, manual, preview, resume, toggle }
}
