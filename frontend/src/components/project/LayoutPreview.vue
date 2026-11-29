<script setup lang="ts">
import { computed } from 'vue'

import { useProjectStore } from '@/stores/projects'
import type { FormatKey } from '@/types'

// Shows the folder tree the project will write, before anything is captured.
const props = defineProps<{ destination: string; formats: FormatKey[]; classes: string[]; subjects?: boolean }>()
const projects = useProjectStore()

// Example names only; the real ones are typed on the Capture screen.
const SAMPLE_SUBJECTS = ['Dani', 'Siti', 'Aldi', 'Rina']

const rows = computed(() => {
  const fmts = projects.formats.filter((f) => props.formats.includes(f.key))
  const classes = props.classes.length ? props.classes : ['class']
  const lines: { depth: number; text: string; file?: boolean }[] = []
  if (!fmts.length) return lines
  if (props.subjects) {
    classes.forEach((c, i) => {
      const subject = SAMPLE_SUBJECTS[i % SAMPLE_SUBJECTS.length]!
      lines.push({ depth: 0, text: `${c}/` })
      lines.push({ depth: 1, text: `${subject}/` })
      for (const f of fmts) {
        lines.push({ depth: 2, text: `${f.folder}/` })
        lines.push({ depth: 3, text: `${subject}-0001.${f.ext}`, file: true })
      }
    })
    return lines
  }
  for (const f of fmts) {
    lines.push({ depth: 0, text: `${f.folder}/` })
    for (const c of classes) {
      lines.push({ depth: 1, text: `${c}/` })
      lines.push({ depth: 2, text: `${c}-0001.${f.ext}`, file: true })
    }
  }
  return lines
})
</script>

<template>
  <div class="rounded-sm bg-ground px-3 py-2.5 font-mono text-small leading-6" aria-label="Folder layout preview">
    <p class="truncate text-subtle" :title="destination">{{ destination || 'destination folder' }}/</p>
    <p v-if="!rows.length" class="text-faint">Choose at least one output format.</p>
    <p
      v-for="(row, i) in rows"
      :key="i"
      class="truncate"
      :class="row.file ? 'text-subtle' : 'text-ink'"
      :style="{ paddingLeft: `${(row.depth + 1) * 16}px` }"
    >
      {{ row.text }}
    </p>
  </div>
</template>
