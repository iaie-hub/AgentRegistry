<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAgentHub } from '@/composables/useAgentHub'
import { useAuth } from '@/composables/useAuth'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import MarkdownRender from 'markstream-vue'
import 'markstream-vue/index.css'

const router = useRouter()

const {
  agents,
  total,
  page,
  pageSize,
  totalPages,
  loading,
  error,
  refresh,
  goToPage,
  removeAgent,
  toggleVisibility,
  downloadAgent,
  uploadAgent,
} = useAgentHub()

const { currentUser, hasRole } = useAuth()

const searchQuery = ref('')
const debouncedSearch = ref('')
let debounceTimer: ReturnType<typeof setTimeout> | null = null

// Direct upload modal states
const showUploadModal = ref(false)
const uploadName = ref('')
const uploadDescription = ref('')
const uploadFile = ref<File | null>(null)
const uploadFileError = ref('')
const uploadLoading = ref(false)
const uploadError = ref<string | null>(null)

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

function navigateToDetail(agentId: string) {
  router.push({ name: 'agenthub-detail', params: { id: agentId } })
}

onMounted(() => {
  refresh()
})

watch(searchQuery, (val) => {
  if (debounceTimer) clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    debouncedSearch.value = val
  }, 300)
})

onUnmounted(() => {
  if (debounceTimer) clearTimeout(debounceTimer)
})

// Filtered agents locally (or could filter server-side, but search + local filter is very responsive)
const filteredAgents = computed(() => {
  let result = agents.value

  const query = debouncedSearch.value.toLowerCase().trim()
  if (query) {
    result = result.filter(
      (a) =>
        a.name.toLowerCase().includes(query) ||
        a.description.toLowerCase().includes(query) ||
        a.uploader_name.toLowerCase().includes(query)
    )
  }

  return result
})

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



async function handleDownload(agent: any) {
  try {
    await downloadAgent(agent.id, agent.name)
  } catch (err: any) {
    alert(err.message || 'Failed to download agent')
  }
}

async function handleDelete(agent: any) {
  showCustomConfirm(
    '确认删除',
    `确定要删除 Agent "${agent.name}" 吗？此操作将永久移除该 Agent，不可恢复！`,
    async () => {
      try {
        await removeAgent(agent.id)
      } catch (err: any) {
        alert(err.message || 'Failed to delete agent')
      }
    }
  )
}

async function handleToggleVisibility(agent: any) {
  const targetVisibility = agent.visibility === 'public' ? 'private' : 'public'
  const visibilityText = targetVisibility === 'public' ? '公开 (Public)' : '私有 (Private)'
  showCustomConfirm(
    '修改可见性',
    `确定要将 Agent "${agent.name}" 的可见性修改为 ${visibilityText} 吗？`,
    async () => {
      try {
        await toggleVisibility(agent.id, agent.visibility)
      } catch (err: any) {
        alert(err.message || 'Failed to update visibility')
      }
    }
  )
}

function handleFileChange(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0] || null
  uploadFile.value = file
  uploadFileError.value = ''
  
  if (file) {
    if (!file.name.endsWith('.zip')) {
      uploadFileError.value = 'Please select a valid .zip file.'
    } else {
      // Auto fill name if name is empty
      if (!uploadName.value) {
        uploadName.value = file.name.substring(0, file.name.lastIndexOf('.')) || file.name
      }
    }
  }
}

function resetUploadForm() {
  uploadName.value = ''
  uploadDescription.value = ''
  uploadFile.value = null
  uploadFileError.value = ''
  uploadError.value = null
  showUploadModal.value = false
}

async function handleUploadSubmit() {
  if (!uploadName.value.trim()) {
    uploadError.value = 'Agent name is required.'
    return
  }
  if (!uploadFile.value) {
    uploadError.value = 'Agent ZIP package is required.'
    return
  }
  if (uploadFileError.value) {
    uploadError.value = uploadFileError.value
    return
  }

  uploadLoading.value = true
  uploadError.value = null
  try {
    await uploadAgent(uploadName.value.trim(), uploadDescription.value.trim(), uploadFile.value)
    resetUploadForm()
  } catch (err: any) {
    uploadError.value = err.message || 'Failed to upload agent.'
  } finally {
    uploadLoading.value = false
  }
}
</script>

