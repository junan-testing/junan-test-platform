<script setup lang="ts">
import { computed, defineComponent, h, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

type AnyObj = Record<string, any>
const page = ref('dash')
const token = ref(localStorage.getItem('tp_token') || '')
const currentUser = ref<AnyObj | null>(null)
const hasUsers = ref(true)
const loginForm = ref({ username: '', password: '' })
const loginError = ref('')
const loginBusy = ref(false)
const dark = ref(false)
const dash = ref<AnyObj>({})
const apiCases = ref<AnyObj[]>([])
const uiCases = ref<AnyObj[]>([])
const envs = ref<AnyObj[]>([])
const runs = ref<AnyObj[]>([])
const currentRun = ref<AnyObj | null>(null)
const envName = ref('test')
const query = ref('')
const featureFilter = ref('')
const sheetFilter = ref('')
const uiFeatureFilter = ref('')
const uiStoryFilter = ref('')
const uiQuery = ref('')
const editingApi = ref<AnyObj | null>(null)
const editingUi = ref<AnyObj | null>(null)
const showImport = ref(false)
const importResult = ref<AnyObj | null>(null)
const message = ref('')
// 操作优化：toast 反馈 + 写操作防重复点击
const toasts = ref<AnyObj[]>([])
let toastSeq = 0
function toast(text: string, kind = '') {
  if (!text) return
  const bad = kind === 'error' || /失败|错误|失效|⚠|不可|拒绝|异常/.test(text)
  const id = ++toastSeq
  toasts.value.push({ id, text, kind: bad ? 'error' : 'ok' })
  setTimeout(() => { toasts.value = toasts.value.filter(t => t.id !== id) }, bad ? 6000 : 3500)
}
watch(message, v => { if (v) { toast(v); nextTick(() => { message.value = '' }) } })
// 统一确认弹窗（替代浏览器原生 confirm，与提示卡同一套白卡样式）
const confirmState = ref<AnyObj | null>(null)
function askConfirm(text: string): Promise<boolean> {
  return new Promise(resolve => { confirmState.value = { text, resolve } })
}
function settleConfirm(ok: boolean) {
  confirmState.value?.resolve(ok); confirmState.value = null
}
const pendingWrites = ref(0)
const pageSize = ref(20)
const keywordGroups = ref<AnyObj[]>([])
const keywordTotal = ref(0)
const keywordNames = computed(() => keywordGroups.value.flatMap(g => g.keywords.map((k: AnyObj) => k.name)))
const dbTestResult = ref<Record<number, AnyObj>>({})
const debugResult = ref<AnyObj | null>(null)
const debugBusy = ref(false)
const slowInRun = computed(() => [...(currentRun.value?.results || [])]
  .filter((r: AnyObj) => r.duration_ms > 0)
  .sort((a: AnyObj, b: AnyObj) => b.duration_ms - a.duration_ms).slice(0, 10))
const selectedApi = ref<number[]>([])
const selectedUi = ref<number[]>([])
const concurrency = ref(1)
const notify = ref<AnyObj | null>(null)
const notifyMsg = ref('')
const notifyBusy = ref(false)
const fieldGuide = ref<AnyObj>({ api_fields: [], ui_fields: [], examples: [], notes: [],
  keyword_steps: [], locator_by: {} })
const guideTab = ref('api')
const expandedResult = ref<number | null>(null)
// 三期：多项目/套件/定时/变量/Mock/日志/用户成员/工具
const projects = ref<AnyObj[]>([])
const currentProjectId = ref<number | null>(Number(localStorage.getItem('tp_project')) || null)
const currentProject = computed(() => projects.value.find(p => p.id === currentProjectId.value) || null)
const myRole = computed(() => currentProject.value?.my_role || '')
const canWrite = computed(() => myRole.value === 'admin' || myRole.value === 'editor')
const isGlobalAdmin = computed(() => currentUser.value?.role === 'admin')
const suites = ref<AnyObj[]>([])
const schedules = ref<AnyObj[]>([])
const variables = ref<AnyObj[]>([])
const latestExtracted = ref<AnyObj>({ variables: {} })
const mockRules = ref<AnyObj[]>([])
const opLogs = ref<AnyObj[]>([])
const logFilter = ref('')
const users = ref<AnyObj[]>([])
const members = ref<AnyObj[]>([])
const suiteEdit = ref<AnyObj | null>(null)
const scheduleForm = ref<AnyObj>({ id: null, suite_id: null, cron_expr: '0 9 * * 1-5', enabled: true })
// 定时傻瓜点选：频率/时间/星期点选出 cron，高级才手写表达式
const cronPick = ref<AnyObj>({ mode: 'weekday', hour: 9, minute: 0,
  weekdays: [1, 2, 3, 4, 5], monthDay: 1, everyHours: 2, everyMinutes: 30,
  advanced: false, parseNote: '' })
const CRON_MODES = [
  { value: 'daily', label: '每天' }, { value: 'weekday', label: '工作日（周一至周五）' },
  { value: 'weekly', label: '每周几' }, { value: 'monthly', label: '每月几号' },
  { value: 'every_hours', label: '每隔几小时' }, { value: 'every_minutes', label: '每隔几分钟' },
]
const WEEKDAY_LABELS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const variableEdit = ref<AnyObj | null>(null)
const mockEdit = ref<AnyObj | null>(null)
const importConflict = ref('error')
const redisCfg = ref<AnyObj | null>(null)
const redisMsg = ref('')
const redisKeys = ref<AnyObj[]>([])
const redisPattern = ref('*')
const backupMode = ref('create_new')
const backupResult = ref<AnyObj | null>(null)
const userForm = ref<AnyObj>({ username: '', password: '', role: 'editor', email: '' })
const memberForm = ref<AnyObj>({ user_id: null, role: 'editor' })
const projectForm = ref<AnyObj>({ name: '', description: '' })
const pwdForm = ref({ old_password: '', new_password: '' })
const allFeatures = computed(() => [...new Set([...apiCases.value, ...uiCases.value]
  .map(c => c.fields.feature).filter(Boolean))])
const allStories = computed(() => [...new Set([...apiCases.value, ...uiCases.value]
  .map(c => c.fields.story).filter(Boolean))])
const trendPoints = computed(() => {
  const trend = dash.value.trend || []
  if (!trend.length) return { rate: '', duration: '', trend, maxMs: 1, x: (_i: number) => 320 }
  const maxMs = Math.max(...trend.map((t: AnyObj) => t.duration_ms || 0), 1)
  const x = (i: number) => trend.length === 1 ? 320 : 40 + i * (560 / (trend.length - 1))
  const rate = trend.map((t: AnyObj, i: number) =>
    `${x(i)},${150 - (t.pass_rate || 0) * 1.3}`).join(' ')
  const duration = trend.map((t: AnyObj, i: number) =>
    `${x(i)},${150 - ((t.duration_ms || 0) / maxMs) * 130}`).join(' ')
  return { rate, duration, trend, maxMs, x }
})
function guideEntry(kind: string, field: string) {
  const list = kind === 'api' ? fieldGuide.value.api_fields : fieldGuide.value.ui_fields
  return (list || []).find((f: AnyObj) => f.field === field) || null
}
async function copyText(text: string) {
  try { await navigator.clipboard.writeText(text); message.value = '示例已复制' }
  catch { message.value = '复制失败，请手动选中示例复制' }
}
// 字段帮助：? 图标点开说明+示例，内容来自后端 /api/tools/field-guide 单一数据源
const FieldHelp = defineComponent({
  props: { entry: { type: Object, default: null } },
  setup(props) {
    const open = ref(false)
    return () => {
      if (!props.entry) return null
      const e: AnyObj = props.entry
      return h('span', { class: 'fieldhelp' }, [
        h('button', { class: 'helpbtn', type: 'button', title: '填写说明',
          onClick: (ev: Event) => { ev.preventDefault(); open.value = !open.value } }, '?'),
        open.value ? h('span', { class: 'helpbox' }, [
          h('b', e.title),
          e.status ? h('span', { class: 'tag warn', style: 'margin-left:6px' }, e.status) : null,
          h('span', { class: 'helpdesc' }, e.description),
          e.example ? h('code', { class: 'helpex mono' }, e.example) : null,
          e.example ? h('button', { class: 'chip', type: 'button',
            onClick: (ev: Event) => { ev.preventDefault(); copyText(e.example) } }, '复制示例') : null,
        ]) : null,
      ])
    }
  },
})

// 模块/场景搜索输入框：输入时搜索已有名称，点击选择；输入新名称即新建。界面只留输入框和结果列表。
const ComboBox = defineComponent({
  props: { modelValue: { type: String, default: '' }, options: { type: Array, default: () => [] },
    placeholder: { type: String, default: '搜索' },
    disabled: { type: Boolean, default: false }, noun: { type: String, default: '名称' } },
  emits: ['update:modelValue', 'input'],
  setup(props, { emit }) {
    const open = ref(false); const hi = ref(-1)
    const fuzzy = (q: string, v: string) => {
      q = q.trim().toLowerCase(); v = v.toLowerCase()
      if (!q) return true
      if (v.includes(q)) return true
      let i = 0; for (const ch of v) { if (ch === q[i]) i++; if (i === q.length) return true }
      return false
    }
    const matches = computed(() => (props.options as string[])
      .filter(o => fuzzy(props.modelValue || '', o)))
    const pick = (v: string) => { emit('update:modelValue', v); emit('input', v); open.value = false; hi.value = -1 }
    const onInput = (e: Event) => {
      const v = (e.target as HTMLInputElement).value
      emit('update:modelValue', v); emit('input', v); open.value = true; hi.value = -1
    }
    const onKey = (e: KeyboardEvent) => {
      const list = matches.value
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); e.stopPropagation(); open.value = true
        hi.value = e.key === 'ArrowDown'
          ? Math.min(hi.value + 1, list.length - 1)
          : Math.max(hi.value - 1, -1)
      } else if (e.key === 'Enter' && open.value) {
        e.preventDefault(); e.stopPropagation()
        if (hi.value >= 0 && list[hi.value]) pick(list[hi.value]); else open.value = false
      } else if (e.key === 'Escape' && open.value) {
        e.preventDefault(); e.stopPropagation(); open.value = false
      }
    }
    return () => h('div', { class: 'combo' }, [
      h('input', { value: props.modelValue, placeholder: props.placeholder, disabled: props.disabled,
        tabindex: props.disabled ? -1 : undefined, autocomplete: 'off', role: 'combobox',
        'aria-expanded': open.value, onInput, onKeydown: onKey,
        onFocus: () => { if (!props.disabled) open.value = true },
        onBlur: () => setTimeout(() => { open.value = false }, 150) }),
      open.value && !props.disabled && matches.value.length
        ? h('div', { class: 'combolist', role: 'listbox' },
          matches.value.map((o, i) => h('button', { type: 'button', role: 'option',
            class: ['comboitem', { on: i === hi.value }],
            onMousedown: (e: Event) => { e.preventDefault(); pick(o) },
            onMouseenter: () => { hi.value = i } }, o)))
        : null,
    ])
  },
})
const BY_OPTIONS = ['xpath', 'css selector', 'id', 'name', 'class name', 'tag name', 'link text', 'partial link text']

