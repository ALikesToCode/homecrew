<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, errorMessage, unwrap, type Schemas, type Service } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'
import { duration, money } from '@/format'

const services = ref<Schemas['Page_ServiceOut_'] | null>(null)
const page = ref(1)
const error = ref<string | null>(null)
const blank = (): Schemas['ServiceCreate'] => ({
  name: '',
  category: '',
  description: '',
  base_price_minor: 50000,
  duration_minutes: 60,
})
const draft = ref(blank())

async function load(): Promise<void> {
  try {
    services.value = await unwrap(
      api.GET('/api/v1/admin/services', { params: { query: { page: page.value, page_size: 50 } } }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function create(): Promise<void> {
  error.value = null
  try {
    await unwrap(api.POST('/api/v1/admin/services', { body: draft.value }))
    draft.value = blank()
    await load()
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function update(service: Service, body: Schemas['ServiceUpdate']): Promise<void> {
  error.value = null
  try {
    await unwrap(
      api.PATCH('/api/v1/admin/services/{service_id}', {
        params: { path: { service_id: service.id } },
        body,
      }),
    )
    await load()
  } catch (e) {
    error.value = errorMessage(e)
  }
}

function editPrice(service: Service): void {
  const answer = window.prompt(`New base price for ${service.name}, in paise`, String(service.base_price_minor))
  if (answer && Number(answer) > 0) void update(service, { base_price_minor: Math.round(Number(answer)) })
}

onMounted(load)
</script>

<template>
  <div class="page-head">
    <h1>Catalogue</h1>
  </div>
  <ErrorAlert :message="error" />
  <div class="card table-wrap" style="margin-bottom: 1.5rem">
    <table>
      <thead>
        <tr>
          <th>Service</th>
          <th>Category</th>
          <th>Base price</th>
          <th>Duration</th>
          <th>Status</th>
          <th />
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in services?.items ?? []" :key="s.id">
          <td>{{ s.name }}</td>
          <td>{{ s.category }}</td>
          <td>{{ money(s.base_price_minor) }}</td>
          <td>{{ duration(s.duration_minutes) }}</td>
          <td>
            <span class="badge" :class="s.is_active ? 'verified' : 'cancelled'">
              {{ s.is_active ? 'active' : 'hidden' }}
            </span>
          </td>
          <td class="row">
            <button type="button" class="btn chip small" @click="editPrice(s)">Price</button>
            <button type="button" class="btn secondary small" @click="update(s, { is_active: !s.is_active })">
              {{ s.is_active ? 'Hide' : 'Show' }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <PagerNav
      v-if="services"
      :page="services.page"
      :page-size="services.page_size"
      :total="services.total"
      @change="(n) => { page = n; load() }"
    />
  </div>

  <form class="card form" style="max-width: 560px" @submit.prevent="create">
    <h2>Add a service</h2>
    <div class="inline-fields">
      <div class="field">
        <label for="name">Name</label>
        <input id="name" v-model="draft.name" required minlength="2" />
      </div>
      <div class="field">
        <label for="category">Category</label>
        <input id="category" v-model="draft.category" required minlength="2" />
      </div>
    </div>
    <div class="field">
      <label for="description">Description</label>
      <textarea id="description" v-model="draft.description" maxlength="2000" />
    </div>
    <div class="inline-fields">
      <div class="field">
        <label for="price">Base price (paise)</label>
        <input id="price" v-model.number="draft.base_price_minor" type="number" min="100" step="100" required />
      </div>
      <div class="field">
        <label for="duration">Duration (minutes)</label>
        <input id="duration" v-model.number="draft.duration_minutes" type="number" min="15" max="480" step="15" required />
      </div>
    </div>
    <button class="btn" type="submit">Add service</button>
  </form>
</template>