<template>
  <div>
    <!-- Page header -->
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-2xl font-bold text-slate-900">AgentHub</h1>
        <p class="mt-1 text-sm text-slate-500">
          Upload and share your agent packages from local gateway to the registry.
        </p>
      </div>

      <div class="flex items-center gap-3">
        <!-- Direct Upload Button -->
        <button 
          @click="showUploadModal = true" 
          class="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 hover:shadow-md transition-all active:scale-95"
        >
          <svg 
            xmlns="http://www.w3.org/2000/svg" 
            class="h-4 w-4" 
            fill="none" 
            viewBox="0 0 24 24" 
            stroke="currentColor" 
            stroke-width="2"
          >
            <path stroke-linecap="round" stroke-linejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
          </svg>
          Upload Agent
        </button>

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
    </div>

    <!-- Summary + Search bar -->
    <div class="mt-6 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
      <div class="flex items-center gap-4 text-sm text-slate-600">
        <span class="font-medium">Total Shared: {{ total }}</span>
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
          placeholder="Search shared agents..."
          class="w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-4 text-sm text-slate-900 placeholder-slate-400 transition-colors duration-200 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400 sm:w-64"
        />
      </div>
    </div>

    <!-- Loading state -->
    <div v-if="loading && agents.length === 0" class="mt-8 flex items-center justify-center">
      <svg class="h-6 w-6 animate-spin text-slate-400" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
        <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
        <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
      </svg>
      <span class="ml-2 text-sm text-slate-500">Loading AgentHub...</span>
    </div>

    <!-- Error state -->
    <div v-else-if="error" class="mt-8 rounded-lg border border-red-200 bg-red-50 p-4">
      <p class="text-sm text-red-700">{{ error }}</p>
    </div>

    <!-- Empty state -->
    <div v-else-if="agents.length === 0" class="mt-12 flex flex-col items-center justify-center text-center">
      <svg xmlns="http://www.w3.org/2000/svg" class="h-12 w-12 text-slate-300" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5">
        <path stroke-linecap="round" stroke-linejoin="round" d="M12 16.5V9.75m0 0l3 3m-3-3l-3 3M6.75 19.5a4.5 4.5 0 01-1.41-8.775 5.25 5.25 0 0110.233-2.33 3 3 0 013.758 3.848A3.752 3.752 0 0118 19.5H6.75z" />
      </svg>
      <h3 class="mt-4 text-sm font-medium text-slate-900">No agents uploaded to AgentHub</h3>
      <p class="mt-1 text-sm text-slate-500 max-w-sm">
        Go to your AieClaw Gateway dashboard, click the "Upload" button on any agent card to upload it to this shared hub.
      </p>
      <button 
        @click="refresh()" 
        class="mt-4 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
      >
        Refresh List
      </button>
    </div>

    <!-- No search results -->
    <div v-else-if="filteredAgents.length === 0" class="mt-8 text-center">
      <p class="text-sm text-slate-500">No shared agents match the search query.</p>
    </div>

    <!-- AgentHub Card Grid -->
    <div v-else class="mt-6 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
      <div 
        v-for="agent in filteredAgents" 
        :key="agent.id"
        @click="navigateToDetail(agent.id)"
        class="flex flex-col rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition-all duration-200 hover:-translate-y-1 hover:shadow-md cursor-pointer"
      >
        <!-- Card Header -->
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <h3 class="text-base font-semibold text-slate-900 truncate" :title="agent.name">
              {{ agent.name }}
            </h3>
            <p class="mt-0.5 text-xs text-slate-400 truncate">Uploaded by: {{ agent.uploader_name }}</p>
          </div>

          <!-- Visibility Status Indicator & Toggle -->
          <button 
            @click.stop="handleToggleVisibility(agent)"
            :disabled="!agent.can_manage"
            class="flex-shrink-0 inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold select-none border transition-all cursor-pointer disabled:cursor-not-allowed"
            :class="agent.visibility === 'public'
              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100 disabled:hover:bg-emerald-50'
              : 'bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200 disabled:hover:bg-slate-100'"
            :title="agent.can_manage ? 'Click to toggle visibility' : 'Only uploader can change visibility'"
          >
            <!-- Lock/Unlock icon -->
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

        <!-- Description -->
        <div 
          class="description-container mt-3 flex-1 text-sm text-slate-600" 
          :title="agent.description"
        >
          <MarkdownRender :content="agent.description || 'No description provided.'" html-policy="escape" />
        </div>

        <!-- Meta Details -->
        <div class="mt-4 pt-4 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
          <span>{{ formatSize(agent.file_size) }}</span>
          <span>{{ formatDate(agent.created_at) }}</span>
        </div>

        <!-- Card Actions -->
        <div class="mt-4 flex items-center gap-2">
          <!-- Download -->
          <button 
            @click.stop="handleDownload(agent)"
            class="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800 transition-all cursor-pointer active:scale-98"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M3 17a1 1 0 011-1h12a1 1 0 110 2H4a1 1 0 01-1-1zm3.293-7.707a1 1 0 011.414 0L9 10.586V3a1 1 0 112 0v7.586l1.293-1.293a1 1 0 111.414 1.414l-3 3a1 1 0 01-1.414 0l-3-3a1 1 0 010-1.414z" clip-rule="evenodd" />
            </svg>
            Download
          </button>

          <!-- Delete -->
          <button 
            v-if="canDelete(agent.uploader_id)"
            @click.stop="handleDelete(agent)"
            class="inline-flex items-center justify-center rounded-lg border border-red-200 bg-white p-2 text-xs font-semibold text-red-600 hover:bg-red-50 hover:border-red-300 transition-all cursor-pointer active:scale-98"
            title="Delete agent package"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M9 2a1 1 0 00-.894.553L7.382 4H4a1 1 0 000 2v10a2 2 0 002 2h8a2 2 0 002-2V6a1 1 0 100-2h-3.382l-.724-1.447A1 1 0 0011 2H9zM7 8a1 1 0 012 0v6a1 1 0 11-2 0V8zm5-1a1 1 0 00-1 1v6a1 1 0 102 0V8a1 1 0 00-1-1z" clip-rule="evenodd" />
            </svg>
          </button>
        </div>
      </div>
    </div>

    <!-- Pagination -->
    <div v-if="totalPages() > 1" class="mt-8 flex items-center justify-between text-sm text-slate-600">
      <span>Page {{ page }} of {{ totalPages() }} &mdash; {{ total }} shared agents total</span>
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

    <!-- Upload Modal Dialog -->
    <div 
      v-if="showUploadModal" 
      class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm transition-all duration-300"
      @click.self="resetUploadForm"
    >
      <div 
        class="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-lg w-full overflow-hidden transition-all duration-300 transform scale-100"
      >
        <!-- Modal Header -->
        <div class="px-6 py-4 border-b border-slate-100 flex items-center justify-between bg-slate-50">
          <div>
            <h3 class="text-lg font-bold text-slate-900">Upload Agent to AgentHub</h3>
            <p class="text-xs text-slate-500 mt-0.5">Share agent packages (.zip) directly to the shared registry.</p>
          </div>
          <button 
            @click="resetUploadForm" 
            class="text-slate-400 hover:text-slate-600 transition-colors p-1 rounded-lg hover:bg-slate-100"
          >
            <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd" />
            </svg>
          </button>
        </div>

        <!-- Modal Body -->
        <form @submit.prevent="handleUploadSubmit" class="p-6 space-y-4">
          <!-- Error alert -->
          <div v-if="uploadError" class="p-3 bg-red-50 border border-red-200 rounded-xl text-sm text-red-600 flex items-start gap-2">
            <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 flex-shrink-0 text-red-500" viewBox="0 0 20 20" fill="currentColor">
              <path fill-rule="evenodd" d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7 4a1 1 0 11-2 0 1 1 0 012 0zm-1-9a1 1 0 00-1 1v4a1 1 0 102 0V6a1 1 0 00-1-1z" clip-rule="evenodd" />
            </svg>
            <span>{{ uploadError }}</span>
          </div>

          <!-- Agent Name -->
          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1">Agent Name *</label>
            <input 
              v-model="uploadName" 
              type="text" 
              placeholder="e.g. translation-helper" 
              required
              :disabled="uploadLoading"
              class="w-full rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 focus:outline-none transition-all"
            />
          </div>

          <!-- Description -->
          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1">Description</label>
            <textarea 
              v-model="uploadDescription" 
              placeholder="Provide a brief description of the agent's capabilities..." 
              :disabled="uploadLoading"
              class="w-full rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 focus:outline-none transition-all resize-none h-24"
            ></textarea>
          </div>

          <!-- File Upload -->
          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1">Agent Package (.zip) *</label>
            <div 
              class="relative flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-6 transition-all"
              :class="uploadFile 
                ? 'border-indigo-500 bg-indigo-50/20' 
                : 'border-slate-300 hover:border-indigo-500 bg-slate-50/50'"
            >
              <input 
                id="file-upload" 
                name="file-upload" 
                type="file" 
                accept=".zip" 
                required
                :disabled="uploadLoading"
                class="absolute inset-0 w-full h-full opacity-0 cursor-pointer disabled:cursor-not-allowed" 
                @change="handleFileChange" 
              />
              <svg 
                xmlns="http://www.w3.org/2000/svg" 
                class="h-10 w-10 text-slate-400 mb-2 transition-transform duration-200"
                :class="{ 'scale-110 text-indigo-500': uploadFile }"
                fill="none" 
                viewBox="0 0 24 24" 
                stroke="currentColor" 
                stroke-width="1.5"
              >
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 16.5V9.75m0 0l3 3m-3-3l-3 3M6.75 19.5a4.5 4.5 0 01-1.41-8.775 5.25 5.25 0 0110.233-2.33 3 3 0 013.758 3.848A3.752 3.752 0 0118 19.5H6.75z" />
              </svg>
              <span class="text-sm font-semibold text-indigo-600 hover:text-indigo-500">
                {{ uploadFile ? 'Replace agent package' : 'Select ZIP file' }}
              </span>
              <p class="text-xs text-slate-400 mt-1">ZIP package containing AGENTS.md, tools, and code.</p>

              <!-- Selected File Details -->
              <div v-if="uploadFile" class="mt-3 p-2 bg-white rounded-lg border border-slate-100 flex items-center gap-2 max-w-full">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 text-emerald-500 flex-shrink-0" viewBox="0 0 20 20" fill="currentColor">
                  <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd" />
                </svg>
                <span class="text-xs text-slate-600 truncate max-w-[200px]" :title="uploadFile.name">{{ uploadFile.name }}</span>
                <span class="text-xs font-semibold text-slate-400">({{ formatSize(uploadFile.size) }})</span>
              </div>

              <!-- File validation error -->
              <div v-if="uploadFileError" class="mt-2 text-xs text-red-500 font-medium">
                {{ uploadFileError }}
              </div>
            </div>
          </div>

          <!-- Modal Footer Actions -->
          <div class="pt-4 border-t border-slate-100 flex items-center justify-end gap-2">
            <button 
              type="button" 
              :disabled="uploadLoading"
              @click="resetUploadForm"
              class="px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100 rounded-xl transition-colors disabled:opacity-50"
            >
              Cancel
            </button>
            <button 
              type="submit" 
              :disabled="uploadLoading || !uploadName.trim() || !uploadFile || !!uploadFileError"
              class="px-5 py-2 text-sm font-semibold text-white bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-300 disabled:cursor-not-allowed rounded-xl shadow-sm hover:shadow transition-all flex items-center gap-2"
            >
              <svg 
                v-if="uploadLoading" 
                class="animate-spin h-4 w-4 text-white" 
                xmlns="http://www.w3.org/2000/svg" 
                fill="none" 
                viewBox="0 0 24 24"
              >
                <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
                <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
              </svg>
              {{ uploadLoading ? 'Uploading...' : 'Upload & Share' }}
            </button>
          </div>
        </form>
      </div>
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
.description-container {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  text-overflow: ellipsis;
  height: 63px;
}

