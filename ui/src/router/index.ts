import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', redirect: '/agents' },
  { path: '/agents', name: 'agents', component: () => import('../views/AgentListView.vue') },
  { path: '/agents/:id', name: 'agent-detail', component: () => import('../views/AgentDetailView.vue') },
  { path: '/agents/:id/test', name: 'agent-test', component: () => import('../views/AgentTestView.vue') },
  { path: '/discussions', name: 'discussions', component: () => import('../views/DiscussionListView.vue') },
  { path: '/discussions/:id', name: 'discussion-detail', component: () => import('../views/DiscussionDetailView.vue') },
  { path: '/cotasks', name: 'cotasks', component: () => import('../views/CotaskListView.vue') },
  { path: '/cotasks/:id', name: 'cotask-detail', component: () => import('../views/CotaskDetailView.vue') },
  { path: '/mcp', name: 'mcp', component: () => import('../views/McpPlaceholder.vue') },
  { path: '/skills', name: 'skills', component: () => import('../views/SkillPlaceholder.vue') },
  { path: '/stats', name: 'stats', component: () => import('../views/StatsPlaceholder.vue') },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
