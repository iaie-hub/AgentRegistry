import { ref, computed } from 'vue'
import type { UserPublic, AuditEntry, ApprovalStatus, SessionInfo } from '@/types/auth'
import {
  listUsers,
  approveUser as apiApprove,
  rejectUser as apiReject,
  suspendUser as apiSuspend,
  activateUser as apiActivate,
  resetPassword as apiResetPassword,
  deleteUser as apiDelete,
  getUserAuditLogs,
  getUserSessions,
  deleteUserSession,
} from '@/api/users'

export function useUsers() {
  const users = ref<UserPublic[]>([])
  const total = ref(0)
  const selectedUser = ref<UserPublic | null>(null)
  const auditLogs = ref<AuditEntry[]>([])
  const loading = ref(false)
  const error = ref<string | null>(null)
  const filter = ref<ApprovalStatus | 'all'>('all')
  const sessions = ref<SessionInfo[]>([])

  async function fetchUsers() {
    loading.value = true
    error.value = null
    try {
      const params = filter.value === 'all' ? {} : { approval_status: filter.value }
      const res = await listUsers({ ...params, limit: 100 })
      users.value = res.users
      total.value = res.total
    } catch (e: any) {
      error.value = e.message || 'Failed to load users'
    } finally {
      loading.value = false
    }
  }

  async function selectUser(user: UserPublic) {
    selectedUser.value = user
    await Promise.all([
      fetchAuditLogs(user.id),
      fetchUserSessions(user.id),
    ])
  }

  async function fetchUserSessions(userId: string) {
    try {
      const res = await getUserSessions(userId)
      sessions.value = res.sessions
    } catch {
      sessions.value = []
    }
  }

  async function forceLogout(userId: string, jti: string) {
    error.value = null
    try {
      await deleteUserSession(userId, jti)
      await Promise.all([
        fetchUserSessions(userId),
        fetchAuditLogs(userId)
      ])
      // Update is_online in list if no sessions left
      if (sessions.value.length === 0) {
        const idx = users.value.findIndex(u => u.id === userId)
        if (idx !== -1) {
          users.value[idx].is_online = false
        }
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to force logout session'
    }
  }

  async function fetchAuditLogs(userId: string) {
    try {
      const res = await getUserAuditLogs(userId, { limit: 50 })
      auditLogs.value = res.logs
    } catch {
      auditLogs.value = []
    }
  }

  async function approveUser(userId: string) {
    error.value = null
    try {
      const res = await apiApprove(userId)
      _updateUserInList(res.user)
      if (selectedUser.value?.id === userId) {
        selectedUser.value = res.user
        await fetchAuditLogs(userId)
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to approve user'
    }
  }

  async function rejectUser(userId: string) {
    error.value = null
    try {
      const res = await apiReject(userId)
      _updateUserInList(res.user)
      if (selectedUser.value?.id === userId) {
        selectedUser.value = res.user
        await fetchAuditLogs(userId)
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to reject user'
    }
  }

  async function suspendUser(userId: string) {
    error.value = null
    try {
      const res = await apiSuspend(userId)
      _updateUserInList(res.user)
      if (selectedUser.value?.id === userId) {
        selectedUser.value = res.user
        await fetchAuditLogs(userId)
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to suspend user'
    }
  }

  async function activateUser(userId: string) {
    error.value = null
    try {
      const res = await apiActivate(userId)
      _updateUserInList(res.user)
      if (selectedUser.value?.id === userId) {
        selectedUser.value = res.user
        await fetchAuditLogs(userId)
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to activate user'
    }
  }

  async function resetUserPassword(userId: string, newPassword: string) {
    error.value = null
    try {
      await apiResetPassword(userId, newPassword)
      if (selectedUser.value?.id === userId) {
        await fetchAuditLogs(userId)
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to reset password'
    }
  }

  async function removeUser(userId: string) {
    error.value = null
    try {
      await apiDelete(userId)
      users.value = users.value.filter(u => u.id !== userId)
      total.value = Math.max(0, total.value - 1)
      if (selectedUser.value?.id === userId) {
        selectedUser.value = null
        auditLogs.value = []
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to delete user'
    }
  }

  function setFilter(newFilter: ApprovalStatus | 'all') {
    filter.value = newFilter
    fetchUsers()
  }

  function _updateUserInList(updated: UserPublic) {
    const idx = users.value.findIndex(u => u.id === updated.id)
    if (idx !== -1) {
      users.value[idx] = updated
    }
  }

  return {
    users,
    total,
    selectedUser,
    auditLogs,
    loading,
    error,
    filter,
    fetchUsers,
    selectUser,
    fetchAuditLogs,
    approveUser,
    rejectUser,
    suspendUser,
    activateUser,
    resetUserPassword,
    removeUser,
    setFilter,
    sessions,
    fetchUserSessions,
    forceLogout,
  }
}
