<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  fetchClawhubAgent,
  deleteClawhubAgent,
  updateClawhubAgentVisibility,
  downloadClawhubAgent,
  type ClawhubAgent
} from '@/api/agenthub'
import { useAuth } from '@/composables/useAuth'
import MarkdownRender from 'markstream-vue'
import 'markstream-vue/index.css'
import ConfirmDialog from '@/components/ConfirmDialog.vue'

const route = useRoute()
const router = useRouter()
const { currentUser, hasRole } = useAuth()

const agent = ref<ClawhubAgent | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const isDescExpanded = ref(false)

// Custom Confirm Modal States
const showConfirmModal = ref(false)
const confirmTitle = ref('')
const confirmMessage = ref('')
const confirmCallback = ref<(() => void) | null>(null)

function showCustomConfirm(title: string, message: string, onConfirm: () => void) {
  confirmTitle.value = title
  confirmMessage.value = message
  confirmCallback.value = onConfirm
  showConfirmModal.value = true
}

function handleConfirmAction() {
  if (confirmCallback.value) {
    confirmCallback.value()
  }
  showConfirmModal.value = false
  confirmCallback.value = null
}

function handleCancelAction() {
  showConfirmModal.value = false
  confirmCallback.value = null
}

const agentId = computed(() => route.params.id as string)

async function loadAgent() {
  try {
    loading.value = true
    error.value = null
    agent.value = await fetchClawhubAgent(agentId.value)
  } catch (e: unknown) {
    error.value = e instanceof Error ? e.message : 'Shared agent not found'
  } finally {
    loading.value = false
  }
}

function formatSize(bytes: number): string {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i]
}

function formatDate(isoStr: string): string {
  try {
    return new Date(isoStr).toLocaleString()
  } catch (e) {
    return isoStr
  }
}

function canDelete(uploaderId: string): boolean {
  if (!currentUser.value) return false
  return hasRole('admin') || currentUser.value.sub === uploaderId
}

function canToggleVisibility(uploaderId: string): boolean {
  if (!currentUser.value) return false
  return hasRole('admin') || currentUser.value.sub === uploaderId
}

async function handleDownload() {
  if (!agent.value) return
  try {
    await downloadClawhubAgent(agent.value.id, agent.value.name)
  } catch (err: any) {
    alert(err.message || 'Failed to download agent package')
  }
}

async function handleDelete() {
  if (!agent.value) return
  const agentName = agent.value.name
  const agentId = agent.value.id
  showCustomConfirm(
    '确认删除',
    `确定要删除 Agent "${agentName}" 吗？此操作将永久移除该 Agent，不可恢复！`,
    async () => {
      try {
        await deleteClawhubAgent(agentId)
        router.push('/agenthub')
      } catch (err: any) {
        alert(err.message || 'Failed to delete agent')
      }
    }
  )
}

async function handleToggleVisibility() {
  if (!agent.value) return
  const nextVisibility = agent.value.visibility === 'public' ? 'private' : 'public'
  const visibilityText = nextVisibility === 'public' ? '公开 (Public)' : '私有 (Private)'
  const agentName = agent.value.name
  const agentId = agent.value.id
  showCustomConfirm(
    '修改可见性',
    `确定要将 Agent "${agentName}" 的可见性修改为 ${visibilityText} 吗？`,
    async () => {
      try {
        const response = await updateClawhubAgentVisibility(agentId, nextVisibility)
        if (response.success && response.agent) {
          agent.value = response.agent
        }
      } catch (err: any) {
        alert(err.message || 'Failed to update visibility')
      }
    }
  )
}

onMounted(() => {
  loadAgent()
})
</script>