// 选填原则：能点选就不手写。PickChips 常用值点选填入，手写入口保留。
type Pick = string | { label: string, value: any }
const PickChips = defineComponent({
  props: { options: { type: Array, default: () => [] }, label: { type: String, default: '常用' } },
  emits: ['pick'],
  setup(props, { emit }) {
    return () => (props.options as Pick[]).length ? h('div', { class: 'pickrow' }, [
      h('span', { class: 'picklabel' }, props.label + '：'),
      ...(props.options as Pick[]).map((o: Pick) => {
        const label = typeof o === 'string' ? o : o.label
        const value = typeof o === 'string' ? o : o.value
        return h('button', { type: 'button', class: 'pickchip', title: '点选填入：' + value,
          onClick: (e: Event) => { e.preventDefault(); emit('pick', value) } }, label)
      }),
    ]) : null
  },
})
// 定位模板：选模板 + 只填关键词，下面定位随之填好；选「自定义」则手写下面两框
const LOCATOR_TEMPLATES: { value: string, label: string, kwLabel: string, kwPh: string,
  gen: ((kw: string) => [string, string]) | null }[] = [
  { value: '', label: '自定义（手写下面定位）', kwLabel: '', kwPh: '', gen: null },
  { value: 'btn', label: '按钮文字', kwLabel: '按钮上的文字', kwPh: '如 新增',
    gen: kw => ['xpath', `//button[text()='${kw}']`] },
  { value: 'span', label: '菜单/按钮文字（span）', kwLabel: '显示的文字', kwPh: '如 新增仓库',
    gen: kw => ['xpath', `//span[.='${kw}']`] },
  { value: 'contains', label: '包含某段文字', kwLabel: '包含的文字', kwPh: '如 新增成功',
    gen: kw => ['xpath', `//*[contains(text(),'${kw}')]`] },
  { value: 'placeholder', label: '输入框提示文字', kwLabel: '输入框里的提示文字', kwPh: '如 请输入编号',
    gen: kw => ['xpath', `//input[@placeholder='${kw}']`] },
  { value: 'link', label: '链接文字', kwLabel: '链接的完整文字', kwPh: '如 新增仓库',
    gen: kw => ['link text', kw] },
  { value: 'alert', label: '弹窗提示框', kwLabel: '', kwPh: '',
    gen: () => ['xpath', "//div[@role='alert']"] },
  { value: 'confirm', label: '确定按钮（确 定）', kwLabel: '', kwPh: '',
    gen: () => ['xpath', "//span[.='确 定']"] },
  { value: 'css', label: 'CSS 选择器', kwLabel: 'CSS 选择器', kwPh: '如 .el-button--primary',
    gen: kw => ['css selector', kw] },
  { value: 'id', label: '元素 id', kwLabel: '元素 id 值', kwPh: '如 loginBtn',
    gen: kw => ['id', kw] },
]
const LocatorTpl = defineComponent({
  props: { target: { type: Object, required: true },
    byKey: { type: String, default: 'by' }, valueKey: { type: String, default: 'value' } },
  setup(props) {
    const tpl = ref(''); const kw = ref('')
    const apply = () => {
      const t = LOCATOR_TEMPLATES.find(x => x.value === tpl.value)
      if (!t?.gen) return
      if (t.kwLabel && !kw.value.trim()) return
      const [by, value] = t.gen(kw.value.trim().replace(/'/g, '"'))
      ;(props.target as AnyObj)[props.byKey] = by
      ;(props.target as AnyObj)[props.valueKey] = value
    }
    return () => {
      const t = LOCATOR_TEMPLATES.find(x => x.value === tpl.value)
      return h('div', { class: 'field full' }, [
        h('label', '定位模板（选模板只填关键词，下面定位随之填好）'),
        h('div', { class: 'loctpl' }, [
          h('select', { value: tpl.value, onChange: (e: Event) => {
            tpl.value = (e.target as HTMLSelectElement).value; apply() } },
            LOCATOR_TEMPLATES.map(x => h('option', { value: x.value }, x.label))),
          t?.kwLabel ? h('input', { value: kw.value, placeholder: t.kwPh,
            onInput: (e: Event) => { kw.value = (e.target as HTMLInputElement).value; apply() } }) : null,
        ]),
        tpl.value ? h('div', { class: 'help' },
          `已生成：${(props.target as AnyObj)[props.byKey] || ''} = ${(props.target as AnyObj)[props.valueKey] || ''}（可再手改）`) : null,
      ])
    }
  },
})

async function api(path: string, opts?: RequestInit) {
  const isWrite = !!opts?.method && opts.method !== 'GET'
  if (isWrite) pendingWrites.value++
  try { return await apiInner(path, opts) }
  finally { if (isWrite) pendingWrites.value-- }
}
async function apiInner(path: string, opts?: RequestInit) {
  const headers = { ...(opts?.headers || {}),
    ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}) }
  const r = await fetch(path, { ...opts, headers })
  if (r.status === 401) { logout(false); throw new Error('登录已失效，请重新登录') }
  if (!r.ok) {
    const text = await r.text()
    try { throw new Error(String(JSON.parse(text).detail || text).replace(/^[A-Za-z_]+Error:\s*/, '')) } catch (e) {
      if (e instanceof SyntaxError) throw new Error(text); throw e }
  }
  return r.json()
}
async function download(path: string, filename: string) {
  const r = await fetch(path, { headers: token.value ? { Authorization: `Bearer ${token.value}` } : {} })
  if (!r.ok) { message.value = '下载失败：' + (await r.text()); return }
  const url = URL.createObjectURL(await r.blob())
  const a = document.createElement('a'); a.href = url; a.download = filename; a.click()
  URL.revokeObjectURL(url); toast(`已下载 ${filename}`)
}
function shotUrl(url: string) { return url ? `${url}?token=${token.value}` : url }
async function doLogin() {
  loginBusy.value = true; loginError.value = ''
  try {
    const path = hasUsers.value ? '/api/auth/login' : '/api/auth/bootstrap'
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(loginForm.value) })
    const data = await r.json()
    if (!r.ok) throw new Error(data.detail || '登录失败')
    token.value = data.token; currentUser.value = data.user
    localStorage.setItem('tp_token', data.token)
    await loadAll()
  } catch (err) { loginError.value = String((err as Error).message || err) }
  loginBusy.value = false
}
async function logout(callApi = true) {
  if (callApi && token.value) {
    try { await fetch('/api/auth/logout', { method: 'POST',
      headers: { Authorization: `Bearer ${token.value}` } }) } catch { /* 已失效也清本地 */ }
  }
  token.value = ''; currentUser.value = null
  localStorage.removeItem('tp_token')
}
async function initAuth() {
  const status = await (await fetch('/api/auth/status')).json()
  hasUsers.value = status.has_users
  if (token.value) {
    try {
      currentUser.value = (await api('/api/auth/me')).user
      await loadAll()
    } catch { /* 401 已在 api() 里清 token，停在登录页 */ }
  }
}
async function loadAll() {
  projects.value = await api('/api/projects')
  if (!projects.value.find(p => p.id === currentProjectId.value)) {
    currentProjectId.value = projects.value[0]?.id ?? null
  }
  if (currentProjectId.value) localStorage.setItem('tp_project', String(currentProjectId.value))
  const pid = currentProjectId.value ? `?project_id=${currentProjectId.value}` : ''
  ;[dash.value, apiCases.value, uiCases.value, envs.value, runs.value, notify.value,
    fieldGuide.value, suites.value, schedules.value, variables.value,
    latestExtracted.value, mockRules.value, opLogs.value, redisCfg.value] = await Promise.all([
    api(`/api/dashboard${pid}`), api(`/api/cases/api${pid}`), api(`/api/cases/ui${pid}`),
    api(`/api/environments${pid}`), api(`/api/runs${pid}`),
    api('/api/tools/notify-config'), api('/api/tools/field-guide'),
    api(`/api/suites${pid}`), api(`/api/schedules${pid}`), api(`/api/variables${pid}`),
    api(`/api/variables/latest-extracted${pid}`), api(`/api/mock-rules${pid}`),
    api(`/api/operation-logs${pid}`), api('/api/tools/redis-config')])
  const [kw, at, ct, am] = await Promise.all([
    api(`/api/keywords${pid}`), api(`/api/assertion-templates${pid}`),
    api(`/api/case-templates${pid}`), api(`/api/assertion-methods${pid}`)])
  assertionMethods.value = am.methods || []
  keywordGroups.value = kw.groups; keywordTotal.value = kw.total
  keywords.value = kw.keywords || []
  assertionTemplates.value = at; caseTemplates.value = ct
  if (envs.value.length && !envs.value.find(e => e.name === envName.value)) {
    envName.value = envs.value[0].name
  }
  selectedApi.value = []; selectedUi.value = []
  if (isGlobalAdmin.value) users.value = await api('/api/users')
  if (currentProjectId.value) {
    members.value = await api(`/api/projects/${currentProjectId.value}/members`)
  }
}
async function switchProject(id: number) {
  currentProjectId.value = id
  localStorage.setItem('tp_project', String(id))
  editingApi.value = null; editingUi.value = null; currentRun.value = null
  await loadAll()
}
function pidBody(extra: AnyObj = {}) {
  return { ...extra, project_id: currentProjectId.value }
}
async function guard(fn: () => Promise<void>) {
  try { await fn() } catch (err) { message.value = String((err as Error).message || err) }
}
// 批量/复制/删除
async function copyCase(kind: string, id: number) {
  await guard(async () => {
    const r = await api(`/api/cases/${kind}/${id}/copy`, { method: 'POST' })
    await loadAll(); message.value = `用例已复制，新编号 ${r.case_uid}`; 
  })
}
async function deleteCase(kind: string, c: AnyObj) {
  if (!await askConfirm(`删除用例「${c.case_uid} ${c.fields.title || ''}」？删除后不可恢复。`)) return
  await guard(async () => {
    await api(`/api/cases/${kind}/${c.id}`, { method: 'DELETE' })
    await loadAll(); message.value = '用例已删除'; 
  })
}
async function batchCases(kind: string, action: string) {
  const ids = kind === 'api' ? selectedApi.value : selectedUi.value
  if (!ids.length) return
  if (action === 'delete') {
    const pool = kind === 'api' ? apiCases.value : uiCases.value
    const names = pool.filter(c => ids.includes(c.id))
      .map(c => `${c.case_uid} ${c.fields.title || ''}`)
    const shown = names.slice(0, 5).join('\n') +
      (names.length > 5 ? `\n…等共 ${names.length} 条` : '')
    if (!await askConfirm(`批量删除以下 ${ids.length} 条用例？删除后不可恢复。\n${shown}`)) return
  }
  await guard(async () => {
    const r = await api(`/api/cases/${kind}/batch`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids, action }) })
    message.value = `批量${{delete:'删除',enable:'启用',disable:'停用'}[action]}完成：${r.count} 条`
    await loadAll()
  })
}
// 套件与定时
function newSuite() {
  suiteEdit.value = { id: null, name: '', description: '', kind: 'api',
    env_name: envName.value, concurrency: 1, features: [], stories: [],
    api_case_ids: [], ui_case_ids: [] }
}
function editSuite(suite: AnyObj) { suiteEdit.value = JSON.parse(JSON.stringify(suite)) }
function toggleList(list: any[], value: any, checked: boolean) {
  const i = list.indexOf(value)
  if (checked && i < 0) list.push(value)
  if (!checked && i >= 0) list.splice(i, 1)
}
async function saveSuite() {
  await guard(async () => {
    const s = suiteEdit.value!
    const opts = { method: s.id ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody(s)) }
    await api(s.id ? `/api/suites/${s.id}` : '/api/suites', opts)
    await loadAll(); message.value = '套件已保存'; suiteEdit.value = null; 
  })
}
async function deleteSuite(suite: AnyObj) {
  if (!await askConfirm(`删除套件「${suite.name}」（其定时任务一并删除）？`)) return
  await guard(async () => {
    await api(`/api/suites/${suite.id}`, { method: 'DELETE' })
    await loadAll(); message.value = '套件已删除'; 
  })
}
async function runSuite(suite: AnyObj) {
  await guard(async () => {
    const run = await api(`/api/suites/${suite.id}/run`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: '{}' })
    page.value = 'run'; currentRun.value = run
    const timer = setInterval(async () => {
      currentRun.value = await api(`/api/runs/${run.id}`)
      if (currentRun.value?.status === 'finished') { clearInterval(timer); await loadAll() }
    }, 800)
  })
}
function buildCron(): string {
  const p = cronPick.value
  const m = Number(p.minute), h = Number(p.hour)
  if (p.mode === 'daily') return `${m} ${h} * * *`
  if (p.mode === 'weekday') return `${m} ${h} * * 1-5`
  if (p.mode === 'weekly') {
    const days = [...p.weekdays].sort((a: number, b: number) => a - b)
    return `${m} ${h} * * ${days.length ? days.join(',') : '*'}`
  }
  if (p.mode === 'monthly') return `${m} ${h} ${Number(p.monthDay)} * *`
  if (p.mode === 'every_hours') return `${m} */${Number(p.everyHours)} * * *`
  return `*/${Number(p.everyMinutes)} * * * *`
}
function describeCron(expr: string): string {
  const p = parseCronPick(expr)
  if (!p) return '高级表达式（点选解析不了，见表达式）'
  const hh = String(p.hour).padStart(2, '0'), mm = String(p.minute).padStart(2, '0')
  if (p.mode === 'daily') return `每天 ${hh}:${mm} 执行`
  if (p.mode === 'weekday') return `工作日（周一至周五）${hh}:${mm} 执行`
  if (p.mode === 'weekly') return `每${p.weekdays.map((d: number) => WEEKDAY_LABELS[d]).join('、')} ${hh}:${mm} 执行`
  if (p.mode === 'monthly') return `每月 ${p.monthDay} 号 ${hh}:${mm} 执行`
  if (p.mode === 'every_hours') return `每隔 ${p.everyHours} 小时执行（每小时的第 ${p.minute} 分）`
  return `每隔 ${p.everyMinutes} 分钟执行`
}
// 存量 cron 反向解析回点选状态；解析不了返回 null 走高级模式
function parseCronPick(expr: string): AnyObj | null {
  const f = String(expr || '').trim().split(/\s+/)
  if (f.length !== 5) return null
  const [mi, ho, dom, mon, dow] = f
  const num = (s: string) => /^\d+$/.test(s) ? Number(s) : null
  const base = { hour: 9, minute: 0, weekdays: [1, 2, 3, 4, 5], monthDay: 1,
    everyHours: 2, everyMinutes: 30 }
  let m = mi.match(/^\*\/(\d+)$/)
  if (m && ho === '*' && dom === '*' && mon === '*' && dow === '*')
    return { ...base, mode: 'every_minutes', everyMinutes: Number(m[1]) }
  const minute = num(mi); if (minute === null || minute > 59) return null
  m = ho.match(/^\*\/(\d+)$/)
  if (m && dom === '*' && mon === '*' && dow === '*')
    return { ...base, mode: 'every_hours', minute, everyHours: Number(m[1]) }
  const hour = num(ho); if (hour === null || hour > 23 || mon !== '*') return null
  if (dom === '*' && dow === '*') return { ...base, mode: 'daily', hour, minute }
  if (dom === '*' && (dow === '1-5')) return { ...base, mode: 'weekday', hour, minute }
  if (dom === '*' && /^[\d,]+$/.test(dow)) {
    const days = [...new Set(dow.split(',').map(Number))].filter(d => d >= 0 && d <= 7)
      .map(d => d === 7 ? 0 : d)
    if (days.length) return { ...base, mode: 'weekly', hour, minute,
      weekdays: [...new Set(days)].sort((a, b) => a - b) }
    return null
  }
  const day = num(dom)
  if (day !== null && day >= 1 && day <= 31 && dow === '*')
    return { ...base, mode: 'monthly', hour, minute, monthDay: day }
  return null
}
function cronFieldSet(field: string, lo: number, hi: number): Set<number> | null {
  const out = new Set<number>()
  for (const part of field.split(',')) {
    const m = part.match(/^(\*|\d+(?:-\d+)?)(?:\/(\d+))?$/)
    if (!m) return null
    let [a, b] = m[1] === '*' ? [lo, hi]
      : m[1].includes('-') ? m[1].split('-').map(Number) : [Number(m[1]), Number(m[1])]
    const step = m[2] ? Number(m[2]) : 1
    if (m[2] && m[1] !== '*' && !m[1].includes('-')) b = hi
    if (a < lo || b > hi || step < 1) return null
    for (let v = a; v <= b; v += step) out.add(v)
  }
  return out
}
function cronNextPreview(expr: string): string {
  const f = String(expr || '').trim().split(/\s+/)
  if (f.length !== 5) return '表达式不完整'
  const sets = [cronFieldSet(f[0], 0, 59), cronFieldSet(f[1], 0, 23),
    cronFieldSet(f[2], 1, 31), cronFieldSet(f[3], 1, 12), cronFieldSet(f[4], 0, 7)]
  if (sets.some(s => !s)) return '表达式无法解析，保存时后端会校验'
  const [mis, hos, doms, mons, dows] = sets as Set<number>[]
  const domAny = f[2] === '*', dowAny = f[4] === '*'
  const t = new Date(); t.setSeconds(0, 0); t.setMinutes(t.getMinutes() + 1)
  for (let i = 0; i < 366 * 24 * 60; i++) {
    const domHit = doms.has(t.getDate()), dowHit = dows.has(t.getDay()) || (t.getDay() === 0 && dows.has(7))
    const dayHit = domAny && dowAny ? true : domAny ? dowHit : dowAny ? domHit : (domHit || dowHit)
    if (mis.has(t.getMinutes()) && hos.has(t.getHours()) && mons.has(t.getMonth() + 1) && dayHit) {
      const pad = (n: number) => String(n).padStart(2, '0')
      return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())} ` +
        `${pad(t.getHours())}:${pad(t.getMinutes())}（${WEEKDAY_LABELS[t.getDay()]}）`
    }
    t.setMinutes(t.getMinutes() + 1)
  }
  return '一年内无执行时刻，请检查'
}
function syncCronFromPick() {
  if (!cronPick.value.advanced) scheduleForm.value.cron_expr = buildCron()
}
watch(cronPick, syncCronFromPick, { deep: true })
function editSchedule(sch: AnyObj) {
  scheduleForm.value = { id: sch.id, suite_id: sch.suite_id,
    cron_expr: sch.cron_expr, enabled: sch.enabled }
  const p = parseCronPick(sch.cron_expr)
  if (p) cronPick.value = { ...p, advanced: false, parseNote: '' }
  else cronPick.value = { ...cronPick.value, advanced: true,
    parseNote: '存量表达式较复杂，点选解析不了，已切换高级手写（改动前请确认）' }
}
function resetScheduleForm() {
  scheduleForm.value = { id: null, suite_id: null, cron_expr: '0 9 * * 1-5', enabled: true }
  cronPick.value = { mode: 'weekday', hour: 9, minute: 0, weekdays: [1, 2, 3, 4, 5],
    monthDay: 1, everyHours: 2, everyMinutes: 30, advanced: false, parseNote: '' }
}
async function saveSchedule() {
  await guard(async () => {
    const body = { suite_id: scheduleForm.value.suite_id,
      cron_expr: scheduleForm.value.cron_expr, enabled: scheduleForm.value.enabled }
    if (scheduleForm.value.id) {
      await api(`/api/schedules/${scheduleForm.value.id}`, { method: 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      message.value = '定时任务已保存'
    } else {
      await api('/api/schedules', { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      message.value = '定时任务已创建'
    }
    resetScheduleForm(); await loadAll()
  })
}
async function toggleSchedule(sch: AnyObj) {
  await guard(async () => {
    await api(`/api/schedules/${sch.id}`, { method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ suite_id: sch.suite_id, cron_expr: sch.cron_expr,
                             enabled: !sch.enabled }) })
    await loadAll()
  })
}
async function deleteSchedule(sch: AnyObj) {
  if (!await askConfirm(`删除定时任务「${suites.value.find(x => x.id === sch.suite_id)?.name || sch.suite_id} · ${sch.cron_expr}」？`)) return
  await guard(async () => {
    await api(`/api/schedules/${sch.id}`, { method: 'DELETE' }); await loadAll()
  })
}
// 变量
function newVariable() {
  variableEdit.value = { id: null, name: '', value: '', description: '', is_secret: false, scope: varTab.value === 'env' ? 'env' : 'global', env_name: envName.value }
}
async function saveVariable() {
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(variableEdit.value?.name || '')) { message.value = '变量名只能用字母、数字、下划线，且不能以数字开头'; return }
  await guard(async () => {
    const v = variableEdit.value!
    await api(v.id ? `/api/variables/${v.id}` : '/api/variables',
      { method: v.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody(v)) })
    await loadAll(); message.value = '变量已保存'; variableEdit.value = null; 
  })
}
async function deleteVariable(v: AnyObj) {
  if (!await askConfirm(`删除变量「${v.name}」？引用它的用例执行时会无值。`)) return
  await guard(async () => {
    await api(`/api/variables/${v.id}`, { method: 'DELETE' }); await loadAll()
  })
}
// Mock
function newMockRule() {
  mockEdit.value = { id: null, name: '', method: 'GET', path: '/', status_code: 200,
    headers_text: '{}', body: '{"code": 200}', delay_ms: 0, enabled: true }
}
function editMockRule(r: AnyObj) {
  mockEdit.value = { ...JSON.parse(JSON.stringify(r)),
    headers_text: JSON.stringify(r.headers || {}) }
}
async function saveMockRule() {
  await guard(async () => {
    const r = mockEdit.value!
    let headers = {}
    try { headers = JSON.parse(r.headers_text || '{}') }
    catch { throw new Error('响应头 headers 不是合法 JSON') }
    await api(r.id ? `/api/mock-rules/${r.id}` : '/api/mock-rules',
      { method: r.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody({ ...r, headers })) })
    await loadAll(); message.value = 'Mock 规则已保存'; mockEdit.value = null; 
  })
}
async function deleteMockRule(r: AnyObj) {
  if (!await askConfirm(`删除 Mock 规则 ${r.method} ${r.path}？`)) return
  await guard(async () => {
    await api(`/api/mock-rules/${r.id}`, { method: 'DELETE' }); await loadAll()
  })
}
// 日志
async function loadLogs() {
  const pid = currentProjectId.value ? `project_id=${currentProjectId.value}&` : ''
  opLogs.value = await api(`/api/operation-logs?${pid}entity_type=${logFilter.value}`)
}
// Redis / 备份
async function saveRedis() {
  await guard(async () => {
    redisCfg.value = await api('/api/tools/redis-config', { method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(redisCfg.value) })
    redisMsg.value = 'Redis 配置已保存（密码脱敏）'
  })
}
async function testRedis() {
  await guard(async () => {
    await saveRedis()
    const r = await api('/api/tools/redis/test', { method: 'POST' })
    redisMsg.value = r.message
  })
}
async function searchRedisKeys() {
  await guard(async () => {
    const r = await api('/api/tools/redis/keys', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pattern: redisPattern.value, limit: 50 }) })
    redisMsg.value = r.message; redisKeys.value = r.keys || []
  })
}
async function onBackupFile(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]
  if (!file) return
  await guard(async () => {
    const backup = JSON.parse(await file.text())
    backupResult.value = await api('/api/backup/import', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ backup, mode: backupMode.value }) })
    await loadAll(); message.value = '备份恢复完成'; 
  })
}
// 用户与成员/项目
async function createUser() {
  await guard(async () => {
    await api('/api/users', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(userForm.value) })
    message.value = '用户已创建'; userForm.value = { username: '', password: '', role: 'editor', email: '' }
    await loadAll()
  })
}
async function updateUser(u: AnyObj, patch: AnyObj) {
  await guard(async () => {
    await api(`/api/users/${u.id}`, { method: 'PUT',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) })
    await loadAll()
  })
}
async function resetUserPassword(u: AnyObj) {
  const password = prompt(`为用户 ${u.username} 设置新密码（至少 6 位）`)
  if (!password) return
  await updateUser(u, { password })
  message.value = '密码已重置，该用户旧 token 已失效'
}
async function deleteUser(u: AnyObj) {
  if (!await askConfirm(`删除用户 ${u.username}？`)) return
  await guard(async () => {
    await api(`/api/users/${u.id}`, { method: 'DELETE' }); await loadAll()
  })
}
async function addMember() {
  await guard(async () => {
    await api(`/api/projects/${currentProjectId.value}/members`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(memberForm.value) })
    await loadAll(); message.value = '成员已更新'; 
  })
}
async function removeMember(m: AnyObj) {
  if (!await askConfirm(`把 ${m.username} 移出当前项目？`)) return
  await guard(async () => {
    await api(`/api/projects/${currentProjectId.value}/members/${m.id}`,
      { method: 'DELETE' })
    await loadAll()
  })
}
async function createProject() {
  await guard(async () => {
    const p = await api('/api/projects', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(projectForm.value) })
    projectForm.value = { name: '', description: '' }
    message.value = `项目「${p.name}」已创建，你是该项目管理员`
    await switchProject(p.id)
  })
}
async function deleteProject() {
  if (!currentProject.value) return
  if (!await askConfirm(`删除项目「${currentProject.value.name}」？项目下有数据时会被拒绝。`)) return
  await guard(async () => {
    await api(`/api/projects/${currentProjectId.value}`, { method: 'DELETE' })
    currentProjectId.value = null; await loadAll()
  })
}
async function changePassword() {
  await guard(async () => {
    const r = await api('/api/auth/change-password', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pwdForm.value) })
    token.value = r.token; localStorage.setItem('tp_token', r.token)
    pwdForm.value = { old_password: '', new_password: '' }
    message.value = '密码已修改，其他设备登录已失效'
  })
}
onMounted(initAuth)

const features = computed(() => [...new Set(apiCases.value.map(c => c.fields.feature).filter(Boolean))])
const sheets = computed(() => [...new Set(uiCases.value.map(c => c.sheet))])
const filteredApi = computed(() => apiCases.value.filter(c =>
  (!featureFilter.value || c.fields.feature === featureFilter.value) &&
  (!query.value || `${c.fields.title}${c.fields.path}${c.fields.feature}`.includes(query.value))))
const uiFeatures = computed(() => [...new Set(uiCases.value.map(c => c.fields.feature).filter(Boolean))])
const uiStories = computed(() => [...new Set(uiCases.value
  .filter(c => !uiFeatureFilter.value || c.fields.feature === uiFeatureFilter.value)
  .map(c => c.fields.story).filter(Boolean))])
const filteredUi = computed(() => uiCases.value.filter(c =>
  (!sheetFilter.value || c.sheet === sheetFilter.value) &&
  (!uiFeatureFilter.value || c.fields.feature === uiFeatureFilter.value) &&
  (!uiStoryFilter.value || c.fields.story === uiStoryFilter.value) &&
  (!uiQuery.value || `${c.fields.id}${c.fields.title}${c.fields.feature}${c.fields.story}`.includes(uiQuery.value))))
// --- Excel 表格视图（轻量自研网格）-------------------------------------------
// 简单字段双击编辑改黄保存；复杂字段只展示摘要，双击跳用例第③步。
const SHEET_COLS: AnyObj = {
  api: [
    ['id', '编号', 0], ['feature', '模块', 1], ['story', '场景', 1],
    ['order', '执行顺序', 1], ['title', '标题', 1], ['method', '请求方式', 1],
    ['path', '路径', 1], ['headers', '请求头', 0], ['params', '网址参数', 0],
    ['data', '表单参数', 0], ['json', 'JSON 参数', 0], ['files', '文件参数', 0],
    ['check', '断言', 0], ['expected', '预期', 0], ['sql_check', '数据库校验', 0],
    ['sql_expected', '数据库预期', 0], ['jsonExData', 'JSON 提取', 0],
    ['sqlExData', 'SQL 提取', 0], ['reExData', '正则提取', 0],
    ['reruns', '重试次数', 1], ['is_mock', '走模拟服务', 1], ['is_true', '是否执行', 1]],
  ui: [
    ['id', '编号', 0], ['feature', '模块', 1], ['story', '场景', 1],
    ['title', '标题', 1], ['step_num', '步骤序号', 0], ['step_name', '步骤名称', 1],
    ['keyword', '关键动作', 1], ['by', '定位方式', 1], ['value', '元素信息', 1],
    ['data', '数据', 1], ['index', '组元素索引', 1], ['is_true', '是否执行', 1]],
}
const SHEET_DEFAULT: AnyObj = {
  api: ['id', 'feature', 'story', 'order', 'title', 'method', 'path', 'check', 'is_true'],
  ui: ['id', 'feature', 'story', 'title', 'step_num', 'step_name', 'keyword', 'data', 'is_true'],
}
function sheetColsInit(kind: string) {
  try {
    const saved = JSON.parse(localStorage.getItem(`tp_sheet_cols_${kind}`) || '[]')
    if (Array.isArray(saved) && saved.length) return saved
  } catch { /* 忽略损坏的本地选择 */ }
  return [...SHEET_DEFAULT[kind]]
}
const caseView = ref<AnyObj>({
  api: localStorage.getItem('tp_case_view_api') || 'sheet',
  ui: localStorage.getItem('tp_case_view_ui') || 'sheet' })
const sheetCols = ref<AnyObj>({ api: sheetColsInit('api'), ui: sheetColsInit('ui') })
const sheetEdits = ref<AnyObj>({})      // key -> 新值（改黄）
const sheetErrors = ref<AnyObj>({})     // key -> 错误信息（标红）
const sheetDeletedSteps = ref<AnyObj>({})  // caseId -> [stepId]
const sheetCollapsed = ref<AnyObj>({})
const sheetCell = ref<AnyObj | null>(null)  // 当前选中格
const sheetHintCell = ref<AnyObj | null>(null)  // 提示弹窗对应的格（悬浮或固定）
const sheetHintOpen = ref(false)
const sheetHintPinned = ref(false)  // 点右上角红角标固定展开，再点收起；未固定时移出单元格自动消失
const sheetHintPos = ref<AnyObj>({ top: 44, left: 12 })
let sheetHintTimer: any = null
function makeSheetCell(kind: string, c: AnyObj, col: any[], step?: AnyObj, stepIdx?: number) {
  const cur = sheetVal(kind, c, col[0], step)
  return { kind, caseId: c.id, caseUid: c.case_uid, field: col[0],
    header: col[1], simple: !!col[2], stepId: step?.id, stepIdx,
    value: cur === null || cur === undefined ? '' : (typeof cur === 'object' ? JSON.stringify(cur) : String(cur)) }
}
function sameSheetCell(a: AnyObj | null, b: AnyObj | null) {
  return !!a && !!b && a.kind === b.kind && a.caseId === b.caseId &&
    a.field === b.field && a.stepId === b.stepId
}
// Excel 角标式：弹窗紧挨单元格右上角，优先贴在格右侧（表格内覆盖），放不下贴左侧
function placeSheetHint(td: HTMLElement | null) {
  if (!td) return
  const r = td.getBoundingClientRect()
  const w = 264, h = Math.min(420, window.innerHeight * 0.7)
  let left = r.right + 6
  if (left + w > window.innerWidth - 8) left = r.left - w - 6
  if (left < 8) left = Math.max(8, window.innerWidth - w - 8)
  let top = r.top
  if (top + h > window.innerHeight - 8) top = Math.max(8, window.innerHeight - h - 8)
  sheetHintPos.value = { top, left }
}
function sheetHover(kind: string, c: AnyObj, col: any[], step?: AnyObj, stepIdx?: number, ev?: MouseEvent) {
  if (sheetHintPinned.value) return
  clearTimeout(sheetHintTimer)
  sheetHintCell.value = makeSheetCell(kind, c, col, step, stepIdx)
  sheetHintOpen.value = true
  placeSheetHint((ev?.currentTarget as HTMLElement) || null)
}
function sheetLeave() {
  if (sheetHintPinned.value) return
  // 留一点时间让鼠标能移到弹窗上，移出单元格且不进弹窗则自动消失
  clearTimeout(sheetHintTimer)
  sheetHintTimer = setTimeout(() => { if (!sheetHintPinned.value) sheetHintOpen.value = false }, 160)
}
function sheetHintEnter() { clearTimeout(sheetHintTimer) }
function sheetHintLeave() { if (!sheetHintPinned.value) sheetHintOpen.value = false }
function sheetHintClose() {
  sheetHintPinned.value = false
  sheetHintOpen.value = false
}
// 点右上角红角标：展开并固定 / 再点收起
function sheetCornerToggle(kind: string, c: AnyObj, col: any[], step?: AnyObj, stepIdx?: number, ev?: MouseEvent) {
  const cell = makeSheetCell(kind, c, col, step, stepIdx)
  if (sheetHintPinned.value && sameSheetCell(sheetHintCell.value, cell)) { sheetHintClose(); return }
  clearTimeout(sheetHintTimer)
  sheetCell.value = cell
  sheetHintCell.value = cell
  sheetHintPinned.value = true
  sheetHintOpen.value = true
  placeSheetHint(((ev?.currentTarget as HTMLElement)?.closest('td') as HTMLElement) || null)
}
// 表格内新增草稿行：选模块即预览编号（不占号），保存走原创建接口同口径分配
const sheetDraft = ref<AnyObj>({ api: null, ui: null })
let draftPreviewTimer: any = null
function sheetNewDraft(kind: string) {
  if (!canWrite.value) { message.value = '当前账号只能查看，不能新增'; return }
  sheetDraft.value[kind] = kind === 'api'
    ? { preview: '', fields: { feature: featureFilter.value || '', story: '', order: '', title: '',
        method: 'get', path: '', reruns: 0, is_mock: false, is_true: true } }
    : { preview: '', fields: { feature: uiFeatureFilter.value || '', story: uiStoryFilter.value || '',
        title: '', is_true: true },
        step: { step_name: '', keyword: 'open', by: '', value: '', data: '', index: '' } }
  refreshDraftPreview(kind)
}
async function refreshDraftPreview(kind: string) {
  const d = sheetDraft.value[kind]
  if (!d) return
  const feature = String(d.fields.feature || '').trim()
  if (!feature) { d.preview = ''; return }
  const qs = new URLSearchParams({ feature, module_en: suggestModuleEn(feature) })
  if (currentProjectId.value) qs.set('project_id', String(currentProjectId.value))
  try { d.preview = (await api(`/api/cases/id-preview?${qs}`)).case_uid } catch { d.preview = '' }
}
function onDraftFeature(kind: string) {
  clearTimeout(draftPreviewTimer)
  draftPreviewTimer = setTimeout(() => refreshDraftPreview(kind), 250)
}
async function saveSheetDraft(kind: string) {
  const d = sheetDraft.value[kind]
  if (!d) return
  if (!String(d.fields.feature || '').trim()) { message.value = '先选模块，编号会自动生成'; return }
  if (!String(d.fields.title || '').trim()) { message.value = '标题不能为空'; return }
  await guard(async () => {
    const module_en = suggestModuleEn(d.fields.feature)
    const fields = kind === 'api' ? { ...d.fields }
      : { ...d.fields, sheet: sheetFilter.value || 'Sheet1', steps: [{ fields: { step_num: 1, ...d.step } }] }
    const saved = await api(`/api/cases/${kind}`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ fields, module_en })) })
    message.value = `已新增 ${saved.case_uid}（与预览一致）`
    sheetDraft.value[kind] = null
    await loadAll()
  })
}
const sheetEditing = ref<string>('')
const sheetEditValue = ref<any>('')
const sheetUndo = ref<AnyObj | null>(null)
function setCaseView(kind: string, v: string) {
  caseView.value[kind] = v
  localStorage.setItem(`tp_case_view_${kind}`, v)
}
function toggleSheetCol(kind: string, field: string, on: boolean) {
  const list = sheetCols.value[kind]
  sheetCols.value[kind] = on ? [...list, field] : list.filter((f: string) => f !== field)
  localStorage.setItem(`tp_sheet_cols_${kind}`, JSON.stringify(sheetCols.value[kind]))
}
function visibleCols(kind: string) {
  return SHEET_COLS[kind].filter((c: any[]) => c[0] === 'id' || sheetCols.value[kind].includes(c[0]))
}
function sheetKey(kind: string, caseId: number, field: string, stepId?: number) {
  return stepId ? `${kind}:${caseId}:s${stepId}:${field}` : `${kind}:${caseId}:${field}`
}
function sheetVal(kind: string, c: AnyObj, field: string, step?: AnyObj) {
  const key = sheetKey(kind, c.id, field, step?.id)
  if (key in sheetEdits.value) return sheetEdits.value[key]
  if (kind === 'ui' && step && !['id', 'feature', 'story', 'title', 'is_true'].includes(field)) {
    return step.fields[field]
  }
  return c.fields[field]
}
function sheetDisplay(kind: string, c: AnyObj, field: string, step?: AnyObj, stepIdx?: number) {
  if (kind === 'ui' && step && field === 'step_num') return (stepIdx ?? 0) + 1
  if (kind === 'ui' && step && stepIdx !== undefined && stepIdx > 0 &&
      ['id', 'feature', 'story', 'title', 'is_true'].includes(field)) return ''
  const v = sheetVal(kind, c, field, step)
  if (v === null || v === undefined || v === '') return ''
  if (typeof v === 'boolean') return v ? '是' : '否'
  const text = typeof v === 'object' ? JSON.stringify(v) : String(v)
  return text.length > 42 ? text.slice(0, 42) + '…' : text
}
function sheetSelect(kind: string, c: AnyObj, col: any[], step?: AnyObj, stepIdx?: number, ev?: MouseEvent) {
  const cur = sheetVal(kind, c, col[0], step)
  sheetCell.value = makeSheetCell(kind, c, col, step, stepIdx)
  sheetHintCell.value = sheetCell.value
  // 点已有单元格直接编辑：简单字段进编辑态，复杂字段在贴格提示里填
  if (col[2] && canWrite.value) {
    const caseLevel = kind === 'ui' && ['feature', 'story', 'title', 'is_true'].includes(col[0])
    sheetEditing.value = sheetKey(kind, c.id, col[0], caseLevel ? undefined : step?.id)
    sheetEditValue.value = cur ?? ''
  }
  // 复杂字段点格后固定提示，方便在弹窗里填；简单字段悬浮提示，移出自动消失
  sheetHintPinned.value = !col[2]
  sheetHintOpen.value = true
  placeSheetHint((ev?.currentTarget as HTMLElement) || null)
}
async function sheetDblClick(kind: string, c: AnyObj, col: any[], step?: AnyObj, stepIdx?: number, ev?: MouseEvent) {
  sheetSelect(kind, c, col, step, stepIdx, ev)
  if (!col[2]) return  // 复杂字段在贴格提示里填，编号不可改
  if (!canWrite.value) { message.value = '当前账号只能查看，不能改表格'; return }
  const caseLevel = kind === 'ui' && ['feature', 'story', 'title', 'is_true'].includes(col[0])
  sheetEditing.value = sheetKey(kind, c.id, col[0], caseLevel ? undefined : step?.id)
  sheetEditValue.value = sheetVal(kind, c, col[0], step) ?? ''
}
function sheetCommit(kind: string, c: AnyObj, col: any[], step?: AnyObj) {
  const caseLevel = kind === 'ui' && ['feature', 'story', 'title', 'is_true'].includes(col[0])
  const key = sheetKey(kind, c.id, col[0], caseLevel ? undefined : step?.id)
  let v: any = sheetEditValue.value
  if (['is_true', 'is_mock'].includes(col[0])) v = v === true || v === 'true' || v === '是'
  if (['order', 'reruns', 'index'].includes(col[0]) && v !== '') v = Number(v)
  sheetEdits.value = { ...sheetEdits.value, [key]: v }
  const errs = { ...sheetErrors.value }; delete errs[key]; sheetErrors.value = errs
  sheetEditing.value = ''
}
function sheetPaste(kind: string, ev: ClipboardEvent) {
  const cell = sheetCell.value
  if (!cell || cell.kind !== kind) return
  const text = ev.clipboardData?.getData('text') || ''
  if (!text.includes('\t') && !text.includes('\n')) return
  ev.preventDefault()
  const pool = kind === 'api' ? filteredApi.value : filteredUi.value
  const startRow = pool.findIndex((c: AnyObj) => c.id === cell.caseId)
  const cols = visibleCols(kind)
  const startCol = cols.findIndex((c: any[]) => c[0] === cell.field)
  if (startRow < 0 || startCol < 0) return
  const edits = { ...sheetEdits.value }
  text.replace(/\r/g, '').split('\n').filter(Boolean).forEach((line, ri) => {
    const target = pool[startRow + ri]
    if (!target) return
    line.split('\t').forEach((val, ci) => {
      const col = cols[startCol + ci]
      if (col && col[2]) edits[sheetKey(kind, target.id, col[0])] = val
    })
  })
  sheetEdits.value = edits
  message.value = '已粘贴到表格（黄色为待保存），点保存提交'
}
function sheetDirtyCount(kind: string) {
  return Object.keys(sheetEdits.value).filter(k => k.startsWith(kind + ':')).length +
    Object.keys(sheetDeletedSteps.value).length
}
function buildSheetRows(kind: string) {
  const pool = kind === 'api' ? apiCases.value : uiCases.value
  const byCase: AnyObj = {}
  for (const [key, v] of Object.entries(sheetEdits.value)) {
    const [k, cid, a, b] = key.split(':')
    if (k !== kind) continue
    const row = byCase[cid] ||= { id: Number(cid), fields: {}, steps: {} }
    if (b !== undefined) {
      const sid = a.slice(1)
      ;(row.steps[sid] ||= { id: Number(sid), fields: {} }).fields[b] = v
    } else row.fields[a] = v
  }
  if (kind === 'ui') {
    for (const [cid, sids] of Object.entries(sheetDeletedSteps.value)) {
      const row = byCase[cid] ||= { id: Number(cid), fields: {}, steps: {} }
      row.deleted_step_ids = sids
    }
  }
  return Object.values(byCase).map((row: AnyObj) => {
    const c = pool.find((x: AnyObj) => x.id === row.id)
    return { id: row.id, version: c?.version ?? 1, fields: row.fields,
             steps: Object.values(row.steps),
             deleted_step_ids: row.deleted_step_ids || [] }
  })
}
function snapshotSheet(kind: string, rows: AnyObj[]) {
  const pool = kind === 'api' ? apiCases.value : uiCases.value
  return rows.map(row => {
    const c = pool.find((x: AnyObj) => x.id === row.id)
    return { id: row.id,
      fields: Object.fromEntries(Object.keys(row.fields)
        .map(f => [f, c?.fields[f] ?? null])),
      steps: (row.steps || []).map((st: AnyObj) => {
        const old = c?.steps?.find((s: AnyObj) => s.id === st.id)
        return { id: st.id, fields: Object.fromEntries(
          Object.keys(st.fields).map(f => [f, old?.fields[f] ?? null])) }
      }),
      deleted_steps: (row.deleted_step_ids || []).map((sid: number) => {
        const old = c?.steps?.find((s: AnyObj) => s.id === sid)
        return old ? { fields: { ...old.fields } } : null
      }).filter(Boolean) }
  })
}
async function saveSheet(kind: string) {
  const rows = buildSheetRows(kind)
  if (!rows.length) { message.value = '表格没有待保存的修改'; return }
  const before = snapshotSheet(kind, rows)
  await guard(async () => {
    const r = await api(`/api/cases/${kind}/sheet-save`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ rows })) })
    const errs: AnyObj = {}
    for (const e of r.errors || []) {
      errs[sheetKey(kind, e.id, e.field)] = e.message
    }
    sheetErrors.value = errs
    if ((r.errors || []).length) nextTick(() => document.querySelector('.sheetgrid td.bad')?.scrollIntoView({ block: 'center', inline: 'center' }))
    const savedIds = new Set((r.saved || []).map((c: AnyObj) => c.id))
    const edits = { ...sheetEdits.value }
    for (const key of Object.keys(edits)) {
      if (savedIds.has(Number(key.split(':')[1]))) delete edits[key]
    }
    sheetEdits.value = edits
    if (kind === 'ui') {
      const del = { ...sheetDeletedSteps.value }
      for (const id of savedIds) delete del[id as number]
      sheetDeletedSteps.value = del
    }
    sheetUndo.value = { kind, before: before.filter((b: AnyObj) => savedIds.has(b.id)),
      versions: Object.fromEntries((r.saved || []).map((c: AnyObj) => [c.id, c.version])) }
    message.value = r.errors?.length
      ? `已保存 ${r.saved.length} 条，${r.errors.length} 处有误标红未保存`
      : `表格已保存 ${r.saved.length} 条`
    await loadAll()
  })
}
async function undoSheet() {
  const undo = sheetUndo.value
  if (!undo) return
  await guard(async () => {
    const rows = undo.before.map((b: AnyObj) => ({
      id: b.id, version: undo.versions[b.id], fields: b.fields,
      steps: [...b.steps, ...(b.deleted_steps || [])] }))
    const r = await api(`/api/cases/${undo.kind}/sheet-save`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ rows })) })
    message.value = r.errors?.length ? '撤销时有冲突，请刷新查看' : '已撤销上次表格保存'
    sheetUndo.value = null
    await loadAll()
  })
}
function sheetDeleteStep(c: AnyObj, step: AnyObj) {
  const cur = sheetDeletedSteps.value[c.id] || []
  sheetDeletedSteps.value = { ...sheetDeletedSteps.value, [c.id]: [...cur, step.id] }
}
function uiSheetSteps(c: AnyObj) {
  const gone = new Set(sheetDeletedSteps.value[c.id] || [])
  return (c.steps || []).filter((s: AnyObj) => !gone.has(s.id))
}
function sheetHintPicks(field: string): string[] {
  const picks: AnyObj = {
    method: ['get', 'post', 'put', 'delete', 'patch'],
    path: ['/auth/login', '/auth/captcha'],
    feature: allFeatures.value.slice(0, 6),
    story: allStories.value.slice(0, 6),
    by: ['xpath', 'css selector', 'id', 'name'],
    is_true: ['是', '否'], is_mock: ['是', '否'],
    order: ['1', '2', '3'], reruns: ['0', '1', '3'],
  }
  return picks[field] || []
}
function sheetPickValue(v: string) {
  const cell = sheetHintCell.value || sheetCell.value
  if (!cell || !cell.simple) return
  const pool = cell.kind === 'api' ? apiCases.value : uiCases.value
  const c = pool.find((x: AnyObj) => x.id === cell.caseId)
  if (!c) return
  const col = SHEET_COLS[cell.kind].find((x: any[]) => x[0] === cell.field)
  sheetEditValue.value = v
  sheetCommit(cell.kind, c, col,
    cell.stepId ? c.steps?.find((s: AnyObj) => s.id === cell.stepId) : undefined)
}

function sheetCommitComplex() {
  const cell = sheetHintCell.value || sheetCell.value
  if (!cell || cell.simple || cell.field === 'id' || !canWrite.value) return
  sheetEdits.value = { ...sheetEdits.value,
    [sheetKey(cell.kind, cell.caseId, cell.field)]: cell.value }
  message.value = '已改（黄色待保存），点保存提交'
}

const latest = computed(() => dash.value.latest_run)
const passRate = computed(() => latest.value && latest.value.total
  ? Math.round(latest.value.passed / latest.value.total * 1000) / 10 + '%' : '—')

async function editApi(c: AnyObj) {
  editingApi.value = JSON.parse(JSON.stringify(c)); debugResult.value = null
  wizardStep.value = 1; advancedMode.value = false; appliedTemplateId.value = null
  easy.value = await api('/api/cases/api/easy-parse', { method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(pidBody({ fields: c.fields })) })
}
function newApi() { debugResult.value = null; wizardStep.value = 1
  advancedMode.value = false; appliedTemplateId.value = null; moduleEn.value = ''
  easy.value = blankEasy()
  editingApi.value = { id: null, fields: { id: '', feature: '', story: '', order: 1, title: '', method: 'get',
    path: '', headers: '', params: '', data: '', json: '', files: '', check: '', expected: '',
    sql_check: '', sql_expected: '', jsonExData: '', sqlExData: '', reExData: '', reruns: 0, is_mock: false, is_true: true } }
}
async function debugApi() {
  debugBusy.value = true; debugResult.value = null
  try {
    debugResult.value = await api('/api/cases/api/debug', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ fields: editingApi.value!.fields,
      easy: advancedMode.value ? undefined : easy.value, env_name: envName.value })) })
  } catch (err) { debugResult.value = { status: 'failed', failures: [String(err)], log: [] } }
  debugBusy.value = false
}
async function saveApi() {
  const c = editingApi.value!
  const body = JSON.stringify(pidBody({ fields: c.fields,
    module_en: c.id ? undefined : moduleEn.value,
    easy: advancedMode.value ? undefined : easy.value }))
  const opts = { method: c.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body }
  const saved = await api(c.id ? `/api/cases/api/${c.id}` : '/api/cases/api', opts)
  await recordTemplateApply('case', saved)
  await loadAll(); message.value = '接口用例已保存'; editingApi.value = null; 
}
function editUi(c: AnyObj) { editingUi.value = JSON.parse(JSON.stringify(c)); wizardStep.value = 1; appliedTemplateId.value = null }
function newUi() { wizardStep.value = 1; appliedTemplateId.value = null; moduleEn.value = ''
  editingUi.value = { id: null, sheet: 'Sheet1', fields: { id: '', feature: '', story: '', title: '', is_true: true },
    steps: [{ fields: { step_num: 1, step_name: '', keyword: 'open', by: '', value: '', data: '', index: null } }] }
}
async function saveUi() {
  const c = editingUi.value!
  const fields = { ...c.fields, sheet: c.sheet, steps: c.steps }
  const opts = { method: c.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
                 body: JSON.stringify(pidBody({ fields, module_en: c.id ? undefined : moduleEn.value })) }
  const saved = await api(c.id ? `/api/cases/ui/${c.id}` : '/api/cases/ui', opts)
  await recordTemplateApply('case', saved)
  await loadAll(); message.value = 'UI 用例已保存'; editingUi.value = null; 
}
async function onImportFile(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]
  if (!file) return
  const form = new FormData(); form.append('file', file)
  const qs = `?conflict=${importConflict.value}&project_id=${currentProjectId.value}`
  const r = await fetch(`/api/import${qs}`, { method: 'POST', body: form,
    headers: { Authorization: `Bearer ${token.value}` } })
  importResult.value = await r.json()
  if (r.status === 409) message.value = importResult.value!.detail
  await loadAll()
}
async function startRun(body: AnyObj) {
  const run = await api('/api/runs', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body) })
  page.value = 'run'; currentRun.value = run; expandedResult.value = null
  if (run.warning) message.value = '⚠ ' + run.warning
  const timer = setInterval(async () => {
    currentRun.value = await api(`/api/runs/${run.id}`)
    if (currentRun.value?.status === 'finished') { clearInterval(timer); await loadAll() }
  }, 800)
}
async function runApi(ids: number[] = []) {
  await startRun(pidBody({ case_ids: ids, env_name: envName.value, kind: 'api',
                   concurrency: concurrency.value }))
}
async function runUi(ids: number[] = []) {
  await startRun(pidBody({ case_ids: ids, env_name: envName.value, kind: 'ui' }))
}
function toggleSelect(kind: 'api' | 'ui', id: number, checked: boolean) {
  const list = kind === 'api' ? selectedApi : selectedUi
  list.value = checked ? [...new Set([...list.value, id])] : list.value.filter(x => x !== id)
}
async function saveNotify() {
  notify.value = await api('/api/tools/notify-config', { method: 'PUT',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(notify.value) })
  notifyMsg.value = '通知配置已保存（密钥脱敏显示，****** 表示不修改）'
}
async function testNotify(channel = '') {
  notifyBusy.value = true; notifyMsg.value = '发送中…'
  try {
    await saveNotify()
    const r = await api('/api/tools/notify-config/test', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ channel }) })
    notifyMsg.value = r.message
  } catch (err) { notifyMsg.value = '发送失败：' + String(err) }
  notifyBusy.value = false
}
const shareDays = ref<number | null>(7)
const shareList = ref<AnyObj[]>([])
const shareUrl = ref('')
const allureBusy = ref(false)
async function openRun(r: AnyObj) {
  currentRun.value = await api(`/api/reports/${r.id}`); expandedResult.value = null
  shareUrl.value = ''; shareList.value = []
  try { shareList.value = await api(`/api/reports/${r.id}/shares`) } catch { /* 列表失败不挡报告 */ }
  page.value = 'run'
}
async function generateAllure() {
  if (!currentRun.value) return
  allureBusy.value = true
  try {
    const r = await api(`/api/reports/${currentRun.value.id}/allure`, { method: 'POST' })
    currentRun.value.allure = r; toast(r.message, r.generated ? '' : 'error')
  } catch (err) { toast('生成失败：' + String(err), 'error') }
  finally { allureBusy.value = false }
}
async function createShare() {
  if (!currentRun.value) return
  const r = await api(`/api/reports/${currentRun.value.id}/shares`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expires_days: shareDays.value }) })
  shareUrl.value = r.url
  shareList.value = await api(`/api/reports/${currentRun.value.id}/shares`)
  try { await navigator.clipboard.writeText(r.url); toast('分享链接已生成并复制') }
  catch { toast('分享链接已生成，请手动复制') }
}
async function revokeShare(s: AnyObj) {
  if (!currentRun.value || !await askConfirm('撤销这条分享链接？撤销后打开链接会显示已失效。')) return
  await api(`/api/reports/${currentRun.value.id}/shares/${s.id}`, { method: 'DELETE' })
  shareList.value = await api(`/api/reports/${currentRun.value.id}/shares`)
  toast('分享链接已撤销')
}
function assertSummary(c: AnyObj) {
  const check = String(c.fields.check || '').trim()
  const kind = !check ? '无断言' : check.startsWith('{') ? '多重断言' : `单字段：${check}`
  return { kind, sql: !!String(c.fields.sql_check || '').trim() }
}
async function testDb(e: AnyObj) {
  dbTestResult.value[e.id] = { ok: null, message: '连接中…' }
  try { dbTestResult.value[e.id] = await api(`/api/environments/${e.id}/db-test`, { method: 'POST' }) }
  catch (err) { dbTestResult.value[e.id] = { ok: false, message: String(err) } }
}
// C2 分组列表：环境增删改（新增/编辑共用展开表单，删除二次确认）
const envEdit = ref<AnyObj | null>(null)
const toolOpen = ref('')
const ICONS = {
  db: 'M12 2.5c4.1 0 7.5 1.3 7.5 3s-3.4 3-7.5 3-7.5-1.3-7.5-3 3.4-3 7.5-3zM4.5 5.5v13c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-13M4.5 12c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3',
  server: 'M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 15a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM7 7.5h.01M7 16.5h.01',
  bolt: 'M13 2 4.5 13.5H11L9.5 22 19 10h-6.5L13 2z',
  edit: 'M16.9 4.1a2.1 2.1 0 0 1 3 3L8 19l-4 1 1-4L16.9 4.1z',
  trash: 'M4 7h16M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2m3 0-1 13a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1L6 7',
  plus: 'M12 5v14M5 12h14',
  bell: 'M18 9a6 6 0 1 0-12 0c0 6-2.5 7-2.5 7h17S18 15 18 9M10 20a2.2 2.2 0 0 0 4 0',
  cube: 'M12 3 21 8v8l-9 5-9-5V8l9-5zM3 8l9 5 9-5M12 13v8',
  key: 'M14.5 9.5a4.5 4.5 0 1 1-4.7 4.7L3 21v-4h4v-4h4l1.2-1.2a4.5 4.5 0 0 1 2.3-2.3zM16 8h.01',
  code: 'M8 6 3 12l5 6M16 6l5 6-5 6',
  chev: 'm9 5 7 7-7 7',
  download: 'M12 3v12m0 0 4.5-4.5M12 15 7.5 10.5M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2',
  eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
}
function blankDs(isDefault = false): AnyObj {
  return { id: null, name: '', purpose: '主库', db_type: 'mysql', host: '',
    port: 3306, db_name: '', username: '', password: '', is_default: isDefault,
    shard_enabled: false, logical_name: '', shard_strategy: 'mod',
    shard_field: '', shard_count: 4, shard_range_size: 1000,
    table_template: '', db_template: '' }
}
const envEditActiveDs = ref(0)
function scrollToEnvForm() {
  nextTick(() => {
    const el = document.querySelector('.envform-active') as HTMLElement | null
    if (!el) return
    el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    const input = el.querySelector('input:not([type=checkbox]):not([type=radio])') as HTMLInputElement | null
    input?.focus(); input?.select?.()
  })
}
function newEnv() {
  dsEdit.value = null; envEditActiveDs.value = 0
  envEdit.value = { id: null, name: '', base_url: '', mock_url: '',
    datasources: [blankDs(true)], _origDsIds: [], _origName: '' }
  scrollToEnvForm()
}
function editEnv(e: AnyObj) {
  if (!canWrite.value) { toast('当前账号仅查看，不能修改环境'); return }
  dsEdit.value = null; envEditActiveDs.value = 0
  envEdit.value = { id: e.id, name: e.name, base_url: e.base_url, mock_url: e.mock_url, _origName: e.name,
    datasources: (e.datasources || []).map((d: AnyObj) =>
      ({ ...d, password: d.password ? '******' : '' })),
    _origDsIds: (e.datasources || []).map((d: AnyObj) => d.id) }
  scrollToEnvForm()
}
async function saveEnvEdit() {
  const e = envEdit.value!
  await guard(async () => {
    const payload = { name: e.name, base_url: e.base_url, mock_url: e.mock_url }
    const saved = e.id
      ? await api(`/api/environments/${e.id}`, { method: 'PUT',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      : await api('/api/environments', { method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(pidBody(payload)) })
    const envId = saved.id || e.id
    const rows = (e.datasources || []).filter((d: AnyObj) =>
      d.id || String(d.name || '').trim() || String(d.host || '').trim())
    const keepIds = new Set(rows.filter((d: AnyObj) => d.id).map((d: AnyObj) => d.id))
    for (const id of e._origDsIds || [])
      if (!keepIds.has(id)) await api(`/api/datasources/${id}`, { method: 'DELETE' })
    for (const d of rows) {
      if (d.id) await api(`/api/datasources/${d.id}`, { method: 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) })
      else await api(`/api/environments/${envId}/datasources`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) })
    }
    await loadAll(); message.value = `环境 ${e.name} 已保存`; envEdit.value = null; 
  })
}
async function deleteEnv(e: AnyObj) {
  if (!await askConfirm(`删除环境「${e.name}」？删除后不可恢复。`)) return
  await guard(async () => {
    await api(`/api/environments/${e.id}`, { method: 'DELETE' })
    await loadAll(); message.value = `环境 ${e.name} 已删除`; 
  })
}

// 一环境多数据源：环境 -> 数据源列表（分库分表为数据源组）
const dsEdit = ref<AnyObj | null>(null)
const dsTestResult = ref<Record<number, AnyObj>>({})
const expandedEnv = ref<number | null>(null)
const DS_PURPOSES = ['主库', '订单库', '日志库', '用户库', '商品库', '支付库', '报表库', '缓存']
const DS_TYPES = [{ value: 'mysql', label: 'MySQL', port: 3306 },
  { value: 'postgresql', label: 'PostgreSQL', port: 5432 },
  { value: 'redis', label: 'Redis', port: 6379 }]
function newDs(e: AnyObj) {
  if (!canWrite.value) { toast('当前账号仅查看，不能新增数据源'); return }
  expandedEnv.value = e.id; envEdit.value = null
  dsEdit.value = { ...blankDs(!(e.datasources || []).length), environment_id: e.id,
    _origName: '', _index: (e.datasources || []).length }
  scrollToEnvForm()
}
function editDs(e: AnyObj, d: AnyObj, j = 0) {
  if (!canWrite.value) { toast('当前账号仅查看，不能修改数据源'); return }
  expandedEnv.value = e.id; envEdit.value = null
  dsEdit.value = { ...d, environment_id: e.id, _origName: d.name, _index: j,
    password: d.password ? '******' : '' }
  scrollToEnvForm()
}
function dsFormFor(e: AnyObj, d: AnyObj | null) {
  return !!dsEdit.value && dsEdit.value.environment_id === e.id &&
    (dsEdit.value.id ? !!d && dsEdit.value.id === d.id : !d)
}
function envFormFor(e: AnyObj | null) {
  return !!envEdit.value && (envEdit.value.id ? !!e && envEdit.value.id === e.id : !e)
}
// 整行可点：点数据源行就打开该行正下方的编辑表单；已打开时滚到表单
function onDsRowClick(e: AnyObj, d: AnyObj, j: number) {
  if (dsEdit.value && dsEdit.value.id === d.id) { scrollToEnvForm(); return }
  editDs(e, d, j)
}
async function saveDs() {
  const d = { ...dsEdit.value! }
  delete d._origName; delete d._index; delete d._previewKey
  await guard(async () => {
    if (d.id) await api(`/api/datasources/${d.id}`, { method: 'PUT',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) })
    else await api(`/api/environments/${d.environment_id}/datasources`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(d) })
    await loadAll(); message.value = `数据源 ${d.name} 已保存`; dsEdit.value = null; 
  })
}
async function deleteDs(d: AnyObj) {
  if (!await askConfirm(`删除数据源「${d.name}」？被用例引用的会被后端拦截并提示。`)) return
  await guard(async () => {
    await api(`/api/datasources/${d.id}`, { method: 'DELETE' })
    await loadAll(); message.value = `数据源 ${d.name} 已删除`; 
  })
}
async function testDs(d: AnyObj) {
  dsTestResult.value[d.id] = { ok: null, message: '连接中…' }
  try { dsTestResult.value[d.id] = await api(`/api/datasources/${d.id}/test`, { method: 'POST' }) }
  catch (err) { dsTestResult.value[d.id] = { ok: false, message: String(err) } }
}
function dsTypeLabel(t: string) {
  return DS_TYPES.find(x => x.value === t)?.label || t
}
function onDsTypeChange() {
  const t = DS_TYPES.find(x => x.value === dsEdit.value!.db_type)
  if (t) dsEdit.value!.port = t.port
}
// 用例填写选数据源：跨环境按名称去重（执行时按所选环境同名数据源连）
function dsOptions() {
  const seen = new Map<string, AnyObj>()
  for (const e of envs.value) for (const d of e.datasources || [])
    if (!seen.has(d.name)) seen.set(d.name, d)
  return [...seen.values()]
}
function dsByName(name: string) {
  return dsOptions().find(d => d.name === name) || null
}
function crc32(text: string) {
  let crc = 0xffffffff
  for (const byte of new TextEncoder().encode(text)) {
    crc ^= byte
    for (let i = 0; i < 8; i++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1))
  }
  return (crc ^ 0xffffffff) >>> 0
}
function shardPreview(ds: AnyObj | null, shardKey: string) {
  if (!ds) return '默认库（环境默认数据源）'
  if (!ds.shard_enabled) return `库 ${ds.db_name || '-'}（未分片）`
  const key = String(shardKey || '').trim()
  if (!key || key.includes('{{'))
    return `分片库：填分片键值（${ds.shard_field || '分片键'}）后预览路由`
  const count = Number(ds.shard_count) || 0
  if (!count) return '分片数未配置'
  let idx = 0
  const num = /^-?\d+(\.\d+)?$/.test(key) ? Math.trunc(Number(key)) : null
  if (ds.shard_strategy === 'hash') idx = crc32(key) % count
  else if (ds.shard_strategy === 'range') {
    if (num === null) return '范围分片需数字分片键'
    idx = Math.min(Math.floor(Math.abs(num) / (Number(ds.shard_range_size) || 1)), count - 1)
  } else idx = num === null ? crc32(key) % count : Math.abs(num) % count
  const db = String(ds.db_template || ds.db_name || '').replace('{shard}', String(idx))
  const table = String(ds.table_template || '').replace('{shard}', String(idx))
  return `分片 ${idx} → 库 ${db || '-'}${table ? ' / 表 ' + table : ''}`
}
// --- 傻瓜式填写整包：向导/变量池/数据资产/影响清单 -------------------------------
const keywords = ref<AnyObj[]>([])
const assertionTemplates = ref<AnyObj[]>([])
const assertionMethods = ref<AnyObj[]>([])
const caseTemplates = ref<AnyObj[]>([])
const wizardStep = ref(1)
const advancedMode = ref(false)
const appliedTemplateId = ref<number | null>(null)
const appliedAssertionId = ref<number | null>(null)
const varTab = ref('global')
const keywordCategory = ref('')
const keywordQuery = ref('')
const keywordEdit = ref<AnyObj | null>(null)
const uiAssertDraft = ref<AnyObj>({ type: 'assert_text', by: 'xpath', element: '', value: '' })
const comboSaveName = ref('')  // 用例第③步「存为组合」名称（可选）
const caseTemplateEdit = ref<AnyObj | null>(null)
const toolTab = ref('notify')
const impactModal = ref<AnyObj | null>(null)
const impactPage = ref<AnyObj | null>(null)
const impactChecked = ref(false)
const impactSearch = ref('')
const varPickerTarget = ref<((name: string) => void) | null>(null)
const moduleEn = ref('')
const MODULE_EN_MAP: AnyObj = { '登录': 'login', '商品中心': 'product', '商品': 'product',
  '基础信息管理': 'basedata', '系统管理': 'system', '仓库': 'warehouse',
  '库区': 'warehouse_area', '物料分类管理': 'item_type', '物料管理': 'item' }
function suggestModuleEn(feature: string) {
  if (MODULE_EN_MAP[feature]) return MODULE_EN_MAP[feature]
  const slug = String(feature || '').toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '')
  return slug
}
function onFeatureInput(feature: string) {
  moduleEn.value = suggestModuleEn(feature)
}
// 选模块即显示编号：新建按模块预览下一个编号，编辑显示现有编号
const apiIdPreview = ref(''); const uiIdPreview = ref('')
let idPreviewTimer: any = null
async function refreshIdPreview() {
  const jobs: Promise<void>[] = []
  const fetchPreview = async (feature: string) => {
    const qs = new URLSearchParams({ feature: feature || '',
      module_en: moduleEn.value || '' })
    if (currentProjectId.value) qs.set('project_id', String(currentProjectId.value))
    const r = await api(`/api/cases/id-preview?${qs}`)
    return r.case_uid as string
  }
  if (editingApi.value && !editingApi.value.id)
    jobs.push(fetchPreview(editingApi.value.fields.feature)
      .then(v => { apiIdPreview.value = v }).catch(() => {}))
  if (editingUi.value && !editingUi.value.id)
    jobs.push(fetchPreview(editingUi.value.fields.feature)
      .then(v => { uiIdPreview.value = v }).catch(() => {}))
  await Promise.all(jobs)
}
watch([() => editingApi.value?.fields.feature, () => editingUi.value?.fields.feature,
       moduleEn, currentProjectId], () => {
  clearTimeout(idPreviewTimer)
  idPreviewTimer = setTimeout(refreshIdPreview, 250)
})
// 长按拖拽排序：触摸长按 350ms 触发，鼠标按下移动触发；虚线占位，松手保存 order
const dragState = ref<AnyObj | null>(null)
let dragTimer: any = null
let suppressClick = false
function rowPointerDown(kind: string, c: AnyObj, ev: PointerEvent) {
  if (!canWrite.value) return
  if ((ev.target as HTMLElement).closest('button,input,select,a')) return
  const startX = ev.clientX, startY = ev.clientY
  const begin = () => {
    dragState.value = { kind, id: c.id, overId: c.id }
    suppressClick = true
  }
  if (ev.pointerType === 'touch') {
    dragTimer = setTimeout(begin, 350)
  }
  const move = (e: PointerEvent) => {
    if (!dragState.value) {
      if (ev.pointerType !== 'touch' &&
          Math.hypot(e.clientX - startX, e.clientY - startY) > 6) begin()
      else return
    }
    const el = document.elementFromPoint(e.clientX, e.clientY)
      ?.closest('[data-drag-id]') as HTMLElement | null
    if (el && dragState.value) dragState.value.overId = Number(el.dataset.dragId)
  }
  const up = async () => {
    clearTimeout(dragTimer)
    window.removeEventListener('pointermove', move)
    window.removeEventListener('pointerup', up)
    const st = dragState.value
    dragState.value = null
    if (!st || st.id === st.overId) { setTimeout(() => suppressClick = false, 50); return }
    const list = st.kind === 'api' ? filteredApi.value : filteredUi.value
    const ids = list.map((x: AnyObj) => x.id)
    const from = ids.indexOf(st.id), to = ids.indexOf(st.overId)
    if (from < 0 || to < 0) return
    ids.splice(to, 0, ids.splice(from, 1)[0])
    await guard(async () => {
      await api(`/api/cases/${st.kind}/reorder`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids }) })
      message.value = '排序已保存'
      await loadAll()
    })
    setTimeout(() => suppressClick = false, 50)
  }
  window.addEventListener('pointermove', move)
  window.addEventListener('pointerup', up)
}
function rowClick(fn: () => void) { if (!suppressClick) fn() }

function blankEasy(): AnyObj {
  return { headers: [], params: [], data: [], assertions: [], extracts: [],
           sql_assertions: [], files: [] }
}
const easy = ref<AnyObj>(blankEasy())
// 断言方式下拉数据来自后端，下拉只出启用方式；断言在单个用例第③步配
const HUMAN_ASSERT: AnyObj = { status_code: '返回状态是', code: '返回码是',
  contains: '返回包含文字', time: '返回要快于（毫秒）', field_equals: '字段是',
  field_type: '字段类型是', sql_contains: '数据库里有',
  assert_text: '页面有这段文字', assert_element_exist: '页面有这个元素',
  assert_url: '网址包含', assert_title: '页面标题包含', assert_alert_text: '弹窗写着' }
const HUMAN_PARAM: AnyObj = { '期望状态码': '填数字，如 200', '期望 code': '填数字，如 200',
  '期望包含的文字': '要看到的文字', '耗时上限(ms)': '最多等几毫秒', '字段名': '哪个字段',
  '期望值': '应该是', '期望类型': '应该是哪种', 'SQL 查询': '查数据库的话',
  '期望包含': '查到什么算对', '定位方式 by': '怎么找元素', '元素信息': '找哪个元素',
  '期望包含的 URL 片段': '网址里要有', '期望包含的标题': '标题里要有' }
const methodOptions = (kind: string, current = '') => assertionMethods.value
  .filter(m => m.kind === kind && (m.enabled || m.code === current))
  .map(m => ({ id: m.id, value: m.code, label: HUMAN_ASSERT[m.code] || m.name, operator: m.operator,
               enabled: m.enabled, description: m.description,
               params: (m.params || []).map((x: AnyObj) => ({ ...x, label: HUMAN_PARAM[x.label] || x.label })) }))
const ASSERT_TYPES = computed(() => methodOptions('api'))
const EXTRACT_TYPES = [
  { value: 'jsonpath', label: '从返回里取', title: '取哪个字段（点选或填字段名）', ph: '如 token' },
  { value: 'regex', label: '从文字里找', title: '要找的文字样子（高级）', ph: '如 id 后面的数字' },
  { value: 'sql', label: '查数据库取', title: '查数据库的话', ph: '如 select id from ...' },
]
function assertMeta(t: string) {
  return methodOptions('api', t).find(x => x.value === t) ||
    { value: t, label: t, operator: 'equals',
      params: [{ key: 'value', label: '期望值', placeholder: '', required: true }] }
}
function methodParams(kind: string, code: string) {
  return (kind === 'ui' ? uiAssertMeta(code) : assertMeta(code)).params || []
}
function onAssertMethodChange(row: AnyObj, kind = 'api') {
  const meta: AnyObj = kind === 'ui' ? uiAssertMeta(row.type) : assertMeta(row.type)
  row.operator = meta.operator
  for (const param of meta.params || [])
    if (row[param.key] === undefined) row[param.key] = param.key === 'by' ? 'xpath' : ''
}
// UI 断言与接口断言分开：UI 只出断言关键字类型，接口只出响应断言类型
const UI_ASSERT_TYPES = computed(() => methodOptions('ui'))
function uiAssertMeta(t: string) {
  const hit = methodOptions('ui', t).find(x => x.value === t)
  if (hit) return { ...hit, needsElement: (hit.params || []).some((x: AnyObj) => x.key === 'element') }
  return { value: t, label: t, operator: 'contains', needsElement: false,
           params: [{ key: 'value', label: '期望值', placeholder: '', required: true }] }
}
function distPct(dist: AnyObj[] | undefined, count: number) {
  const max = Math.max(...(dist || []).map((d: AnyObj) => d.count || 0), 1)
  return Math.max(4, Math.round(count / max * 100))
}
// 首页快速跳转：卡片/分布/断言分区点击进对应页并带筛选
function goPage(key: string) { page.value = key }
function goApiModule(feature: string) {
  featureFilter.value = feature === '未分模块' ? '' : feature; page.value = 'api'
}
function goUiModule(feature: string) {
  uiFeatureFilter.value = feature === '未分模块' ? '' : feature
  uiStoryFilter.value = ''; page.value = 'ui'
}
function goAssertionTemplates(kind: string) { page.value = kind === 'ui' ? 'ui' : 'api' }
function addUiAssertStep() {
  if (!editingUi.value) return
  const d = uiAssertDraft.value
  editingUi.value.steps.push({ fields: {
    step_num: editingUi.value.steps.length + 1,
    step_name: uiAssertMeta(d.type).label, keyword: d.type,
    by: d.by || '', value: d.element || '', data: d.value || '', index: null } })
  message.value = `已加断言步「${uiAssertMeta(d.type).label}」，回第②步可调顺序与内容`
}
function cardKey(ev: KeyboardEvent, fn: () => void) {
  if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); fn() }
}
function applyUiAssertionTemplate(t: AnyObj) {
  if (!editingUi.value) return
  appliedAssertionId.value = t.id
  for (const a of (t.assertions || [])) {
    editingUi.value.steps.push({ fields: {
      step_num: editingUi.value.steps.length + 1,
      step_name: uiAssertMeta(a.type).label, keyword: a.type,
      by: a.by || (uiAssertMeta(a.type).needsElement ? 'xpath' : ''),
      value: a.element || '', data: a.value || '', index: null } })
  }
  message.value = `已套用 UI 多重断言组合「${t.name}」，断言步已加到步骤末尾`
}
function extractMeta(t: string) { return EXTRACT_TYPES.find(x => x.value === t) || EXTRACT_TYPES[0] }

// 变量池：全局 -> 当前环境覆盖 -> 最近提取覆盖；secret 脱敏
const varPool = computed(() => {
  const pool: Record<string, AnyObj> = {}
  for (const v of variables.value.filter((x: AnyObj) => (x.scope || 'global') === 'global'))
    pool[v.name] = { value: v.value, source: v.is_secret ? '全局变量 · secret' : '全局变量' }
  for (const v of variables.value.filter((x: AnyObj) => x.scope === 'env' && x.env_name === envName.value))
    pool[v.name] = { value: v.value, source: `环境变量 · ${envName.value}${v.is_secret ? ' · secret' : ''}` }
  for (const [name, value] of Object.entries(latestExtracted.value.variables || {}))
    pool[name] = { value: typeof value === 'object' ? JSON.stringify(value) : String(value),
                   source: `最近提取 · 执行 #${latestExtracted.value.run_id}` }
  return pool
})
function varRefsIn(text: any): string[] {
  return [...String(text || '').matchAll(/\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g)].map(m => m[1])
}
function editingVarRefs(): string[] {
  const texts: string[] = []
  if (editingApi.value) texts.push(JSON.stringify(editingApi.value.fields), JSON.stringify(easy.value))
  if (editingUi.value) texts.push(JSON.stringify(editingUi.value))
  return [...new Set(texts.flatMap(varRefsIn))]
}
function varLabel(name: string) { return '{{' + name + '}}' }
function varChipTitle(name: string) {
  const hit = varPool.value[name]
  return hit ? `${name} = ${hit.value}（${hit.source}）`
             : `${name} 未定义或未提取到：去「数据-变量管理」新建，或先执行提取它的用例`
}
function openVarPicker(apply: (name: string) => void) { varPickerTarget.value = apply }
function pickVariable(name: string) {
  varPickerTarget.value?.(name); varPickerTarget.value = null
}

