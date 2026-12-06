/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  /** 动作执行前需要补录的字段（如交还点位时领取巡查表编号）。 */
  actionPrompts?: Record<string, string[]>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

/** 外业临时接管：瓶签提交资格与旧号追溯。 */
export type Eligibility = {
  can_submit: boolean
  提交来源: string
  关联回执: string
  message: string
}

export type BottleTrace = {
  瓶签号: string
  found: boolean
  submission: EntryRow | null
  eligibility?: Eligibility
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