<template>
  <div class="max-w-4xl mx-auto">
    <!-- Back to List -->
    <router-link
      to="/agenthub"
      class="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 transition-colors duration-200 mb-6 cursor-pointer"
    >
      <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M19 12H5" />
        <path d="M12 19l-7-7 7-7" />
      </svg>
      Back to AgentHub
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
    <div v-else-if="error" class="rounded-2xl border border-red-200 bg-red-50 p-6 text-center">
      <svg class="w-10 h-10 mx-auto text-red-400 mb-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="10" />
        <line x1="12" y1="8" x2="12" y2="12" />
        <line x1="12" y1="16" x2="12.01" y2="16" />
      </svg>
      <p class="text-red-700 font-medium">Failed to load agent</p>
      <p class="text-red-600 text-sm mt-1">{{ error }}</p>
      <button
        class="mt-4 px-4 py-2 text-sm font-medium text-red-700 bg-red-100 rounded-xl hover:bg-red-200 transition-colors duration-200 cursor-pointer"
        @click="loadAgent"
      >
        Retry
      </button>
    </div>

    <!-- Content -->
    <div v-else-if="agent" class="space-y-6">
      <!-- Title Card -->
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-6 bg-white border border-slate-200 rounded-2xl shadow-sm">
        <div class="space-y-1.5 min-w-0">
          <div class="flex items-center gap-3 flex-wrap">
            <h1 class="text-2xl font-bold text-slate-900 truncate" :title="agent.name">{{ agent.name }}</h1>
            
            <!-- Visibility Button Toggle -->
            <button
              @click="handleToggleVisibility"
              :disabled="!canToggleVisibility(agent.uploader_id)"
              class="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold select-none border transition-all cursor-pointer disabled:cursor-not-allowed"
              :class="agent.visibility === 'public'
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100 disabled:hover:bg-emerald-50'
                : 'bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200 disabled:hover:bg-slate-100'"
              :title="canToggleVisibility(agent.uploader_id) ? 'Click to toggle visibility' : 'Only uploader can change visibility'"
            >
              <svg 
                v-if="agent.visibility === 'private'" 
                xmlns="http://www.w3.org/2000/svg" 
                class="h-3 w-3" 
                viewBox="0 0 20 20" 
                fill="currentColor"
              >
                <path fill-rule="evenodd" d="M5 9V7a5 5 0 0110 0v2a2 2 0 012 2v5a2 2 0 01-2 2H5a2 2 0 01-2-2v-5a2 2 0 012-2zm8-2v2H7V7a3 3 0 016 0z" clip-rule="evenodd" />
              </svg>
              <svg 
                v-else 
                xmlns="http://www.w3.org/2000/svg" 
                class="h-3 w-3" 
                viewBox="0 0 20 20" 
                fill="currentColor"
              >
                <path d="M10 2a5 5 0 00-5 5v2a2 2 0 00-2 2v5a2 2 0 002 2h10a2 2 0 002-2v-5a2 2 0 00-2-2H9V7a1 1 0 012 0v2h2V7a5 5 0 00-5-5z" />
              </svg>
              {{ agent.visibility === 'public' ? 'Public' : 'Private' }}
            </button>
          </div>
          <p class="text-sm text-slate-500">
            Uploaded by <span class="font-medium text-slate-800">{{ agent.uploader_name }}</span>
          </p>
        </div>

        <div class="flex items-center gap-2">
          <!-- Download -->
          <button
            @click="handleDownload"
            class="inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-xl text-sm font-semibold transition-all shadow-sm hover:shadow active:scale-98 cursor-pointer"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M3 17a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zm3.293-7.707a1 1 0 011.414 0L9 10.586V3a1 1 0 112 0v7.586l1.293-1.293a1 1 0 111.414 1.414l-3 3a1 1 0 01-1.414 0l-3-3a1 1 0 010-1.414z" clip-rule="evenodd" />
            </svg>
            Download ZIP
          </button>
          
          <!-- Delete -->
          <button
            v-if="canDelete(agent.uploader_id)"
            @click="handleDelete"
            class="inline-flex items-center justify-center p-2 text-red-600 hover:bg-red-50 border border-red-200 hover:border-red-300 rounded-xl transition-all cursor-pointer active:scale-98"
            title="Delete agent package"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M9 2a1 1 0 00-.894.553L7.382 4H4a1 1 0 000 2v10a2 2 0 002 2h8a2 2 0 002-2V6a1 1 0 100-2h-3.382l-.724-1.447A1 1 0 0011 2H9zM7 8a1 1 0 012 0v6a1 1 0 11-2 0V8zm5-1a1 1 0 00-1 1v6a1 1 0 102 0V8a1 1 0 00-1-1z" clip-rule="evenodd" />
            </svg>
          </button>
        </div>
      </div>

      <!-- Metadata Grid Block -->
      <section class="p-6 bg-white border border-slate-200 rounded-2xl shadow-sm space-y-4">
        <h2 class="text-lg font-semibold text-slate-900">Package Information</h2>
        
        <dl class="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-4 text-sm">
          <div>
            <dt class="text-slate-500 font-medium">Agent ID</dt>
            <dd class="font-mono text-slate-900 break-all text-xs bg-slate-50 border border-slate-100 p-2 rounded-xl mt-1 select-all font-semibold">{{ agent.id }}</dd>
          </div>
          <div>
            <dt class="text-slate-500 font-medium">Package Size</dt>
            <dd class="text-slate-900 font-semibold mt-1 bg-slate-50 border border-slate-100 p-2 rounded-xl text-xs inline-block">{{ formatSize(agent.file_size) }}</dd>
          </div>
          <div class="sm:col-span-2">
            <dt class="text-slate-500 font-medium">Storage Path</dt>
            <dd class="font-mono text-slate-600 break-all text-xs mt-1 bg-slate-50 border border-slate-100 p-2.5 rounded-xl">{{ agent.file_path }}</dd>
          </div>
          <div>
            <dt class="text-slate-500 font-medium">Created At</dt>
            <dd class="text-slate-900 mt-1">{{ formatDate(agent.created_at) }}</dd>
          </div>
          <div>
            <dt class="text-slate-500 font-medium">Updated At</dt>
            <dd class="text-slate-900 mt-1">{{ formatDate(agent.updated_at) }}</dd>
          </div>
        </dl>
      </section>

      <!-- Description Block -->
      <section class="p-6 bg-white border border-slate-200 rounded-2xl shadow-sm space-y-3">
        <h2 class="text-lg font-semibold text-slate-900">Description</h2>
        <div class="relative bg-slate-50 border border-slate-100 rounded-xl p-4">
          <div 
            class="description-content text-sm text-slate-600 leading-relaxed break-words transition-all duration-300"
            :class="{ 'max-h-24 overflow-hidden relative': !isDescExpanded }"
          >
            <MarkdownRender :content="agent.description || 'No description provided.'" html-policy="escape" />
            
            <!-- Bottom fade overlay when collapsed -->
            <div 
              v-if="!isDescExpanded && agent.description && agent.description.length > 200" 
              class="absolute bottom-0 inset-x-0 h-10 bg-gradient-to-t from-slate-50 to-transparent pointer-events-none"
            ></div>
          </div>

          <!-- Toggle Expand Button -->
          <div 
            v-if="agent.description && agent.description.length > 200" 
            class="mt-3 text-center"
          >
            <button 
              type="button"
              @click="isDescExpanded = !isDescExpanded"
              class="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-800 transition-colors cursor-pointer"
            >
              <span>{{ isDescExpanded ? '收起' : '展开' }}</span>
              <svg 
                xmlns="http://www.w3.org/2000/svg" 
                class="h-3.5 w-3.5 transform transition-transform duration-200" 
                :class="{ 'rotate-180': isDescExpanded }"
                viewBox="0 0 20 20" 
                fill="currentColor"
              >
                <path fill-rule="evenodd" d="M5.293 7.293a1 1 0 011.414 0L10 10.586l3.293-3.293a1 1 0 111.414 1.414l-4 4a1 1 0 01-1.414 0l-4-4a1 1 0 010-1.414z" clip-rule="evenodd" />
              </svg>
            </button>
          </div>
        </div>
      </section>
    </div>

    <!-- Reusable Custom Confirm Dialog -->
    <ConfirmDialog
      :is-open="showConfirmModal"
      :title="confirmTitle"
      :message="confirmMessage"
      @confirm="handleConfirmAction"
      @cancel="handleCancelAction"
    />
  </div>
</template>

<style scoped>
.description-content.max-h-24 {
  max-height: 6rem;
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
