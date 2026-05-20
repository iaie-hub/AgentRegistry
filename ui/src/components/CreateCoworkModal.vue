<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { fetchAgents } from '../api/registry'
import type { AgentRecord } from '../types/agent'

const emit = defineEmits<{
  submit: [form: { agentId: string; name: string; description: string }]
  cancel: []
}>()

const agentId = ref('')
const name = ref('')
const description = ref('')
const submitting = ref(false)
const error = ref('')

// Online agents for the dropdown
const onlineAgents = ref<AgentRecord[]>([])
const loadingAgents = ref(false)

// Custom dropdown state
const dropdownOpen = ref(false)
const dropdownRef = ref<HTMLElement | null>(null)

const selectedAgent = computed(() =>
  onlineAgents.value.find((a) => a.card.agent_id === agentId.value)
)

function selectAgent(id: string) {
  agentId.value = id
  dropdownOpen.value = false
}

function toggleDropdown() {
  if (!loadingAgents.value && onlineAgents.value.length > 0) {
    dropdownOpen.value = !dropdownOpen.value
  }
}

function handleClickOutside(e: MouseEvent) {
  if (dropdownRef.value && !dropdownRef.value.contains(e.target as Node)) {
    dropdownOpen.value = false
  }
}

onMounted(async () => {
  document.addEventListener('mousedown', handleClickOutside)
  loadingAgents.value = true
  try {
    const res = await fetchAgents({ status: 'online', page_size: 100 })
    onlineAgents.value = res.agents || []
    if (onlineAgents.value.length > 0 && !agentId.value) {
      agentId.value = onlineAgents.value[0].card.agent_id
    }
  } catch {
    // Silently fail
  } finally {
    loadingAgents.value = false
  }
})

onUnmounted(() => {
  document.removeEventListener('mousedown', handleClickOutside)
})

const isValid = computed(
  () => agentId.value.trim() !== '' && name.value.trim() !== ''
)

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    if (dropdownOpen.value) {
      dropdownOpen.value = false
    } else {
      emit('cancel')
    }
  }
}

async function handleSubmit() {
  if (!isValid.value || submitting.value) return
  error.value = ''
  submitting.value = true
  try {
    emit('submit', {
      agentId: agentId.value.trim(),
      name: name.value.trim(),
      description: description.value.trim(),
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
          <h2 class="text-base font-semibold text-slate-900">Create Cowork</h2>
          <p class="mt-0.5 text-xs text-slate-500">
            AgentRegistry will broadcast the cowork to all registered agents.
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
        <!-- Initiator Agent — Custom Dropdown -->
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">
            Initiator <span class="text-red-500">*</span>
          </label>
          <div ref="dropdownRef" class="relative">
            <!-- Trigger button -->
            <button
              type="button"
              @click="toggleDropdown"
              :disabled="loadingAgents"
              class="w-full flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-left transition-colors focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 disabled:opacity-50 cursor-pointer"
              :class="dropdownOpen ? 'border-slate-400 ring-1 ring-slate-400' : ''"
            >
              <span v-if="loadingAgents" class="text-slate-400">Loading agents...</span>
              <span v-else-if="selectedAgent" class="text-slate-900 truncate">
                {{ selectedAgent.card.agent_id }}
                <span class="text-slate-400 ml-1">— {{ selectedAgent.card.name }}</span>
              </span>
              <span v-else class="text-slate-400">Select an online agent</span>
              <!-- Chevron -->
              <svg
                class="h-4 w-4 text-slate-400 flex-shrink-0 ml-2 transition-transform duration-150"
                :class="dropdownOpen ? 'rotate-180' : ''"
                viewBox="0 0 20 20"
                fill="currentColor"
              >
                <path fill-rule="evenodd" d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z" clip-rule="evenodd" />
              </svg>
            </button>

            <!-- Dropdown panel -->
            <Transition
              enter-active-class="transition duration-100 ease-out"
              enter-from-class="opacity-0 -translate-y-1"
              enter-to-class="opacity-100 translate-y-0"
              leave-active-class="transition duration-75 ease-in"
              leave-from-class="opacity-100 translate-y-0"
              leave-to-class="opacity-0 -translate-y-1"
            >
              <ul
                v-if="dropdownOpen"
                class="absolute z-10 mt-1 w-full max-h-48 overflow-auto rounded-lg border border-slate-200 bg-white py-1 shadow-lg ring-1 ring-black/5"
              >
                <li
                  v-for="agent in onlineAgents"
                  :key="agent.card.agent_id"
                  @click="selectAgent(agent.card.agent_id)"
                  class="flex items-center gap-2 px-3 py-2 text-sm cursor-pointer transition-colors hover:bg-slate-50"
                  :class="agent.card.agent_id === agentId ? 'bg-slate-50' : ''"
                >
                  <!-- Check icon for selected -->
                  <svg
                    v-if="agent.card.agent_id === agentId"
                    class="h-3.5 w-3.5 text-slate-700 flex-shrink-0"
                    viewBox="0 0 20 20"
                    fill="currentColor"
                  >
                    <path fill-rule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clip-rule="evenodd" />
                  </svg>
                  <span v-else class="w-3.5 flex-shrink-0"></span>
                  <!-- Agent info -->
                  <span class="truncate">
                    <span class="font-mono text-slate-900">{{ agent.card.agent_id }}</span>
                    <span class="text-slate-400 ml-1">— {{ agent.card.name }}</span>
                  </span>
                </li>
              </ul>
            </Transition>
          </div>
          <p v-if="onlineAgents.length === 0 && !loadingAgents" class="mt-1 text-xs text-amber-600">
            No online agents found. Make sure at least one agent is registered and online.
          </p>
          <p v-else class="mt-1 text-xs text-slate-400">
            The selected agent will be the cowork initiator.
          </p>
        </div>

        <!-- Name -->
        <div>
          <label class="block text-xs font-medium text-slate-700 mb-1">
            Name <span class="text-red-500">*</span>
          </label>
          <input
            v-model="name"
            type="text"
            placeholder="e.g. Model deployment strategy"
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
            {{ submitting ? 'Creating…' : 'Create Cowork' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
