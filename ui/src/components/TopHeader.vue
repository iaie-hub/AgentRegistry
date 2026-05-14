<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'

const isConnected = ref(true)
let healthCheckInterval: ReturnType<typeof setInterval> | null = null

async function checkConnection() {
  try {
    const response = await fetch('/api/v1/agents', { method: 'GET', signal: AbortSignal.timeout(5000) })
    isConnected.value = response.ok
  } catch {
    isConnected.value = false
  }
}

onMounted(() => {
  checkConnection()
  healthCheckInterval = setInterval(checkConnection, 15000)
})

onUnmounted(() => {
  if (healthCheckInterval) {
    clearInterval(healthCheckInterval)
  }
})
</script>

<template>
  <header class="fixed top-0 left-16 lg:left-56 right-0 h-14 bg-white border-b border-slate-200 flex items-center justify-between px-6 z-30 transition-all duration-200">
    <h1 class="text-lg font-semibold text-slate-900">Agent Registry</h1>

    <div class="flex items-center gap-2">
      <span
        :class="[
          'inline-block w-2.5 h-2.5 rounded-full',
          isConnected ? 'bg-emerald-500' : 'bg-red-500'
        ]"
        :aria-label="isConnected ? 'Connected' : 'Disconnected'"
      ></span>
      <span class="text-sm text-slate-600">
        {{ isConnected ? 'Connected' : 'Disconnected' }}
      </span>
    </div>
  </header>
</template>
