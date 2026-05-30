import { ref, computed } from 'vue'
import type { TokenClaims, UserRole } from '@/types/auth'
import {
  TOKEN_KEY,
  login as apiLogin,
  logout as apiLogout,
  register as apiRegister,
  initializeAdmin as apiInitAdmin,
} from '@/api/auth'

// Module-level reactive state — shared across all components
const token = ref<string | null>(localStorage.getItem(TOKEN_KEY))

/**
 * Decode the JWT payload (middle segment) without a library.
 * Returns null if the token is malformed or cannot be decoded.
 */
function decodePayload(jwt: string): TokenClaims | null {
  try {
    const parts = jwt.split('.')
    if (parts.length !== 3) return null
    // base64url → base64
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const json = atob(base64)
    return JSON.parse(json) as TokenClaims
  } catch {
    return null
  }
}

export function useAuth() {
  const currentUser = computed<TokenClaims | null>(() => {
    if (!token.value) return null
    return decodePayload(token.value)
  })

  const isAuthenticated = computed<boolean>(() => {
    const claims = currentUser.value
    if (!claims) return false
    // Check expiration: exp is in seconds
    return claims.exp > Date.now() / 1000
  })

  function hasRole(role: UserRole): boolean {
    return currentUser.value?.role === role
  }

  async function login(username: string, password: string): Promise<void> {
    const response = await apiLogin({ username, password })
    if (response.token) {
      localStorage.setItem(TOKEN_KEY, response.token)
      token.value = response.token
    }
  }

  async function logout(): Promise<void> {
    try {
      await apiLogout()
    } finally {
      localStorage.removeItem(TOKEN_KEY)
      token.value = null
    }
  }

  async function register(
    username: string,
    password: string,
    confirm_password: string,
  ): Promise<void> {
    await apiRegister({ username, password, confirm_password })
  }

  async function initAdmin(password: string, confirm_password: string): Promise<void> {
    await apiInitAdmin({ password, confirm_password })
  }

  return {
    token,
    currentUser,
    isAuthenticated,
    hasRole,
    login,
    logout,
    register,
    initAdmin,
  }
}
