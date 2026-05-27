import { api } from './auth'
import type { UserPublic, AuditEntry, UserRole, ApprovalStatus, SessionInfo } from '../types/auth'

// ---------------------------------------------------------------------------
// Response types
// ---------------------------------------------------------------------------

export interface UsersListResponse {
  success: boolean
  users: UserPublic[]
  total: number
  offset: number
  limit: number
}

export interface UserResponse {
  success: boolean
  user: UserPublic
}

export interface DeleteUserResponse {
  success: boolean
  message: string
}

export interface AuditLogsResponse {
  success: boolean
  logs: AuditEntry[]
  total: number
  offset: number
  limit: number
}

// ---------------------------------------------------------------------------
// Request types
// ---------------------------------------------------------------------------

export interface ListUsersParams {
  offset?: number
  limit?: number
  approval_status?: ApprovalStatus
}

export interface CreateUserPayload {
  username: string
  password: string
  role: UserRole
}

// ---------------------------------------------------------------------------
// API functions
// ---------------------------------------------------------------------------

export async function listUsers(params?: ListUsersParams): Promise<UsersListResponse> {
  const { data } = await api.get<UsersListResponse>('/users', { params })
  return data
}

export async function createUser(payload: CreateUserPayload): Promise<UserResponse> {
  const { data } = await api.post<UserResponse>('/users', payload)
  return data
}

export async function getUser(userId: string): Promise<UserResponse> {
  const { data } = await api.get<UserResponse>(`/users/${userId}`)
  return data
}

export async function updateRole(userId: string, role: UserRole): Promise<UserResponse> {
  const { data } = await api.put<UserResponse>(`/users/${userId}/role`, { role })
  return data
}

export async function approveUser(userId: string): Promise<UserResponse> {
  const { data } = await api.put<UserResponse>(`/users/${userId}/approval`, { approval_status: 'approved' })
  return data
}

export async function rejectUser(userId: string): Promise<UserResponse> {
  const { data } = await api.put<UserResponse>(`/users/${userId}/approval`, { approval_status: 'rejected' })
  return data
}

export async function suspendUser(userId: string): Promise<UserResponse> {
  const { data } = await api.put<UserResponse>(`/users/${userId}/status`, { account_status: 'suspended' })
  return data
}

export async function activateUser(userId: string): Promise<UserResponse> {
  const { data } = await api.put<UserResponse>(`/users/${userId}/status`, { account_status: 'active' })
  return data
}

export async function resetPassword(userId: string, newPassword: string): Promise<UserResponse> {
  const { data } = await api.post<UserResponse>(`/users/${userId}/reset-password`, { new_password: newPassword })
  return data
}

export async function deleteUser(userId: string): Promise<DeleteUserResponse> {
  const { data } = await api.delete<DeleteUserResponse>(`/users/${userId}`)
  return data
}

export async function getUserAuditLogs(
  userId: string,
  params?: { offset?: number; limit?: number }
): Promise<AuditLogsResponse> {
  const { data } = await api.get<AuditLogsResponse>(`/users/${userId}/audit-logs`, { params })
  return data
}

export interface SessionsListResponse {
  success: boolean
  sessions: SessionInfo[]
}

export async function getUserSessions(userId: string): Promise<SessionsListResponse> {
  const { data } = await api.get<SessionsListResponse>(`/users/${userId}/sessions`)
  return data
}

export async function deleteUserSession(userId: string, jti: string): Promise<DeleteUserResponse> {
  const { data } = await api.delete<DeleteUserResponse>(`/users/${userId}/sessions/${jti}`)
  return data
}
