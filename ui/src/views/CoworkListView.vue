<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useCoworks } from '../composables/useCoworks'
import { createCowork } from '../api/registry'
import CreateCoworkModal from '../components/CreateCoworkModal.vue'

const router = useRouter()
const { coworks, total, count, page, pageSize, totalPages, loading, error, refresh, goToPage } = useCoworks()

const searchQuery = ref('')
const showCreate = ref(false)
const createError = ref('')

onMounted(() => {
  refresh()
})

const filteredCoworks = computed(() => {
  const q = searchQuery.value.toLowerCase().trim()
  if (!q) return coworks.value
  return coworks.value.filter(
    (c) =>
      c.name.toLowerCase().includes(q) ||
      c.cowork_id.toLowerCase().includes(q) ||
      c.creator_id.toLowerCase().includes(q)
  )
})

function formatDate(iso: string) {
  return new Date(iso).toLocaleString()
}

function viewDetail(id: string) {
  router.push({ name: 'cowork-detail', params: { id } })
}

async function onCreateSubmit(form: {
  agentId: string
  name: string
  description: string
}) {
  createError.value = ''
  try {
    await createCowork({
      agent_id: form.agentId,
      name: form.name,
      description: form.description,
    })
    showCreate.value = false
    await refresh()
  } catch (err: unknown) {
    const detail =
      err && typeof err === 'object' && 'response' in err
        ? (err as { response?: { data?: { error?: string } } }).response?.data?.error
        : undefined
    createError.value = detail ?? (err instanceof Error ? err.message : String(err))
    showCreate.value = false
  }
}
</script>

