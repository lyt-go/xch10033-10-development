<template>
  <section class="page" data-module="field-handover">
    <header class="page-head">
      <div>
        <h2>外业点位移交通道</h2>
        <p class="page-desc">
          借调测组凭点位移交回执临时接管批准地块的点位当班采样；授权按「地块 + 点位」双键锁定，
          瓶签号幂等，实际采样人与采样时间首次提交即固化，交还后原测组可用原号接续补交。
        </p>
      </div>
    </header>

    <nav class="tab-bar" role="tablist">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        class="tab-btn"
        :class="{ active: activeTab === tab.key }"
        type="button"
        :data-testid="`tab-${tab.key}`"
        @click="activeTab = tab.key"
      >
        {{ tab.label }}
      </button>
    </nav>

    <p v-if="errorMessage" class="error-text" data-testid="handover-error">{{ errorMessage }}</p>
    <p v-if="successMessage" class="success-text" data-testid="handover-success">{{ successMessage }}</p>

    <!-- ========== 页签一：点位移交回执 ========== -->
    <div v-show="activeTab === 'receipt'" class="tab-panel">
      <div class="panel-grid">
        <form class="modal form-card" data-testid="receipt-form" @submit.prevent="createReceipt">
          <h3>签发点位移交回执</h3>
          <label v-for="field in receiptFields" :key="field" class="create-field">
            <span>{{ field }}</span>
            <input v-model="receiptForm[field]" :data-testid="`receipt-${field}`"
                   :required="['回执编号', '关联地块', '点位编号', '原测组', '借调测组', '授权班次'].includes(field)" />
          </label>
          <button class="btn primary" type="submit" :disabled="busy">签发回执</button>
        </form>

        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>回执编号</th><th>地块/点位</th><th>原测组</th><th>借调测组</th><th>巡查表</th><th>状态</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr v-for="row in receipts" :key="String(row.id)" :data-status="String(row.status)">
                <td>{{ row['回执编号'] }}</td>
                <td>{{ row['关联地块'] }} / {{ row['点位编号'] }}</td>
                <td>{{ row['原测组'] }}</td>
                <td>{{ row['借调测组'] }}</td>
                <td>{{ row['巡查表编号'] || '—' }}</td>
                <td>{{ row.status }}</td>
                <td class="row-actions">
                  <button class="link" type="button" @click="receiptAction(row, '授权接管')">授权接管</button>
                  <button class="link" type="button" @click="returnPoint(row)">交还点位</button>
                  <button class="link danger" type="button" @click="receiptAction(row, '作废回执')">作废</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- ========== 页签二：瓶签提交与旧号追溯 ========== -->
    <div v-show="activeTab === 'bottle'" class="tab-panel">
      <div class="panel-grid">
        <form class="modal form-card" data-testid="eligibility-form" @submit.prevent="checkEligibility">
          <h3>提交资格查询</h3>
          <label class="create-field"><span>关联地块</span><input v-model="eligibilityQuery.关联地块" data-testid="elig-plot" required /></label>
          <label class="create-field"><span>采样点位</span><input v-model="eligibilityQuery.采样点位" data-testid="elig-point" required /></label>
          <label class="create-field"><span>提交测组</span><input v-model="eligibilityQuery.提交测组" data-testid="elig-team" required /></label>
          <button class="btn" type="submit" :disabled="busy">查询资格</button>
          <div v-if="eligibility" class="elig-box" :class="{ denied: !eligibility.can_submit }" data-testid="elig-result">
            <strong>{{ eligibility.can_submit ? '具备提交资格' : '无提交资格' }}</strong>
            <p>来源：{{ eligibility.提交来源 || '—' }}｜回执：{{ eligibility.关联回执 || '—' }}</p>
            <p>{{ eligibility.message }}</p>
          </div>
        </form>

        <form class="modal form-card" data-testid="bottle-form" @submit.prevent="submitBottleForm">
          <h3>提交瓶签（幂等）</h3>
          <label class="create-field"><span>瓶签号</span><input v-model="bottleForm.瓶签号" data-testid="bottle-no" required /></label>
          <label class="create-field"><span>关联地块</span><input v-model="bottleForm.关联地块" data-testid="bottle-plot" required /></label>
          <label class="create-field"><span>采样点位</span><input v-model="bottleForm.采样点位" data-testid="bottle-point" required /></label>
          <label class="create-field"><span>提交测组</span><input v-model="bottleForm.提交测组" data-testid="bottle-team" required /></label>
          <label class="create-field"><span>实际采样人</span><input v-model="bottleForm.实际采样人" data-testid="bottle-sampler" required /></label>
          <label class="create-field"><span>采样时间</span><input v-model="bottleForm.采样时间" data-testid="bottle-time" placeholder="2026-12-06 10:20" required /></label>
          <button class="btn primary" type="submit" :disabled="busy">提交瓶签</button>
          <p class="page-desc">同一瓶签号重投只合并到原提交，不会产生第二条接收记录，也不会改写采样人和时间。</p>
        </form>
      </div>

      <form class="modal form-card trace-card" data-testid="trace-form" @submit.prevent="traceOldBottle">
        <h3>旧号追溯（交还后查找尚未受理的提交）</h3>
        <div class="inline-fields">
          <label class="create-field"><span>旧瓶签号</span><input v-model="traceQuery.瓶签号" data-testid="trace-no" required /></label>
          <label class="create-field"><span>当前测组（可选）</span><input v-model="traceQuery.测组" data-testid="trace-team" /></label>
          <button class="btn" type="submit" :disabled="busy">追溯</button>
        </div>
        <div v-if="traceResult" data-testid="trace-result">
          <template v-if="traceResult.found && traceResult.submission">
            <p>瓶签 {{ traceResult.瓶签号 }}：状态 {{ traceResult.submission.status }}，
              来源 {{ traceResult.submission['提交来源'] }}，采样人 {{ traceResult.submission['实际采样人'] }}，
              采样时间 {{ traceResult.submission['采样时间'] }}</p>
            <p v-if="traceResult.eligibility">当前资格：{{ traceResult.eligibility.can_submit ? '可提交' : '不可提交' }}
              —— {{ traceResult.eligibility.message }}</p>
          </template>
          <p v-else class="error-text">瓶签 {{ traceResult.瓶签号 }} 查不到提交记录。</p>
        </div>
      </form>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>瓶签号</th><th>地块/点位</th><th>测组</th><th>实际采样人</th><th>采样时间</th><th>来源</th><th>受理时间</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in bottles" :key="String(row.id)" :data-status="String(row.status)">
              <td>{{ row['瓶签号'] }}</td>
              <td>{{ row['关联地块'] }} / {{ row['采样点位'] }}</td>
              <td>{{ row['提交测组'] }}</td>
              <td>{{ row['实际采样人'] }}</td>
              <td>{{ row['采样时间'] }}</td>
              <td>{{ row['提交来源'] }}</td>
              <td>{{ row['受理时间'] || '—' }}</td>
              <td>{{ row.status }}</td>
              <td class="row-actions">
                <button v-if="row.status === '待受理'" class="link" type="button"
                        :data-testid="`receive-${row.id}`" @click="receiveBottle(row)">受理回包</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- ========== 页签三：样品流转接续 ========== -->
    <div v-show="activeTab === 'dispatch'" class="tab-panel">
      <form class="modal form-card" data-testid="dispatch-form" @submit.prevent="createDispatch">
        <h3>凭回执登记流转档案</h3>
        <div class="inline-fields">
          <label class="create-field"><span>采样点位</span><input v-model="dispatchForm.采样点位" data-testid="dispatch-point" required /></label>
          <label class="create-field"><span>样品编号</span><input v-model="dispatchForm.样品编号" data-testid="dispatch-sample" required /></label>
          <label class="create-field"><span>样品类型</span><input v-model="dispatchForm.样品类型" data-testid="dispatch-type" required /></label>
        </div>
        <div class="inline-fields">
          <label class="create-field"><span>移交回执编号</span><input v-model="dispatchForm.移交回执编号" data-testid="dispatch-receipt" /></label>
          <label class="create-field"><span>原瓶签号</span><input v-model="dispatchForm.原瓶签号" data-testid="dispatch-bottle" /></label>
          <label class="create-field"><span>接收实验室</span><input v-model="dispatchForm.接收实验室" data-testid="dispatch-lab" /></label>
        </div>
        <button class="btn primary" type="submit" :disabled="busy">登记并校验回执</button>
        <p class="page-desc">服务端按回执的地块+点位范围校验，并核对原瓶签；借调期提交与交还后录入会分别标注。</p>
      </form>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>样品编号</th><th>采样点位</th><th>原瓶签</th><th>回执</th><th>实际采样人</th><th>录入来源</th><th>状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in dispatches" :key="String(row.id)" :data-source="String(row['录入来源'] ?? '')">
              <td>{{ row['样品编号'] }}</td>
              <td>{{ row['采样点位'] }}</td>
              <td>{{ row['原瓶签号'] || '—' }}</td>
              <td>{{ row['移交回执编号'] || '—' }}</td>
              <td>{{ row['实际采样人'] || '—' }}</td>
              <td>
                <span class="source-tag" :class="sourceClass(String(row['录入来源'] ?? ''))">{{ row['录入来源'] || '常规录入' }}</span>
              </td>
              <td>{{ row.status }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  createEntry,
  fetchEligibility,
  listEntries,
  runAction,
  submitBottle,
  traceBottle,
} from '@/api/backend-service'
import type { ActionResult, BottleTrace, Eligibility, EntryRow } from '@/data/types'

