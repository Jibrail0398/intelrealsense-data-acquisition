<script setup lang="ts">
import { Minimize2 } from '@lucide/vue'
import { computed, watch } from 'vue'
import { toast } from 'vue-sonner'

import CameraStatusDot from '@/components/common/CameraStatusDot.vue'
import Kbd from '@/components/common/Kbd.vue'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { useDepthProbe } from '@/composables/useDepthProbe'
import { useCameraStore } from '@/stores/camera'
import { useCaptureStore } from '@/stores/capture'
import { useProjectStore } from '@/stores/projects'
import { plural } from '@/utils/format'

import StreamTile from './StreamTile.vue'
import SubjectNameInput from './SubjectNameInput.vue'

const open = defineModel<boolean>('open', { required: true })
const props = defineProps<{
  color: { width: number; height: number; fps: number }
  depthFrame: { width: number; height: number }
  statusLine: string
}>()

const camera = useCameraStore()
const capture = useCaptureStore()
const projects = useProjectStore()
const { reading, probe, clear } = useDepthProbe()

const classes = computed(() => projects.activeProject?.classes ?? [])
const classIndex = computed(() => classes.value.findIndex((c) => c.id === projects.activeClassId))

const state = computed(() => {
  if (capture.countdown !== null) return `Capturing in ${capture.countdown} s`
  if (capture.busy) {
    const p = capture.progress
    return p && p.total > 1 ? `Saving ${p.done} of ${p.total}…` : 'Saving…'
  }
  return capture.blockedReason() ?? `Next ${capture.nextName?.image_name ?? '—'}`
})

// The class and subject panels are hidden behind the modal, so say what is now active.
// Watch the subject's name, not its id: a new subject's name is known only once the
// subject list reloads, and a class switch resolves its subject a moment later.
// The later toast replaces the earlier one.
watch(
  () => [projects.activeClassId, projects.activeSubject?.name],
  () => {
    const cls = projects.activeClass
    if (!open.value || !cls) return
    const parts = [`Class ${classIndex.value + 1} of ${classes.value.length}`, plural(cls.count, 'image')]
    if (projects.tracksSubjects) parts.unshift(`Subject: ${projects.activeSubject?.name ?? 'none yet, press N'}`)
    toast(`Capturing class: ${cls.name}`, {
      id: 'active-class', // replace the previous one instead of stacking
      description: parts.join(' · '),
      duration: 1800,
    })
  },
)

watch(() => camera.isConnected, (connected) => !connected && clear())

// Esc cancels a running countdown first; only an idle Esc closes the modal.
function onEscape(event: KeyboardEvent) {
  if (capture.countdown !== null) event.preventDefault()
}

// Keep focus off the Close button, so Space captures instead of pressing it.
function onOpenAutoFocus(event: Event) {
  event.preventDefault()
  ;(event.target as HTMLElement | null)?.focus()
}
</script>

<template>
  <Dialog v-model:open="open">
    <!-- data-capture-shortcuts: the Capture screen's keys keep working inside this dialog. -->
    <DialogContent
      data-capture-shortcuts
      :show-close-button="false"
      class="flex max-h-[96dvh] w-[calc(100vw-2rem)] max-w-none flex-col gap-4 overflow-y-auto bg-surface p-5 outline-none focus-visible:outline-none sm:max-w-[min(calc(100vw-2rem),1680px)]"
      @escape-key-down="onEscape"
      @open-auto-focus="onOpenAutoFocus"
    >
      <DialogTitle class="sr-only">Live camera preview</DialogTitle>
      <DialogDescription class="sr-only">
        RGB and depth at full size. Arrow keys switch class, Space captures, Esc closes.
      </DialogDescription>

      <header class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div class="min-w-0">
          <p class="flex items-center gap-2 font-semibold">
            <CameraStatusDot />{{ projects.activeProject?.name ?? 'No project selected' }}
          </p>
          <p class="truncate text-small text-subtle" :title="props.statusLine">{{ props.statusLine }}</p>
        </div>

        <div v-if="projects.activeClass" class="flex items-baseline gap-3" aria-live="polite">
          <span class="text-subtle">Capturing</span>
          <span class="selected-line text-section leading-7 font-semibold">{{ projects.activeClass.name }}</span>
          <span class="num text-subtle">
            {{ classIndex + 1 }}/{{ classes.length }} · {{ plural(projects.activeClass.count, 'image') }}
          </span>
          <template v-if="projects.tracksSubjects">
            <span class="text-subtle">/</span>
            <span class="text-section leading-7 font-semibold" :class="!projects.activeSubject && 'text-subtle'">
              {{ projects.activeSubject?.name ?? 'no subject' }}
            </span>
          </template>
        </div>

        <SubjectNameInput v-if="projects.tracksSubjects" compact />

        <Button variant="outline" @click="open = false">
          <Minimize2 />Close <Kbd>Esc</Kbd>
        </Button>
      </header>

      <div class="grid min-h-0 gap-4 lg:grid-cols-2">
        <StreamTile
          kind="rgb"
          label="RGB"
          :live="camera.isConnected"
          :nonce="camera.streamNonce"
          :width="props.color.width"
          :height="props.color.height"
        >
          <template #meta>{{ props.color.width }}×{{ props.color.height }} · {{ props.color.fps }} fps</template>
          <template #offline>{{ props.statusLine }}</template>
          <template #overlay>
            <div
              v-if="capture.countdown !== null"
              class="absolute top-4 right-4 grid size-20 place-items-center rounded-full bg-[rgba(19,18,23,0.82)] text-[48px] leading-none font-semibold num"
              role="timer"
              aria-live="assertive"
            >
              {{ capture.countdown }}
            </div>
          </template>
        </StreamTile>

        <StreamTile
          kind="depth"
          label="Depth"
          :live="camera.isConnected"
          :nonce="camera.streamNonce"
          :width="props.depthFrame.width"
          :height="props.depthFrame.height"
          @pointer="(e) => camera.isConnected && probe(e, props.depthFrame.width, props.depthFrame.height)"
          @leave="clear"
        >
          <template #meta>
            <template v-if="reading">
              {{ reading.metres ? `${reading.metres.toFixed(3)} m` : 'no depth' }} at {{ reading.x }}, {{ reading.y }}
            </template>
            <template v-else>{{ props.depthFrame.width }}×{{ props.depthFrame.height }}</template>
          </template>
          <template #offline><span /></template>
        </StreamTile>
      </div>

      <footer class="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 text-small text-subtle">
        <span class="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span class="flex items-center gap-1.5"><Kbd>←</Kbd><Kbd>→</Kbd> switch class</span>
          <span class="flex items-center gap-1.5"><Kbd>Space</Kbd> capture</span>
          <span v-if="projects.tracksSubjects" class="flex items-center gap-1.5"><Kbd>N</Kbd> name subject</span>
          <span class="flex items-center gap-1.5"><Kbd>Esc</Kbd> {{ capture.countdown !== null ? 'cancel countdown' : 'close' }}</span>
        </span>
        <span class="text-ink" role="status">{{ state }}</span>
      </footer>
    </DialogContent>
  </Dialog>
</template>
