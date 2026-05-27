<script setup lang="ts">
import NavSidebar from './components/NavSidebar.vue'
import TopHeader from './components/TopHeader.vue'
import { useAuth } from '@/composables/useAuth'

const { isAuthenticated } = useAuth()
</script>

<template>
  <div id="app" class="min-h-screen bg-slate-50">
    <NavSidebar v-if="isAuthenticated" />
    <TopHeader v-if="isAuthenticated" />

    <!-- Main content area -->
    <main
      :class="[
        'min-h-screen transition-all duration-200',
        isAuthenticated ? 'ml-16 lg:ml-56 pt-14' : ''
      ]"
    >
      <div :class="isAuthenticated ? 'p-6' : ''">
        <router-view />
      </div>
    </main>
  </div>
</template>
