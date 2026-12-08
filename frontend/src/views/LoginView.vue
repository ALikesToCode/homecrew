<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { errorMessage } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { homeFor, safeRedirect } from '@/router/access'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const error = ref<string | null>(null)
const busy = ref(false)

async function submit(): Promise<void> {
  busy.value = true
  error.value = null
  try {
    const user = await auth.login(email.value, password.value)
    await router.replace(safeRedirect(route.query.redirect) ?? homeFor(user.role))
  } catch (e) {
    error.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="card form" style="margin: 0 auto">
    <h1>Sign in</h1>
    <ErrorAlert :message="error" />
    <form @submit.prevent="submit">
      <div class="field">
        <label for="email">E-mail</label>
        <input id="email" v-model="email" type="email" autocomplete="username" required />
      </div>
      <div class="field">
        <label for="password">Password</label>
        <input
          id="password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          required
        />
      </div>
      <button class="btn" type="submit" :disabled="busy">Sign in</button>
    </form>
    <p class="small muted" style="margin-top: 1rem">
      New here? <RouterLink to="/register">Create an account</RouterLink>
    </p>
  </div>
</template>
