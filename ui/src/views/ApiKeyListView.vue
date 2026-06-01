<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { api } from '@/api/auth'

interface ApiKey {
  id: string
  name: string
  key_masked: string
  created_at: string
  last_used_at: string | null
}

interface NewApiKeyResponse {
  id: string
  name: string
  key_value: string
  created_at: string
  last_used_at: string | null
}

// State variables
const apiKeys = ref<ApiKey[]>([])
const loading = ref(false)
const error = ref<string | null>(null)

// Modals and Forms
const showCreateModal = ref(false)
const keyName = ref('')
const createdKey = ref<NewApiKeyResponse | null>(null)
const isCopied = ref(false)

const showResetModal = ref(false)
const showDeleteModal = ref(false)
const selectedKey = ref<ApiKey | null>(null)

// Toast alerts
const toasts = ref<{ id: number; message: string; type: 'success' | 'error' }[]>([])
let toastIdCounter = 0

function showToast(message: string, type: 'success' | 'error' = 'success') {
  const id = toastIdCounter++
  toasts.value.push({ id, message, type })
  setTimeout(() => {
    toasts.value = toasts.value.filter(t => t.id !== id)
  }, 3000)
}

// Fetch list
async function fetchApiKeys() {
  loading.value = true
  error.value = null
  try {
    const { data } = await api.get<{ success: boolean; keys: ApiKey[] }>('/api-keys')
    if (data.success) {
      apiKeys.value = data.keys
    }
  } catch (err: any) {
    error.value = err.message || 'Failed to fetch API keys'
    showToast(error.value || 'Error loading keys', 'error')
  } finally {
    loading.value = false
  }
}

// Create workflow
async function handleCreateKey() {
  if (!keyName.value.trim()) return
  try {
    const { data } = await api.post<{ success: boolean; key: NewApiKeyResponse }>('/api-keys', {
      name: keyName.value.trim()
    })
    if (data.success) {
      createdKey.value = data.key
      keyName.value = ''
      showToast('API Key created successfully!')
      await fetchApiKeys()
    }
  } catch (err: any) {
    showToast(err.message || 'Failed to create API key', 'error')
  }
}

// Copy to clipboard with active feedback (supports secure and insecure contexts)
function copyToClipboard(text: string) {
  const triggerFeedback = () => {
    isCopied.value = true
    showToast('API Key copied to clipboard!')
    setTimeout(() => {
      isCopied.value = false
    }, 2000)
  }

  // 1. Try modern Clipboard API if available and context is secure
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text)
      .then(triggerFeedback)
      .catch(() => {
        fallbackCopy(text)
      })
  } else {
    // 2. Fallback for non-secure HTTP context
    fallbackCopy(text)
  }

  function fallbackCopy(val: string) {
    try {
      const textArea = document.createElement('textarea')
      textArea.value = val
      // Keep offscreen
      textArea.style.position = 'fixed'
      textArea.style.top = '0'
      textArea.style.left = '0'
      textArea.style.opacity = '0'
      document.body.appendChild(textArea)
      textArea.focus()
      textArea.select()
      const successful = document.execCommand('copy')
      document.body.removeChild(textArea)
      if (successful) {
        triggerFeedback()
      } else {
        showToast('Failed to copy to clipboard', 'error')
      }
    } catch (err) {
      showToast('Failed to copy to clipboard', 'error')
    }
  }
}


function closeCreateModal() {
  showCreateModal.value = false
  createdKey.value = null
}

// Delete workflow
function openDeleteModal(key: ApiKey) {
  selectedKey.value = key
  showDeleteModal.value = true
}

async function submitDelete() {
  if (!selectedKey.value) return
  try {
    const { data } = await api.delete(`/api-keys/${selectedKey.value.id}`)
    if (data.success) {
      showToast('API Key deleted successfully!')
      showDeleteModal.value = false
      selectedKey.value = null
      await fetchApiKeys()
    }
  } catch (err: any) {
    showToast(err.message || 'Failed to delete API Key', 'error')
  }
}

// Reset workflow
function openResetModal(key: ApiKey) {
  selectedKey.value = key
  showResetModal.value = true
}

async function submitReset() {
  if (!selectedKey.value) return
  try {
    const { data } = await api.post<{ success: boolean; key: NewApiKeyResponse }>(`/api-keys/${selectedKey.value.id}/reset`)
    if (data.success) {
      createdKey.value = data.key
      showResetModal.value = false
      showToast('API Key has been reset!')
      showCreateModal.value = true // Open show modal to let them copy the newly reset key value
      await fetchApiKeys()
    }
  } catch (err: any) {
    showToast(err.message || 'Failed to reset API Key', 'error')
  }
}

