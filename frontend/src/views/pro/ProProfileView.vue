<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api, authFetch, errorMessage, unwrap, type Schemas, type Service } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { money, WEEKDAYS } from '@/format'

interface Window {
  weekday: number
  start_time: string
  end_time: string
}

const profile = ref<Schemas['ProfileOut'] | null>(null)
const catalogue = ref<Service[]>([])
const prices = ref<Record<number, number | null>>({})
const windows = ref<Window[]>([])
const documents = ref<Schemas['DocumentOut'][]>([])
const docKind = ref<'id_proof' | 'certificate' | 'other'>('id_proof')
const fileInput = ref<HTMLInputElement | null>(null)
const bio = ref('')
const years = ref(0)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)

const short = (t: string) => t.slice(0, 5)

async function load(): Promise<void> {
  try {
    const [p, services, avail, docs] = await Promise.all([
      unwrap(api.GET('/api/v1/me/profile')),
      unwrap(api.GET('/api/v1/services', { params: { query: { page_size: 100 } } })),
      unwrap(api.GET('/api/v1/me/availability')),
      unwrap(api.GET('/api/v1/me/documents')),
    ])
    profile.value = p
    bio.value = p.bio
    years.value = p.experience_years
    catalogue.value = services.items
    prices.value = Object.fromEntries(
      services.items.map((s) => [
        s.id,
        (p.services.find((o) => o.service_id === s.id)?.price_minor ?? null) as number | null,
      ]),
    )
    windows.value = avail.map((w) => ({
      weekday: w.weekday,
      start_time: short(w.start_time),
      end_time: short(w.end_time),
    }))
    documents.value = docs
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function guarded(action: () => Promise<void>, done: string): Promise<void> {
  error.value = null
  notice.value = null
  try {
    await action()
    notice.value = done
  } catch (e) {
    error.value = errorMessage(e)
  }
}

const saveProfile = () =>
  guarded(async () => {
    profile.value = await unwrap(
      api.PATCH('/api/v1/me/profile', { body: { bio: bio.value, experience_years: years.value } }),
    )
  }, 'Profile saved.')

const saveServices = () =>
  guarded(async () => {
    const body = Object.entries(prices.value)
      .filter(([, price]) => price != null && price > 0)
      .map(([id, price]) => ({ service_id: Number(id), price_minor: Math.round(Number(price)) }))
    await unwrap(api.PUT('/api/v1/me/services', { body }))
  }, 'Services saved.')

const saveAvailability = () =>
  guarded(async () => {
    const body = windows.value.map((w) => ({
      weekday: w.weekday,
      start_time: `${w.start_time}:00`,
      end_time: `${w.end_time}:00`,
    }))
    await unwrap(api.PUT('/api/v1/me/availability', { body }))
  }, 'Availability saved.')

const upload = () =>
  guarded(async () => {
    const file = fileInput.value?.files?.[0]
    if (!file) throw new Error('Choose a file first')
    const form = new FormData()
    form.append('file', file)
    form.append('kind', docKind.value)
    await authFetch('/api/v1/me/documents', { method: 'POST', body: form })
    if (fileInput.value) fileInput.value.value = ''
    documents.value = await unwrap(api.GET('/api/v1/me/documents'))
    profile.value = await unwrap(api.GET('/api/v1/me/profile'))
  }, 'Document uploaded.')

function addWindow(): void {
  windows.value.push({ weekday: 0, start_time: '09:00', end_time: '17:00' })
}

function togglePrice(service: Service, on: boolean): void {
  prices.value[service.id] = on ? service.base_price_minor : null
}

onMounted(load)
</script>

<template>
  <div class="page-head row spread">
    <h1>Profile and availability</h1>
    <StatusBadge v-if="profile" :status="profile.verification_status" />
  </div>
  <ErrorAlert :message="error" />
  <p v-if="notice" class="alert" role="status">{{ notice }}</p>
  <p v-if="profile?.verification_status === 'rejected'" class="alert warn">
    Not approved: {{ profile.rejection_reason }}. Upload a clearer document to ask again.
  </p>

  <div class="grid" style="grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); align-items: start">
    <form class="card" @submit.prevent="saveProfile">
      <h2>About you</h2>
      <div class="field">
        <label for="bio">Bio</label>
        <textarea id="bio" v-model="bio" maxlength="2000" />
      </div>
      <div class="field">
        <label for="years">Years of experience</label>
        <input id="years" v-model.number="years" type="number" min="0" max="60" />
      </div>
      <button class="btn" type="submit">Save profile</button>
    </form>

    <section class="card">
      <h2>Verification documents</h2>
      <p class="small muted">PDF, PNG or JPEG, up to 5 MB. Only admins can see them.</p>
      <ul class="small">
        <li v-for="d in documents" :key="d.id">{{ d.original_name }} ({{ d.kind.replace('_', ' ') }})</li>
      </ul>
      <form @submit.prevent="upload">
        <div class="inline-fields">
          <div class="field">
            <label for="kind">Type</label>
            <select id="kind" v-model="docKind">
              <option value="id_proof">ID proof</option>
              <option value="certificate">Certificate</option>
              <option value="other">Other</option>
            </select>
          </div>
          <div class="field">
            <label for="file">File</label>
            <input id="file" ref="fileInput" type="file" accept=".pdf,.png,.jpg,.jpeg" />
          </div>
        </div>
        <button class="btn secondary" type="submit">Upload</button>
      </form>
    </section>

    <form class="card" @submit.prevent="saveServices">
      <h2>Services and prices</h2>
      <table>
        <tbody>
          <tr v-for="s in catalogue" :key="s.id">
            <td>
              <label class="row" style="font-weight: 400">
                <input
                  type="checkbox"
                  style="width: auto"
                  :checked="prices[s.id] != null"
                  @change="togglePrice(s, ($event.target as HTMLInputElement).checked)"
                />
                {{ s.name }}
              </label>
            </td>
            <td style="width: 9rem">
              <label :for="`price-${s.id}`" class="sr-only">Price for {{ s.name }} in paise</label>
              <input
                v-if="prices[s.id] != null"
                :id="`price-${s.id}`"
                v-model.number="prices[s.id]"
                type="number"
                min="100"
                step="100"
              />
              <span v-else class="small muted">{{ money(s.base_price_minor) }}</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="small muted">Prices are in paise (₹1 = 100).</p>
      <button class="btn" type="submit">Save services</button>
    </form>

    <form class="card" @submit.prevent="saveAvailability">
      <h2>Weekly availability</h2>
      <div v-for="(w, i) in windows" :key="i" class="inline-fields" style="align-items: end">
        <div class="field">
          <label :for="`day-${i}`">Day</label>
          <select :id="`day-${i}`" v-model.number="w.weekday">
            <option v-for="(name, d) in WEEKDAYS" :key="d" :value="d">{{ name }}</option>
          </select>
        </div>
        <div class="field">
          <label :for="`from-${i}`">From</label>
          <input :id="`from-${i}`" v-model="w.start_time" type="time" step="1800" />
        </div>
        <div class="field">
          <label :for="`to-${i}`">To</label>
          <input :id="`to-${i}`" v-model="w.end_time" type="time" step="1800" />
        </div>
        <div class="field">
          <button type="button" class="btn danger small" @click="windows.splice(i, 1)">Remove</button>
        </div>
      </div>
      <div class="row">
        <button type="button" class="btn secondary small" @click="addWindow">Add a window</button>
        <button class="btn" type="submit">Save availability</button>
      </div>
    </form>
  </div>
</template>