async function applyCaseTemplate(t: AnyObj) {
  appliedTemplateId.value = t.id
  if (t.kind === 'api' && editingApi.value) {
    Object.assign(editingApi.value.fields, JSON.parse(JSON.stringify(t.fields || {})))
    easy.value = await api('/api/cases/api/easy-parse', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ fields: editingApi.value.fields })) })
  } else if (t.kind === 'ui' && editingUi.value) {
    Object.assign(editingUi.value.fields, JSON.parse(JSON.stringify(t.fields || {})))
    if (t.steps?.length) editingUi.value.steps = JSON.parse(JSON.stringify(t.steps))
  }
  onFeatureInput((t.kind === 'api' ? editingApi.value : editingUi.value)?.fields.feature || '')
  message.value = `已套用模板「${t.name}」，改模板不会回写本用例`
}
async function applyAssertionTemplate(t: AnyObj) {
  appliedAssertionId.value = t.id
  // 套组合 = 把行复制进本用例（追加，不覆盖本用例已配的断言），之后逐条改删只影响本用例
  easy.value.assertions.push(...JSON.parse(JSON.stringify(t.assertions || [])))
  easy.value.sql_assertions.push(...JSON.parse(JSON.stringify(t.sql_assertions || [])))
  message.value = `已把组合「${t.name}」的断言行复制进本用例，可逐条改删，只影响本用例`
}
// 本用例断言存为组合（可选）：存进组合库供以后套用，之后改组合不回写本用例
async function saveAssertionsAsCombo(kind: string) {
  const name = comboSaveName.value.trim()
  if (!name) { message.value = '先填组合名称，再存为组合'; return }
  let assertions: AnyObj[] = [], sql_assertions: AnyObj[] = []
  if (kind === 'api') {
    assertions = JSON.parse(JSON.stringify(easy.value.assertions || []))
    sql_assertions = JSON.parse(JSON.stringify(easy.value.sql_assertions || []))
  } else if (editingUi.value) {
    assertions = uiAssertSteps().map((st: AnyObj) => ({
      type: st.fields.keyword, by: st.fields.by || '',
      element: st.fields.value || '', value: st.fields.data || '' }))
  }
  if (!assertions.length && !sql_assertions.length) {
    message.value = '本用例还没有断言，先加一条再存为组合'; return }
  await guard(async () => {
    await api('/api/assertion-templates', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ name, kind, assertions, sql_assertions,
        description: '从用例断言存入' })) })
    comboSaveName.value = ''
    message.value = `已存为组合「${name}」，以后套用是复制行进来，改组合不回写本用例`
    await loadAll()
  })
}
// UI 用例断言步（第③步逐条编辑）：断言步就是步骤里的断言关键字行
function uiAssertSteps(): AnyObj[] {
  if (!editingUi.value) return []
  return editingUi.value.steps.filter(
    (x: AnyObj) => keywordHint(x.fields.keyword).startsWith('断言'))
}
function uiStepParam(step: AnyObj, key: string) {
  const f = step.fields
  return key === 'by' ? (f.by || '') : key === 'element' ? (f.value || '')
    : key === 'value' ? (f.data || '') : (f[key] || '')
}
function setUiStepParam(step: AnyObj, key: string, v: string) {
  const f = step.fields
  if (key === 'by') f.by = v
  else if (key === 'element') f.value = v
  else if (key === 'value') f.data = v
  else f[key] = v
}
function onUiStepMethodChange(step: AnyObj) {
  step.fields.step_name = uiAssertMeta(step.fields.keyword).label
  if (uiAssertMeta(step.fields.keyword).needsElement && !step.fields.by)
    step.fields.by = 'xpath'
}
function removeUiStep(step: AnyObj) {
  if (!editingUi.value) return
  const i = editingUi.value.steps.indexOf(step)
  if (i >= 0) editingUi.value.steps.splice(i, 1)
  editingUi.value.steps.forEach((x: AnyObj, n: number) => x.fields.step_num = n + 1)
}
async function recordTemplateApply(_entity: string, saved: AnyObj) {
  const jobs: Promise<any>[] = []
  if (appliedTemplateId.value) jobs.push(api(
    `/api/templates/case/${appliedTemplateId.value}/apply`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case_id: saved.id, case_uid: saved.case_uid,
        title: saved.fields?.title, feature: saved.fields?.feature }) }))
  if (appliedAssertionId.value) jobs.push(api(
    `/api/templates/assertion/${appliedAssertionId.value}/apply`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case_id: saved.id, case_uid: saved.case_uid,
        title: saved.fields?.title, feature: saved.fields?.feature }) }))
  appliedTemplateId.value = null; appliedAssertionId.value = null
  await Promise.all(jobs).catch(() => {})
}

// 影响清单弹窗（分级：列全/模块折叠/汇总+清单分页）
async function showImpact(title: string, impact: AnyObj, confirmLabel: string,
                          onConfirm: (viewed: boolean) => Promise<void>,
                          listPath = '') {
  impactChecked.value = false; impactSearch.value = ''; impactSearchInput.value = ''; impactPage.value = null
  impactModal.value = { title, impact, confirmLabel, onConfirm, listPath }
  if (impact.tier === 'summary' && listPath) await loadImpactPage(1)
}
async function loadImpactPage(pageNo: number) {
  const m = impactModal.value; if (!m?.listPath) return
  const sep = m.listPath.includes('?') ? '&' : '?'
  impactPage.value = await api(
    `${m.listPath}${sep}page=${pageNo}&page_size=50&q=${encodeURIComponent(impactSearch.value)}`)
}
function impactGroups(impact: AnyObj) {
  const groups: Record<string, AnyObj[]> = {}
  for (const r of impact.refs || []) (groups[r.feature || '未分模块'] ||= []).push(r)
  return Object.entries(groups).map(([feature, refs]) => ({ feature, refs }))
}
async function confirmImpact() {
  const m = impactModal.value; if (!m) return
  await m.onConfirm(impactChecked.value)
  impactModal.value = null
}
function copyImpactList(refs: AnyObj[]) {
  copyText(refs.map(r => `${r.case_uid} ${r.title}`).join('\n'))
}

// 关键字增删改查
const filteredKeywords = computed(() => keywords.value.filter(k =>
  (!keywordCategory.value || k.category === keywordCategory.value) &&
  (!keywordQuery.value || k.name.includes(keywordQuery.value) ||
   (k.description || '').includes(keywordQuery.value))))
function newKeyword() {
  keywordEdit.value = { id: null, name: '', category: '操作', description: '', steps: [] }
}
function editKeyword(k: AnyObj) { keywordEdit.value = JSON.parse(JSON.stringify(k)) }
async function saveKeyword() {
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(keywordEdit.value?.name || '')) { message.value = '关键字名只能用字母、数字、下划线，且不能以数字开头'; return }
  await guard(async () => {
    const k = keywordEdit.value!
    const body = pidBody({ name: k.name, category: k.category,
      description: k.description, steps: k.steps, sync_refs: true })
    try {
      await api(k.id ? `/api/keywords/${k.id}` : '/api/keywords',
        { method: k.id ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    } catch (err: any) {
      // 改名影响确认：后端 409 带 impact 时走弹窗（api() 只抛 detail，这里先查引用）
      const detail = await api(`/api/keywords/${k.id}`)
      if (detail.impact?.total_cases) {
        await showImpact(`改名关键字 ${detail.name} -> ${k.name}？`, detail.impact,
          '确认改名并同步更新用例引用', async () => {
            await api(`/api/keywords/${k.id}`, { method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ ...body, confirm_rename: true }) })
            message.value = '关键字已改名，引用已同步'; keywordEdit.value = null
            await loadAll()
          }, `/api/keywords/${k.id}/impact`)
        return
      }
      throw err
    }
    await loadAll(); message.value = '关键字已保存'; keywordEdit.value = null; 
  })
}
async function deleteKeyword(k: AnyObj) {
  await guard(async () => {
    const detail = await api(`/api/keywords/${k.id}`)
    const doDelete = async (viewed: boolean) => {
      const r = await api(`/api/keywords/${k.id}`, { method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true, viewed_impact: viewed }) })
      message.value = `关键字 ${k.name} 已删除（删前备份已存操作日志，可恢复）`
      ;(window as any).__lastKeywordBackup = r.backup
      await loadAll()
    }
    if (!detail.impact?.total_cases) {
      if (await askConfirm(`删除关键字 ${k.name}？没有用例引用它。`)) await doDelete(false)
      return
    }
    await showImpact(`删除关键字 ${k.name}？`, detail.impact,
      `确认删除，影响上述 ${detail.impact.total_cases} 条用例`, doDelete,
      `/api/keywords/${k.id}/impact`)
  })
}
async function restoreKeyword() {
  await guard(async () => {
    const backup = (window as any).__lastKeywordBackup
    await api('/api/keywords/restore', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody(backup ? { backup } : {})) })
    await loadAll(); message.value = '关键字已按删前备份恢复'; 
  })
}

function newCaseTemplate(kind = 'api') {
  caseTemplateEdit.value = { id: null, name: '', kind, description: '',
    fields: kind === 'api' ? { method: 'get', path: '' } : {}, steps: [] }
}
async function saveCaseTemplate() {
  await guard(async () => {
    const t = caseTemplateEdit.value!
    await api(t.id ? `/api/case-templates/${t.id}` : '/api/case-templates',
      { method: t.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody(t)) })
    await loadAll(); message.value = '用例模板已保存'; caseTemplateEdit.value = null; 
  })
}
async function saveAsTemplate(kind: string, c: AnyObj) {
  const name = prompt('模板名称', `${c.fields.title || c.case_uid}模板`)
  if (!name) return
  await guard(async () => {
    await api('/api/case-templates/from-case', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ kind, case_id: c.id, name })) })
    await loadAll(); message.value = '已存为用例模板'; 
  })
}
async function deleteTemplate(entity: string, t: AnyObj) {
  await guard(async () => {
    const base = '/api/case-templates'
    const detail = await api(`${base}/${t.id}`)
    const doDelete = async (viewed: boolean) => {
      await api(`${base}/${t.id}`, { method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true, viewed_impact: viewed }) })
      await loadAll(); message.value = `模板「${t.name}」已删除（已建用例不受影响）`; 
    }
    if (!detail.impact?.total_cases) {
      if (await askConfirm(`删除模板「${t.name}」？`)) await doDelete(false)
      return
    }
    await showImpact(`删除模板「${t.name}」？`, detail.impact,
      '确认删除（已建用例不受影响）', doDelete,
      `/api/templates/${entity}/${t.id}/impact`)
  })
}
function keywordHint(name: string) {
  const k = keywords.value.find(x => x.name === name)
  return k ? `${k.category} · ${k.description}` : '未知关键字（执行时会报错）'
}
// 关键字逐步填写说明来自后端 field-guide 单一数据源（keyword_steps/locator_by）：
// 按所选关键字动态决定露不露定位/数据框，data 标题/说明/示例随关键字变。
function stepGuide(name: string): AnyObj | null {
  return (fieldGuide.value.keyword_steps || []).find((g: AnyObj) => g.keyword === name) || null
}
function stepNeeds(name: string) {
  const g = stepGuide(name)
  if (g) return { by: !!g.needs_locator, value: !!g.needs_locator, data: !!g.data }
  // 自定义组合关键字：调用步 by/value 不参与展开，只 data 透传给组合内未填 data 的步
  const kw = keywords.value.find(x => x.name === name)
  if (kw?.steps?.length) return { by: false, value: false, data: true }
  return { by: true, value: true, data: true }
}
function stepDataGuide(name: string): AnyObj {
  const g = stepGuide(name)
  if (g?.data) return g.data
  const kw = keywords.value.find(x => x.name === name)
  if (kw?.steps?.length) return { title: '组合关键字参数（可选）',
    help: '填了会传给组合步骤里没填数据的那一步（如登录账号）；组合内已填好的不用再填。',
    example: "{'username': 'your-username', 'password': 'your-password', 'code': '2'}" }
  return { title: '数据 data', help: '这个关键字需要的数据，没有就留空。', example: '' }
}
function stepLocatorTitle(name: string) {
  return stepGuide(name)?.locator_title || '元素信息 value'
}
function locatorGuide(by: string): AnyObj {
  return (fieldGuide.value.locator_by || {})[by] ||
    { help: '先选定位方式，再按该方式填元素定位。', example: "//button[text()='新增']" }
}
// 各关键字 data 常用值点选（真填入，手写保留）
function stepDataPicks(name: string): Pick[] {
  const map: Record<string, Pick[]> = {
    wait: [{ label: '0.5 秒', value: '0.5' }, { label: '1 秒', value: '1' },
      { label: '2 秒', value: '2' }, { label: '3 秒', value: '3' }, { label: '5 秒', value: '5' }],
    open: ['/login', '/', '/home'],
    input: ['admin', 'your-username', 'TEST-WH7'],
    assert_text: ['新增成功', '保存成功', '操作成功', '删除成功'],
    assert_alert_text: ['新增成功', '保存成功', '确定'],
    assert_url: ['/login', '/home', '/list'],
    assert_title: ['首页', '登录', '仓库管理'],
    select_by_text: ['已启用', '已禁用', '是', '否'],
    select_by_value: ['1', '0', 'true', 'false'],
    switch_to_window: [{ label: '第一个窗口', value: '0' }, { label: '第二个窗口', value: '1' }],
    scroll_to: [{ label: '滚到顶部', value: "{'x': 0, 'y': 0}" },
      { label: '向下滚 1000', value: "{'x': 0, 'y': 1000}" },
      { label: '滚到底部', value: "{'x': 0, 'y': 100000}" }],
    login: [{ label: '账号字典模板', value:
      "{'username': 'your-username', 'password': 'your-password', 'code': '2'}" }],
    get_attribute: [{ label: '提取 data-id', value: "{'row_id': 'data-id'}" },
      { label: '提取文字', value: "{'text': 'innerText'}" },
      { label: '提取链接', value: "{'href': 'href'}" }],
    drag_and_drop: [{ label: '目标：弹窗区', value: "{'by': 'xpath', 'value': \"//div[@role='alert']\"}" }],
    upload: ['/data/upload/demo.xlsx'],
    execute_js: [{ label: '滚动到底部', value: 'window.scrollTo(0, document.body.scrollHeight)' },
      { label: '点击首个按钮', value: "document.querySelector('button').click()" }],
  }
  return map[name] || []
}
// 断言方式参数常用值点选
function assertParamPicks(kind: string, type: string, param: AnyObj): Pick[] {
  if (param.key === 'by') return BY_OPTIONS
  if (param.key === 'element') return ["//div[@role='alert']", "//span[.='确 定']",
    "//button[text()='新增']", "//input[@placeholder='请输入编号']"]
  if (param.key === 'field') return ['code', 'data', 'id', 'name', 'token', 'status']
  if (param.key === 'sql') return [
    { label: '查名称模板', value: "select name from 表名 where code='编码';" },
    { label: '查条数模板', value: "select count(*) from 表名 where code='编码';" }]
  if (param.key === 'expected') return ['新增成功', '系统管理员', 'success']
  if (type === 'status_code') return ['200', '201', '400', '401', '403', '404', '500']
  if (type === 'code') return ['200', '0', '1']
  if (type === 'contains') return ['success', '新增成功', '操作成功']
  if (type === 'time') return [{ label: '100ms', value: '100' }, { label: '500ms', value: '500' },
    { label: '1 秒', value: '1000' }, { label: '3 秒', value: '3000' }]
  if (type === 'field_type') return ['int', 'str', 'float', 'bool', 'list', 'dict']
  if (type === 'assert_text' || type === 'assert_alert_text')
    return ['新增成功', '保存成功', '操作成功', '确定']
  if (type === 'assert_url') return ['/login', '/home', '/list']
  if (type === 'assert_title') return ['首页', '登录', '仓库管理']
  return []
}
function extractPicks(type: string): Pick[] {
  if (type === 'regex') return [
    { label: '提取 id', value: "'id': '(.*?)'" },
    { label: '提取 token', value: "'token': '(.*?)'" }]
  if (type === 'sql') return [
    { label: '查 id 模板', value: "select id from 表名 where code='编码';" },
    { label: '查整行模板', value: "select * from 表名 where code='编码';" }]
  return ['token', 'data.token', 'data.id', 'id', 'code', 'sn', 'data']
}
const KV_KEY_SUGGESTIONS: Record<string, string[]> = {
  headers: ['accept', 'Content-Type', 'x-auth-token', 'Authorization'],
  params: ['pageIndex', 'pageSize', 'id', 'code', 'name', 'keyword'],
  data: ['username', 'password', 'code', 'name', 'captcha', 'sn'],
}
const JSON_BODY_PICKS: Pick[] = [
  { label: '名称模板', value: '{"name": "测试仓库"}' },
  { label: '账号模板', value: '{"username": "your-username", "password": "your-password"}' },
  { label: '分页模板', value: '{"pageIndex": 1, "pageSize": 20}' },
]
const MOCK_HEADER_PICKS: Pick[] = [{ label: 'JSON 头', value: '{"Content-Type": "application/json"}' }]
const MOCK_BODY_PICKS: Pick[] = [
  { label: '成功响应', value: '{"code": 200, "msg": "success", "data": {}}' },
  { label: '失败响应', value: '{"code": 500, "msg": "error"}' },
  { label: '列表响应', value: '{"code": 200, "data": []}' },
]
const KV_VALUE_PICKS: Record<string, Pick[]> = {
  headers: [{ label: 'JSON', value: 'application/json' },
    { label: 'token 变量', value: '{{token}}' }],
  params: [{ label: '第 1 页', value: '1' }, { label: '每页 20', value: '20' }],
  data: ['admin', 'your-username'],
}
function stepUnusedNote(name: string) {
  const n = stepNeeds(name)
  if (!n.by && !n.data) return '这一步不用填定位，也不用填数据。'
  if (!n.by) return '这一步不用填定位。'
  if (!n.data) return '这一步不用填数据。'
  return ''
}

