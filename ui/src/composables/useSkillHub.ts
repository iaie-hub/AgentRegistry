import { ref } from 'vue'
import {
  fetchClawhubSkills,
  deleteClawhubSkill,
  updateClawhubSkillVisibility,
  downloadClawhubSkill,
  uploadClawhubSkill,
  type ClawhubSkill
} from '@/api/skillhub'

export function useSkillHub() {
  const skills = ref<ClawhubSkill[]>([])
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
      const response = await fetchClawhubSkills({
        page: params?.page ?? page.value,
        page_size: params?.page_size ?? pageSize.value,
      })
      skills.value = response.skills || []
      total.value = response.total || 0
      page.value = response.page || 1
      pageSize.value = response.page_size || 20
    } catch (e: any) {
      error.value = e.message || 'Failed to fetch Clawhub skills'
    } finally {
      loading.value = false
    }
  }

  async function goToPage(p: number) {
    await refresh({ page: p, page_size: pageSize.value })
  }

  const totalPages = () => Math.ceil(total.value / pageSize.value) || 1

  async function removeSkill(skillId: string) {
    loading.value = true
    error.value = null
    try {
      await deleteClawhubSkill(skillId)
      // Remove local copy or refresh
      skills.value = skills.value.filter(s => s.id !== skillId)
      total.value = Math.max(0, total.value - 1)
    } catch (e: any) {
      error.value = e.message || 'Failed to delete skill'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function toggleVisibility(skillId: string, currentVisibility: 'public' | 'private') {
    const nextVisibility = currentVisibility === 'public' ? 'private' : 'public'
    loading.value = true
    error.value = null
    try {
      const response = await updateClawhubSkillVisibility(skillId, nextVisibility)
      if (response.success && response.skill) {
        const index = skills.value.findIndex(s => s.id === skillId)
        if (index !== -1) {
          skills.value[index] = response.skill
        }
      }
    } catch (e: any) {
      error.value = e.message || 'Failed to update visibility'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function downloadSkill(skillId: string, filename: string) {
    loading.value = true
    error.value = null
    try {
      await downloadClawhubSkill(skillId, filename)
    } catch (e: any) {
      error.value = e.message || 'Failed to download skill'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function uploadSkill(name: string, description: string, file: File) {
    loading.value = true
    error.value = null
    try {
      const response = await uploadClawhubSkill(name, description, file)
      if (response.success && response.skill) {
        skills.value = [response.skill, ...skills.value]
        total.value += 1
      }
      return response
    } catch (e: any) {
      error.value = e.message || 'Failed to upload skill'
      throw e
    } finally {
      loading.value = false
    }
  }

  return {
    skills,
    total,
    page,
    pageSize,
    totalPages,
    loading,
    error,
    refresh,
    goToPage,
    removeSkill,
    toggleVisibility,
    downloadSkill,
    uploadSkill,
  }
}
