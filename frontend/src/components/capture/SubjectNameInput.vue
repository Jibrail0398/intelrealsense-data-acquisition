<script setup lang="ts">
import { computed, ref } from 'vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { errorMessage } from '@/services/api'
import { useProjectStore } from '@/stores/projects'
import { classNameProblem } from '@/utils/validators'

// Type the subject's name and press Enter. A name already in this class is
// selected again (same folder, numbering continues), never duplicated.
withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })
const projects = useProjectStore()

const draft = ref('')
const error = ref<string | null>(null)
const saving = ref(false)
const listId = `subjects-${Math.random().toString(36).slice(2, 8)}`

const existing = computed(() =>
  projects.subjects.find((s) => s.name.toLowerCase() === draft.value.trim().replace(/\s+/g, ' ').toLowerCase()),
)

async function submit(event: Event) {
  const name = draft.value.trim()
  if (!name) return
  const problem = classNameProblem(name, [], 'Subject name')
  if (problem) return void (error.value = problem)
  saving.value = true
  try {
    await projects.nameSubject(name)
    draft.value = ''
    error.value = null
    // Hand the keyboard back to the Capture shortcuts, so Space shoots right away.
    ;(event.target as HTMLElement).closest('form')?.querySelector('input')?.blur()
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    saving.value = false
  }
}

function onEscape(event: KeyboardEvent) {
  draft.value = ''
  error.value = null
  ;(event.target as HTMLElement).blur()
}
</script>

<template>
  <form class="grid gap-1.5" @submit.prevent="submit">
    <div class="flex gap-2">
      <Input
        v-model="draft"
        data-subject-input
        :list="listId"
        :class="compact ? 'h-8 w-48' : ''"
        placeholder="Name the next subject"
        aria-label="Name the next subject"
        autocomplete="off"
        spellcheck="false"
        @keydown.esc.prevent="onEscape"
      />
      <Button type="submit" variant="outline" :size="compact ? 'sm' : 'default'" :disabled="!draft.trim() || saving">
        {{ existing ? 'Select' : 'Use' }}
      </Button>
    </div>
    <datalist :id="listId">
      <option v-for="s in projects.subjects" :key="s.id" :value="s.name" />
    </datalist>
    <p v-if="error" class="text-small text-negative" role="alert">{{ error }}</p>
  </form>
</template>
