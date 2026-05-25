import { ref } from 'vue'
import { fetchCoworks, fetchCowork } from '@/api/registry'
import type { CoworkRecord } from '@/api/registry'

export function useCoworks() {
  const coworks = ref<CoworkRecord[]>([])
  const total = ref(0)
  const count = ref(0)
  const page = ref(1)
  const pageSize = ref(20)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function refresh(params?: { page?: number; page_size?: number }) {
    loading.value = true
    error.value = null
    try {
      const response = await fetchCoworks({
        page: params?.page ?? page.value,
        page_size: params?.page_size ?? pageSize.value,
      })
      coworks.value = response.coworks || []
      total.value = response.total || 0
      count.value = response.count || 0
      page.value = response.page || 1
      pageSize.value = response.page_size || 20
    } catch (e: any) {
      error.value = e.message || 'Failed to fetch coworks'
    } finally {
      loading.value = false
    }
  }

  async function goToPage(p: number) {
    await refresh({ page: p, page_size: pageSize.value })
  }

  const totalPages = () => Math.ceil(total.value / pageSize.value) || 1

  return {
    coworks,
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

export function useCowork(coworkId: string) {
  const cowork = ref<CoworkRecord | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function load() {
    loading.value = true
    error.value = null
    try {
      cowork.value = await fetchCowork(coworkId)
    } catch (e: any) {
      error.value = e.message || 'Cowork not found'
    } finally {
      loading.value = false
    }
  }

  return { cowork, loading, error, load }
}
