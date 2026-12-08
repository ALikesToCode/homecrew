import { createPinia } from 'pinia'
import { createApp } from 'vue'

import { configureAuth } from '@/api/client'
import App from '@/App.vue'
import { router } from '@/router'
import { useAuthStore } from '@/stores/auth'

import './styles.css'

const app = createApp(App)
app.use(createPinia())

const auth = useAuthStore()
configureAuth(
  () => auth.token,
  () => {
    auth.logout()
    void router.push({ path: '/login', query: { redirect: router.currentRoute.value.fullPath } })
  },
)
void auth.refresh()

app.use(router)
app.mount('#app')
