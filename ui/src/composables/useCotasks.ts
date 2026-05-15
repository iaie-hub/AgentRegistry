import { ref } from 'vue'
import { fetchCotasks, fetchCotask } from '@/api/registry'
import type { CotaskRecord } from '@/api/registry'

export function useCotasks() {
  const cotasks = ref<CotaskRecord[]>([])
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
      const response = await fetchCotasks({
        page: params?.page ?? page.value,
        page_size: params?.page_size ?? pageSize.value,
      })
      cotasks.value = response.cotasks || []
      total.value = response.total || 0
      count.value = response.count || 0
      page.value = response.page || 1
      pageSize.value = response.page_size || 20
    } catch (e: any) {
      error.value = e.message || 'Failed to fetch cotasks'
    } finally {
      loading.value = false
    }
  }

  async function goToPage(p: number) {
    await refresh({ page: p, page_size: pageSize.value })
  }

  const totalPages = () => Math.ceil(total.value / pageSize.value) || 1

  return {
    cotasks,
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

export function useCotask(taskId: string) {
  const cotask = ref<CotaskRecord | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function load() {
    loading.value = true
    error.value = null
    try {
      cotask.value = await fetchCotask(taskId)
    } catch (e: any) {
      error.value = e.message || 'Cotask not found'
    } finally {
      loading.value = false
    }
  }

  return { cotask, loading, error, load }
}
