<script setup lang="ts">
import { ref, watch } from 'vue'

import { api, downloadFile, errorMessage, unwrap, type Schemas } from '@/api/client'
import ErrorAlert from '@/components/ErrorAlert.vue'
import PagerNav from '@/components/PagerNav.vue'
import StatusBadge from '@/components/StatusBadge.vue'

type Status = Schemas['AdminProfessionalOut']['verification_status']
const status = ref<Status | ''>('pending')
const page = ref(1)
const pros = ref<Schemas['Page_AdminProfessionalOut_'] | null>(null)
const docs = ref<Record<number, Schemas['DocumentOut'][]>>({})
const error = ref<string | null>(null)

async function load(): Promise<void> {
  try {
    pros.value = await unwrap(
      api.GET('/api/v1/admin/professionals', {
        params: { query: { status: status.value || undefined, page: page.value } },
      }),
    )
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function showDocs(userId: number): Promise<void> {
  docs.value[userId] = await unwrap(
    api.GET('/api/v1/admin/professionals/{user_id}/documents', {
      params: { path: { user_id: userId } },
    }),
  )
}

async function act(run: () => Promise<unknown>): Promise<void> {
  error.value = null
  try {
    await run()
    await load()
  } catch (e) {
    error.value = errorMessage(e)
  }
}

const verify = (id: number) =>
  act(() =>
    unwrap(api.POST('/api/v1/admin/professionals/{user_id}/verify', { params: { path: { user_id: id } } })),
  )

function reject(id: number): void {
  const reason = window.prompt('Why is this profile not approved? The professional sees this.')
  if (!reason || reason.trim().length < 3) return
  void act(() =>
    unwrap(
      api.POST('/api/v1/admin/professionals/{user_id}/reject', {
        params: { path: { user_id: id } },
        body: { reason: reason.trim() },
      }),
    ),
  )
}

const setBlocked = (id: number, blocked: boolean) =>
  act(() =>
    blocked
      ? unwrap(api.POST('/api/v1/admin/users/{user_id}/block', { params: { path: { user_id: id } } }))
      : unwrap(api.POST('/api/v1/admin/users/{user_id}/unblock', { params: { path: { user_id: id } } })),
  )

watch([status, page], load, { immediate: true })
</script>

<template>
  <div class="page-head row spread">
    <h1>Professionals</h1>
    <label class="row" style="font-weight: 400">
      Status
      <select v-model="status" style="width: auto" @change="page = 1">
        <option value="pending">Pending</option>
        <option value="verified">Verified</option>
        <option value="rejected">Rejected</option>
        <option value="">All</option>
      </select>
    </label>
  </div>
  <ErrorAlert :message="error" />
  <p v-if="pros && pros.total === 0" class="muted">Nobody in this list.</p>
  <div v-if="pros" class="stack">
    <article v-for="p in pros.items" :key="p.user.id" class="card">
      <div class="row spread">
        <div>
          <h3>{{ p.user.full_name }}</h3>
          <p class="small muted">
            {{ p.user.email }} · {{ p.user.city ?? 'no city' }} · {{ p.experience_years }} years ·
            {{ p.services.map((s) => s.name).join(', ') || 'no services yet' }}
          </p>
          <p v-if="p.rejection_reason" class="small">Rejected: {{ p.rejection_reason }}</p>
        </div>
        <div class="row">
          <StatusBadge :status="p.verification_status" />
          <StatusBadge v-if="p.user.is_blocked" status="blocked" />
        </div>
      </div>
      <div class="row">
        <button type="button" class="btn chip small" @click="showDocs(p.user.id)">
          Documents ({{ p.document_count }})
        </button>
        <button
          v-if="p.verification_status !== 'verified'"
          type="button"
          class="btn small"
          @click="verify(p.user.id)"
        >
          Verify
        </button>
        <button
          v-if="p.verification_status !== 'rejected'"
          type="button"
          class="btn danger small"
          @click="reject(p.user.id)"
        >
          Reject
        </button>
        <button
          type="button"
          class="btn secondary small"
          @click="setBlocked(p.user.id, !p.user.is_blocked)"
        >
          {{ p.user.is_blocked ? 'Unblock' : 'Block' }}
        </button>
      </div>
      <ul v-if="docs[p.user.id]" class="small">
        <li v-for="d in docs[p.user.id]" :key="d.id">
          <button
            type="button"
            class="btn chip small"
            @click="downloadFile(`/api/v1/documents/${d.id}/file`, d.original_name)"
          >
            {{ d.original_name }}
          </button>
          {{ d.kind.replace('_', ' ') }} · {{ Math.ceil(d.size_bytes / 1024) }} KB
        </li>
      </ul>
    </article>
  </div>
  <PagerNav
    v-if="pros"
    :page="pros.page"
    :page-size="pros.page_size"
    :total="pros.total"
    @change="(n) => (page = n)"
  />
</template>
