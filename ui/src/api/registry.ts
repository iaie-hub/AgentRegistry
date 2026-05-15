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

// ---------------------------------------------------------------------------
// Message Send
// ---------------------------------------------------------------------------

export interface TopicSendResult {
  topic: string
  success: boolean
  error?: string
  code?: string
}

export interface MessageSendResponse {
  results: TopicSendResult[]
}

export async function sendMessage(payload: {
  topics: string[]
  content: string
  source?: string
}): Promise<MessageSendResponse> {
  const { data } = await api.post('/messages/send', {
    source: 'registry-console',
    ...payload,
  })
  return data
}
