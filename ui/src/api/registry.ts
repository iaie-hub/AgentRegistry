import axios from 'axios'
import type { AgentRecord, AgentPermissions } from '../types/agent'

const api = axios.create({
  baseURL: '/api/v1',
})

// ---------------------------------------------------------------------------
// Shared pagination types
// ---------------------------------------------------------------------------

export interface PaginationParams {
  page?: number
  page_size?: number
}

export interface PaginatedResponse {
  count: number
  total: number
  page: number
  page_size: number
}

// ---------------------------------------------------------------------------
// Agent APIs
// ---------------------------------------------------------------------------

export interface DiscoverResponse extends PaginatedResponse {
  agents: AgentRecord[]
}

export async function fetchAgents(params?: {
  skills?: string
  status?: string
  mac?: string
} & PaginationParams): Promise<DiscoverResponse> {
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

// ---------------------------------------------------------------------------
// Discussion APIs
// ---------------------------------------------------------------------------

export interface ParticipantEntry {
  agent_id: string
  joined_at: string
}

export interface DiscussionRecord {
  discussion_id: string
  topic: string
  creator_id: string
  topic_name: string
  description: string
  tags: string[]
  created_at: string
  participants: ParticipantEntry[]
}

export interface DiscussionsResponse extends PaginatedResponse {
  discussions: DiscussionRecord[]
}

export async function fetchDiscussions(params?: PaginationParams): Promise<DiscussionsResponse> {
  const { data } = await api.get('/discussions', { params })
  return data
}

export async function fetchDiscussion(discussionId: string): Promise<DiscussionRecord> {
  const { data } = await api.get(`/discussions/${discussionId}`)
  return data
}

export interface CreateDiscussionPayload {
  agent_id: string
  topic_name: string
  description?: string
  tags?: string[]
  conversation?: string[]
}

export interface CreateDiscussionResponse {
  success: boolean
  discussion_id: string
  topic: string
}

export async function createDiscussion(payload: CreateDiscussionPayload): Promise<CreateDiscussionResponse> {
  const { data } = await api.post('/discussions', payload)
  return data
}

// ---------------------------------------------------------------------------
// Cowork APIs
// ---------------------------------------------------------------------------

export interface CoworkRecord {
  task_id: string
  topic: string
  creator_id: string
  task_name: string
  description: string
  required_skills: string[]
  created_at: string
  participants: ParticipantEntry[]
}

export interface CoworksResponse extends PaginatedResponse {
  coworks: CoworkRecord[]
}

export async function fetchCoworks(params?: PaginationParams): Promise<CoworksResponse> {
  const { data } = await api.get('/coworks', { params })
  return data
}

export async function fetchCowork(taskId: string): Promise<CoworkRecord> {
  const { data } = await api.get(`/coworks/${taskId}`)
  return data
}

export interface CreateCoworkPayload {
  agent_id: string
  task_name: string
  description?: string
  required_skills?: string[]
  conversation?: string[]
}

export interface CreateCoworkResponse {
  success: boolean
  task_id: string
  topic: string
}

export async function createCowork(payload: CreateCoworkPayload): Promise<CreateCoworkResponse> {
  const { data } = await api.post('/coworks', payload)
  return data
}