<template>
  <div>
    <!-- Create Cowork Modal -->
    <CreateCoworkModal
      v-if="showCreate"
      @submit="onCreateSubmit"
      @cancel="showCreate = false"
    />

    <!-- Page header -->
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">Coworks</h1>
        <p class="mt-1 text-sm text-slate-500">Active collaboration sessions between agents (discussions and tasks)</p>
      </div>
      <div class="flex items-center gap-2">
        <button
          @click="showCreate = true"
          class="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 transition-all active:scale-95 cursor-pointer"
        >
          <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
            <path fill-rule="evenodd" d="M10 3a1 1 0 011 1v5h5a1 1 0 110 2h-5v5a1 1 0 11-2 0v-5H4a1 1 0 110-2h5V4a1 1 0 011-1z" clip-rule="evenodd" />
          </svg>
          New Cowork
        </button>
        <button
          @click="refresh()"
          :disabled="loading"
          class="inline-flex items-center gap-2 rounded-lg bg-white px-3 py-2 text-sm font-medium text-slate-700 border border-slate-200 hover:bg-slate-50 transition-all active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
        >
          <svg
            xmlns="http://www.w3.org/2000/svg"
            class="h-4 w-4"
            :class="{ 'animate-spin': loading }"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            stroke-width="2"
          >
            <path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
          {{ loading ? 'Refreshing...' : 'Refresh' }}
        </button>
      </div>
    </div>

    <!-- Create error banner -->
    <div v-if="createError" class="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 flex items-start gap-3">
      <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 text-red-500 mt-0.5 flex-shrink-0" viewBox="0 0 20 20" fill="currentColor">
        <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd" />
      </svg>
      <div class="flex-1 min-w-0">
        <p class="text-sm text-red-700">{{ createError }}</p>
      </div>
      <button @click="createError = ''" class="text-red-400 hover:text-red-600 cursor-pointer flex-shrink-0">
        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd" />
        </svg>
      </button>
    </div>

    <!-- Summary bar -->
    <div class="mt-4 flex flex-wrap items-center gap-4 text-sm text-slate-600">
      <span class="font-medium">Total: {{ total }}</span>
      <span class="font-medium text-slate-400">Showing: {{ count }}</span>
    </div>

    <!-- Search -->
    <div class="mt-4">
      <div class="relative inline-block">
        <svg
          xmlns="http://www.w3.org/2000/svg"
          class="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
          viewBox="0 0 20 20"
          fill="currentColor"
        >
          <path
            fill-rule="evenodd"
            d="M8 4a4 4 0 100 8 4 4 0 000-8zM2 8a6 6 0 1110.89 3.476l4.817 4.817a1 1 0 01-1.414 1.414l-4.816-4.816A6 6 0 012 8z"
            clip-rule="evenodd"
          />
        </svg>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="Search by name, creator, or mode..."
          class="rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-4 text-sm text-slate-900 placeholder-slate-400 transition-colors duration-200 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 w-80"
        />
      </div>
    </div>

    <!-- Loading state -->
    <div v-if="loading && coworks.length === 0" class="mt-8 flex items-center justify-center">
      <svg class="h-6 w-6 animate-spin text-slate-400" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
        <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
        <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
      </svg>
      <span class="ml-2 text-sm text-slate-500">Loading coworks...</span>
    </div>

    <!-- Error state -->
    <div v-else-if="error" class="mt-8 rounded-lg border border-red-200 bg-red-50 p-4">
      <p class="text-sm text-red-700">{{ error }}</p>
    </div>

    <!-- Empty state -->
    <div v-else-if="coworks.length === 0" class="mt-12 flex flex-col items-center justify-center text-center">
      <svg xmlns="http://www.w3.org/2000/svg" class="h-12 w-12 text-slate-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1">
        <path stroke-linecap="round" stroke-linejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-3 7h3m-3 4h3m-6-4h.01M9 16h.01" />
      </svg>
      <h3 class="mt-4 text-sm font-medium text-slate-900">No active coworks</h3>
      <p class="mt-1 text-sm text-slate-500">Create a cowork or wait for agents to create them via MQ.</p>
      <div class="mt-4 flex items-center gap-2">
        <button @click="showCreate = true" class="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 cursor-pointer">
          New Cowork
        </button>
        <button @click="refresh()" class="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 cursor-pointer">
          Refresh List
        </button>
      </div>
    </div>

    <!-- No results from search -->
    <div v-else-if="filteredCoworks.length === 0" class="mt-8 text-center">
      <p class="text-sm text-slate-500">No coworks match the current search.</p>
    </div>

    <!-- Cowork table -->
    <div v-else class="mt-6 overflow-hidden rounded-lg border border-slate-200 bg-white">
      <table class="min-w-full divide-y divide-slate-200">
        <thead class="bg-slate-50">
          <tr>
            <th class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-slate-500">Name</th>
            <th class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-slate-500">Creator</th>
            <th class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-slate-500">Participants</th>
            <th class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-slate-500">Created</th>
            <th class="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-slate-500"></th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
          <tr
            v-for="cw in filteredCoworks"
            :key="cw.cowork_id"
            class="hover:bg-slate-50 transition-colors duration-150 cursor-pointer"
            @click="viewDetail(cw.cowork_id)"
          >
            <td class="px-4 py-3">
              <div class="font-medium text-slate-900 text-sm">{{ cw.name }}</div>
              <div class="font-mono text-xs text-slate-400 mt-0.5">{{ cw.cowork_id }}</div>
            </td>
            <td class="px-4 py-3">
              <span class="font-mono text-sm text-slate-700">{{ cw.creator_id }}</span>
            </td>
            <td class="px-4 py-3">
              <div class="flex items-center gap-1.5">
                <svg class="w-4 h-4 text-slate-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2" />
                  <circle cx="9" cy="7" r="4" />
                  <path d="M23 21v-2a4 4 0 00-3-3.87" />
                  <path d="M16 3.13a4 4 0 010 7.75" />
                </svg>
                <span class="text-sm font-medium text-slate-700">{{ cw.participants.length }}</span>
              </div>
            </td>
            <td class="px-4 py-3 text-sm text-slate-500 whitespace-nowrap">
              {{ formatDate(cw.created_at) }}
            </td>
            <td class="px-4 py-3 text-right">
              <svg class="w-4 h-4 text-slate-400 ml-auto" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M9 18l6-6-6-6" />
              </svg>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Pagination -->
    <div v-if="totalPages() > 1" class="mt-6 flex items-center justify-between text-sm text-slate-600">
      <span>Page {{ page }} of {{ totalPages() }} &mdash; {{ total }} coworks total</span>
      <div class="flex items-center gap-1">
        <button
          :disabled="page <= 1 || loading"
          @click="goToPage(page - 1)"
          class="rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40 transition-colors cursor-pointer"
        >
          Previous
        </button>
        <template v-for="p in totalPages()" :key="p">
          <button
            v-if="p === 1 || p === totalPages() || Math.abs(p - page) <= 2"
            @click="goToPage(p)"
            :class="p === page ? 'bg-slate-900 text-white border-slate-900' : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'"
            class="rounded-lg border px-3 py-1.5 font-medium transition-colors cursor-pointer"
          >
            {{ p }}
          </button>
          <span
            v-else-if="(p === 2 && page > 4) || (p === totalPages() - 1 && page < totalPages() - 3)"
            class="px-1 text-slate-400"
          >…</span>
        </template>
        <button
          :disabled="page >= totalPages() || loading"
          @click="goToPage(page + 1)"
          class="rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40 transition-colors cursor-pointer"
        >
          Next
        </button>
      </div>
    </div>
  </div>
</template>
