<script setup lang="ts">
import { Pencil, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import Kbd from '@/components/common/Kbd.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { errorMessage } from '@/services/api'
import { useProjectStore } from '@/stores/projects'
import type { Subject } from '@/types'
import { plural } from '@/utils/format'
import { classNameProblem } from '@/utils/validators'

import SubjectNameInput from './SubjectNameInput.vue'

const RECENT = 4

const projects = useProjectStore()
const showAll = ref(false)
const renaming = ref(false)
const renameDraft = ref('')
const renameError = ref<string | null>(null)

const others = computed(() => projects.subjects.filter((s) => s.id !== projects.activeSubjectId))
const listed = computed(() => (showAll.value ? others.value : others.value.slice(0, RECENT)))

function startRename() {
  if (!projects.activeSubject) return
  renameDraft.value = projects.activeSubject.name
  renameError.value = null
  renaming.value = true
}

async function saveRename() {
  const subject = projects.activeSubject
  if (!subject) return
  const name = renameDraft.value.trim().replace(/\s+/g, ' ')
  const problem = classNameProblem(name, others.value.map((s) => s.name), 'Subject name')
  if (problem) return void (renameError.value = problem)
  try {
    await projects.renameSubject(subject.id, name)
    if (subject.count) toast.success(`Renamed to ${name}`, { description: `${plural(subject.count, 'file')} renamed on disk` })
    renaming.value = false
  } catch (err) {
    renameError.value = errorMessage(err)
  }
}

async function remove(subject: Subject) {
  try {
    await projects.removeSubject(subject.id)
    toast(`Removed ${subject.name}`)
  } catch (err) {
    toast.error(errorMessage(err))
  }
}
</script>

<template>
  <section class="rounded-md border border-border bg-surface px-5 pt-4 pb-5 shadow-[var(--shadow)]" aria-labelledby="subject-heading">
    <header class="mb-2 flex items-center justify-between">
      <h2 id="subject-heading" class="text-base font-semibold">Subject</h2>
      <span class="text-small text-subtle">{{ plural(projects.subjects.length, 'subject') }} in {{ projects.activeClass?.name }}</span>
    </header>

    <!-- The subject every shot goes to until another is named. -->
    <div class="mb-4 min-h-[52px]" aria-live="polite">
      <form v-if="renaming && projects.activeSubject" class="grid gap-1.5" @submit.prevent="saveRename">
        <div class="flex gap-2">
          <Input v-model="renameDraft" aria-label="New name for the subject" autofocus @keydown.esc.prevent="renaming = false" />
          <Button type="submit" size="default">Save</Button>
        </div>
        <p v-if="renameError" class="text-small text-negative" role="alert">{{ renameError }}</p>
      </form>
      <div v-else-if="projects.activeSubject" class="flex items-start justify-between gap-3">
        <div class="min-w-0">
          <p class="truncate text-section leading-7 font-semibold">
            <span class="selected-line">{{ projects.activeSubject.name }}</span>
          </p>
          <p class="mt-1 text-small text-subtle num">{{ plural(projects.activeSubject.count, 'image') }} so far</p>
        </div>
        <Button size="icon-sm" variant="ghost" :aria-label="`Rename ${projects.activeSubject.name}`" @click="startRename">
          <Pencil />
        </Button>
      </div>
      <p v-else class="text-subtle">
        No subject yet in this class. Type the name of who you are photographing, then press Enter.
      </p>
    </div>

    <SubjectNameInput />
    <p class="mt-2 flex items-center gap-1.5 text-small text-subtle"><Kbd>N</Kbd> name the next subject</p>

    <ul v-if="listed.length" class="mt-3" aria-label="Other subjects in this class">
      <li v-for="s in listed" :key="s.id" class="group flex h-9 items-center gap-2 border-t border-rule">
        <button
          type="button"
          class="flex min-w-0 flex-1 items-center justify-between gap-3 text-left text-subtle hover:text-ink"
          @click="projects.selectSubject(s.id)"
        >
          <span class="truncate">{{ s.name }}</span>
          <span class="num">{{ s.count }}</span>
        </button>
        <Button
          v-if="s.count === 0"
          size="icon-xs"
          variant="ghost"
          class="text-subtle hover:text-negative"
          :aria-label="`Remove ${s.name}`"
          title="Remove (only subjects without images)"
          @click="remove(s)"
        >
          <Trash2 />
        </Button>
      </li>
    </ul>
    <button
      v-if="others.length > RECENT"
      type="button"
      class="mt-2 text-small text-subtle hover:text-ink"
      @click="showAll = !showAll"
    >
      {{ showAll ? 'Show fewer' : `Show all ${others.length}` }}
    </button>
  </section>
</template>