const tabs = [
  { key: 'receipt', label: '点位移交回执' },
  { key: 'bottle', label: '瓶签提交与追溯' },
  { key: 'dispatch', label: '样品流转接续' },
] as const
const activeTab = ref<(typeof tabs)[number]['key']>('receipt')

const receipts = ref<EntryRow[]>([])
const bottles = ref<EntryRow[]>([])
const dispatches = ref<EntryRow[]>([])
const errorMessage = ref('')
const successMessage = ref('')
const busy = ref(false)

const receiptFields = ['回执编号', '关联地块', '点位编号', '原测组', '借调测组', '授权班次', '授权开始', '授权结束', '备注说明']
const emptyForm = (fields: string[]) => Object.fromEntries(fields.map((f) => [f, '']))
const receiptForm = ref<Record<string, string>>(emptyForm(receiptFields))
const bottleForm = ref<Record<string, string>>(emptyForm(['瓶签号', '关联地块', '采样点位', '提交测组', '实际采样人', '采样时间']))
const dispatchForm = ref<Record<string, string>>(emptyForm(['采样点位', '样品编号', '样品类型', '移交回执编号', '原瓶签号', '接收实验室']))
const eligibilityQuery = ref(emptyForm(['关联地块', '采样点位', '提交测组']))
const traceQuery = ref(emptyForm(['瓶签号', '测组']))
const eligibility = ref<Eligibility | null>(null)
const traceResult = ref<BottleTrace | null>(null)

