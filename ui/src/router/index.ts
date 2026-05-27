import { createRouter, createWebHistory } from 'vue-router'
import { setupGuards } from './guards'

const routes = [
  { path: '/', redirect: '/agents' },
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/LoginView.vue'),
    meta: { public: true },
  },
  { path: '/agents', name: 'agents', component: () => import('../views/AgentListView.vue') },
  { path: '/agents/:id', name: 'agent-detail', component: () => import('../views/AgentDetailView.vue') },
  { path: '/agents/:id/test', name: 'agent-test', component: () => import('../views/AgentTestView.vue') },
  { path: '/coworks', name: 'coworks', component: () => import('../views/CoworkListView.vue') },
  { path: '/coworks/:id', name: 'cowork-detail', component: () => import('../views/CoworkDetailView.vue') },
  { path: '/mcp', name: 'mcp', component: () => import('../views/McpPlaceholder.vue') },
  { path: '/skills', name: 'skills', component: () => import('../views/SkillPlaceholder.vue') },
  { path: '/stats', name: 'stats', component: () => import('../views/StatsPlaceholder.vue') },
  {
    path: '/users',
    name: 'users',
    component: () => import('../views/UserListView.vue'),
  },
  {
    path: '/api-keys',
    name: 'api-keys',
    component: () => import('../views/ApiKeyListView.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

setupGuards(router)

export default router
