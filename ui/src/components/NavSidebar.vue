<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth } from '@/composables/useAuth'

const route = useRoute()
const router = useRouter()
const { hasRole, logout, currentUser } = useAuth()

async function handleLogout() {
  await logout()
  router.push('/login')
}

interface NavItem {
  name: string
  route: string
  icon: string
  label: string
  adminOnly?: boolean
}

const navItems: NavItem[] = [
  { name: 'agents', route: '/agents', icon: 'agents', label: 'Agents' },
  { name: 'coworks', route: '/coworks', icon: 'coworks', label: 'Coworks' },
  { name: 'mcp', route: '/mcp', icon: 'mcp', label: 'MCP' },
  { name: 'agenthub', route: '/agenthub', icon: 'agenthub', label: 'AgentHub' },
  { name: 'skillhub', route: '/skillhub', icon: 'skills', label: 'SkillHub' },
  { name: 'stats', route: '/stats', icon: 'stats', label: 'Statistics' },
  { name: 'users', route: '/users', icon: 'users', label: 'Users' },
  { name: 'api-keys', route: '/api-keys', icon: 'key', label: 'API Keys' },
]

const visibleNavItems = computed(() =>
  navItems.filter(item => !item.adminOnly || hasRole('admin'))
)

function isActive(item: NavItem): boolean {
  return route.path.startsWith(item.route)
}

function navigate(item: NavItem) {
  router.push(item.route)
}
</script>