function flash(ok: boolean, message: string) {
  errorMessage.value = ok ? '' : message
  successMessage.value = ok ? message : ''
}

async function reloadAll() {
  const [receiptPage, bottlePage, dispatchPage] = await Promise.all([
    listEntries('point_handover'),
    listEntries('bottle_submission'),
    listEntries('sample_dispatch'),
  ])
  receipts.value = receiptPage.items
  bottles.value = bottlePage.items
  dispatches.value = dispatchPage.items
}

async function createReceipt() {
  busy.value = true
  try {
    const result: ActionResult = await createEntry('point_handover', receiptForm.value)
    flash(result.ok, result.message)
    if (result.ok) receiptForm.value = emptyForm(receiptFields)
    await reloadAll()
  } finally {
    busy.value = false
  }
}

async function receiptAction(row: EntryRow, action: string) {
  busy.value = true
  try {
    const result = await runAction('point_handover', Number(row.id), action)
    flash(result.ok, result.message)
    await reloadAll()
  } finally {
    busy.value = false
  }
}

async function returnPoint(row: EntryRow) {
  const patrol = window.prompt(`交还点位 ${String(row['点位编号'])}：请输入原测组在交还窗口领取的巡查表编号`)
  if (patrol === null) return
  busy.value = true
  try {
    const result = await runAction('point_handover', Number(row.id), '交还点位', { 巡查表编号: patrol.trim() })
    flash(result.ok, result.message)
    await reloadAll()
  } finally {
    busy.value = false
  }
}

