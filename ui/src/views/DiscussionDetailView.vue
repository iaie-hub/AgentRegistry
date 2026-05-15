<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useDiscussion } from '../composables/useDiscussions'

const route = useRoute()
const discussionId = computed(() => route.params.id as string)

const { discussion, loading, error, load } = useDiscussion(discussionId.value)

onMounted(() => {
  load()
})

function formatDate(iso: string) {
  return new Date(iso).toLocaleString()
}
</script>

<template>
  <div class="max-w-4xl mx-auto">
    <!-- Back -->
    <router-link
      to="/discussions"
      class="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 transition-colors duration-200 mb-6 cursor-pointer"
    >
      <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M19 12H5" />
        <path d="M12 19l-7-7 7-7" />
      </svg>
      Back to Discussions
    </router-link>

    <!-- Loading -->
    <div v-if="loading" class="flex items-center justify-center py-20">
      <div class="flex items-center gap-3 text-slate-500">
        <svg class="w-5 h-5 animate-spin" viewBox="0 0 24 24" fill="none">
          <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" />
          <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
        </svg>
        <span>Loading discussion...</span>
      </div>
    </div>

    <!-- Error -->
    <div v-else-if="error" class="rounded-lg border border-red-200 bg-red-50 p-6 text-center">
      <svg class="w-10 h-10 mx-auto text-red-400 mb-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="10" />
        <line x1="12" y1="8" x2="12" y2="12" />
        <line x1="12" y1="16" x2="12.01" y2="16" />
      </svg>
      <p class="text-red-700 font-medium">Failed to load discussion</p>
      <p class="text-red-600 text-sm mt-1">{{ error }}</p>
      <button
        class="mt-4 px-4 py-2 text-sm font-medium text-red-700 bg-red-100 rounded-md hover:bg-red-200 transition-colors duration-200 cursor-pointer"
        @click="load"
      >
        Retry
      </button>
    </div>

    <!-- Content -->
    <div v-else-if="discussion" class="space-y-6">
      <!-- Header -->
      <div class="flex items-start gap-3">
        <div class="flex-shrink-0 w-10 h-10 rounded-lg bg-violet-100 flex items-center justify-center">
          <svg class="w-5 h-5 text-violet-600" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M17 8h2a2 2 0 012 2v6a2 2 0 01-2 2h-2v4l-4-4H9a1.994 1.994 0 01-1.414-.586m0 0L11 14h4a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2v4l.586-.586z" />
          </svg>
        </div>
        <div class="flex-1 min-w-0">
          <h1 class="text-2xl font-bold text-slate-900">{{ discussion.topic_name }}</h1>
          <p class="mt-1 text-slate-600 text-sm">{{ discussion.description }}</p>
        </div>
      </div>

      <!-- Overview section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-base font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-4 h-4 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10" />
            <line x1="12" y1="8" x2="12" y2="12" />
            <line x1="12" y1="16" x2="12.01" y2="16" />
          </svg>
          Overview
        </h2>
        <dl class="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-3 text-sm">
          <div>
            <dt class="text-slate-500">Discussion ID</dt>
            <dd class="font-mono text-slate-900 mt-0.5">{{ discussion.discussion_id }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Creator</dt>
            <dd class="font-mono text-slate-900 mt-0.5">{{ discussion.creator_id }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Created At</dt>
            <dd class="text-slate-900 mt-0.5">{{ formatDate(discussion.created_at) }}</dd>
          </div>
          <div>
            <dt class="text-slate-500">Participants</dt>
            <dd class="text-slate-900 mt-0.5 font-medium">{{ discussion.participants.length }}</dd>
          </div>
        </dl>

        <!-- NATS Topic -->
        <div class="mt-4 pt-4 border-t border-slate-100">
          <dt class="text-sm text-slate-500 mb-1">NATS Topic</dt>
          <dd class="font-mono text-sm text-slate-900 bg-slate-50 px-3 py-2 rounded border border-slate-100">{{ discussion.topic }}</dd>
        </div>

        <!-- Tags -->
        <div class="mt-4 pt-4 border-t border-slate-100">
          <dt class="text-sm text-slate-500 mb-2">Tags</dt>
          <div class="flex flex-wrap gap-1.5">
            <span
              v-for="tag in discussion.tags"
              :key="tag"
              class="inline-block px-2.5 py-1 rounded-full text-xs font-medium bg-violet-50 text-violet-700 border border-violet-200"
            >
              {{ tag }}
            </span>
            <span v-if="discussion.tags.length === 0" class="text-sm text-slate-400 italic">No tags</span>
          </div>
        </div>
      </section>

      <!-- Participants section -->
      <section class="rounded-lg border border-slate-200 bg-white p-5">
        <h2 class="text-base font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <svg class="w-4 h-4 text-slate-500" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2" />
            <circle cx="9" cy="7" r="4" />
            <path d="M23 21v-2a4 4 0 00-3-3.87" />
            <path d="M16 3.13a4 4 0 010 7.75" />
          </svg>
          Participants
          <span class="ml-1 inline-flex items-center justify-center w-5 h-5 rounded-full bg-slate-100 text-xs font-medium text-slate-600">
            {{ discussion.participants.length }}
          </span>
        </h2>

        <div v-if="discussion.participants.length === 0" class="text-sm text-slate-400 italic">
          No participants yet
        </div>
        <div v-else class="divide-y divide-slate-100">
          <div
            v-for="(p, idx) in discussion.participants"
            :key="p.agent_id"
            class="flex items-center justify-between py-3"
          >
            <div class="flex items-center gap-3">
              <div class="flex-shrink-0 w-7 h-7 rounded-full bg-violet-100 flex items-center justify-center text-xs font-semibold text-violet-700">
                {{ idx + 1 }}
              </div>
              <div>
                <router-link
                  :to="{ name: 'agent-detail', params: { id: p.agent_id } }"
                  class="font-mono text-sm font-medium text-slate-900 hover:text-indigo-600 transition-colors duration-150 cursor-pointer"
                >
                  {{ p.agent_id }}
                </router-link>
                <div v-if="idx === 0" class="text-xs text-violet-600 font-medium mt-0.5">Creator</div>
              </div>
            </div>
            <span class="text-xs text-slate-500 whitespace-nowrap">Joined {{ formatDate(p.joined_at) }}</span>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
