<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import type { AgentRecord } from '../types/agent'
import StatusBadge from './StatusBadge.vue'
import SkillTag from './SkillTag.vue'

const props = defineProps<{
  agent: AgentRecord
}>()

const router = useRouter()

const hasRestrictedPermissions = computed(() => {
  const perms = props.agent.permissions
  return !perms.allow_create_cowork
})

const allTags = computed(() => {
  const tags = new Set<string>()
  for (const skill of props.agent.card.skills) {
    for (const tag of skill.tags) {
      tags.add(tag)
    }
  }
  return Array.from(tags).slice(0, 6)
})

function navigateToDetail() {
  router.push({ name: 'agent-detail', params: { id: props.agent.card.agent_id } })
}
</script>

<template>
  <div
    class="relative flex flex-col rounded-lg border border-slate-200 bg-white p-4 shadow-sm transition-colors duration-200 hover:border-slate-300 hover:shadow-md cursor-pointer"
    @click="navigateToDetail"
  >
    <!-- Lock icon overlay for restricted permissions -->
    <div
      v-if="hasRestrictedPermissions"
      class="absolute top-3 right-3 text-slate-400"
      title="Some permissions are restricted"
    >
      <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
        <path fill-rule="evenodd" d="M5 9V7a5 5 0 0110 0v2a2 2 0 012 2v5a2 2 0 01-2 2H5a2 2 0 01-2-2v-5a2 2 0 012-2zm8-2v2H7V7a3 3 0 016 0z" clip-rule="evenodd" />
      </svg>
    </div>

    <!-- Header: Name + Status -->
    <div class="flex items-start justify-between gap-2">
      <h3 class="text-sm font-semibold text-slate-900 truncate">{{ agent.card.name }}</h3>
      <StatusBadge :status="agent.card.status" />
    </div>

    <!-- Agent ID -->
    <p class="mt-1 text-xs text-slate-500 font-mono truncate">{{ agent.card.agent_id }}</p>

    <!-- IP Address / Transport -->
    <div class="mt-2 flex items-center gap-1.5">
      <svg xmlns="http://www.w3.org/2000/svg" class="h-3.5 w-3.5 text-slate-400" viewBox="0 0 20 20" fill="currentColor">
        <path fill-rule="evenodd" d="M5.05 3.636a1 1 0 010 1.414 7 7 0 000 9.9 1 1 0 11-1.414 1.414 9 9 0 010-12.728 1 1 0 011.414 0zm9.9 0a1 1 0 011.414 0 9 9 0 010 12.728 1 1 0 11-1.414-1.414 7 7 0 000-9.9 1 1 0 010-1.414zM7.879 6.464a1 1 0 010 1.414 3 3 0 000 4.243 1 1 0 11-1.415 1.414 5 5 0 010-7.07 1 1 0 011.415 0zm4.242 0a1 1 0 011.415 0 5 5 0 010 7.072 1 1 0 01-1.415-1.415 3 3 0 000-4.242 1 1 0 010-1.415zM10 9a1 1 0 100 2 1 1 0 000-2z" clip-rule="evenodd" />
      </svg>
      <span v-if="agent.card.ip && agent.card.ip !== '0.0.0.0'" class="text-xs text-slate-500 font-mono">{{ agent.card.ip }}</span>
      <span v-else class="text-xs text-slate-500 uppercase">{{ agent.card.transport }}</span>
    </div>

    <!-- Skill tags -->
    <div v-if="allTags.length > 0" class="mt-3 flex flex-wrap gap-1">
      <SkillTag v-for="tag in allTags" :key="tag" :tag="tag" />
    </div>
  </div>
</template>