async function checkEligibility() {
  busy.value = true
  try {
    eligibility.value = await fetchEligibility(
      eligibilityQuery.value.关联地块,
      eligibilityQuery.value.采样点位,
      eligibilityQuery.value.提交测组,
    )
    flash(true, '资格查询完成')
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '资格查询失败')
  } finally {
    busy.value = false
  }
}

async function submitBottleForm() {
  busy.value = true
  try {
    const result = await submitBottle(bottleForm.value)
    flash(result.ok, result.message)
    if (result.ok) bottleForm.value = emptyForm(Object.keys(bottleForm.value))
    await reloadAll()
  } finally {
    busy.value = false
  }
}

async function traceOldBottle() {
  busy.value = true
  try {
    traceResult.value = await traceBottle(traceQuery.value.瓶签号, traceQuery.value.测组 || undefined)
    flash(true, '旧号追溯完成')
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '旧号追溯失败')
  } finally {
    busy.value = false
  }
}

async function receiveBottle(row: EntryRow) {
  busy.value = true
  try {
    const result = await runAction('bottle_submission', Number(row.id), '受理回包')
    flash(result.ok, result.message)
    await reloadAll()
  } finally {
    busy.value = false
  }
}

async function createDispatch() {
  busy.value = true
  try {
    const result = await createEntry('sample_dispatch', dispatchForm.value)
    flash(result.ok, result.message)
    if (result.ok) dispatchForm.value = emptyForm(Object.keys(dispatchForm.value))
    await reloadAll()
  } finally {
    busy.value = false
  }
}

function sourceClass(source: string) {
  if (source === '借调期提交') return 'source-borrow'
  if (source === '交还后录入') return 'source-return'
  return 'source-normal'
}

onMounted(reloadAll)
</script>

<style scoped>
.tab-bar { display: flex; gap: 8px; border-bottom: 1px solid var(--border); margin-bottom: 16px; flex-wrap: wrap; }
.tab-btn { border: none; background: none; padding: 10px 16px; font: inherit; color: var(--muted); cursor: pointer; border-bottom: 2px solid transparent; }
.tab-btn.active { color: var(--brand); border-bottom-color: var(--brand); font-weight: 700; }
.panel-grid { display: grid; grid-template-columns: minmax(280px, 380px) 1fr; gap: 16px; align-items: start; margin-bottom: 16px; }
.form-card { width: 100%; box-shadow: none; border: 1px solid var(--border); padding: 16px; }
.trace-card { margin-bottom: 16px; }
.inline-fields { display: flex; gap: 12px; flex-wrap: wrap; align-items: flex-end; }
.inline-fields .create-field { flex: 1 1 160px; }
.elig-box { margin-top: 12px; padding: 10px 12px; border-radius: 8px; border: 1px solid #9eafa4; background: #eef5ee; }
.elig-box.denied { background: #fbeae8; border-color: #d98880; }
.elig-box p { margin: 4px 0 0; font-size: 13px; }
.success-text { color: #1d7a4d; }
.source-tag { padding: 2px 8px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.source-borrow { background: #fdecd2; color: #9a6200; }
.source-return { background: #dceafd; color: #1f5fb0; }
.source-normal { background: #eceff1; color: #50665e; }
.link.danger { color: #b42318; }
@media (max-width: 900px) {
  .panel-grid { grid-template-columns: 1fr; }
}
</style>