// Helpers
function formatDate(iso: string): string {
  if (!iso) return 'Never'
  const d = new Date(iso)
  return d.toLocaleString('en-US', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

onMounted(() => {
  fetchApiKeys()
})
</script>

<template>
  <div class="space-y-6">
    <!-- Page Header Card with Sleek Glassmorphism look -->
    <div class="rounded-lg border border-slate-200 bg-white p-6 shadow-sm flex flex-col md:flex-row md:items-center md:justify-between gap-4">
      <div>
        <h1 class="text-xl font-bold text-slate-900 flex items-center gap-2">
          <svg class="h-6 w-6 text-indigo-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
            <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z" />
          </svg>
          API Keys
        </h1>
        <p class="mt-1 text-sm text-slate-500">
          Manage secure API access keys for integrations. API Key calls will inherit your user permissions.
        </p>
      </div>
      <button
        @click="showCreateModal = true"
        class="inline-flex items-center gap-2 rounded-md bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 transition-colors cursor-pointer"
      >
        <svg class="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path stroke-linecap="round" stroke-linejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
        </svg>
        Create Key
      </button>
    </div>

    <!-- main keys list -->
    <div class="rounded-lg border border-slate-200 bg-white overflow-hidden shadow-sm">
      <div class="flex items-center justify-between px-6 py-4 border-b border-slate-200 bg-slate-50/50">
        <h2 class="text-sm font-semibold text-slate-900">Active Access Keys</h2>
        <button
          @click="fetchApiKeys"
          :disabled="loading"
          class="inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer disabled:opacity-50"
        >
          <svg
            class="h-4 w-4 text-slate-500"
            :class="{ 'animate-spin': loading }"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
          Refresh List
        </button>
      </div>

      <!-- list container -->
      <div class="min-h-[200px]">
        <!-- Loading -->
        <div v-if="loading && apiKeys.length === 0" class="flex flex-col items-center justify-center py-16 gap-3">
          <svg class="h-8 w-8 animate-spin text-indigo-500" viewBox="0 0 24 24" fill="none">
            <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
            <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
          </svg>
          <span class="text-sm text-slate-500">Loading your keys...</span>
        </div>

        <!-- Error -->
        <div v-else-if="error && apiKeys.length === 0" class="p-8 text-center">
          <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-red-100 text-red-600 mb-3">
            <svg class="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
          </div>
          <p class="text-sm font-semibold text-slate-900">Failed to load API keys</p>
          <p class="text-xs text-slate-500 mt-1">{{ error }}</p>
          <button @click="fetchApiKeys" class="mt-4 text-xs font-semibold text-indigo-600 hover:text-indigo-500 underline cursor-pointer">Retry Loading</button>
        </div>

        <!-- Empty -->
        <div v-else-if="apiKeys.length === 0" class="py-16 text-center">
          <svg class="mx-auto h-12 w-12 text-slate-300" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
            <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z" />
          </svg>
          <h3 class="mt-2 text-sm font-semibold text-slate-900">No API Keys</h3>
          <p class="mt-1 text-xs text-slate-500">Get started by creating your first API key for remote access.</p>
          <button @click="showCreateModal = true" class="mt-4 inline-flex items-center gap-2 rounded bg-indigo-50 px-3 py-2 text-xs font-semibold text-indigo-600 hover:bg-indigo-100 transition-colors cursor-pointer">Create API Key</button>
        </div>

        <!-- Table list -->
        <div v-else class="overflow-x-auto">
          <table class="min-w-full divide-y divide-slate-200">
            <thead class="bg-slate-50/50">
              <tr>
                <th scope="col" class="px-6 py-3 text-left text-xs font-semibold text-slate-500 uppercase tracking-wider">Name</th>
                <th scope="col" class="px-6 py-3 text-left text-xs font-semibold text-slate-500 uppercase tracking-wider">API Key</th>
                <th scope="col" class="px-6 py-3 text-left text-xs font-semibold text-slate-500 uppercase tracking-wider">Created At</th>
                <th scope="col" class="px-6 py-3 text-left text-xs font-semibold text-slate-500 uppercase tracking-wider">Last Used</th>
                <th scope="col" class="relative px-6 py-3 text-right text-xs font-semibold text-slate-500 uppercase tracking-wider">Actions</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-200 bg-white">
              <tr v-for="key in apiKeys" :key="key.id" class="hover:bg-slate-50/50 transition-colors">
                <td class="whitespace-nowrap px-6 py-4">
                  <div class="flex items-center gap-3">
                    <div class="w-8 h-8 rounded-full bg-slate-100 flex items-center justify-center text-slate-600">
                      <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z" />
                      </svg>
                    </div>
                    <span class="text-sm font-semibold text-slate-900">{{ key.name }}</span>
                  </div>
                </td>
                <td class="whitespace-nowrap px-6 py-4 font-mono text-xs text-slate-600">
                  {{ key.key_masked }}
                </td>
                <td class="whitespace-nowrap px-6 py-4 text-xs text-slate-500">
                  {{ formatDate(key.created_at) }}
                </td>
                <td class="whitespace-nowrap px-6 py-4 text-xs text-slate-500">
                  <span v-if="key.last_used_at" class="inline-flex items-center gap-1">
                    <span class="h-1.5 w-1.5 rounded-full bg-emerald-500"></span>
                    {{ formatDate(key.last_used_at) }}
                  </span>
                  <span v-else class="text-slate-400">Never</span>
                </td>
                <td class="whitespace-nowrap px-6 py-4 text-right text-xs font-medium">
                  <div class="flex justify-end gap-3">
                    <button
                      @click="openResetModal(key)"
                      class="rounded bg-slate-50 px-2 py-1.5 text-slate-600 hover:bg-indigo-50 hover:text-indigo-600 transition-colors cursor-pointer"
                      title="Regenerate key value"
                    >
                      Reset
                    </button>
                    <button
                      @click="openDeleteModal(key)"
                      class="rounded bg-red-50 px-2 py-1.5 text-red-600 hover:bg-red-100 transition-colors cursor-pointer"
                      title="Revoke key"
                    >
                      Delete
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- Toast Notifications overlay -->
    <div class="fixed top-6 right-6 z-50 space-y-3 pointer-events-none">
      <TransitionGroup
        enter-active-class="transform ease-out duration-300 transition"
        enter-from-class="translate-y-2 opacity-0 sm:translate-y-0 sm:translate-x-2"
        enter-to-class="translate-y-0 opacity-100 sm:translate-x-0"
        leave-active-class="transition ease-in duration-100"
        leave-from-class="opacity-100"
        leave-to-class="opacity-0"
      >
        <div
          v-for="toast in toasts"
          :key="toast.id"
          :class="[
            'pointer-events-auto w-full max-w-sm overflow-hidden rounded-lg shadow-lg ring-1 flex items-center p-4 gap-3 bg-white',
            toast.type === 'success' ? 'ring-emerald-500/10 border-l-4 border-l-emerald-500' : 'ring-red-500/10 border-l-4 border-l-red-500'
          ]"
        >
          <!-- check / error circle -->
          <svg v-if="toast.type === 'success'" class="h-5 w-5 text-emerald-500 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
            <path stroke-linecap="round" stroke-linejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          <svg v-else class="h-5 w-5 text-red-500 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
            <path stroke-linecap="round" stroke-linejoin="round" d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          <span class="text-xs font-semibold text-slate-800">{{ toast.message }}</span>
        </div>
      </TransitionGroup>
    </div>

    <!-- Create and Copy API Key Modal -->
    <Teleport to="body">
      <div v-if="showCreateModal" class="fixed inset-0 z-50 flex items-center justify-center">
        <div class="absolute inset-0 bg-black/40" @click="closeCreateModal"></div>
        <div class="relative bg-white rounded-lg shadow-xl w-full max-w-md mx-4 p-6">
          <h3 class="text-sm font-semibold text-slate-900 mb-4">Create New API Key</h3>
          
          <div v-if="!createdKey" class="space-y-4">
            <div>
              <label for="key-name" class="block text-xs font-semibold text-slate-500 uppercase mb-2">Key Name</label>
              <input
                id="key-name"
                v-model="keyName"
                type="text"
                placeholder="e.g. Production Jenkins"
                class="w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                @keyup.enter="handleCreateKey"
              />
            </div>
            <div class="flex justify-end gap-2 mt-4">
              <button
                @click="closeCreateModal"
                class="rounded-md px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
              >
                Cancel
              </button>
              <button
                @click="handleCreateKey"
                :disabled="!keyName.trim()"
                class="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              >
                Create
              </button>
            </div>
          </div>

          <!-- Secret Key display (shown only once) -->
          <div v-else class="space-y-4">
            <div class="rounded-md bg-amber-50 border border-amber-200 px-4 py-3 flex gap-3">
              <svg class="h-5 w-5 text-amber-600 flex-shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
              </svg>
              <div>
                <h4 class="text-xs font-bold text-amber-800">Copy this key value now!</h4>
                <p class="text-[11px] text-amber-700 mt-1 leading-relaxed">
                  For your security, you will not be able to view this API key again once this dialog is closed. Store it securely.
                </p>
              </div>
            </div>

            <div>
              <span class="block text-xs font-semibold text-slate-500 uppercase mb-2">Generated Secret Key</span>
              <div class="relative rounded-md bg-slate-50 border border-slate-200 p-3 pr-16 font-mono text-xs text-slate-800 break-all select-all select-none">
                {{ createdKey.key_value }}
                <button
                  @click="copyToClipboard(createdKey.key_value)"
                  class="absolute top-2 right-2 rounded bg-indigo-600 hover:bg-indigo-700 px-2 py-1 text-[10px] font-bold text-white transition-colors cursor-pointer flex items-center gap-1 select-none"
                  title="Copy to clipboard"
                >
                  <svg v-if="!isCopied" class="h-3 w-3" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.5">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M8 5H6a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2v-1M8 5a2 2 0 002 2h2a2 2 0 002-2M8 5a2 2 0 012-2h2a2 2 0 012 2m0 0h2a2 2 0 012 2v3m2 4H10m0 0l3-3m-3 3l3 3" />
                  </svg>
                  <span>{{ isCopied ? 'Copied!' : 'Copy' }}</span>
                </button>
              </div>
            </div>

            <div class="flex justify-end mt-4">
              <button
                @click="closeCreateModal"
                class="rounded-md bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 transition-colors cursor-pointer"
              >
                I have copied it
              </button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Reset Key Confirm Modal -->
    <Teleport to="body">
      <div v-if="showResetModal" class="fixed inset-0 z-50 flex items-center justify-center">
        <div class="absolute inset-0 bg-black/40" @click="showResetModal = false"></div>
        <div class="relative bg-white rounded-lg shadow-xl w-full max-w-sm mx-4 p-6">
          <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-amber-100 text-amber-600 mb-4">
            <svg class="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
              <path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
            </svg>
          </div>
          <h3 class="text-sm font-semibold text-slate-900 text-center mb-2">Reset API Key?</h3>
          <p class="text-xs text-slate-500 text-center leading-relaxed">
            Are you sure you want to reset <span class="font-bold text-slate-800">"{{ selectedKey?.name }}"</span>?
            Its old value will immediately stop working, and a new secret key will be generated for you to copy.
          </p>
          <div class="mt-5 flex justify-end gap-2">
            <button
              @click="showResetModal = false"
              class="rounded-md px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
            >
              Cancel
            </button>
            <button
              @click="submitReset"
              class="rounded-md bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-500 transition-colors cursor-pointer"
            >
              Reset Key
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- Delete Key Confirm Modal -->
    <Teleport to="body">
      <div v-if="showDeleteModal" class="fixed inset-0 z-50 flex items-center justify-center">
        <div class="absolute inset-0 bg-black/40" @click="showDeleteModal = false"></div>
        <div class="relative bg-white rounded-lg shadow-xl w-full max-w-sm mx-4 p-6">
          <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-red-100 text-red-600 mb-4">
            <svg class="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
              <path stroke-linecap="round" stroke-linejoin="round" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
            </svg>
          </div>
          <h3 class="text-sm font-semibold text-slate-900 text-center mb-2">Revoke API Key?</h3>
          <p class="text-xs text-slate-500 text-center leading-relaxed">
            Are you sure you want to revoke and delete <span class="font-bold text-slate-800">"{{ selectedKey?.name }}"</span>?
            Any remote service using this key will immediately be blocked from access. This action cannot be undone.
          </p>
          <div class="mt-5 flex justify-end gap-2">
            <button
              @click="showDeleteModal = false"
              class="rounded-md px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
            >
              Cancel
            </button>
            <button
              @click="submitDelete"
              class="rounded-md bg-red-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-500 transition-colors cursor-pointer"
            >
              Delete Key
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