<template>
  <aside class="fixed left-0 top-0 h-full w-16 lg:w-56 bg-slate-900 border-r border-slate-700 flex flex-col z-40 transition-all duration-200">
    <!-- Logo area -->
    <div class="h-14 flex items-center justify-center lg:justify-start lg:px-4 border-b border-slate-700">
      <svg class="w-8 h-8 text-indigo-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
        <path stroke-linecap="round" stroke-linejoin="round" d="M21 7.5l-9-5.25L3 7.5m18 0l-9 5.25m9-5.25v9l-9 5.25M3 7.5l9 5.25M3 7.5v9l9 5.25m0-9v9" />
      </svg>
      <span class="hidden lg:block ml-2 text-sm font-semibold text-white truncate">Agent Registry</span>
    </div>

    <!-- Navigation items -->
    <nav class="flex-1 py-4 space-y-1 px-2">
      <button
        v-for="item in visibleNavItems"
        :key="item.name"
        @click="navigate(item)"
        :class="[
          'w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors duration-150 cursor-pointer',
          isActive(item)
            ? 'bg-indigo-600 text-white'
            : 'text-slate-400 hover:text-white hover:bg-slate-800'
        ]"
        :aria-current="isActive(item) ? 'page' : undefined"
      >
        <!-- Agents icon -->
        <svg v-if="item.icon === 'agents'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M15 19.128a9.38 9.38 0 002.625.372 9.337 9.337 0 004.121-.952 4.125 4.125 0 00-7.533-2.493M15 19.128v-.003c0-1.113-.285-2.16-.786-3.07M15 19.128v.106A12.318 12.318 0 018.624 21c-2.331 0-4.512-.645-6.374-1.766l-.001-.109a6.375 6.375 0 0111.964-3.07M12 6.375a3.375 3.375 0 11-6.75 0 3.375 3.375 0 016.75 0zm8.25 2.25a2.625 2.625 0 11-5.25 0 2.625 2.625 0 015.25 0z" />
        </svg>

        <!-- Coworks icon -->
        <svg v-if="item.icon === 'coworks'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
        </svg>

        <!-- MCP icon -->
        <svg v-if="item.icon === 'mcp'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M5.25 14.25h13.5m-13.5 0a3 3 0 01-3-3m3 3a3 3 0 100 6h13.5a3 3 0 100-6m-16.5-3a3 3 0 013-3h13.5a3 3 0 013 3m-19.5 0a4.5 4.5 0 01.9-2.7L5.737 5.1a3.375 3.375 0 012.7-1.35h7.126c1.062 0 2.062.5 2.7 1.35l2.587 3.45a4.5 4.5 0 01.9 2.7m0 0a3 3 0 01-3 3m0 3h.008v.008h-.008v-.008zm0-6h.008v.008h-.008v-.008zm-3 6h.008v.008h-.008v-.008zm0-6h.008v.008h-.008v-.008z" />
        </svg>

        <!-- Skills icon -->
        <svg v-if="item.icon === 'skills'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09zM18.259 8.715L18 9.75l-.259-1.035a3.375 3.375 0 00-2.455-2.456L14.25 6l1.036-.259a3.375 3.375 0 002.455-2.456L18 2.25l.259 1.035a3.375 3.375 0 002.455 2.456L21.75 6l-1.036.259a3.375 3.375 0 00-2.455 2.456zM16.894 20.567L16.5 21.75l-.394-1.183a2.25 2.25 0 00-1.423-1.423L13.5 18.75l1.183-.394a2.25 2.25 0 001.423-1.423l.394-1.183.394 1.183a2.25 2.25 0 001.423 1.423l1.183.394-1.183.394a2.25 2.25 0 00-1.423 1.423z" />
        </svg>

        <!-- AgentHub icon -->
        <svg v-if="item.icon === 'agenthub'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M12 16.5V9.75m0 0l3 3m-3-3l-3 3M6.75 19.5a4.5 4.5 0 01-1.41-8.775 5.25 5.25 0 0110.233-2.33 3 3 0 013.758 3.848A3.752 3.752 0 0118 19.5H6.75z" />
        </svg>

        <!-- Stats icon -->
        <svg v-if="item.icon === 'stats'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M3 13.125C3 12.504 3.504 12 4.125 12h2.25c.621 0 1.125.504 1.125 1.125v6.75C7.5 20.496 6.996 21 6.375 21h-2.25A1.125 1.125 0 013 19.875v-6.75zM9.75 8.625c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125v11.25c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 01-1.125-1.125V8.625zM16.5 4.125c0-.621.504-1.125 1.125-1.125h2.25C20.496 3 21 3.504 21 4.125v15.75c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 01-1.125-1.125V4.125z" />
        </svg>

        <!-- Users icon -->
        <svg v-if="item.icon === 'users'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M18 18.72a9.094 9.094 0 003.741-.479 3 3 0 00-4.682-2.72m.94 3.198l.001.031c0 .225-.012.447-.037.666A11.944 11.944 0 0112 21c-2.17 0-4.207-.576-5.963-1.584A6.062 6.062 0 016 18.719m12 0a5.971 5.971 0 00-.941-3.197m0 0A5.995 5.995 0 0012 12.75a5.995 5.995 0 00-5.058 2.772m0 0a3 3 0 00-4.681 2.72 8.986 8.986 0 003.74.477m.94-3.197a5.971 5.971 0 00-.94 3.197M15 6.75a3 3 0 11-6 0 3 3 0 016 0zm6 3a2.25 2.25 0 11-4.5 0 2.25 2.25 0 014.5 0zm-13.5 0a2.25 2.25 0 11-4.5 0 2.25 2.25 0 014.5 0z" />
        </svg>

        <!-- API Keys icon -->
        <svg v-if="item.icon === 'key'" class="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z" />
        </svg>

        <span class="hidden lg:block truncate">{{ item.label }}</span>
      </button>
    </nav>

    <!-- Fused User profile & Logout area -->
    <div class="p-3 border-t border-slate-800 mt-auto flex items-center justify-center lg:justify-between gap-2 min-h-[56px]">
      <!-- Left side: Avatar + User Info (Only shown side by side when expanded) -->
      <div class="flex items-center gap-3 min-w-0">
        <!-- Avatar circle with user's initial (acts as logout on hover when collapsed) -->
        <button
          @click="handleLogout"
          class="lg:pointer-events-none w-8 h-8 rounded-full bg-indigo-600 flex items-center justify-center text-white text-xs font-bold flex-shrink-0 cursor-pointer lg:cursor-default relative group"
          title="Logout"
        >
          <!-- User initial -->
          <span class="group-hover:hidden lg:group-hover:inline">{{ currentUser?.username?.charAt(0).toUpperCase() || 'U' }}</span>
          <!-- Logout icon on hover (only when collapsed) -->
          <svg class="hidden group-hover:block lg:group-hover:hidden w-4 h-4 text-white" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
            <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 9V5.25A2.25 2.25 0 0013.5 3h-6a2.25 2.25 0 00-2.25 2.25v13.5A2.25 2.25 0 007.5 21h6a2.25 2.25 0 002.25-2.25V15m3 0l3-3m0 0l-3-3m3 3H9" />
          </svg>
        </button>
        <!-- Username and role details (only shown when expanded) -->
        <div class="hidden lg:flex flex-col min-w-0">
          <span class="text-xs font-semibold text-white truncate w-24">{{ currentUser?.username }}</span>
          <span class="text-[10px] text-slate-400 font-medium capitalize">{{ currentUser?.role }}</span>
        </div>
      </div>
      
      <!-- Right side: Logout Button (only shown when expanded) -->
      <button
        @click="handleLogout"
        class="hidden lg:flex w-10 h-10 rounded-lg items-center justify-center text-slate-400 hover:text-red-400 hover:bg-red-950/30 transition-colors duration-150 cursor-pointer flex-shrink-0"
        title="Logout"
      >
        <svg class="w-6 h-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
          <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 9V5.25A2.25 2.25 0 0013.5 3h-6a2.25 2.25 0 00-2.25 2.25v13.5A2.25 2.25 0 007.5 21h6a2.25 2.25 0 002.25-2.25V15m3 0l3-3m0 0l-3-3m3 3H9" />
        </svg>
      </button>
    </div>
  </aside>
</template>
