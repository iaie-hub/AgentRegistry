import { ref } from 'vue'
import { fetchDiscussions, fetchDiscussion } from '@/api/registry'
import type { DiscussionRecord } from '@/api/registry'

export function useDiscussions() {
  const discussions = ref<DiscussionRecord[]>([])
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
      const response = await fetchDiscussions({
        page: params?.page ?? page.value,
        page_size: params?.page_size ?? pageSize.value,
      })
      discussions.value = response.discussions || []
      total.value = response.total || 0
      count.value = response.count || 0
      page.value = response.page || 1
      pageSize.value = response.page_size || 20
    } catch (e: any) {
      error.value = e.message || 'Failed to fetch discussions'
    } finally {
      loading.value = false
    }
  }

  async function goToPage(p: number) {
    await refresh({ page: p, page_size: pageSize.value })
  }

  const totalPages = () => Math.ceil(total.value / pageSize.value) || 1

  return {
    discussions,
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

export function useDiscussion(discussionId: string) {
  const discussion = ref<DiscussionRecord | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function load() {
    loading.value = true
    error.value = null
    try {
      discussion.value = await fetchDiscussion(discussionId)
    } catch (e: any) {
      error.value = e.message || 'Discussion not found'
    } finally {
      loading.value = false
    }
  }

  return { discussion, loading, error, load }
}
