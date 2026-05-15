<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import type { AgentStatus, AgentRecord } from '../types/agent'
import { useAgents } from '../composables/useAgents'
import AgentCard from '../components/AgentCard.vue'

const { agents, total, count, page, pageSize, totalPages, loading, error, refresh, goToPage } = useAgents()

const searchQuery = ref('')
const activeFilter = ref<AgentStatus | 'all'>('all')

// Refresh list on every mount (i.e. each time the user navigates to this page)
onMounted(() => {
  refresh()
})

// Debounced search
const debouncedSearch = ref('')
let debounceTimer: ReturnType<typeof setTimeout> | null = null

watch(searchQuery, (val) => {
  if (debounceTimer) clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    debouncedSearch.value = val
  }, 300)
})

onUnmounted(() => {
  if (debounceTimer) clearTimeout(debounceTimer)
})

const statusFilters: { key: AgentStatus | 'all'; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'online', label: 'Online' },
  { key: 'idle', label: 'Idle' },
  { key: 'busy', label: 'Busy' },
  { key: 'offline', label: 'Offline' },
]

// Counts per status
const statusCounts = computed(() => {
  const counts: Record<AgentStatus | 'all', number> = { all: 0, online: 0, idle: 0, busy: 0, offline: 0 }
  for (const agent of agents.value) {
    counts[agent.card.status]++
    counts.all++
  }
  return counts
})

// Filtered agents
const filteredAgents = computed(() => {
  let result: AgentRecord[] = agents.value

  // Status filter
  if (activeFilter.value !== 'all') {
    result = result.filter((a) => a.card.status === activeFilter.value)
  }

  // Search filter
  const query = debouncedSearch.value.toLowerCase().trim()
  if (query) {
    result = result.filter(
      (a) =>
        a.card.name.toLowerCase().includes(query) ||
        a.card.agent_id.toLowerCase().includes(query)
    )
  }

  return result
})

function setFilter(key: AgentStatus | 'all') {
  activeFilter.value = key
}

function filterButtonClass(key: AgentStatus | 'all') {
  const isActive = activeFilter.value === key
  if (isActive) {
    return 'bg-slate-900 text-white'
  }
  return 'bg-white text-slate-600 border border-slate-200 hover:bg-slate-50'
}
</script>

<template>
  <div>
    <!-- Page header -->
    <div class="flex items-center justify-between">
      <h1 class="text-2xl font-bold text-slate-900">Agents</h1>
      
      <button 
        @click="refresh()" 
        :disabled="loading"
        class="inline-flex items-center gap-2 rounded-lg bg-white px-3 py-2 text-sm font-medium text-slate-700 border border-slate-200 hover:bg-slate-50 transition-all active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed"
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

    <!-- Summary bar -->
    <div class="mt-4 flex flex-wrap items-center gap-4 text-sm text-slate-600">
      <span class="font-medium">Total: {{ total }}</span>
      <span class="font-medium text-slate-400">Showing: {{ count }}</span>
      <span class="inline-flex items-center gap-1">
        <span class="h-2 w-2 rounded-full bg-emerald-500"></span>
        Online: {{ statusCounts.online }}
      </span>
      <span class="inline-flex items-center gap-1">
        <span class="h-2 w-2 rounded-full bg-blue-500"></span>
        Idle: {{ statusCounts.idle }}
      </span>
      <span class="inline-flex items-center gap-1">
        <span class="h-2 w-2 rounded-full bg-amber-500"></span>
        Busy: {{ statusCounts.busy }}
      </span>
      <span class="inline-flex items-center gap-1">
        <span class="h-2 w-2 rounded-full bg-slate-400"></span>
        Offline: {{ statusCounts.offline }}
      </span>
    </div>

    <!-- Filters and search -->
    <div class="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <!-- Status filter toggle buttons -->
      <div class="flex flex-wrap gap-2">
        <button
          v-for="filter in statusFilters"
          :key="filter.key"
          :class="filterButtonClass(filter.key)"
          class="rounded-full px-3 py-1 text-xs font-medium transition-colors duration-200 cursor-pointer"
          @click="setFilter(filter.key)"
        >
          {{ filter.label }}
          <span v-if="filter.key !== 'all'" class="ml-1 opacity-70">{{ statusCounts[filter.key] }}</span>
        </button>
      </div>

      <!-- Search input -->
      <div class="relative">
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
          placeholder="Search by name or agent_id..."
          class="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-4 text-sm text-slate-900 placeholder-slate-400 transition-colors duration-200 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 sm:w-64"
        />
      </div>
    </div>

    <!-- Loading state -->
    <div v-if="loading && agents?.length === 0" class="mt-8 flex items-center justify-center">
      <svg class="h-6 w-6 animate-spin text-slate-400" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
        <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
        <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
      </svg>
      <span class="ml-2 text-sm text-slate-500">Loading agents...</span>
    </div>

    <!-- Error state -->
    <div v-else-if="error" class="mt-8 rounded-lg border border-red-200 bg-red-50 p-4">
      <p class="text-sm text-red-700">{{ error }}</p>
    </div>

    <!-- Empty state -->
    <div v-else-if="agents?.length === 0" class="mt-12 flex flex-col items-center justify-center text-center">
      <svg xmlns="http://www.w3.org/2000/svg" class="h-12 w-12 text-slate-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1">
        <path stroke-linecap="round" stroke-linejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z" />
      </svg>
      <h3 class="mt-4 text-sm font-medium text-slate-900">No agents registered</h3>
      <p class="mt-1 text-sm text-slate-500">
        Agents will appear here once they register with the Registry via MQ or REST API.
      </p>
      <button 
        @click="refresh()" 
        class="mt-4 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
      >
        Refresh List
      </button>
    </div>

    <!-- No results from filter/search -->
    <div v-else-if="filteredAgents?.length === 0" class="mt-8 text-center">
      <p class="text-sm text-slate-500">No agents match the current filters.</p>
    </div>

    <!-- Agent card grid -->
    <div v-else class="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
      <AgentCard
        v-for="agent in filteredAgents"
        :key="agent.registration_id"
        :agent="agent"
      />
    </div>

    <!-- Pagination -->
    <div v-if="totalPages() > 1" class="mt-6 flex items-center justify-between text-sm text-slate-600">
      <span>Page {{ page }} of {{ totalPages() }} &mdash; {{ total }} agents total</span>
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
            :class="p === page
              ? 'bg-slate-900 text-white border-slate-900'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'"
            class="rounded-lg border px-3 py-1.5 font-medium transition-colors cursor-pointer"
          >
            {{ p }}
          </button>
          <span
            v-else-if="p === 2 && page > 4 || p === totalPages() - 1 && page < totalPages() - 3"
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
