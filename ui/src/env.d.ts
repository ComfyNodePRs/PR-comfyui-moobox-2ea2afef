/// <reference types="vite/client" />

/** Build stamp injected by vite.config.mts (undefined when the source is not built by Vite). */
declare const __LM_UI_BUILD__: string | undefined

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<object, object, unknown>
  export default component
}
