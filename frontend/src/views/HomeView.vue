<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { api, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'
import { duration, money } from '@/format'

const route = useRoute()
const router = useRouter()

const query = ref(typeof route.query.q === 'string' ? route.query.q : '')
const category = ref(typeof route.query.category === 'string' ? route.query.category : '')
const page = ref(Number(route.query.page) || 1)
const categories = ref<string[]>([])
const results = ref<Schemas['Page_ServiceOut_'] | null>(null)
const error = ref<string | null>(null)
const loading = ref(false)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    results.value = await unwrap(
      api.GET('/api/v1/services', {
        params: {
          query: {
            q: query.value || undefined,
            category: category.value || undefined,
            page: page.value,
            page_size: 12,
          },
        },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  } finally {
    loading.value = false
  }
}

function search(): void {
  page.value = 1
  void router.replace({
    query: { q: query.value || undefined, category: category.value || undefined },
  })
}

function pick(name: string): void {
  category.value = category.value === name ? '' : name
  search()
}

watch(
  () => route.query,
  (q) => {
    query.value = typeof q.q === 'string' ? q.q : ''
    category.value = typeof q.category === 'string' ? q.category : ''
    page.value = Number(q.page) || 1
    void load()
  },
)

onMounted(async () => {
  void load()
  try {
    categories.value = await unwrap(api.GET('/api/v1/services/categories'))
  } catch {
    categories.value = []
  }
})
</script>

<template>
  <section class="hero">
    <h1>Book a verified professional for jobs around the home</h1>
    <p>Pick a service, choose a free slot, pay once the work is done.</p>
    <form role="search" @submit.prevent="search">
      <label for="q" class="sr-only">Search services</label>
      <input id="q" v-model="query" type="search" placeholder="Leak, fan, deep clean…" />
      <button type="submit" class="btn">Search</button>
    </form>
  </section>

  <div class="row" style="margin-bottom: 1.25rem">
    <button
      v-for="name in categories"
      :key="name"
      type="button"
      class="btn chip small"
      :aria-pressed="category === name"
      @click="pick(name)"
    >
      {{ name }}
    </button>
  </div>

  <ErrorAlert :message="error" />
  <p v-if="loading && !results" class="muted">Loading services…</p>
  <p v-else-if="results && results.total === 0" class="muted">No services match that search.</p>

  <div v-if="results" class="grid">
    <RouterLink
      v-for="service in results.items"
      :key="service.id"
      :to="`/services/${service.id}`"
      class="card"
      data-testid="service-card"
    >
      <p class="small muted">{{ service.category }}</p>
      <h3>{{ service.name }}</h3>
      <p class="small">{{ service.description }}</p>
      <p class="small muted">From {{ money(service.base_price_minor) }} · {{ duration(service.duration_minutes) }}</p>
    </RouterLink>
  </div>
  <PagerNav
    v-if="results"
    :page="results.page"
    :page-size="results.page_size"
    :total="results.total"
    @change="(p) => router.replace({ query: { ...route.query, page: p } })"
  />
</template>
