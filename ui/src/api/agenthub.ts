import { api } from './auth'
import type { PaginatedResponse } from './registry'

export interface ClawhubAgent {
  id: string
  name: string
  description: string
  file_path: string
  file_size: number
  visibility: 'public' | 'private'
  uploader_id: string
  uploader_name: string
  created_at: string
  updated_at: string
  can_manage?: boolean
}

export interface ClawhubAgentListResponse extends PaginatedResponse {
  agents: ClawhubAgent[]
}

export async function fetchClawhubAgents(params?: {
  page?: number
  page_size?: number
}): Promise<ClawhubAgentListResponse> {
  const { data } = await api.get('/clawhub/agent', { params })
  return data
}

export async function fetchClawhubAgent(agentId: string): Promise<ClawhubAgent> {
  const { data } = await api.get(`/clawhub/agent/${agentId}`)
  return data.agent
}

export async function deleteClawhubAgent(agentId: string): Promise<{ success: boolean; message: string }> {
  const { data } = await api.delete(`/clawhub/agent/${agentId}`)
  return data
}

export async function updateClawhubAgentVisibility(
  agentId: string,
  visibility: 'public' | 'private'
): Promise<{ success: boolean; agent: ClawhubAgent }> {
  const { data } = await api.put(`/clawhub/agent/${agentId}/visibility`, { visibility })
  return data
}

export async function downloadClawhubAgent(agentId: string, filename: string): Promise<void> {
  // Use a direct download using browser's anchor tag or Axios blob
  // Since it requires Authorization token header, fetching it via Axios blob is the cleanest way
  const response = await api.get(`/clawhub/agent/${agentId}/download`, {
    responseType: 'blob',
  })
  
  const blob = new Blob([response.data], { type: 'application/zip' })
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', filename.endsWith('.zip') ? filename : `${filename}.zip`)
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
}

export async function uploadClawhubAgent(
  name: string,
  description: string,
  file: File
): Promise<{ success: boolean; agent: ClawhubAgent }> {
  const formData = new FormData()
  formData.append('name', name)
  formData.append('description', description)
  formData.append('file', file)

  const { data } = await api.post('/clawhub/agent', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  })
  return data
}

