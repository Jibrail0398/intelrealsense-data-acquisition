<script setup lang="ts">
import type { Directive } from 'vue'
import { onBeforeUnmount, ref, watch } from 'vue'

import { streamUrl } from '@/constants/api'

const props = defineProps<{
  kind: 'rgb' | 'depth'
  label: string
  live: boolean
  nonce: number
  width: number
  height: number
}>()
const emit = defineEmits<{ pointer: [event: MouseEvent]; leave: [] }>()

const MAX_RETRIES = 5

const broken = ref(false)
const attempt = ref(0) // part of the URL and key, so a retry opens a fresh connection
let retries = 0
let retryTimer: number | null = null

function resetRetries() {
  if (retryTimer) clearTimeout(retryTimer)
  retryTimer = null
  retries = 0
  broken.value = false
}

watch(() => [props.nonce, props.live], resetRetries)
onBeforeUnmount(resetRetries)

// The backend ends a preview when its camera session ends. While the camera
// still reports live (e.g. right after a stream restart), reopen it a few times
// before showing "Preview interrupted".
function onError(event: Event) {
  if ((event.target as HTMLImageElement).dataset.released || !props.live) return
  broken.value = true
  if (retries >= MAX_RETRIES) return
  retryTimer = window.setTimeout(() => {
    retries += 1
    attempt.value += 1
    broken.value = false
  }, 1000)
}

// An <img> that leaves the DOM does not reliably cancel its MJPEG request; an
// open one keeps one of the browser's six connections to the host busy.
// Dropping its src aborts the request before Vue removes the element.
const vReleaseStream: Directive<HTMLImageElement> = {
  beforeUnmount(el) {
    el.dataset.released = '1'
    el.removeAttribute('src')
  },
}
</script>

<template>
  <figure class="flex min-w-0 flex-col">
    <div
      class="relative flex-1 overflow-hidden rounded-sm bg-ground"
      :style="{ aspectRatio: `${width} / ${height}` }"
      @mousemove="(e) => emit('pointer', e)"
      @mouseleave="emit('leave')"
    >
      <img
        v-if="live && !broken"
        :key="`${nonce}-${attempt}`"
        v-release-stream
        :src="streamUrl(kind, nonce + attempt)"
        :alt="`Live ${label} preview`"
        class="absolute inset-0 size-full object-contain"
        draggable="false"
        @error="onError"
      />
      <div v-else class="absolute inset-0 grid place-items-center px-6 text-center text-subtle">
        <slot v-if="broken" name="broken">Preview interrupted</slot>
        <slot v-else name="offline">No signal</slot>
      </div>
      <slot name="overlay" />
    </div>
    <figcaption class="mt-2 flex items-center justify-between gap-3 text-small">
      <span class="text-ink">{{ label }}</span>
      <span class="num text-subtle"><slot name="meta" /></span>
    </figcaption>
  </figure>
</template>
