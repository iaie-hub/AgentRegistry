import { ref } from 'vue'
import { fetchAgents } from '@/api/registry'
import type { AgentRecord } from '@/types/agent'

export function useAgents() {
  const agents = ref<AgentRecord[]>([])
  const total = ref(0)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function refresh(params?: { skills?: string; status?: string; mac?: string }) {
    loading.value = true
    error.value = null
    try {
      const response = await fetchAgents(params)
      agents.value = response.agents || []
      total.value = response.total || 0
    } catch (e: any) {
      error.value = e.message || 'Failed to fetch agents'
    } finally {
      loading.value = false
    }
  }

  return {
    agents,
    total,
    loading,
    error,
    refresh
  }
}
