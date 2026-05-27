export type UserRole = 'admin' | 'operator' | 'viewer'
export type ApprovalStatus = 'pending' | 'approved' | 'rejected'
export type AccountStatus = 'active' | 'suspended'

export interface UserPublic {
  id: string
  username: string
  role: UserRole
  approval_status: ApprovalStatus
  account_status: AccountStatus
  created_at: string
  updated_at: string
  is_online?: boolean
}

export interface SessionInfo {
  jti: string
  created_at: string
  last_active_at: string
  ip_address: string | null
}

export interface TokenClaims {
  sub: string
  username: string
  role: UserRole
  token_version: number
  jti: string
  iat: number
  exp: number
}

export interface LoginRequest {
  username: string
  password: string
}

export interface RegisterRequest {
  username: string
  password: string
  confirm_password: string
}

export interface ChangePasswordRequest {
  current_password: string
  new_password: string
  confirm_new_password: string
}

export interface InitRequest {
  password: string
  confirm_password: string
}

export interface InitStatusResponse {
  initialized: boolean
}

export interface AuthResponse {
  success: boolean
  token?: string
  message?: string
}

export interface ErrorResponse {
  success: false
  error: string
  code: string
}

export interface AuditEntry {
  id: string
  timestamp: string
  actor_user_id: string
  target_user_id: string | null
  action_type: string
  action_detail: string | null
  source_ip: string | null
}
