import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

import { checkAccess, type AccessRule } from './access'

declare module 'vue-router' {
  interface RouteMeta extends AccessRule {
    title?: string
  }
}

const ALL = ['customer', 'professional', 'admin'] as const

export const routes: RouteRecordRaw[] = [
  { path: '/', component: () => import('@/views/HomeView.vue'), meta: { title: 'Find help' } },
  { path: '/services/:id', component: () => import('@/views/ServiceView.vue') },
  { path: '/professionals/:id', component: () => import('@/views/ProfessionalView.vue') },
  {
    path: '/login',
    component: () => import('@/views/LoginView.vue'),
    meta: { guestOnly: true, title: 'Sign in' },
  },
  {
    path: '/register',
    component: () => import('@/views/RegisterView.vue'),
    meta: { guestOnly: true, title: 'Create an account' },
  },
  {
    path: '/bookings',
    component: () => import('@/views/MyBookingsView.vue'),
    meta: { roles: ['customer'], title: 'My bookings' },
  },
  {
    path: '/bookings/:id',
    component: () => import('@/views/BookingView.vue'),
    meta: { roles: [...ALL], title: 'Booking' },
  },
  {
    path: '/checkout/fake/:paymentId',
    component: () => import('@/views/FakeCheckoutView.vue'),
    meta: { roles: ['customer'], title: 'Test checkout' },
  },
  {
    path: '/payments/:paymentId/return',
    component: () => import('@/views/PaymentReturnView.vue'),
    meta: { roles: ['customer'], title: 'Payment' },
  },
  {
    path: '/notifications',
    component: () => import('@/views/NotificationsView.vue'),
    meta: { roles: [...ALL], title: 'Notifications' },
  },
  {
    path: '/pro',
    component: () => import('@/views/pro/ProJobsView.vue'),
    meta: { roles: ['professional'], title: 'Jobs' },
  },
  {
    path: '/pro/profile',
    component: () => import('@/views/pro/ProProfileView.vue'),
    meta: { roles: ['professional'], title: 'Profile and availability' },
  },
  {
    path: '/admin',
    component: () => import('@/views/admin/AdminDashboardView.vue'),
    meta: { roles: ['admin'], title: 'Dashboard' },
  },
  {
    path: '/admin/professionals',
    component: () => import('@/views/admin/AdminProfessionalsView.vue'),
    meta: { roles: ['admin'], title: 'Professionals' },
  },
  {
    path: '/admin/catalogue',
    component: () => import('@/views/admin/AdminCatalogueView.vue'),
    meta: { roles: ['admin'], title: 'Catalogue' },
  },
  {
    path: '/admin/users',
    component: () => import('@/views/admin/AdminUsersView.vue'),
    meta: { roles: ['admin'], title: 'Users' },
  },
  {
    path: '/admin/reports',
    component: () => import('@/views/admin/AdminReportsView.vue'),
    meta: { roles: ['admin'], title: 'Reports' },
  },
  {
    path: '/:pathMatch(.*)*',
    component: () => import('@/views/NotFoundView.vue'),
    meta: { title: 'Not found' },
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  return checkAccess(to.meta, { isAuthenticated: auth.isAuthenticated, role: auth.role }, to.fullPath)
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · HomeCrew` : 'HomeCrew'
})
