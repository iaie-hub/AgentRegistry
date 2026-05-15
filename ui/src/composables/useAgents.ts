import { ref } from 'vue'
import { fetchAgents } from '@/api/registry'
import type { AgentRecord } from '@/types/agent'

export function useAgents() {
  const agents = ref<AgentRecord[]>([])
  const total = ref(0)
  const count = ref(0)
  const page = ref(1)
  const pageSize = ref(20)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function refresh(params?: {
    skills?: string
    status?: string
    mac?: string
    page?: number
    page_size?: number
  }) {
    loading.value = true
    error.value = null
    try {
      const response = await fetchAgents({
        ...params,
        page: params?.page ?? page.value,
        page_size: params?.page_size ?? pageSize.value,
      })
      agents.value = response.agents || []
      total.value = response.total || 0
      count.value = response.count || 0
      page.value = response.page || 1
      pageSize.value = response.page_size || 20
    } catch (e: any) {
      error.value = e.message || 'Failed to fetch agents'
    } finally {
      loading.value = false
    }
  }

  async function goToPage(p: number) {
    await refresh({ page: p, page_size: pageSize.value })
  }

  const totalPages = () => Math.ceil(total.value / pageSize.value) || 1

  return {
    agents,
    total,
    count,
    page,
    pageSize,
    totalPages,
    loading,
    error,
    refresh,
    goToPage,
  }
}
