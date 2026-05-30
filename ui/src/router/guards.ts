import type { Router } from 'vue-router'
import { useAuth } from '@/composables/useAuth'

/**
 * Register global navigation guards on the router.
 *
 * Guard logic:
 * 1. If route is public (meta.public) and user is authenticated → redirect to agent list
 * 2. If route is NOT public and user is NOT authenticated → redirect to /login?returnUrl=<to.fullPath>
 * 3. If route has meta.requiresAdmin and user is not admin → redirect to agent list
 */
export function setupGuards(router: Router): void {
  router.beforeEach((to) => {
    const { isAuthenticated, currentUser } = useAuth()

    // Allow authenticated users to be redirected away from login
    if (to.meta.public && isAuthenticated.value) {
      return { name: 'agents' }
    }

    // Redirect unauthenticated users to login (preserve original path)
    if (!to.meta.public && !isAuthenticated.value) {
      return { name: 'login', query: { returnUrl: to.fullPath } }
    }

    // Redirect non-admin users away from admin-only routes
    if (to.meta.requiresAdmin && currentUser.value?.role !== 'admin') {
      return { name: 'agents' }
    }

    // Allow navigation
    return true
  })
}
