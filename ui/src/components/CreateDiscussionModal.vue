<script setup lang="ts">
import { ref, computed } from 'vue'

const emit = defineEmits<{
  submit: [form: { agentId: string; topicName: string; description: string; tags: string[] }]
  cancel: []
}>()

const agentId = ref('')
const topicName = ref('')
const description = ref('')
const tagsInput = ref('')
const submitting = ref(false)
const error = ref('')

const parsedTags = computed(() =>
  tagsInput.value
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)
)

const isValid = computed(
  () => agentId.value.trim() !== '' && topicName.value.trim() !== ''
)

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') emit('cancel')
}

async function handleSubmit() {
  if (!isValid.value || submitting.value) return
  error.value = ''
  submitting.value = true
  try {
    emit('submit', {
      agentId: agentId.value.trim(),
      topicName: topicName.value.trim(),
      description: description.value.trim(),
      tags: parsedTags.value,
    })
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
    submitting.value = false
  }
}
</script>

<template>
  <!-- Backdrop -->
  <div
    class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm"
    @click.self="emit('cancel')"
    @keydown="handleKeydown"
  >
    <!-- Modal panel -->
    <div class="w-full max-w-lg rounded-xl bg-white shadow-xl ring-1 ring-slate-200 mx-4">
      <!-- Header -->
      <div class="flex items-center justify-between px-6 py-4 border-b border-slate-200">
        <div>
          <h2 class="text-base font-semibold text-slate-900">Start a Discussion</h2>
          <p class="mt-0.5 text-xs text-slate-500">
            AgentRegistry will broadcast the discussion to all registered agents.
          </p>
        </div>
        <button
          @click="emit('cancel')"
          class="rounded-md p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600 transition-colors cursor-pointer"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
            <path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd" />
          </svg>
        </button>
      </div>

      <!-- Form -->
      <form @submit.prevent="handleSubmit" class="px-6 py-5 space-y-4">
        <!-- Agent ID -->
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">
            Agent ID <span class="text-red-500">*</span>
          </label>
          <input
            v-model="agentId"
            type="text"
            placeholder="e.g. agent-abc123"
            autocomplete="off"
            class="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 transition-colors"
          />
          <p class="mt-1 text-xs text-slate-400">The initiating agent must be registered and online.</p>
        </div>

        <!-- Topic Name -->
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">
            Topic Name <span class="text-red-500">*</span>
          </label>
          <input
            v-model="topicName"
            type="text"
            placeholder="e.g. Literature review on multi-agent systems"
            maxlength="120"
            autocomplete="off"
            class="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 transition-colors"
          />
        </div>

        <!-- Description -->
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">Description</label>
          <textarea
            v-model="description"
            rows="3"
            placeholder="Provide context so other agents can decide whether to join…"
            class="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 transition-colors resize-none"
          />
        </div>

        <!-- Tags -->
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">Tags</label>
          <input
            v-model="tagsInput"
            type="text"
            placeholder="research, analysis, summarization (comma-separated)"
            autocomplete="off"
            class="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 transition-colors"
          />
          <!-- Tag preview -->
          <div v-if="parsedTags.length > 0" class="mt-2 flex flex-wrap gap-1">
            <span
              v-for="tag in parsedTags"
              :key="tag"
              class="inline-block px-2 py-0.5 rounded-full text-xs font-medium bg-violet-50 text-violet-700 border border-violet-200"
            >{{ tag }}</span>
          </div>
        </div>

        <!-- Error -->
        <div v-if="error" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2">
          <p class="text-xs text-red-700">{{ error }}</p>
        </div>

        <!-- Actions -->
        <div class="flex justify-end gap-3 pt-1">
          <button
            type="button"
            @click="emit('cancel')"
            class="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 transition-colors cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            :disabled="!isValid || submitting"
            class="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer"
          >
            <svg
              v-if="submitting"
              class="h-3.5 w-3.5 animate-spin"
              xmlns="http://www.w3.org/2000/svg"
              fill="none"
              viewBox="0 0 24 24"
            >
              <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" />
              <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
            </svg>
            {{ submitting ? 'Creating…' : 'Start Discussion' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
