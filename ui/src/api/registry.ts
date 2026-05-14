import axios from 'axios'
import type { AgentRecord, AgentPermissions } from '../types/agent'

const api = axios.create({
  baseURL: '/api/v1',
})

export interface DiscoverResponse {
  agents: AgentRecord[]
  total: number
}

export async function fetchAgents(params?: {
  skills?: string
  status?: string
  mac?: string
}): Promise<DiscoverResponse> {
  const { data } = await api.get('/agents', { params })
  return data
}

export async function fetchAgent(agentId: string): Promise<AgentRecord> {
  const { data } = await api.get(`/agents/${agentId}`)
  return data
}

export async function updatePermissions(
  agentId: string,
  permissions: Partial<AgentPermissions>
): Promise<{ success: boolean; permissions: AgentPermissions }> {
  const { data } = await api.patch(`/agents/${agentId}/permissions`, permissions)
  return data
}
