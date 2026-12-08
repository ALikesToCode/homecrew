<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView, useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()

const links = computed(() => {
  switch (auth.role) {
    case 'admin':
      return [
        { to: '/admin', label: 'Dashboard' },
        { to: '/admin/professionals', label: 'Professionals' },
        { to: '/admin/catalogue', label: 'Catalogue' },
        { to: '/admin/users', label: 'Users' },
        { to: '/admin/reports', label: 'Reports' },
      ]
    case 'professional':
      return [
        { to: '/pro', label: 'Jobs' },
        { to: '/pro/profile', label: 'Profile' },
      ]
    case 'customer':
      return [
        { to: '/', label: 'Find help' },
        { to: '/bookings', label: 'My bookings' },
      ]
    default:
      return [{ to: '/', label: 'Find help' }]
  }
})

function signOut(): void {
  auth.logout()
  void router.push('/')
}
</script>

<template>
  <header class="site-header">
    <div class="container">
      <RouterLink to="/" class="brand">
        <img src="/favicon.svg" alt="" width="28" height="28" />
        HomeCrew
      </RouterLink>
      <nav class="nav" aria-label="Main">
        <RouterLink v-for="link in links" :key="link.to" :to="link.to">{{ link.label }}</RouterLink>
      </nav>
      <div class="row">
        <template v-if="auth.isAuthenticated">
          <RouterLink to="/notifications" class="btn chip small">Notifications</RouterLink>
          <span class="muted small" data-testid="signed-in-as">{{ auth.user?.full_name }}</span>
          <button type="button" class="btn secondary small" @click="signOut">Sign out</button>
        </template>
        <template v-else>
          <RouterLink to="/login" class="btn secondary small">Sign in</RouterLink>
          <RouterLink to="/register" class="btn small">Join</RouterLink>
        </template>
      </div>
    </div>
  </header>
  <main class="container">
    <RouterView />
  </main>
</template>
