<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { errorMessage } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import { homeFor } from '@/router/access'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const form = ref({
  full_name: '',
  email: '',
  password: '',
  role: 'customer' as 'customer' | 'professional',
  city: '',
  phone: '',
})
const error = ref<string | null>(null)
const busy = ref(false)

async function submit(): Promise<void> {
  busy.value = true
  error.value = null
  try {
    const user = await auth.register({
      ...form.value,
      city: form.value.city || null,
      phone: form.value.phone || null,
    })
    await router.replace(user.role === 'professional' ? '/pro/profile' : homeFor(user.role))
  } catch (e) {
    error.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="card form" style="margin: 0 auto">
    <h1>Create an account</h1>
    <ErrorAlert :message="error" />
    <form @submit.prevent="submit">
      <fieldset class="field" style="border: 0; padding: 0">
        <legend class="small" style="font-weight: 500">I want to</legend>
        <div class="row">
          <button
            type="button"
            class="btn chip small"
            :aria-pressed="form.role === 'customer'"
            @click="form.role = 'customer'"
          >
            Book services
          </button>
          <button
            type="button"
            class="btn chip small"
            :aria-pressed="form.role === 'professional'"
            @click="form.role = 'professional'"
          >
            Offer my services
          </button>
        </div>
      </fieldset>
      <div class="field">
        <label for="name">Full name</label>
        <input id="name" v-model="form.full_name" required minlength="2" autocomplete="name" />
      </div>
      <div class="field">
        <label for="email">E-mail</label>
        <input id="email" v-model="form.email" type="email" required autocomplete="email" />
      </div>
      <div class="field">
        <label for="password">Password (8 characters or more)</label>
        <input
          id="password"
          v-model="form.password"
          type="password"
          required
          minlength="8"
          autocomplete="new-password"
        />
      </div>
      <div class="inline-fields">
        <div class="field">
          <label for="city">City</label>
          <input id="city" v-model="form.city" autocomplete="address-level2" />
        </div>
        <div class="field">
          <label for="phone">Phone</label>
          <input id="phone" v-model="form.phone" type="tel" autocomplete="tel" />
        </div>
      </div>
      <p v-if="form.role === 'professional'" class="small muted">
        After signing up, upload an ID document. An admin checks it before customers can book you.
      </p>
      <button class="btn" type="submit" :disabled="busy">Create account</button>
    </form>
    <p class="small muted" style="margin-top: 1rem">
      Already registered? <RouterLink to="/login">Sign in</RouterLink>
    </p>
  </div>
</template>
