import { api } from './auth'
import type { PaginatedResponse } from './registry'

export interface ClawhubSkill {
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

export interface ClawhubSkillListResponse extends PaginatedResponse {
  skills: ClawhubSkill[]
}

export async function fetchClawhubSkills(params?: {
  page?: number
  page_size?: number
}): Promise<ClawhubSkillListResponse> {
  const { data } = await api.get('/clawhub/skill', { params })
  return data
}

export async function fetchClawhubSkill(skillId: string): Promise<ClawhubSkill> {
  const { data } = await api.get(`/clawhub/skill/${skillId}`)
  return data.skill
}

export async function deleteClawhubSkill(skillId: string): Promise<{ success: boolean; message: string }> {
  const { data } = await api.delete(`/clawhub/skill/${skillId}`)
  return data
}

export async function updateClawhubSkillVisibility(
  skillId: string,
  visibility: 'public' | 'private'
): Promise<{ success: boolean; skill: ClawhubSkill }> {
  const { data } = await api.put(`/clawhub/skill/${skillId}/visibility`, { visibility })
  return data
}

export async function downloadClawhubSkill(skillId: string, filename: string): Promise<void> {
  const response = await api.get(`/clawhub/skill/${skillId}/download`, {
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

export async function uploadClawhubSkill(
  name: string,
  description: string,
  file: File
): Promise<{ success: boolean; skill: ClawhubSkill }> {
  const formData = new FormData()
  formData.append('name', name)
  formData.append('description', description)
  formData.append('file', file)

  const { data } = await api.post('/clawhub/skill', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  })
  return data
}
