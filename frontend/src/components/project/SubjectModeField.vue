<script setup lang="ts">
import { Checkbox } from '@/components/ui/checkbox'

defineProps<{ disabled?: boolean; disabledReason?: string }>()
const model = defineModel<boolean>({ required: true })
</script>

<template>
  <label class="flex cursor-pointer items-start gap-3 rounded-sm bg-ground px-3 py-3" :class="disabled && 'cursor-not-allowed'">
    <Checkbox v-model="model" class="mt-0.5" :disabled="disabled" aria-describedby="subject-mode-help" />
    <span class="min-w-0">
      <span class="block font-medium">Track individual subjects</span>
      <span id="subject-mode-help" class="mt-1 block text-small text-subtle">
        Each shot also carries the name of who or what is in it: a child, a cat, one product. All poses of a subject
        stay in one folder, so the dataset can be split by subject and nobody appears in both training and test.
      </span>
      <span v-if="disabled && disabledReason" class="mt-1 block text-small text-[var(--pill-warning-ink)]">
        {{ disabledReason }}
      </span>
    </span>
  </label>
</template>
