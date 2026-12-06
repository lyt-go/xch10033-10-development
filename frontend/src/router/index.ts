import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import SoilPollutionDashboard from '@/views/SoilPollutionDashboard.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import FieldHandoverView from '@/views/FieldHandoverView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/dashboard', name: 'dashboard', component: SoilPollutionDashboard },
    { path: '/field-handover', name: 'field-handover', component: FieldHandoverView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
