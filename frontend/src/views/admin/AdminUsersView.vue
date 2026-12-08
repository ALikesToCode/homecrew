<script setup lang="ts">
import { ref, watch } from 'vue'

import { api, errorMessage, unwrap, type Role, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'

const role = ref<Role | ''>('')
const q = ref('')
const page = ref(1)
const users = ref<Schemas['Page_UserOut_'] | null>(null)
const error = ref<string | null>(null)

async function load(): Promise<void> {
  try {
    users.value = await unwrap(
      api.GET('/api/v1/admin/users', {
        params: { query: { role: role.value || undefined, q: q.value || undefined, page: page.value } },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function toggle(user: Schemas['UserOut']): Promise<void> {
  error.value = null
  try {
    const path = { params: { path: { user_id: user.id } } }
    await unwrap(
      user.is_blocked
        ? api.POST('/api/v1/admin/users/{user_id}/unblock', path)
        : api.POST('/api/v1/admin/users/{user_id}/block', path),
    )
    await load()
  } catch (e) {
    error.value = errorMessage(e)
  }
}

watch([role, page], load, { immediate: true })
</script>

<template>
  <div class="page-head row spread">
    <h1>Users</h1>
    <form class="row" @submit.prevent="page = 1; load()">
      <label for="q" class="sr-only">Search</label>
      <input id="q" v-model="q" placeholder="Name or e-mail" style="width: 12rem" />
      <label for="role" class="sr-only">Role</label>
      <select id="role" v-model="role" style="width: auto">
        <option value="">All roles</option>
        <option value="customer">Customers</option>
        <option value="professional">Professionals</option>
        <option value="admin">Admins</option>
      </select>
      <button class="btn secondary small" type="submit">Search</button>
    </form>
  </div>
  <ErrorAlert :message="error" />
  <div v-if="users" class="card table-wrap">
    <table>
      <thead>
        <tr>
          <th>Name</th>
          <th>E-mail</th>
          <th>Role</th>
          <th>Status</th>
          <th />
        </tr>
      </thead>
      <tbody>
        <tr v-for="u in users.items" :key="u.id">
          <td>{{ u.full_name }}</td>
          <td>{{ u.email }}</td>
          <td style="text-transform: capitalize">{{ u.role }}</td>
          <td>
            <span class="badge" :class="u.is_blocked ? 'blocked' : 'verified'">
              {{ u.is_blocked ? 'blocked' : 'active' }}
            </span>
          </td>
          <td>
            <button v-if="u.role !== 'admin'" type="button" class="btn secondary small" @click="toggle(u)">
              {{ u.is_blocked ? 'Unblock' : 'Block' }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <PagerNav :page="users.page" :page-size="users.page_size" :total="users.total" @change="(n) => (page = n)" />
  </div>
</template>
