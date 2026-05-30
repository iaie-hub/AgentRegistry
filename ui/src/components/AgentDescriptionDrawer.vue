<script setup lang="ts">
import { watch, onUnmounted } from 'vue'
import MarkdownRender from 'markstream-vue'
import 'markstream-vue/index.css'

const props = defineProps<{
  isOpen: boolean
  agentName: string
  description: string
}>()

const emit = defineEmits<{
  close: []
}>()

watch(() => props.isOpen, (val) => {
  if (val) {
    document.body.style.overflow = 'hidden'
  } else {
    document.body.style.overflow = ''
  }
})

onUnmounted(() => {
  document.body.style.overflow = ''
})
</script>

<template>
  <Transition name="drawer-fade">
    <div
      v-if="isOpen"
      class="fixed inset-0 bg-slate-900/40 backdrop-blur-sm z-50 flex justify-end"
      @click="emit('close')"
    >
      <!-- Drawer Panel -->
      <div
        class="drawer-panel w-full max-w-3xl bg-white h-full shadow-2xl flex flex-col border-l border-slate-200"
        @click.stop
      >
        <!-- Drawer Header -->
        <div class="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div>
            <h2 class="text-lg font-bold text-slate-900">{{ agentName }}</h2>
            <p class="text-xs text-slate-500 mt-0.5">Agent Description</p>
          </div>
          <button
            @click="emit('close')"
            class="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-600 transition-colors duration-200 cursor-pointer"
          >
            <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>

        <!-- Drawer Content -->
        <div class="px-6 py-6 overflow-y-auto flex-1 drawer-description-content">
          <MarkdownRender :content="description" html-policy="escape" />
        </div>

        <!-- Drawer Footer -->
        <div class="px-6 py-4 border-t border-slate-100 flex justify-end bg-slate-50">
          <button
            @click="emit('close')"
            class="px-4 py-2 text-sm font-medium text-slate-700 bg-white border border-slate-300 rounded-md hover:bg-slate-50 transition-colors duration-150 cursor-pointer"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.drawer-description-content :deep(.markstream-vue) {
  font-size: 0.875rem;
  line-height: 1.625;
  color: #475569;
}

.drawer-description-content :deep(.markstream-vue p) {
  margin: 0.25rem 0;
}

.drawer-description-content :deep(.markstream-vue h1),
.drawer-description-content :deep(.markstream-vue h2),
.drawer-description-content :deep(.markstream-vue h3),
.drawer-description-content :deep(.markstream-vue h4),
.drawer-description-content :deep(.markstream-vue h5),
.drawer-description-content :deep(.markstream-vue h6) {
  font-size: 0.875rem;
  font-weight: 600;
  margin: 0.5rem 0 0.25rem;
  color: #1e293b;
}

.drawer-description-content :deep(.markstream-vue ul),
.drawer-description-content :deep(.markstream-vue ol) {
  padding-left: 1.25rem;
  margin: 0.25rem 0;
}

.drawer-description-content :deep(.markstream-vue code) {
  font-size: 0.8rem;
  background: #f1f5f9;
  padding: 0.125rem 0.375rem;
  border-radius: 0.25rem;
}

.drawer-description-content :deep(.markstream-vue pre) {
  margin: 0.5rem 0;
  border-radius: 0.375rem;
  overflow-x: auto;
}

.drawer-description-content :deep(.markstream-vue a) {
  color: #4f46e5;
  text-decoration: underline;
}

.drawer-description-content :deep(.markstream-vue blockquote) {
  border-left: 3px solid #e2e8f0;
  padding-left: 0.75rem;
  color: #64748b;
  margin: 0.5rem 0;
}

/* Drawer Transitions */
.drawer-fade-enter-active,
.drawer-fade-leave-active {
  transition: opacity 0.3s ease;
}

.drawer-fade-enter-from,
.drawer-fade-leave-to {
  opacity: 0;
}

.drawer-fade-enter-active .drawer-panel,
.drawer-fade-leave-active .drawer-panel {
  transition: transform 0.3s cubic-bezier(0.16, 1, 0.3, 1);
}

.drawer-fade-enter-from .drawer-panel,
.drawer-fade-leave-to .drawer-panel {
  transform: translateX(100%);
}
</style>
