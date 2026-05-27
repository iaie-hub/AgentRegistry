import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { createRouter, createMemoryHistory } from 'vue-router'
import { defineComponent } from 'vue'
import { setupGuards } from '../guards'
import fc from 'fast-check'

// Mock useAuth composable
const mockIsAuthenticated = { value: false }
const mockCurrentUser = { value: null as { role: string } | null }

vi.mock('@/composables/useAuth', () => ({
  useAuth: () => ({
    isAuthenticated: mockIsAuthenticated,
    currentUser: mockCurrentUser,
  }),
}))

const DummyComponent = defineComponent({ template: '<div />' })

function createTestRouter() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', redirect: '/agents' },
      { path: '/login', name: 'login', component: DummyComponent, meta: { public: true } },
      { path: '/agents', name: 'agents', component: DummyComponent },
      { path: '/agents/:id', name: 'agent-detail', component: DummyComponent },
      { path: '/coworks', name: 'coworks', component: DummyComponent },
      { path: '/mcp', name: 'mcp', component: DummyComponent },
      { path: '/skills', name: 'skills', component: DummyComponent },
      { path: '/stats', name: 'stats', component: DummyComponent },
      { path: '/users', name: 'users', component: DummyComponent, meta: { requiresAdmin: true } },
    ],
  })
  setupGuards(router)
  return router
}

describe('Route Guards', () => {
  beforeEach(() => {
    mockIsAuthenticated.value = false
    mockCurrentUser.value = null
  })

  describe('unauthenticated user redirect', () => {
    it('redirects unauthenticated user from /agents to /login with returnUrl', async () => {
      const router = createTestRouter()
      await router.push('/agents')

      expect(router.currentRoute.value.name).toBe('login')
      expect(router.currentRoute.value.query.returnUrl).toBe('/agents')
    })

    it('redirects unauthenticated user from /users to /login with returnUrl', async () => {
      const router = createTestRouter()
      await router.push('/users')

      expect(router.currentRoute.value.name).toBe('login')
      expect(router.currentRoute.value.query.returnUrl).toBe('/users')
    })

    it('redirects unauthenticated user from /coworks to /login with returnUrl', async () => {
      const router = createTestRouter()
      await router.push('/coworks')

      expect(router.currentRoute.value.name).toBe('login')
      expect(router.currentRoute.value.query.returnUrl).toBe('/coworks')
    })

    it('allows unauthenticated user to access /login', async () => {
      const router = createTestRouter()
      await router.push('/login')

      expect(router.currentRoute.value.name).toBe('login')
      expect(router.currentRoute.value.query.returnUrl).toBeUndefined()
    })
  })

  describe('authenticated user redirect', () => {
    beforeEach(() => {
      mockIsAuthenticated.value = true
      mockCurrentUser.value = { role: 'admin' }
    })

    it('redirects authenticated user from /login to /agents', async () => {
      const router = createTestRouter()
      await router.push('/login')

      expect(router.currentRoute.value.name).toBe('agents')
    })

    it('allows authenticated user to access /agents', async () => {
      const router = createTestRouter()
      await router.push('/agents')

      expect(router.currentRoute.value.name).toBe('agents')
    })
  })

  describe('admin-only route protection', () => {
    it('allows admin user to access /users', async () => {
      mockIsAuthenticated.value = true
      mockCurrentUser.value = { role: 'admin' }

      const router = createTestRouter()
      await router.push('/users')

      expect(router.currentRoute.value.name).toBe('users')
    })

    it('redirects operator from /users to /agents', async () => {
      mockIsAuthenticated.value = true
      mockCurrentUser.value = { role: 'operator' }

      const router = createTestRouter()
      await router.push('/users')

      expect(router.currentRoute.value.name).toBe('agents')
    })

    it('redirects viewer from /users to /agents', async () => {
      mockIsAuthenticated.value = true
      mockCurrentUser.value = { role: 'viewer' }

      const router = createTestRouter()
      await router.push('/users')

      expect(router.currentRoute.value.name).toBe('agents')
    })
  })

  describe('Property 14: 路由守卫重定向保留原始 URL', () => {
    /**
     * **Validates: Requirements 9.2**
     *
     * For any protected route path P, an unauthenticated user accessing P
     * should be redirected to the login page with returnUrl=P preserved.
     */
    it('preserves returnUrl for various protected route paths', async () => {
      await fc.assert(
        fc.asyncProperty(
          fc.constantFrom(
            '/agents',
            '/agents/some-id',
            '/coworks',
            '/mcp',
            '/skills',
            '/stats',
            '/users',
          ),
          async (path: string) => {
            mockIsAuthenticated.value = false
            mockCurrentUser.value = null

            const router = createTestRouter()
            await router.push(path)

            expect(router.currentRoute.value.name).toBe('login')
            expect(router.currentRoute.value.query.returnUrl).toBe(path)
          },
        ),
        { numRuns: 50 },
      )
    })

    it('preserves returnUrl with path parameters', async () => {
      mockIsAuthenticated.value = false
      mockCurrentUser.value = null

      const router = createTestRouter()
      await router.push('/agents/agent-uuid-123')

      expect(router.currentRoute.value.name).toBe('login')
      expect(router.currentRoute.value.query.returnUrl).toBe('/agents/agent-uuid-123')
    })
  })
})