.description-container :deep(.markstream-vue) {
  font-size: 0.875rem;
  line-height: 1.5;
  color: #475569;
  display: inline;
}

.description-container :deep(.markstream-vue p) {
  margin: 0;
  display: inline;
}

.description-container :deep(.markstream-vue h1),
.description-container :deep(.markstream-vue h2),
.description-container :deep(.markstream-vue h3),
.description-container :deep(.markstream-vue h4),
.description-container :deep(.markstream-vue h5),
.description-container :deep(.markstream-vue h6) {
  font-size: 0.875rem;
  font-weight: 600;
  margin: 0 0 0.25rem;
  color: #1e293b;
  display: inline;
}

.description-container :deep(.markstream-vue ul),
.description-container :deep(.markstream-vue ol) {
  padding-left: 1.25rem;
  margin: 0;
  display: inline;
}

.description-container :deep(.markstream-vue code) {
  font-size: 0.8rem;
  background: #f1f5f9;
  padding: 0.125rem 0.375rem;
  border-radius: 0.25rem;
}

.description-container :deep(.markstream-vue pre),
.description-container :deep(.markstream-vue hr),
.description-container :deep(.markstream-vue br) {
  display: none;
}

.description-container :deep(.markstream-vue a) {
  color: #4f46e5;
  text-decoration: underline;
}

.description-container :deep(.markstream-vue blockquote) {
  border-left: 3px solid #e2e8f0;
  padding-left: 0.75rem;
  color: #64748b;
  margin: 0;
  display: inline;
}
</style>
