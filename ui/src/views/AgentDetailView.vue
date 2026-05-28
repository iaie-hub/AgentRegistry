<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchAgent, updatePermissions } from '../api/registry'
import type { AgentRecord } from '../types/agent'
import PermissionToggle from '../components/PermissionToggle.vue'
import AgentDescriptionDrawer from '../components/AgentDescriptionDrawer.vue'
import MarkdownRender from 'markstream-vue'
import 'markstream-vue/index.css'

const route = useRoute()
const router = useRouter()

const agent = ref<AgentRecord | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)

const agentId = computed(() => route.params.id as string)

async function loadAgent() {
  try {
    loading.value = true
    error.value = null
    agent.value = await fetchAgent(agentId.value)
  } catch (e: unknown) {
    error.value = e instanceof Error ? e.message : 'Agent not found'
  } finally {
    loading.value = false
  }
}

const uptime = ref('')
let uptimeInterval: ReturnType<typeof setInterval> | null = null

function computeUptime() {
  if (!agent.value) return
  const registered = new Date(agent.value.registered_at).getTime()
  const now = Date.now()
  const diff = Math.max(0, now - registered)
  const seconds = Math.floor(diff / 1000)
  const minutes = Math.floor(seconds / 60)
  const hours = Math.floor(minutes / 60)
  const days = Math.floor(hours / 24)

  if (days > 0) {
    uptime.value = `${days}d ${hours % 24}h ${minutes % 60}m`
  } else if (hours > 0) {
    uptime.value = `${hours}h ${minutes % 60}m ${seconds % 60}s`
  } else if (minutes > 0) {
    uptime.value = `${minutes}m ${seconds % 60}s`
  } else {
    uptime.value = `${seconds}s`
  }
}

function navigateToSkillFilter(skill: string) {
  router.push({ path: '/agents', query: { skills: skill } })
}

async function onPermissionChange(key: string, value: boolean) {
  if (!agent.value) return
  try {
    await updatePermissions(agent.value.card.agent_id, { [key]: value })
  } catch (e) {
    // Revert on failure
    if (agent.value) {
      (agent.value.permissions as any)[key] = !value
    }
  }
}

const isDrawerOpen = ref(false)
const descriptionClamped = ref(false)
const descriptionRef = ref<HTMLElement | null>(null)

let mutationObserver: MutationObserver | null = null

function checkDescriptionClamped() {
  const el = descriptionRef.value
  if (el) {
    const target = el.firstElementChild || el
    descriptionClamped.value = target.scrollHeight > target.clientHeight
  }
}

function setupMutationObserver(el: HTMLElement) {
  if (mutationObserver) {
    mutationObserver.disconnect()
  }
  mutationObserver = new MutationObserver(() => {
    checkDescriptionClamped()
  })
  mutationObserver.observe(el, { childList: true, subtree: true, characterData: true })
}

const statusColor = computed(() => {
  if (!agent.value) return 'bg-gray-400'
  switch (agent.value.card.status) {
    case 'online': return 'bg-green-500'
    case 'idle': return 'bg-blue-500'
    case 'busy': return 'bg-orange-500'
    case 'offline': return 'bg-gray-400'
    default: return 'bg-gray-400'
  }
})

const cpuPercent = computed(() => {
  if (!agent.value?.load) return 0
  return Math.round(agent.value.load.cpu * 100)
})

const memoryPercent = computed(() => {
  if (!agent.value?.load) return 0
  return Math.round(agent.value.load.memory * 100)
})

onMounted(async () => {
  await loadAgent()
  computeUptime()
  uptimeInterval = setInterval(computeUptime, 1000)
})

watch(agent, () => {
  if (agent.value) {
    nextTick(() => {
      if (descriptionRef.value) {
        setupMutationObserver(descriptionRef.value)
        // Also check immediately and after a short delay to catch late renders
        checkDescriptionClamped()
        setTimeout(checkDescriptionClamped, 150)
      }
    })
  }
})

onUnmounted(() => {
  if (uptimeInterval) clearInterval(uptimeInterval)
  if (mutationObserver) mutationObserver.disconnect()
})
</script>

