/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<{}, {}, any>
  export default component
}

export {}

declare module 'vue-router' {
  interface RouteMeta {
    /** Route accessible without authentication */
    public?: boolean
    /** Route restricted to admin role */
    requiresAdmin?: boolean
  }
}
