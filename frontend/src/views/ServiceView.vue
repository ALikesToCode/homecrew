<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { api, errorMessage, unwrap, type Schemas, type Service } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'
import StarRating from '@/components/StarRating.vue'
import { duration, money } from '@/format'

const route = useRoute()
const service = ref<Service | null>(null)
const pros = ref<Schemas['Page_ProfessionalCard_'] | null>(null)
const sort = ref<'rating' | 'price'>('rating')
const city = ref('')
const page = ref(1)
const error = ref<string | null>(null)

async function load(): Promise<void> {
  const id = Number(route.params.id)
  error.value = null
  try {
    service.value = await unwrap(
      api.GET('/api/v1/services/{service_id}', { params: { path: { service_id: id } } }),
    )
    pros.value = await unwrap(
      api.GET('/api/v1/services/{service_id}/professionals', {
        params: {
          path: { service_id: id },
          query: { sort: sort.value, city: city.value || undefined, page: page.value, page_size: 10 },
        },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

watch([() => route.params.id, sort, page], load, { immediate: true })
</script>

<template>
  <ErrorAlert :message="error" />
  <template v-if="service">
    <div class="page-head">
      <p class="small muted">{{ service.category }}</p>
      <h1>{{ service.name }}</h1>
      <p>{{ service.description }}</p>
      <p class="muted small">
        Usually {{ money(service.base_price_minor) }} · takes about {{ duration(service.duration_minutes) }}
      </p>
    </div>

    <div class="row spread" style="margin-bottom: 1rem">
      <h2>Professionals</h2>
      <form class="row" @submit.prevent="page = 1; load()">
        <label for="city" class="sr-only">City</label>
        <input id="city" v-model="city" placeholder="City" style="width: 9rem" />
        <label for="sort" class="sr-only">Sort by</label>
        <select id="sort" v-model="sort" style="width: auto">
          <option value="rating">Best rated</option>
          <option value="price">Lowest price</option>
        </select>
        <button class="btn secondary small" type="submit">Filter</button>
      </form>
    </div>

    <p v-if="pros && pros.total === 0" class="muted">No verified professionals offer this yet.</p>
    <div v-if="pros" class="stack">
      <RouterLink
        v-for="pro in pros.items"
        :key="pro.id"
        :to="{ path: `/professionals/${pro.id}`, query: { service: service.id } }"
        class="card"
        data-testid="professional-card"
      >
        <div class="row spread">
          <div>
            <h3>{{ pro.full_name }}</h3>
            <p class="small muted">{{ pro.city }} · {{ pro.experience_years }} years</p>
          </div>
          <div style="text-align: right">
            <strong>{{ pro.price_minor != null ? money(pro.price_minor) : '' }}</strong>
            <div><StarRating :value="pro.rating_average" :count="pro.rating_count" /></div>
          </div>
        </div>
        <p class="small">{{ pro.bio }}</p>
      </RouterLink>
    </div>
    <PagerNav
      v-if="pros"
      :page="pros.page"
      :page-size="pros.page_size"
      :total="pros.total"
      @change="(p) => (page = p)"
    />
  </template>
</template>