<template>
  <div class="max-w-5xl mx-auto">
    <!-- Back to List -->
    <router-link
      to="/agents"
      class="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 transition-colors duration-200 mb-6 cursor-pointer"
    >
      <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M19 12H5" />
        <path d="M12 19l-7-7 7-7" />
      </svg>
      Back to List
    </router-link>

    <!-- Loading State -->
    <div v-if="loading" class="flex items-center justify-center py-20">
      <div class="flex items-center gap-3 text-slate-500">
        <svg class="w-5 h-5 animate-spin" viewBox="0 0 24 24" fill="none">
          <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" />
          <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
        </svg>
        <span>Loading agent details...</span>
      </div>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="rounded-lg border border-red-200 bg-red-50 p-6 text-center">
      <svg class="w-10 h-10 mx-auto text-red-400 mb-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="10" />
        <line x1="12" y1="8" x2="12" y2="12" />
        <line x1="12" y1="16" x2="12.01" y2="16" />
      </svg>
      <p class="text-red-700 font-medium">Failed to load agent</p>
      <p class="text-red-600 text-sm mt-1">{{ error }}</p>
      <button
        class="mt-4 px-4 py-2 text-sm font-medium text-red-700 bg-red-100 rounded-md hover:bg-red-200 transition-colors duration-200 cursor-pointer"
        @click="loadAgent"
      >
        Retry
      </button>
    </div>

    <!-- Agent Detail Content -->
    <div v-else-if="agent" class="space-y-6">
      <!-- Header -->
      <div class="flex items-start gap-4">
        <div class="flex-1">
          <div class="flex items-center gap-3">
            <h1 class="text-2xl font-bold text-slate-900">{{ agent.card.name }}</h1>
            <span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium capitalize" :class="[statusColor, 'text-white']">
              <span class="w-1.5 h-1.5 rounded-full bg-white/80"></span>
              {{ agent.card.status }}
            </span>
          </div>
          <div class="mt-1">
            <div
              ref="descriptionRef"
              class="description-content text-slate-600 text-sm leading-relaxed overflow-hidden line-clamp-3"
            >
              <MarkdownRender :content="agent.card.description" html-policy="escape" />
            </div>
            <button
              v-if="descriptionClamped"
              class="mt-1 text-sm text-indigo-600 hover:text-indigo-800 font-medium transition-colors duration-200 cursor-pointer"
              @click="isDrawerOpen = true"
            >
              展开更多
            </button>
          </div>
        </div>
        <!-- Test Button -->
        <router-link
          :to="{ name: 'agent-test', params: { id: agentId } }"
          class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium text-slate-600 border border-slate-300 bg-white hover:bg-slate-50 hover:border-slate-400 hover:text-slate-800 transition-all duration-150 cursor-pointer shrink-0"
        >
          <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <polygon points="5 3 19 12 5 21 5 3" />
          </svg>
          Test
        </router-link>
      </div>

      <!-- Agent Info Section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-5 h-5 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="3" width="18" height="18" rx="2" />
            <path d="M9 9h6v6H9z" />
          </svg>
          Agent Info
        </h2>
        <dl class="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-3 text-sm">
          <div>
            <dt class="text-slate-500">Agent ID</dt>
            <dd class="font-mono text-slate-900">{{ agent.card.agent_id }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Version</dt>
            <dd class="text-slate-900">{{ agent.card.version }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">URL</dt>
            <dd class="text-slate-900 break-all">{{ agent.card.url }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Transport</dt>
            <dd class="text-slate-900 uppercase">{{ agent.card.transport }}</dd>
          </div>
          <div v-if="agent.card.endpoint">
            <dt class="text-slate-500">Endpoint</dt>
            <dd class="text-slate-900 break-all">{{ agent.card.endpoint }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">MAC Address</dt>
            <dd class="font-mono text-slate-900">{{ agent.card.mac }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">IP Address</dt>
            <dd class="font-mono text-slate-900">{{ agent.card.ip || '—' }}</dd>
          </div>
        </dl>

        <!-- Capabilities -->
        <div class="mt-5 pt-4 border-t border-slate-100">
          <h3 class="text-sm font-medium text-slate-700 mb-2">Capabilities</h3>
          <div class="flex flex-wrap gap-2">
            <span
              v-for="(enabled, key) in agent.card.capabilities"
              :key="key"
              class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium"
              :class="enabled ? 'bg-green-50 text-green-700 border border-green-200' : 'bg-slate-50 text-slate-400 border border-slate-200'"
            >
              <svg v-if="enabled" class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="20 6 9 17 4 12" />
              </svg>
              <svg v-else class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                <line x1="18" y1="6" x2="6" y2="18" />
                <line x1="6" y1="6" x2="18" y2="18" />
              </svg>
              {{ key }}
            </span>
          </div>
        </div>
      </section>

      <!-- Registry Metadata Section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-5 h-5 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z" />
            <polyline points="14 2 14 8 20 8" />
            <line x1="16" y1="13" x2="8" y2="13" />
            <line x1="16" y1="17" x2="8" y2="17" />
          </svg>
          Registry Metadata
        </h2>
        <dl class="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-3 text-sm">
          <div>
            <dt class="text-slate-500">Registration ID</dt>
            <dd class="font-mono text-slate-900">{{ agent.registration_id }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Registered At</dt>
            <dd class="text-slate-900">{{ new Date(agent.registered_at).toLocaleString() }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Last Seen</dt>
            <dd class="text-slate-900">{{ new Date(agent.last_seen).toLocaleString() }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">TTL</dt>
            <dd class="text-slate-900">{{ agent.ttl }}ms</dd>
          </div>
        </dl>
      </section>

      <!-- Topics Section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-5 h-5 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
          </svg>
          Topics
        </h2>
        <dl class="space-y-3 text-sm">
          <div>
            <dt class="text-slate-500">Unicast</dt>
            <dd class="font-mono text-slate-900 bg-slate-50 px-3 py-1.5 rounded mt-0.5">{{ agent.topics.unicast }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Multicast</dt>
            <dd class="mt-0.5 space-y-1">
              <div
                v-for="topic in agent.topics.multicast"
                :key="topic"
                class="font-mono text-slate-900 bg-slate-50 px-3 py-1.5 rounded"
              >
                {{ topic }}
              </div>
              <div v-if="agent.topics.multicast.length === 0" class="text-slate-400 italic">None assigned</div>
            </dd>
          </div>
          <div>
            <dt class="text-slate-500">Broadcast</dt>
            <dd class="font-mono text-slate-900 bg-slate-50 px-3 py-1.5 rounded mt-0.5">{{ agent.topics.broadcast }}</dd>
          </div>
        </dl>
      </section>

      <!-- Skills Section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-5 h-5 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
          </svg>
          Skills
        </h2>
        <div v-if="agent.card.skills.length === 0" class="text-sm text-slate-400 italic">No skills registered</div>
        <div v-else class="space-y-4">
          <div
            v-for="skill in agent.card.skills"
            :key="skill.id"
            class="border border-slate-100 rounded-md p-3"
          >
            <div class="flex items-center justify-between">
              <h4 class="text-sm font-medium text-slate-900">{{ skill.name }}</h4>
              <span class="text-xs text-slate-400 font-mono">{{ skill.id }}</span>
            </div>
            <p class="text-xs text-slate-600 mt-1">{{ skill.description }}</p>
            <div class="flex flex-wrap gap-1.5 mt-2">
              <button
                v-for="tag in skill.tags"
                :key="tag"
                class="px-2 py-0.5 rounded-full text-xs font-medium bg-indigo-50 text-indigo-700 border border-indigo-200 hover:bg-indigo-100 transition-colors duration-200 cursor-pointer"
                @click="navigateToSkillFilter(tag)"
              >
                {{ tag }}
              </button>
            </div>
          </div>
        </div>
      </section>

      <!-- Load Section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-5 h-5 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="1" y="4" width="22" height="16" rx="2" ry="2" />
            <line x1="1" y1="10" x2="23" y2="10" />
          </svg>
          Load
        </h2>
        <div v-if="!agent.load" class="text-sm text-slate-400 italic">No load data available</div>
        <div v-else class="space-y-4">
          <!-- CPU -->
          <div>
            <div class="flex items-center justify-between text-sm mb-1">
              <span class="text-slate-600">CPU</span>
              <span class="font-medium text-slate-900">{{ cpuPercent }}%</span>
            </div>
            <div class="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
              <div
                class="h-full rounded-full transition-all duration-500"
                :class="cpuPercent > 80 ? 'bg-red-500' : cpuPercent > 60 ? 'bg-orange-500' : 'bg-green-500'"
                :style="{ width: cpuPercent + '%' }"
              ></div>
            </div>
          </div>
          <!-- Memory -->
          <div>
            <div class="flex items-center justify-between text-sm mb-1">
              <span class="text-slate-600">Memory</span>
              <span class="font-medium text-slate-900">{{ memoryPercent }}%</span>
            </div>
            <div class="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
              <div
                class="h-full rounded-full transition-all duration-500"
                :class="memoryPercent > 80 ? 'bg-red-500' : memoryPercent > 60 ? 'bg-orange-500' : 'bg-blue-500'"
                :style="{ width: memoryPercent + '%' }"
              ></div>
            </div>
          </div>
          <!-- Active Tasks -->
          <div class="flex items-center justify-between text-sm pt-2 border-t border-slate-100">
            <span class="text-slate-600">Active Tasks</span>
            <span class="font-medium text-slate-900">{{ agent.load.active_task_count }}</span>
          </div>
        </div>
      </section>

      <!-- Statistics Section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-5 h-5 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <line x1="18" y1="20" x2="18" y2="10" />
            <line x1="12" y1="20" x2="12" y2="4" />
            <line x1="6" y1="20" x2="6" y2="14" />
          </svg>
          Statistics
        </h2>
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-4">
          <div class="text-center p-3 bg-slate-50 rounded-lg">
            <div class="text-lg font-bold text-slate-900">{{ uptime || '—' }}</div>
            <div class="text-xs text-slate-500 mt-0.5">Uptime</div>
          </div>
          <div class="text-center p-3 bg-slate-50 rounded-lg">
            <div class="text-lg font-bold text-slate-900">—</div>
            <div class="text-xs text-slate-500 mt-0.5">Heartbeats</div>
          </div>
          <div class="text-center p-3 bg-slate-50 rounded-lg">
            <div class="text-lg font-bold text-slate-900">0</div>
            <div class="text-xs text-slate-500 mt-0.5">Active Discussions</div>
          </div>
          <div class="text-center p-3 bg-slate-50 rounded-lg">
            <div class="text-lg font-bold text-slate-900">0</div>
            <div class="text-xs text-slate-500 mt-0.5">Active Coworks</div>
          </div>
        </div>
      </section>

      <!-- Permissions Section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-lg font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-5 h-5 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
            <path d="M7 11V7a5 5 0 0110 0v4" />
          </svg>
          Permissions
        </h2>
        <div class="divide-y divide-slate-100">
          <PermissionToggle
            v-model="agent.permissions.allow_create_cowork"
            label="Allow Create Cowork"
            description="Allow this agent to create collaboration sessions"
            @update:modelValue="onPermissionChange('allow_create_cowork', $event)"
          />
        </div>
      </section>
    </div>

    <!-- Drawer Component -->
    <AgentDescriptionDrawer
      v-if="agent"
      :is-open="isDrawerOpen"
      :agent-name="agent.card.name"
      :description="agent.card.description"
      @close="isDrawerOpen = false"
    />
  </div>
</template>

<style scoped>
.description-content.line-clamp-3 {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  /* autoprefixer: ignore next */
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.description-content.line-clamp-3 :deep(.markstream-vue) {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  /* autoprefixer: ignore next */
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.description-content :deep(.markstream-vue) {
  font-size: 0.875rem;
  line-height: 1.625;
  color: #475569;
}

.description-content :deep(.markstream-vue p) {
  margin: 0.25rem 0;
}

.description-content :deep(.markstream-vue h1),
.description-content :deep(.markstream-vue h2),
.description-content :deep(.markstream-vue h3),
.description-content :deep(.markstream-vue h4),
.description-content :deep(.markstream-vue h5),
.description-content :deep(.markstream-vue h6) {
  font-size: 0.875rem;
  font-weight: 600;
  margin: 0.5rem 0 0.25rem;
  color: #1e293b;
}

.description-content :deep(.markstream-vue ul),
.description-content :deep(.markstream-vue ol) {
  padding-left: 1.25rem;
  margin: 0.25rem 0;
}

.description-content :deep(.markstream-vue code) {
  font-size: 0.8rem;
  background: #f1f5f9;
  padding: 0.125rem 0.375rem;
  border-radius: 0.25rem;
}

.description-content :deep(.markstream-vue pre) {
  margin: 0.5rem 0;
  border-radius: 0.375rem;
  overflow-x: auto;
}

.description-content :deep(.markstream-vue a) {
  color: #4f46e5;
  text-decoration: underline;
}

.description-content :deep(.markstream-vue blockquote) {
  border-left: 3px solid #e2e8f0;
  padding-left: 0.75rem;
  color: #64748b;
  margin: 0.5rem 0;
}
</style>