// 导航：大分类单色 Iconsax Linear 线条 icon+小字标题（无彩色瓷砖），小分类纯文字缩进无 icon，默认全展开
const navGroups = [
  { group: '工作台', icon: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z', items: [
    { key: 'dash', label: '概览' } ] },
  { group: '用例', icon: 'M8 6l-5 6 5 6M16 6l5 6-5 6', items: [
    { key: 'api', label: '接口用例' },
    { key: 'ui', label: 'UI 用例' } ] },
  { group: '执行', icon: 'M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM10 8l6 4-6 4z', items: [
    { key: 'run', label: '测试报告' },
    { key: 'suites', label: '套件' },
    { key: 'schedules', label: '定时任务' } ] },
  { group: '数据', icon: 'M8 3c-3 3-3 6 0 9-3 3-3 6 0 9M16 3c3 3 3 6 0 9 3 3 3 6 0 9', items: [
    { key: 'vars', label: '变量管理' },
    { key: 'keywords', label: '关键字' },
    { key: 'caseTemplates', label: '用例模板' } ] },
  { group: '环境', icon: 'M12 3c5 0 8 1.3 8 3s-3 3-8 3-8-1.3-8-3 3-3 8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3', items: [
    { key: 'env', label: '环境与数据库' } ] },
  { group: '工具', icon: 'M14 7a4 4 0 0 1 5.6-3.6L16 7l1 1 3.6-3.6A4 4 0 0 1 17 10l-8.5 8.5a2.1 2.1 0 0 1-3-3z', items: [
    { key: 'tools', label: '工具' } ] },
  { group: '系统', icon: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM3 21c0-3.5 2.7-5 6-5s6 1.5 6 5M16 4a4 4 0 0 1 0 7M21 21c0-3-1.8-4.6-4-5', items: [
    { key: 'users', label: '用户与成员' },
    { key: 'logs', label: '操作日志' },
    { key: 'backup', label: '备份恢复' },
    { key: 'guide', label: '填写说明' } ] },
]
// --- 操作使用优化（通用 UX，不加业务逻辑）-----------------------------------
// 搜索：输入防抖自动搜（300ms），回车立即搜，Esc/× 清空
const queryInput = ref(''); const uiQueryInput = ref('')
const keywordQueryInput = ref(''); const impactSearchInput = ref('')
const debounceTimers: Record<string, any> = {}
function debounceApply(key: string, apply: () => void) {
  clearTimeout(debounceTimers[key]); debounceTimers[key] = setTimeout(apply, 300)
}
watch(queryInput, v => debounceApply('api', () => { query.value = v.trim() }))
watch(uiQueryInput, v => debounceApply('ui', () => { uiQuery.value = v.trim() }))
watch(keywordQueryInput, v => debounceApply('kw', () => { keywordQuery.value = v.trim() }))
watch(impactSearchInput, v => debounceApply('impact', () => {
  impactSearch.value = v.trim()
  if (impactModal.value?.impact?.tier === 'summary') loadImpactPage(1)
}))
function searchEnter(kind: string) {
  clearTimeout(debounceTimers[kind])
  if (kind === 'api') query.value = queryInput.value.trim()
  if (kind === 'ui') uiQuery.value = uiQueryInput.value.trim()
  if (kind === 'kw') keywordQuery.value = keywordQueryInput.value.trim()
  if (kind === 'impact') { impactSearch.value = impactSearchInput.value.trim()
    if (impactModal.value?.impact?.tier === 'summary') loadImpactPage(1) }
}
function searchClear(kind: string) {
  if (kind === 'api') { queryInput.value = ''; query.value = '' }
  if (kind === 'ui') { uiQueryInput.value = ''; uiQuery.value = '' }
  if (kind === 'kw') { keywordQueryInput.value = ''; keywordQuery.value = '' }
  if (kind === 'impact') { impactSearchInput.value = ''; impactSearch.value = ''
    if (impactModal.value?.impact?.tier === 'summary') loadImpactPage(1) }
}
// 列表记住筛选条件：切页/刷新回来不丢
const FILTER_KEY = 'tp_filters'
try {
  const saved = JSON.parse(localStorage.getItem(FILTER_KEY) || '{}')
  featureFilter.value = saved.featureFilter || ''
  uiFeatureFilter.value = saved.uiFeatureFilter || ''
  uiStoryFilter.value = saved.uiStoryFilter || ''
  sheetFilter.value = saved.sheetFilter || ''
  keywordCategory.value = saved.keywordCategory || ''
  if (saved.envName) envName.value = saved.envName
  if (saved.pageSize) pageSize.value = saved.pageSize
} catch { /* 本地记录损坏则用默认 */ }
watch(page, () => { searchClear('api'); searchClear('ui'); searchClear('kw') })
watch([featureFilter, uiFeatureFilter, uiStoryFilter,
       sheetFilter, keywordCategory, envName, pageSize], () => {
  localStorage.setItem(FILTER_KEY, JSON.stringify({
    featureFilter: featureFilter.value, uiFeatureFilter: uiFeatureFilter.value,
    uiStoryFilter: uiStoryFilter.value, sheetFilter: sheetFilter.value,
    keywordCategory: keywordCategory.value,
    envName: envName.value, pageSize: pageSize.value }))
})
function clearFilters(kind: string) {
  if (kind === 'api') { searchClear('api'); featureFilter.value = '' }
  if (kind === 'ui') { searchClear('ui'); uiFeatureFilter.value = ''
    uiStoryFilter.value = ''; sheetFilter.value = '' }
  if (kind === 'kw') { searchClear('kw'); keywordCategory.value = '' }
}
// 分页：接口/UI/关键字/执行记录/操作日志共用每页条数
const apiPage = ref(1); const uiPage = ref(1); const kwPage = ref(1)
const runPage = ref(1); const logPage = ref(1)
function paged(list: AnyObj[], pageNo: number) {
  const totalPages = Math.max(1, Math.ceil(list.length / pageSize.value))
  const cur = Math.min(pageNo, totalPages)
  return { rows: list.slice((cur - 1) * pageSize.value, cur * pageSize.value),
           total: list.length, totalPages, cur }
}
const pagedApi = computed(() => paged(filteredApi.value, apiPage.value))
const pagedUi = computed(() => paged(filteredUi.value, uiPage.value))
const pagedKeywords = computed(() => paged(filteredKeywords.value, kwPage.value))
const reportKind = ref('all')  // 报告列表：全部/接口/UI 分开看
const filteredRuns = computed(() => reportKind.value === 'all' ? runs.value
  : runs.value.filter((r: AnyObj) => r.kind === reportKind.value))
const pagedRuns = computed(() => paged(filteredRuns.value, runPage.value))
const pagedLogs = computed(() => paged(opLogs.value, logPage.value))
watch([query, featureFilter], () => { apiPage.value = 1 })
watch([uiQuery, uiFeatureFilter, uiStoryFilter, sheetFilter], () => { uiPage.value = 1 })
watch([keywordQuery, keywordCategory], () => { kwPage.value = 1 })
watch(pageSize, () => { apiPage.value = uiPage.value = kwPage.value = 1
  runPage.value = logPage.value = 1 })
// 编辑表单打开时自动聚焦首字段
watch([editingApi, editingUi, suiteEdit, variableEdit, mockEdit, envEdit, dsEdit,
       keywordEdit, caseTemplateEdit], async () => {
  await nextTick()
  const forms = document.querySelectorAll('.card .form input, .c2form input')
  const el = Array.from(forms).find((x: any) => x.offsetParent !== null &&
    !['checkbox', 'radio', 'file', 'hidden'].includes(x.type) && !x.readOnly && !x.disabled) as HTMLInputElement
  el?.focus(); el?.select?.()
})
// 键盘：/ 聚焦搜索；Ctrl+S 保存当前编辑；Esc 关弹窗；表单回车提交（多行文本除外）
function saveCurrentEdit() {
  if (!canWrite.value && !isGlobalAdmin.value) return
  if (editingApi.value) return guard(saveApi)
  if (editingUi.value) return guard(saveUi)
  if (keywordEdit.value) return saveKeyword()
  if (caseTemplateEdit.value) return saveCaseTemplate()
  if (suiteEdit.value) return saveSuite()
  if (variableEdit.value) return saveVariable()
  if (mockEdit.value) return saveMockRule()
  if (dsEdit.value) return saveDs()
  if (envEdit.value) return saveEnvEdit()
}
function onGlobalKeydown(e: KeyboardEvent) {
  const target = e.target as HTMLElement
  const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    e.preventDefault(); saveCurrentEdit(); return
  }
  if (e.key === 'Escape') {
    if (impactModal.value) { impactModal.value = null; return }
    if (varPickerTarget.value) { varPickerTarget.value = null; return }
    if (showImport.value) { showImport.value = false; return }
    return
  }
  if (e.key === '/' && !typing) {
    const el = Array.from(document.querySelectorAll('.search'))
      .find((x: any) => x.offsetParent !== null) as HTMLInputElement
    if (el) { e.preventDefault(); el.focus(); el.select() }
    return
  }
  if (e.key === 'Enter' && target.tagName === 'INPUT') {
    const input = target as HTMLInputElement
    if (['checkbox', 'radio', 'file'].includes(input.type)) return
    if (input.classList.contains('search')) return  // 搜索框回车由各自处理
    const card = input.closest('.card, .c2form, .modal')
    const btn = card && Array.from(card.querySelectorAll('button.btn'))
      .find((b: any) => /^(保存|创建)/.test(b.textContent.trim()) && !b.disabled)
    if (btn) { e.preventDefault(); (btn as HTMLButtonElement).click() }
  }
}

