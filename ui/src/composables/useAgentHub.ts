import { ref } from 'vue'
import {
  fetchClawhubAgents,
  deleteClawhubAgent,
  updateClawhubAgentVisibility,
  downloadClawhubAgent,
  uploadClawhubAgent,
  type ClawhubAgent
} from '@/api/agenthub'

export function useAgentHub() {
  const agents = ref<ClawhubAgent[]>([])
  const total = ref(0)
  const page = ref(1)
  const pageSize = ref(20)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function refresh(params?: {
    page?: number
    page_size?: number
  }) {
    loading.value = true
    error.value = null
    try {
      const response = await fetchClawhubAgents({
        page: params?.page ?? page.value,
        page_size: params?.page_size ?? pageSize.value,
      })
      agents.value = response.agents || []
      total.value = response.total || 0
      page.value = response.page || 1
      pageSize.value = response.page_size || 20
    } catch (e: any) {
      error.value = e.message || 'Failed to fetch Clawhub agents'
    } finally {
      loading.value = false
    }
  }

  async function goToPage(p: number) {
    await refresh({ page: p, page_size: pageSize.value })
  }

  const totalPages = () => Math.ceil(total.value / pageSize.value) || 1

  async function removeAgent(agentId: string) {
    loading.value = true
    error.value = null
    try {
      await deleteClawhubAgent(agentId)
      // Remove local copy or refresh
      agents.value = agents.value.filter(a => a.id !== agentId)
      total.value = Math.max(0, total.value - 1)
    } catch (e: any) {
      error.value = e.message || 'Failed to delete agent'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function toggleVisibility(agentId: string, currentVisibility: 'public' | 'private') {
    const nextVisibility = currentVisibility === 'public' ? 'private' : 'public'
    loading.value = true
    error.value = null
    try {
      const response = await updateClawhubAgentVisibility(agentId, nextVisibility)
      if (response.success && response.agent) {
        const index = agents.value.findIndex(a => a.id === agentId)
        if (index !== -1) {
          agents.value[index] = response.agent
        }
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to update visibility'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function downloadAgent(agentId: string, filename: string) {
    loading.value = true
    error.value = null
    try {
      await downloadClawhubAgent(agentId, filename)
    } catch (e: any) {
      error.value = e.message || 'Failed to download agent'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function uploadAgent(name: string, description: string, file: File) {
    loading.value = true
    error.value = null
    try {
      const response = await uploadClawhubAgent(name, description, file)
      if (response.success && response.agent) {
        agents.value = [response.agent, ...agents.value]
        total.value += 1
      }
      return response
    } catch (e: any) {
      error.value = e.message || 'Failed to upload agent'
      throw e
    } finally {
      loading.value = false
    }
  }

  return {
    agents,
    total,
    page,
    pageSize,
    totalPages,
    loading,
    error,
    refresh,
    goToPage,
    removeAgent,
    toggleVisibility,
    downloadAgent,
    uploadAgent,
  }
}
