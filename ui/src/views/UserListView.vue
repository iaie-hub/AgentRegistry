<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import type { UserPublic, UserRole, ApprovalStatus, AccountStatus } from '@/types/auth'
import { useUsers } from '@/composables/useUsers'
import { useAuth } from '@/composables/useAuth'

const router = useRouter()
const { hasRole, currentUser, logout } = useAuth()
const isAdmin = computed(() => hasRole('admin'))

const {
  users,
  total,
  selectedUser,
  auditLogs,
  loading,
  error,
  filter,
  sessions,
  fetchUsers,
  selectUser,
  approveUser,
  rejectUser,
  suspendUser,
  activateUser,
  resetUserPassword,
  removeUser,
  setFilter,
  forceLogout,
} = useUsers()

const showResetModal = ref(false)
const newPassword = ref('')
const confirmPassword = ref('')
const showPassword = ref(false)
const confirmDelete = ref(false)

onMounted(async () => {
  await fetchUsers()
  if (users.value.length > 0 && !selectedUser.value) {
    selectUser(users.value[0])
  }
})

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function roleBadgeClass(role: UserRole): string {
  switch (role) {
    case 'admin': return 'bg-purple-100 text-purple-700'
    case 'operator': return 'bg-blue-100 text-blue-700'
    case 'viewer': return 'bg-gray-100 text-gray-600'
  }
}

function accountStatusBadgeClass(status: AccountStatus): string {
  return status === 'active'
    ? 'bg-emerald-100 text-emerald-700'
    : 'bg-red-100 text-red-700'
}

function approvalStatusBadgeClass(status: ApprovalStatus): string {
  switch (status) {
    case 'approved': return 'bg-emerald-100 text-emerald-700'
    case 'pending': return 'bg-yellow-100 text-yellow-700'
    case 'rejected': return 'bg-red-100 text-red-700'
  }
}

function avatarBgClass(role: UserRole): string {
  switch (role) {
    case 'admin': return 'bg-purple-600'
    case 'operator': return 'bg-blue-600'
    case 'viewer': return 'bg-gray-500'
  }
}

