<script setup lang="ts">
import { computed } from 'vue'
import type { AgentStatus } from '../types/agent'

const props = defineProps<{
  status: AgentStatus
}>()

const statusConfig: Record<AgentStatus, { color: string; label: string }> = {
  online: { color: 'bg-emerald-500', label: 'Online' },
  idle: { color: 'bg-blue-500', label: 'Idle' },
  busy: { color: 'bg-amber-500', label: 'Busy' },
  offline: { color: 'bg-slate-400', label: 'Offline' },
}

const config = computed(() => statusConfig[props.status] ?? statusConfig.offline)
</script>

<template>
  <span class="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
    <span
      :class="config.color"
      class="h-2 w-2 rounded-full"
      aria-hidden="true"
    ></span>
    {{ config.label }}
  </span>
</template>