function isLockedControl(el: HTMLElement) {
  if (!['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) return false
  const input = el as HTMLInputElement
  if (input.readOnly || input.disabled) return true
  if (canWrite.value) return false
  if (input.classList.contains('search') || input.classList.contains('envsel')) return false
  if (['checkbox', 'radio', 'file'].includes(input.type)) return false
  return !!el.closest('.field, .kvrow, .c2form, .extractrow, .combo')
}
function onLockedMousedown(e: MouseEvent) {
  if (isLockedControl(e.target as HTMLElement)) e.preventDefault()
}
function onLockedFocusin(e: FocusEvent) {
  const el = e.target as HTMLElement
  if (isLockedControl(el)) el.blur()
}
onMounted(() => {
  window.addEventListener('mousedown', onLockedMousedown, true)
  window.addEventListener('focusin', onLockedFocusin, true)
})
onUnmounted(() => {
  window.removeEventListener('mousedown', onLockedMousedown, true)
  window.removeEventListener('focusin', onLockedFocusin, true)
})
onMounted(() => window.addEventListener('keydown', onGlobalKeydown))
onUnmounted(() => window.removeEventListener('keydown', onGlobalKeydown))

</script>

<template>
<div v-if="!token" class="loginwrap" :class="{ dark }">
  <div class="card logincard">
    <div class="logo" style="padding:0 0 6px"><i>✓</i><b>TestPlatform</b></div>
    <h1 style="font-size:20px;margin:8px 0">{{ hasUsers ? '登录' : '创建管理员账号' }}</h1>
    <p class="mut" v-if="!hasUsers">系统还没有用户，创建的第一个账号为管理员（全部权限+用户管理）。</p>
    <div class="form" style="grid-template-columns:1fr;margin-top:14px">
      <div class="field"><label>用户名</label><input v-model="loginForm.username" autofocus @keyup.enter="doLogin"></div>
      <div class="field"><label>密码</label><input type="password" v-model="loginForm.password" @keyup.enter="doLogin"></div>
    </div>
    <p class="mut" v-if="loginError" style="color:var(--bad);margin-top:10px">{{ loginError }}</p>
    <button class="btn" style="width:100%;margin-top:16px" :disabled="loginBusy" @click="doLogin">
      {{ loginBusy ? '提交中…' : hasUsers ? '登录' : '创建并登录' }}</button>
  </div>
</div>
<div v-else class="app" :class="{ dark, writebusy: pendingWrites > 0, readonlymode: !canWrite }">
  <!-- 选填建议列表：输入框点选已有/常用值，手写保留 -->
  <datalist id="api-path-suggest">
    <option v-for="p in [...new Set(apiCases.map((c: AnyObj) => c.fields.path).filter(Boolean))]" :key="p" :value="p" />
  </datalist>
  <datalist id="step-name-suggest">
    <option v-for="n in ['登录系统', '点击新增按钮', '输入名称', '点击确定按钮', '断言成功提示', '截图', '等待页面加载']" :key="n" :value="n" />
  </datalist>
  <datalist v-for="(list, grp) in KV_KEY_SUGGESTIONS" :key="grp" :id="'kv-key-' + grp">
    <option v-for="k in list" :key="k" :value="k" />
  </datalist>
  <nav class="nav">
    <div class="logo"><i>✓</i><b>TestPlatform</b></div>
    <select class="envsel" style="width:100%;margin-bottom:8px" :value="currentProjectId"
      @change="switchProject(Number(($event.target as HTMLSelectElement).value))">
      <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}</option>
    </select>
    <div class="mut" style="padding:0 8px 8px">项目角色：{{ ({admin:'管理员',editor:'编辑者',readonly:'仅查看'} as AnyObj)[myRole] || '—' }}</div>
    <template v-for="g in navGroups" :key="g.group">
      <div class="navgroup">
        <span class="navicon" :class="{ on: g.items.some(n => n.key === page) }">
          <svg viewBox="0 0 24 24"><path :d="g.icon" /></svg>
        </span>
        <span>{{ g.group }}</span>
      </div>
      <button v-for="n in g.items" :key="n.key" class="navitem" :class="{ on: page === n.key }" @click="page = n.key">
        <span>{{ n.label }}</span>
      </button>
    </template>
    <button @click="dark = !dark"><span>{{ dark ? '浅色模式' : '深色模式' }}</span></button>
    <div class="foot">{{ currentUser?.username }} · {{ ({admin:'管理员',editor:'编辑者',readonly:'仅查看'} as AnyObj)[currentUser?.role] || '' }}<br>
      <button class="chip" @click="logout()">退出登录</button><br>
      Django + Vue3<br>Excel 无损导入导出</div>
  </nav>

  <div class="main">
    <div class="toasts"><div v-for="t in toasts" :key="t.id" class="toast" :class="t.kind"
      @click="toasts = toasts.filter(x => x.id !== t.id)">{{ t.text }}</div></div>
    <div v-if="confirmState" class="mask" style="z-index:80" @click.self="settleConfirm(false)">
      <div class="modal confirmmodal">
        <p style="white-space:pre-wrap;margin:0 0 18px;line-height:1.7">{{ confirmState.text }}</p>
        <div style="display:flex;gap:10px;justify-content:flex-end">
          <button class="btn ghost" @click="settleConfirm(false)">取消</button>
          <button class="btn" @click="settleConfirm(true)">确定</button>
        </div>
      </div>
    </div>
    <div v-if="pendingWrites" class="busybar"></div>
    <p v-if="myRole === 'readonly'" class="mut" style="margin-bottom:10px;color:var(--warn)">
      当前项目你只能查看与导出，新建、修改、执行需要编辑权限。</p>

    <section v-if="page === 'dash'">
      <div class="top"><h1>工作台</h1><span class="sp"></span>
        <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
        <button class="btn ghost" @click="showImport = true">导入用例</button>
        <button class="btn" @click="runApi()">▶ 接口全部执行</button>
        <div class="sub">接口 {{ dash.api_cases ?? 0 }} 条 · UI {{ dash.ui_cases ?? 0 }} 条（{{ dash.ui_steps ?? 0 }} 步）</div>
      </div>
      <div class="grid">
        <div class="card stat blue clickcard" role="button" tabindex="0" title="进入接口用例"
          @click="goPage('api')" @keydown="cardKey($event, () => goPage('api'))"><div class="c2tile"><svg viewBox="0 0 24 24"><path d="m9 9-5 3 5 3M15 9l5 3-5 3"/></svg></div>
          <div><div class="n">{{ dash.api_cases ?? 0 }}</div><div class="t">接口用例</div></div></div>
        <div class="card stat purple clickcard" role="button" tabindex="0" title="进入 UI 用例"
          @click="goPage('ui')" @keydown="cardKey($event, () => goPage('ui'))"><div class="c2tile"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="14" rx="2"/><path d="M3 9h18M8 21h8"/></svg></div>
          <div><div class="n">{{ dash.ui_cases ?? 0 }}</div><div class="t">UI 用例 · {{ dash.ui_steps ?? 0 }} 步</div></div></div>
        <div class="card stat green clickcard" role="button" tabindex="0" title="进入测试报告"
          @click="goPage('run')" @keydown="cardKey($event, () => goPage('run'))"><div class="c2tile"><svg viewBox="0 0 24 24"><path d="m5 13 4 4L19 7"/></svg></div>
          <div><div class="n">{{ passRate }}</div><div class="t">最近一次通过率</div>
          <div class="mut" v-if="latest">{{ latest.passed }} 通过 · {{ latest.failed }} 失败 · {{ latest.skipped }} 跳过</div>
          <div class="mut" v-else>还没有测试报告</div></div></div>
        <div class="card stat orange clickcard" role="button" tabindex="0" title="进入测试报告"
          @click="goPage('run')" @keydown="cardKey($event, () => goPage('run'))"><div class="c2tile"><svg viewBox="0 0 24 24"><path d="M6 4l14 8-14 8z"/></svg></div>
          <div><div class="n">{{ runs.length }}</div><div class="t">测试报告</div></div></div>
        <div class="card stat teal clickcard" role="button" tabindex="0" title="进入环境与数据库"
          @click="goPage('env')" @keydown="cardKey($event, () => goPage('env'))"><div class="c2tile"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/></svg></div>
          <div><div class="n">{{ dash.environments ?? envs.length }}</div><div class="t">环境</div></div></div>
        <div class="card stat pink clickcard" role="button" tabindex="0" title="进入变量管理"
          @click="goPage('vars')" @keydown="cardKey($event, () => goPage('vars'))"><div class="c2tile"><svg viewBox="0 0 24 24"><path d="M8 3c-3 3-3 6 0 9-3 3-3 6 0 9M16 3c3 3 3 6 0 9 3 3 3 6 0 9"/></svg></div>
          <div><div class="n">{{ dash.variables ?? variables.length }}</div><div class="t">变量</div></div></div>
      </div>
      <div class="distcols">
        <div class="card api"><h3>接口用例模块分布</h3>
          <p class="mut" v-if="!dash.api_module_dist?.length">暂无接口用例</p>
          <div class="distrow clickcard" v-for="d in dash.api_module_dist" :key="d.feature"
            role="button" tabindex="0" :title="'查看接口模块：' + d.feature"
            @click="goApiModule(d.feature)" @keydown="cardKey($event, () => goApiModule(d.feature))">
            <span>{{ d.feature }}</span>
            <span class="distbar api"><i :style="{ width: distPct(dash.api_module_dist, d.count) + '%' }"></i></span>
            <span class="mut">{{ d.count }} 条</span></div>
        </div>
        <div class="card ui"><h3>UI 用例模块分布</h3>
          <p class="mut" v-if="!dash.ui_module_dist?.length">暂无 UI 用例</p>
          <div class="distrow clickcard" v-for="d in dash.ui_module_dist" :key="d.feature"
            role="button" tabindex="0" :title="'查看 UI 模块：' + d.feature"
            @click="goUiModule(d.feature)" @keydown="cardKey($event, () => goUiModule(d.feature))">
            <span>{{ d.feature }}</span>
            <span class="distbar ui"><i :style="{ width: distPct(dash.ui_module_dist, d.count) + '%' }"></i></span>
            <span class="mut">{{ d.count }} 条 · {{ d.steps }} 步</span></div>
        </div>
      </div>
      <div class="card"><h3>断言概览（接口 / UI 分开）</h3>
        <div class="assertsplit">
          <div class="clickcard" role="button" tabindex="0" title="查看接口用例，在用例里配断言"
            @click="goAssertionTemplates('api')" @keydown="cardKey($event, () => goAssertionTemplates('api'))"><span class="tag api">接口断言</span>
            <div class="num" style="margin-top:8px">{{ dash.assertion_stats?.api.cases_with_assert ?? 0 }} 条用例带断言</div>
            <p class="mut">SQL 断言 {{ dash.assertion_stats?.api.sql_cases ?? 0 }} 条 · 接口多重组合 {{ dash.assertion_stats?.api.templates ?? 0 }} 个</p></div>
          <div class="clickcard" role="button" tabindex="0" title="查看 UI 用例，在用例里配断言"
            @click="goAssertionTemplates('ui')" @keydown="cardKey($event, () => goAssertionTemplates('ui'))"><span class="tag ui">UI 断言</span>
            <div class="num" style="margin-top:8px">{{ dash.assertion_stats?.ui.cases_with_assert ?? 0 }} 条用例带断言</div>
            <p class="mut">断言步 {{ dash.assertion_stats?.ui.assert_steps ?? 0 }} 步 · UI 多重组合 {{ dash.assertion_stats?.ui.templates ?? 0 }} 个</p></div>
        </div>
      </div>
      <div class="card"><h3>执行趋势（最近 {{ trendPoints.trend.length }} 次）</h3>
        <p class="mut" v-if="!trendPoints.trend.length">暂无已完成执行，执行后展示通过率与耗时趋势。</p>
        <template v-else>
        <svg viewBox="0 0 640 180" style="width:100%;height:auto" role="img" aria-label="执行趋势图">
          <line x1="40" y1="20" x2="40" y2="150" stroke="var(--line)" />
          <line x1="40" y1="150" x2="610" y2="150" stroke="var(--line)" />
          <text x="4" y="24" font-size="11" fill="var(--mut)">100%</text>
          <text x="14" y="152" font-size="11" fill="var(--mut)">0</text>
          <polyline :points="trendPoints.rate" fill="none" stroke="var(--ok)" stroke-width="2" />
          <polyline :points="trendPoints.duration" fill="none" stroke="var(--acc)"
            stroke-width="2" stroke-dasharray="5 4" />
          <circle v-for="(t, i) in trendPoints.trend" :key="t.run_id"
            :cx="trendPoints.x(i)" :cy="150 - (t.pass_rate || 0) * 1.3" r="3.5" fill="var(--ok)">
            <title>#{{ t.run_id }} 通过率 {{ t.pass_rate }}% · 耗时 {{ t.duration_ms }} ms</title>
          </circle>
        </svg>
        <p class="mut"><span style="color:var(--ok)">— 通过率</span> ·
          <span style="color:var(--acc)">- - 总耗时（按最大值 {{ trendPoints.maxMs }} ms 缩放）</span> ·
          点位悬停看单次数据</p>
        </template>
      </div>
      <div class="card"><h3>慢接口 Top 10</h3>
        <p class="mut" v-if="!dash.slow_cases?.length">暂无耗时数据，执行接口用例后按单次请求耗时排行。</p>
        <table v-else><tr><th>用例</th><th>耗时</th><th>结果</th><th>执行</th></tr>
          <tr v-for="(x, i) in dash.slow_cases" :key="i">
            <td>{{ x.title }}<span class="mut mono"> · {{ x.case_uid }}</span></td>
            <td class="mono">{{ x.duration_ms }} ms</td>
            <td><span class="tag" :class="x.status === 'passed' ? 'ok' : x.status === 'skipped' ? 'warn' : 'bad'">{{ x.status }}</span></td>
            <td class="mut">#{{ x.run_id }}</td></tr></table>
      </div>
      <div class="card"><h3>最近执行</h3>
        <p class="mut" v-if="!runs.length">暂无测试报告，导入用例后点「接口全部执行」。</p>
        <table v-else><tr v-for="r in runs.slice(0, 7)" :key="r.id" class="clickable" @click="openRun(r)">
          <td><span class="tag" :class="r.kind === 'ui' ? 'ui' : 'api'">{{ r.kind === 'ui' ? 'UI' : '接口' }}</span> 执行 #{{ r.id }}<span class="mut"> · {{ r.env_name }}</span></td>
          <td><span class="tag" :class="r.failed ? 'bad' : 'ok'">{{ r.passed }}/{{ r.total }}</span></td>
          <td class="mono">{{ r.pass_rate === null || r.pass_rate === undefined ? '—' : r.pass_rate + '%' }}</td>
          <td class="mut">{{ r.status === 'finished' ? '已完成' : '执行中' }}</td></tr></table>
      </div>
    </section>

    <section v-if="page === 'api'">
      <div class="top"><h1>接口用例</h1><span class="sp"></span>
        <button class="btn ghost" @click="showImport = true">导入用例</button>
        <button class="btn ghost" @click="filteredApi.length ? download(`/api/export/api?project_id=${currentProjectId}`, 'api_cases.xlsx') : (message = '当前筛选 0 条，先清空搜索再导出')">导出用例</button>
        <button class="btn ghost" @click="download('/api/template/api', 'api_template.xlsx')">下载用例模板</button>
        <button class="btn" @click="newApi">＋ 新建用例</button>
        <div class="sub">字段与 kdt-excel-pytest 的 Excel 22 列一一对应，导入导出无损往返</div></div>
      <div class="toolbar">
        <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
        <label class="mut">并发数
          <input type="number" min="1" max="16" v-model.number="concurrency" style="width:58px;padding:6px 8px;border:1px solid var(--line);border-radius:999px;background:var(--panel)"></label>
        <button class="btn" :disabled="!selectedApi.length" @click="runApi(selectedApi)">▶ 执行选中（{{ selectedApi.length }}）</button>
        <button class="btn ghost" @click="runApi()">▶ 全部执行</button>
        <button class="chip" :disabled="!selectedApi.length || !canWrite" @click="batchCases('api','enable')">批量启用</button>
        <button class="chip" :disabled="!selectedApi.length || !canWrite" @click="batchCases('api','disable')">批量停用</button>
        <button class="chip" :disabled="!selectedApi.length || !canWrite" @click="batchCases('api','delete')">批量删除</button>
        <span class="mut">并发 1 为串行（默认）；并发 &gt;1 时变量不跨用例传递，含变量提取/引用的用例有顺序依赖，执行时会给出提示。</span></div>
      <div class="toolbar"><span class="mut">当前环境：{{ envName }}（右上角可切换）</span><span class="searchwrap"><input class="search" v-model="queryInput" placeholder="搜索标题 / 路径 / 模块（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('api')" @keyup.esc="searchClear('api')"><button v-if="queryInput" class="searchclear" title="清空" @click="searchClear('api')">×</button></span>
        <button class="chip" :class="{ on: !featureFilter }" @click="featureFilter = ''">全部</button>
        <button v-for="f in features" :key="f" class="chip" :class="{ on: featureFilter === f }" @click="featureFilter = f">{{ f }}</button></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: caseView.api === 'sheet' }" @click="setCaseView('api', 'sheet')">表格视图</button>
        <button class="chip" :class="{ on: caseView.api === 'list' }" @click="setCaseView('api', 'list')">列表视图</button>
        <template v-if="caseView.api === 'sheet'">
          <button class="btn" :disabled="!canWrite" @click="sheetNewDraft('api')">＋ 新增一条用例</button>
          <button class="btn" :disabled="!canWrite || !sheetDirtyCount('api')" @click="saveSheet('api')">保存（{{ sheetDirtyCount('api') }} 处修改）</button>
          <button class="chip" v-if="sheetUndo?.kind === 'api'" @click="undoSheet">撤销上次保存</button>
          <details class="colpick"><summary class="chip">显示列</summary>
            <div class="colpickbox">
              <label v-for="col in SHEET_COLS.api" :key="col[0]">
                <input type="checkbox" :checked="sheetCols.api.includes(col[0])"
                  @change="toggleSheetCol('api', col[0], ($event.target as HTMLInputElement).checked)">
                {{ col[1] }} <span class="mono mut">{{ col[0] }}</span></label>
            </div></details>
          <span class="mut">悬浮单元格看提示，点右上角红角标固定；点格直接改，复杂字段在提示里填。</span>
        </template>
      </div>
      <div v-if="caseView.api === 'sheet'" class="sheetwrap"
        @paste="sheetPaste('api', $event)">
        <div class="card sheetcard" @scroll="sheetLeave"><table class="sheetgrid">
          <tr><th class="rn"></th><th v-for="col in visibleCols('api')" :key="col[0]">{{ col[1] }}</th></tr>
          <tr><td class="rn"></td><td v-for="col in visibleCols('api')" :key="col[0]" class="mono mut">{{ col[0] }}</td></tr>
          <tr v-for="(c, ri) in filteredApi" :key="c.id">
            <td class="rn">{{ ri + 3 }}</td>
            <td v-for="col in visibleCols('api')" :key="col[0]"
              :class="{ dirty: sheetKey('api', c.id, col[0]) in sheetEdits,
                        bad: sheetErrors[sheetKey('api', c.id, col[0])],
                        sel: sheetCell?.kind === 'api' && sheetCell.caseId === c.id && sheetCell.field === col[0],
                        complex: !col[2] }"
              :title="sheetErrors[sheetKey('api', c.id, col[0])] || ''"
              @mouseenter="sheetHover('api', c, col, undefined, undefined, $event)"
              @mouseleave="sheetLeave"
              @click="sheetSelect('api', c, col, undefined, undefined, $event)"
              @dblclick="sheetDblClick('api', c, col, undefined, undefined, $event)">
              <button class="cornermark" :class="{ pinned: sheetHintPinned && sheetHintCell?.kind === 'api' && sheetHintCell.caseId === c.id && sheetHintCell.field === col[0] }"
                title="填写提示（点击固定/收起）" aria-label="填写提示"
                @click.stop="sheetCornerToggle('api', c, col, undefined, undefined, $event)"></button>
              <template v-if="sheetEditing === sheetKey('api', c.id, col[0])">
                <select v-if="['method','is_true','is_mock'].includes(col[0])" v-model="sheetEditValue"
                  @blur="sheetCommit('api', c, col)" @keyup.enter="sheetCommit('api', c, col)">
                  <option v-for="o in (col[0] === 'method' ? ['get','post','put','delete','patch'] : [true, false])"
                    :key="String(o)" :value="o">{{ col[0] === 'method' ? o : (o ? '是' : '否') }}</option></select>
                <input v-else v-model="sheetEditValue" autofocus
                  @blur="sheetCommit('api', c, col)" @keyup.enter="sheetCommit('api', c, col)"
                  @keyup.esc="sheetEditing = ''">
              </template>
              <span v-else>{{ sheetDisplay('api', c, col[0]) }}</span>
            </td>
          </tr>
          <tr v-if="sheetDraft.api" class="draftrow">
            <td class="rn">新</td>
            <td v-for="col in visibleCols('api')" :key="col[0]">
              <span v-if="col[0] === 'id'" class="mono">{{ sheetDraft.api.preview || '选模块后生成' }}</span>
              <select v-else-if="['method','is_true','is_mock'].includes(col[0])" v-model="sheetDraft.api.fields[col[0]]">
                <option v-for="o in (col[0] === 'method' ? ['get','post','put','delete','patch'] : [true, false])"
                  :key="String(o)" :value="o">{{ col[0] === 'method' ? o : (o ? '是' : '否') }}</option></select>
              <input v-else-if="col[2]" v-model="sheetDraft.api.fields[col[0]]"
                :list="col[0] === 'feature' ? 'api-feature-list' : undefined"
                :placeholder="col[0] === 'feature' ? '选/填模块' : col[1]"
                @input="col[0] === 'feature' && onDraftFeature('api')" @change="col[0] === 'feature' && refreshDraftPreview('api')">
              <span v-else class="mut">保存后补</span>
            </td>
          </tr>
          <tr v-if="sheetDraft.api"><td class="rn"></td>
            <td :colspan="visibleCols('api').length">
              <button class="btn" @click="saveSheetDraft('api')">保存</button>
              <button class="chip" @click="sheetDraft.api = null">取消</button>
              <span class="mut">编号 {{ sheetDraft.api.preview || '选模块后生成' }}，保存后一致</span></td></tr>
        </table>
        <datalist id="api-feature-list"><option v-for="f in features" :key="f" :value="f"></option></datalist>
        <div class="empty" v-if="!filteredApi.length && !sheetDraft.api">没有符合条件的接口用例</div></div>
        <aside v-if="sheetHintOpen && sheetHintCell?.kind === 'api'" class="hintcard"
          :style="{ top: sheetHintPos.top + 'px', left: sheetHintPos.left + 'px' }"
          @mouseenter="sheetHintEnter" @mouseleave="sheetHintLeave">
          <button class="xbtn" style="float:right" @click="sheetHintClose">×</button>
          <b>{{ sheetHintCell.header }}</b> <span class="mono mut">{{ sheetHintCell.field }}</span>
          <p class="mut">{{ sheetHintCell.caseUid }}{{ sheetHintCell.simple ? ' · 点格直接改' : ' · 在下面填，改黄后保存' }}</p>
          <p>{{ guideEntry('api', sheetHintCell.field)?.description || '按原框架格式填写。' }}</p>
          <p class="mut">举例：<span class="mono">{{ guideEntry('api', sheetHintCell.field)?.example || '—' }}</span></p>
          <div v-if="!sheetHintCell.simple && sheetHintCell.field !== 'id'">
            <textarea class="mono" rows="4" v-model="sheetHintCell.value" style="width:100%"
              :placeholder="'按举例格式填'"></textarea>
            <button class="btn" :disabled="!canWrite" @click="sheetCommitComplex">填好了</button>
          </div>
          <div v-if="sheetHintCell.simple && sheetHintPicks(sheetHintCell.field).length">
            <span class="mut">点选填入：</span>
            <button class="chip" v-for="v in sheetHintPicks(sheetHintCell.field)" :key="v"
              @click="sheetPickValue(v)">{{ v }}</button>
          </div>
        </aside>
      </div>
      <div v-if="caseView.api === 'list'" class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th></th><th>ID</th><th>标题</th><th>模块</th><th>场景</th><th>请求</th><th>断言</th><th>启用</th><th></th></tr>
        <tr v-for="c in pagedApi.rows" :key="c.id" class="clickable dragrow"
          :data-drag-id="c.id"
          :class="{ dragging: dragState?.kind === 'api' && dragState.id === c.id,
                    'drag-over': dragState?.kind === 'api' && dragState.overId === c.id && dragState.id !== c.id }"
          @pointerdown="rowPointerDown('api', c, $event)"
          @click="rowClick(() => editApi(c))">
          <td><input type="checkbox" :checked="selectedApi.includes(c.id)" @click.stop
            @change="toggleSelect('api', c.id, ($event.target as HTMLInputElement).checked)"></td>
          <td class="mono">{{ c.fields.id }}</td><td>{{ c.fields.title }}</td>
          <td class="mut">{{ c.fields.feature }}</td><td class="mut">{{ c.fields.story }}</td>
          <td><span class="tag" :class="String(c.fields.method).toLowerCase()">{{ String(c.fields.method || '').toUpperCase() }}</span>
              <span class="mono"> {{ c.fields.path }}</span></td>
          <td><span class="tag" :class="assertSummary(c).kind === '无断言' ? 'warn' : 'ok'">{{ assertSummary(c).kind }}</span>
              <span v-if="assertSummary(c).sql" class="tag warn" title="含 SQL 断言，执行时连接环境数据库校验">SQL 断言</span></td>
          <td><span class="tag" :class="c.fields.is_true ? 'ok' : 'warn'">{{ c.fields.is_true ? '启用' : '停用' }}</span></td>
          <td style="white-space:nowrap"><button class="chip" @click.stop="runApi([c.id])">执行</button>
            <button class="chip" :disabled="!canWrite" @click.stop="copyCase('api', c.id)">复制</button>
            <button class="chip" :disabled="!canWrite" @click.stop="saveAsTemplate('api', c)">存模板</button>
            <button class="chip" :disabled="!canWrite" @click.stop="deleteCase('api', c)">删除</button></td></tr>
      </table>
      <div class="empty" v-if="!filteredApi.length">没有符合条件的接口用例
        <button class="chip" @click="clearFilters('api')">清除筛选</button>
        <button class="chip" :disabled="!canWrite" @click="newApi">＋ 新建用例</button></div>
      <div class="pager" v-if="pagedApi.total">
        <span class="mut">共 {{ pagedApi.total }} 条 · 第 {{ pagedApi.cur }} / {{ pagedApi.totalPages }} 页</span>
        <button class="chip" :disabled="pagedApi.cur <= 1" @click="apiPage = pagedApi.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedApi.cur >= pagedApi.totalPages" @click="apiPage = pagedApi.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
      <div class="card" v-if="editingApi">
        <div class="sect">{{ editingApi.id ? '编辑接口用例' : '新建接口用例' }} · 选模块生成编号，一页填完保存
          <button class="chip" style="float:right" @click="advancedMode = !advancedMode">
            {{ advancedMode ? '傻瓜模式' : '高级模式' }}</button></div>
        <div class="toolbar" v-if="!advancedMode && !editingApi.id">
          <span class="mut">套用模板：</span>
          <button class="chip" v-for="t in caseTemplates.filter(x => x.kind === 'api')" :key="t.id"
            :class="{ on: appliedTemplateId === t.id }" @click="applyCaseTemplate(t)">{{ t.name }}</button>
          <span class="mut" v-if="!caseTemplates.filter(x => x.kind === 'api').length">暂无模板，去「数据-用例模板」建</span>
        </div>
        <div>
          <div class="form">
            <div class="field"><label>模块</label>
              <ComboBox v-model="editingApi.fields.feature" :options="allFeatures" noun="模块"
                :disabled="!canWrite" placeholder="搜索模块"
                @input="onFeatureInput" /></div>
            <div class="field"><label>场景</label>
              <ComboBox v-model="editingApi.fields.story" :options="allStories" noun="场景"
                :disabled="!canWrite" placeholder="搜索场景" /></div>
            <div class="field"><label>用例名称</label><input v-model="editingApi.fields.title">
              <div class="help">一句话说清测什么</div></div>
            <div class="field"><label>用例编号</label>
              <input class="mono" :value="editingApi.id ? editingApi.fields.id : (apiIdPreview || '选模块后显示')"
                readonly tabindex="-1" aria-readonly="true">
              <div class="help">选模块后显示编号，如 login_0009；删掉的编号不会再用</div></div>
            <div class="field" v-if="!editingApi.id"><label>模块英文名（编号前缀，可改）</label>
              <input class="mono" v-model="moduleEn" placeholder="如 login / order">
              <div class="help">编号前缀，如填 order 生成 order_0001</div></div>
            <div class="field"><label>执行顺序</label>
              <input type="number" v-model.number="editingApi.fields.order"></div>
            <div class="field"><label>是否启用</label>
              <select v-model="editingApi.fields.is_true"><option :value="true">启用</option>
                <option :value="false">停用</option></select></div>
          </div>
        </div>
        <div>
          <div class="form">
            <div class="field"><label>请求方式</label>
              <select v-model="editingApi.fields.method"><option>get</option><option>post</option>
                <option>put</option><option>delete</option><option>patch</option></select></div>
            <div class="field"><label>接口地址
              <button class="varbtn" type="button"
                @click="openVarPicker(n => editingApi!.fields.path += '{{' + n + '}}')">插入变量</button></label>
              <input class="mono" v-model="editingApi.fields.path" list="api-path-suggest" placeholder="点选已有地址或手写，如 /auth/login">
              <div class="help">相对地址即可，前面自动拼环境地址</div></div>
            <div class="field"><label>失败重试次数</label>
              <input type="number" v-model.number="editingApi.fields.reruns">
              <PickChips :options="[{label:'不重试',value:0},{label:'重试 1 次',value:1},{label:'重试 3 次',value:3}]"
                @pick="(v: any) => editingApi!.fields.reruns = v" />
              <div class="help">失败后重试次数，0 不重试</div></div>
            <div class="field"><label>走模拟服务（Mock）</label>
              <select v-model="editingApi.fields.is_mock"><option :value="true">是（走环境里配的模拟地址）</option>
                <option :value="false">否</option></select></div>
          </div>
          <template v-if="!advancedMode">
            <div v-for="grp in [['headers','请求头','如 Authorization'],['params','网址参数','如 page'],['data','表单参数','如 username']]"
              :key="grp[0]">
              <div class="sect" style="margin-top:16px">{{ grp[1] }}</div>
              <div class="kvrow" v-for="(row, i) in easy[grp[0]]" :key="i">
                <div><label>参数名</label><input class="mono" v-model="row.key" :placeholder="grp[2]" :list="'kv-key-' + grp[0]"></div>
                <div><label>参数值
                  <button class="varbtn" type="button"
                    @click="openVarPicker(n => row.value = (row.value || '') + '{{' + n + '}}')">插入变量</button></label>
                  <input class="mono" v-model="row.value">
                  <PickChips :options="KV_VALUE_PICKS[grp[0]]" @pick="(v: any) => row.value = v" /></div>
                <button class="xbtn" @click="easy[grp[0]].splice(i, 1)">×</button>
              </div>
              <button class="addrow" @click="easy[grp[0]].push({ key: '', value: '' })">＋ 加一行</button>
            </div>
            <div class="field full" style="margin-top:12px"><label>JSON 请求体（可选）</label>
              <textarea class="mono" rows="3" v-model="editingApi.fields.json"
                placeholder='{"name": "测试仓库"}'></textarea>
              <PickChips :options="JSON_BODY_PICKS"
                @pick="(v: any) => editingApi!.fields.json = v" />
              <div class="help">填 JSON 对象；与表单参数二选一常用</div></div>
            <div class="sect" style="margin-top:16px">文件上传（可选多行）</div>
            <div class="kvrow files" v-for="(row, i) in easy.files" :key="i">
              <div><label>字段名</label><input class="mono" v-model="row.field" placeholder="file">
                <PickChips :options="['file', 'image', 'attachment']" @pick="(v: any) => row.field = v" /></div>
              <div><label>文件名（可空）</label><input class="mono" v-model="row.filename"></div>
              <div><label>服务器本地路径</label><input class="mono" v-model="row.path">
                <PickChips :options="['/data/upload/demo.xlsx']" @pick="(v: any) => row.path = v" /></div>
              <button class="xbtn" @click="easy.files.splice(i, 1)">×</button>
            </div>
            <button class="addrow" @click="easy.files.push({ field: '', filename: '', path: '' })">＋ 加一个文件</button>
          </template>
          <div class="form" v-else style="margin-top:12px">
            <div class="field full"><label>请求头（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.headers"></textarea></div>
            <div class="field full"><label>网址参数（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.params"></textarea></div>
            <div class="field full"><label>表单参数（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.data"></textarea></div>
            <div class="field full"><label>JSON 请求体（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.json"></textarea></div>
            <div class="field full"><label>文件上传（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.files"></textarea></div>
          </div>
        </div>
        <div>
          <template v-if="!advancedMode">
            <div class="sect" style="margin-top:8px">检查结果对不对（选一种检查，填上应该是什么；可加多条）
              <span class="mut" style="font-weight:400">套用组合：</span>
              <button class="chip" v-for="t in assertionTemplates.filter(x => (x.kind || 'api') === 'api')" :key="t.id"
                :class="{ on: appliedAssertionId === t.id }"
                @click="applyAssertionTemplate(t)">{{ t.name }}</button>
              <span class="mut" v-if="!assertionTemplates.filter(x => (x.kind || 'api') === 'api').length">组合库暂无接口组合</span></div>
            <p class="mut">套用现成的检查会加到下面，不覆盖已有的；加完改成这条用例的值就行。</p>
            <div class="kvrow assert" v-for="(row, i) in easy.assertions" :key="i">
              <div><label>检查什么</label>
                <select v-model="row.type" @change="onAssertMethodChange(row)">
                  <option v-for="t in methodOptions('api', row.type)" :key="t.value"
                    :value="t.value">{{ t.label }}</option></select></div>
              <div v-for="param in methodParams('api', row.type)" :key="param.key">
                <label>{{ param.label }}{{ param.required ? ' *' : '' }}</label>
                <input class="mono" v-model="row[param.key]" :placeholder="param.placeholder || ''">
                <PickChips :options="assertParamPicks('api', row.type, param)"
                  @pick="(v: any) => row[param.key] = v" /></div>
              <button class="chip" title="复制这一行再改参数"
                @click="easy.assertions.splice(i + 1, 0, JSON.parse(JSON.stringify(row)))">复制</button>
              <button class="xbtn" @click="easy.assertions.splice(i, 1)">×</button>
            </div>
            <button class="addrow" @click="easy.assertions.push({ type: 'code', operator: 'equals', value: '200' })">＋ 再加一条检查</button>
            <div class="sect" style="margin-top:16px">查数据库检查（可选，不选库就用默认库）</div>
            <div class="kvrow" v-for="(row, i) in easy.sql_assertions" :key="i">
              <div><label>数据源</label>
                <select v-model="row.datasource">
                  <option value="">默认库</option>
                  <option v-for="d in dsOptions()" :key="d.name" :value="d.name">{{ d.name }}{{ d.is_default ? '（默认）' : '' }}{{ d.shard_enabled ? ' · 分片' : '' }}</option></select>
                <div class="help">{{ shardPreview(dsByName(row.datasource), row.shard_key || '') }}</div></div>
              <div v-if="dsByName(row.datasource)?.shard_enabled"><label>分片键值（{{ dsByName(row.datasource)?.shard_field || '分片键' }}）</label>
                <input class="mono" v-model="row.shard_key" placeholder="如 1001 或 {{user_id}}"></div>
              <div><label>SQL 查询</label><input class="mono" v-model="row.sql"
                placeholder="select name from ...">
                <PickChips :options="assertParamPicks('api', 'sql_contains', { key: 'sql' })"
                  @pick="(v: any) => row.sql = v" /></div>
              <div><label>期望包含</label><input class="mono" v-model="row.expected">
                <PickChips :options="assertParamPicks('api', 'sql_contains', { key: 'expected' })"
                  @pick="(v: any) => row.expected = v" /></div>
              <button class="xbtn" @click="easy.sql_assertions.splice(i, 1)">×</button>
            </div>
            <button class="addrow" @click="easy.sql_assertions.push({ sql: '', expected: '', datasource: '', shard_key: '' })">＋ 再加一条查库检查</button>
            <div class="toolbar" style="margin-top:12px">
              <span class="mut">这组断言以后还要用？存进组合库（可选）：</span>
              <input v-model="comboSaveName" placeholder="组合名称，如 登录成功断言" style="max-width:220px">
              <button class="chip" :disabled="!canWrite" @click="saveAssertionsAsCombo('api')">存为组合</button>
            </div>
            <div class="sect" style="margin-top:16px">保存变量给后面用（可选，可加多条）</div>
            <p class="mut">比如登录后保存 token，后面的用例就能用它。</p>
            <div v-for="(row, i) in easy.extracts" :key="i" class="extractrow">
              <div class="kvrow">
                <div><label>从哪取</label>
                  <select v-model="row.type"><option v-for="t in EXTRACT_TYPES" :key="t.value"
                    :value="t.value">{{ t.label }}</option></select></div>
                <div><label>保存成什么名字</label><input class="mono" v-model="row.name" placeholder="如 token">
                  <PickChips :options="['token', 'id', 'sn', 'ck_id', 'code']"
                    @pick="(v: any) => row.name = v" /></div>
                <button class="xbtn" @click="easy.extracts.splice(i, 1)">×</button>
              </div>
              <div class="field"><label>{{ extractMeta(row.type).title }}</label>
                <input class="mono" v-model="row.expression" :placeholder="extractMeta(row.type).ph">
                <PickChips :options="extractPicks(row.type)" @pick="(v: any) => row.expression = v" /></div>
              <div class="kvrow" v-if="row.type === 'sql'" style="margin-top:8px">
                <div><label>数据源</label>
                <select v-model="row.datasource">
                  <option value="">默认库</option>
                  <option v-for="d in dsOptions()" :key="d.name" :value="d.name">{{ d.name }}{{ d.is_default ? '（默认）' : '' }}{{ d.shard_enabled ? ' · 分片' : '' }}</option></select>
                <div class="help">{{ shardPreview(dsByName(row.datasource), row.shard_key || '') }}</div></div>
              <div v-if="dsByName(row.datasource)?.shard_enabled"><label>分片键值（{{ dsByName(row.datasource)?.shard_field || '分片键' }}）</label>
                <input class="mono" v-model="row.shard_key" placeholder="如 1001 或 {{user_id}}"></div>
              <span></span>
              </div>
            </div>
            <button class="addrow" @click="easy.extracts.push({ type: 'jsonpath', name: '', expression: '' })">＋ 再保存一个</button>
          </template>
          <div class="form" v-else>
            <div class="field full"><label>断言（高级原始值）</label><textarea class="mono" rows="3" v-model="editingApi.fields.check"></textarea></div>
            <div class="field full"><label>期望值（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.expected"></textarea></div>
            <div class="field full"><label>SQL 断言（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.sql_check"></textarea></div>
            <div class="field full"><label>sql_期望值（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.sql_expected"></textarea></div>
            <div class="field"><label>提取变量（高级原始值）</label><input class="mono" v-model="editingApi.fields.jsonExData"></div>
            <div class="field"><label>SQL 提取（高级原始值）</label><input class="mono" v-model="editingApi.fields.sqlExData"></div>
            <div class="field"><label>正则提取（高级原始值）</label><input class="mono" v-model="editingApi.fields.reExData"></div>
          </div>
        </div>
        <div class="varrefs" v-if="editingVarRefs().length">
          <span class="mut">引用变量（绿色已有值，红色还没值：先执行提取它的用例，或去变量管理新建）：</span>
          <span v-for="name in editingVarRefs()" :key="name" class="varchip"
            :class="varPool[name] ? 'has' : 'missing'" :title="varChipTitle(name)">{{ varLabel(name) }}</span>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <button class="btn" :disabled="!canWrite" @click="saveApi">保存</button>
          <button class="btn ghost" @click="editingApi = null">取消</button>
          <span class="sp" style="flex:1"></span>
          <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
          <button class="btn ghost" :disabled="debugBusy || !canWrite" @click="debugApi">{{ debugBusy ? '试运行中…' : '▶ 试运行' }}</button></div>
        <p class="mut" style="margin-top:6px">保存时后台把多行填写组装回 Excel 原 22 列格式；试运行执行当前表单（不保存、只跑一次）。函数调用/OCR 说明见填写说明页。</p>
        <div v-if="debugResult" style="margin-top:12px">
          <div class="sect">试运行结果
            <span class="tag" :class="debugResult.status === 'passed' ? 'ok' : 'bad'">{{ debugResult.status }}</span>
            <span class="mut" v-if="debugResult.status_code">HTTP {{ debugResult.status_code }} · {{ debugResult.duration_ms }} ms</span></div>
          <p class="mut" v-for="(f, i) in debugResult.failures" :key="i" style="color:var(--bad)">断言失败：{{ f }}</p>
          <div v-if="debugResult.extracted && Object.keys(debugResult.extracted).length">
            <div class="sect" style="font-size:13.5px">提取变量</div>
            <div class="log">{{ JSON.stringify(debugResult.extracted, null, 2) }}</div></div>
          <div class="sect" style="font-size:13.5px">响应</div>
          <div class="log">{{ typeof debugResult.response === 'string' ? debugResult.response : JSON.stringify(debugResult.response, null, 2) }}</div>
          <div class="sect" style="font-size:13.5px">日志</div>
          <div class="log">{{ (debugResult.log || []).join('\n') }}</div>
        </div>
      </div>
    </section>

    <section v-if="page === 'ui'">
      <div class="top"><h1>UI 用例</h1><span class="sp"></span>
        <button class="btn ghost" @click="showImport = true">导入用例</button>
        <button class="btn ghost" @click="filteredUi.length ? download(`/api/export/ui?project_id=${currentProjectId}`, 'ui_cases.xlsx') : (message = '当前筛选 0 条，先清空搜索再导出')">导出用例</button>
        <button class="btn ghost" @click="download('/api/template/ui', 'ui_template.xlsx')">下载用例模板</button>
        <button class="btn" @click="newUi">＋ 新建用例</button>
        <div class="sub">步骤字段与 kdt-ui-auto-framework 的 Excel 12 列对应。勾选后选环境执行：Selenium headless Chrome 跑 33 个关键字，步骤级结果与失败截图在执行详情查看；服务端无 Chrome 时如实报错。</div></div>
      <div class="toolbar">
        <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
        <button class="btn" :disabled="!selectedUi.length" @click="runUi(selectedUi)">▶ 执行选中（{{ selectedUi.length }}）</button>
        <button class="btn ghost" @click="runUi()">▶ 全部执行</button>
        <button class="chip" :disabled="!selectedUi.length || !canWrite" @click="batchCases('ui','enable')">批量启用</button>
        <button class="chip" :disabled="!selectedUi.length || !canWrite" @click="batchCases('ui','disable')">批量停用</button>
        <button class="chip" :disabled="!selectedUi.length || !canWrite" @click="batchCases('ui','delete')">批量删除</button>
        <span class="mut">login 关键字打开所选环境的 base_url；open 相对路径也拼 base_url。</span></div>
      <div class="toolbar"><span class="mut">当前环境：{{ envName }}（右上角可切换）</span><span class="searchwrap"><input class="search" v-model="uiQueryInput" placeholder="搜索编号 / 名称，如 warehouse / 创建仓库（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('ui')" @keyup.esc="searchClear('ui')"><button v-if="uiQueryInput" class="searchclear" title="清空" @click="searchClear('ui')">×</button></span>
        <button class="chip" :class="{ on: !uiFeatureFilter }" @click="uiFeatureFilter = ''; uiStoryFilter = ''">全部模块</button>
        <button v-for="f in uiFeatures" :key="f" class="chip" :class="{ on: uiFeatureFilter === f }"
          @click="uiFeatureFilter = f; uiStoryFilter = ''">{{ f }}</button></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: !uiStoryFilter }" @click="uiStoryFilter = ''">全部场景</button>
        <button v-for="st in uiStories" :key="st" class="chip" :class="{ on: uiStoryFilter === st }"
          @click="uiStoryFilter = st">{{ st }}</button>
        <span class="mut">Sheet：</span>
        <button class="chip" :class="{ on: !sheetFilter }" @click="sheetFilter = ''">全部 Sheet</button>
        <button v-for="s in sheets" :key="s" class="chip" :class="{ on: sheetFilter === s }" @click="sheetFilter = s">{{ s }}</button></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: caseView.ui === 'sheet' }" @click="setCaseView('ui', 'sheet')">表格视图</button>
        <button class="chip" :class="{ on: caseView.ui === 'list' }" @click="setCaseView('ui', 'list')">列表视图</button>
        <template v-if="caseView.ui === 'sheet'">
          <button class="btn" :disabled="!canWrite" @click="sheetNewDraft('ui')">＋ 新增一条用例</button>
          <button class="btn" :disabled="!canWrite || !sheetDirtyCount('ui')" @click="saveSheet('ui')">保存（{{ sheetDirtyCount('ui') }} 处修改）</button>
          <button class="chip" v-if="sheetUndo?.kind === 'ui'" @click="undoSheet">撤销上次保存</button>
          <details class="colpick"><summary class="chip">显示列</summary>
            <div class="colpickbox">
              <label v-for="col in SHEET_COLS.ui" :key="col[0]">
                <input type="checkbox" :checked="sheetCols.ui.includes(col[0])"
                  @change="toggleSheetCol('ui', col[0], ($event.target as HTMLInputElement).checked)">
                {{ col[1] }} <span class="mono mut">{{ col[0] }}</span></label>
            </div></details>
          <span class="mut">按 Sheet 分组、一条用例多步；删步后步号自动重排，关键字只能下拉选。</span>
        </template>
      </div>
      <div v-if="caseView.ui === 'sheet'" class="toolbar">
        <button class="chip" :class="{ on: !sheetFilter }" @click="sheetFilter = ''">全部 Sheet</button>
        <button v-for="s in sheets" :key="s" class="chip" :class="{ on: sheetFilter === s }"
          @click="sheetFilter = s">{{ s }}</button>
      </div>
      <div v-if="caseView.ui === 'sheet'" class="sheetwrap"
        @paste="sheetPaste('ui', $event)">
        <div class="card sheetcard" @scroll="sheetLeave"><table class="sheetgrid">
          <tr><th class="rn"></th><th v-for="col in visibleCols('ui')" :key="col[0]">{{ col[1] }}</th><th></th></tr>
          <tr><td class="rn"></td><td v-for="col in visibleCols('ui')" :key="col[0]" class="mono mut">{{ col[0] }}</td><td></td></tr>
          <template v-for="c in filteredUi" :key="c.id">
            <tr class="casehead">
              <td class="rn"><button class="chip" @click="sheetCollapsed[c.id] = !sheetCollapsed[c.id]">
                {{ sheetCollapsed[c.id] ? '展开' : '折叠' }}</button></td>
              <td :colspan="visibleCols('ui').length + 1">
                <b>{{ c.case_uid }}</b> {{ c.fields.title }}
                <span class="mut">· {{ c.sheet }} · {{ uiSheetSteps(c).length }} 步</span></td>
            </tr>
            <tr v-if="!sheetCollapsed[c.id]" v-for="(step, si) in uiSheetSteps(c)" :key="step.id">
              <td class="rn">{{ si + 3 }}</td>
              <td v-for="col in visibleCols('ui')" :key="col[0]"
                :class="{ dirty: sheetKey('ui', c.id, col[0], step.id) in sheetEdits || sheetKey('ui', c.id, col[0]) in sheetEdits,
                          bad: sheetErrors[sheetKey('ui', c.id, col[0])],
                          sel: sheetCell?.kind === 'ui' && sheetCell.caseId === c.id && sheetCell.field === col[0] && sheetCell.stepId === step.id,
                          complex: !col[2] }"
                :title="sheetErrors[sheetKey('ui', c.id, col[0])] || ''"
                @mouseenter="sheetHover('ui', c, col, step, si, $event)"
                @mouseleave="sheetLeave"
                @click="sheetSelect('ui', c, col, step, si, $event)"
                @dblclick="sheetDblClick('ui', c, col, step, si, $event)">
                <button class="cornermark" :class="{ pinned: sheetHintPinned && sheetHintCell?.kind === 'ui' && sheetHintCell.caseId === c.id && sheetHintCell.field === col[0] && sheetHintCell.stepId === step.id }"
                  title="填写提示（点击固定/收起）" aria-label="填写提示"
                  @click.stop="sheetCornerToggle('ui', c, col, step, si, $event)"></button>
                <template v-if="sheetEditing === sheetKey('ui', c.id, col[0], step.id) || sheetEditing === sheetKey('ui', c.id, col[0])">
                  <select v-if="col[0] === 'keyword'" v-model="sheetEditValue"
                    @blur="sheetCommit('ui', c, col, step)" @keyup.enter="sheetCommit('ui', c, col, step)">
                    <option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option></select>
                  <select v-else-if="['by','is_true'].includes(col[0])" v-model="sheetEditValue"
                    @blur="sheetCommit('ui', c, col, step)" @keyup.enter="sheetCommit('ui', c, col, step)">
                    <option v-for="o in (col[0] === 'by' ? ['xpath','css selector','id','name','class name','tag name','link text','partial link text'] : [true, false])"
                      :key="String(o)" :value="o">{{ col[0] === 'by' ? o : (o ? '是' : '否') }}</option></select>
                  <input v-else v-model="sheetEditValue" autofocus
                    @blur="sheetCommit('ui', c, col, step)" @keyup.enter="sheetCommit('ui', c, col, step)"
                    @keyup.esc="sheetEditing = ''">
                </template>
                <span v-else>{{ sheetDisplay('ui', c, col[0], step, si) }}</span>
              </td>
              <td><button class="chip" :disabled="!canWrite" @click="sheetDeleteStep(c, step)">删步</button></td>
            </tr>
          </template>
          <template v-if="sheetDraft.ui">
            <tr class="casehead draftrow"><td class="rn">新</td>
              <td :colspan="visibleCols('ui').length + 1">
                <b>{{ sheetDraft.ui.preview || '选模块后生成编号' }}</b>
                <span class="mut">· 新 UI 用例，保存后一致</span></td></tr>
            <tr class="draftrow"><td class="rn">3</td>
              <td v-for="col in visibleCols('ui')" :key="col[0]">
                <span v-if="col[0] === 'id'" class="mono">{{ sheetDraft.ui.preview || '选模块后生成' }}</span>
                <span v-else-if="col[0] === 'step_num'">1</span>
                <select v-else-if="col[0] === 'keyword'" v-model="sheetDraft.ui.step.keyword">
                  <option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }}</option></select>
                <select v-else-if="col[0] === 'by'" v-model="sheetDraft.ui.step.by">
                  <option value="">不填</option>
                  <option v-for="o in ['xpath','css selector','id','name']" :key="o" :value="o">{{ o }}</option></select>
                <select v-else-if="col[0] === 'is_true'" v-model="sheetDraft.ui.fields.is_true">
                  <option :value="true">是</option><option :value="false">否</option></select>
                <input v-else-if="['feature','story','title'].includes(col[0])" v-model="sheetDraft.ui.fields[col[0]]"
                  :list="col[0] === 'feature' ? 'ui-feature-list' : undefined"
                  :placeholder="col[0] === 'feature' ? '选/填模块' : col[1]"
                  @input="col[0] === 'feature' && onDraftFeature('ui')" @change="col[0] === 'feature' && refreshDraftPreview('ui')">
                <input v-else v-model="sheetDraft.ui.step[col[0]]" :placeholder="col[1]">
              </td>
              <td><button class="chip" @click="sheetDraft.ui = null">取消</button></td></tr>
            <tr><td class="rn"></td><td :colspan="visibleCols('ui').length + 1">
              <button class="btn" @click="saveSheetDraft('ui')">保存</button>
              <span class="mut">编号 {{ sheetDraft.ui.preview || '选模块后生成' }}</span></td></tr>
          </template>
        </table>
        <datalist id="ui-feature-list"><option v-for="f in uiFeatures" :key="f" :value="f"></option></datalist>
        <div class="empty" v-if="!filteredUi.length && !sheetDraft.ui">没有符合条件的 UI 用例</div></div>
        <aside v-if="sheetHintOpen && sheetHintCell?.kind === 'ui'" class="hintcard"
          :style="{ top: sheetHintPos.top + 'px', left: sheetHintPos.left + 'px' }"
          @mouseenter="sheetHintEnter" @mouseleave="sheetHintLeave">
          <button class="xbtn" style="float:right" @click="sheetHintClose">×</button>
          <b>{{ sheetHintCell.header }}</b> <span class="mono mut">{{ sheetHintCell.field }}</span>
          <p class="mut">{{ sheetHintCell.caseUid }}{{ sheetHintCell.simple ? ' · 点格直接改' : ' · 编号不可改' }}</p>
          <p>{{ guideEntry('ui', sheetHintCell.field)?.description || '按原框架格式填写。' }}</p>
          <p class="mut">举例：<span class="mono">{{ guideEntry('ui', sheetHintCell.field)?.example || '—' }}</span></p>
          <div v-if="!sheetHintCell.simple && sheetHintCell.field !== 'id'">
            <textarea class="mono" rows="4" v-model="sheetHintCell.value" style="width:100%"
              :placeholder="'按举例格式填'"></textarea>
            <button class="btn" :disabled="!canWrite" @click="sheetCommitComplex">填好了</button>
          </div>
          <div v-if="sheetHintCell.simple && sheetHintPicks(sheetHintCell.field).length">
            <span class="mut">点选填入：</span>
            <button class="chip" v-for="v in sheetHintPicks(sheetHintCell.field)" :key="v"
              @click="sheetPickValue(v)">{{ v }}</button>
          </div>
        </aside>
      </div>
      <div v-if="caseView.ui === 'list'" class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th></th><th>ID</th><th>标题</th><th>模块</th><th>场景</th><th>步骤</th><th>启用</th><th></th></tr>
        <tr v-for="c in pagedUi.rows" :key="c.id" class="clickable dragrow"
          :data-drag-id="c.id"
          :class="{ dragging: dragState?.kind === 'ui' && dragState.id === c.id,
                    'drag-over': dragState?.kind === 'ui' && dragState.overId === c.id && dragState.id !== c.id }"
          @pointerdown="rowPointerDown('ui', c, $event)"
          @click="rowClick(() => editUi(c))">
          <td><input type="checkbox" :checked="selectedUi.includes(c.id)" @click.stop
            @change="toggleSelect('ui', c.id, ($event.target as HTMLInputElement).checked)"></td>
          <td class="mono">{{ c.fields.id }}</td><td>{{ c.fields.title }}</td>
          <td class="mut">{{ c.fields.feature }}</td><td class="mut">{{ c.fields.story }}</td>
          <td class="mut">{{ c.steps.length }} 步</td>
          <td><span class="tag" :class="c.fields.is_true ? 'ok' : 'warn'">{{ c.fields.is_true ? '启用' : '停用' }}</span></td>
          <td style="white-space:nowrap"><button class="chip" @click.stop="runUi([c.id])">执行</button>
            <button class="chip" :disabled="!canWrite" @click.stop="copyCase('ui', c.id)">复制</button>
            <button class="chip" :disabled="!canWrite" @click.stop="saveAsTemplate('ui', c)">存模板</button>
            <button class="chip" :disabled="!canWrite" @click.stop="deleteCase('ui', c)">删除</button></td></tr>
      </table>
      <div class="empty" v-if="!filteredUi.length">没有符合条件的 UI 用例
        <button class="chip" @click="clearFilters('ui')">清除筛选</button>
        <button class="chip" :disabled="!canWrite" @click="newUi">＋ 新建用例</button></div>
      <div class="pager" v-if="pagedUi.total">
        <span class="mut">共 {{ pagedUi.total }} 条 · 第 {{ pagedUi.cur }} / {{ pagedUi.totalPages }} 页</span>
        <button class="chip" :disabled="pagedUi.cur <= 1" @click="uiPage = pagedUi.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedUi.cur >= pagedUi.totalPages" @click="uiPage = pagedUi.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
      <div class="card" v-if="editingUi">
        <div class="sect">{{ editingUi.id ? '编辑 UI 用例' : '新建 UI 用例' }} · 选模块生成编号，一页填完保存</div>
        <div class="toolbar" v-if="!editingUi.id">
          <span class="mut">套用模板：</span>
          <button class="chip" v-for="t in caseTemplates.filter(x => x.kind === 'ui')" :key="t.id"
            :class="{ on: appliedTemplateId === t.id }" @click="applyCaseTemplate(t)">{{ t.name }}</button>
          <span class="mut" v-if="!caseTemplates.filter(x => x.kind === 'ui').length">暂无 UI 模板，可在列表「存模板」或去「数据-用例模板」建</span>
        </div>
        <div class="form">
          <div class="field"><label>模块</label>
            <ComboBox v-model="editingUi.fields.feature" :options="allFeatures" noun="模块"
              :disabled="!canWrite" placeholder="搜索模块"
              @input="onFeatureInput" /></div>
          <div class="field"><label>场景</label>
            <ComboBox v-model="editingUi.fields.story" :options="allStories" noun="场景"
              :disabled="!canWrite" placeholder="搜索场景" /></div>
          <div class="field"><label>用例名称</label><input v-model="editingUi.fields.title"></div>
          <div class="field"><label>用例编号</label>
            <input class="mono" :value="editingUi.id ? editingUi.fields.id : (uiIdPreview || '选模块后显示')" readonly tabindex="-1" aria-readonly="true">
            <div class="help">选模块后显示编号，如 warehouse_0009；删掉的编号不会再用</div></div>
          <div class="field" v-if="!editingUi.id"><label>模块英文名（编号前缀，可改）</label>
            <input class="mono" v-model="moduleEn" placeholder="如 warehouse">
            <div class="help">编号前缀，如填 warehouse 生成 warehouse_0001</div></div>
          <div class="field"><label>Sheet</label>
            <ComboBox v-model="editingUi.sheet" :options="sheets" noun="Sheet"
              :disabled="!canWrite" placeholder="搜索 Sheet" /></div>
          <div class="field"><label>是否启用</label>
            <select v-model="editingUi.fields.is_true"><option :value="true">启用</option>
              <option :value="false">停用</option></select></div>
        </div>
        <div>
          <p class="mut" style="margin-bottom:10px">关键字下拉带中文说明；选完只露这步要填的项。业务关键字执行/导出时展开为原始步骤。</p>
          <div v-for="(s, i) in editingUi.steps" :key="i" class="extractrow">
            <div class="kvrow assert">
              <div><label>第 {{ i + 1 }} 步 · 步骤名称</label><input v-model="s.fields.step_name" list="step-name-suggest"></div>
              <div><label>关键字（{{ keywordHint(s.fields.keyword) }}）</label>
                <select v-model="s.fields.keyword">
                  <option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option>
                </select></div>
              <button class="xbtn" @click="editingUi.steps.splice(i, 1)">×</button>
            </div>
            <div class="form" style="margin-top:8px">
              <LocatorTpl v-if="stepNeeds(s.fields.keyword).by" :target="s.fields" />
              <div class="field" v-if="stepNeeds(s.fields.keyword).by"><label>定位方式</label>
                <select v-model="s.fields.by"><option value="">— 请选择 —</option>
                  <option v-for="b in BY_OPTIONS" :key="b">{{ b }}</option></select>
                <div class="help">{{ locatorGuide(s.fields.by).help }}</div></div>
              <div class="field" v-if="stepNeeds(s.fields.keyword).value">
                <label>{{ stepLocatorTitle(s.fields.keyword) }}</label>
                <input class="mono" v-model="s.fields.value"
                  :placeholder="'例：' + locatorGuide(s.fields.by).example">
                <div class="help">与定位方式配对，支持双花括号变量名引用提取变量</div></div>
              <div class="field" v-if="stepNeeds(s.fields.keyword).data">
                <label>{{ stepDataGuide(s.fields.keyword).title }}
                <button class="varbtn" type="button"
                  @click="openVarPicker(n => s.fields.data = (s.fields.data || '') + '{{' + n + '}}')">插入变量</button></label>
                <input class="mono" v-model="s.fields.data"
                  :placeholder="'例：' + stepDataGuide(s.fields.keyword).example">
                <PickChips :options="stepDataPicks(s.fields.keyword)"
                  @pick="(v: any) => s.fields.data = v" />
                <div class="help">{{ stepDataGuide(s.fields.keyword).help }}</div></div>
              <div class="field" v-if="stepNeeds(s.fields.keyword).by"><label>第几个相同元素（只定位到一个时留空）</label>
                <input class="mono" v-model="s.fields.index" placeholder="只定位到一个元素时留空">
                <div class="help">定位到一组元素时取第几个，从 0 开始</div></div>
              <p class="mut" v-if="stepUnusedNote(s.fields.keyword)">{{ stepUnusedNote(s.fields.keyword) }}</p>
            </div>
          </div>
          <button class="addrow" @click="editingUi.steps.push({ fields: { step_num: editingUi.steps.length + 1, step_name: '', keyword: 'click', by: 'xpath', value: '', data: '', index: null } })">＋ 加一步</button>
        </div>
        <div>
          <div class="sect">检查页面对不对（选一种检查，填上应该是什么）</div>
          <div class="kvrow assert">
            <div><label>检查什么</label>
              <select v-model="uiAssertDraft.type" @change="onAssertMethodChange(uiAssertDraft, 'ui')">
                <option v-for="t in methodOptions('ui', uiAssertDraft.type)" :key="t.value"
                  :value="t.value">{{ t.label }}</option></select></div>
            <div v-for="param in methodParams('ui', uiAssertDraft.type)" :key="param.key">
              <label>{{ param.label }}{{ param.required ? ' *' : '' }}</label>
              <input class="mono" v-model="uiAssertDraft[param.key]" :placeholder="param.placeholder || ''">
              <PickChips :options="assertParamPicks('ui', uiAssertDraft.type, param)"
                @pick="(v: any) => uiAssertDraft[param.key] = v" /></div>
            <button class="btn" :disabled="!canWrite" @click="addUiAssertStep">加断言步</button>
          </div>
          <div class="toolbar" style="margin-top:14px"><span class="mut">或套用 UI 多重断言组合（断言步加到末尾，再微调）：</span>
            <button class="chip" v-for="t in assertionTemplates.filter(x => x.kind === 'ui')" :key="t.id"
              :class="{ on: appliedAssertionId === t.id }"
              @click="applyUiAssertionTemplate(t)">{{ t.name }}</button>
            <span class="mut" v-if="!assertionTemplates.filter(x => x.kind === 'ui').length">暂无 UI 多重断言组合，在下面配好后存为组合</span></div>
          <div class="sect" style="margin-top:16px">已加的检查（逐条改删）</div>
          <div class="kvrow assert" v-for="(s, i) in uiAssertSteps()" :key="i">
            <div><label>检查什么（第 {{ s.fields.step_num }} 步）</label>
              <select v-model="s.fields.keyword" @change="onUiStepMethodChange(s)">
                <option v-for="t in methodOptions('ui', s.fields.keyword)" :key="t.value"
                  :value="t.value">{{ t.label }}</option></select></div>
            <div v-for="param in methodParams('ui', s.fields.keyword)" :key="param.key">
              <label>{{ param.label }}{{ param.required ? ' *' : '' }}</label>
              <input class="mono" :value="uiStepParam(s, param.key)"
                :placeholder="param.placeholder || ''"
                @input="setUiStepParam(s, param.key, ($event.target as HTMLInputElement).value)">
              <PickChips :options="assertParamPicks('ui', s.fields.keyword, param)"
                @pick="(v: any) => setUiStepParam(s, param.key, v)" /></div>
            <button class="xbtn" title="删掉这条断言步" @click="removeUiStep(s)">×</button>
          </div>
          <p class="mut" v-if="!uiAssertSteps().length">
            还没有检查，上面选一种加一条就行。</p>
          <div class="toolbar" style="margin-top:12px">
            <span class="mut">这组断言以后还要用？存进组合库（可选）：</span>
            <input v-model="comboSaveName" placeholder="组合名称，如 保存成功断言" style="max-width:220px">
            <button class="chip" :disabled="!canWrite" @click="saveAssertionsAsCombo('ui')">存为组合</button>
          </div>
        </div>
        <div class="varrefs" v-if="editingVarRefs().length">
          <span class="mut">引用变量（绿色已有值，红色还没值：先执行提取它的用例，或去变量管理新建）：</span>
          <span v-for="name in editingVarRefs()" :key="name" class="varchip"
            :class="varPool[name] ? 'has' : 'missing'" :title="varChipTitle(name)">{{ varLabel(name) }}</span>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn" :disabled="!canWrite" @click="saveUi">保存</button>
          <button class="btn ghost" @click="editingUi = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'run'">
      <div class="top"><h1>测试报告</h1><span class="sp"></span>
        <button class="btn" @click="runApi()">▶ 接口全部执行</button>
        <div class="sub">接口报告与 UI 报告分开看；点开一条看完整报告：通过率、用例明细、断言结果、失败原因、UI 截图、耗时与慢接口，可导出 HTML 报告。</div></div>
      <div style="display:flex;gap:8px;margin-bottom:12px">
        <button class="chip" :class="{ on: reportKind === 'all' }" @click="reportKind = 'all'; runPage = 1">全部报告</button>
        <button class="chip" :class="{ on: reportKind === 'api' }" @click="reportKind = 'api'; runPage = 1">接口报告</button>
        <button class="chip" :class="{ on: reportKind === 'ui' }" @click="reportKind = 'ui'; runPage = 1">UI 报告</button>
      </div>
      <div class="card" style="padding:4px 6px"><table>
        <tr><th>#</th><th>类型</th><th>环境</th><th>结果</th><th>通过率</th><th>耗时</th><th>状态</th><th>时间</th><th></th></tr>
        <tr v-for="r in pagedRuns.rows" :key="r.id" class="clickable" @click="openRun(r)">
          <td>{{ r.id }}</td>
          <td><span class="tag" :class="r.kind === 'ui' ? 'warn' : 'ok'">{{ r.kind === 'ui' ? 'UI' : '接口' }}</span></td>
          <td>{{ r.env_name }}</td>
          <td><span class="tag" :class="r.failed ? 'bad' : 'ok'">{{ r.passed }} 通过 / {{ r.failed }} 失败 / {{ r.skipped }} 跳过</span></td>
          <td class="mono">{{ r.pass_rate === null || r.pass_rate === undefined ? '—' : r.pass_rate + '%' }}</td>
          <td class="mono">{{ r.duration_ms === null || r.duration_ms === undefined ? '—' : r.duration_ms + ' ms' }}</td>
          <td class="mut">{{ r.status === 'finished' ? '已完成' : '执行中' }}</td>
          <td class="mut">{{ r.created_at?.slice(0, 19).replace('T', ' ') }}</td>
          <td><button class="iconbtn" title="看报告" aria-label="看报告" @click.stop="openRun(r)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.eye" /></svg></button></td></tr>
      </table><div class="empty" v-if="!filteredRuns.length">暂无{{ reportKind === 'ui' ? ' UI' : reportKind === 'api' ? '接口' : '' }}报告。去接口/UI用例页点「运行」或套件页点「运行套件」，跑完报告会出现在这里
        <button class="chip" @click="page = 'api'">去执行接口用例</button></div>
      <div class="pager" v-if="pagedRuns.total">
        <span class="mut">共 {{ pagedRuns.total }} 条 · 第 {{ pagedRuns.cur }} / {{ pagedRuns.totalPages }} 页</span>
        <button class="chip" :disabled="pagedRuns.cur <= 1" @click="runPage = pagedRuns.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedRuns.cur >= pagedRuns.totalPages" @click="runPage = pagedRuns.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
      <div class="card" v-if="currentRun">
        <h3>{{ currentRun.kind === 'ui' ? 'UI' : '接口' }}执行 #{{ currentRun.id }} 报告
          <span class="mut">· {{ currentRun.env_name }} 环境</span>
          <span style="float:right;display:inline-flex;gap:8px;align-items:center">
            <button class="iconbtn" title="导出离线 Allure 单文件 HTML，双击即可打开"
              aria-label="导出离线 Allure 单文件 HTML"
              @click="download(`/api/reports/${currentRun.id}/allure-offline.html`, `run_${currentRun.id}_allure_offline.html`)">
              <svg viewBox="0 0 24 24"><path :d="ICONS.download" /></svg></button>
            <button class="btn ghost" @click="download(`/api/runs/${currentRun.id}/report.html?masked=1`, `run_${currentRun.id}_report.html`)">导出 HTML 报告</button>
          </span></h3>
        <div class="sharebox">
          <div class="sect" style="margin:0">Allure 与分享</div>
          <p class="mut" style="margin:6px 0 10px">{{ currentRun.allure?.message || 'Allure 状态未知' }}</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <button class="chip" :disabled="!canWrite || allureBusy" @click="generateAllure">生成 Allure 报告</button>
            <button class="chip" @click="download(`/api/reports/${currentRun.id}/allure-results.zip`, `run_${currentRun.id}_allure-results.zip`)">下载 allure-results</button>
            <span class="mut">分享链接有效期</span>
            <select class="envsel" v-model="shareDays">
              <option :value="1">1 天</option><option :value="7">7 天</option>
              <option :value="30">30 天</option><option :value="null">永不过期</option></select>
            <button class="chip" :disabled="!canWrite" title="免登录只看这一份脱敏报告，可设过期、可撤销" @click="createShare">生成分享链接</button>
          </div>
          <div v-if="shareUrl" style="display:flex;gap:8px;margin-top:10px;align-items:center">
            <input class="mono" readonly :value="shareUrl" style="flex:1" @click="($event.target as HTMLInputElement).select()">
            <span class="mut">只显示这一次</span></div>
          <table v-if="shareList.length" style="margin-top:10px">
            <tr><th>分享链接</th><th>状态</th><th>过期时间</th><th>查看次数</th><th></th></tr>
            <tr v-for="s in shareList" :key="s.id">
              <td class="mut">#{{ s.id }} · {{ s.created_by || '—' }}</td>
              <td><span class="tag" :class="s.state === 'active' ? 'ok' : 'warn'">{{ s.state === 'active' ? '有效' : s.state === 'revoked' ? '已撤销' : '已过期' }}</span></td>
              <td class="mut">{{ s.expires_at ? s.expires_at.slice(0, 19).replace('T', ' ') : '永不过期' }}</td>
              <td class="mono">{{ s.view_count }}</td>
              <td><button class="chip" v-if="s.state === 'active'" :disabled="!canWrite" @click="revokeShare(s)">撤销</button></td></tr>
          </table>
        </div>
        <div class="grid" style="grid-template-columns:repeat(5,1fr)">
          <div class="stat"><div class="n">{{ currentRun.pass_rate === null || currentRun.pass_rate === undefined ? '—' : currentRun.pass_rate + '%' }}</div><div class="t">通过率</div></div>
          <div class="stat"><div class="n" style="color:var(--ok)">{{ currentRun.passed }}</div><div class="t">通过</div></div>
          <div class="stat"><div class="n" style="color:var(--bad)">{{ currentRun.failed }}</div><div class="t">失败</div></div>
          <div class="stat"><div class="n">{{ currentRun.skipped }}</div><div class="t">跳过</div></div>
          <div class="stat"><div class="n">{{ currentRun.duration_ms === null || currentRun.duration_ms === undefined ? '—' : currentRun.duration_ms + ' ms' }}</div><div class="t">总耗时{{ currentRun.concurrency > 1 ? `（并发 ${currentRun.concurrency}）` : '' }}</div></div>
        </div>
        <p class="mut" v-if="currentRun.warning" style="color:var(--warn)">⚠ {{ currentRun.warning }}</p>
        <p class="mut" v-if="currentRun.notification_log">通知：{{ currentRun.notification_log }}</p>
        <table v-if="currentRun.results?.length"><tr><th>用例</th><th>结果</th><th>耗时</th><th></th></tr>
          <template v-for="(x, i) in currentRun.results" :key="i">
          <tr class="clickable" @click="expandedResult = expandedResult === i ? null : i">
            <td>{{ x.title }}<span class="mut mono"> · {{ x.case_uid }}</span></td>
            <td><span class="tag" :class="x.status === 'passed' ? 'ok' : x.status === 'skipped' ? 'warn' : 'bad'">{{ x.status }}</span></td>
            <td class="mono">{{ x.duration_ms }} ms</td>
            <td class="mut">{{ expandedResult === i ? '收起' : '详情' }}</td></tr>
          <tr v-if="expandedResult === i"><td colspan="4">
            <div v-if="x.steps?.length" style="overflow-x:auto"><table>
              <tr><th>步</th><th>步骤名称</th><th>关键字</th><th>结果</th><th>耗时</th><th>详情 / 失败原因</th></tr>
              <template v-for="(st, j) in x.steps" :key="j">
              <tr><td>{{ st.step_num }}</td><td>{{ st.step_name }}</td>
                <td class="mono">{{ st.keyword }}</td>
                <td><span class="tag" :class="st.status === 'passed' ? 'ok' : st.status === 'skipped' ? 'warn' : 'bad'">{{ st.status }}</span></td>
                <td class="mono">{{ st.duration_ms }} ms</td><td>{{ st.detail }}</td></tr>
              <tr v-if="st.screenshot_url"><td colspan="6">
                <img class="shotimg" :src="shotUrl(st.screenshot_url)" alt="步骤截图">
                <div class="mut">步骤截图 · {{ st.screenshot }}</div></td></tr>
              </template>
            </table></div>
            <div v-if="x.failure_reason" style="background:#fff2f2;border-radius:8px;padding:8px 12px;margin-bottom:10px">
              <b>失败原因</b><div>{{ x.failure_reason }}</div></div>
            <div v-if="x.assertions?.length" style="margin-bottom:10px"><b>断言结果</b>
              <div v-for="(a, k) in x.assertions" :key="k">
                <span class="tag" :class="a.status === 'passed' ? 'ok' : a.status === 'skipped' ? 'warn' : 'bad'">{{ a.status }}</span>
                {{ a.name }}：{{ a.detail }}</div></div>
            <img v-if="x.screenshot_url" class="shotimg" :src="shotUrl(x.screenshot_url)" alt="失败截图">
            <div class="mut" v-if="x.screenshot_url">失败截图 · {{ x.screenshot }}</div>
            <div class="log" style="margin-top:10px">{{ x.detail }}</div>
          </td></tr>
          </template></table>
        <div v-if="currentRun.kind === 'api' && slowInRun.length" style="margin-top:14px">
          <div class="sect">本次慢接口 Top {{ slowInRun.length }}（按单次请求耗时）</div>
          <table><tr v-for="(x, i) in slowInRun" :key="i">
            <td class="mut" style="width:36px">{{ i + 1 }}</td>
            <td>{{ x.title }}<span class="mut mono"> · {{ x.case_uid }}</span></td>
            <td class="mono">{{ x.duration_ms }} ms</td></tr></table></div>
        <div class="log" style="margin-top:14px">{{ currentRun.log || '执行中…' }}</div>
      </div>
    </section>

    <section v-if="page === 'env'">
      <div class="top"><h1>环境与数据库</h1><div class="sub">每个环境一张卡，卡里逐行是它的数据源（主库/订单库/日志库各一条，分库分表配数据源组）；点任意数据源行，就在该行正下方打开设置。用例 SQL 断言/提取时选数据源。密码脱敏（****** 表示不修改）。</div></div>
      <p class="mut" v-if="!envs.length" style="padding:12px 4px">暂无环境，点下方新增。</p>
      <template v-for="(e, i) in ([...envs, null] as AnyObj[])" :key="e ? e.id : 'new-env'">
      <div class="card envcard" v-if="e"
        :class="{ editing: (envEdit && envEdit.id === e.id) || (dsEdit && dsEdit.environment_id === e.id) }">
        <div class="envhead">
          <div class="c2tile">
            <svg viewBox="0 0 24 24"><path :d="i % 2 ? ICONS.server : ICONS.db" /></svg></div>
          <div class="c2grow"><span class="c2name">环境 {{ i + 1 }} · {{ e.name }}</span>
            <span class="tag ok" v-if="e.name === envName">当前</span>
            <span class="tag">{{ (e.datasources || []).length }} 个数据源</span>
            <div class="c2meta">{{ e.base_url || '未配置接口服务地址' }}
              <template v-if="dbTestResult[e.id]"> · {{ dbTestResult[e.id].message }}</template></div></div>
          <div class="rowactions">
            <button class="chip" :disabled="!canWrite" @click="newDs(e)">＋ 数据源</button>
            <button class="chip" title="测试默认数据源连接" @click="testDb(e)">测试连接</button>
            <button class="chip" :disabled="!canWrite" @click="editEnv(e)">编辑环境</button>
            <button class="chip dangerchip" :disabled="!canWrite" @click="deleteEnv(e)">删除</button>
          </div>
        </div>
        <div class="dslist">
          <template v-for="(d, j) in ([...(e.datasources || []), null] as AnyObj[])" :key="d ? d.id : 'new-ds'">
          <div class="dsrowwrap" v-if="d" :class="{ editing: dsEdit && dsEdit.id === d.id }">
            <div class="c2item dsitem dsrow" role="button" tabindex="0"
              :title="'点开设置：' + e.name + ' 环境 · ' + d.name"
              @click="onDsRowClick(e, d, j)"
              @keydown.enter.self="onDsRowClick(e, d, j)">
              <span class="dsno">{{ j + 1 }}</span>
              <div class="c2tile">
                <svg viewBox="0 0 24 24"><path :d="ICONS.db" /></svg></div>
              <div class="c2grow"><span class="c2name">{{ d.name }}</span>
                <span class="tag" v-if="d.purpose">{{ d.purpose }}</span>
                <span class="tag">{{ dsTypeLabel(d.db_type) }}</span>
                <span class="tag ok" v-if="d.is_default">默认库</span>
                <span class="tag" v-if="d.shard_enabled">分片×{{ d.shard_count }}</span>
                <span class="tag ok" v-if="dsEdit && dsEdit.id === d.id">正在编辑这一行</span>
                <div class="c2meta">{{ d.host || '未配置主机' }}:{{ d.port }}/{{ d.shard_enabled && d.db_template ? d.db_template : d.db_name }}
                  <template v-if="dsTestResult[d.id]"> · {{ dsTestResult[d.id].message }}</template></div></div>
              <div class="rowactions" @click.stop>
                <button class="chip" title="测试连接" @click="testDs(d)">测试</button>
                <button class="chip" :disabled="!canWrite" @click="editDs(e, d, j)">编辑</button>
                <button class="chip dangerchip" :disabled="!canWrite" @click="deleteDs(d)">删除</button>
              </div>
            </div>
            <div class="c2form envform-active" v-if="dsEdit && dsFormFor(e, d)">
            <div class="sect formtitle">{{ dsEdit.id ? '正在编辑：' + e.name + ' 环境 · 第 ' + (dsEdit._index + 1) + ' 个数据源「' + (dsEdit._origName || dsEdit.name) + '」' : '正在新增：' + e.name + ' 环境的第 ' + ((e.datasources || []).length + 1) + ' 个数据源' }}</div>
            <div class="form">
              <div class="field"><label>数据源名称（用例里按此名选）</label><input v-model="dsEdit.name" placeholder="订单库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => { dsEdit!.name = v; dsEdit!.purpose = v }" /></div>
              <div class="field"><label>用途（点选或自定义）</label><input v-model="dsEdit.purpose" placeholder="主库/订单库/日志库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => dsEdit!.purpose = v" /></div>
              <div class="field"><label>类型</label>
                <select v-model="dsEdit.db_type" @change="onDsTypeChange">
                  <option v-for="t in DS_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option></select></div>
              <div class="field"><label>主机</label><input class="mono" v-model="dsEdit.host">
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => dsEdit!.host = v" /></div>
              <div class="field"><label>端口</label><input type="number" v-model.number="dsEdit.port"></div>
              <div class="field"><label>{{ dsEdit.db_type === 'redis' ? 'DB 编号' : '库名' }}</label><input v-model="dsEdit.db_name"></div>
              <div class="field"><label>用户名</label><input v-model="dsEdit.username"></div>
              <div class="field"><label>密码（****** 表示不修改）</label>
                <input type="password" v-model="dsEdit.password"></div>
              <div class="field"><label>是否默认库（用例不选数据源时用它）</label>
                <select v-model="dsEdit.is_default">
                  <option :value="true">是，默认库</option><option :value="false">否</option></select></div>
              <div class="field"><label>分库分表</label>
                <select v-model="dsEdit.shard_enabled">
                  <option :value="false">不分片，单库单表</option>
                  <option :value="true">分片（数据源组）</option></select></div>
            </div>
            <template v-if="dsEdit.shard_enabled">
              <div class="sect" style="margin-top:14px">分片规则（数据源组）</div>
              <div class="form">
                <div class="field"><label>逻辑表名（SQL 里写这个名）</label><input class="mono" v-model="dsEdit.logical_name" placeholder="orders"></div>
                <div class="field"><label>分片方式</label>
                  <select v-model="dsEdit.shard_strategy">
                    <option value="mod">按字段取模</option>
                    <option value="range">按范围分段</option>
                    <option value="hash">哈希取模</option></select></div>
                <div class="field"><label>分片字段</label><input class="mono" v-model="dsEdit.shard_field" placeholder="user_id">
                  <PickChips :options="['user_id', 'order_id', 'id', 'merchant_id']" @pick="(v: any) => dsEdit!.shard_field = v" /></div>
                <div class="field"><label>分片数</label><input type="number" v-model.number="dsEdit.shard_count">
                  <PickChips :options="[2, 4, 8, 16, 32, 64]" @pick="(v: any) => dsEdit!.shard_count = v" /></div>
                <div class="field" v-if="dsEdit.shard_strategy === 'range'"><label>每段大小（范围分片）</label>
                  <input type="number" v-model.number="dsEdit.shard_range_size"></div>
                <div class="field"><label>表名模板</label><input class="mono" v-model="dsEdit.table_template" placeholder="orders_{shard}"></div>
                <div class="field"><label>库名模板</label><input class="mono" v-model="dsEdit.db_template" placeholder="order_db_{shard}"></div>
                <div class="field"><label>预览：分片键值</label><input class="mono" v-model="dsEdit._previewKey" placeholder="如 1001">
                  <div class="help">{{ shardPreview(dsEdit, dsEdit._previewKey || '') }}</div></div>
              </div>
            </template>
            <div style="margin-top:14px;display:flex;gap:8px">
              <button class="btn" @click="saveDs">保存</button>
              <button class="btn ghost" @click="dsEdit = null">取消</button></div>
            <p class="mut" style="margin-top:8px">删除被用例引用的数据源会被拦截并提示影响用例；改名后用例 SQL 前缀需同步。</p>
          </div>
          </div>
          <template v-else>
            <p class="mut" v-if="!(e.datasources || []).length" style="padding:8px 4px">暂无数据源，点下方新增（第一个自动为默认库）。</p>
            <button class="c2add" :disabled="!canWrite" @click="newDs(e)">
              <span class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.plus" /></svg></span>在「{{ e.name }}」环境新增数据源</button>
            <div class="c2form envform-active" v-if="dsEdit && dsFormFor(e, d)">
            <div class="sect formtitle">{{ dsEdit.id ? '正在编辑：' + e.name + ' 环境 · 第 ' + (dsEdit._index + 1) + ' 个数据源「' + (dsEdit._origName || dsEdit.name) + '」' : '正在新增：' + e.name + ' 环境的第 ' + ((e.datasources || []).length + 1) + ' 个数据源' }}</div>
            <div class="form">
              <div class="field"><label>数据源名称（用例里按此名选）</label><input v-model="dsEdit.name" placeholder="订单库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => { dsEdit!.name = v; dsEdit!.purpose = v }" /></div>
              <div class="field"><label>用途（点选或自定义）</label><input v-model="dsEdit.purpose" placeholder="主库/订单库/日志库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => dsEdit!.purpose = v" /></div>
              <div class="field"><label>类型</label>
                <select v-model="dsEdit.db_type" @change="onDsTypeChange">
                  <option v-for="t in DS_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option></select></div>
              <div class="field"><label>主机</label><input class="mono" v-model="dsEdit.host">
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => dsEdit!.host = v" /></div>
              <div class="field"><label>端口</label><input type="number" v-model.number="dsEdit.port"></div>
              <div class="field"><label>{{ dsEdit.db_type === 'redis' ? 'DB 编号' : '库名' }}</label><input v-model="dsEdit.db_name"></div>
              <div class="field"><label>用户名</label><input v-model="dsEdit.username"></div>
              <div class="field"><label>密码（****** 表示不修改）</label>
                <input type="password" v-model="dsEdit.password"></div>
              <div class="field"><label>是否默认库（用例不选数据源时用它）</label>
                <select v-model="dsEdit.is_default">
                  <option :value="true">是，默认库</option><option :value="false">否</option></select></div>
              <div class="field"><label>分库分表</label>
                <select v-model="dsEdit.shard_enabled">
                  <option :value="false">不分片，单库单表</option>
                  <option :value="true">分片（数据源组）</option></select></div>
            </div>
            <template v-if="dsEdit.shard_enabled">
              <div class="sect" style="margin-top:14px">分片规则（数据源组）</div>
              <div class="form">
                <div class="field"><label>逻辑表名（SQL 里写这个名）</label><input class="mono" v-model="dsEdit.logical_name" placeholder="orders"></div>
                <div class="field"><label>分片方式</label>
                  <select v-model="dsEdit.shard_strategy">
                    <option value="mod">按字段取模</option>
                    <option value="range">按范围分段</option>
                    <option value="hash">哈希取模</option></select></div>
                <div class="field"><label>分片字段</label><input class="mono" v-model="dsEdit.shard_field" placeholder="user_id">
                  <PickChips :options="['user_id', 'order_id', 'id', 'merchant_id']" @pick="(v: any) => dsEdit!.shard_field = v" /></div>
                <div class="field"><label>分片数</label><input type="number" v-model.number="dsEdit.shard_count">
                  <PickChips :options="[2, 4, 8, 16, 32, 64]" @pick="(v: any) => dsEdit!.shard_count = v" /></div>
                <div class="field" v-if="dsEdit.shard_strategy === 'range'"><label>每段大小（范围分片）</label>
                  <input type="number" v-model.number="dsEdit.shard_range_size"></div>
                <div class="field"><label>表名模板</label><input class="mono" v-model="dsEdit.table_template" placeholder="orders_{shard}"></div>
                <div class="field"><label>库名模板</label><input class="mono" v-model="dsEdit.db_template" placeholder="order_db_{shard}"></div>
                <div class="field"><label>预览：分片键值</label><input class="mono" v-model="dsEdit._previewKey" placeholder="如 1001">
                  <div class="help">{{ shardPreview(dsEdit, dsEdit._previewKey || '') }}</div></div>
              </div>
            </template>
            <div style="margin-top:14px;display:flex;gap:8px">
              <button class="btn" @click="saveDs">保存</button>
              <button class="btn ghost" @click="dsEdit = null">取消</button></div>
            <p class="mut" style="margin-top:8px">删除被用例引用的数据源会被拦截并提示影响用例；改名后用例 SQL 前缀需同步。</p>
          </div>
          </template>
          </template>
        </div>
        <div class="c2form envform-active" v-if="envEdit && envFormFor(e)">
          <div class="sect formtitle">{{ envEdit.id ? '正在编辑环境「' + (envEdit._origName || envEdit.name) + '」' : '正在新增环境' }} · 下方数据源逐行设置，点哪行改哪行</div>
          <div class="form">
            <div class="field"><label>环境名称</label><input v-model="envEdit.name" placeholder="test">
              <PickChips :options="['test', 'staging', 'prod', 'dev']" @pick="(v: any) => envEdit!.name = v" /></div>
            <div class="field"><label>接口服务地址</label><input class="mono" v-model="envEdit.base_url">
              <PickChips :options="['http://127.0.0.1:5173', 'https://staging.example.com', 'https://example.com']"
                @pick="(v: any) => envEdit!.base_url = v" /></div>
            <div class="field"><label>模拟服务地址（点「内建」用平台自带）</label>
              <input class="mono" v-model="envEdit.mock_url" placeholder="点下方「内建」，或填模拟服务地址">
              <PickChips :options="[{label:'内建 Mock',value:'builtin'}]" @pick="(v: any) => envEdit!.mock_url = v" /></div>
          </div>
          <div class="sect" style="margin-top:16px">数据源（可多个：主库/订单库/日志库…）</div>
          <div class="extractrow" :class="{ active: envEditActiveDs === di }"
            v-for="(d, di) in envEdit.datasources" :key="di"
            @click="envEditActiveDs = di" @focusin="envEditActiveDs = di">
            <div class="dsrowhead"><span class="dsno">{{ di + 1 }}</span>
              <b>第 {{ di + 1 }} 个数据源 · {{ d.name || '未命名' }}</b>
              <span class="tag" v-if="d.purpose">{{ d.purpose }}</span>
              <span class="tag ok" v-if="d.is_default">默认库</span>
              <span class="tag" v-if="d.shard_enabled">分片×{{ d.shard_count }}</span>
              <span class="tag ok" v-if="envEditActiveDs === di">正在设置这一行</span></div>
            <div class="form">
              <div class="field"><label>数据源名称</label><input v-model="d.name" placeholder="订单库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => { d.name = v; d.purpose = v }" /></div>
              <div class="field"><label>用途</label><input v-model="d.purpose" placeholder="主库/订单库/日志库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => d.purpose = v" /></div>
              <div class="field"><label>类型</label>
                <select v-model="d.db_type" @change="d.port = DS_TYPES.find(t => t.value === d.db_type)?.port || d.port">
                  <option v-for="t in DS_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option></select></div>
              <div class="field"><label>主机</label><input class="mono" v-model="d.host">
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => d.host = v" /></div>
              <div class="field"><label>端口</label><input type="number" v-model.number="d.port"></div>
              <div class="field"><label>{{ d.db_type === 'redis' ? '数据库编号' : '库名' }}</label><input v-model="d.db_name"></div>
              <div class="field"><label>用户名</label><input v-model="d.username"></div>
              <div class="field"><label>密码（****** 表示不修改）</label><input type="password" v-model="d.password"></div>
              <div class="field"><label>默认库</label>
                <div class="toolbar" style="margin:0">
                  <button class="chip" :class="{ on: d.is_default }" @click="envEdit!.datasources.forEach((x: AnyObj) => x.is_default = x === d)">是</button>
                  <button class="chip" :class="{ on: !d.is_default }" @click="d.is_default = false">否</button>
                </div></div>
              <div class="field"><label>分库分表</label>
                <div class="toolbar" style="margin:0">
                  <button class="chip" :class="{ on: !d.shard_enabled }" @click="d.shard_enabled = false">不分片</button>
                  <button class="chip" :class="{ on: d.shard_enabled }" @click="d.shard_enabled = true">分片</button>
                </div></div>
            </div>
            <div class="form" v-if="d.shard_enabled" style="margin-top:10px">
              <div class="field"><label>逻辑表名</label><input class="mono" v-model="d.logical_name" placeholder="orders"></div>
              <div class="field"><label>分片方式</label>
                <select v-model="d.shard_strategy">
                  <option value="mod">按字段取模</option><option value="range">按范围分段</option>
                  <option value="hash">哈希取模</option></select></div>
              <div class="field"><label>分片字段</label><input class="mono" v-model="d.shard_field" placeholder="user_id"></div>
              <div class="field"><label>分片数</label><input type="number" v-model.number="d.shard_count"></div>
              <div class="field" v-if="d.shard_strategy === 'range'"><label>每段大小</label>
                <input type="number" v-model.number="d.shard_range_size"></div>
              <div class="field"><label>表名模板</label><input class="mono" v-model="d.table_template" placeholder="orders_{shard}"></div>
              <div class="field"><label>库名模板</label><input class="mono" v-model="d.db_template" placeholder="order_db_{shard}"></div>
            </div>
            <button class="addrow" style="color:var(--bad)" @click="envEdit!.datasources.splice(di, 1)">删除这个数据源</button>
          </div>
          <button class="addrow" @click="envEdit!.datasources.push(blankDs(!envEdit!.datasources.length)); envEditActiveDs = envEdit!.datasources.length - 1">＋ 加数据源</button>
          <div style="margin-top:14px;display:flex;gap:8px">
            <button class="btn" @click="saveEnvEdit">保存</button>
            <button class="btn ghost" @click="envEdit = null">取消</button></div>
          <p class="mut" style="margin-top:8px">删除被套件/定时引用的环境会被拦截；删除被用例引用的数据源会被拦截。</p>
        </div>
      </div>
      <div class="card envcard" v-else :class="{ editing: envEdit && !envEdit.id }">
        <button class="c2add" v-if="!envEdit" :disabled="!canWrite" @click="newEnv">
          <span class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.plus" /></svg></span>新增环境</button>
        <div class="c2form envform-active" v-if="envEdit && envFormFor(e)">
          <div class="sect formtitle">{{ envEdit.id ? '正在编辑环境「' + (envEdit._origName || envEdit.name) + '」' : '正在新增环境' }} · 下方数据源逐行设置，点哪行改哪行</div>
          <div class="form">
            <div class="field"><label>环境名称</label><input v-model="envEdit.name" placeholder="test">
              <PickChips :options="['test', 'staging', 'prod', 'dev']" @pick="(v: any) => envEdit!.name = v" /></div>
            <div class="field"><label>接口服务地址</label><input class="mono" v-model="envEdit.base_url">
              <PickChips :options="['http://127.0.0.1:5173', 'https://staging.example.com', 'https://example.com']"
                @pick="(v: any) => envEdit!.base_url = v" /></div>
            <div class="field"><label>模拟服务地址（点「内建」用平台自带）</label>
              <input class="mono" v-model="envEdit.mock_url" placeholder="点下方「内建」，或填模拟服务地址">
              <PickChips :options="[{label:'内建 Mock',value:'builtin'}]" @pick="(v: any) => envEdit!.mock_url = v" /></div>
          </div>
          <div class="sect" style="margin-top:16px">数据源（可多个：主库/订单库/日志库…）</div>
          <div class="extractrow" :class="{ active: envEditActiveDs === di }"
            v-for="(d, di) in envEdit.datasources" :key="di"
            @click="envEditActiveDs = di" @focusin="envEditActiveDs = di">
            <div class="dsrowhead"><span class="dsno">{{ di + 1 }}</span>
              <b>第 {{ di + 1 }} 个数据源 · {{ d.name || '未命名' }}</b>
              <span class="tag" v-if="d.purpose">{{ d.purpose }}</span>
              <span class="tag ok" v-if="d.is_default">默认库</span>
              <span class="tag" v-if="d.shard_enabled">分片×{{ d.shard_count }}</span>
              <span class="tag ok" v-if="envEditActiveDs === di">正在设置这一行</span></div>
            <div class="form">
              <div class="field"><label>数据源名称</label><input v-model="d.name" placeholder="订单库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => { d.name = v; d.purpose = v }" /></div>
              <div class="field"><label>用途</label><input v-model="d.purpose" placeholder="主库/订单库/日志库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => d.purpose = v" /></div>
              <div class="field"><label>类型</label>
                <select v-model="d.db_type" @change="d.port = DS_TYPES.find(t => t.value === d.db_type)?.port || d.port">
                  <option v-for="t in DS_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option></select></div>
              <div class="field"><label>主机</label><input class="mono" v-model="d.host">
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => d.host = v" /></div>
              <div class="field"><label>端口</label><input type="number" v-model.number="d.port"></div>
              <div class="field"><label>{{ d.db_type === 'redis' ? '数据库编号' : '库名' }}</label><input v-model="d.db_name"></div>
              <div class="field"><label>用户名</label><input v-model="d.username"></div>
              <div class="field"><label>密码（****** 表示不修改）</label><input type="password" v-model="d.password"></div>
              <div class="field"><label>默认库</label>
                <div class="toolbar" style="margin:0">
                  <button class="chip" :class="{ on: d.is_default }" @click="envEdit!.datasources.forEach((x: AnyObj) => x.is_default = x === d)">是</button>
                  <button class="chip" :class="{ on: !d.is_default }" @click="d.is_default = false">否</button>
                </div></div>
              <div class="field"><label>分库分表</label>
                <div class="toolbar" style="margin:0">
                  <button class="chip" :class="{ on: !d.shard_enabled }" @click="d.shard_enabled = false">不分片</button>
                  <button class="chip" :class="{ on: d.shard_enabled }" @click="d.shard_enabled = true">分片</button>
                </div></div>
            </div>
            <div class="form" v-if="d.shard_enabled" style="margin-top:10px">
              <div class="field"><label>逻辑表名</label><input class="mono" v-model="d.logical_name" placeholder="orders"></div>
              <div class="field"><label>分片方式</label>
                <select v-model="d.shard_strategy">
                  <option value="mod">按字段取模</option><option value="range">按范围分段</option>
                  <option value="hash">哈希取模</option></select></div>
              <div class="field"><label>分片字段</label><input class="mono" v-model="d.shard_field" placeholder="user_id"></div>
              <div class="field"><label>分片数</label><input type="number" v-model.number="d.shard_count"></div>
              <div class="field" v-if="d.shard_strategy === 'range'"><label>每段大小</label>
                <input type="number" v-model.number="d.shard_range_size"></div>
              <div class="field"><label>表名模板</label><input class="mono" v-model="d.table_template" placeholder="orders_{shard}"></div>
              <div class="field"><label>库名模板</label><input class="mono" v-model="d.db_template" placeholder="order_db_{shard}"></div>
            </div>
            <button class="addrow" style="color:var(--bad)" @click="envEdit!.datasources.splice(di, 1)">删除这个数据源</button>
          </div>
          <button class="addrow" @click="envEdit!.datasources.push(blankDs(!envEdit!.datasources.length)); envEditActiveDs = envEdit!.datasources.length - 1">＋ 加数据源</button>
          <div style="margin-top:14px;display:flex;gap:8px">
            <button class="btn" @click="saveEnvEdit">保存</button>
            <button class="btn ghost" @click="envEdit = null">取消</button></div>
          <p class="mut" style="margin-top:8px">删除被套件/定时引用的环境会被拦截；删除被用例引用的数据源会被拦截。</p>
        </div>
      </div>
      </template>
    </section>

    <section v-if="page === 'guide'">
      <div class="top"><h1>填写说明</h1>
        <div class="sub">每个字段怎么填、真实示例长什么样。内容来自后端单一数据源，编辑表单里的 ? 帮助与这里一致；示例可一键复制。</div></div>
      <div class="card"><div class="sect">先看这几条</div>
        <p class="mut" v-for="(n, i) in fieldGuide.notes" :key="i" style="margin:4px 0">· {{ n }}</p></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: guideTab === 'api' }" @click="guideTab = 'api'">接口字段</button>
        <button class="chip" :class="{ on: guideTab === 'ui' }" @click="guideTab = 'ui'">UI 步骤字段</button>
        <button class="chip" :class="{ on: guideTab === 'examples' }" @click="guideTab = 'examples'">真实用例示例</button>
      </div>
      <div class="card" v-if="guideTab !== 'examples'">
        <table>
          <tr><th style="width:220px">字段</th><th>说明</th><th style="width:34%">示例</th></tr>
          <tr v-for="f in (guideTab === 'api' ? fieldGuide.api_fields : fieldGuide.ui_fields)" :key="f.field">
            <td><b>{{ f.title }}</b><div class="mut">{{ f.group }} · Excel 列 {{ f.field }}</div>
              <span v-if="f.status" class="tag warn">{{ f.status }}</span></td>
            <td class="mut" style="color:inherit">{{ f.description }}</td>
            <td><code class="mono" style="word-break:break-all">{{ f.example }}</code>
              <div style="margin-top:6px"><button class="chip" @click="copyText(f.example)">复制示例</button></div></td></tr>
        </table>
      </div>
      <div class="card" v-if="guideTab === 'ui' && fieldGuide.keyword_steps?.length">
        <div class="sect">33 个关键字每步填什么（编辑表单按此动态显示标题与示例）</div>
        <table>
          <tr><th style="width:190px">关键字</th><th>定位方式 / 元素信息</th><th>这一步要填的数据</th></tr>
          <tr v-for="g in fieldGuide.keyword_steps" :key="g.keyword">
            <td class="mono"><b>{{ g.keyword }}</b></td>
            <td class="mut" style="color:inherit">{{ g.needs_locator ? g.locator_title : '不用填' }}</td>
            <td class="mut" style="color:inherit">
              <template v-if="g.data"><b>{{ g.data.title }}</b>：{{ g.data.help }}
                <div><code class="mono" style="word-break:break-all">例：{{ g.data.example }}</code></div></template>
              <template v-else>不用填</template></td></tr>
        </table>
      </div>
      <template v-if="guideTab === 'examples'">
      <div class="card" v-for="(e, i) in fieldGuide.examples" :key="i">
        <div class="sect">{{ e.title }} <span class="tag">{{ e.kind === 'ui' ? 'UI' : '接口' }}</span></div>
        <p class="mut" style="margin-bottom:10px">{{ e.description }}</p>
        <table v-if="e.fields">
          <tr v-for="(v, k) in e.fields" :key="k">
            <td class="mono" style="width:160px">{{ k }}</td>
            <td><code class="mono" style="word-break:break-all">{{ v }}</code></td>
            <td style="width:90px"><button class="chip" @click="copyText(String(v))">复制</button></td></tr>
        </table>
        <table v-if="e.steps">
          <tr><th>步</th><th>步骤名称</th><th>keyword</th><th>by</th><th>value</th><th>data</th><th>index</th></tr>
          <tr v-for="(st, j) in e.steps" :key="j">
            <td>{{ st.step_num }}</td><td>{{ st.step_name }}</td><td class="mono">{{ st.keyword }}</td>
            <td class="mono">{{ st.by }}</td><td class="mono">{{ st.value }}</td>
            <td class="mono">{{ st.data }}</td><td>{{ st.index }}</td></tr>
        </table>
      </div>
      </template>
    </section>

    <section v-if="page === 'suites'">
      <div class="top"><h1>套件</h1><span class="sp"></span>
        <button class="btn" :disabled="!canWrite" @click="newSuite">＋ 新建套件</button>
        <div class="sub">套件按模块 / 场景 / 勾选用例组合（取并集），一键执行；定时任务点选频率自动触发套件。</div></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>套件</th><th>类型</th><th>选例</th><th>环境</th><th>并发</th><th></th></tr>
        <tr v-for="suite in suites" :key="suite.id">
          <td><b>{{ suite.name }}</b><div class="mut">{{ suite.description }}</div></td>
          <td><span class="tag">{{ ({api:'接口',ui:'UI',mixed:'混合'} as AnyObj)[suite.kind] }}</span></td>
          <td class="mut">接口 {{ suite.resolved_api_count }} · UI {{ suite.resolved_ui_count }}
            <span v-if="suite.features.length">· 模块 {{ suite.features.join('、') }}</span>
            <span v-if="suite.stories.length">· 场景 {{ suite.stories.join('、') }}</span></td>
          <td class="mut">{{ suite.env_name }}</td><td class="mut">{{ suite.concurrency }}</td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="runSuite(suite)">▶ 执行</button>
            <button class="chip" :disabled="!canWrite" @click="editSuite(suite)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteSuite(suite)">删除</button></td></tr>
      </table><p class="mut" v-if="!suites.length" style="padding:12px">暂无套件，点「新建套件」按模块/场景/勾选建一个。</p></div>
      <div class="card" v-if="suiteEdit">
        <div class="sect">{{ suiteEdit.id ? '编辑套件' : '新建套件' }}</div>
        <div class="form">
          <div class="field"><label>套件名</label><input v-model="suiteEdit.name"></div>
          <div class="field"><label>说明</label><input v-model="suiteEdit.description"></div>
          <div class="field"><label>类型</label>
            <select v-model="suiteEdit.kind"><option value="api">接口</option>
              <option value="ui">UI</option><option value="mixed">混合（接口+UI）</option></select></div>
          <div class="field"><label>环境</label>
            <select v-model="suiteEdit.env_name">
              <option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }}</option></select></div>
          <div class="field"><label>并发数（接口，1 串行）</label>
            <input type="number" min="1" max="16" v-model.number="suiteEdit.concurrency">
            <PickChips :options="[{label:'串行 1',value:1},{label:'并发 2',value:2},{label:'并发 4',value:4},{label:'并发 8',value:8}]"
              @pick="(v: any) => suiteEdit!.concurrency = v" /></div>
        </div>
        <div class="sect" style="margin-top:16px">按模块选（命中全部纳入）</div>
        <div class="toolbar">
          <label class="chip" v-for="f in allFeatures" :key="f">
            <input type="checkbox" :checked="suiteEdit.features.includes(f)"
              @change="toggleList(suiteEdit.features, f, ($event.target as HTMLInputElement).checked)"> {{ f }}</label>
          <span class="mut" v-if="!allFeatures.length">暂无模块（先建用例）</span></div>
        <div class="sect">按场景选</div>
        <div class="toolbar">
          <label class="chip" v-for="st in allStories" :key="st">
            <input type="checkbox" :checked="suiteEdit.stories.includes(st)"
              @change="toggleList(suiteEdit.stories, st, ($event.target as HTMLInputElement).checked)"> {{ st }}</label>
          <span class="mut" v-if="!allStories.length">暂无场景</span></div>
        <div class="sect">勾选接口用例</div>
        <div style="max-height:220px;overflow:auto"><table>
          <tr v-for="c in apiCases" :key="c.id">
            <td style="width:36px"><input type="checkbox" :checked="suiteEdit.api_case_ids.includes(c.id)"
              @change="toggleList(suiteEdit.api_case_ids, c.id, ($event.target as HTMLInputElement).checked)"></td>
            <td>{{ c.fields.title }}<span class="mut mono"> · {{ c.case_uid }}</span></td>
            <td class="mut">{{ c.fields.feature }} / {{ c.fields.story }}</td></tr>
        </table></div>
        <div class="sect" style="margin-top:12px">勾选 UI 用例</div>
        <div style="max-height:180px;overflow:auto"><table>
          <tr v-for="c in uiCases" :key="c.id">
            <td style="width:36px"><input type="checkbox" :checked="suiteEdit.ui_case_ids.includes(c.id)"
              @change="toggleList(suiteEdit.ui_case_ids, c.id, ($event.target as HTMLInputElement).checked)"></td>
            <td>{{ c.fields.title }}<span class="mut mono"> · {{ c.case_uid }}</span></td>
            <td class="mut">{{ c.fields.feature }} / {{ c.fields.story }}</td></tr>
        </table></div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveSuite">保存</button>
          <button class="btn ghost" @click="suiteEdit = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'schedules'">
      <div class="top"><h1>定时任务</h1>
        <div class="sub">点选频率和时间，自动触发套件（服务器本地时区）。</div></div>
      <div class="card"><div class="sect">定时任务</div>
        <table v-if="schedules.length">
          <tr><th>套件</th><th>cron</th><th>状态</th><th>下次执行</th><th>上次执行</th><th></th></tr>
          <tr v-for="sch in schedules" :key="sch.id">
            <td>{{ sch.suite_name }}</td><td><div>{{ describeCron(sch.cron_expr) }}</div><div class="mut mono">{{ sch.cron_expr }}</div></td>
            <td><span class="tag" :class="sch.enabled ? 'ok' : 'warn'">{{ sch.enabled ? '启用' : '停用' }}</span></td>
            <td class="mut">{{ sch.next_run_at ? sch.next_run_at.slice(0,19).replace('T',' ') : '—' }}</td>
            <td class="mut">{{ sch.last_run_at ? sch.last_run_at.slice(0,19).replace('T',' ') : '从未' }}
              <span v-if="sch.last_run_id">· 执行 #{{ sch.last_run_id }}</span></td>
            <td style="white-space:nowrap">
              <button class="chip" :disabled="!canWrite" @click="editSchedule(sch)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="toggleSchedule(sch)">{{ sch.enabled ? '停用' : '启用' }}</button>
              <button class="chip" :disabled="!canWrite" @click="deleteSchedule(sch)">删除</button></td></tr>
        </table>
        <p class="mut" v-else>暂无定时任务。</p>
        <div class="sect" style="margin-top:16px">{{ scheduleForm.id ? '编辑定时任务' : '新建定时任务' }}（点选频率和时间，不用写表达式）</div>
        <div class="form">
          <div class="field"><label>套件</label>
            <select v-model.number="scheduleForm.suite_id">
              <option :value="null">请选择套件</option>
              <option v-for="suite in suites" :key="suite.id" :value="suite.id">{{ suite.name }}</option>
            </select></div>
          <div class="field"><label>启用</label>
            <select v-model="scheduleForm.enabled"><option :value="true">启用</option>
              <option :value="false">停用</option></select></div>
          <div class="field full"><label>执行频率（点选）</label>
            <div class="toolbar" style="margin:0">
              <button v-for="m in CRON_MODES" :key="m.value" class="chip"
                :class="{ on: !cronPick.advanced && cronPick.mode === m.value }"
                @click="cronPick.mode = m.value; cronPick.advanced = false; cronPick.parseNote = ''">{{ m.label }}</button>
            </div></div>
          <template v-if="!cronPick.advanced">
            <div class="field" v-if="cronPick.mode === 'weekly'"><label>星期（可多选）</label>
              <div class="toolbar" style="margin:0">
                <button v-for="d in [1,2,3,4,5,6,0]" :key="d" class="chip"
                  :class="{ on: cronPick.weekdays.includes(d) }"
                  @click="cronPick.weekdays = cronPick.weekdays.includes(d)
                    ? cronPick.weekdays.filter((x: number) => x !== d) : [...cronPick.weekdays, d]">
                  {{ WEEKDAY_LABELS[d] }}</button>
              </div>
              <div class="help" v-if="!cronPick.weekdays.length" style="color:var(--bad)">至少选一天</div></div>
            <div class="field" v-if="cronPick.mode === 'monthly'"><label>每月几号</label>
              <select v-model.number="cronPick.monthDay">
                <option v-for="d in 31" :key="d" :value="d">{{ d }} 号</option></select></div>
            <div class="field" v-if="cronPick.mode === 'every_hours'"><label>每隔几小时</label>
              <select v-model.number="cronPick.everyHours">
                <option v-for="n in [1,2,3,4,6,8,12]" :key="n" :value="n">每隔 {{ n }} 小时</option></select></div>
            <div class="field" v-if="cronPick.mode === 'every_minutes'"><label>每隔几分钟</label>
              <select v-model.number="cronPick.everyMinutes">
                <option v-for="n in [5,10,15,30]" :key="n" :value="n">每隔 {{ n }} 分钟</option></select></div>
            <div class="field" v-if="cronPick.mode !== 'every_minutes'"><label>执行时间（时 : 分）</label>
              <div class="loctpl">
                <select v-model.number="cronPick.hour" v-if="cronPick.mode !== 'every_hours'">
                  <option v-for="h in 24" :key="h" :value="h - 1">{{ String(h - 1).padStart(2, '0') }} 时</option></select>
                <select v-model.number="cronPick.minute">
                  <option v-for="m in [0,5,10,15,20,30,45]" :key="m" :value="m">
                    {{ String(m).padStart(2, '0') }} 分</option></select>
              </div></div>
          </template>
          <div class="field full"><label>执行计划</label>
            <div style="font-size:15px;font-weight:600">{{ describeCron(scheduleForm.cron_expr) }}</div>
            <div class="help">下次执行预览：{{ cronNextPreview(scheduleForm.cron_expr) }}（按本机时间，保存后以列表为准）</div>
            <input class="mono" :value="scheduleForm.cron_expr" readonly tabindex="-1" aria-readonly="true"
              style="margin-top:6px" v-if="!cronPick.advanced">
            <div class="help" v-if="cronPick.parseNote" style="color:var(--warn)">{{ cronPick.parseNote }}</div>
            <button class="addrow" type="button" @click="cronPick.advanced = !cronPick.advanced">
              {{ cronPick.advanced ? '收起高级手写' : '高级：手写 cron 表达式' }}</button>
            <template v-if="cronPick.advanced">
              <input class="mono" v-model="scheduleForm.cron_expr"
                placeholder="分 时 日 月 周，如 0 9 * * 1-5">
              <div class="help">5 段：分 时 日 月 周。手写后点选状态不再同步；点上方频率可切回点选生成。</div>
            </template></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px">
          <button class="btn" :disabled="!canWrite || !scheduleForm.suite_id ||
            (!cronPick.advanced && cronPick.mode === 'weekly' && !cronPick.weekdays.length)"
            @click="saveSchedule">保存</button>
          <button class="btn ghost" v-if="scheduleForm.id" @click="resetScheduleForm">取消编辑</button></div>
      </div>
    </section>

    <section v-if="page === 'vars'">
      <div class="top"><h1>变量管理</h1><span class="sp"></span>
        <button class="btn" :disabled="!canWrite" @click="newVariable">＋ 新建变量</button>
        <div class="sub">注入顺序：提取变量 &gt; 环境变量（当前 {{ envName }}）&gt; 全局变量；保密变量脱敏显示，执行时用真实值。填写用例时可点「插入变量」选择。</div></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: varTab === 'global' }" @click="varTab = 'global'">全局变量</button>
        <button class="chip" :class="{ on: varTab === 'env' }" @click="varTab = 'env'">环境变量</button>
        <button class="chip" :class="{ on: varTab === 'extracted' }" @click="varTab = 'extracted'">最近提取</button>
      </div>
      <div class="card" style="padding:4px 6px" v-if="varTab !== 'extracted'"><table>
        <tr><th>变量名</th><th>值</th><th>说明</th><th>来源</th><th></th></tr>
        <tr v-for="v in variables.filter(x => (x.scope || 'global') === varTab)" :key="v.id">
          <td class="mono">{{ v.name }}</td><td class="mono mut">{{ v.value }}</td>
          <td class="mut">{{ v.description }}</td>
          <td><span class="tag" :class="v.is_secret ? 'warn' : 'ok'">{{ v.scope === 'env' ? '环境 · ' + v.env_name : '全局' }}{{ v.is_secret ? ' · secret' : '' }}</span></td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="variableEdit = { ...v }">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteVariable(v)">删除</button></td></tr>
      </table><p class="mut" v-if="!variables.filter(x => (x.scope || 'global') === varTab).length" style="padding:12px">暂无变量，点「新建变量」。</p></div>
      <div class="card" v-if="variableEdit">
        <div class="sect">{{ variableEdit.id ? '编辑变量' : '新建变量' }}</div>
        <div class="form">
          <div class="field"><label>变量名（字母/下划线开头）</label><input class="mono" v-model="variableEdit.name">
            <PickChips :options="['token', 'login_pwd', 'base_url', 'username']"
              @pick="(v: any) => variableEdit!.name = v" /></div>
          <div class="field"><label>值{{ variableEdit.is_secret ? '（****** 表示不修改）' : '' }}</label>
            <input class="mono" v-model="variableEdit.value"></div>
          <div class="field"><label>说明</label><input v-model="variableEdit.description"></div>
          <div class="field"><label>作用域</label>
            <select v-model="variableEdit.scope"><option value="global">全局变量</option>
              <option value="env">环境变量</option></select></div>
          <div class="field" v-if="variableEdit.scope === 'env'"><label>所属环境</label>
            <select v-model="variableEdit.env_name">
              <option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }}</option></select></div>
          <div class="field"><label>保密（脱敏显示）</label>
            <select v-model="variableEdit.is_secret"><option :value="false">否</option>
              <option :value="true">是</option></select></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveVariable">保存</button>
          <button class="btn ghost" @click="variableEdit = null">取消</button></div>
      </div>
      <div class="card" v-if="varTab === 'extracted'"><div class="sect">最近一次执行提取变量
        <span class="mut" v-if="latestExtracted.run_id">· 执行 #{{ latestExtracted.run_id }}
          · {{ latestExtracted.env_name }} 环境</span></div>
        <p class="mut" v-if="!latestExtracted.run_id">还没有已完成执行。</p>
        <p class="mut" v-else-if="!Object.keys(latestExtracted.variables || {}).length">
          最近一次执行没有提取变量（jsonExData/sqlExData/reExData）。</p>
        <div class="log" v-else>{{ JSON.stringify(latestExtracted.variables, null, 2) }}</div>
      </div>
    </section>

    <section v-if="page === 'mock'">
      <div class="top"><h1>Mock 规则</h1><span class="sp"></span>
        <button class="btn ghost" @click="page = 'tools'; toolTab = 'mock'">← 工具</button>
        <button class="btn" :disabled="!canWrite" @click="newMockRule">＋ 新建规则</button>
        <div class="sub">模拟服务：请求 /mock/路径 按规则返回（路径里 {参数} 匹配一段，* 通配）。用例选「走模拟服务」并在环境里点「内建」即指向本服务。</div></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>名称</th><th>方法</th><th>路径</th><th>状态码</th><th>响应体</th><th>启用</th><th></th></tr>
        <tr v-for="r in mockRules" :key="r.id">
          <td>{{ r.name || '—' }}</td><td><span class="tag">{{ r.method }}</span></td>
          <td class="mono">/mock{{ r.path }}</td><td class="mut">{{ r.status_code }}</td>
          <td class="mono mut" style="max-width:320px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{ r.body }}</td>
          <td><span class="tag" :class="r.enabled ? 'ok' : 'warn'">{{ r.enabled ? '启用' : '停用' }}</span></td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="editMockRule(r)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteMockRule(r)">删除</button></td></tr>
      </table><p class="mut" v-if="!mockRules.length" style="padding:12px">暂无 Mock 规则。</p></div>
      <div class="card" v-if="mockEdit">
        <div class="sect">{{ mockEdit.id ? '编辑规则' : '新建规则' }}</div>
        <div class="form">
          <div class="field"><label>名称</label><input v-model="mockEdit.name"></div>
          <div class="field"><label>方法</label>
            <select v-model="mockEdit.method"><option>GET</option><option>POST</option>
              <option>PUT</option><option>DELETE</option><option>PATCH</option><option>ANY</option></select></div>
          <div class="field"><label>路径（如 /user/{id}、/order/*）</label>
            <input class="mono" v-model="mockEdit.path">
            <PickChips :options="['/user/{id}', '/order/*', '/auth/login']" @pick="(v: any) => mockEdit!.path = v" /></div>
          <div class="field"><label>状态码</label><input type="number" v-model.number="mockEdit.status_code">
            <PickChips :options="[200, 201, 400, 401, 404, 500].map((n: number) => ({ label: String(n), value: n }))"
              @pick="(v: any) => mockEdit!.status_code = v" /></div>
          <div class="field"><label>延迟毫秒（0~5000，0 不延迟）</label>
            <input type="number" v-model.number="mockEdit.delay_ms">
            <PickChips :options="[{label:'无延迟',value:0},{label:'100ms',value:100},{label:'500ms',value:500},{label:'1 秒',value:1000}]"
              @pick="(v: any) => mockEdit!.delay_ms = v" /></div>
          <div class="field"><label>启用</label>
            <select v-model="mockEdit.enabled"><option :value="true">启用</option>
              <option :value="false">停用</option></select></div>
          <div class="field full"><label>响应头（点选模板或填 JSON）</label>
            <textarea class="mono" rows="2" v-model="mockEdit.headers_text"></textarea>
            <PickChips :options="MOCK_HEADER_PICKS"
              @pick="(v: any) => mockEdit!.headers_text = v" /></div>
          <div class="field full"><label>响应体（点选模板或填 JSON/纯文本）</label>
            <textarea class="mono" rows="4" v-model="mockEdit.body"></textarea>
            <PickChips :options="MOCK_BODY_PICKS"
              @pick="(v: any) => mockEdit!.body = v" /></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveMockRule">保存</button>
          <button class="btn ghost" @click="mockEdit = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'logs'">
      <div class="top"><h1>操作日志</h1>
        <div class="sub">当前项目内用例/环境/套件等增删改记录（含操作人），最近 100 条。</div></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: !logFilter }" @click="logFilter = ''; loadLogs()">全部</button>
        <button class="chip" v-for="t in [['api_case','接口用例'],['ui_case','UI用例'],['environment','环境'],['suite','套件'],['schedule','定时'],['variable','变量'],['keyword','关键字'],['assertion_method','断言方式'],['assertion_template','多重断言组合'],['case_template','用例模板'],['mock_rule','Mock'],['project','项目'],['project_member','成员']]"
          :key="t[0]" :class="{ on: logFilter === t[0] }"
          @click="logFilter = t[0]; loadLogs()">{{ t[1] }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>时间</th><th>对象</th><th>名称</th><th>操作</th><th>详情</th><th>操作人</th></tr>
        <tr v-for="log in pagedLogs.rows" :key="log.id">
          <td class="mut">{{ log.created_at?.slice(0,19).replace('T',' ') }}</td>
          <td class="mut">{{ log.entity_type }}</td><td>{{ log.entity_name }}</td>
          <td><span class="tag">{{ log.action }}</span></td>
          <td class="mut">{{ log.detail }}</td><td class="mut">{{ log.actor || '—' }}</td></tr>
      </table><div class="empty" v-if="!opLogs.length">暂无操作记录
        <button class="chip" @click="logFilter = ''; loadLogs()">查看全部</button></div>
      <div class="pager" v-if="pagedLogs.total">
        <span class="mut">共 {{ pagedLogs.total }} 条 · 第 {{ pagedLogs.cur }} / {{ pagedLogs.totalPages }} 页</span>
        <button class="chip" :disabled="pagedLogs.cur <= 1" @click="logPage = pagedLogs.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedLogs.cur >= pagedLogs.totalPages" @click="logPage = pagedLogs.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
    </section>

    <section v-if="page === 'users'">
      <div class="top"><h1>用户与成员</h1>
        <div class="sub">全局角色：管理员（全部+用户管理）、编辑者（用例/环境/执行）、仅查看（查看+导出）。非全局管理员只能访问加入的项目，权限以项目内角色为准。</div></div>
      <div class="card"><div class="sect">当前项目：{{ currentProject?.name }}
        <span class="tag">{{ ({admin:'管理员',editor:'编辑者',readonly:'仅查看'} as AnyObj)[myRole] }}</span></div>
        <table v-if="members.length">
          <tr><th>成员</th><th>项目角色</th><th>全局角色</th><th></th></tr>
          <tr v-for="m in members" :key="m.id">
            <td>{{ m.username }}</td>
            <td>{{ ({admin:'管理员',editor:'编辑者',readonly:'仅查看'} as AnyObj)[m.role] }}</td>
            <td class="mut">{{ ({admin:'管理员',editor:'编辑者',readonly:'仅查看'} as AnyObj)[m.global_role] }}</td>
            <td><button class="chip" :disabled="myRole !== 'admin'" @click="removeMember(m)">移出项目</button></td></tr>
        </table>
        <p class="mut" v-else>暂无成员记录（全局管理员默认可访问全部项目）。</p>
        <div class="form" style="margin-top:14px" v-if="isGlobalAdmin">
          <div class="field"><label>添加/更新成员</label>
            <select v-model.number="memberForm.user_id"><option :value="null">请选择用户</option>
              <option v-for="u in users" :key="u.id" :value="u.id">{{ u.username }}</option></select></div>
          <div class="field"><label>项目角色</label>
            <select v-model="memberForm.role"><option value="admin">管理员</option>
              <option value="editor">编辑者</option><option value="readonly">仅查看</option></select></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px" v-if="isGlobalAdmin">
          <button class="btn" :disabled="!memberForm.user_id" @click="addMember">保存</button>
          <button class="btn ghost" @click="deleteProject">删除当前项目</button></div>
        <p class="mut" v-else style="margin-top:10px">成员维护需项目管理员或全局管理员操作。</p>
      </div>
      <div class="card"><div class="sect">新建项目</div>
        <div class="form">
          <div class="field"><label>项目名</label><input v-model="projectForm.name"></div>
          <div class="field"><label>说明</label><input v-model="projectForm.description"></div>
        </div>
        <div style="margin-top:12px"><button class="btn" :disabled="currentUser?.role === 'readonly'"
          @click="createProject">创建并切换</button>
          <span class="mut"> 创建者自动成为该项目管理员；用例/环境/套件按项目隔离。</span></div>
      </div>
      <div class="card" v-if="isGlobalAdmin"><div class="sect">用户管理（管理员）</div>
        <table>
          <tr><th>用户名</th><th>全局角色</th><th>状态</th><th>创建时间</th><th></th></tr>
          <tr v-for="u in users" :key="u.id">
            <td>{{ u.username }}<span class="mut" v-if="u.is_superuser"> · 超级用户</span></td>
            <td><select :value="u.role" @change="updateUser(u, { role: ($event.target as HTMLSelectElement).value })">
              <option value="admin">管理员</option><option value="editor">编辑者</option>
              <option value="readonly">仅查看</option></select></td>
            <td><span class="tag" :class="u.is_active ? 'ok' : 'warn'">{{ u.is_active ? '启用' : '停用' }}</span></td>
            <td class="mut">{{ u.date_joined?.slice(0,10) }}</td>
            <td style="white-space:nowrap">
              <button class="chip" @click="updateUser(u, { is_active: !u.is_active })">{{ u.is_active ? '停用' : '启用' }}</button>
              <button class="chip" @click="resetUserPassword(u)">重置密码</button>
              <button class="chip" @click="deleteUser(u)">删除</button></td></tr>
        </table>
        <div class="form" style="margin-top:14px">
          <div class="field"><label>用户名</label><input v-model="userForm.username"></div>
          <div class="field"><label>初始密码（至少 6 位）</label><input type="password" v-model="userForm.password"></div>
          <div class="field"><label>全局角色</label>
            <select v-model="userForm.role"><option value="admin">管理员</option>
              <option value="editor">编辑者</option><option value="readonly">仅查看</option></select></div>
          <div class="field"><label>邮箱（可选）</label><input v-model="userForm.email"></div>
        </div>
        <div style="margin-top:12px"><button class="btn" @click="createUser">创建用户</button>
          <span class="mut"> 创建后到上方把用户加入项目并分配项目角色。</span></div>
      </div>
      <p class="mut" v-else>用户管理仅管理员可见；你可查看当前项目成员与新建项目。</p>
    </section>

    <section v-if="page === 'tools'">
      <div class="top"><h1>工具</h1>
        <div class="sub">按分类分页，一页只干一件事：通知 / Mock / Redis / 模板下载。</div></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: toolTab === 'notify' }" @click="toolTab = 'notify'">通知</button>
        <button class="chip" :class="{ on: toolTab === 'mock' }" @click="page = 'mock'">Mock</button>
        <button class="chip" :class="{ on: toolTab === 'redis' }" @click="toolTab = 'redis'">Redis</button>
        <button class="chip" :class="{ on: toolTab === 'templates' }" @click="toolTab = 'templates'">模板下载</button>
      </div>
      <div class="card c2card" v-if="false">
        <div class="c2group">工具配置<span class="c2line"></span></div>
        <div class="c2item">
          <div class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.bell" /></svg></div>
          <div class="c2grow"><span class="c2name">通知 · 钉钉/企微/邮件</span>
            <div class="c2meta">webhook 脱敏 · 执行完自动发送</div></div>
          <button class="c2icon edit" title="编辑" @click="toolOpen = toolTab === 'notify' ? '' : 'notify'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon chev" @click="toolOpen = toolTab === 'notify' ? '' : 'notify'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
        <div class="c2item">
          <div class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.cube" /></svg></div>
          <div class="c2grow"><span class="c2name">Mock 规则</span>
            <div class="c2meta">内置 /mock/{path} · 规则增删改（{{ mockRules.length }} 条）</div></div>
          <button class="c2icon edit" title="编辑" @click="page = 'mock'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon chev" @click="page = 'mock'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
        <div class="c2item">
          <div class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.bolt" /></svg></div>
          <div class="c2grow"><span class="c2name">Redis 工具</span>
            <div class="c2meta">连接配置 · 测试连接 · key 查看</div></div>
          <button class="c2icon edit" title="编辑" @click="toolOpen = toolTab === 'redis' ? '' : 'redis'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon chev" @click="toolOpen = toolTab === 'redis' ? '' : 'redis'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
        <div class="c2item">
          <div class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.code" /></svg></div>
          <div class="c2grow"><span class="c2name">UI 关键字 · {{ keywordTotal }}</span>
            <div class="c2meta">操作/断言/业务分组 · Excel 模板下载</div></div>
          <button class="c2icon chev" @click="toolOpen = toolTab === 'templates' ? '' : 'keywords'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
      </div>
      <div class="card" v-if="notify && toolTab === 'notify'"><div class="sect">通知管理（执行完成后自动发送汇总）</div>
        <p class="mut" style="margin-bottom:12px">钉钉 / 企业微信机器人地址 与邮件通知。密钥只存平台配置，接口返回脱敏（****** 表示不修改，清空表示删除）；发送失败会如实记录在执行详情的通知记录里。</p>
        <div class="sect" style="font-size:13.5px">钉钉
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.dingtalk_enabled"> 启用</label></div>
        <div class="form">
          <div class="field full"><label>钉钉机器人地址</label><input class="mono" v-model="notify.dingtalk_webhook" placeholder="https://oapi.dingtalk.com/robot/send?access_token=..."></div>
          <div class="field"><label>加签密钥（机器人安全设置选「加签」时填）</label><input type="password" v-model="notify.dingtalk_secret"></div>
        </div>
        <div class="sect" style="font-size:13.5px;margin-top:16px">企业微信
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.wechat_enabled"> 启用</label></div>
        <div class="form">
          <div class="field full"><label>企业微信机器人地址</label><input class="mono" v-model="notify.wechat_webhook" placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."></div>
        </div>
        <div class="sect" style="font-size:13.5px;margin-top:16px">邮件通知
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.email_enabled"> 启用</label></div>
        <div class="form">
          <div class="field"><label>邮件服务器主机</label><input class="mono" v-model="notify.smtp_host" placeholder="smtp.qq.com">
            <PickChips :options="['smtp.qq.com', 'smtp.163.com', 'smtp.gmail.com', 'smtp.exmail.qq.com']"
              @pick="(v: any) => notify!.smtp_host = v" /></div>
          <div class="field"><label>邮件服务器端口</label><input type="number" v-model.number="notify.smtp_port">
            <PickChips :options="[{label:'SSL 465',value:465},{label:'STARTTLS 587',value:587},{label:'25',value:25}]"
              @pick="(v: any) => notify!.smtp_port = v" /></div>
          <div class="field"><label>邮件账号</label><input v-model="notify.smtp_user"></div>
          <div class="field"><label>邮件密码 / 授权码</label><input type="password" v-model="notify.smtp_password"></div>
          <div class="field"><label>加密方式</label>
            <select v-model="notify.smtp_use_ssl"><option :value="true">SSL（常用 465 端口）</option><option :value="false">非 SSL（可勾 STARTTLS）</option></select></div>
          <div class="field"><label>加密连接（STARTTLS，非 SSL 时）</label>
            <select v-model="notify.smtp_use_tls"><option :value="true">启用</option><option :value="false">不启用</option></select></div>
          <div class="field"><label>发件人（留空用 邮件账号）</label><input v-model="notify.email_from"></div>
          <div class="field"><label>收件人（多个用逗号分隔）</label><input v-model="notify.email_recipients"></div>
          <div class="field full"><label>报告链接（通知里附带，可留空）</label><input class="mono" v-model="notify.report_link" placeholder="https://..."></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn" @click="saveNotify">保存</button>
          <button class="btn ghost" :disabled="notifyBusy" @click="testNotify()">发送测试消息（全部已启用）</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('dingtalk')">测钉钉</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('wechat')">测企业微信</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('email')">测邮件</button>
        </div>
        <p class="mut" v-if="notifyMsg" style="margin-top:8px">{{ notifyMsg }}</p>
      </div>
      <div class="card" v-if="toolTab === 'templates'"><div class="sect">Excel 模板下载</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn ghost" @click="download('/api/template/api', 'api_template.xlsx')">接口用例模板（22 列）</button>
          <button class="btn ghost" @click="download('/api/template/ui', 'ui_template.xlsx')">UI 用例模板（12 列）</button></div>
        <p class="mut" style="margin-top:8px">模板含中文表头行与字段名行，填好后在用例页「导入用例」即可。</p></div>
      <div class="card" v-if="redisCfg && toolTab === 'redis'"><div class="sect">Redis 工具</div>
        <p class="mut" style="margin-bottom:12px">连接配置与简单 key 查看（SCAN 匹配，上限 50 条展示）。配置保存需管理员，密码脱敏。</p>
        <div class="form">
          <div class="field"><label>主机</label><input class="mono" v-model="redisCfg.redis_host" placeholder="127.0.0.1">
            <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => redisCfg!.redis_host = v" /></div>
          <div class="field"><label>端口</label><input type="number" v-model.number="redisCfg.redis_port">
            <PickChips :options="[{label:'默认 6379',value:6379}]" @pick="(v: any) => redisCfg!.redis_port = v" /></div>
          <div class="field"><label>数据库编号（默认 0）</label><input type="number" v-model.number="redisCfg.redis_db">
            <PickChips :options="[0,1,2,3].map((n: number) => ({ label: 'DB ' + n, value: n }))"
              @pick="(v: any) => redisCfg!.redis_db = v" /></div>
          <div class="field"><label>用户名（可选）</label><input v-model="redisCfg.redis_username"></div>
          <div class="field"><label>密码（****** 表示不修改）</label>
            <input type="password" v-model="redisCfg.redis_password"></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn" :disabled="!isGlobalAdmin" @click="saveRedis">保存</button>
          <button class="btn ghost" @click="testRedis">测试连接</button>
          <input class="search" style="flex:none;width:200px" v-model="redisPattern" placeholder="键名模式，如 user:*" @keyup.enter="searchRedisKeys" @keyup.esc="redisPattern = '*'">
          <button class="chip" @click="searchRedisKeys">查看 key</button>
        </div>
        <p class="mut" v-if="redisMsg" style="margin-top:8px">{{ redisMsg }}</p>
        <table v-if="redisKeys.length" style="margin-top:10px">
          <tr><th>key</th><th>类型</th><th>TTL</th><th>值预览</th></tr>
          <tr v-for="k in redisKeys" :key="k.key">
            <td class="mono">{{ k.key }}</td><td class="mut">{{ k.type }}</td>
            <td class="mut">{{ k.ttl }}</td><td class="mono mut">{{ k.value_preview }}</td></tr>
        </table>
      </div>
    </section>
    <section v-if="page === 'keywords'">
      <div class="top"><h1>关键字</h1><span class="sp"></span>
        <button class="btn ghost" :disabled="!canWrite" @click="restoreKeyword">恢复最近删除</button>
        <button class="btn" :disabled="!canWrite" @click="newKeyword">＋ 新增关键字</button>
        <div class="sub">全部可增删改查，不分内置/自定义；删除/改名前查引用并提示影响用例编号+名称+步号。业务关键字可编排已有步骤组合，执行/导出时展开。</div></div>
      <div class="toolbar"><span class="searchwrap"><input class="search" v-model="keywordQueryInput" placeholder="搜索关键字，如 login / 点击（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('kw')" @keyup.esc="searchClear('kw')"><button v-if="keywordQueryInput" class="searchclear" title="清空" @click="searchClear('kw')">×</button></span>
        <button class="chip" :class="{ on: !keywordCategory }" @click="keywordCategory = ''">全部 {{ keywords.length }}</button>
        <button v-for="c in ['操作','断言','业务']" :key="c" class="chip"
          :class="{ on: keywordCategory === c }" @click="keywordCategory = c">
          {{ c }} {{ keywords.filter(k => k.category === c).length }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>关键字</th><th>分类</th><th>说明</th><th>引用</th><th></th></tr>
        <tr v-for="k in pagedKeywords.rows" :key="k.id">
          <td class="mono"><b>{{ k.name }}</b><span class="mut" v-if="k.steps?.length"> · 组合 {{ k.steps.length }} 步</span></td>
          <td><span class="tag">{{ k.category }}</span></td>
          <td class="mut">{{ k.description }}</td>
          <td class="mut">被 {{ k.ref_case_count }} 条用例引用</td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="editKeyword(k)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteKeyword(k)">删除</button></td></tr>
      </table><div class="empty" v-if="!filteredKeywords.length">没有符合条件的关键字
        <button class="chip" @click="clearFilters('kw')">清除筛选</button>
        <button class="chip" :disabled="!canWrite" @click="newKeyword">＋ 新增关键字</button></div>
      <div class="pager" v-if="pagedKeywords.total">
        <span class="mut">共 {{ pagedKeywords.total }} 条 · 第 {{ pagedKeywords.cur }} / {{ pagedKeywords.totalPages }} 页</span>
        <button class="chip" :disabled="pagedKeywords.cur <= 1" @click="kwPage = pagedKeywords.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedKeywords.cur >= pagedKeywords.totalPages" @click="kwPage = pagedKeywords.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
      <div class="card" v-if="keywordEdit">
        <div class="sect">{{ keywordEdit.id ? '编辑关键字' : '新增关键字' }}</div>
        <div class="form">
          <div class="field"><label>关键字名称</label><input class="mono" v-model="keywordEdit.name">
            <div class="help">改名会提示影响用例，并可同步更新引用</div></div>
          <div class="field"><label>分类</label>
            <select v-model="keywordEdit.category"><option>操作</option><option>断言</option><option>业务</option></select></div>
          <div class="field full"><label>中文说明（填写用例时下拉显示）</label>
            <input v-model="keywordEdit.description"></div>
        </div>
        <div class="sect" style="margin-top:16px">业务组合步骤（可选；填了即为组合关键字，执行/导出展开）</div>
        <div v-for="(st, i) in keywordEdit.steps" :key="i" class="extractrow">
          <div class="kvrow assert">
            <div><label>步骤名称</label><input v-model="st.step_name" list="step-name-suggest"></div>
            <div><label>关键字</label>
              <select v-model="st.keyword"><option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option></select></div>
            <button class="xbtn" @click="keywordEdit.steps.splice(i, 1)">×</button>
          </div>
          <div class="form" style="margin-top:8px">
            <LocatorTpl v-if="stepNeeds(st.keyword).by" :target="st" />
            <div class="field" v-if="stepNeeds(st.keyword).by"><label>定位方式</label>
              <select v-model="st.by"><option value="">— 请选择 —</option><option v-for="b in BY_OPTIONS" :key="b">{{ b }}</option></select>
              <div class="help">{{ locatorGuide(st.by).help }}</div></div>
            <div class="field" v-if="stepNeeds(st.keyword).value">
              <label>{{ stepLocatorTitle(st.keyword) }}</label>
              <input class="mono" v-model="st.value" :placeholder="'例：' + locatorGuide(st.by).example"></div>
            <div class="field" v-if="stepNeeds(st.keyword).data">
              <label>{{ stepDataGuide(st.keyword).title }}</label>
              <input class="mono" v-model="st.data" :placeholder="'例：' + stepDataGuide(st.keyword).example">
              <PickChips :options="stepDataPicks(st.keyword)" @pick="(v: any) => st.data = v" />
              <div class="help">{{ stepDataGuide(st.keyword).help }}</div></div>
            <p class="mut" v-if="stepUnusedNote(st.keyword)">{{ stepUnusedNote(st.keyword) }}</p>
          </div>
        </div>
        <button class="addrow" @click="keywordEdit.steps.push({ step_name: '', keyword: 'click', by: 'xpath', value: '', data: '', index: null })">＋ 加组合步</button>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveKeyword">保存</button>
          <button class="btn ghost" @click="keywordEdit = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'caseTemplates'">
      <div class="top"><h1>用例模板</h1><span class="sp"></span>
        <button class="btn ghost" :disabled="!canWrite" @click="newCaseTemplate('ui')">＋ UI 模板</button>
        <button class="btn" :disabled="!canWrite" @click="newCaseTemplate('api')">＋ 接口模板</button>
        <div class="sub">预置登录/查询/新增可改可删；新增用例第一步套用预填，套用后脱钩，改模板不回写已建用例。也可在用例列表「存模板」。</div></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>模板</th><th>类型</th><th>预填</th><th>套用</th><th></th></tr>
        <tr v-for="t in caseTemplates" :key="t.id">
          <td><b>{{ t.name }}</b><div class="mut">{{ t.description }}</div></td>
          <td><span class="tag">{{ t.kind === 'ui' ? 'UI' : '接口' }}</span></td>
          <td class="mut mono">{{ t.kind === 'ui' ? (t.steps?.length || 0) + ' 步骨架' :
            ((t.fields.method || '') + ' ' + (t.fields.path || '')) }}</td>
          <td class="mut">{{ t.used_count }} 次 · {{ t.ref_case_count }} 条用例</td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="caseTemplateEdit = JSON.parse(JSON.stringify(t))">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteTemplate('case', t)">删除</button></td></tr>
      </table><p class="mut" v-if="!caseTemplates.length" style="padding:12px">暂无用例模板。</p></div>
      <div class="card" v-if="caseTemplateEdit">
        <div class="sect">{{ caseTemplateEdit.id ? '编辑用例模板' : '新增用例模板' }}</div>
        <div class="form">
          <div class="field"><label>模板名称</label><input v-model="caseTemplateEdit.name"></div>
          <div class="field"><label>类型</label>
            <div class="toolbar" style="margin:0">
              <button class="chip kind-api" :class="{ on: caseTemplateEdit.kind === 'api' }" @click="caseTemplateEdit.kind = 'api'">接口</button>
              <button class="chip kind-ui" :class="{ on: caseTemplateEdit.kind === 'ui' }" @click="caseTemplateEdit.kind = 'ui'">UI</button>
            </div></div>
          <div class="field full"><label>说明</label><input v-model="caseTemplateEdit.description"></div>
          <template v-if="caseTemplateEdit.kind === 'api'">
            <div class="field"><label>预填请求方式</label>
              <select v-model="caseTemplateEdit.fields.method"><option>get</option><option>post</option>
                <option>put</option><option>delete</option><option>patch</option></select></div>
            <div class="field"><label>预填接口地址</label><input class="mono" v-model="caseTemplateEdit.fields.path" list="api-path-suggest"></div>
            <div class="field"><label>预填模块</label>
              <ComboBox v-model="caseTemplateEdit.fields.feature" :options="allFeatures" noun="模块" /></div>
            <div class="field"><label>预填场景</label>
              <ComboBox v-model="caseTemplateEdit.fields.story" :options="allStories" noun="场景" /></div>
            <div class="field full"><label>预填断言（点选，不用写字典）</label>
              <input class="mono" v-model="caseTemplateEdit.fields.check" readonly tabindex="-1" aria-readonly="true" placeholder="点下方选项填入">
              <PickChips :options="[{label:'code=200',value:'{\'code\': 200}'},{label:'状态码+code',value:'{\'status_code\': 200, \'code\': 200}'}]"
                @pick="(v: any) => caseTemplateEdit!.fields.check = v" /></div>
            <div class="field full"><label>预填提取（点选，不用写字典）</label>
              <input class="mono" v-model="caseTemplateEdit.fields.jsonExData" readonly tabindex="-1" aria-readonly="true" placeholder="点下方选项填入">
              <PickChips :options="[{label:'提取 token',value:'{\'token\': \'token\'}'},{label:'提取 id',value:'{\'id\': \'id\'}'}]"
                @pick="(v: any) => caseTemplateEdit!.fields.jsonExData = v" /></div>
          </template>
          <template v-else>
            <div class="field"><label>预填模块</label>
              <ComboBox v-model="caseTemplateEdit.fields.feature" :options="allFeatures" noun="模块" /></div>
            <div class="field"><label>预填场景</label>
              <ComboBox v-model="caseTemplateEdit.fields.story" :options="allStories" noun="场景" /></div>
          </template>
        </div>
        <template v-if="caseTemplateEdit.kind === 'ui'">
          <div class="sect" style="margin-top:16px">步骤骨架</div>
          <div v-for="(st, i) in caseTemplateEdit.steps" :key="i" class="extractrow">
            <div class="kvrow assert">
              <div><label>步骤名称</label><input v-model="st.fields.step_name" list="step-name-suggest"></div>
              <div><label>关键字</label>
                <select v-model="st.fields.keyword"><option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option></select></div>
              <button class="xbtn" @click="caseTemplateEdit.steps.splice(i, 1)">×</button>
            </div>
            <div class="form" style="margin-top:8px">
              <LocatorTpl v-if="stepNeeds(st.fields.keyword).by" :target="st.fields" />
              <div class="field" v-if="stepNeeds(st.fields.keyword).by"><label>定位方式</label>
                <select v-model="st.fields.by"><option value="">— 请选择 —</option><option v-for="b in BY_OPTIONS" :key="b">{{ b }}</option></select>
                <div class="help">{{ locatorGuide(st.fields.by).help }}</div></div>
              <div class="field" v-if="stepNeeds(st.fields.keyword).value">
                <label>{{ stepLocatorTitle(st.fields.keyword) }}</label>
                <input class="mono" v-model="st.fields.value"
                  :placeholder="'例：' + locatorGuide(st.fields.by).example"></div>
              <div class="field" v-if="stepNeeds(st.fields.keyword).data">
                <label>{{ stepDataGuide(st.fields.keyword).title }}</label>
                <input class="mono" v-model="st.fields.data"
                  :placeholder="'例：' + stepDataGuide(st.fields.keyword).example">
                <PickChips :options="stepDataPicks(st.fields.keyword)"
                  @pick="(v: any) => st.fields.data = v" />
                <div class="help">{{ stepDataGuide(st.fields.keyword).help }}</div></div>
              <p class="mut" v-if="stepUnusedNote(st.fields.keyword)">{{ stepUnusedNote(st.fields.keyword) }}</p>
            </div>
          </div>
          <button class="addrow" @click="caseTemplateEdit.steps.push({ fields: { step_num: caseTemplateEdit.steps.length + 1, step_name: '', keyword: 'click', by: 'xpath', value: '', data: '', index: null } })">＋ 加一步</button>
        </template>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveCaseTemplate">保存</button>
          <button class="btn ghost" @click="caseTemplateEdit = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'backup'">
      <div class="top"><h1>备份恢复</h1>
        <div class="sub">项目 JSON 备份/恢复与账号密码，一页只干系统维护。</div></div>
      <div class="card"><div class="sect">平台数据备份 / 恢复</div>
        <p class="mut" style="margin-bottom:12px">导出当前项目 JSON 备份（用例含原始单元格层、环境/变量密钥脱敏、套件/变量/Mock/定时/成员）；恢复可选新建项目或覆盖同名项目（覆盖需管理员）。</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn ghost" @click="download(`/api/backup/export?project_id=${currentProjectId}`, 'platform_backup.json')">导出当前项目备份</button>
          <select class="envsel" v-model="backupMode">
            <option value="create_new">恢复为新项目</option>
            <option value="overwrite">覆盖同名项目（管理员）</option></select>
          <label class="btn ghost" style="cursor:pointer">选择备份文件恢复
            <input type="file" accept=".json" style="display:none" @change="onBackupFile"></label>
        </div>
        <div v-if="backupResult" style="margin-top:10px">
          <p class="mut" v-for="(r, i) in backupResult.restored" :key="i">
            已恢复项目「{{ r.name }}」：接口 {{ r.api_cases }} 条 · UI {{ r.ui_cases }} 条</p>
          <p class="mut" v-for="(w, i) in backupResult.warnings" :key="'w'+i"
            style="color:var(--warn)">⚠ {{ w }}</p>
        </div>
      </div>
      <div class="card"><div class="sect">修改密码</div>
        <div class="form">
          <div class="field"><label>原密码</label><input type="password" v-model="pwdForm.old_password"></div>
          <div class="field"><label>新密码（至少 6 位）</label><input type="password" v-model="pwdForm.new_password"></div>
        </div>
        <div style="margin-top:12px"><button class="btn" @click="changePassword">修改密码</button>
          <span class="mut"> 修改后其他设备登录失效。</span></div>
      </div>
      <div class="card"><div class="sect">其他工具</div>
        <table>
          <tr><td>Mock 服务</td><td><span class="tag ok">已实现</span>
            <span class="mut"> 「Mock」页维护规则，/mock/{path} 按规则返回；is_mock 用例 mock_url 填 builtin</span></td></tr>
          <tr><td>Allure 报告</td><td><span class="tag ok">已接</span>
            <span class="mut"> 执行生成 allure-results；装 allure CLI 后报告页可生成 Allure 报告与离线单文件（--single-file），未装时降级平台单文件并标注</span></td></tr>
          <tr><td>定时任务</td><td><span class="tag ok">已实现</span>
            <span class="mut"> 「套件/定时」页 cron 定时触发套件</span></td></tr>
        </table></div>
    </section>
  </div>

  <div class="mask" v-if="impactModal" @click.self="impactModal = null">
    <div class="modal">
      <h3 style="font-size:17px">{{ impactModal.title }}</h3>
      <div class="impactbox">
        共影响 <b>{{ impactModal.impact.total_cases }} 条用例</b>
        <template v-if="impactModal.impact.total_steps">、{{ impactModal.impact.total_steps }} 个步骤</template>，
        涉及 {{ impactModal.impact.module_count }} 个模块。
        <div class="mut" style="margin-top:4px">
          影响最多：{{ impactModal.impact.modules.slice(0, 3)
            .map((m: AnyObj) => m.feature + ' ' + m.case_count + ' 条').join(' · ') || '无' }}</div>
      </div>
      <template v-if="impactModal.impact.tier === 'full'">
        <ul class="impactlist">
          <li v-for="r in impactModal.impact.refs" :key="r.case_uid">
            <span class="mono">{{ r.case_uid }}</span> {{ r.title }}
            <span class="mut" v-if="r.steps?.length">（第 {{ r.steps.join('、') }} 步）</span></li>
        </ul>
      </template>
      <template v-else-if="impactModal.impact.tier === 'fold'">
        <div class="toolbar" style="margin-top:10px">
          <span class="searchwrap"><input class="search" v-model="impactSearchInput" placeholder="按编号/名称过滤（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('impact')" @keyup.esc="searchClear('impact')"><button v-if="impactSearchInput" class="searchclear" title="清空" @click="searchClear('impact')">×</button></span>
          <button class="chip" @click="copyImpactList(impactModal.impact.refs)">复制影响清单</button>
        </div>
        <details v-for="(g, gi) in impactGroups(impactModal.impact)" :key="g.feature"
          :open="gi === 0" class="impactgroup">
          <summary>{{ g.feature }} · {{ g.refs.length }} 条用例</summary>
          <ul class="impactlist">
            <li v-for="r in g.refs.filter((x: AnyObj) => !impactSearch ||
                  x.case_uid.includes(impactSearch) || x.title.includes(impactSearch)).slice(0, 10)"
              :key="r.case_uid">
              <span class="mono">{{ r.case_uid }}</span> {{ r.title }}
              <span class="mut" v-if="r.steps?.length">（第 {{ r.steps.join('、') }} 步）</span></li>
          </ul>
          <p class="mut" v-if="g.refs.length > 10">仅显示前 10 条，其余 {{ g.refs.length - 10 }} 条见复制清单</p>
        </details>
      </template>
      <template v-else>
        <p class="mut" style="margin-top:10px">影响超过 50 条，全量清单分页查看（每页 50 条）：</p>
        <div class="toolbar" style="margin-top:8px">
          <span class="searchwrap"><input class="search" v-model="impactSearchInput" placeholder="搜索编号/名称（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('impact')" @keyup.esc="searchClear('impact')"><button v-if="impactSearchInput" class="searchclear" title="清空" @click="searchClear('impact')">×</button></span>
          <button class="chip" @click="loadImpactPage(1)">搜索</button>
          <button class="chip" @click="download(impactModal.listPath + '?export=csv', 'impact.csv')">导出清单 CSV</button>
        </div>
        <table v-if="impactPage"><tr><th>编号</th><th>名称</th><th>模块</th><th>步号</th></tr>
          <tr v-for="r in impactPage.refs" :key="r.case_uid">
            <td class="mono">{{ r.case_uid }}</td><td>{{ r.title }}</td>
            <td class="mut">{{ r.feature }}</td>
            <td class="mut">{{ (r.steps || []).join('、') }}</td></tr>
        </table>
        <div class="toolbar" style="margin-top:8px" v-if="impactPage">
          <button class="chip" :disabled="impactPage.page <= 1"
            @click="loadImpactPage(impactPage.page - 1)">上一页</button>
          <span class="mut">第 {{ impactPage.page }} 页 · 共 {{ impactPage.total }} 条</span>
          <button class="chip" :disabled="impactPage.page * impactPage.page_size >= impactPage.total"
            @click="loadImpactPage(impactPage.page + 1)">下一页</button>
        </div>
        <label class="mut" style="display:block;margin-top:10px">
          <input type="checkbox" v-model="impactChecked"> 我已查看影响清单，确认继续</label>
      </template>
      <label class="mut" v-if="impactModal.impact.tier === 'fold' && impactModal.impact.total_cases > 10"
        style="display:block;margin-top:10px">
        <input type="checkbox" v-model="impactChecked"> 我已确认影响清单</label>
      <div style="margin-top:16px;display:flex;gap:8px;justify-content:flex-end">
        <button class="btn ghost" @click="impactModal = null">取消</button>
        <button class="btn danger" :disabled="impactModal.impact.total_cases > 10 && !impactChecked"
          @click="confirmImpact">{{ impactModal.confirmLabel }}</button>
      </div>
    </div>
  </div>

  <div class="mask" v-if="varPickerTarget" @click.self="varPickerTarget = null">
    <div class="modal">
      <h3 style="font-size:17px">插入变量</h3>
      <p class="mut" style="margin-top:6px">点选插入双花括号引用；绿色有值（悬浮看值与来源），无值变量先去变量管理新建或执行提取用例。</p>
      <table style="margin-top:10px"><tr><th>变量</th><th>当前值</th><th>来源</th></tr>
        <tr v-for="(v, name) in varPool" :key="name" class="clickable" @click="pickVariable(String(name))">
          <td><span class="varchip has" :title="varChipTitle(String(name))">{{ varLabel(name) }}</span></td>
          <td class="mono mut">{{ v.value }}</td><td class="mut">{{ v.source }}</td></tr>
      </table>
      <p class="mut" v-if="!Object.keys(varPool).length" style="margin-top:10px">
        变量池为空：先在「数据-变量管理」新建全局/环境变量，或执行带提取的用例。</p>
      <div style="margin-top:16px;display:flex;gap:8px;justify-content:flex-end">
        <button class="btn ghost" @click="varPickerTarget = null">关闭</button></div>
    </div>
  </div>

  <div class="mask" v-if="showImport" @click.self="showImport = false">
    <div class="modal">
      <h3 style="font-size:17px">导入用例</h3>
      <p class="mut" style="margin-top:6px">自动识别接口（22 列）与 UI（12 列）两种格式；字段、类型、Sheet 与行序无损保留。</p>
      <div class="field" style="margin-top:12px"><label>编号已存在时（导入冲突）</label>
        <select v-model="importConflict">
          <option value="error">报错：整批不导入（默认）</option>
          <option value="overwrite">覆盖已有用例</option>
          <option value="skip">跳过冲突行</option>
        </select></div>
      <label class="drop" style="display:block">点击选择 .xlsx 文件
        <input type="file" accept=".xlsx" style="display:none" @change="onImportFile"></label>
      <div v-if="importResult">
        <table>
          <tr><th>识别结果</th><th>内容</th></tr>
          <tr><td>格式</td><td class="mut">{{ importResult.kind }} · Sheet：{{ importResult.sheets.join('、') }}</td></tr>
          <tr><td>导入</td><td class="mut">接口 {{ importResult.imported.api }} 条 · UI {{ importResult.imported.ui }} 条</td></tr>
          <tr><td>校验</td><td><span class="tag" :class="importResult.errors.length ? 'bad' : 'ok'">
            {{ importResult.errors.length ? importResult.errors.length + ' 处错误' : '通过' }}</span></td></tr>
        </table>
        <p class="mut" v-if="importResult.detail" style="color:var(--bad)">{{ importResult.detail }}</p>
        <p class="mut" v-for="(c, i) in importResult.conflicts || []" :key="'c'+i">
          冲突：{{ c.kind }} 编号 {{ c.case_uid }}（{{ c.sheet }}）</p>
        <p class="mut" v-if="importResult.skipped || importResult.overwritten">
          跳过 {{ importResult.skipped }} 条 · 覆盖 {{ importResult.overwritten }} 条</p>
        <p class="mut" v-for="(e, i) in importResult.errors" :key="i">
          {{ e.sheet }} 第 {{ e.row }} 行 {{ e.col }}：{{ e.message }}</p>
      </div>
      <div style="margin-top:16px;display:flex;gap:8px;justify-content:flex-end">
        <button class="btn ghost" @click="showImport = false">关闭</button></div>
    </div>
  </div>
</div>
</template>