function formatDate(iso: string): string {
  const d = new Date(iso)
  return d.toLocaleString('en-US', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function isSelected(user: UserPublic): boolean {
  return selectedUser.value?.id === user.id
}

// Reset password flow
function openResetModal() {
  newPassword.value = ''
  confirmPassword.value = ''
  showPassword.value = false
  showResetModal.value = true
}

async function submitResetPassword() {
  if (!selectedUser.value || newPassword.value.length < 8) return
  if (newPassword.value !== confirmPassword.value) return
  await resetUserPassword(selectedUser.value.id, newPassword.value)
  showResetModal.value = false
  const targetId = selectedUser.value.id
  newPassword.value = ''
  confirmPassword.value = ''
  
  if (currentUser.value && targetId === currentUser.value.sub) {
    await logout()
    router.push('/login')
  }
}

// Delete flow
async function handleDelete() {
  if (!selectedUser.value) return
  if (!confirmDelete.value) {
    confirmDelete.value = true
    return
  }
  await removeUser(selectedUser.value.id)
  confirmDelete.value = false
}

function cancelDelete() {
  confirmDelete.value = false
}

async function handleForceLogout(jti: string) {
  if (!selectedUser.value) return
  if (confirm('Are you sure you want to log out this session?')) {
    await forceLogout(selectedUser.value.id, jti)
  }
}
</script>

<template>
  <div class="flex h-[calc(100vh-6.5rem)] gap-4">
    <!-- Left Panel: User List (~1/3 width) -->
    <div class="w-1/3 min-w-[280px] flex flex-col rounded-lg border border-slate-200 bg-white overflow-hidden">
      <!-- Header -->
      <div class="flex items-center justify-between px-4 py-3 border-b border-slate-200">
        <h2 class="text-sm font-semibold text-slate-900">
          Users ({{ total }})
        </h2>
        <button
          @click="fetchUsers()"
          :disabled="loading"
          class="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          title="Refresh"
        >
          <svg
            class="h-3.5 w-3.5"
            :class="{ 'animate-spin': loading }"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
          <span>Refresh</span>
        </button>
      </div>

      <!-- Filter tabs -->
      <div v-if="isAdmin" class="flex gap-1 px-4 py-2 border-b border-slate-100">
        <button
          @click="setFilter('all')"
          :class="[
            'rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer',
            filter === 'all' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'
          ]"
        >
          All
        </button>
        <button
          @click="setFilter('pending')"
          :class="[
            'rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer',
            filter === 'pending' ? 'bg-yellow-600 text-white' : 'text-slate-600 hover:bg-slate-100'
          ]"
        >
          Pending
        </button>
      </div>

      <!-- User card list -->
      <div class="flex-1 overflow-y-auto">
        <!-- Loading -->
        <div v-if="loading && users.length === 0" class="flex items-center justify-center py-12">
          <svg class="h-5 w-5 animate-spin text-slate-400" viewBox="0 0 24 24" fill="none">
            <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
            <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
          </svg>
          <span class="ml-2 text-xs text-slate-500">Loading...</span>
        </div>

        <!-- Error -->
        <div v-else-if="error && users.length === 0" class="px-4 py-6 text-center">
          <p class="text-xs text-red-600">{{ error }}</p>
          <button @click="fetchUsers()" class="mt-2 text-xs text-slate-600 underline cursor-pointer">Retry</button>
        </div>

        <!-- Empty -->
        <div v-else-if="users.length === 0" class="px-4 py-12 text-center">
          <p class="text-sm text-slate-500">No users found</p>
        </div>

        <!-- User cards -->
        <div v-else class="divide-y divide-slate-100">
          <button
            v-for="user in users"
            :key="user.id"
            @click="selectUser(user)"
            :class="[
              'w-full flex items-center gap-3 px-4 py-3 text-left transition-colors cursor-pointer',
              isSelected(user) ? 'bg-indigo-50 border-l-2 border-l-indigo-500' : 'hover:bg-slate-50 border-l-2 border-l-transparent'
            ]"
          >
            <!-- Avatar -->
            <div :class="['flex-shrink-0 w-9 h-9 rounded-full flex items-center justify-center text-white text-sm font-semibold relative', avatarBgClass(user.role)]">
              {{ user.username.charAt(0).toUpperCase() }}
              <span v-if="user.is_online" class="absolute bottom-0 right-0 block h-2.5 w-2.5 rounded-full bg-emerald-500 ring-2 ring-white" title="Online"></span>
            </div>

            <!-- Info -->
            <div class="flex-1 min-w-0">
              <div class="flex items-center gap-2">
                <span class="text-sm font-medium text-slate-900 truncate">{{ user.username }}</span>
                <span :class="['inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium', roleBadgeClass(user.role)]">
                  {{ user.role }}
                </span>
              </div>
              <div class="mt-0.5 flex items-center gap-1.5">
                <span :class="['inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium', accountStatusBadgeClass(user.account_status)]">
                  {{ user.account_status }}
                </span>
                <span :class="['inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium', approvalStatusBadgeClass(user.approval_status)]">
                  {{ user.approval_status }}
                </span>
              </div>
            </div>
          </button>
        </div>
      </div>
    </div>

    <!-- Right Panel: User Details (~2/3 width) -->
    <div class="flex-1 flex flex-col rounded-lg border border-slate-200 bg-white overflow-hidden">
      <!-- No selection -->
      <div v-if="!selectedUser" class="flex-1 flex items-center justify-center">
        <div class="text-center">
          <svg class="mx-auto h-12 w-12 text-slate-300" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
            <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 6a3.75 3.75 0 11-7.5 0 3.75 3.75 0 017.5 0zM4.501 20.118a7.5 7.5 0 0114.998 0A17.933 17.933 0 0112 21.75c-2.676 0-5.216-.584-7.499-1.632z" />
          </svg>
          <p class="mt-3 text-sm text-slate-500">Select a user to view details</p>
        </div>
      </div>

      <!-- User details -->
      <template v-else>
        <!-- Detail header -->
        <div class="px-6 py-4 border-b border-slate-200">
          <div class="flex items-center gap-4">
            <div :class="['w-12 h-12 rounded-full flex items-center justify-center text-white text-lg font-bold', avatarBgClass(selectedUser.role)]">
              {{ selectedUser.username.charAt(0).toUpperCase() }}
            </div>
            <div>
              <h3 class="text-lg font-semibold text-slate-900">{{ selectedUser.username }}</h3>
              <div class="mt-1 flex items-center gap-2">
                <span :class="['inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium', roleBadgeClass(selectedUser.role)]">
                  {{ selectedUser.role }}
                </span>
                <span :class="['inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium', accountStatusBadgeClass(selectedUser.account_status)]">
                  {{ selectedUser.account_status }}
                </span>
                <span :class="['inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium', approvalStatusBadgeClass(selectedUser.approval_status)]">
                  {{ selectedUser.approval_status }}
                </span>
              </div>
            </div>
          </div>
        </div>

        <!-- Detail body -->
        <div class="flex-1 overflow-y-auto px-6 py-4 space-y-6">
          <!-- User info grid -->
          <div>
            <h4 class="text-xs font-semibold text-slate-500 uppercase tracking-wide mb-3">User Information</h4>
            <dl class="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
              <div>
                <dt class="text-slate-500">Username</dt>
                <dd class="font-medium text-slate-900">{{ selectedUser.username }}</dd>
              </div>
              <div>
                <dt class="text-slate-500">Role</dt>
                <dd class="font-medium text-slate-900">{{ selectedUser.role }}</dd>
              </div>
              <div>
                <dt class="text-slate-500">Account Status</dt>
                <dd class="font-medium text-slate-900">{{ selectedUser.account_status }}</dd>
              </div>
              <div>
                <dt class="text-slate-500">Approval Status</dt>
                <dd class="font-medium text-slate-900">{{ selectedUser.approval_status }}</dd>
              </div>
              <div>
                <dt class="text-slate-500">Created At</dt>
                <dd class="font-medium text-slate-900">{{ formatDate(selectedUser.created_at) }}</dd>
              </div>
              <div>
                <dt class="text-slate-500">User ID</dt>
                <dd class="font-mono text-xs text-slate-600 break-all">{{ selectedUser.id }}</dd>
              </div>
            </dl>
          </div>

          <!-- Action buttons -->
          <div>
            <h4 class="text-xs font-semibold text-slate-500 uppercase tracking-wide mb-3">Actions</h4>

            <!-- Error display -->
            <div v-if="error" class="mb-3 rounded-md bg-red-50 border border-red-200 px-3 py-2">
              <p class="text-xs text-red-700">{{ error }}</p>
            </div>

            <div class="flex flex-wrap gap-2">
              <!-- Approve / Reject (only for pending users, admin only) -->
              <template v-if="isAdmin && selectedUser.approval_status === 'pending'">
                <button
                  @click="approveUser(selectedUser!.id)"
                  class="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 transition-colors cursor-pointer"
                >
                  <svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M4.5 12.75l6 6 9-13.5" />
                  </svg>
                  Approve
                </button>
                <button
                  @click="rejectUser(selectedUser!.id)"
                  class="inline-flex items-center gap-1.5 rounded-md bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700 transition-colors cursor-pointer"
                >
                  <svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12" />
                  </svg>
                  Reject
                </button>
              </template>

              <!-- Suspend / Activate (admin only) -->
              <template v-if="isAdmin && selectedUser.role !== 'admin'">
                <button
                  v-if="selectedUser.account_status === 'active'"
                  @click="suspendUser(selectedUser!.id)"
                  class="inline-flex items-center gap-1.5 rounded-md bg-amber-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-700 transition-colors cursor-pointer"
                >
                  <svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M18.364 18.364A9 9 0 005.636 5.636m12.728 12.728A9 9 0 015.636 5.636m12.728 12.728L5.636 5.636" />
                  </svg>
                  Suspend
                </button>
                <button
                  v-if="selectedUser.account_status === 'suspended'"
                  @click="activateUser(selectedUser!.id)"
                  class="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 transition-colors cursor-pointer"
                >
                  <svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  Activate
                </button>
              </template>

              <!-- Reset password (admin or self) -->
              <button
                @click="openResetModal()"
                class="inline-flex items-center gap-1.5 rounded-md bg-slate-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700 transition-colors cursor-pointer"
              >
                <svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z" />
                </svg>
                Reset Password
              </button>

              <!-- Delete (admin only) -->
              <template v-if="isAdmin && selectedUser.role !== 'admin'">
                <button
                  v-if="!confirmDelete"
                  @click="handleDelete()"
                  class="inline-flex items-center gap-1.5 rounded-md bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700 transition-colors cursor-pointer"
                >
                  <svg class="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0" />
                  </svg>
                  Delete
                </button>
                <template v-else>
                  <button
                    @click="handleDelete()"
                    class="inline-flex items-center gap-1.5 rounded-md bg-red-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-800 transition-colors cursor-pointer"
                  >
                    Confirm Delete
                  </button>
                  <button
                    @click="cancelDelete()"
                    class="inline-flex items-center gap-1.5 rounded-md bg-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-300 transition-colors cursor-pointer"
                  >
                    Cancel
                  </button>
                </template>
              </template>
            </div>
          </div>

          <!-- Online Sessions -->
          <div v-if="selectedUser.approval_status === 'approved' && selectedUser.account_status === 'active'">
            <h4 class="text-xs font-semibold text-slate-500 uppercase tracking-wide mb-3">Online Sessions ({{ sessions.length }})</h4>
            <div v-if="sessions.length === 0" class="text-xs text-slate-400 bg-slate-50 border border-slate-100 rounded-md p-3">No active sessions</div>
            <div v-else class="border border-slate-200 rounded-lg overflow-hidden">
              <table class="min-w-full divide-y divide-slate-200 text-xs">
                <thead class="bg-slate-50">
                  <tr>
                    <th scope="col" class="px-3 py-2 text-left font-medium text-slate-500">IP Address</th>
                    <th scope="col" class="px-3 py-2 text-left font-medium text-slate-500">Login Time</th>
                    <th scope="col" class="px-3 py-2 text-left font-medium text-slate-500">Last Active</th>
                    <th scope="col" v-if="isAdmin" class="px-3 py-2 text-right font-medium text-slate-500">Action</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-200 bg-white">
                  <tr v-for="session in sessions" :key="session.jti">
                    <td class="px-3 py-2 text-slate-900 font-mono">{{ session.ip_address || 'unknown' }}</td>
                    <td class="px-3 py-2 text-slate-500">{{ formatDate(session.created_at) }}</td>
                    <td class="px-3 py-2 text-slate-500">{{ formatDate(session.last_active_at) }}</td>
                    <td v-if="isAdmin" class="px-3 py-2 text-right">
                      <button
                        @click="handleForceLogout(session.jti)"
                        class="rounded bg-red-50 px-2 py-1 text-[11px] font-medium text-red-600 hover:bg-red-100 hover:text-red-700 transition-colors cursor-pointer"
                      >
                        logout
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- Audit logs -->
          <div>
            <h4 class="text-xs font-semibold text-slate-500 uppercase tracking-wide mb-3">Audit Logs</h4>
            <div v-if="auditLogs.length === 0" class="text-xs text-slate-400">No audit logs</div>
            <div v-else class="space-y-2 max-h-64 overflow-y-auto">
              <div
                v-for="log in auditLogs"
                :key="log.id"
                class="flex items-start gap-3 rounded-md bg-slate-50 px-3 py-2"
              >
                <div class="flex-shrink-0 mt-0.5">
                  <span class="inline-block h-1.5 w-1.5 rounded-full bg-slate-400"></span>
                </div>
                <div class="flex-1 min-w-0">
                  <div class="flex items-center gap-2">
                    <span class="text-xs font-medium text-slate-700">{{ log.action_type }}</span>
                    <span class="text-[10px] text-slate-400">{{ formatDate(log.timestamp) }}</span>
                  </div>
                  <p v-if="log.action_detail" class="mt-0.5 text-[11px] text-slate-500 truncate">
                    {{ log.action_detail }}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </template>
    </div>

    <!-- Reset Password Modal -->
    <Teleport to="body">
      <div v-if="showResetModal" class="fixed inset-0 z-50 flex items-center justify-center">
        <div class="absolute inset-0 bg-black/40" @click="showResetModal = false"></div>
        <div class="relative bg-white rounded-lg shadow-xl w-full max-w-sm mx-4 p-6">
          <h3 class="text-sm font-semibold text-slate-900 mb-4">Reset Password</h3>
          <p class="text-xs text-slate-500 mb-3">
            Set new password for <span class="font-medium text-slate-700">{{ selectedUser?.username }}</span>
          </p>
          <div class="space-y-4">
            <div class="relative">
              <input
                v-model="newPassword"
                :type="showPassword ? 'text' : 'password'"
                placeholder="New password (min 8 characters)"
                class="w-full rounded-md border border-slate-300 px-3 py-2 pr-10 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
              />
              <button
                type="button"
                @click="showPassword = !showPassword"
                class="absolute inset-y-0 right-0 flex items-center pr-3 text-slate-400 hover:text-slate-600"
                tabindex="-1"
              >
                <!-- Eye icon (show) -->
                <svg v-if="!showPassword" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                  <path stroke-linecap="round" stroke-linejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                </svg>
                <!-- Eye slash icon (hide) -->
                <svg v-else class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21" />
                </svg>
              </button>
            </div>
            
            <div class="relative">
              <input
                v-model="confirmPassword"
                :type="showPassword ? 'text' : 'password'"
                placeholder="Confirm password"
                class="w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            
            <p v-if="newPassword && confirmPassword && newPassword !== confirmPassword" class="text-xs text-red-600">
              Passwords do not match
            </p>
          </div>
          <div class="mt-4 flex justify-end gap-2">
            <button
              @click="showResetModal = false"
              class="rounded-md px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
            >
              Cancel
            </button>
            <button
              @click="submitResetPassword()"
              :disabled="newPassword.length < 8 || newPassword !== confirmPassword"
              class="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
            >
              Confirm Reset
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
