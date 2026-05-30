import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

// Mock the API module
vi.mock('@/api/auth', () => ({
  TOKEN_KEY: 'auth_token',
  login: vi.fn(),
  logout: vi.fn(),
  register: vi.fn(),
  initializeAdmin: vi.fn(),
}))

/**
 * Create a fake JWT token with given claims.
 * The token is base64url-encoded but NOT cryptographically signed.
 */
function createFakeToken(claims: Record<string, unknown>): string {
  const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
  const payload = btoa(JSON.stringify(claims))
  const signature = 'fake_signature'
  return `${header}.${payload}.${signature}`
}

function validClaims(overrides: Record<string, unknown> = {}) {
  const now = Math.floor(Date.now() / 1000)
  return {
    sub: 'user-123',
    username: 'testuser',
    role: 'admin',
    token_version: 1,
    jti: 'jti-abc',
    iat: now - 60,
    exp: now + 3600, // expires in 1 hour
    ...overrides,
  }
}

describe('useAuth composable', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.clearAllMocks()
    // Reset the module-level token ref by reimporting
    vi.resetModules()
  })

  afterEach(() => {
    localStorage.clear()
  })

  async function getAuth() {
    const { useAuth } = await import('../useAuth')
    return useAuth()
  }

  async function getApiMocks() {
    const api = await import('@/api/auth')
    return api
  }

  describe('token storage', () => {
    it('stores token in localStorage on successful login', async () => {
      const fakeToken = createFakeToken(validClaims())
      const api = await getApiMocks()
      vi.mocked(api.login).mockResolvedValue({ success: true, token: fakeToken })

      const { login, token: tokenRef } = await getAuth()
      await login('testuser', 'password123')

      expect(localStorage.getItem('auth_token')).toBe(fakeToken)
      expect(tokenRef.value).toBe(fakeToken)
    })

    it('removes token from localStorage on logout', async () => {
      const fakeToken = createFakeToken(validClaims())
      localStorage.setItem('auth_token', fakeToken)

      const api = await getApiMocks()
      vi.mocked(api.logout).mockResolvedValue({ success: true })

      const { logout, token: tokenRef } = await getAuth()
      // The module-level ref should have picked up the localStorage value
      expect(tokenRef.value).toBe(fakeToken)

      await logout()

      expect(localStorage.getItem('auth_token')).toBeNull()
      expect(tokenRef.value).toBeNull()
    })

    it('removes token from localStorage even if API logout fails', async () => {
      const fakeToken = createFakeToken(validClaims())
      localStorage.setItem('auth_token', fakeToken)

      const api = await getApiMocks()
      vi.mocked(api.logout).mockRejectedValue(new Error('Network error'))

      const { logout, token: tokenRef } = await getAuth()
      expect(tokenRef.value).toBe(fakeToken)

      // logout() will throw because the API call fails, but token should still be cleared
      await logout().catch(() => {})

      expect(localStorage.getItem('auth_token')).toBeNull()
      expect(tokenRef.value).toBeNull()
    })

    it('reads token from localStorage on initialization', async () => {
      const fakeToken = createFakeToken(validClaims())
      localStorage.setItem('auth_token', fakeToken)

      const { token: tokenRef } = await getAuth()
      expect(tokenRef.value).toBe(fakeToken)
    })
  })

  describe('isAuthenticated', () => {
    it('returns true when a valid (non-expired) token exists', async () => {
      const fakeToken = createFakeToken(validClaims())
      localStorage.setItem('auth_token', fakeToken)

      const { isAuthenticated } = await getAuth()
      expect(isAuthenticated.value).toBe(true)
    })

    it('returns false when token is expired', async () => {
      const expiredClaims = validClaims({ exp: Math.floor(Date.now() / 1000) - 100 })
      const fakeToken = createFakeToken(expiredClaims)
      localStorage.setItem('auth_token', fakeToken)

      const { isAuthenticated } = await getAuth()
      expect(isAuthenticated.value).toBe(false)
    })

    it('returns false when no token exists', async () => {
      const { isAuthenticated } = await getAuth()
      expect(isAuthenticated.value).toBe(false)
    })

    it('returns false when token is malformed', async () => {
      localStorage.setItem('auth_token', 'not-a-valid-jwt')

      const { isAuthenticated } = await getAuth()
      expect(isAuthenticated.value).toBe(false)
    })
  })

  describe('currentUser', () => {
    it('decodes token claims correctly', async () => {
      const claims = validClaims({ username: 'alice', role: 'operator', sub: 'uid-456' })
      const fakeToken = createFakeToken(claims)
      localStorage.setItem('auth_token', fakeToken)

      const { currentUser } = await getAuth()
      expect(currentUser.value).not.toBeNull()
      expect(currentUser.value!.username).toBe('alice')
      expect(currentUser.value!.role).toBe('operator')
      expect(currentUser.value!.sub).toBe('uid-456')
    })

    it('returns null when no token exists', async () => {
      const { currentUser } = await getAuth()
      expect(currentUser.value).toBeNull()
    })

    it('returns null for malformed token', async () => {
      localStorage.setItem('auth_token', 'invalid.token')

      const { currentUser } = await getAuth()
      expect(currentUser.value).toBeNull()
    })
  })

  describe('hasRole', () => {
    it('returns true when user has the specified role', async () => {
      const fakeToken = createFakeToken(validClaims({ role: 'admin' }))
      localStorage.setItem('auth_token', fakeToken)

      const { hasRole } = await getAuth()
      expect(hasRole('admin')).toBe(true)
    })

    it('returns false when user has a different role', async () => {
      const fakeToken = createFakeToken(validClaims({ role: 'viewer' }))
      localStorage.setItem('auth_token', fakeToken)

      const { hasRole } = await getAuth()
      expect(hasRole('admin')).toBe(false)
    })

    it('returns false when no token exists', async () => {
      const { hasRole } = await getAuth()
      expect(hasRole('admin')).toBe(false)
    })
  })

  describe('login flow', () => {
    it('calls API login with correct credentials', async () => {
      const fakeToken = createFakeToken(validClaims())
      const api = await getApiMocks()
      vi.mocked(api.login).mockResolvedValue({ success: true, token: fakeToken })

      const { login } = await getAuth()
      await login('myuser', 'mypass')

      expect(api.login).toHaveBeenCalledWith({ username: 'myuser', password: 'mypass' })
    })

    it('does not store token if API response has no token', async () => {
      const api = await getApiMocks()
      vi.mocked(api.login).mockResolvedValue({ success: true })

      const { login, token: tokenRef } = await getAuth()
      await login('user', 'pass')

      expect(localStorage.getItem('auth_token')).toBeNull()
      expect(tokenRef.value).toBeNull()
    })
  })

  describe('logout flow', () => {
    it('calls API logout', async () => {
      const fakeToken = createFakeToken(validClaims())
      localStorage.setItem('auth_token', fakeToken)

      const api = await getApiMocks()
      vi.mocked(api.logout).mockResolvedValue({ success: true })

      const { logout } = await getAuth()
      await logout()

      expect(api.logout).toHaveBeenCalled()
    })
  })
})
