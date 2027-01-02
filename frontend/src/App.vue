<script setup lang="ts">
import { computed, defineComponent, h, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

type AnyObj = Record<string, any>
const page = ref('dash')
const showGuide = ref(localStorage.getItem('tp_guide_hidden') !== '1')
function hideGuide() { showGuide.value = false; localStorage.setItem('tp_guide_hidden', '1') }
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
  const bad = kind === 'error' || (kind !== 'warn' && /失败|错误|失效|⚠|不可|拒绝|异常/.test(text))
  const id = ++toastSeq
  toasts.value.push({ id, text, kind: bad ? 'error' : kind === 'warn' ? 'warn' : 'ok' })
  setTimeout(() => { toasts.value = toasts.value.filter(t => t.id !== id) }, bad || kind === 'warn' ? 8000 : 3500)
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
const navOpen = ref(localStorage.getItem('tp_nav_open') !== '0')
function toggleNav() { navOpen.value = !navOpen.value; localStorage.setItem('tp_nav_open', navOpen.value ? '1' : '0') }
const writeSeconds = ref(0)
let writeTimer: any = null
watch(pendingWrites, v => {
  if (v > 0 && !writeTimer) { writeSeconds.value = 0
    writeTimer = setInterval(() => writeSeconds.value++, 1000) }
  if (!v && writeTimer) { clearInterval(writeTimer); writeTimer = null; writeSeconds.value = 0 }
})
// 保存/提交防重复：同一动作进行中锁定，失败或成功都在 finally 复位（按钮文字仍只叫「保存」）
const busyKeys = ref<Record<string, boolean>>({})
const isBusy = (key: string) => !!busyKeys.value[key]
async function runBusy(key: string, fn: () => Promise<void>) {
  if (busyKeys.value[key]) return
  busyKeys.value = { ...busyKeys.value, [key]: true }
  try { await fn() } finally {
    const next = { ...busyKeys.value }; delete next[key]; busyKeys.value = next
  }
}
// 字段级错误：贴在对应输入框下面，不只弹一句总提示
const formErrors = ref<Record<string, string>>({})
function setFieldError(key: string, msg: string) {
  formErrors.value = { ...formErrors.value, [key]: msg }
}
function clearFieldErrors(prefix = '') {
  if (!prefix) { formErrors.value = {}; return }
  const next = { ...formErrors.value }
  for (const k of Object.keys(next)) if (k.startsWith(prefix)) delete next[k]
  formErrors.value = next
}
function fieldError(key: string) { return formErrors.value[key] || '' }
// 报错定位：滚到字段并聚焦，不让用户满页找红字（D-11）
let errScrollTimer: any = null
function scrollToFieldError(key = '') {
  clearTimeout(errScrollTimer)
  errScrollTimer = setTimeout(() => nextTick(() => {
    const el = (key && document.querySelector(`[data-errkey="${key}"]`)) ||
      document.querySelector('.fielderror')
    if (!el) return
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    const box = el.closest('.field, .kvrow, .extractrow, .card')
    const inp = box?.querySelector('input:not([type=checkbox]), select, textarea') as HTMLElement | null
    inp?.focus?.()
  }), 60)
}
function failField(key: string, msg: string) {
  setFieldError(key, msg); message.value = msg; scrollToFieldError(key)
}
// 保存响应 warnings（第2轮契约）：已保存但有风险，横幅常驻可关 + toast 提醒，不当成功悄悄带过
const saveWarnings = ref<AnyObj[]>([])
const WARNING_LABEL: AnyObj = { undefined_variable: '未定义变量', undefined_function: '未定义函数',
  disabled_function: '函数已停用', disabled_referenced: '停用函数仍被引用',
  renamed_referenced: '改名后旧引用未改', duplicate_title: '标题重名',
  multi_source_variable: '变量多来源', empty_suite: '空套件', missing_cases: '套件有失效引用' }
function showWarnings(warnings: any): number {
  const list = (Array.isArray(warnings) ? warnings : [])
    .map((w: any) => typeof w === 'string' ? { message: w } : w)
    .filter((w: AnyObj) => w && (w.message || w.name))
  saveWarnings.value = list
  if (!list.length) return 0
  for (const w of list.slice(0, 5))
    toast(`保存警告${w.case_uid ? ' ' + w.case_uid : ''}：${w.message || w.name}`, 'warn')
  if (list.length > 5) toast(`还有 ${list.length - 5} 条保存警告，见页面上方横幅`, 'warn')
  nextTick(() => document.querySelector('.savewarnings')
    ?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
  return list.length
}
// 改对了就清红字：输入/选择一变，所在字段的旧报错立即消失（P-4 文案残留）
function onFormEditClearError(e: Event) {
  const t = e.target as HTMLElement
  const field = t.closest?.('.field, .kvrow')
  const err = field?.querySelector('[data-errkey]') as HTMLElement | null
  const key = err?.dataset.errkey
  if (key && formErrors.value[key]) {
    const next = { ...formErrors.value }; delete next[key]; formErrors.value = next
  }
}
const TITLE_MAX = 300
// 模块手填「基础信息管理/仓库信息」自动拆模块+场景；整串已是已有模块名则不拆（P-4）
function normalizeFeatureStory(fields: AnyObj) {
  fields.feature = String(fields.feature || '').trim()
  fields.story = String(fields.story || '').trim()
  const m = fields.feature.match(/^(.+?)\s*[\/／]\s*(.+)$/)
  if (m && !allFeatures.value.includes(fields.feature)) {
    fields.feature = m[1].trim()
    if (!fields.story) fields.story = m[2].trim()
  }
  const hit = allFeatures.value.find(f => f.toLowerCase() === fields.feature.toLowerCase())
  if (hit) fields.feature = hit
}
// 哪些变量已有来源：变量池 + 任意用例提取的（还没跑也算有来源，运行时填入）
function extractedVarNames(): Set<string> {
  const names = new Set<string>()
  const grab = (text: any) => {
    for (const m of String(text || '').matchAll(/['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*:/g)) names.add(m[1])
  }
  for (const c of apiCases.value) { grab(c.fields.jsonExData); grab(c.fields.sqlExData); grab(c.fields.reExData) }
  for (const c of uiCases.value) for (const st of c.steps || [])
    if (['extract_text', 'get_attribute'].includes(st.fields.keyword)) grab(st.fields.data)
  return names
}
function undefinedEditingVars(): string[] {
  const known = extractedVarNames()
  for (const [name, src] of Object.entries(dash.value.variable_sources || {}))
    if ((src as AnyObj).defined?.length || (src as AnyObj).extract_sources?.length) known.add(name)
  for (const r of easy.value.extracts || []) if (r.name) known.add(r.name)
  if (editingUi.value) for (const st of editingUi.value.steps || [])
    if (['extract_text', 'get_attribute'].includes(st.fields.keyword))
      for (const m of String(st.fields.data || '').matchAll(/['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*:/g)) known.add(m[1])
  return editingVarRefs().filter(n => !varPool.value[n] && !known.has(n))
}
// 保存前警告未定义变量：可强制保存，但先说清运行时会原样发出（D-3）
async function confirmUndefinedVars(): Promise<boolean> {
  const names = undefinedEditingVars()
  if (!names.length) return true
  return askConfirm(`这些变量还没有定义：${names.map(n => '{{' + n + '}}').join('、')}\n` +
    '变量管理里没有、也没有用例提取它们，保存后运行时会把 {{变量名}} 原样发出去，大概率报错。\n' +
    '建议先去「数据-变量管理」新建，或在前面的用例里提取。确定仍要保存？')
}
async function confirmDuplicateTitle(kind: string, title: string, id: any): Promise<boolean> {
  const pool = kind === 'api' ? apiCases.value : uiCases.value
  const dup = pool.find(c => c.id !== id &&
    String(c.fields.title || '').trim() === String(title || '').trim())
  if (!dup) return true
  return askConfirm(`已有同名用例「${dup.case_uid} ${dup.fields.title}」。\n` +
    '标题重名不影响执行，但列表和报告里分不清。确定仍用这个标题保存？')
}
// 未保存提醒：打开编辑时拍快照，取消/切页/刷新前对比（P-8/D-10）
const editSnapshots = ref<Record<string, string>>({})
function snapEdit(kind: string, obj: any) {
  editSnapshots.value = { ...editSnapshots.value,
    [kind]: obj ? JSON.stringify(obj) : '' }
}
function editDirty(kind: string, obj: any): boolean {
  if (!obj) return false
  const snap = editSnapshots.value[kind]
  return snap !== undefined && snap !== JSON.stringify(obj)
}
async function cancelEdit(kind: string, obj: any, close: () => void) {
  if (editDirty(kind, obj) &&
      !await askConfirm('有未保存的修改，取消后这些修改会丢弃。确定取消？')) return
  close()
}
function anyEditDirty(): boolean {
  return editDirty('api', editingApi.value && { f: editingApi.value, e: easy.value }) ||
    editDirty('ui', editingUi.value) || editDirty('suite', suiteEdit.value) ||
    editDirty('variable', variableEdit.value) || editDirty('code', codeEdit.value) ||
    editDirty('mock', mockEdit.value) || editDirty('env', envEdit.value) ||
    editDirty('ds', dsEdit.value) || editDirty('keyword', keywordEdit.value) ||
    editDirty('template', caseTemplateEdit.value)
}
const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(v || '').trim())
const isHttpUrl = (v: string) => {
  try { return ['http:', 'https:'].includes(new URL(String(v || '').trim()).protocol) }
  catch { return false }
}
const inRange = (v: any, lo: number, hi: number) =>
  Number.isInteger(Number(v)) && Number(v) >= lo && Number(v) <= hi
function statusLabel(v: string) {
  return ({ passed: '通过', failed: '失败', skipped: '跳过', finished: '已完成',
    running: '执行中', error: '出错' } as AnyObj)[v] || v || '—'
}
function humanDetail(data: any, fallback: string) {
  const d = data?.detail ?? data?.message ?? data?.error
  if (typeof d === 'string' && d) return d.replace(/^[A-Za-z_]+Error:\s*/, '')
  if (Array.isArray(d)) return d.map(x => x?.msg || JSON.stringify(x)).join('；')
  if (d && typeof d === 'object') return Object.entries(d)
    .map(([k, v]) => `${k}：${Array.isArray(v) ? v.join('、') : v}`).join('；')
  return fallback
}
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
const codeTools = ref<AnyObj[]>([])
const codeKinds = ref<AnyObj[]>([])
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
const userForm = ref<AnyObj>({ username: '', password: '', role: 'editor', email: '', project_id: null, project_role: 'editor' })
const userMsg = ref<AnyObj | null>(null)  // 成功/失败只显示一条，互斥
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
async function copyText(text: string, label = '示例') {
  try { await navigator.clipboard.writeText(text); toast(`${label}已复制：${text.length > 40 ? text.slice(0, 40) + '…' : text}`) }
  catch { toast(`复制失败，请手动选中${label}复制`, 'error') }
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
        onBlur: () => setTimeout(() => {
          open.value = false
          const v = String(props.modelValue || '').trim()
          const hit = (props.options as string[]).find(o => o.toLowerCase() === v.toLowerCase())
          if (hit && hit !== props.modelValue) pick(hit)
          else if (v !== props.modelValue) { emit('update:modelValue', v); emit('input', v) }
        }, 150) }),
      props.modelValue && !(props.options as string[]).includes(props.modelValue)
        ? h('div', { class: 'help' }, `手填「${props.modelValue}」也可以：保存后按这个新${props.noun}新建；点下面已有项可直接选，不用回车`)
        : null,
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
const BY_LABELS: AnyObj = { xpath: '按页面结构找（xpath，高级）',
  'css selector': '按样式类名找（CSS 选择器，高级）', id: '按元素编号找（id）',
  name: '按元素名字找（name）', 'class name': '按样式类名找（class）',
  'tag name': '按标签找（如 button）', 'link text': '按链接文字找',
  'partial link text': '按链接文字的一部分找' }
const byLabel = (b: string) => BY_LABELS[b] || b || '还没选'
const LOCATOR_TEMPLATES: { value: string, label: string, kwLabel: string, kwPh: string,
  gen: ((kw: string) => [string, string]) | null }[] = [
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
  { value: '', label: '高级：手写 xpath / CSS（在下面高级区填）', kwLabel: '', kwPh: '', gen: null },
]
const LocatorTpl = defineComponent({
  props: { target: { type: Object, required: true },
    byKey: { type: String, default: 'by' }, valueKey: { type: String, default: 'value' } },
  setup(props) {
    // 重开回显：按已存 by/value 反解模板与关键字，不再空白（P-2）
    const parseExisting = (): [string, string] => {
      const by = String((props.target as AnyObj)[props.byKey] || '')
      const value = String((props.target as AnyObj)[props.valueKey] || '')
      if (!value) return ['contains', '']
      let m: RegExpMatchArray | null
      if (by === 'xpath' && (m = value.match(/^\/\/button\[text\(\)='([^']*)'\]$/))) return ['btn', m[1]]
      if (by === 'xpath' && (m = value.match(/^\/\/span\[\.='([^']*)'\]$/)))
        return m[1] === '确 定' ? ['confirm', ''] : ['span', m[1]]
      if (by === 'xpath' && (m = value.match(/^\/\/\*\[contains\(text\(\),'([^']*)'\)\]$/))) return ['contains', m[1]]
      if (by === 'xpath' && (m = value.match(/^\/\/input\[@placeholder='([^']*)'\]$/))) return ['placeholder', m[1]]
      if (by === 'xpath' && value === "//div[@role='alert']") return ['alert', '']
      if (by === 'link text') return ['link', value]
      if (by === 'css selector') return ['css', value]
      if (by === 'id') return ['id', value]
      return ['', '']
    }
    const [initTpl, initKw] = parseExisting()
    const tpl = ref(initTpl); const kw = ref(initKw)
    let lastApplied = JSON.stringify([(props.target as AnyObj)[props.byKey] || '',
      (props.target as AnyObj)[props.valueKey] || ''])
    watch(() => [(props.target as AnyObj)[props.byKey], (props.target as AnyObj)[props.valueKey]],
      () => {
        const cur = JSON.stringify([(props.target as AnyObj)[props.byKey] || '',
          (props.target as AnyObj)[props.valueKey] || ''])
        if (cur === lastApplied) return
        lastApplied = cur
        const [t2, k2] = parseExisting(); tpl.value = t2; kw.value = k2
      })
    const apply = () => {
      const t = LOCATOR_TEMPLATES.find(x => x.value === tpl.value)
      if (!t?.gen) return
      if (t.kwLabel && !kw.value.trim()) return
      const [by, value] = t.gen(kw.value.trim().replace(/'/g, '"'))
      lastApplied = JSON.stringify([by, value])
      ;(props.target as AnyObj)[props.byKey] = by
      ;(props.target as AnyObj)[props.valueKey] = value
    }
    return () => {
      const t = LOCATOR_TEMPLATES.find(x => x.value === tpl.value)
      return h('div', { class: 'field full' }, [
        h('label', '找哪个元素（选一种找法，只填你看到的文字；不用写 xpath）'),
        h('div', { class: 'loctpl' }, [
          h('select', { value: tpl.value, onChange: (e: Event) => {
            tpl.value = (e.target as HTMLSelectElement).value; apply() } },
            LOCATOR_TEMPLATES.map(x => h('option', { value: x.value }, x.label))),
          t?.kwLabel ? h('input', { value: kw.value, placeholder: t.kwPh,
            onInput: (e: Event) => { kw.value = (e.target as HTMLInputElement).value; apply() } }) : null,
        ]),
        (props.target as AnyObj)[props.valueKey]
          ? h('div', { class: 'help', title: String((props.target as AnyObj)[props.valueKey]) },
            `当前定位：${byLabel(String((props.target as AnyObj)[props.byKey] || ''))} · ${(props.target as AnyObj)[props.valueKey]}`)
          : h('div', { class: 'help' }, '还没定位：选一种找法，填你看到的文字，如选「包含某段文字」填 首页')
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
    let data: any = null
    try { data = JSON.parse(text) } catch { /* 非 JSON 时用原文 */ }
    const err: AnyObj = new Error(humanDetail(data, text || `请求失败（${r.status}）`))
    err.data = data; err.status = r.status  // field/requires_confirm/suites/references 给上层定位与确认重发
    throw err
  }
  return r.json()
}
async function download(path: string, filename: string, successText = '') {
  toast(`正在下载 ${filename}…`)
  await runBusy('download:' + filename, async () => {
    try {
      const r = await fetch(path, { headers: token.value ? { Authorization: `Bearer ${token.value}` } : {} })
      if (!r.ok) {
        const text = await r.text()
        let data: any = null
        try { data = JSON.parse(text) } catch { /* 用原文 */ }
        throw new Error(humanDetail(data, text || `下载失败（${r.status}）`))
      }
      const blob = await r.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a'); a.href = url; a.download = filename
      document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 4000)
      toast(successText || `已下载 ${filename}（${Math.max(1, Math.round(blob.size / 1024))} KB），在浏览器下载列表里看`)
    } catch (err) { message.value = '下载失败：' + String((err as Error).message || err) }
  })
}
// 导出：本地后端导当前项目全部（不受页面筛选影响），事前确认范围与文件名
async function exportCases(kind: 'api' | 'ui') {
  const total = kind === 'api' ? apiCases.value.length : uiCases.value.length
  const filtered = kind === 'api' ? filteredApi.value.length : filteredUi.value.length
  const filename = kind === 'api' ? 'api_cases.xlsx' : 'ui_cases.xlsx'
  const cols = kind === 'api' ? 22 : 12
  if (!total) { message.value = `当前项目还没有${kind === 'api' ? '接口' : ' UI'}用例，无可导出`; return }
  const ok = await askConfirm(
    `导出当前项目「${currentProject.value?.name || ''}」全部 ${total} 条${kind === 'api' ? '接口' : ' UI'}用例？\n` +
    `范围：全部 ${total} 条，不受当前筛选（筛选后 ${filtered} 条）影响。\n` +
    `文件：${filename}（Excel ${cols} 列，与导入格式一致）`)
  if (!ok) return
  await download(`/api/export/${kind}?project_id=${currentProjectId.value}`, filename,
    `已导出 ${filename}，共 ${total} 条`)
}
function openImport() { importResult.value = null; showImport.value = true }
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
  finally { loginBusy.value = false }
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
    latestExtracted.value, mockRules.value, opLogs.value, redisCfg.value, codeTools.value, codeKinds.value] = await Promise.all([
    api(`/api/dashboard${pid}`), api(`/api/cases/api${pid}`), api(`/api/cases/ui${pid}`),
    api(`/api/environments${pid}`), api(`/api/runs${pid}`),
    api('/api/tools/notify-config'), api('/api/tools/field-guide'),
    api(`/api/suites${pid}`), api(`/api/schedules${pid}`), api(`/api/variables${pid}`),
    api(`/api/variables/latest-extracted${pid}`), api(`/api/mock-rules${pid}`),
    api(`/api/operation-logs${pid}`), api('/api/tools/redis-config'),
    api(`/api/code-tools${pid}`), api(`/api/code-tools/kinds${pid}`)])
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

// 保存后只刷当前页相关数据，不再全量18请求（P0局部刷新）
async function refreshParts(parts: string[]) {
  const pid = currentProjectId.value ? `?project_id=${currentProjectId.value}` : ''
  const jobs: AnyObj = {
    dash: async () => { dash.value = await api(`/api/dashboard${pid}`) },
    api: async () => { apiCases.value = await api(`/api/cases/api${pid}`); selectedApi.value = [] },
    ui: async () => { uiCases.value = await api(`/api/cases/ui${pid}`); selectedUi.value = [] },
    env: async () => { envs.value = await api(`/api/environments${pid}`) },
    runs: async () => { runs.value = await api(`/api/runs${pid}`) },
    notify: async () => { notify.value = await api('/api/tools/notify-config') },
    suites: async () => { suites.value = await api(`/api/suites${pid}`) },
    schedules: async () => { schedules.value = await api(`/api/schedules${pid}`) },
    vars: async () => { variables.value = await api(`/api/variables${pid}`);
      latestExtracted.value = await api(`/api/variables/latest-extracted${pid}`) },
    mock: async () => { mockRules.value = await api(`/api/mock-rules${pid}`) },
    codetools: async () => { codeTools.value = await api(`/api/code-tools${pid}`); codeKinds.value = await api(`/api/code-tools/kinds${pid}`) },
    logs: async () => { opLogs.value = await api(`/api/operation-logs${pid}`) },
    redis: async () => { redisCfg.value = await api('/api/tools/redis-config') },
    keywords: async () => { const kw = await api(`/api/keywords${pid}`);
      keywordGroups.value = kw.groups; keywordTotal.value = kw.total; keywords.value = kw.keywords || [] },
    templates: async () => { assertionTemplates.value = await api(`/api/assertion-templates${pid}`);
      caseTemplates.value = await api(`/api/case-templates${pid}`);
      assertionMethods.value = (await api(`/api/assertion-methods${pid}`)).methods || [] },
    users: async () => { if (isGlobalAdmin.value) users.value = await api('/api/users');
      if (currentProjectId.value) members.value = await api(`/api/projects/${currentProjectId.value}/members`) },
    projects: async () => { projects.value = await api('/api/projects') },
  }
  await Promise.all(parts.filter(k => jobs[k]).map(k => jobs[k]()))
}
async function refreshCurrent() {
  const map: AnyObj = { dash: ['dash','api','ui','env','vars'], api: ['api','dash'],
    ui: ['ui','dash','keywords'], run: ['runs','dash'], suites: ['suites','api','ui','dash'],
    schedules: ['schedules','suites','dash'], vars: ['vars','dash'], keywords: ['keywords','dash'],
    caseTemplates: ['templates','dash'], env: ['env','dash'],
    tools: ['notify','mock','redis','logs','codetools','dash'],
    users: ['users'], logs: ['logs'], backup: ['dash'] }
  const parts = map[page.value] || ['dash']
  await refreshParts(parts.includes('logs') ? parts : [...parts, 'logs'])
}
async function switchProject(id: number) {
  if (id !== currentProjectId.value && !await confirmLeaveSheet()) return
  currentProjectId.value = id
  localStorage.setItem('tp_project', String(id))
  editingApi.value = null; editingUi.value = null; currentRun.value = null
  await loadAll()
}
function pidBody(extra: AnyObj = {}) {
  return { ...extra, project_id: currentProjectId.value }
}
// 后端错误 field -> 前端 errkey：按当前打开的表单加前缀，标红并滚动定位
function serverFieldKey(field: string): string {
  const alias: AnyObj = { sql_assertions: 'assertions', api_case_ids: 'cases',
    ui_case_ids: 'cases', dingtalk_webhook: 'dingtalk', wechat_webhook: 'wechat',
    email_from: 'from', email_recipients: 'recipients',
    redis_host: 'host', redis_port: 'port', redis_db: 'db', status_code: 'status' }
  const f = alias[field] || field
  if (field.startsWith('redis_')) return 'redis.' + f
  if (['dingtalk', 'wechat', 'smtp_host', 'smtp_port', 'from', 'recipients',
       'report_link'].includes(f)) return 'notify.' + f
  if (editingApi.value) return 'api.' + f
  if (editingUi.value) return 'ui.' + f
  if (dsEdit.value) return 'ds.' + f
  if (envEdit.value) return ['name', 'base_url', 'mock_url'].includes(f)
    ? 'env.' + f : 'env.ds.' + f
  if (suiteEdit.value) return 'suite.' + f
  if (codeEdit.value) return 'code.' + f
  if (variableEdit.value) return 'variable.' + f
  if (mockEdit.value) return 'mock.' + f
  return f
}
function applyServerFieldError(err: any): boolean {
  const field = err?.data?.field
  if (!field || err?.data?.requires_confirm) return false
  const key = serverFieldKey(String(field))
  setFieldError(key, String(err.message || err))
  scrollToFieldError(key)
  return true
}
// 删除被引用：后端 409 requires_confirm（suites/references）弹确认，确认后带 confirm:true 重发
async function withConfirmRetry(send: (confirm: boolean) => Promise<any>): Promise<any> {
  try { return await send(false) } catch (err: any) {
    const d = err?.data
    if (err?.status !== 409 || !d?.requires_confirm) throw err
    const suites = (d.suites || []).map((x: AnyObj) => `「${x.name}」`).join('、')
    const refs = (d.references || []).slice(0, 8)
      .map((x: AnyObj) => `「${x.title || x.case_uid || x.name}」${x.where ? '（' + x.where + '）' : ''}`).join('、')
    const extra = [suites && `引用套件：${suites}`,
      refs && `引用位置：${refs}${(d.references || []).length > 8 ? ' 等共 ' + d.references.length + ' 处' : ''}`]
      .filter(Boolean).join('\n')
    if (!await askConfirm(`${err.message}${extra ? '\n' + extra : ''}\n确定仍要删除？`))
      throw new Error('已取消删除，未做任何修改')
    return send(true)
  }
}
async function guard(fn: () => Promise<void>) {
  try { await fn() } catch (err) {
    applyServerFieldError(err)
    message.value = String((err as Error).message || err)
  }
}
// 批量/复制/删除
async function copyCase(kind: string, id: number) {
  await runBusy('copy:' + kind + id, () => guard(async () => {
    const r = await api(`/api/cases/${kind}/${id}/copy`, { method: 'POST' })
    await refreshCurrent()
    message.value = `已复制为 ${r.case_uid}「${r.fields?.title || ''}」`
  }))
}
function suitesReferencing(kind: string, c: AnyObj): string[] {
  return suites.value.filter((su: AnyObj) =>
    (su[kind + '_case_ids'] || []).includes(c.id) ||
    (su.features || []).includes(c.fields.feature) ||
    (su.stories || []).includes(c.fields.story)).map((su: AnyObj) => su.name)
}
async function deleteCase(kind: string, c: AnyObj) {
  await refreshParts(['suites']).catch(() => {})
  const refs = suitesReferencing(kind, c)
  const warn = refs.length
    ? `\n⚠ 它被 ${refs.length} 个套件引用：${refs.join('、')}。后端会再确认一次，确认删除后自动从套件清理引用。`
    : '\n没有套件引用它。'
  if (!await askConfirm(`删除用例「${c.case_uid} ${c.fields.title || ''}」？${warn}\n删除后不可恢复，编号不复用。`)) return
  await guard(async () => {
    await withConfirmRetry(confirm => api(`/api/cases/${kind}/${c.id}`,
      confirm ? { method: 'DELETE', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true }) } : { method: 'DELETE' }))
    await refreshCurrent(); message.value = `已删除用例「${c.case_uid} ${c.fields.title || ''}」`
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
    await refreshParts(['suites']).catch(() => {})
    const refSuites = [...new Set(pool.filter(c => ids.includes(c.id))
      .flatMap(c => suitesReferencing(kind, c)))]
    const warn = refSuites.length
      ? `\n⚠ 其中有用例被套件引用：${refSuites.join('、')}，后端会再确认一次，确认后自动清理套件引用。` : ''
    if (!await askConfirm(`批量删除以下 ${ids.length} 条用例？删除后不可恢复。${warn}\n${shown}`)) return
  }
  await guard(async () => {
    const send = (confirm: boolean) => api(`/api/cases/${kind}/batch`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(confirm ? { ids, action, confirm: true } : { ids, action }) })
    const r = action === 'delete' ? await withConfirmRetry(send) : await send(false)
    message.value = `批量${{delete:'删除',enable:'启用',disable:'停用'}[action]}完成：${r.count} 条`
    await refreshCurrent()
  })
}
// 套件与定时
const suitePick = ref<AnyObj>({ q: '', kind: 'all', module: '' })
function suitePickCases(kind: 'api' | 'ui') {
  if (suitePick.value.kind !== 'all' && suitePick.value.kind !== kind) return []
  const pool = kind === 'api' ? apiCases.value : uiCases.value
  const q = String(suitePick.value.q || '').trim()
  return pool.filter(c =>
    (!suitePick.value.module || c.fields.feature === suitePick.value.module) &&
    (!q || `${c.case_uid}${c.fields.title}${c.fields.feature}${c.fields.story}`.includes(q)))
}
function suiteSelected(kind: 'api' | 'ui') {
  const ids: number[] = suiteEdit.value?.[kind + '_case_ids'] || []
  const pool = kind === 'api' ? apiCases.value : uiCases.value
  return ids.map(id => pool.find(c => c.id === id)).filter((c): c is AnyObj => !!c)
}
function suitePickAll(kind: 'api' | 'ui', on: boolean) {
  const ids: number[] = suiteEdit.value?.[kind + '_case_ids'] || []
  for (const c of suitePickCases(kind)) toggleList(ids, c.id, on)
}
function moveSuiteCase(kind: 'api' | 'ui', idx: number, dir: number) {
  const ids: number[] = suiteEdit.value?.[kind + '_case_ids'] || []
  const to = idx + dir
  if (to < 0 || to >= ids.length) return
  ;[ids[idx], ids[to]] = [ids[to], ids[idx]]
}
function newSuite() {
  suiteEdit.value = { id: null, name: '', description: '', kind: 'api',
    env_name: envName.value, concurrency: 1, features: [], stories: [],
    api_case_ids: [], ui_case_ids: [] }
  snapEdit('suite', suiteEdit.value)
}
function editSuite(suite: AnyObj) {
  suiteEdit.value = JSON.parse(JSON.stringify(suite)); snapEdit('suite', suiteEdit.value)
}
function suiteResolvedCount(): number {
  const su = suiteEdit.value; if (!su) return 0
  const hit = (pool: AnyObj[], ids: number[]) => pool.filter(c =>
    ids.includes(c.id) || (su.features || []).includes(c.fields.feature) ||
    (su.stories || []).includes(c.fields.story)).length
  const apiN = hit(apiCases.value, su.api_case_ids || [])
  const uiN = hit(uiCases.value, su.ui_case_ids || [])
  return su.kind === 'api' ? apiN : su.kind === 'ui' ? uiN : apiN + uiN
}
function toggleList(list: any[], value: any, checked: boolean) {
  const i = list.indexOf(value)
  if (checked && i < 0) list.push(value)
  if (!checked && i >= 0) list.splice(i, 1)
}
async function saveSuite() {
  clearFieldErrors('suite.')
  if (!String(suiteEdit.value?.name || '').trim()) {
    setFieldError('suite.name', '套件名必填'); message.value = '套件名必填'; return }
  if (!inRange(suiteEdit.value?.concurrency, 1, 16)) {
    failField('suite.concurrency', '并发数填 1~16 的整数（默认 1 串行）'); return }
  if (!suiteResolvedCount()) {
    failField('suite.cases', '套件里还没有用例：勾选几条，或按模块/场景选，空套件保存了跑起来也没有意义')
    return }
  await runBusy('saveSuite', () => guard(async () => {
    const s = suiteEdit.value!
    const opts = { method: s.id ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody(s)) }
    const saved = await api(s.id ? `/api/suites/${s.id}` : '/api/suites', opts)
    const nw = showWarnings(saved.warnings)
    await refreshCurrent()
    message.value = `套件「${s.name}」已保存${nw ? `，有 ${nw} 条保存警告见上方` : ''}`; suiteEdit.value = null
    snapEdit('suite', null)
  }))
}
async function deleteSuite(suite: AnyObj) {
  if (!await askConfirm(`删除套件「${suite.name}」？它的定时任务一并删除，用例本身不删；删除后不可恢复。`)) return
  await guard(async () => {
    await api(`/api/suites/${suite.id}`, { method: 'DELETE' })
    await refreshCurrent(); message.value = `套件「${suite.name}」已删除（其定时任务一并删除）`
  })
}
async function runSuite(suite: AnyObj) {
  if (!canWrite.value) { message.value = '当前账号仅查看，不能执行套件（执行在本地平台服务上跑）'; return }
  await runBusy('runSuite:' + suite.id, () => guard(async () => {
    const run = await api(`/api/suites/${suite.id}/run`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: '{}' })
    page.value = 'run'; currentRun.value = run
    const timer = setInterval(async () => {
      currentRun.value = await api(`/api/runs/${run.id}`)
      if (currentRun.value?.status === 'finished') { clearInterval(timer); await refreshCurrent() }
    }, 800)
  }))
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
  clearFieldErrors('schedule.')
  if (!scheduleForm.value.suite_id) {
    setFieldError('schedule.suite', '先选套件'); message.value = '先选套件'; return }
  if (!cronPick.value.advanced && cronPick.value.mode === 'weekly' && !cronPick.value.weekdays.length) {
    setFieldError('schedule.weekdays', '至少选一天'); message.value = '至少选一天'; return }
  await runBusy('saveSchedule', () => guard(async () => {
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
    resetScheduleForm(); await refreshCurrent()
  }))
}
async function toggleSchedule(sch: AnyObj) {
  await guard(async () => {
    await api(`/api/schedules/${sch.id}`, { method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ suite_id: sch.suite_id, cron_expr: sch.cron_expr,
                             enabled: !sch.enabled }) })
    await refreshCurrent()
  })
}
async function deleteSchedule(sch: AnyObj) {
  if (!await askConfirm(`删除定时任务「${suites.value.find(x => x.id === sch.suite_id)?.name || sch.suite_id} · ${describeCron(sch.cron_expr)}」？只删这条定时，不删套件和用例；删除后不可恢复。`)) return
  await guard(async () => {
    await api(`/api/schedules/${sch.id}`, { method: 'DELETE' }); await refreshCurrent()
    message.value = '定时任务已删除'
  })
}
// 变量
function variableRefCount(vOrName: any) {
  if (vOrName && typeof vOrName === 'object' && vOrName.reference_count !== undefined)
    return vOrName.reference_count
  const name = typeof vOrName === 'string' ? vOrName : vOrName?.name || ''
  const plain = new RegExp('\\{\\{\\s*' + name + '\\s*\\}\\}')
  let cases = 0
  for (const c of [...apiCases.value, ...uiCases.value]) {
    if (plain.test(JSON.stringify(c))) cases++
  }
  return cases
}
function newVariable() {
  variableEdit.value = { id: null, name: '', value: '', description: '', is_secret: false, scope: varTab.value === 'env' ? 'env' : 'global', env_name: envName.value }
  snapEdit('variable', variableEdit.value)
}
function editVariable(v: AnyObj) {
  variableEdit.value = { ...v }
  // 非敏感变量应明文回显；若后端给了掩码占位，标出来且不许原样保存覆盖真值（P-6）
  if (!v.is_secret && /敏感值已保存|^\*{4,}$/.test(String(v.value || '')))
    variableEdit.value._maskedPlain = true
  snapEdit('variable', variableEdit.value)
}
async function saveVariable() {
  clearFieldErrors('variable.')
  if (variableEdit.value?._maskedPlain &&
      /敏感值已保存|^\*{4,}$/.test(String(variableEdit.value.value || ''))) {
    failField('variable.value', '这个变量没开保密，但当前没拿到明文值。重新填一遍真实值再保存，避免把掩码存回去覆盖真值')
    return }
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(variableEdit.value?.name || '')) {
    const sug = suggestVarName(variableEdit.value?.name || '')
    setFieldError('variable.name',
      `只能用字母、数字、下划线，且不能以数字开头，如 token、order_no；「${variableEdit.value?.name}」可改成「${sug}」（点下方按钮采用，不会偷偷改）`)
    message.value = `变量名不对，可改成「${sug}」`; return }
  await runBusy('saveVariable', async () => {
    const v = variableEdit.value!
    try {
      const saved = await api(v.id ? `/api/variables/${v.id}` : '/api/variables',
        { method: v.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(pidBody({ ...v, _maskedPlain: undefined })) })
      showWarnings(saved?.multi_source
        ? [{ type: 'multi_source_variable', name: saved.name, message: saved.source_summary }] : [])
      await refreshCurrent()
      message.value = saved?.name && saved.name !== v.name
        ? `变量已保存，但名称被改成了「${saved.name}」（原填「${v.name}」），请核对引用`
        : `变量「${v.name}」已保存`
      variableEdit.value = null; snapEdit('variable', null)
    } catch (err) {
      applyServerFieldError(err)
      const text = String((err as Error).message || err)
      if (/已存在|重复|unique|duplicate/i.test(text))
        setFieldError('variable.name', `变量名「${v.name}」已存在，换个名字或去编辑已有那条`)
      message.value = text
    }
  })
}
async function deleteVariable(v: AnyObj) {
  const refs = variableRefCount(v)
  if (!await askConfirm(`删除变量「${v.name}」？当前有 ${refs} 条用例引用它，删除后这些用例执行时会无值。`)) return
  await guard(async () => {
    await api(`/api/variables/${v.id}`, { method: 'DELETE' }); await refreshCurrent()
    message.value = `变量「${v.name}」已删除`
  })
}

// Python 代码管理：类型可自定义，示例只是示例
const codeEdit = ref<AnyObj | null>(null)
const codeKindFilter = ref('')
const newKindName = ref('')
const kindRename = ref<AnyObj | null>(null)  // {old, name}
const codeTestArgs = ref('["abc"]')
const codeTestResult = ref('')
const filteredCodeTools = computed(() => codeKindFilter.value
  ? codeTools.value.filter(t => t.kind === codeKindFilter.value) : codeTools.value)
const CODE_TEMPLATES: AnyObj[] = [
  { label: '接口工具函数', name: 'make_phone', kind: '接口工具函数', description: '造一个手机号（接口参数里引用）',
    code: 'import random\n\ndef make_phone(prefix="138"):\n    return str(prefix) + "".join(str(random.randint(0, 9)) for _ in range(8))\n', args: '[]' },
  { label: 'UI 关键字实现', name: 'clean_text', kind: 'UI 关键字实现', description: '清理页面文字（UI 步骤参数里引用；不替换内置关键字实现）',
    code: 'import re\n\ndef clean_text(text):\n    return re.sub(r"\\s+", " ", str(text)).strip()\n', args: '["  hello   world "]' },
  { label: '断言扩展', name: 'check_amount', kind: '断言/提取扩展', description: '金额容差比较（返回 True/False，断言里引用结果）',
    code: 'def check_amount(actual, expected, tolerance=0.01):\n    return abs(float(actual) - float(expected)) <= float(tolerance)\n', args: '[10.005, 10]' },
  { label: '数据预处理', name: 'clean_phone', kind: '数据预处理', description: '手机号去空格横线（参数里引用）',
    code: 'import re\n\ndef clean_phone(phone):\n    return re.sub(r"[\\s-]", "", str(phone))\n', args: '["138-0000 1111"]' },
  { label: '加密', name: 'md5_sign', kind: '加密', description: 'MD5 签名（接口参数里引用）',
    code: 'import hashlib\n\ndef md5_sign(text):\n    return hashlib.md5(str(text).encode()).hexdigest()\n', args: '["abc"]' },
  { label: '解密', name: 'base64_decode', kind: '解密', description: 'Base64 解码（参数里引用）',
    code: 'import base64\n\ndef base64_decode(text):\n    return base64.b64decode(str(text)).decode()\n', args: '["aGVsbG8="]' },
]
function codeUsagePlace(t: AnyObj) {
  if (t.kind === 'UI 关键字实现') return `UI 步骤参数 {{ ${t.name}(参数) }}（不替换内置关键字实现）`
  return `用例参数 {{ ${t.name}(参数) }}`
}
function scrollToCodeForm() {
  nextTick(() => document.querySelector('.codeeditor')
    ?.scrollIntoView({ behavior: 'smooth', block: 'center' }))
}
function newCodeTool(tpl?: AnyObj) {
  codeEdit.value = tpl
    ? { id: null, name: tpl.name, kind: tpl.kind, description: tpl.description, code: tpl.code, enabled: true }
    : { id: null, name: '', kind: codeKindFilter.value || '接口工具函数', description: '',
        code: 'def my_tool(text):\n    return str(text)\n', enabled: true }
  codeTestArgs.value = tpl?.args || '["abc"]'; codeTestResult.value = ''
  snapEdit('code', codeEdit.value); scrollToCodeForm()
}
function editCodeTool(t: AnyObj) {
  codeEdit.value = { ...JSON.parse(JSON.stringify(t)) }
  codeTestArgs.value = '["abc"]'; codeTestResult.value = ''
  snapEdit('code', codeEdit.value); scrollToCodeForm()
}
function onCodeKeydown(e: KeyboardEvent) {
  if (e.key !== 'Tab') return
  e.preventDefault()
  const ta = e.target as HTMLTextAreaElement
  const { selectionStart: a, selectionEnd: b } = ta
  codeEdit.value!.code = ta.value.slice(0, a) + '    ' + ta.value.slice(b)
  nextTick(() => { ta.selectionStart = ta.selectionEnd = a + 4 })
}
async function saveCodeTool() {
  clearFieldErrors('code.')
  const r0 = codeEdit.value!
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(String(r0.name || '').trim())) {
    failField('code.name', '函数名只能字母/下划线开头，如 md5_sign，且要和代码里的 def 名字一致'); return }
  if (!String(r0.code || '').trim()) {
    failField('code.code', '代码还没填：粘贴或写一段 Python，换行和缩进会原样保留'); return }
  if (!new RegExp('def\\s+' + r0.name.trim() + '\\s*\\(').test(String(r0.code))) {
    failField('code.code', `代码里没找到 def ${r0.name.trim()}(...)：函数名要和上面填的一致`); return }
  await runBusy('saveCodeTool', () => guard(async () => {
    const r = codeEdit.value!
    r.code = String(r.code).replace(/\r\n?/g, '\n')  // 只统一换行符，缩进原样保留（P-9）
    const saved = await api(r.id ? `/api/code-tools/${r.id}` : '/api/code-tools',
      { method: r.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody({ name: r.name, kind: r.kind, description: r.description,
          code: r.code, enabled: r.enabled })) })
    const nw = showWarnings(saved.warnings)
    await refreshParts(['codetools', 'dash'])
    codeEdit.value = { ...saved }; snapEdit('code', codeEdit.value)
    message.value = `已保存 ${saved.name}（类型「${saved.kind}」）${nw ? `，有 ${nw} 条保存警告见上方` : ''}`
  }))
}
async function toggleCodeTool(t: AnyObj) {
  if (!canWrite.value) return
  const next = !t.enabled
  t.enabled = next  // 先拨动，失败回滚
  if (codeEdit.value?.id === t.id) codeEdit.value!.enabled = next
  try {
    const saved = await api(`/api/code-tools/${t.id}`,
      { method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: next }) })
    t.enabled = saved.enabled
    showWarnings(saved.warnings)
    if (codeEdit.value?.id === t.id && editSnapshots.value.code) {
      const snap = JSON.parse(editSnapshots.value.code); snap.enabled = next
      editSnapshots.value = { ...editSnapshots.value, code: JSON.stringify(snap) }
    }
    message.value = next ? `${t.name} 已启用` : `${t.name} 已停用，引用它的用例执行会明确报错`
  } catch (err) {
    applyServerFieldError(err)
    t.enabled = !next
    if (codeEdit.value?.id === t.id) codeEdit.value!.enabled = !next
    message.value = '开关保存失败，已拨回：' + String((err as Error).message || err)
  }
}
async function toggleCodeEdit() {
  const r = codeEdit.value!
  if (r.id) { const t = codeTools.value.find(x => x.id === r.id); if (t) await toggleCodeTool(t); return }
  r.enabled = !r.enabled
}
async function deleteCodeTool(t: AnyObj) {
  const refs = t.ref_count ?? 0
  const refTitles = (t.references || []).slice(0, 5)
    .map((x: AnyObj) => `「${x.title}」`).join('、')
  if (!await askConfirm(`删除代码「${t.name}」？用例中被引用 ${refs} 次${refTitles ? '：' + refTitles : ''}，删除后这些引用执行时会报错。${refs ? '后端会再确认一次。' : ''}`)) return
  await guard(async () => {
    await withConfirmRetry(confirm => api(`/api/code-tools/${t.id}`,
      confirm ? { method: 'DELETE', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true }) } : { method: 'DELETE' }))
    await refreshParts(['codetools', 'dash'])
    if (codeEdit.value?.id === t.id) codeEdit.value = null
    message.value = `代码 ${t.name} 已删除`
  })
}
async function testCodeTool() {
  const r = codeEdit.value!
  let args: any
  try { args = JSON.parse(codeTestArgs.value || '[]') }
  catch { codeTestResult.value = '参数不是合法 JSON 数组，如 ["abc"]'; return }
  if (!Array.isArray(args)) { codeTestResult.value = '参数填 JSON 数组，如 ["abc"]'; return }
  codeTestResult.value = '试运行中…'
  try {
    const out = await api('/api/code-tools/test',
      { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody({ name: r.name, code: r.code, args })) })
    codeTestResult.value = '结果：' + JSON.stringify(out.result)
  } catch (err) { codeTestResult.value = '试运行失败：' + String((err as Error).message || err) }
}
async function addCodeKind() {
  const name = newKindName.value.trim(); if (!name) return
  await guard(async () => {
    await api('/api/code-tools/kinds', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ name })) })
    newKindName.value = ''; await refreshParts(['codetools'])
    codeKindFilter.value = name; message.value = `类型「${name}」已新增`
  })
}
async function renameCodeKind() {
  const r = kindRename.value!; const name = String(r.name || '').trim(); if (!name) return
  await guard(async () => {
    const out = await api('/api/code-tools/kinds', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ old_name: r.old, new_name: name })) })
    if (codeKindFilter.value === r.old) codeKindFilter.value = name
    kindRename.value = null; await refreshParts(['codetools'])
    message.value = `类型已改名为「${name}」，${out.count} 段代码自动跟随`
  })
}
async function deleteCodeKind(k: AnyObj) {
  if (!await askConfirm(`删除类型「${k.name}」？有 ${k.count} 段代码在用它，删除后这些代码归入「未分类」，代码本身不删。`)) return
  await guard(async () => {
    const out = await api('/api/code-tools/kinds', { method: 'DELETE', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ name: k.name })) })
    if (codeKindFilter.value === k.name) codeKindFilter.value = ''
    await refreshParts(['codetools'])
    message.value = `类型「${k.name}」已删除，${out.moved_to_uncategorized} 段代码归入未分类`
  })
}
// Mock

function newMockRule() {
  mockEdit.value = { id: null, name: '', method: 'GET', path: '/', status_code: 200,
    headers_text: '{}', body: '{"code": 200}', delay_ms: 0, enabled: true }
  snapEdit('mock', mockEdit.value)
}
function editMockRule(r: AnyObj) {
  mockEdit.value = { ...JSON.parse(JSON.stringify(r)),
    headers_text: JSON.stringify(r.headers || {}) }
  snapEdit('mock', mockEdit.value)
}
async function saveMockRule() {
  clearFieldErrors('mock.')
  const r0 = mockEdit.value!
  if (!String(r0.path || '').trim()) { setFieldError('mock.path', '路径必填，如 /user/{id}')
    message.value = '路径必填，如 /user/{id}'; return }
  if (!inRange(r0.status_code, 100, 599)) { setFieldError('mock.status', '状态码填 100~599（默认 200）')
    message.value = '状态码填 100~599'; return }
  if (!inRange(r0.delay_ms, 0, 5000)) { setFieldError('mock.delay', '延迟填 0~5000 毫秒（默认 0）')
    message.value = '延迟填 0~5000 毫秒'; return }
  await runBusy('saveMock', () => guard(async () => {
    const r = mockEdit.value!
    let headers = {}
    try { headers = JSON.parse(r.headers_text || '{}') }
    catch { setFieldError('mock.headers', '响应头不是合法 JSON，如 {"Content-Type": "application/json"}')
      throw new Error('响应头不是合法 JSON') }
    if (!headers || typeof headers !== 'object' || Array.isArray(headers)) {
      setFieldError('mock.headers', '响应头要填 JSON 对象'); throw new Error('响应头要填 JSON 对象') }
    const bodyText = String(r.body || '').trim()
    if (bodyText.startsWith('{') || bodyText.startsWith('[')) {
      try { JSON.parse(bodyText) } catch {
        setFieldError('mock.body', '响应体看起来是 JSON 但格式不对，检查逗号和引号')
        throw new Error('响应体 JSON 格式不对') }
    }
    const saved = await api(r.id ? `/api/mock-rules/${r.id}` : '/api/mock-rules',
      { method: r.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody({ ...r, headers })) })
    await refreshCurrent()
    message.value = saved?.name && r.name && saved.name !== r.name
      ? `Mock 规则已保存，但名称被改成了「${saved.name}」（原填「${r.name}」）`
      : 'Mock 规则已保存（名称按填写保存）'
    mockEdit.value = null
  }))
}
async function deleteMockRule(r: AnyObj) {
  if (!await askConfirm(`删除 Mock 规则「${r.name || '未命名'}」${r.method} ${r.path}？删除后请求该路径不再按此规则返回。`)) return
  await guard(async () => {
    await api(`/api/mock-rules/${r.id}`, { method: 'DELETE' }); await refreshCurrent()
    message.value = `Mock 规则 ${r.method} ${r.path} 已删除`
  })
}
// 日志
async function loadLogs() {
  await guard(async () => {
    const pid = currentProjectId.value ? `project_id=${currentProjectId.value}&` : ''
    opLogs.value = await api(`/api/operation-logs?${pid}entity_type=${logFilter.value}`)
  })
}
const LOG_ENTITY: AnyObj = { api_case: '接口用例', ui_case: 'UI 用例', environment: '环境',
  suite: '套件', schedule: '定时', variable: '变量', keyword: '关键字',
  assertion_method: '断言方式', assertion_template: '检查点组合（断言组合）',
  case_template: '用例模板', mock_rule: 'Mock 规则', project: '项目',
  project_member: '成员', datasource: '数据源', code_tool: 'Python 代码',
  user: '用户', notify: '通知', redis: 'Redis', backup: '备份' }
const LOG_ACTION: AnyObj = { create: '新建', update: '修改', delete: '删除', copy: '复制',
  import: '导入', sheet_update: '表格修改', reorder: '排序', schedule: '定时触发' }
// Redis / 备份
function validateRedis(): boolean {
  clearFieldErrors('redis.')
  if (!String(redisCfg.value?.redis_host || '').trim()) {
    setFieldError('redis.host', '主机必填，如 127.0.0.1'); message.value = 'Redis 主机必填'; return false }
  if (!inRange(redisCfg.value?.redis_port, 1, 65535)) {
    setFieldError('redis.port', '端口填 1~65535（默认 6379）'); message.value = 'Redis 端口填 1~65535'; return false }
  if (!inRange(redisCfg.value?.redis_db, 0, 1024)) {
    setFieldError('redis.db', '数据库编号填大于等于 0 的整数（默认 0）'); message.value = 'Redis 数据库编号不对'; return false }
  return true
}
async function saveRedis() {
  if (!validateRedis()) return
  await runBusy('saveRedis', () => guard(async () => {
    redisCfg.value = await api('/api/tools/redis-config', { method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(redisCfg.value) })
    redisMsg.value = 'Redis 配置已保存（密码脱敏）'
  }))
}
async function testRedis() {
  await guard(async () => {
    await saveRedis()
    const r = await api('/api/tools/redis/test', { method: 'POST' })
    redisMsg.value = r.message
  })
}
async function searchRedisKeys() {
  await runBusy('redisKeys', () => guard(async () => {
    const r = await api('/api/tools/redis/keys', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pattern: redisPattern.value, limit: 50 }) })
    redisMsg.value = r.message; redisKeys.value = r.keys || []
  }))
}
async function onBackupFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  await runBusy('backupImport', () => guard(async () => {
    let backup: any
    try { backup = JSON.parse(await file.text()) }
    catch { throw new Error('备份文件不是合法 JSON，请选择平台导出的备份文件') }
    const fileCounts = (backup.projects || []).map((pr: AnyObj) =>
      ({ name: pr.name, counts: pr.counts || null }))
    const countText = fileCounts.filter((x: AnyObj) => x.counts).map((x: AnyObj) =>
      `项目「${x.name}」：接口 ${x.counts.api_cases} 条 · UI ${x.counts.ui_cases} 条（${x.counts.ui_steps} 步）· 套件 ${x.counts.suites} 个 · 环境 ${x.counts.environments} 个 · 变量 ${x.counts.variables} 个`).join('\n')
    const modeText = backupMode.value === 'overwrite'
      ? '恢复方式是「覆盖同名项目」：同名项目现有数据会被备份内容覆盖。' : '恢复为新项目。'
    if (!await askConfirm(`备份文件里有：\n${countText || '（旧版备份没有 counts 计数）'}\n${modeText}确定继续？`)) return
    const restored = await api('/api/backup/import', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ backup, mode: backupMode.value }) })
    backupResult.value = { ...restored, file_counts: fileCounts }
    await loadAll(); message.value = '备份恢复完成'
  }))
}
// 用户与成员/项目
const ROLE_LABEL: AnyObj = { admin: '管理员', editor: '编辑者', readonly: '仅查看' }
async function createUser() {
  clearFieldErrors('user.'); userMsg.value = null
  const f = userForm.value
  if (!String(f.username || '').trim()) { setFieldError('user.username', '用户名必填')
    userMsg.value = { kind: 'error', text: '用户名必填' }; return }
  if (String(f.password || '').length < 6) { setFieldError('user.password', '初始密码至少 6 位')
    userMsg.value = { kind: 'error', text: '初始密码至少 6 位' }; return }
  if (f.email && !isEmail(f.email)) { setFieldError('user.email', '邮箱格式不对，如 name@example.com')
    userMsg.value = { kind: 'error', text: '邮箱格式不对' }; return }
  await runBusy('createUser', async () => {
    try {
      const created = await api('/api/users', { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: f.username, password: f.password,
          role: f.role, email: f.email }) })
      let joined = ''
      if (f.project_id) {
        await api(`/api/projects/${f.project_id}/members`, { method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ user_id: created.id, role: f.project_role }) })
        joined = `，已加入项目并设为${ROLE_LABEL[f.project_role]}`
      }
      userMsg.value = { kind: 'ok', text: `用户「${f.username}」已创建${joined}` }
      toast(userMsg.value.text)
      userForm.value = { username: '', password: '', role: 'editor', email: '',
        project_id: null, project_role: 'editor' }
      await refreshCurrent()
    } catch (err) {
      userMsg.value = { kind: 'error', text: String((err as Error).message || err) }
    }
  })
}
async function updateUser(u: AnyObj, patch: AnyObj) {
  if (patch.role && patch.role !== u.role) {
    const ok = await askConfirm(
      `把用户「${u.username}」的全局角色从「${ROLE_LABEL[u.role]}」改成「${ROLE_LABEL[patch.role]}」？` +
      (patch.role === 'admin' ? '\n管理员能管理全部用户与项目，请确认。' : ''))
    if (!ok) { await refreshCurrent(); return }
  }
  if ('is_active' in patch) {
    const ok = await askConfirm(`${patch.is_active ? '启用' : '停用'}用户「${u.username}」？` +
      (patch.is_active ? '' : '停用后该用户不能登录。'))
    if (!ok) return
  }
  userMsg.value = null
  await runBusy('updateUser:' + u.id, async () => {
    try {
      await api(`/api/users/${u.id}`, { method: 'PUT',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) })
      await refreshCurrent()
      userMsg.value = { kind: 'ok', text: `用户「${u.username}」已更新` }
    } catch (err) {
      userMsg.value = { kind: 'error', text: String((err as Error).message || err) }
      await refreshCurrent().catch(() => {})
    }
  })
}
async function resetUserPassword(u: AnyObj) {
  const password = prompt(`为用户 ${u.username} 设置新密码（至少 6 位）`)
  if (!password) return
  if (password.length < 6) { userMsg.value = { kind: 'error', text: '新密码至少 6 位' }; return }
  await updateUser(u, { password })
  if (userMsg.value?.kind === 'ok')
    userMsg.value = { kind: 'ok', text: `用户「${u.username}」密码已重置，旧登录已失效` }
}
async function deleteUser(u: AnyObj) {
  if (!await askConfirm(`删除用户「${u.username}」（${ROLE_LABEL[u.role]}）？删除后不能登录，其项目成员关系一并移除。`)) return
  userMsg.value = null
  await runBusy('deleteUser:' + u.id, async () => {
    try {
      await api(`/api/users/${u.id}`, { method: 'DELETE' }); await refreshCurrent()
      userMsg.value = { kind: 'ok', text: `用户「${u.username}」已删除` }
    } catch (err) { userMsg.value = { kind: 'error', text: String((err as Error).message || err) } }
  })
}
async function addMember() {
  const target = users.value.find(u => u.id === memberForm.value.user_id)
  const existing = members.value.find(m => m.id === memberForm.value.user_id)
  if (existing && existing.role !== memberForm.value.role) {
    const ok = await askConfirm(
      `把「${target?.username || ''}」在当前项目的角色从「${ROLE_LABEL[existing.role]}」` +
      `改成「${ROLE_LABEL[memberForm.value.role]}」？`)
    if (!ok) return
  }
  await runBusy('addMember', () => guard(async () => {
    await api(`/api/projects/${currentProjectId.value}/members`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(memberForm.value) })
    await refreshCurrent(); message.value = `成员「${target?.username || ''}」已设为${ROLE_LABEL[memberForm.value.role]}`
  }))
}
async function removeMember(m: AnyObj) {
  if (!await askConfirm(`把「${m.username}」（项目角色：${ROLE_LABEL[m.role]}）移出当前项目？移出后不能再访问本项目。`)) return
  await guard(async () => {
    await api(`/api/projects/${currentProjectId.value}/members/${m.id}`,
      { method: 'DELETE' })
    await refreshCurrent(); message.value = `「${m.username}」已移出当前项目`
  })
}
async function createProject() {
  clearFieldErrors('project.')
  if (!String(projectForm.value.name || '').trim()) {
    setFieldError('project.name', '项目名必填'); message.value = '项目名必填'; return }
  await runBusy('createProject', () => guard(async () => {
    const p = await api('/api/projects', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(projectForm.value) })
    projectForm.value = { name: '', description: '' }
    message.value = `项目「${p.name}」已创建，你是该项目管理员`
    await switchProject(p.id)
  }))
}
async function deleteProject() {
  if (!currentProject.value) return
  if (!await askConfirm(`删除项目「${currentProject.value.name}」？项目下有用例/环境等数据时会被拦截，不会误删；空项目删除后不可恢复。`)) return
  await guard(async () => {
    await api(`/api/projects/${currentProjectId.value}`, { method: 'DELETE' })
    currentProjectId.value = null; await refreshCurrent()
  })
}
async function changePassword() {
  clearFieldErrors('pwd.')
  if (!pwdForm.value.old_password) { setFieldError('pwd.old', '原密码必填')
    message.value = '原密码必填'; return }
  if (String(pwdForm.value.new_password || '').length < 6) {
    setFieldError('pwd.new', '新密码至少 6 位'); message.value = '新密码至少 6 位'; return }
  await runBusy('changePassword', () => guard(async () => {
    const r = await api('/api/auth/change-password', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pwdForm.value) })
    token.value = r.token; localStorage.setItem('tp_token', r.token)
    pwdForm.value = { old_password: '', new_password: '' }
    message.value = '密码已修改，其他设备登录已失效'
  }))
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
const sheetHintPinned = ref(false)  // 点提示图标固定展开，再点收起；未固定时移出单元格自动消失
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
// 点悬浮提示图标：展开并固定 / 再点收起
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
const sheetNewModule = ref<AnyObj | null>(null)  // 改模块为新名当场提示
function moduleEnMap(): AnyObj {
  try { return JSON.parse(localStorage.getItem('tp_module_en') || '{}') } catch { return {} }
}
function rememberModuleEn(feature: string, en: string) {
  if (!feature || !en) return
  localStorage.setItem('tp_module_en', JSON.stringify({ ...moduleEnMap(), [feature]: en }))
}
function knownModuleEn(feature: string) {
  const hit = [...apiCases.value, ...uiCases.value].find(c => c.fields.feature === feature)
  const m = String(hit?.case_uid || '').match(/^(.+)_\d+$/)
  return m ? m[1] : (moduleEnMap()[feature] || '')
}
function isNewModule(feature: string) {
  const f = String(feature || '').trim()
  return !!f && !allFeatures.value.includes(f)
}
let draftPreviewTimer: any = null
function sheetNewDraft(kind: string) {
  if (!canWrite.value) { message.value = '当前账号只能查看，不能新增'; return }
  sheetDraft.value[kind] = kind === 'api'
    ? { preview: '', module_en: '', fields: { feature: featureFilter.value || '', story: '', order: '', title: '',
        method: 'get', path: '', reruns: 0, is_mock: false, is_true: true } }
    : { preview: '', module_en: '', fields: { feature: uiFeatureFilter.value || '', story: uiStoryFilter.value || '',
        title: '', is_true: true },
        step: { step_name: '', keyword: 'open', by: '', value: '', data: '', index: '' } }
  refreshDraftPreview(kind)
}
async function refreshDraftPreview(kind: string) {
  const d = sheetDraft.value[kind]
  if (!d) return
  const feature = String(d.fields.feature || '').trim()
  if (!feature) { d.preview = ''; return }
  const qs = new URLSearchParams({ feature,
    module_en: d.module_en || knownModuleEn(feature) || suggestModuleEn(feature) })
  if (currentProjectId.value) qs.set('project_id', String(currentProjectId.value))
  try { d.preview = (await api(`/api/cases/id-preview?${qs}`)).case_uid } catch { d.preview = '' }
}
function onDraftFeature(kind: string) {
  const d = sheetDraft.value[kind]
  if (d && !d.module_en) d.module_en = knownModuleEn(d.fields.feature) || suggestModuleEn(d.fields.feature)
  clearTimeout(draftPreviewTimer)
  draftPreviewTimer = setTimeout(() => refreshDraftPreview(kind), 250)
}
async function cancelSheetDraft(kind: string) {
  const d = sheetDraft.value[kind]
  const filled = d && (String(d.fields.title || '').trim() || String(d.fields.feature || '').trim())
  if (filled && !await askConfirm('这条新用例还没保存，取消后填写内容会丢弃。确定取消？')) return
  sheetDraft.value[kind] = null
}
async function saveSheetDraft(kind: string) {
  const d = sheetDraft.value[kind]
  if (!d) return
  if (!String(d.fields.feature || '').trim()) { message.value = '先选模块（或输入新模块名新建），编号会自动生成'; return }
  if (!String(d.fields.title || '').trim()) { message.value = '标题必填'; return }
  const module_en = String(d.module_en || knownModuleEn(d.fields.feature) ||
    suggestModuleEn(d.fields.feature) || '').trim()
  if (isNewModule(d.fields.feature) && !/^[a-z][a-z0-9_]*$/.test(module_en)) {
    message.value = '新模块需要英文名作编号前缀，如 order（小写字母开头）'; return }
  await runBusy('saveDraft:' + kind, () => guard(async () => {
    const fields = kind === 'api' ? { ...d.fields }
      : { ...d.fields, sheet: sheetFilter.value || 'Sheet1', steps: [{ fields: { step_num: 1, ...d.step } }] }
    const saved = await api(`/api/cases/${kind}`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ fields, module_en })) })
    rememberModuleEn(d.fields.feature, module_en)
    const nw = showWarnings(saved.warnings)
    message.value = `已新增 ${saved.case_uid}（与预览一致）${nw ? `，有 ${nw} 条保存警告见上方` : ''}`
    sheetDraft.value[kind] = null
    await refreshCurrent()
  }))
}
const sheetEditing = ref<string>('')
const sheetEditValue = ref<any>('')
const sheetUndo = ref<AnyObj | null>(null)
async function setCaseView(kind: string, v: string) {
  if (caseView.value[kind] === v) return
  const dirty = sheetDirtyCount(kind)
  if ((dirty || sheetDraft.value[kind]) && !await askConfirm(
    `表格里有 ${dirty} 处未保存修改${sheetDraft.value[kind] ? '和一条未保存的新用例' : ''}。\n` +
    '切换视图后修改会保留（黄色），回来点「保存」提交；确定切换？')) return
  caseView.value[kind] = v
  localStorage.setItem(`tp_case_view_${kind}`, v)
}
async function confirmLeaveSheet(): Promise<boolean> {
  const dirty = sheetDirtyCount('api') + sheetDirtyCount('ui')
  const drafts = [sheetDraft.value.api, sheetDraft.value.ui].filter(Boolean).length
  if (!dirty && !drafts) return true
  return askConfirm(`表格里有 ${dirty} 处未保存修改${drafts ? `和 ${drafts} 条未保存的新用例` : ''}。\n` +
    '离开后修改会保留，回来点「保存」提交；确定离开？')
}
function toggleSheetCol(kind: string, field: string, on: boolean) {
  const list = sheetCols.value[kind]
  sheetCols.value[kind] = on ? [...list, field] : list.filter((f: string) => f !== field)
  localStorage.setItem(`tp_sheet_cols_${kind}`, JSON.stringify(sheetCols.value[kind]))
}
function showSheetCols(kind: string, all: boolean) {
  sheetCols.value[kind] = all ? SHEET_COLS[kind].map((c: any[]) => c[0]) : [...SHEET_DEFAULT[kind]]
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
  if (col[0] === 'feature' && isNewModule(String(v || ''))) {
    sheetNewModule.value = { kind, caseUid: c.case_uid, feature: String(v).trim(),
      module_en: knownModuleEn(String(v).trim()) || suggestModuleEn(String(v).trim()) }
  }
}
function confirmSheetNewModule() {
  const m = sheetNewModule.value
  if (!m) return
  if (m.module_en && !/^[a-z][a-z0-9_]*$/.test(m.module_en)) {
    message.value = '模块英文名用小写字母开头，只含小写字母、数字、下划线'; return }
  rememberModuleEn(m.feature, m.module_en)
  message.value = m.module_en
    ? `已记住新模块「${m.feature}」英文名 ${m.module_en}，以后在该模块新建用例编号以它为前缀`
    : `新模块「${m.feature}」还没填英文名，以后新建用例时再填`
  sheetNewModule.value = null
}
async function sheetPaste(kind: string, ev: ClipboardEvent) {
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
  const lines = text.replace(/\r/g, '').split('\n').filter(Boolean)
  const edits = { ...sheetEdits.value }; let pasted = 0; const overflow: AnyObj[] = []
  lines.forEach((line, ri) => {
    const target = pool[startRow + ri]; const vals = line.split('\t')
    if (!target) { // 超出现有行：接口按可见列组装新用例（编号列忽略，自动生成）
      if (kind === 'api') { const fields: AnyObj = { method: 'get', is_true: true, reruns: 0 }
        vals.forEach((val, ci) => { const col = cols[startCol + ci]
          if (col && col[0] !== 'id') fields[col[0]] = val })
        if (fields.feature && fields.title) overflow.push(fields) }
      return }
    vals.forEach((val, ci) => { const col = cols[startCol + ci]
      if (col && col[0] !== 'id') { edits[sheetKey(kind, target.id, col[0])] = val; pasted++ } })
  })
  sheetEdits.value = edits
  let created = 0
  const pasteWarnings: AnyObj[] = []
  for (const fields of overflow) {
    try { const saved = await api('/api/cases/api', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ fields,
        module_en: knownModuleEn(fields.feature) || suggestModuleEn(fields.feature) })) })
      created++; pasteWarnings.push(...(saved.warnings || [])) }
    catch { /* 单行失败不阻断其余，计数如实报 */ } }
  showWarnings(pasteWarnings)
  if (created) await refreshParts(['api', 'dash'])
  message.value = `已粘贴 ${pasted} 格（黄色待保存）` +
    (created ? `，新建 ${created} 条` : '') +
    (overflow.length > created ? `，${overflow.length - created} 行新建失败（查模块/标题）` : '') +
    (kind === 'ui' && lines.length > pool.length - startRow ? '；UI 超出行未新建，请用新增' : '')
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
  await runBusy('saveSheet:' + kind, () => guard(async () => {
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
    const nw = showWarnings(r.warnings)
    message.value = r.errors?.length
      ? `已保存 ${r.saved.length} 条，${r.errors.length} 处有误标红未保存（点红格看原因，改好再保存）${nw ? `，另有 ${nw} 条保存警告见上方` : ''}`
      : `表格已保存 ${r.saved.length} 条${nw ? `，有 ${nw} 条保存警告见上方` : ''}`
    await refreshCurrent()
  }))
}
async function undoSheet() {
  const undo = sheetUndo.value
  if (!undo) return
  if (!await askConfirm('撤销上次表格保存？会把上次保存改过的格子恢复成保存前的值，之后的新修改不受影响。')) return
  await runBusy('undoSheet', () => guard(async () => {
    const rows = undo.before.map((b: AnyObj) => ({
      id: b.id, version: undo.versions[b.id], fields: b.fields,
      steps: [...b.steps, ...(b.deleted_steps || [])] }))
    const r = await api(`/api/cases/${undo.kind}/sheet-save`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ rows })) })
    showWarnings(r.warnings)
    message.value = r.errors?.length ? '撤销时有冲突，请刷新查看' : '已撤销上次表格保存'
    sheetUndo.value = null
    await refreshCurrent()
  }))
}
async function sheetDeleteStep(c: AnyObj, step: AnyObj) {
  if (!await askConfirm(`删掉「${c.case_uid} ${c.fields.title || ''}」的这一步「${step.fields.step_name || step.fields.keyword}」？点保存后才真正删除，保存前可不保存放弃。`)) return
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

function sheetEnterNext(kind: string, c: AnyObj, col: any[], step?: AnyObj, stepIdx?: number) {
  sheetCommit(kind, c, col, step)
  const pool = kind === 'api' ? filteredApi.value : filteredUi.value
  if (kind === 'api') {
    const next = pool[pool.findIndex((x: AnyObj) => x.id === c.id) + 1]
    if (next && col[2]) { sheetEditing.value = sheetKey(kind, next.id, col[0]);
      sheetEditValue.value = sheetVal(kind, next, col[0]) ?? '';
      sheetCell.value = makeSheetCell(kind, next, col) }
    else if (!next) sheetNewDraft('api')
  } else if (step) {
    const steps = uiSheetSteps(c); const ns = steps[(stepIdx ?? steps.findIndex((x: AnyObj) => x.id === step.id)) + 1]
    if (ns && col[2]) { const caseLevel = ['feature','story','title','is_true'].includes(col[0]);
      sheetEditing.value = sheetKey(kind, c.id, col[0], caseLevel ? undefined : ns.id);
      sheetEditValue.value = sheetVal(kind, c, col[0], ns) ?? '' }
  }
}
async function sheetDraftEnter(kind: string) {
  const d = sheetDraft.value[kind]; if (!d) return
  const keep = { feature: d.fields.feature, story: d.fields.story, method: d.fields.method }
  await saveSheetDraft(kind)
  if (!sheetDraft.value[kind]) { sheetNewDraft(kind);
    Object.assign(sheetDraft.value[kind].fields, keep); refreshDraftPreview(kind) }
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
  snapEdit('api', { f: editingApi.value, e: easy.value })
}
// 表单参数类型：默认文本（验证码 1234 保持字符串），选数字/布尔才转换（D-6）
function typedEasy(): AnyObj {
  const out = JSON.parse(JSON.stringify(easy.value))
  for (const grp of ['data', 'params']) for (const row of out[grp] || []) {
    const t = row.type || 'text'; delete row.type
    if (t === 'number' && String(row.value).trim() !== '') row.value = Number(row.value)
    else if (t === 'bool') row.value = ['true', 'True', '1', '是'].includes(String(row.value).trim())
    else row.value = String(row.value ?? '')
  }
  return out
}
function newApi() { debugResult.value = null; wizardStep.value = 1
  advancedMode.value = false; appliedTemplateId.value = null; moduleEn.value = ''
  easy.value = blankEasy()
  editingApi.value = { id: null, fields: { id: '', feature: '', story: '', order: 1, title: '', method: 'get',
    path: '', headers: '', params: '', data: '', json: '', files: '', check: '', expected: '',
    sql_check: '', sql_expected: '', jsonExData: '', sqlExData: '', reExData: '', reruns: 0, is_mock: false, is_true: true } }
  snapEdit('api', { f: editingApi.value, e: easy.value })
}
async function debugApi() {
  debugBusy.value = true; debugResult.value = null
  try {
    debugResult.value = await api('/api/cases/api/debug', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ fields: editingApi.value!.fields,
      easy: advancedMode.value ? undefined : typedEasy(), env_name: envName.value })) })
  } catch (err) { debugResult.value = { status: 'failed',
      failures: [String((err as Error).message || err)], log: [] } }
  finally { debugBusy.value = false }
}
async function saveApi() {
  clearFieldErrors('api.')
  const f = editingApi.value!.fields
  normalizeFeatureStory(f)
  f.title = String(f.title || '').trim(); f.path = String(f.path || '').trim()
  const bad = (k: string, m: string) => failField(k, m)
  if (!f.feature) return bad('api.feature', '模块必填（选已有，或直接手填新名新建，不用回车）')
  if (!f.title) return bad('api.title', '用例名称必填')
  if (f.title.length > TITLE_MAX)
    return bad('api.title', `用例名称太长：${f.title.length}/${TITLE_MAX} 字，删短一点再保存（不会偷偷截断）`)
  if (!f.path) return bad('api.path', '接口地址必填，如 /auth/login')
  if (/\s/.test(f.path) || /%%|[<>"^`{|}]/.test(f.path) ||
      (f.path.includes('://') && !isHttpUrl(f.path.replace(/\{\{[^}]+\}\}/g, 'x'))))
    return bad('api.path', `接口地址格式不对：「${f.path}」不能有空格或非法字符。相对地址如 /auth/login，完整地址如 https://example.com/login`)
  if (!editingApi.value!.id && isNewModule(f.feature) &&
      !/^[a-z][a-z0-9_]*$/.test(String(moduleEn.value || '').trim()))
    return bad('api.module_en', '新模块需要英文名作编号前缀，如 order（小写字母开头）')
  if (f.reruns !== '' && f.reruns !== null && !inRange(f.reruns, 0, 10))
    return bad('api.reruns', '失败重试次数填 0~10 的整数（默认 0）')
  if (f.json && String(f.json).trim() &&
      !String(f.json).includes('{{')) {
    try { JSON.parse(String(f.json)) } catch {
      return bad('api.json', 'JSON 请求体格式不对：检查逗号和引号，如 {"username": "admin"}，改好再保存') }
  }
  if (!advancedMode.value) {
    for (const [i, row] of (easy.value.assertions || []).entries()) {
      for (const param of methodParams('api', row.type))
        if (param.required && !String(row[param.key] ?? '').trim())
          return bad('api.assertions',
            `第 ${i + 1} 条检查「${assertMeta(row.type).label}」的「${param.label}」还没填，填上或删掉这一条（空着保存会被丢掉，看起来像检查了其实没有）`)
    }
    for (const [i, row] of (easy.value.sql_assertions || []).entries())
      if (!!String(row.sql || '').trim() !== !!String(row.expected || '').trim())
        return bad('api.assertions', `第 ${i + 1} 条查库检查要 SQL 和期望包含都填，或整行删掉`)
    for (const [i, row] of (easy.value.extracts || []).entries())
      if (!!String(row.name || '').trim() !== !!String(row.expression || '').trim())
        return bad('api.extracts', `第 ${i + 1} 个保存变量要名字和取法都填，或整行删掉`)
    for (const grp of ['data', 'params']) for (const row of easy.value[grp] || [])
      if (row.type === 'number' && String(row.value).trim() !== '' &&
          Number.isNaN(Number(row.value)))
        return bad('api.path', `参数「${row.key}」选了数字类型，但填的「${row.value}」不是数字`)
  } else if (String(f.check || '').trim() && !String(f.expected || '').trim() &&
             !String(f.check).trim().startsWith('{')) {
    return bad('api.expected', '断言填了但期望值是空的：填上期望值，或清空断言')
  }
  if (!await confirmDuplicateTitle('api', f.title, editingApi.value!.id)) return
  if (!await confirmUndefinedVars()) return
  await runBusy('saveApi', () => guard(async () => {
  const c = editingApi.value!
  const body = JSON.stringify(pidBody({ fields: c.fields,
    module_en: c.id ? undefined : moduleEn.value,
    easy: advancedMode.value ? undefined : typedEasy() }))
  const opts = { method: c.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body }
  const saved = await api(c.id ? `/api/cases/api/${c.id}` : '/api/cases/api', opts)
  await recordTemplateApply('case', saved)
  rememberModuleEn(c.fields.feature, moduleEn.value)
  const nw = showWarnings(saved.warnings)
  await refreshCurrent()
  message.value = `接口用例「${saved.case_uid} ${saved.fields?.title || ''}」已保存${nw ? `，有 ${nw} 条保存警告见上方` : ''}`
  editingApi.value = null; snapEdit('api', null)
  }))
}
function editUi(c: AnyObj) {
  editingUi.value = JSON.parse(JSON.stringify(c)); wizardStep.value = 1
  appliedTemplateId.value = null; snapEdit('ui', editingUi.value)
}
function moveUiStep(i: number, dir: number) {
  const steps = editingUi.value!.steps; const to = i + dir
  if (to < 0 || to >= steps.length) return
  ;[steps[i], steps[to]] = [steps[to], steps[i]]
  steps.forEach((x: AnyObj, n: number) => x.fields.step_num = n + 1)
}
function newUi() { wizardStep.value = 1; appliedTemplateId.value = null; moduleEn.value = ''
  editingUi.value = { id: null, sheet: 'Sheet1', fields: { id: '', feature: '', story: '', title: '', is_true: true },
    steps: [{ fields: { step_num: 1, step_name: '', keyword: 'open', by: '', value: '', data: '', index: null } }] }
  snapEdit('ui', editingUi.value)
}
async function saveUi() {
  clearFieldErrors('ui.')
  const f = editingUi.value!.fields
  normalizeFeatureStory(f); f.title = String(f.title || '').trim()
  const bad = (k: string, m: string) => failField(k, m)
  if (!f.feature) return bad('ui.feature', '模块必填（选已有，或直接手填新名新建，不用回车）')
  if (!f.title) return bad('ui.title', '用例名称必填')
  if (f.title.length > TITLE_MAX)
    return bad('ui.title', `用例名称太长：${f.title.length}/${TITLE_MAX} 字，删短一点再保存（不会偷偷截断）`)
  for (const [i, st] of (editingUi.value!.steps || []).entries()) {
    const kw = st.fields.keyword
    if (stepNeeds(kw).by && (!String(st.fields.by || '').trim() || !String(st.fields.value || '').trim()))
      return bad('ui.steps', `第 ${i + 1} 步「${kw}」还没定位元素：选一种找法并填看到的文字，保存后重开能核对`)
    if (['assert_text', 'assert_alert_text', 'assert_url', 'assert_title'].includes(kw) &&
        !String(st.fields.data || '').trim())
      return bad('ui.steps', `第 ${i + 1} 步检查的期望文字还没填，填上或删掉这一步（空着等于没检查）`)
    if (['extract_text', 'get_attribute'].includes(kw) && !String(st.fields.data || '').trim())
      return bad('ui.steps', `第 ${i + 1} 步提取还没填存成什么变量，如 {'order_no': 'text'}`)
  }
  if (!await confirmDuplicateTitle('ui', f.title, editingUi.value!.id)) return
  if (!await confirmUndefinedVars()) return
  if (!editingUi.value!.id && isNewModule(f.feature) &&
      !/^[a-z][a-z0-9_]*$/.test(String(moduleEn.value || '').trim()))
    return bad('ui.module_en', '新模块需要英文名作编号前缀，如 warehouse（小写字母开头）')
  await runBusy('saveUi', () => guard(async () => {
  const c = editingUi.value!
  const fields = { ...c.fields, sheet: c.sheet, steps: c.steps }
  const opts = { method: c.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
                 body: JSON.stringify(pidBody({ fields, module_en: c.id ? undefined : moduleEn.value })) }
  const saved = await api(c.id ? `/api/cases/ui/${c.id}` : '/api/cases/ui', opts)
  await recordTemplateApply('case', saved)
  rememberModuleEn(c.fields.feature, moduleEn.value)
  const nw = showWarnings(saved.warnings)
  await refreshCurrent()
  message.value = `UI 用例「${saved.case_uid} ${saved.fields?.title || ''}」已保存${nw ? `，有 ${nw} 条保存警告见上方` : ''}`
  editingUi.value = null; snapEdit('ui', null)
  }))
}
function importColLabel(col: string) {
  for (const kind of ['api', 'ui'])
    for (const c of SHEET_COLS[kind]) if (c[0] === col) return c[1]
  return col || '整行'
}
async function onImportFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) await importFile(file)
}
async function onImportDrop(e: DragEvent) {
  const file = e.dataTransfer?.files?.[0]
  if (file) { showImport.value = true; await importFile(file) }
}
async function importFile(file: File) {
  if (!/\.xlsx$/i.test(file.name)) {
    importResult.value = { kind: '', sheets: [], imported: { api: 0, ui: 0 },
      errors: [], conflicts: [], skipped: 0, overwritten: 0,
      detail: `「${file.name}」不是 .xlsx 文件，请选择 Excel 文件（接口 22 列或 UI 12 列）` }
    message.value = importResult.value!.detail; return
  }
  await runBusy('import', async () => {
    try {
      const form = new FormData(); form.append('file', file)
      const qs = `?conflict=${importConflict.value}&project_id=${currentProjectId.value}`
      const r = await fetch(`/api/import${qs}`, { method: 'POST', body: form,
        headers: { Authorization: `Bearer ${token.value}` } })
      let data: any = null
      try { data = await r.json() } catch { /* 非 JSON */ }
      importResult.value = { kind: '', sheets: [], imported: { api: 0, ui: 0 },
        errors: [], conflicts: [], skipped: 0, overwritten: 0, ...(data || {}) }
      if (!r.ok && r.status !== 409)
        importResult.value!.detail = humanDetail(data, `导入失败（${r.status}）`)
      const res: AnyObj = importResult.value!
      if (r.status === 409) message.value = res.detail
      else if (!r.ok) message.value = res.detail
      else message.value = `导入完成：接口 ${res.imported.api} 条 · UI ${res.imported.ui} 条` +
        (res.skipped ? ` · 跳过 ${res.skipped} 条` : '') +
        (res.overwritten ? ` · 覆盖 ${res.overwritten} 条` : '') +
        (res.errors?.length ? ` · ${res.errors.length} 行有误未导入，见下方逐行说明` : '')
      await refreshCurrent()
    } catch (err) {
      importResult.value = { kind: '', sheets: [], imported: { api: 0, ui: 0 },
        errors: [], conflicts: [], skipped: 0, overwritten: 0,
        detail: '导入失败：' + String((err as Error).message || err) }
      message.value = importResult.value.detail
    }
  })
}
async function startRun(body: AnyObj) {
  const run = await api('/api/runs', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body) })
  page.value = 'run'; currentRun.value = run; expandedResult.value = null
  if (run.warning) message.value = '⚠ ' + run.warning
  const timer = setInterval(async () => {
    currentRun.value = await api(`/api/runs/${run.id}`)
    if (currentRun.value?.status === 'finished') { clearInterval(timer); await refreshCurrent() }
  }, 800)
}
async function runApi(ids: number[] = []) {
  if (!canWrite.value) { message.value = '当前账号仅查看，不能执行（执行在本地平台服务上发真实请求）'; return }
  if (!inRange(concurrency.value, 1, 16)) { message.value = '并发数填 1~16 的整数（默认 1 串行）'; return }
  await runBusy('runApi', () => guard(async () => {
    await startRun(pidBody({ case_ids: ids, env_name: envName.value, kind: 'api',
                     concurrency: concurrency.value }))
  }))
}
async function runUi(ids: number[] = []) {
  if (!canWrite.value) { message.value = '当前账号仅查看，不能执行（执行在本地平台服务上用本机 Chrome 跑）'; return }
  await runBusy('runUi', () => guard(async () => {
    await startRun(pidBody({ case_ids: ids, env_name: envName.value, kind: 'ui' }))
  }))
}
function toggleSelect(kind: 'api' | 'ui', id: number, checked: boolean) {
  const list = kind === 'api' ? selectedApi : selectedUi
  list.value = checked ? [...new Set([...list.value, id])] : list.value.filter(x => x !== id)
}
function validateNotify(): boolean {
  clearFieldErrors('notify.')
  const n = notify.value || {}
  const bad = (key: string, msg: string) => { setFieldError(key, msg); notifyMsg.value = msg; scrollToFieldError(key); return false }
  if ((n.dingtalk_enabled || n.dingtalk_webhook) && n.dingtalk_webhook &&
      !String(n.dingtalk_webhook).includes('******') && !isHttpUrl(n.dingtalk_webhook))
    return bad('notify.dingtalk', '钉钉机器人地址要填完整的 http/https 地址')
  if (n.dingtalk_enabled && !n.dingtalk_webhook)
    return bad('notify.dingtalk', '已启用钉钉，先填机器人地址')
  if ((n.wechat_enabled || n.wechat_webhook) && n.wechat_webhook &&
      !String(n.wechat_webhook).includes('******') && !isHttpUrl(n.wechat_webhook))
    return bad('notify.wechat', '企业微信机器人地址要填完整的 http/https 地址')
  if (n.wechat_enabled && !n.wechat_webhook)
    return bad('notify.wechat', '已启用企业微信，先填机器人地址')
  if (n.email_enabled) {
    if (!String(n.smtp_host || '').trim()) return bad('notify.smtp_host', '已启用邮件，先填邮件服务器主机')
    if (!inRange(n.smtp_port, 1, 65535)) return bad('notify.smtp_port', '邮件端口填 1~65535（常用 465/587）')
    if (n.smtp_user && !isEmail(n.smtp_user)) return bad('notify.smtp_user', '邮件账号格式不对')
    const rcpts = String(n.email_recipients || '').split(/[,，;；]/).map(x => x.trim()).filter(Boolean)
    if (!rcpts.length) return bad('notify.recipients', '已启用邮件，先填收件人')
    if (rcpts.some(x => !isEmail(x))) return bad('notify.recipients', '收件人里有邮箱格式不对，多个用逗号分隔')
  } else if (n.smtp_port && !inRange(n.smtp_port, 1, 65535)) {
    return bad('notify.smtp_port', '邮件端口填 1~65535（常用 465/587）')
  }
  if (n.email_from && !isEmail(n.email_from)) return bad('notify.from', '发件人邮箱格式不对')
  if (n.report_link && !isHttpUrl(n.report_link)) return bad('notify.report_link', '报告链接要填完整的 http/https 地址')
  return true
}
async function saveNotify() {
  if (!validateNotify()) throw new Error(notifyMsg.value)
  await runBusy('saveNotify', async () => {
    notify.value = await api('/api/tools/notify-config', { method: 'PUT',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(notify.value) })
    notifyMsg.value = '通知配置已保存（密钥脱敏显示，****** 表示不修改）'
  })
}
async function saveNotifyClick() { await guard(saveNotify) }
async function testNotify(channel = '') {
  if (notifyBusy.value) return
  notifyBusy.value = true; notifyMsg.value = '发送中…'
  try {
    await saveNotify()
    const r = await api('/api/tools/notify-config/test', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ channel }) })
    notifyMsg.value = r.message
  } catch (err) { notifyMsg.value = '发送失败：' + String((err as Error).message || err) }
  finally { notifyBusy.value = false }
}
const shareDays = ref<number | null>(7)
const shareList = ref<AnyObj[]>([])
const shareUrl = ref('')
const allureBusy = ref(false)
async function openRun(r: AnyObj) {
  await guard(async () => {
  currentRun.value = await api(`/api/reports/${r.id}`); expandedResult.value = null
  shareUrl.value = ''; shareList.value = []
  try { shareList.value = await api(`/api/reports/${r.id}/shares`) } catch { /* 列表失败不挡报告 */ }
  page.value = 'run'
  })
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
  await runBusy('createShare', () => guard(async () => {
  const r = await api(`/api/reports/${currentRun.value!.id}/shares`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expires_days: shareDays.value }) })
  shareUrl.value = r.url
  shareList.value = await api(`/api/reports/${currentRun.value!.id}/shares`)
  try { await navigator.clipboard.writeText(r.url); toast('分享链接已生成并复制') }
  catch { toast('分享链接已生成，请手动复制') }
  }))
}
async function revokeShare(s: AnyObj) {
  if (!currentRun.value || !await askConfirm('撤销这条分享链接？撤销后打开链接会显示已失效。')) return
  await runBusy('revokeShare:' + s.id, () => guard(async () => {
    await api(`/api/reports/${currentRun.value!.id}/shares/${s.id}`, { method: 'DELETE' })
    shareList.value = await api(`/api/reports/${currentRun.value!.id}/shares`)
    toast('分享链接已撤销')
  }))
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
  return { id: null, name: '', purpose: '', db_type: 'mysql', host: '',  // 名称/主机/库名不预填假值，空着保存会被拦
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
  snapEdit('env', envEdit.value); scrollToEnvForm()
}
function editEnv(e: AnyObj) {
  if (!canWrite.value) { toast('当前账号仅查看，不能修改环境'); return }
  dsEdit.value = null; envEditActiveDs.value = 0
  envEdit.value = { id: e.id, name: e.name, base_url: e.base_url, mock_url: e.mock_url, _origName: e.name,
    datasources: (e.datasources || []).map((d: AnyObj) =>
      ({ ...d, password: d.password ? '******' : '' })),
    _origDsIds: (e.datasources || []).map((d: AnyObj) => d.id) }
  snapEdit('env', envEdit.value); scrollToEnvForm()
}
function dsTouched(d: AnyObj): boolean {
  return !!(d.id || String(d.name || '').trim() || String(d.host || '').trim() ||
    String(d.db_name || '').trim() || String(d.username || '').trim())
}
function validateDsFields(d: AnyObj, prefix: string, requireFull = false): boolean {
  if (requireFull || dsTouched(d)) {
    if (!String(d.name || '').trim()) { setFieldError(prefix + '.name', '数据源名称必填，如 订单库'); return false }
    if (!String(d.host || '').trim()) { setFieldError(prefix + '.host', '主机必填，如 127.0.0.1（空着保存会变成假配置）'); return false }
    if (d.db_type !== 'redis' && !String(d.db_name || '').trim() &&
        !(d.shard_enabled && String(d.db_template || '').trim())) {
      setFieldError(prefix + '.db_name', '库名必填，如 warehouse_test（分片组可填库名模板代替）'); return false }
    if (!inRange(d.port, 1, 65535)) { setFieldError(prefix + '.port', '端口填 1~65535'); return false }
    if (d.shard_enabled && !inRange(d.shard_count, 1, 1024)) {
      setFieldError(prefix + '.shard_count', '分片数填大于等于 1 的整数'); return false }
    if (d.shard_enabled && d.shard_strategy === 'range' && !inRange(d.shard_range_size, 1, 100000000)) {
      setFieldError(prefix + '.shard_range', '每段大小填大于等于 1 的整数'); return false }
  }
  return true
}
async function saveEnvEdit() {
  clearFieldErrors('env.')
  const e0 = envEdit.value!
  if (!String(e0.name || '').trim()) { setFieldError('env.name', '环境名称必填')
    message.value = '环境名称必填'; return }
  if (e0.base_url && !isHttpUrl(e0.base_url)) { setFieldError('env.base_url', '接口服务地址要填完整的 http/https 地址')
    message.value = '接口服务地址要填完整的 http/https 地址'; return }
  if (e0.mock_url && e0.mock_url !== 'builtin' && !isHttpUrl(e0.mock_url)) {
    setFieldError('env.mock_url', '模拟服务地址点「内建」或填完整的 http/https 地址')
    message.value = '模拟服务地址不对'; return }
  for (const [di, d] of (e0.datasources || []).entries()) {
    if (!dsTouched(d) && (e0.datasources || []).length > 1) {
      failField('env.ds.name',
        `第 ${di + 1} 个数据源什么都没填：填名称、主机、库名，或删掉这一行（空行不会再保存成默认假数据）`)
      return }
    if (!validateDsFields(d, 'env.ds')) {
      const first = Object.values(formErrors.value)[0]
      message.value = `第 ${di + 1} 个数据源：${first || '有字段不对'}`
      scrollToFieldError(); return }
  }
  const e = envEdit.value!
  await runBusy('saveEnv', async () => { try {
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
    await refreshCurrent(); message.value = `环境「${e.name}」已保存`; envEdit.value = null
    snapEdit('env', null)
  } catch (err) {
    applyServerFieldError(err)
    const text = String((err as Error).message || err)
    if (/已存在|重复|unique|duplicate/i.test(text) && !(err as AnyObj)?.data?.field)
      setFieldError('env.name', `环境名「${e.name}」已存在，换个名字或去编辑已有环境`)
    message.value = text
  } })
}
async function deleteEnv(e: AnyObj) {
  if (!await askConfirm(`删除环境「${e.name}」（${(e.datasources || []).length} 个数据源）？删除后不可恢复；被套件/定时引用的会被拦截。`)) return
  await guard(async () => {
    await api(`/api/environments/${e.id}`, { method: 'DELETE' })
    await refreshCurrent(); message.value = `环境「${e.name}」已删除`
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
  snapEdit('ds', dsEdit.value); scrollToEnvForm()
}
function editDs(e: AnyObj, d: AnyObj, j = 0) {
  if (!canWrite.value) { toast('当前账号仅查看，不能修改数据源'); return }
  expandedEnv.value = e.id; envEdit.value = null
  dsEdit.value = { ...d, environment_id: e.id, _origName: d.name, _index: j,
    password: d.password ? '******' : '' }
  snapEdit('ds', dsEdit.value); scrollToEnvForm()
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
  clearFieldErrors('ds.')
  if (!validateDsFields(dsEdit.value!, 'ds', true)) {
    message.value = Object.values(formErrors.value)[0] || '数据源有字段不对'
    scrollToFieldError(); return }
  const d = { ...dsEdit.value! }
  delete d._origName; delete d._index; delete d._previewKey
  await runBusy('saveDs', () => guard(async () => {
    if (d.id) await api(`/api/datasources/${d.id}`, { method: 'PUT',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) })
    else await api(`/api/environments/${d.environment_id}/datasources`,
      { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(d) })
    await refreshCurrent(); message.value = `数据源「${d.name}」已保存`; dsEdit.value = null
    snapEdit('ds', null)
  }))
}
function dsRefCount(name: string) {
  let n = 0
  for (const c of [...apiCases.value, ...uiCases.value]) {
    const text = JSON.stringify(c)
    if (text.includes(`ds:${name}`) || text.includes(`"datasource":"${name}"`) ||
        text.includes(`"datasource": "${name}"`)) n++
  }
  return n
}
async function deleteDs(d: AnyObj, e?: AnyObj) {
  const refs = dsRefCount(d.name)
  const ok = await askConfirm(
    `删除数据源「${d.name}」${e ? `（${e.name} 环境）` : ''}？\n` +
    `前端扫描到 ${refs} 条用例提到它；被用例引用的会被后端拦截并列出影响，不会直接删掉。` +
    (d.is_default ? '\n它是默认库，删除后该环境下一个数据源会自动成为默认库。' : '') +
    '\n删除后不可恢复。')
  if (!ok) return
  await guard(async () => {
    await api(`/api/datasources/${d.id}`, { method: 'DELETE' })
    await refreshCurrent(); message.value = `数据源「${d.name}」已删除`
  })
}
async function removeEnvDsRow(di: number) {
  const d = envEdit.value!.datasources[di]
  if (d.id && !await askConfirm(
    `删除数据源「${d.name}」？保存环境后生效；被用例引用的会被后端拦截。`)) return
  envEdit.value!.datasources.splice(di, 1)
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
const uiAssertDraft = ref<AnyObj>({ type: 'assert_text', by: '', element: '', value: '' })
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
  if (knownModuleEn(feature)) return knownModuleEn(feature)
  if (MODULE_EN_MAP[feature]) return MODULE_EN_MAP[feature]
  const slug = String(feature || '').toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_+|_+$/g, '')
  return slug
}
function onFeatureInput(feature: string) {
  moduleEn.value = suggestModuleEn(feature)
}
function assertTypeNote(type: string) {
  if (type === 'status_code') return '这是 HTTP 状态码（接口返回的第一行，如 200 成功、404 没找到），不是响应体里的业务码。'
  if (type === 'code') return '这是响应体里的业务码字段 code（如 {"code": 200}），不是 HTTP 状态码；两者常要分开检查。'
  if (type === 'contains') return '在整个响应文字里找这段话，找到就算对。'
  if (type === 'field_equals') return '取响应里某个字段，和期望值比对；字段可填 data.name 这样的路径。'
  if (type === 'time') return '接口耗时上限，超过就算不对。'
  return ''
}
function extractPathNote(row: AnyObj) {
  if (row.type === 'jsonpath')
    return `保存「${row.name || '变量名'}」← 从返回里取字段路径 ${row.expression || '（还没填，如 data.token）'}`
  if (row.type === 'regex') return `保存「${row.name || '变量名'}」← 从返回文字里按样子找`
  return `保存「${row.name || '变量名'}」← 查数据库取第一行`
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
      await refreshCurrent()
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
const HUMAN_ASSERT: AnyObj = { status_code: '返回状态码是（HTTP）', code: '业务返回码是（响应体 code）',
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
async function goPage(key: string) {
  if (key !== page.value && !await confirmLeaveSheet()) return
  if (key !== page.value && anyEditDirty() &&
      !await askConfirm('当前有未保存的修改，切走后修改还留着，回来继续改；确定切走？')) return
  page.value = key
}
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
  for (const param of methodParams('ui', d.type))
    if (param.required && !String(d[param.key] ?? '').trim()) {
      message.value = `检查「${uiAssertMeta(d.type).label}」的「${param.label}」还没填，填上再加检查点`
      return }
  editingUi.value.steps.push({ fields: {
    step_num: editingUi.value.steps.length + 1,
    step_name: uiAssertMeta(d.type).label, keyword: d.type,
    by: d.by || '', value: d.element || '', data: d.value || '', index: null } })
  message.value = `已加检查点「${uiAssertMeta(d.type).label}」，回步骤区可调顺序与内容`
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
      by: a.by || '',
      value: a.element || '', data: a.value || '', index: null } })
  }
  message.value = `已套用 UI 检查点组合（断言组合）「${t.name}」，断言步已加到步骤末尾`
}
function extractMeta(t: string) { return EXTRACT_TYPES.find(x => x.value === t) || EXTRACT_TYPES[0] }

// 变量池：全局 -> 当前环境覆盖 -> 最近提取覆盖；保密变量脱敏
const varPool = computed(() => {
  const pool: Record<string, AnyObj> = {}
  for (const v of variables.value.filter((x: AnyObj) => (x.scope || 'global') === 'global'))
    pool[v.name] = { value: v.value, source: v.is_secret ? '全局变量 · 保密' : '全局变量' }
  for (const v of variables.value.filter((x: AnyObj) => x.scope === 'env' && x.env_name === envName.value))
    pool[v.name] = { value: v.value, source: `环境变量 · ${envName.value}${v.is_secret ? ' · 保密' : ''}` }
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
function varSource(name: string): AnyObj | null {
  return dash.value.variable_sources?.[name] || null
}
function varChipClass(name: string) {
  const src = varSource(name)
  if (src?.multi_source) return 'multi'
  if (varPool.value[name] || src?.defined?.length || src?.extract_sources?.length) return 'has'
  return 'missing'
}
function varChipSuffix(name: string) {
  const src = varSource(name)
  if (src?.multi_source) return ' · 多来源'
  if (!varPool.value[name] && src?.extract_sources?.length) return ' · 待提取'
  if (!varPool.value[name] && !src?.defined?.length && !src?.extract_sources?.length)
    return ' · 未定义'
  return ''
}
function varChipTitle(name: string) {
  const hit = varPool.value[name]
  const summary = varSource(name)?.source_summary
  if (summary) return hit ? `${summary}\n当前值：${hit.value}（${hit.source}）` : summary
  return hit ? `${name} = ${hit.value}（${hit.source}）`
             : `${name} 未定义：没有用例提取它、变量管理里也没有，运行时会原样发出`
}
function openVarPicker(apply: (name: string) => void) { varPickerTarget.value = apply }
function pickVariable(name: string) {
  varPickerTarget.value?.(name); varPickerTarget.value = null
}

async function applyCaseTemplate(t: AnyObj) {
  const cur = t.kind === 'api' ? editingApi.value : editingUi.value
  const filled = cur && (String(cur.fields.title || '').trim() ||
    String(cur.fields.path || '').trim() ||
    (t.kind === 'ui' && (cur.steps || []).some((x: AnyObj) =>
      String(x.fields.step_name || '').trim() || String(x.fields.data || '').trim())))
  if (filled && !await askConfirm(
    `套用模板「${t.name}」会覆盖当前已填的标题/地址/步骤等内容，覆盖后不能撤销。确定套用？`)) return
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
  message.value = `已套用模板「${t.name}」（已覆盖表单内容），改模板不会回写本用例`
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
    await refreshCurrent()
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
  copyText(refs.map(r => `${r.case_uid} ${r.title}`).join('\n'), '影响清单')
}

// 关键字增删改查
const filteredKeywords = computed(() => keywords.value.filter(k =>
  (!keywordCategory.value || k.category === keywordCategory.value) &&
  (!keywordQuery.value || k.name.includes(keywordQuery.value) ||
   (k.description || '').includes(keywordQuery.value))))
function newKeyword() {
  keywordEdit.value = { id: null, name: '', category: '操作', description: '', steps: [] }
  snapEdit('keyword', keywordEdit.value)
}
function editKeyword(k: AnyObj) {
  keywordEdit.value = JSON.parse(JSON.stringify(k)); snapEdit('keyword', keywordEdit.value)
}
async function saveKeyword() {
  clearFieldErrors('keyword.')
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(keywordEdit.value?.name || '')) {
    setFieldError('keyword.name', '只能用字母、数字、下划线，且不能以数字开头')
    message.value = '关键字名只能用字母、数字、下划线，且不能以数字开头'; return }
  await runBusy('saveKeyword', () => guard(async () => {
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
            await refreshCurrent()
          }, `/api/keywords/${k.id}/impact`)
        return
      }
      throw err
    }
    await refreshCurrent(); message.value = '关键字已保存'; keywordEdit.value = null
  }))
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
      await refreshCurrent()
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
    await refreshCurrent(); message.value = '关键字已按删前备份恢复'; 
  })
}

function uiTemplateSkeleton() {
  return [
    { fields: { step_num: 1, step_name: '打开页面', keyword: 'open', by: '', value: '', data: '/login', index: null } },
    { fields: { step_num: 2, step_name: '断言成功提示', keyword: 'assert_text', by: 'xpath',
        value: "//div[@role='alert']", data: '新增成功', index: null } },
  ]
}
function newCaseTemplate(kind = 'api') {
  caseTemplateEdit.value = { id: null, name: '', kind, description: '',
    fields: kind === 'api' ? { method: 'get', path: '' } : {},
    steps: kind === 'ui' ? uiTemplateSkeleton() : [] }
  snapEdit('template', caseTemplateEdit.value)
}
function setTemplateKind(kind: string) {
  if (!caseTemplateEdit.value) return
  caseTemplateEdit.value.kind = kind
  if (kind === 'ui' && !caseTemplateEdit.value.steps?.length)
    caseTemplateEdit.value.steps = uiTemplateSkeleton()
}
async function saveCaseTemplate() {
  clearFieldErrors('template.')
  if (!String(caseTemplateEdit.value?.name || '').trim()) {
    setFieldError('template.name', '模板名称必填'); message.value = '模板名称必填'; return }
  await runBusy('saveTemplate', () => guard(async () => {
    const t = caseTemplateEdit.value!
    await api(t.id ? `/api/case-templates/${t.id}` : '/api/case-templates',
      { method: t.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody(t)) })
    await refreshCurrent(); message.value = '用例模板已保存'; caseTemplateEdit.value = null
  }))
}
async function saveAsTemplate(kind: string, c: AnyObj) {
  const name = prompt('模板名称', `${c.fields.title || c.case_uid}模板`)
  if (!name) return
  await guard(async () => {
    await api('/api/case-templates/from-case', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ kind, case_id: c.id, name })) })
    await refreshCurrent(); message.value = `已存为用例模板「${name}」`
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
      await refreshCurrent(); message.value = `模板「${t.name}」已删除（已建用例不受影响）`; 
    }
    if (!detail.impact?.total_cases) {
      if (await askConfirm(`删除模板「${t.name}」？没有用例引用它，已建用例不受影响；删除后不可恢复。`)) await doDelete(false)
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

// 一句话预览：把步骤/检查翻成人话，维护者看报告、不会写代码的人核对流程都用它
function humanValue(v: any) {
  const t = String(v ?? '').trim()
  if (!t) return '（还没填）'
  const m = t.match(/text\(\)='([^']+)'/) || t.match(/\[\.='([^']+)'\]/) ||
    t.match(/contains\(text\(\),'([^']+)'\)/) || t.match(/placeholder='([^']+)'/)
  return m ? m[1] : (t.length > 28 ? t.slice(0, 28) + '…' : t)
}
function uiStepSentence(f: AnyObj): string {
  const kw = f.keyword || '', data = humanValue(f.data), el = humanValue(f.value)
  const name = String(f.step_name || '').trim()
  const map: AnyObj = {
    open: `打开「${data !== '（还没填）' ? data : el}」`,
    login: '登录（用填好的账号）', click: `点击「${name || el}」`,
    double_click: `双击「${name || el}」`, right_click: `右键点击「${name || el}」`,
    input: `输入「${data}」`, clear: `清空「${name || el}」`,
    wait: `等 ${data} 秒`, shot: '截图留证', refresh: '刷新页面',
    assert_text: `看到「${data}」`, assert_alert_text: `弹窗写着「${data}」`,
    assert_element_exist: `页面上有「${name || el}」`,
    assert_url: `网址里有「${data}」`, assert_title: `标题里有「${data}」`,
    extract_text: `把页面文字存成变量（${data}）`,
    get_attribute: `把元素属性存成变量（${data}）`,
    select_by_text: `选择「${data}」`, enter: '按回车',
  }
  if (map[kw]) return map[kw]
  const desc = keywords.value.find((k: AnyObj) => k.name === kw)?.description
  return name || desc || kw || '（还没选动作）'
}
function uiStepsPreview(steps: AnyObj[]) {
  return (steps || []).map(x => uiStepSentence(x.fields || x)).join(' → ') || '还没加步骤'
}
function assertSentence(kind: string, row: AnyObj): string {
  const type = row.type || row.keyword || ''
  const v = humanValue(row.value ?? row.data ?? row.expected)
  const map: AnyObj = {
    status_code: `返回状态码是 ${v}`, code: `业务返回码是 ${v}`,
    contains: `返回里有「${v}」`, time: `返回要快于 ${v} 毫秒`,
    field_equals: `字段 ${humanValue(row.field)} 是「${v}」`,
    field_type: `字段 ${humanValue(row.field)} 是 ${v} 类型`,
    sql_contains: `数据库里能查到「${v}」`,
    assert_text: `页面上能看到「${v}」`, assert_alert_text: `弹窗写着「${v}」`,
    assert_element_exist: '页面上有这个元素',
    assert_url: `网址里有「${v}」`, assert_title: `页面标题里有「${v}」`,
  }
  return '检查点：' + (map[type] || `${methodOptions(kind, type)[0]?.label || type} ${v}`)
}
function suggestVarName(name: string): string {
  let v = String(name || '').trim().replace(/[-\s.]+/g, '_')
    .replace(/[^A-Za-z0-9_]/g, '').replace(/_+/g, '_').replace(/^_+|_+$/g, '')
  if (!v) v = 'my_var'
  if (/^[0-9]/.test(v)) v = 'var_' + v
  return v
}
const ROLE_HELP: AnyObj = {
  admin: '管理员：能看、能改、能执行，还能管成员和用户',
  editor: '编辑者：能看、能改用例和环境、能执行，不能管成员',
  readonly: '仅查看：只能看和导出，不能改、不能执行',
}
const VAR_TAB_HELP: AnyObj = {
  global: '全局变量：所有环境都能用，如固定账号名。',
  env: '环境变量：只在所选环境生效，同名时盖过全局变量（环境覆盖），如测试环境的地址和账号。',
  extracted: '提取变量：执行时从接口返回或页面文字里取出来存下的值，如登录后的 token、页面上的单号；后面用 {{变量名}} 引用。',
  used: '最近使用：按被多少条用例引用排序（不是按时间），方便看哪些变量最常用、删之前影响多大。',
}
function addUiExtractStep(kind: 'text' | 'attr') {
  if (!editingUi.value) return
  const kw = kind === 'text' ? 'extract_text' : 'get_attribute'
  if (!keywords.value.some((k: AnyObj) => k.name === kw)) {
    message.value = `当前项目没有「${kw}」关键字，去「数据-关键字」新增后再用`; return }
  editingUi.value.steps.push({ fields: {
    step_num: editingUi.value.steps.length + 1,
    step_name: kind === 'text' ? '把页面文字存成变量' : '把元素属性存成变量',
    keyword: kw, by: '', value: '',
    data: kind === 'text' ? "{'order_no': 'text'}" : "{'row_id': 'data-id'}", index: null } })
  message.value = kind === 'text'
    ? '已加一步：选好要取文字的元素，把 order_no 改成你要的变量名，后面步骤用 {{order_no}}'
    : '已加一步：选好元素，把 row_id 改成变量名、data-id 改成属性名，后面步骤用 {{row_id}}'
}
const usedVars = computed(() => {
  const counts: AnyObj = {}
  for (const c of [...apiCases.value, ...uiCases.value])
    for (const n of new Set(varRefsIn(JSON.stringify(c)))) counts[n] = (counts[n] || 0) + 1
  return Object.entries(counts).map(([name, count]) => ({ name, count: count as number,
    source: dash.value.variable_sources?.[name]?.source_summary ||
      varPool.value[name]?.source || '未定义：没有用例提取它、变量管理里也没有，运行时会原样发出' }))
    .sort((a, b) => b.count - a.count)
})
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
  if (codeEdit.value) return saveCodeTool()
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
onMounted(() => {
  window.addEventListener('input', onFormEditClearError, true)
  window.addEventListener('change', onFormEditClearError, true)
})
function onBeforeUnload(e: BeforeUnloadEvent) {
  const dirty = sheetDirtyCount('api') + sheetDirtyCount('ui') +
    [sheetDraft.value.api, sheetDraft.value.ui].filter(Boolean).length
  if (dirty || anyEditDirty()) { e.preventDefault(); e.returnValue = '' }
}
onMounted(() => window.addEventListener('beforeunload', onBeforeUnload))
onUnmounted(() => window.removeEventListener('beforeunload', onBeforeUnload))
onUnmounted(() => window.removeEventListener('keydown', onGlobalKeydown))

</script>

<template>
<div v-if="!token" class="loginwrap" :class="{ dark }">
  <div class="card logincard">
    <div class="logo" style="padding:0 0 6px"><i>✓</i><b>TestPlatform</b></div>
    <h1 style="font-size:20px;margin:8px 0">{{ hasUsers ? '登录' : '创建管理员账号' }}</h1>
    <p class="mut" v-if="!hasUsers">系统还没有用户，创建的第一个账号为管理员（全部权限+用户管理）。</p>
    <div class="form" style="grid-template-columns:1fr;margin-top:14px">
      <div class="field"><label>用户名 *</label><input v-model="loginForm.username" autofocus @keyup.enter="doLogin"></div>
      <div class="field"><label>密码 *</label><input type="password" v-model="loginForm.password" @keyup.enter="doLogin"></div>
    </div>
    <p class="mut" v-if="loginError" style="color:var(--bad);margin-top:10px">{{ loginError }}</p>
    <button class="btn" style="width:100%;margin-top:16px" :disabled="loginBusy" @click="doLogin">
      {{ loginBusy ? '提交中…' : hasUsers ? '登录' : '创建并登录' }}</button>
  </div>
</div>
<div v-else class="app" :class="{ dark, writebusy: pendingWrites > 0, readonlymode: !canWrite, navclosed: !navOpen }">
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
      <button v-for="n in g.items" :key="n.key" class="navitem" :class="{ on: page === n.key }" @click="goPage(n.key)">
        <span>{{ n.label }}</span>
      </button>
    </template>
    <button @click="dark = !dark"><span>{{ dark ? '浅色模式' : '深色模式' }}</span></button>
    <div class="foot">{{ currentUser?.username }} · {{ ({admin:'管理员',editor:'编辑者',readonly:'仅查看'} as AnyObj)[currentUser?.role] || '' }}<br>
      <button class="chip" @click="logout()">退出登录</button><br>
      Django + Vue3<br>Excel 无损导入导出</div>
  </nav>

  <div class="main">
    <button class="chip navtoggle" @click="toggleNav" :aria-expanded="navOpen"
      :title="navOpen ? '收起左侧导航' : '展开左侧导航'">{{ navOpen ? '收起导航' : '展开导航' }}</button>
    <div class="toasts"><div v-for="t in toasts" :key="t.id" class="toast" :class="t.kind"
      @click="toasts = toasts.filter(x => x.id !== t.id)">{{ t.kind === 'ok' ? '✓ ' : '⚠ ' }}{{ t.text }}</div></div>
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
    <div v-if="pendingWrites" class="saveprogress" role="status">
      保存中…已等 {{ writeSeconds }} 秒，请不要重复点；慢的时候要等十几秒，按钮会在完成后自动恢复</div>
    <p v-if="myRole === 'readonly'" class="mut" style="margin-bottom:10px;color:var(--warn)">
      当前项目你只能查看与导出，新建、修改、执行需要编辑权限。</p>
    <div v-if="saveWarnings.length" class="savewarnings" role="alert">
      <div class="savewarnings-head"><b>已保存，但有 {{ saveWarnings.length }} 条保存警告</b>
        <span class="mut">不改也能存，运行时可能报错或分不清，建议按下面逐条处理</span>
        <button class="chip" @click="saveWarnings = []">知道了，关闭</button></div>
      <ul><li v-for="(w, i) in saveWarnings" :key="i">
        <span class="tag warn">{{ WARNING_LABEL[w.type] || '警告' }}</span>
        <span v-if="w.case_uid" class="mono mut">{{ w.case_uid }}</span> {{ w.message || w.name }}</li></ul>
    </div>

    <section v-if="page === 'dash'">
      <div class="top"><h1>工作台</h1><span class="sp"></span>
        <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
        <button class="btn ghost" @click="openImport">导入用例</button>
        <button class="btn" :disabled="!canWrite || isBusy('runApi')"
          :title="canWrite ? '在本地平台服务上发真实请求执行' : '仅查看账号不能执行'"
          @click="runApi()">▶ 接口全部执行</button>
        <button class="chip" v-if="!showGuide" @click="showGuide = true">新手引导</button>
        <div class="sub">接口 {{ dash.api_cases ?? apiCases.length }} 条 · UI {{ dash.ui_cases ?? uiCases.length }} 条（{{ dash.ui_steps ?? uiCases.reduce((n: number, c: AnyObj) => n + (c.steps?.length || 0), 0) }} 步）· 套件 {{ dash.suites ?? suites.length }} 个 · 定时 {{ dash.schedules ?? schedules.length }} 个（启用 {{ dash.schedules_enabled ?? schedules.filter(x => x.enabled).length }}）· 关键字 {{ dash.keywords ?? keywordTotal }} 个 · Python 函数 {{ dash.code_tools ?? codeTools.length }} 个 · Mock {{ dash.mock_rules ?? mockRules.length }} 条 · 检查点组合 {{ dash.assertion_templates ?? assertionTemplates.length }} 个 · 用例模板 {{ dash.case_templates ?? caseTemplates.length }} 个 · 数字读工作台统计，与各列表同源</div>
      </div>
      <div class="card guidecard" v-if="showGuide">
        <div class="sect">新手三步 <button class="chip" style="float:right" @click="hideGuide">知道了，收起</button></div>
        <div class="guidesteps">
          <div><b>1. 选环境</b><p class="mut">环境就是被测系统地址（如测试环境）；先在右上角选好，没有就去建。</p>
            <button class="chip" @click="goPage('env')">去环境与数据库</button></div>
          <div><b>2. 备好用例</b><p class="mut">导入 Excel（接口 22 列 / UI 12 列），或新建一条填完保存。</p>
            <button class="chip" @click="openImport">导入用例</button>
            <button class="chip" @click="goPage('api')">新建接口用例</button></div>
          <div><b>3. 执行看报告</b><p class="mut">点执行后在本地平台服务上真实跑，报告只显示真实结果，没有示例数据。</p>
            <button class="chip" :disabled="!canWrite" :title="canWrite ? '' : '仅查看账号不能执行'"
              @click="runApi()">接口全部执行</button>
            <button class="chip" @click="goPage('run')">看测试报告</button></div>
        </div>
        <p class="mut" style="margin-top:10px">术语一句话：<b>用例</b>一条要测的事 · <b>断言</b>检查结果对不对 ·
          <b>提取</b>把返回值存成变量给后面用 · <b>变量</b>可复用的值（如 token） ·
          <b>套件</b>一组用例打包一起跑 · <b>Mock</b>模拟接口返回 · <b>环境</b>被测系统地址与数据库配置。</p>
      </div>
      <div class="grid">
        <div class="card stat blue clickcard" role="button" tabindex="0" title="进入接口用例"
          @click="goPage('api')" @keydown="cardKey($event, () => goPage('api'))"><div class="c2tile"><svg viewBox="0 0 24 24"><path d="m9 9-5 3 5 3M15 9l5 3-5 3"/></svg></div>
          <div><div class="n">{{ dash.api_cases ?? apiCases.length }}</div><div class="t">接口用例</div></div></div>
        <div class="card stat purple clickcard" role="button" tabindex="0" title="进入 UI 用例"
          @click="goPage('ui')" @keydown="cardKey($event, () => goPage('ui'))"><div class="c2tile"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="14" rx="2"/><path d="M3 9h18M8 21h8"/></svg></div>
          <div><div class="n">{{ dash.ui_cases ?? uiCases.length }}</div><div class="t">UI 用例 · {{ dash.ui_steps ?? uiCases.reduce((n: number, c: AnyObj) => n + (c.steps?.length || 0), 0) }} 步</div></div></div>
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
            <p class="mut">SQL 断言 {{ dash.assertion_stats?.api.sql_cases ?? 0 }} 条 · 接口检查点组合 {{ dash.assertion_stats?.api.templates ?? 0 }} 个</p></div>
          <div class="clickcard" role="button" tabindex="0" title="查看 UI 用例，在用例里配断言"
            @click="goAssertionTemplates('ui')" @keydown="cardKey($event, () => goAssertionTemplates('ui'))"><span class="tag ui">UI 断言</span>
            <div class="num" style="margin-top:8px">{{ dash.assertion_stats?.ui.cases_with_assert ?? 0 }} 条用例带断言</div>
            <p class="mut">断言步 {{ dash.assertion_stats?.ui.assert_steps ?? 0 }} 步 · UI 检查点组合 {{ dash.assertion_stats?.ui.templates ?? 0 }} 个</p></div>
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
            <td><span class="tag" :class="x.status === 'passed' ? 'ok' : x.status === 'skipped' ? 'warn' : 'bad'">{{ statusLabel(x.status) }}</span></td>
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
        <button class="btn ghost" @click="openImport">导入用例</button>
        <button class="btn ghost" title="导出当前项目全部接口用例（不受筛选影响），文件 api_cases.xlsx"
          @click="exportCases('api')">导出全部用例</button>
        <button class="btn ghost" @click="download('/api/template/api', 'api_template.xlsx', '接口用例模板已下载：api_template.xlsx（22 列）')">下载用例模板</button>
        <button class="btn" @click="newApi">＋ 新建用例</button>
        <div class="sub">Excel 22 列，导入导出无损往返；导出为当前项目全部（不受筛选影响）。执行在本地平台服务上发真实请求。</div></div>
      <div class="toolbar">
        <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
        <label class="mut">并发数（默认 1）
          <input type="number" min="1" max="16" v-model.number="concurrency" style="width:58px;padding:6px 8px;border:1px solid var(--line);border-radius:999px;background:var(--panel)"></label>
        <button class="btn" :disabled="!selectedApi.length || !canWrite || isBusy('runApi')"
          :title="canWrite ? '在本地平台服务上执行选中用例' : '仅查看账号不能执行'"
          @click="runApi(selectedApi)">▶ 执行选中（{{ selectedApi.length }}）</button>
        <button class="btn ghost" :disabled="!canWrite || isBusy('runApi')"
          :title="canWrite ? '在本地平台服务上执行全部接口用例' : '仅查看账号不能执行'"
          @click="runApi()">▶ 全部执行</button>
        <button class="chip" :disabled="!selectedApi.length || !canWrite" @click="batchCases('api','enable')">批量启用</button>
        <button class="chip" :disabled="!selectedApi.length || !canWrite" @click="batchCases('api','disable')">批量停用</button>
        <button class="chip" :disabled="!selectedApi.length || !canWrite" @click="batchCases('api','delete')">批量删除</button>
        <span class="mut">并发 1 为串行（默认）；并发 &gt;1 时变量不跨用例传递，含变量提取/引用的用例有顺序依赖，执行时会给出提示。列表里拖拽行可重排顺序并自动保存（编号不变）。</span></div>
      <div class="toolbar"><span class="mut">当前环境：{{ envName }}（右上角可切换）</span><span class="searchwrap"><input class="search" v-model="queryInput" placeholder="搜索标题 / 路径 / 模块（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('api')" @keyup.esc="searchClear('api')"><button v-if="queryInput" class="searchclear" title="清空搜索" aria-label="清空搜索" @click="searchClear('api')">×</button></span>
        <button class="chip" :class="{ on: !featureFilter }" @click="featureFilter = ''">全部</button>
        <button v-for="f in features" :key="f" class="chip" :class="{ on: featureFilter === f }" @click="featureFilter = f">{{ f }}</button></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: caseView.api === 'sheet' }" @click="setCaseView('api', 'sheet')">表格视图</button>
        <button class="chip" :class="{ on: caseView.api === 'list' }" @click="setCaseView('api', 'list')">列表视图</button>
        <template v-if="caseView.api === 'sheet'">
          <button class="btn" :disabled="!canWrite" @click="sheetNewDraft('api')">＋ 新增一条用例</button>
          <button class="btn" :disabled="!canWrite || !sheetDirtyCount('api') || isBusy('saveSheet:api')"
            :title="isBusy('saveSheet:api') ? '保存中…' : '保存表格修改'" :aria-busy="isBusy('saveSheet:api')"
            @click="saveSheet('api')">保存</button>
          <span class="mut" v-if="sheetDirtyCount('api')">{{ sheetDirtyCount('api') }} 处未保存修改（黄色）</span>
          <button class="chip" v-if="sheetUndo?.kind === 'api'" @click="undoSheet">撤销上次保存</button>
          <button class="chip" @click="showSheetCols('api', true)">全部列</button>
          <button class="chip" @click="showSheetCols('api', false)">常用列</button>
          <button class="chip" @click="showSheetCols('ui', true)">全部列</button>
          <button class="chip" @click="showSheetCols('ui', false)">常用列</button>
          <details class="colpick"><summary class="chip">显示列</summary>
            <div class="colpickbox">
              <label v-for="col in SHEET_COLS.api" :key="col[0]">
                <input type="checkbox" :checked="sheetCols.api.includes(col[0])"
                  @change="toggleSheetCol('api', col[0], ($event.target as HTMLInputElement).checked)">
                {{ col[1] }}</label>
            </div></details>
          <span class="mut">点格直接改，回车到下一行，可粘贴多行；悬浮才出提示图标，复杂字段在提示里填原始写法。</span>
        </template>
      </div>
      <div class="card guidecard" v-if="sheetNewModule?.kind === 'api'">
        <b>新模块「{{ sheetNewModule.feature }}」</b>
        <p class="mut" style="margin:6px 0">这条用例编号 {{ sheetNewModule.caseUid }} 不变；新模块需要英文名，
          以后在该模块新建用例时作编号前缀（如 order 生成 order_0001）。</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <input class="mono" v-model="sheetNewModule.module_en" placeholder="模块英文名，如 order"
            style="max-width:220px;padding:8px 11px;border:1px solid var(--line);border-radius:9px;background:var(--panel)">
          <button class="btn" @click="confirmSheetNewModule">记住英文名</button>
          <button class="chip" @click="sheetNewModule = null">稍后再填</button>
          <button class="chip" @click="setCaseView('api', 'list')">去列表新增用例</button>
        </div>
      </div>
      <div v-if="caseView.api === 'sheet'" class="sheetwrap"
        @paste="sheetPaste('api', $event)" @dragover.prevent @drop.prevent="onImportDrop">
        <div class="card sheetcard" @scroll="sheetLeave"><table class="sheetgrid">
          <tr><th class="rn"></th><th v-for="col in visibleCols('api')" :key="col[0]"
            :class="{ 'freeze-id': col[0] === 'id', 'freeze-title': col[0] === 'title' }">{{ col[1] }}</th></tr>
          <tr v-for="(c, ri) in filteredApi" :key="c.id">
            <td class="rn">{{ ri + 3 }}</td>
            <td v-for="col in visibleCols('api')" :key="col[0]"
              :class="{ 'freeze-id': col[0] === 'id', 'freeze-title': col[0] === 'title',
                        dirty: sheetKey('api', c.id, col[0]) in sheetEdits,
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
                @click.stop="sheetCornerToggle('api', c, col, undefined, undefined, $event)">?</button>
              <template v-if="sheetEditing === sheetKey('api', c.id, col[0])">
                <select v-if="['method','is_true','is_mock'].includes(col[0])" v-model="sheetEditValue"
                  @blur="sheetCommit('api', c, col)" @keyup.enter="sheetEnterNext('api', c, col)">
                  <option v-for="o in (col[0] === 'method' ? ['get','post','put','delete','patch'] : [true, false])"
                    :key="String(o)" :value="o">{{ col[0] === 'method' ? o : (o ? '是' : '否') }}</option></select>
                <input v-else v-model="sheetEditValue" autofocus
                  @blur="sheetCommit('api', c, col)" @keyup.enter="sheetEnterNext('api', c, col)"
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
                :placeholder="col[0] === 'feature' ? '选已有模块，或输入新名新建' : col[1]"
                @input="col[0] === 'feature' && onDraftFeature('api')" @change="col[0] === 'feature' && refreshDraftPreview('api')" @keyup.enter="sheetDraftEnter('api')">
              <span v-else class="mut">保存后补</span>
            </td>
          </tr>
          <tr v-if="sheetDraft.api"><td class="rn"></td>
            <td :colspan="visibleCols('api').length">
              <button class="btn" :disabled="isBusy('saveDraft:api')" @click="saveSheetDraft('api')">保存</button>
              <button class="chip" @click="cancelSheetDraft('api')">取消</button>
              <span class="mut">编号 {{ sheetDraft.api.preview || '选模块后生成' }}，保存后一致</span>
              <template v-if="isNewModule(sheetDraft.api.fields.feature)">
                <span class="mut">新模块需英文名（编号前缀）：</span>
                <input class="mono" v-model="sheetDraft.api.module_en" placeholder="如 order"
                  style="max-width:180px" @input="onDraftFeature('api')">
              </template></td></tr>
        </table>
        <datalist id="api-feature-list"><option v-for="f in features" :key="f" :value="f"></option></datalist>
        <div class="empty" v-if="!filteredApi.length && !sheetDraft.api">
          没有符合条件的接口用例，可能是搜索/模块筛选太严
          <button class="chip" @click="clearFilters('api')">一键清除全部筛选</button>
          <button class="chip" :disabled="!canWrite" @click="sheetNewDraft('api')">＋ 新增一条用例</button></div></div>
        <aside v-if="sheetHintOpen && sheetHintCell?.kind === 'api'" class="hintcard"
          :style="{ top: sheetHintPos.top + 'px', left: sheetHintPos.left + 'px' }"
          @mouseenter="sheetHintEnter" @mouseleave="sheetHintLeave">
          <button class="xbtn" style="float:right" title="关闭提示" aria-label="关闭提示" @click="sheetHintClose">×</button>
          <b>{{ sheetHintCell.header }}</b>
          <p class="mut">{{ sheetHintCell.caseUid }}{{ sheetHintCell.simple ? ' · 点格直接改' : ' · 在下面填，改黄后保存' }}</p>
          <p>{{ guideEntry('api', sheetHintCell.field)?.description || '按原框架格式填写。' }}</p>
          <p class="mut">举例：<span class="mono">{{ guideEntry('api', sheetHintCell.field)?.example || '—' }}</span></p><p class="mut" v-if="!sheetHintCell.simple">熟手可直接填原始写法，与列表里人话拼装等效，保存后以这里为准。</p>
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
      <div v-if="caseView.api === 'list'" class="card" style="padding:4px 6px;overflow-x:auto"><table class="listtable">
        <tr><th></th><th>编号</th><th>标题</th><th>模块</th><th>场景</th><th>请求</th><th>断言</th><th>启用</th><th></th></tr>
        <tr v-for="c in pagedApi.rows" :key="c.id" class="clickable dragrow"
          :data-drag-id="c.id"
          :class="{ dragging: dragState?.kind === 'api' && dragState.id === c.id,
                    'drag-over': dragState?.kind === 'api' && dragState.overId === c.id && dragState.id !== c.id }"
          @pointerdown="rowPointerDown('api', c, $event)"
          @click="rowClick(() => editApi(c))">
          <td><input type="checkbox" :checked="selectedApi.includes(c.id)" @click.stop
            @change="toggleSelect('api', c.id, ($event.target as HTMLInputElement).checked)"></td>
          <td class="mono">{{ c.fields.id }}</td><td>{{ c.fields.title }}</td>
          <td class="mut wrapcell" :title="c.fields.feature">{{ c.fields.feature }}</td>
          <td class="mut wrapcell" :title="c.fields.story">{{ c.fields.story }}</td>
          <td><span class="tag" :class="String(c.fields.method).toLowerCase()">{{ String(c.fields.method || '').toUpperCase() }}</span>
              <span class="mono"> {{ c.fields.path }}</span></td>
          <td><span class="tag" :class="assertSummary(c).kind === '无断言' ? 'warn' : 'ok'">{{ assertSummary(c).kind }}</span>
              <span v-if="assertSummary(c).sql" class="tag warn" title="含 SQL 断言，执行时连接环境数据库校验">SQL 断言</span></td>
          <td><span class="tag" :class="c.fields.is_true ? 'ok' : 'warn'">{{ c.fields.is_true ? '启用' : '停用' }}</span></td>
          <td style="white-space:nowrap"><button class="chip" :disabled="!canWrite"
              :title="canWrite ? '在本地平台服务上执行这一条' : '仅查看账号不能执行'"
              @click.stop="runApi([c.id])">执行</button>
            <button class="chip" :disabled="!canWrite" @click.stop="copyCase('api', c.id)">复制</button>
            <button class="chip" :disabled="!canWrite" @click.stop="saveAsTemplate('api', c)">存模板</button>
            <button class="chip" :disabled="!canWrite" @click.stop="deleteCase('api', c)">删除</button></td></tr>
      </table>
      <div class="empty" v-if="!filteredApi.length">没有符合条件的接口用例，可能是搜索/模块筛选太严
        <button class="chip" @click="clearFilters('api')">一键清除全部筛选</button>
        <button class="chip" :disabled="!canWrite" @click="newApi">＋ 新建用例</button></div>
      <div class="pager" v-if="pagedApi.total">
        <span class="mut">筛选后共 {{ pagedApi.total }} 条（全部 {{ apiCases.length }} 条） · 第 {{ pagedApi.cur }} / {{ pagedApi.totalPages }} 页</span>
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
            <div class="field"><label>模块 *</label>
              <ComboBox v-model="editingApi.fields.feature" :options="allFeatures" noun="模块"
                :disabled="!canWrite" placeholder="选已有模块，或输入新名新建模块"
                @input="onFeatureInput" />
              <div class="fielderror" data-errkey="api.feature" v-if="fieldError('api.feature')">{{ fieldError('api.feature') }}</div></div>
            <div class="field"><label>场景</label>
              <ComboBox v-model="editingApi.fields.story" :options="allStories" noun="场景"
                :disabled="!canWrite" placeholder="选已有场景，或输入新名新建场景" /></div>
            <div class="field"><label>用例名称 *</label><input v-model="editingApi.fields.title">
              <div class="help">一句话说清测什么 · {{ (editingApi.fields.title || '').length }}/{{ TITLE_MAX }} 字</div>
              <div class="fielderror" data-errkey="api.title" v-if="fieldError('api.title')">{{ fieldError('api.title') }}</div></div>
            <div class="field"><label>用例编号</label>
              <input class="mono" :value="editingApi.id ? editingApi.fields.id : (apiIdPreview || '选模块后显示')"
                readonly tabindex="-1" aria-readonly="true">
              <div class="help">选模块后显示编号，如 login_0009；删掉的编号不会再用</div></div>
            <div class="field" v-if="!editingApi.id"><label>模块英文名（编号前缀，可改）{{ isNewModule(editingApi.fields.feature) ? ' *' : '' }}</label>
              <input class="mono" v-model="moduleEn" placeholder="如 login / order">
              <div class="help">{{ isNewModule(editingApi.fields.feature)
                ? '新模块必填：编号前缀，如填 order 生成 order_0001' : '编号前缀，如填 order 生成 order_0001' }}</div>
              <div class="fielderror" data-errkey="api.module_en" v-if="fieldError('api.module_en')">{{ fieldError('api.module_en') }}</div></div>
            <div class="field"><label>执行顺序（默认 1，数字小先跑）</label>
              <input type="number" v-model.number="editingApi.fields.order"></div>
            <div class="field"><label>是否启用（默认启用）</label>
              <select v-model="editingApi.fields.is_true"><option :value="true">启用</option>
                <option :value="false">停用</option></select></div>
          </div>
        </div>
        <div>
          <div class="form">
            <div class="field"><label>请求方式（默认 get）</label>
              <select v-model="editingApi.fields.method"><option>get</option><option>post</option>
                <option>put</option><option>delete</option><option>patch</option></select></div>
            <div class="field"><label>接口地址 *
              <button class="varbtn" type="button"
                @click="openVarPicker(n => editingApi!.fields.path += '{{' + n + '}}')">插入变量</button></label>
              <input class="mono" v-model="editingApi.fields.path" list="api-path-suggest" placeholder="点选已有地址或手写，如 /auth/login">
              <div class="help">相对地址即可，前面自动拼环境地址</div>
              <div class="fielderror" data-errkey="api.path" v-if="fieldError('api.path')">{{ fieldError('api.path') }}</div></div>
            <div class="field"><label>失败重试次数（默认 0）</label>
              <input type="number" v-model.number="editingApi.fields.reruns">
              <PickChips :options="[{label:'不重试',value:0},{label:'重试 1 次',value:1},{label:'重试 3 次',value:3}]"
                @pick="(v: any) => editingApi!.fields.reruns = v" />
              <div class="help">失败后重试次数，0 不重试</div>
              <div class="fielderror" data-errkey="api.reruns" v-if="fieldError('api.reruns')">{{ fieldError('api.reruns') }}</div></div>
            <div class="field"><label>走模拟服务（Mock，默认否）</label>
              <select v-model="editingApi.fields.is_mock"><option :value="true">是（走环境里配的模拟地址）</option>
                <option :value="false">否</option></select></div>
          </div>
          <template v-if="!advancedMode">
            <div v-for="grp in [['headers','请求头','如 Authorization'],['params','网址参数','如 page'],['data','表单参数','如 username']]"
              :key="grp[0]">
              <div class="sect" style="margin-top:16px">{{ grp[1] }}</div>
              <div class="fielderror" :data-errkey="'api.' + grp[0]" v-if="fieldError('api.' + grp[0])">{{ fieldError('api.' + grp[0]) }}</div>
              <div class="kvrow" :class="{ typed: grp[0] !== 'headers' }" v-for="(row, i) in easy[grp[0]]" :key="i">
                <div><label>参数名</label><input class="mono" v-model="row.key" :placeholder="grp[2]" :list="'kv-key-' + grp[0]"></div>
                <div><label>参数值
                  <button class="varbtn" type="button"
                    @click="openVarPicker(n => row.value = (row.value || '') + '{{' + n + '}}')">插入变量</button></label>
                  <input class="mono" v-model="row.value">
                  <PickChips :options="KV_VALUE_PICKS[grp[0]]" @pick="(v: any) => row.value = v" /></div>
                <div v-if="grp[0] !== 'headers'"><label>类型</label>
                  <select v-model="row.type">
                    <option :value="undefined">文本（默认）</option>
                    <option value="text">文本</option><option value="number">数字</option>
                    <option value="bool">布尔（是/否）</option></select>
                  <div class="help">验证码这类纯数字默认按文本发，不会被改成数字</div></div>
                <button class="xbtn" title="删掉这一行" aria-label="删掉这一行" @click="easy[grp[0]].splice(i, 1)">×</button>
              </div>
              <button class="addrow" @click="easy[grp[0]].push({ key: '', value: '', type: 'text' })">＋ 加一行</button>
            </div>
            <div class="field full" style="margin-top:12px"><label>JSON 请求体（可选）</label>
              <textarea class="mono" rows="3" v-model="editingApi.fields.json"
                placeholder='{"name": "测试仓库"}'></textarea>
              <PickChips :options="JSON_BODY_PICKS"
                @pick="(v: any) => editingApi!.fields.json = v" />
              <div class="help">填 JSON 对象；与表单参数二选一常用</div>
              <div class="fielderror" data-errkey="api.json" v-if="fieldError('api.json')">{{ fieldError('api.json') }}</div></div>
            <div class="sect" style="margin-top:16px">文件上传（可选多行）</div>
            <div class="kvrow files" v-for="(row, i) in easy.files" :key="i">
              <div><label>字段名</label><input class="mono" v-model="row.field" placeholder="file">
                <PickChips :options="['file', 'image', 'attachment']" @pick="(v: any) => row.field = v" /></div>
              <div><label>文件名（可空）</label><input class="mono" v-model="row.filename"></div>
              <div><label>服务器本地路径</label><input class="mono" v-model="row.path">
                <PickChips :options="['/data/upload/demo.xlsx']" @pick="(v: any) => row.path = v" /></div>
              <button class="xbtn" title="删掉这一行" aria-label="删掉这一行" @click="easy.files.splice(i, 1)">×</button>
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
              <span class="mut" style="font-weight:400">套用检查点组合：</span>
              <button class="chip" v-for="t in assertionTemplates.filter(x => (x.kind || 'api') === 'api')" :key="t.id"
                :class="{ on: appliedAssertionId === t.id }"
                @click="applyAssertionTemplate(t)">{{ t.name }}</button>
              <span class="mut" v-if="!assertionTemplates.filter(x => (x.kind || 'api') === 'api').length">组合库暂无接口检查点组合</span></div>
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
              <button class="xbtn" title="删掉这一条检查" aria-label="删掉这一条检查"
                @click="easy.assertions.splice(i, 1)">×</button>
              <p class="mut" style="grid-column:1/-1;margin:0">{{ assertSentence('api', row) }}</p>
              <p class="mut" v-if="assertTypeNote(row.type)" style="grid-column:1/-1">{{ assertTypeNote(row.type) }}</p>
            </div>
            <div class="fielderror" data-errkey="api.assertions" v-if="fieldError('api.assertions')">{{ fieldError('api.assertions') }}</div>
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
              <button class="xbtn" title="删掉这一行" aria-label="删掉这一行" @click="easy.sql_assertions.splice(i, 1)">×</button>
            </div>
            <button class="addrow" @click="easy.sql_assertions.push({ sql: '', expected: '', datasource: '', shard_key: '' })">＋ 再加一条查库检查</button>
            <div class="toolbar" style="margin-top:12px">
              <span class="mut">这组检查点以后还要用？存进组合库（可选）：</span>
              <input v-model="comboSaveName" placeholder="组合名称，如 登录成功检查" style="max-width:220px">
              <button class="chip" :disabled="!canWrite" @click="saveAssertionsAsCombo('api')">存为检查点组合</button>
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
                <button class="xbtn" title="删掉这一行" aria-label="删掉这一行" @click="easy.extracts.splice(i, 1)">×</button>
              </div>
              <div class="field"><label>{{ extractMeta(row.type).title }}</label>
                <input class="mono" v-model="row.expression" :placeholder="extractMeta(row.type).ph">
                <PickChips :options="extractPicks(row.type)" @pick="(v: any) => row.expression = v" />
                <div class="help">{{ extractPathNote(row) }}</div></div>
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
            <div class="fielderror" data-errkey="api.extracts" v-if="fieldError('api.extracts')">{{ fieldError('api.extracts') }}</div>
            <button class="addrow" @click="easy.extracts.push({ type: 'jsonpath', name: '', expression: '' })">＋ 再保存一个</button>
          </template>
          <div class="form" v-else>
            <div class="field full"><label>断言（高级原始值）</label><textarea class="mono" rows="3" v-model="editingApi.fields.check"></textarea></div>
            <div class="field full"><label>期望值（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.expected"></textarea>
              <div class="fielderror" data-errkey="api.expected" v-if="fieldError('api.expected')">{{ fieldError('api.expected') }}</div></div>
            <div class="field full"><label>SQL 断言（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.sql_check"></textarea></div>
            <div class="field full"><label>sql_期望值（高级原始值）</label><textarea class="mono" rows="2" v-model="editingApi.fields.sql_expected"></textarea></div>
            <div class="field"><label>提取变量（高级原始值）</label><input class="mono" v-model="editingApi.fields.jsonExData"></div>
            <div class="field"><label>SQL 提取（高级原始值）</label><input class="mono" v-model="editingApi.fields.sqlExData"></div>
            <div class="field"><label>正则提取（高级原始值）</label><input class="mono" v-model="editingApi.fields.reExData"></div>
          </div>
        </div>
        <div class="varrefs" v-if="editingVarRefs().length">
          <span class="mut">引用变量（绿=有来源，黄=多来源会互相覆盖，红=未定义运行时原样发出；悬停看来源）：</span>
          <span v-for="name in editingVarRefs()" :key="name" class="varchip"
            :class="varChipClass(name)" :title="varChipTitle(name)">{{ varLabel(name) }}{{ varChipSuffix(name) }}</span>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <button class="btn" :disabled="!canWrite || isBusy('saveApi')"
            :title="isBusy('saveApi') ? '保存中…' : '保存接口用例'" :aria-busy="isBusy('saveApi')"
            @click="saveApi">保存</button>
          <button class="btn ghost" @click="cancelEdit('api', { f: editingApi, e: easy }, () => editingApi = null)">取消</button>
          <span class="sp" style="flex:1"></span>
          <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
          <button class="btn ghost" :disabled="debugBusy || !canWrite" @click="debugApi">{{ debugBusy ? '试运行中…' : '▶ 试运行' }}</button></div>
        <p class="mut" style="margin-top:6px">保存时后台把多行填写组装回 Excel 原 22 列格式；试运行执行当前表单（不保存、只跑一次）。函数调用/OCR 说明见填写说明页。</p>
        <div v-if="debugResult" style="margin-top:12px">
          <div class="sect">试运行结果
            <span class="tag" :class="debugResult.status === 'passed' ? 'ok' : 'bad'">{{ statusLabel(debugResult.status) }}</span>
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
        <button class="btn ghost" @click="openImport">导入用例</button>
        <button class="btn ghost" title="导出当前项目全部 UI 用例（不受筛选影响），文件 ui_cases.xlsx"
          @click="exportCases('ui')">导出全部用例</button>
        <button class="btn ghost" @click="download('/api/template/ui', 'ui_template.xlsx', 'UI 用例模板已下载：ui_template.xlsx（12 列）')">下载用例模板</button>
        <button class="btn" @click="newUi">＋ 新建用例</button>
        <div class="sub">Excel 12 列，导出为当前项目全部（不受筛选影响）。执行在本地平台服务上用本机 Chrome 跑，步骤结果与失败截图在报告里看；本地无 Chrome 时如实报错。</div></div>
      <div class="toolbar">
        <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
        <button class="btn" :disabled="!selectedUi.length || !canWrite || isBusy('runUi')"
          :title="canWrite ? '在本地平台服务上用本机 Chrome 执行' : '仅查看账号不能执行'"
          @click="runUi(selectedUi)">▶ 执行选中（{{ selectedUi.length }}）</button>
        <button class="btn ghost" :disabled="!canWrite || isBusy('runUi')"
          :title="canWrite ? '在本地平台服务上用本机 Chrome 执行全部' : '仅查看账号不能执行'"
          @click="runUi()">▶ 全部执行</button>
        <button class="chip" :disabled="!selectedUi.length || !canWrite" @click="batchCases('ui','enable')">批量启用</button>
        <button class="chip" :disabled="!selectedUi.length || !canWrite" @click="batchCases('ui','disable')">批量停用</button>
        <button class="chip" :disabled="!selectedUi.length || !canWrite" @click="batchCases('ui','delete')">批量删除</button>
        <span class="mut">登录关键字打开所选环境地址；打开页面填相对路径也会自动拼环境地址。列表拖拽行可重排并自动保存。</span></div>
      <div class="toolbar"><span class="mut">当前环境：{{ envName }}（右上角可切换）</span><span class="searchwrap"><input class="search" v-model="uiQueryInput" placeholder="搜索编号 / 名称，如 warehouse / 创建仓库（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('ui')" @keyup.esc="searchClear('ui')"><button v-if="uiQueryInput" class="searchclear" title="清空搜索" aria-label="清空搜索" @click="searchClear('ui')">×</button></span>
        <button class="chip" :class="{ on: !uiFeatureFilter }" @click="uiFeatureFilter = ''; uiStoryFilter = ''">全部模块</button>
        <button v-for="f in uiFeatures" :key="f" class="chip" :class="{ on: uiFeatureFilter === f }"
          @click="uiFeatureFilter = f; uiStoryFilter = ''">{{ f }}</button></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: !uiStoryFilter }" @click="uiStoryFilter = ''">全部场景</button>
        <button v-for="st in uiStories" :key="st" class="chip" :class="{ on: uiStoryFilter === st }"
          @click="uiStoryFilter = st">{{ st }}</button>
        <span class="mut">页签：</span>
        <button class="chip" :class="{ on: !sheetFilter }" @click="sheetFilter = ''">全部页签</button>
        <button v-for="s in sheets" :key="s" class="chip" :class="{ on: sheetFilter === s }" @click="sheetFilter = s">{{ s }}</button></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: caseView.ui === 'sheet' }" @click="setCaseView('ui', 'sheet')">表格视图</button>
        <button class="chip" :class="{ on: caseView.ui === 'list' }" @click="setCaseView('ui', 'list')">列表视图</button>
        <template v-if="caseView.ui === 'sheet'">
          <button class="btn" :disabled="!canWrite" @click="sheetNewDraft('ui')">＋ 新增一条用例</button>
          <button class="btn" :disabled="!canWrite || !sheetDirtyCount('ui') || isBusy('saveSheet:ui')"
            :title="isBusy('saveSheet:ui') ? '保存中…' : '保存表格修改'" :aria-busy="isBusy('saveSheet:ui')"
            @click="saveSheet('ui')">保存</button>
          <span class="mut" v-if="sheetDirtyCount('ui')">{{ sheetDirtyCount('ui') }} 处未保存修改（黄色）</span>
          <button class="chip" v-if="sheetUndo?.kind === 'ui'" @click="undoSheet">撤销上次保存</button>
          <details class="colpick"><summary class="chip">显示列</summary>
            <div class="colpickbox">
              <label v-for="col in SHEET_COLS.ui" :key="col[0]">
                <input type="checkbox" :checked="sheetCols.ui.includes(col[0])"
                  @change="toggleSheetCol('ui', col[0], ($event.target as HTMLInputElement).checked)">
                {{ col[1] }}</label>
            </div></details>
          <span class="mut">按页签分组、一条用例多步；删步后步号自动重排，关键字只能下拉选。</span>
        </template>
      </div>
      <div class="card guidecard" v-if="sheetNewModule?.kind === 'ui'">
        <b>新模块「{{ sheetNewModule.feature }}」</b>
        <p class="mut" style="margin:6px 0">这条用例编号 {{ sheetNewModule.caseUid }} 不变；新模块需要英文名，
          以后在该模块新建用例时作编号前缀（如 warehouse 生成 warehouse_0001）。</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <input class="mono" v-model="sheetNewModule.module_en" placeholder="模块英文名，如 warehouse"
            style="max-width:220px;padding:8px 11px;border:1px solid var(--line);border-radius:9px;background:var(--panel)">
          <button class="btn" @click="confirmSheetNewModule">记住英文名</button>
          <button class="chip" @click="sheetNewModule = null">稍后再填</button>
          <button class="chip" @click="setCaseView('ui', 'list')">去列表新增用例</button>
        </div>
      </div>
      <div v-if="caseView.ui === 'sheet'" class="toolbar">
        <button class="chip" :class="{ on: !sheetFilter }" @click="sheetFilter = ''">全部页签</button>
        <button v-for="s in sheets" :key="s" class="chip" :class="{ on: sheetFilter === s }"
          @click="sheetFilter = s">{{ s }}</button>
      </div>
      <div v-if="caseView.ui === 'sheet'" class="sheetwrap"
        @paste="sheetPaste('ui', $event)" @dragover.prevent @drop.prevent="onImportDrop">
        <div class="card sheetcard" @scroll="sheetLeave"><table class="sheetgrid">
          <tr><th class="rn"></th><th v-for="col in visibleCols('ui')" :key="col[0]"
            :class="{ 'freeze-id': col[0] === 'id', 'freeze-title': col[0] === 'title' }">{{ col[1] }}</th><th></th></tr>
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
                :class="{ 'freeze-id': col[0] === 'id', 'freeze-title': col[0] === 'title',
                          dirty: sheetKey('ui', c.id, col[0], step.id) in sheetEdits || sheetKey('ui', c.id, col[0]) in sheetEdits,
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
                  @click.stop="sheetCornerToggle('ui', c, col, step, si, $event)">?</button>
                <template v-if="sheetEditing === sheetKey('ui', c.id, col[0], step.id) || sheetEditing === sheetKey('ui', c.id, col[0])">
                  <select v-if="col[0] === 'keyword'" v-model="sheetEditValue"
                    @blur="sheetCommit('ui', c, col, step)" @keyup.enter="sheetEnterNext('ui', c, col, step, si)">
                    <option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option></select>
                  <select v-else-if="['by','is_true'].includes(col[0])" v-model="sheetEditValue"
                    @blur="sheetCommit('ui', c, col, step)" @keyup.enter="sheetEnterNext('ui', c, col, step, si)">
                    <option v-for="o in (col[0] === 'by' ? ['xpath','css selector','id','name','class name','tag name','link text','partial link text'] : [true, false])"
                      :key="String(o)" :value="o">{{ col[0] === 'by' ? byLabel(String(o)) : (o ? '是' : '否') }}</option></select>
                  <input v-else v-model="sheetEditValue" autofocus
                    @blur="sheetCommit('ui', c, col, step)" @keyup.enter="sheetEnterNext('ui', c, col, step, si)"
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
                  <option v-for="o in ['xpath','css selector','id','name']" :key="o" :value="o">{{ byLabel(o) }}</option></select>
                <select v-else-if="col[0] === 'is_true'" v-model="sheetDraft.ui.fields.is_true">
                  <option :value="true">是</option><option :value="false">否</option></select>
                <input v-else-if="['feature','story','title'].includes(col[0])" v-model="sheetDraft.ui.fields[col[0]]"
                  :list="col[0] === 'feature' ? 'ui-feature-list' : undefined"
                  :placeholder="col[0] === 'feature' ? '选已有模块，或输入新名新建' : col[1]"
                  @input="col[0] === 'feature' && onDraftFeature('ui')" @change="col[0] === 'feature' && refreshDraftPreview('ui')">
                <input v-else v-model="sheetDraft.ui.step[col[0]]" :placeholder="col[1]">
              </td>
              <td><button class="chip" @click="cancelSheetDraft('ui')">取消</button></td></tr>
            <tr><td class="rn"></td><td :colspan="visibleCols('ui').length + 1">
              <button class="btn" :disabled="isBusy('saveDraft:ui')" @click="saveSheetDraft('ui')">保存</button>
              <span class="mut">编号 {{ sheetDraft.ui.preview || '选模块后生成' }}</span>
              <template v-if="isNewModule(sheetDraft.ui.fields.feature)">
                <span class="mut">新模块需英文名（编号前缀）：</span>
                <input class="mono" v-model="sheetDraft.ui.module_en" placeholder="如 warehouse"
                  style="max-width:180px" @input="onDraftFeature('ui')">
              </template></td></tr>
          </template>
        </table>
        <datalist id="ui-feature-list"><option v-for="f in uiFeatures" :key="f" :value="f"></option></datalist>
        <div class="empty" v-if="!filteredUi.length && !sheetDraft.ui">
          没有符合条件的 UI 用例，可能是搜索/模块/场景/页签筛选太严
          <button class="chip" @click="clearFilters('ui')">一键清除全部筛选</button>
          <button class="chip" :disabled="!canWrite" @click="sheetNewDraft('ui')">＋ 新增一条用例</button></div></div>
        <aside v-if="sheetHintOpen && sheetHintCell?.kind === 'ui'" class="hintcard"
          :style="{ top: sheetHintPos.top + 'px', left: sheetHintPos.left + 'px' }"
          @mouseenter="sheetHintEnter" @mouseleave="sheetHintLeave">
          <button class="xbtn" style="float:right" title="关闭提示" aria-label="关闭提示" @click="sheetHintClose">×</button>
          <b>{{ sheetHintCell.header }}</b>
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
      <div v-if="caseView.ui === 'list'" class="card" style="padding:4px 6px;overflow-x:auto"><table class="listtable">
        <tr><th></th><th>编号</th><th>标题</th><th>模块</th><th>场景</th><th>步骤</th><th>启用</th><th></th></tr>
        <tr v-for="c in pagedUi.rows" :key="c.id" class="clickable dragrow"
          :data-drag-id="c.id"
          :class="{ dragging: dragState?.kind === 'ui' && dragState.id === c.id,
                    'drag-over': dragState?.kind === 'ui' && dragState.overId === c.id && dragState.id !== c.id }"
          @pointerdown="rowPointerDown('ui', c, $event)"
          @click="rowClick(() => editUi(c))">
          <td><input type="checkbox" :checked="selectedUi.includes(c.id)" @click.stop
            @change="toggleSelect('ui', c.id, ($event.target as HTMLInputElement).checked)"></td>
          <td class="mono">{{ c.fields.id }}</td><td>{{ c.fields.title }}</td>
          <td class="mut wrapcell" :title="c.fields.feature">{{ c.fields.feature }}</td>
          <td class="mut wrapcell" :title="c.fields.story">{{ c.fields.story }}</td>
          <td class="mut">{{ c.steps.length }} 步</td>
          <td><span class="tag" :class="c.fields.is_true ? 'ok' : 'warn'">{{ c.fields.is_true ? '启用' : '停用' }}</span></td>
          <td style="white-space:nowrap"><button class="chip" :disabled="!canWrite"
              :title="canWrite ? '在本地平台服务上用本机 Chrome 执行这一条' : '仅查看账号不能执行'"
              @click.stop="runUi([c.id])">执行</button>
            <button class="chip" :disabled="!canWrite" @click.stop="copyCase('ui', c.id)">复制</button>
            <button class="chip" :disabled="!canWrite" @click.stop="saveAsTemplate('ui', c)">存模板</button>
            <button class="chip" :disabled="!canWrite" @click.stop="deleteCase('ui', c)">删除</button></td></tr>
      </table>
      <div class="empty" v-if="!filteredUi.length">没有符合条件的 UI 用例，可能是搜索/模块/场景/页签筛选太严
        <button class="chip" @click="clearFilters('ui')">一键清除全部筛选</button>
        <button class="chip" :disabled="!canWrite" @click="newUi">＋ 新建用例</button></div>
      <div class="pager" v-if="pagedUi.total">
        <span class="mut">筛选后共 {{ pagedUi.total }} 条（全部 {{ uiCases.length }} 条） · 第 {{ pagedUi.cur }} / {{ pagedUi.totalPages }} 页</span>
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
          <div class="field"><label>模块 *</label>
            <ComboBox v-model="editingUi.fields.feature" :options="allFeatures" noun="模块"
              :disabled="!canWrite" placeholder="选已有模块，或输入新名新建模块"
              @input="onFeatureInput" />
            <div class="fielderror" data-errkey="ui.feature" v-if="fieldError('ui.feature')">{{ fieldError('ui.feature') }}</div></div>
          <div class="field"><label>场景</label>
            <ComboBox v-model="editingUi.fields.story" :options="allStories" noun="场景"
              :disabled="!canWrite" placeholder="选已有场景，或输入新名新建场景" /></div>
          <div class="field"><label>用例名称 *</label><input v-model="editingUi.fields.title">
            <div class="help">{{ (editingUi.fields.title || '').length }}/{{ TITLE_MAX }} 字</div>
            <div class="fielderror" data-errkey="ui.title" v-if="fieldError('ui.title')">{{ fieldError('ui.title') }}</div></div>
          <div class="field"><label>用例编号</label>
            <input class="mono" :value="editingUi.id ? editingUi.fields.id : (uiIdPreview || '选模块后显示')" readonly tabindex="-1" aria-readonly="true">
            <div class="help">选模块后显示编号，如 warehouse_0009；删掉的编号不会再用</div></div>
          <div class="field" v-if="!editingUi.id"><label>模块英文名（编号前缀，可改）{{ isNewModule(editingUi.fields.feature) ? ' *' : '' }}</label>
            <input class="mono" v-model="moduleEn" placeholder="如 warehouse">
            <div class="help">{{ isNewModule(editingUi.fields.feature)
              ? '新模块必填：编号前缀，如填 warehouse 生成 warehouse_0001' : '编号前缀，如填 warehouse 生成 warehouse_0001' }}</div>
            <div class="fielderror" data-errkey="ui.module_en" v-if="fieldError('ui.module_en')">{{ fieldError('ui.module_en') }}</div></div>
          <div class="field"><label>页签（默认 Sheet1）</label>
            <ComboBox v-model="editingUi.sheet" :options="sheets" noun="页签"
              :disabled="!canWrite" placeholder="选已有页签，或输入新名新建" /></div>
          <div class="field"><label>是否启用（默认启用）</label>
            <select v-model="editingUi.fields.is_true"><option :value="true">启用</option>
              <option :value="false">停用</option></select></div>
        </div>
        <div>
          <p class="mut" style="margin-bottom:10px">每一步就是一个动作（关键字）：打开、输入、点击、看到。下拉带中文说明，选完只露这步要填的项；找元素先填看到的文字，xpath 在高级区。业务关键字执行/导出时展开为原始步骤。</p>
          <div class="card guidecard" style="margin-bottom:10px">
            <b>这条用例一句话预览</b>
            <p style="margin:6px 0;line-height:1.7">{{ uiStepsPreview(editingUi.steps) }}</p>
            <p class="mut" style="margin:0">想把页面上的单号/编号存下来下一步用：
              <button class="chip" :disabled="!canWrite" @click="addUiExtractStep('text')">＋ 把页面文字存成变量（extract_text）</button>
              <button class="chip" :disabled="!canWrite" @click="addUiExtractStep('attr')">＋ 把元素属性存成变量（get_attribute）</button>
              存好后后面步骤填 {{ varLabel('变量名') }} 就能用。</p>
          </div>
          <div v-for="(s, i) in editingUi.steps" :key="i" class="extractrow">
            <div class="kvrow assert">
              <div><label>第 {{ i + 1 }} 步 · 步骤名称</label><input v-model="s.fields.step_name" list="step-name-suggest"></div>
              <div><label>关键字（{{ keywordHint(s.fields.keyword) }}）</label>
                <select v-model="s.fields.keyword">
                  <option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option>
                </select></div>
              <span style="white-space:nowrap">
                <button class="chip" :disabled="i === 0" title="上移一步" @click="moveUiStep(i, -1)">上移</button>
                <button class="chip" :disabled="i === editingUi.steps.length - 1" title="下移一步" @click="moveUiStep(i, 1)">下移</button>
                <button class="xbtn" title="删掉这一行" aria-label="删掉这一行" @click="editingUi.steps.splice(i, 1)">×</button></span>
            </div>
            <p class="mut" style="margin:6px 0 0">这一步：{{ uiStepSentence(s.fields) }}</p>
            <div class="form" style="margin-top:8px">
              <LocatorTpl v-if="stepNeeds(s.fields.keyword).by" :target="s.fields" />
              <details class="advanced full" v-if="stepNeeds(s.fields.keyword).by">
                <summary :title="s.fields.value || ''">高级：技术定位写法（xpath / CSS，一般不用改）{{ s.fields.value ? ' · 当前 ' + byLabel(s.fields.by) + ' · ' + s.fields.value : '' }}</summary>
                <div class="form" style="margin-top:8px">
                <div class="field"><label>定位方式</label>
                  <select v-model="s.fields.by"><option value="">— 请选择 —</option>
                    <option v-for="b in BY_OPTIONS" :key="b" :value="b">{{ byLabel(b) }}</option></select>
                  <div class="help">{{ locatorGuide(s.fields.by).help }}</div></div>
                <div class="field" v-if="stepNeeds(s.fields.keyword).value">
                  <label>{{ stepLocatorTitle(s.fields.keyword) }}</label>
                  <input class="mono" v-model="s.fields.value"
                    :placeholder="'例：' + locatorGuide(s.fields.by).example">
                  <div class="help">与定位方式配对，支持双花括号变量名引用提取变量</div></div>
                </div></details>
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
          <div class="fielderror" data-errkey="ui.steps" v-if="fieldError('ui.steps')">{{ fieldError('ui.steps') }}</div>
          <button class="addrow" @click="editingUi.steps.push({ fields: { step_num: editingUi.steps.length + 1, step_name: '', keyword: 'click', by: '', value: '', data: '', index: null } })">＋ 加一步</button>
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
            <button class="btn" :disabled="!canWrite" @click="addUiAssertStep">加检查点</button>
          </div>
          <p class="mut" style="margin:6px 0 0">{{ assertSentence('ui', uiAssertDraft) }}。断言就是检查点：页面上能看到什么、网址里有什么，写成一句话核对。</p>
          <div class="toolbar" style="margin-top:14px"><span class="mut">或套用现成的检查点组合（加到步骤末尾，再微调）：</span>
            <button class="chip" v-for="t in assertionTemplates.filter(x => x.kind === 'ui')" :key="t.id"
              :class="{ on: appliedAssertionId === t.id }"
              @click="applyUiAssertionTemplate(t)">{{ t.name }}</button>
            <span class="mut" v-if="!assertionTemplates.filter(x => x.kind === 'ui').length">暂无 UI 检查点组合，在下面配好后存为组合</span></div>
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
            <button class="xbtn" title="删掉这条检查点" @click="removeUiStep(s)">×</button>
            <p class="mut" style="grid-column:1/-1;margin:0">{{ assertSentence('ui', { type: s.fields.keyword, value: s.fields.data }) }}</p>
          </div>
          <p class="mut" v-if="!uiAssertSteps().length">
            还没有检查，上面选一种加一条就行。</p>
          <div class="toolbar" style="margin-top:12px">
            <span class="mut">这组检查点以后还要用？存进组合库（可选）：</span>
            <input v-model="comboSaveName" placeholder="组合名称，如 保存成功检查" style="max-width:220px">
            <button class="chip" :disabled="!canWrite" @click="saveAssertionsAsCombo('ui')">存为检查点组合</button>
          </div>
        </div>
        <div class="varrefs" v-if="editingVarRefs().length">
          <span class="mut">引用变量（绿=有来源，黄=多来源会互相覆盖，红=未定义运行时原样发出；悬停看来源）：</span>
          <span v-for="name in editingVarRefs()" :key="name" class="varchip"
            :class="varChipClass(name)" :title="varChipTitle(name)">{{ varLabel(name) }}{{ varChipSuffix(name) }}</span>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn" :disabled="!canWrite || isBusy('saveUi')"
            :title="isBusy('saveUi') ? '保存中…' : '保存 UI 用例'" :aria-busy="isBusy('saveUi')"
            @click="saveUi">保存</button>
          <button class="btn ghost" @click="cancelEdit('ui', editingUi, () => editingUi = null)">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'run'">
      <div class="top"><h1>测试报告</h1><span class="sp"></span>
        <button class="btn" :disabled="!canWrite || isBusy('runApi')"
          :title="canWrite ? '在本地平台服务上发真实请求执行' : '仅查看账号不能执行'"
          @click="runApi()">▶ 接口全部执行</button>
        <div class="sub">这里只显示本地真实执行生成的报告，没有示例报告；还没跑过时列表为空。接口/UI 分开看，点开看通过率、明细、断言、失败原因、截图与耗时。</div></div>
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
          <td><button class="iconbtn wide" title="看报告" aria-label="看报告" @click.stop="openRun(r)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.eye" /></svg><span>看报告</span></button></td></tr>
      </table><div class="empty" v-if="!filteredRuns.length">暂无{{ reportKind === 'ui' ? ' UI' : reportKind === 'api' ? '接口' : '' }}报告（真实执行后才有，不放示例）。Allure 是另一种报告样式（图表更全），要先跑出报告、点开报告后才能生成/导出，现在还没有可生成的。去用例页点「执行」或套件页点「执行」，跑完报告会出现在这里
        <button class="chip" v-if="reportKind !== 'all'" @click="reportKind = 'all'; runPage = 1">一键清除类型筛选</button>
        <button class="chip" @click="goPage('api')">去执行接口用例</button></div>
      <div class="pager" v-if="pagedRuns.total">
        <span class="mut">筛选后共 {{ pagedRuns.total }} 条（全部 {{ runs.length }} 条） · 第 {{ pagedRuns.cur }} / {{ pagedRuns.totalPages }} 页</span>
        <button class="chip" :disabled="pagedRuns.cur <= 1" @click="runPage = pagedRuns.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedRuns.cur >= pagedRuns.totalPages" @click="runPage = pagedRuns.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
      <div class="card" v-if="currentRun">
        <h3>{{ currentRun.kind === 'ui' ? 'UI' : '接口' }}执行 #{{ currentRun.id }} 报告
          <span class="mut">· {{ currentRun.env_name }} 环境</span>
          <span style="float:right;display:inline-flex;gap:8px;align-items:center">
            <button class="iconbtn wide" title="导出离线 Allure 单文件 HTML，双击即可打开"
              aria-label="导出离线 Allure 单文件 HTML"
              @click="download(`/api/reports/${currentRun.id}/allure-offline.html`, `run_${currentRun.id}_allure_offline.html`)">
              <svg viewBox="0 0 24 24"><path :d="ICONS.download" /></svg><span>导出离线报告</span></button>
            <button class="btn ghost" @click="download(`/api/runs/${currentRun.id}/report.html?masked=1`, `run_${currentRun.id}_report.html`)">导出 HTML 报告</button>
          </span></h3>
        <div class="sharebox">
          <div class="sect" style="margin:0">Allure 与分享</div>
          <p class="mut" style="margin:6px 0 0">Allure 是另一种报告样式，内容和上面同一份执行结果；生成后可下载离线文件发给别人看。分享链接免登录只看这一份脱敏报告。</p>
          <p class="mut" style="margin:6px 0 10px">{{ currentRun.allure?.message || 'Allure 状态未知' }}</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <button class="chip" :disabled="!canWrite || allureBusy" @click="generateAllure">生成 Allure 报告</button>
            <button class="chip" @click="download(`/api/reports/${currentRun.id}/allure-results.zip`, `run_${currentRun.id}_allure-results.zip`)">下载 allure-results</button>
            <span class="mut">分享链接有效期（默认 7 天）</span>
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
            <td><span class="tag" :class="x.status === 'passed' ? 'ok' : x.status === 'skipped' ? 'warn' : 'bad'">{{ statusLabel(x.status) }}</span></td>
            <td class="mono">{{ x.duration_ms }} ms</td>
            <td class="mut">{{ expandedResult === i ? '收起' : '详情' }}</td></tr>
          <tr v-if="expandedResult === i"><td colspan="4">
            <div v-if="x.steps?.length" style="overflow-x:auto"><table>
              <tr><th>步</th><th>步骤名称</th><th>关键字</th><th>结果</th><th>耗时</th><th>详情 / 失败原因</th></tr>
              <template v-for="(st, j) in x.steps" :key="j">
              <tr><td>{{ st.step_num }}</td><td>{{ st.step_name }}</td>
                <td class="mono">{{ st.keyword }}</td>
                <td><span class="tag" :class="st.status === 'passed' ? 'ok' : st.status === 'skipped' ? 'warn' : 'bad'">{{ statusLabel(st.status) }}</span></td>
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
                <span class="tag" :class="a.status === 'passed' ? 'ok' : a.status === 'skipped' ? 'warn' : 'bad'">{{ statusLabel(a.status) }}</span>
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
                <button class="chip dangerchip" :disabled="!canWrite" @click="deleteDs(d, e)">删除</button>
              </div>
            </div>
            <div class="c2form envform-active" v-if="dsEdit && dsFormFor(e, d)">
            <div class="sect formtitle">{{ dsEdit.id ? '正在编辑：' + e.name + ' 环境 · 第 ' + (dsEdit._index + 1) + ' 个数据源「' + (dsEdit.name || dsEdit._origName) + '」' : '正在新增：' + e.name + ' 环境的第 ' + ((e.datasources || []).length + 1) + ' 个数据源' }}</div>
            <div class="form">
              <div class="field"><label>数据源名称 *（用例里按此名选）</label><input v-model="dsEdit.name" placeholder="订单库">
                <div class="fielderror" data-errkey="ds.name" v-if="fieldError('ds.name')">{{ fieldError('ds.name') }}</div>
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => { dsEdit!.name = v; dsEdit!.purpose = v }" /></div>
              <div class="field"><label>用途（点选或自定义）</label><input v-model="dsEdit.purpose" placeholder="主库/订单库/日志库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => dsEdit!.purpose = v" /></div>
              <div class="field"><label>类型（默认接口）</label>
                <select v-model="dsEdit.db_type" @change="onDsTypeChange">
                  <option v-for="t in DS_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option></select>
                <div class="fielderror" data-errkey="ds.db_type" v-if="fieldError('ds.db_type')">{{ fieldError('ds.db_type') }}</div></div>
              <div class="field"><label>主机 *（数据库在哪台机器）</label><input class="mono" v-model="dsEdit.host" placeholder="如 127.0.0.1">
                <div class="fielderror" data-errkey="ds.host" v-if="fieldError('ds.host')">{{ fieldError('ds.host') }}</div>
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => dsEdit!.host = v" /></div>
              <div class="field"><label>端口 *（按类型默认）</label><input type="number" v-model.number="dsEdit.port"><div class="fielderror" data-errkey="ds.port" v-if="fieldError('ds.port')">{{ fieldError('ds.port') }}</div></div>
              <div class="field"><label>{{ dsEdit.db_type === 'redis' ? 'DB 编号（默认 0）' : '库名 *' }}</label><input v-model="dsEdit.db_name" :placeholder="dsEdit.db_type === 'redis' ? '如 0' : '如 warehouse_test'">
                <div class="fielderror" data-errkey="ds.db_name" v-if="fieldError('ds.db_name')">{{ fieldError('ds.db_name') }}</div></div>
              <div class="field"><label>用户名</label><input v-model="dsEdit.username" placeholder="如 root"></div>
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
            <details class="advanced" v-if="dsEdit.shard_enabled" open style="margin-top:14px">
              <summary>高级：分片规则（数据源组，一般不用改）</summary>
              <div class="form">
                <div class="field"><label>逻辑表名（SQL 里写这个名）</label><input class="mono" v-model="dsEdit.logical_name" placeholder="orders"></div>
                <div class="field"><label>分片方式</label>
                  <select v-model="dsEdit.shard_strategy">
                    <option value="mod">按字段取模</option>
                    <option value="range">按范围分段</option>
                    <option value="hash">哈希取模</option></select>
                  <div class="fielderror" data-errkey="ds.shard_strategy" v-if="fieldError('ds.shard_strategy')">{{ fieldError('ds.shard_strategy') }}</div></div>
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
            </details>
            <div style="margin-top:14px;display:flex;gap:8px">
              <button class="btn" :disabled="isBusy('saveDs')" :title="isBusy('saveDs') ? '保存中…' : '保存数据源'" @click="saveDs">保存</button>
              <button class="btn ghost" @click="cancelEdit('ds', dsEdit, () => dsEdit = null)">取消</button></div>
            <p class="mut" style="margin-top:8px">删除被用例引用的数据源会被拦截并提示影响用例；改名后用例 SQL 前缀需同步。</p>
          </div>
          </div>
          <template v-else>
            <p class="mut" v-if="!(e.datasources || []).length" style="padding:8px 4px">暂无数据源，点下方新增（第一个自动为默认库）。</p>
            <button class="c2add" :disabled="!canWrite" @click="newDs(e)">
              <span class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.plus" /></svg></span>在「{{ e.name }}」环境新增数据源</button>
            <div class="c2form envform-active" v-if="dsEdit && dsFormFor(e, d)">
            <div class="sect formtitle">{{ dsEdit.id ? '正在编辑：' + e.name + ' 环境 · 第 ' + (dsEdit._index + 1) + ' 个数据源「' + (dsEdit.name || dsEdit._origName) + '」' : '正在新增：' + e.name + ' 环境的第 ' + ((e.datasources || []).length + 1) + ' 个数据源' }}</div>
            <div class="form">
              <div class="field"><label>数据源名称 *（用例里按此名选）</label><input v-model="dsEdit.name" placeholder="订单库">
                <div class="fielderror" data-errkey="ds.name" v-if="fieldError('ds.name')">{{ fieldError('ds.name') }}</div>
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => { dsEdit!.name = v; dsEdit!.purpose = v }" /></div>
              <div class="field"><label>用途（点选或自定义）</label><input v-model="dsEdit.purpose" placeholder="主库/订单库/日志库">
                <PickChips :options="DS_PURPOSES" @pick="(v: any) => dsEdit!.purpose = v" /></div>
              <div class="field"><label>类型</label>
                <select v-model="dsEdit.db_type" @change="onDsTypeChange">
                  <option v-for="t in DS_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option></select>
                <div class="fielderror" data-errkey="ds.db_type" v-if="fieldError('ds.db_type')">{{ fieldError('ds.db_type') }}</div></div>
              <div class="field"><label>主机 *（数据库在哪台机器）</label><input class="mono" v-model="dsEdit.host" placeholder="如 127.0.0.1">
                <div class="fielderror" data-errkey="ds.host" v-if="fieldError('ds.host')">{{ fieldError('ds.host') }}</div>
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => dsEdit!.host = v" /></div>
              <div class="field"><label>端口 *（按类型默认）</label><input type="number" v-model.number="dsEdit.port"><div class="fielderror" data-errkey="ds.port" v-if="fieldError('ds.port')">{{ fieldError('ds.port') }}</div></div>
              <div class="field"><label>{{ dsEdit.db_type === 'redis' ? 'DB 编号（默认 0）' : '库名 *' }}</label><input v-model="dsEdit.db_name" :placeholder="dsEdit.db_type === 'redis' ? '如 0' : '如 warehouse_test'">
                <div class="fielderror" data-errkey="ds.db_name" v-if="fieldError('ds.db_name')">{{ fieldError('ds.db_name') }}</div></div>
              <div class="field"><label>用户名</label><input v-model="dsEdit.username" placeholder="如 root"></div>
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
            <details class="advanced" v-if="dsEdit.shard_enabled" open style="margin-top:14px">
              <summary>高级：分片规则（数据源组，一般不用改）</summary>
              <div class="form">
                <div class="field"><label>逻辑表名（SQL 里写这个名）</label><input class="mono" v-model="dsEdit.logical_name" placeholder="orders"></div>
                <div class="field"><label>分片方式</label>
                  <select v-model="dsEdit.shard_strategy">
                    <option value="mod">按字段取模</option>
                    <option value="range">按范围分段</option>
                    <option value="hash">哈希取模</option></select>
                  <div class="fielderror" data-errkey="ds.shard_strategy" v-if="fieldError('ds.shard_strategy')">{{ fieldError('ds.shard_strategy') }}</div></div>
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
            </details>
            <div style="margin-top:14px;display:flex;gap:8px">
              <button class="btn" :disabled="isBusy('saveDs')" :title="isBusy('saveDs') ? '保存中…' : '保存数据源'" @click="saveDs">保存</button>
              <button class="btn ghost" @click="cancelEdit('ds', dsEdit, () => dsEdit = null)">取消</button></div>
            <p class="mut" style="margin-top:8px">删除被用例引用的数据源会被拦截并提示影响用例；改名后用例 SQL 前缀需同步。</p>
          </div>
          </template>
          </template>
        </div>
        <div class="c2form envform-active" v-if="envEdit && envFormFor(e)">
          <div class="sect formtitle">{{ envEdit.id ? '正在编辑环境「' + (envEdit.name || envEdit._origName) + '」' : '正在新增环境' }} · 下方数据源逐行设置，点哪行改哪行</div>
          <div class="form">
            <div class="field"><label>环境名称 *</label><input v-model="envEdit.name" placeholder="如 test、staging">
              <div class="fielderror" data-errkey="env.name" v-if="fieldError('env.name')">{{ fieldError('env.name') }}</div>
              <PickChips :options="['test', 'staging', 'prod', 'dev']" @pick="(v: any) => envEdit!.name = v" /></div>
            <div class="field"><label>接口服务地址（base_url，被测系统地址）</label><input class="mono" v-model="envEdit.base_url" placeholder="如 https://staging.example.com">
              <div class="help">用例只写 /login 这样的相对路径时，会自动拼到这个地址后面。</div>
              <PickChips :options="['http://127.0.0.1:5173', 'https://staging.example.com', 'https://example.com']"
                @pick="(v: any) => envEdit!.base_url = v" />
              <div class="fielderror" data-errkey="env.base_url" v-if="fieldError('env.base_url')">{{ fieldError('env.base_url') }}</div></div>
            <div class="field"><label>模拟服务地址（Mock 地址，点「内建」用平台自带）</label>
              <div class="help">模拟服务就是假装成真实接口按规则返回，用来在真接口没好时先测。</div>
              <input class="mono" v-model="envEdit.mock_url" placeholder="点下方「内建」，或填模拟服务地址">
              <PickChips :options="[{label:'内建 Mock',value:'builtin'}]" @pick="(v: any) => envEdit!.mock_url = v" />
              <div class="fielderror" data-errkey="env.mock_url" v-if="fieldError('env.mock_url')">{{ fieldError('env.mock_url') }}</div></div>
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
              <div class="field"><label>主机（数据库在哪台机器）</label><input class="mono" v-model="d.host" placeholder="如 127.0.0.1">
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => d.host = v" /></div>
              <div class="field"><label>端口</label><input type="number" v-model.number="d.port"></div>
              <div class="field"><label>{{ d.db_type === 'redis' ? '数据库编号（默认 0）' : '库名' }}</label><input v-model="d.db_name" :placeholder="d.db_type === 'redis' ? '如 0' : '如 warehouse_test'"></div>
              <div class="field"><label>用户名</label><input v-model="d.username" placeholder="如 root"></div>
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
            <button class="addrow" style="color:var(--bad)" @click="removeEnvDsRow(di)">删除这个数据源</button>
          </div>
          <button class="addrow" @click="envEdit!.datasources.push(blankDs(!envEdit!.datasources.length)); envEditActiveDs = envEdit!.datasources.length - 1">＋ 加数据源</button>
          <div class="fielderror" data-errkey="env.ds.name" v-if="Object.keys(formErrors).some(k => k.startsWith('env.ds.'))">{{ Object.entries(formErrors).filter(([k]) => k.startsWith('env.ds.')).map(([, v]) => v).join('；') }}</div>
          <div style="margin-top:14px;display:flex;gap:8px">
            <button class="btn" :disabled="isBusy('saveEnv')" :title="isBusy('saveEnv') ? '保存中…' : '保存环境'" @click="saveEnvEdit">保存</button>
            <button class="btn ghost" @click="cancelEdit('env', envEdit, () => envEdit = null)">取消</button></div>
          <details class="advanced" style="margin-top:10px">
            <summary>高级说明：请求头 / 字符集 / 连接池</summary>
            <p class="mut" style="margin:6px 0">请求头（headers）在每条接口用例里填，如 Authorization；环境页不用填。字符集（charset）和连接池平台没开放设置，不用填、也改不了，连接不上先核对主机、端口、库名、账号。</p>
          </details>
          <p class="mut" style="margin-top:8px">删除被套件/定时引用的环境会被拦截；删除被用例引用的数据源会被拦截。</p>
        </div>
      </div>
      <div class="card envcard" v-else :class="{ editing: envEdit && !envEdit.id }">
        <button class="c2add" v-if="!envEdit" :disabled="!canWrite" @click="newEnv">
          <span class="c2tile"><svg viewBox="0 0 24 24"><path :d="ICONS.plus" /></svg></span>新增环境</button>
        <div class="c2form envform-active" v-if="envEdit && envFormFor(e)">
          <div class="sect formtitle">{{ envEdit.id ? '正在编辑环境「' + (envEdit.name || envEdit._origName) + '」' : '正在新增环境' }} · 下方数据源逐行设置，点哪行改哪行</div>
          <div class="form">
            <div class="field"><label>环境名称 *</label><input v-model="envEdit.name" placeholder="如 test、staging">
              <div class="fielderror" data-errkey="env.name" v-if="fieldError('env.name')">{{ fieldError('env.name') }}</div>
              <PickChips :options="['test', 'staging', 'prod', 'dev']" @pick="(v: any) => envEdit!.name = v" /></div>
            <div class="field"><label>接口服务地址（base_url，被测系统地址）</label><input class="mono" v-model="envEdit.base_url" placeholder="如 https://staging.example.com">
              <div class="help">用例只写 /login 这样的相对路径时，会自动拼到这个地址后面。</div>
              <PickChips :options="['http://127.0.0.1:5173', 'https://staging.example.com', 'https://example.com']"
                @pick="(v: any) => envEdit!.base_url = v" />
              <div class="fielderror" data-errkey="env.base_url" v-if="fieldError('env.base_url')">{{ fieldError('env.base_url') }}</div></div>
            <div class="field"><label>模拟服务地址（Mock 地址，点「内建」用平台自带）</label>
              <div class="help">模拟服务就是假装成真实接口按规则返回，用来在真接口没好时先测。</div>
              <input class="mono" v-model="envEdit.mock_url" placeholder="点下方「内建」，或填模拟服务地址">
              <PickChips :options="[{label:'内建 Mock',value:'builtin'}]" @pick="(v: any) => envEdit!.mock_url = v" />
              <div class="fielderror" data-errkey="env.mock_url" v-if="fieldError('env.mock_url')">{{ fieldError('env.mock_url') }}</div></div>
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
              <div class="field"><label>主机（数据库在哪台机器）</label><input class="mono" v-model="d.host" placeholder="如 127.0.0.1">
                <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => d.host = v" /></div>
              <div class="field"><label>端口</label><input type="number" v-model.number="d.port"></div>
              <div class="field"><label>{{ d.db_type === 'redis' ? '数据库编号（默认 0）' : '库名' }}</label><input v-model="d.db_name" :placeholder="d.db_type === 'redis' ? '如 0' : '如 warehouse_test'"></div>
              <div class="field"><label>用户名</label><input v-model="d.username" placeholder="如 root"></div>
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
            <button class="addrow" style="color:var(--bad)" @click="removeEnvDsRow(di)">删除这个数据源</button>
          </div>
          <button class="addrow" @click="envEdit!.datasources.push(blankDs(!envEdit!.datasources.length)); envEditActiveDs = envEdit!.datasources.length - 1">＋ 加数据源</button>
          <div class="fielderror" data-errkey="env.ds.name" v-if="Object.keys(formErrors).some(k => k.startsWith('env.ds.'))">{{ Object.entries(formErrors).filter(([k]) => k.startsWith('env.ds.')).map(([, v]) => v).join('；') }}</div>
          <div style="margin-top:14px;display:flex;gap:8px">
            <button class="btn" :disabled="isBusy('saveEnv')" :title="isBusy('saveEnv') ? '保存中…' : '保存环境'" @click="saveEnvEdit">保存</button>
            <button class="btn ghost" @click="cancelEdit('env', envEdit, () => envEdit = null)">取消</button></div>
          <details class="advanced" style="margin-top:10px">
            <summary>高级说明：请求头 / 字符集 / 连接池</summary>
            <p class="mut" style="margin:6px 0">请求头（headers）在每条接口用例里填，如 Authorization；环境页不用填。字符集（charset）和连接池平台没开放设置，不用填、也改不了，连接不上先核对主机、端口、库名、账号。</p>
          </details>
          <p class="mut" style="margin-top:8px">删除被套件/定时引用的环境会被拦截；删除被用例引用的数据源会被拦截。</p>
        </div>
      </div>
      </template>
    </section>

    <section v-if="page === 'guide'">
      <div class="top"><h1>填写说明</h1>
        <div class="sub">每个字段怎么填、真实示例长什么样；Excel 列名只在这页作对照，日常填写看中文名即可。示例可一键复制。</div></div>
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
        <div class="sect">{{ fieldGuide.keyword_steps.length }} 个关键字每步填什么（编辑表单按此动态显示标题与示例）</div>
        <table>
          <tr><th style="width:190px">关键字</th><th>这一步要找页面元素吗？找哪个</th><th>这一步要填数据吗？填什么</th></tr>
          <tr v-for="g in fieldGuide.keyword_steps" :key="g.keyword">
            <td class="mono"><b>{{ g.keyword }}</b></td>
            <td class="mut" style="color:inherit">{{ g.needs_locator ? '要找：' + g.locator_title : '不用找元素' }}</td>
            <td class="mut" style="color:inherit">
              <template v-if="g.data"><b>{{ g.data.title }}</b>：{{ g.data.help }}
                <div><code class="mono" style="word-break:break-all">例：{{ g.data.example }}</code></div></template>
              <template v-else>不用填数据</template></td></tr>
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
          <tr><th>步</th><th>步骤名称</th><th>关键动作</th><th>定位方式</th><th>元素信息</th><th>数据</th><th>组元素索引</th></tr>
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
        <div class="sub">套件按模块 / 场景 / 勾选用例组合（取并集），一键执行；列表是当前项目真实套件。执行顺序：接口按用例「执行顺序」、UI 按页签与行序，勾选先后不决定执行顺序。</div></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>套件</th><th>类型</th><th>选例</th><th>环境</th><th>并发</th><th></th></tr>
        <tr v-for="suite in suites" :key="suite.id">
          <td><b>{{ suite.name }}</b><div class="mut">{{ suite.description }}</div>
            <div v-for="(w, wi) in suite.warnings || []" :key="wi" style="color:var(--warn);font-size:12.5px">⚠ {{ w.message }}</div></td>
          <td><span class="tag">{{ ({api:'接口',ui:'UI',mixed:'混合'} as AnyObj)[suite.kind] }}</span></td>
          <td class="mut">共 {{ suite.case_count ?? ((suite.resolved_api_count || 0) + (suite.resolved_ui_count || 0)) }} 条（接口 {{ suite.resolved_api_count }} · UI {{ suite.resolved_ui_count }}，与勾选/模块命中同源）
            <span v-if="suite.features.length">· 模块 {{ suite.features.join('、') }}</span>
            <span v-if="suite.stories.length">· 场景 {{ suite.stories.join('、') }}</span></td>
          <td class="mut">{{ suite.env_name }}</td><td class="mut">{{ suite.concurrency }}</td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite || isBusy('runSuite:' + suite.id)"
              :title="canWrite ? '在本地平台服务上执行套件' : '仅查看账号不能执行'"
              @click="runSuite(suite)">▶ 执行</button>
            <button class="chip" :disabled="!canWrite" @click="editSuite(suite)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteSuite(suite)">删除</button></td></tr>
      </table><div class="empty" v-if="!suites.length">当前项目暂无套件（没有预置示例套件），点「新建套件」按模块/场景/勾选建一个
        <button class="chip" :disabled="!canWrite" @click="newSuite">＋ 新建套件</button></div></div>
      <div class="card" v-if="suiteEdit">
        <div class="sect">{{ suiteEdit.id ? '编辑套件' : '新建套件' }}</div>
        <div class="form">
          <div class="field"><label>套件名 *</label><input v-model="suiteEdit.name">
            <div class="fielderror" data-errkey="suite.name" v-if="fieldError('suite.name')">{{ fieldError('suite.name') }}</div></div>
          <div class="field"><label>说明</label><input v-model="suiteEdit.description"></div>
          <div class="field"><label>类型</label>
            <select v-model="suiteEdit.kind"><option value="api">接口</option>
              <option value="ui">UI</option><option value="mixed">混合（接口+UI）</option></select>
            <div class="fielderror" data-errkey="suite.kind" v-if="fieldError('suite.kind')">{{ fieldError('suite.kind') }}</div></div>
          <div class="field"><label>环境</label>
            <select v-model="suiteEdit.env_name">
              <option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }}</option></select></div>
          <div class="field"><label>并发数（接口，默认 1 串行）</label>
            <input type="number" min="1" max="16" v-model.number="suiteEdit.concurrency">
            <PickChips :options="[{label:'串行 1',value:1},{label:'并发 2',value:2},{label:'并发 4',value:4},{label:'并发 8',value:8}]"
              @pick="(v: any) => suiteEdit!.concurrency = v" />
            <div class="fielderror" data-errkey="suite.concurrency" v-if="fieldError('suite.concurrency')">{{ fieldError('suite.concurrency') }}</div></div>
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
        <div class="sect">勾选用例（可搜索、按类型/模块筛选）</div>
        <div class="toolbar">
          <span class="searchwrap"><input class="search" v-model="suitePick.q"
            placeholder="搜索编号 / 标题 / 模块 / 场景">
            <button v-if="suitePick.q" class="searchclear" title="清空搜索" aria-label="清空搜索"
              @click="suitePick.q = ''">×</button></span>
          <select class="envsel" v-model="suitePick.kind" title="按类型筛选">
            <option value="all">全部类型</option><option value="api">接口</option>
            <option value="ui">UI</option></select>
          <select class="envsel" v-model="suitePick.module" title="按模块筛选">
            <option value="">全部模块</option>
            <option v-for="f in allFeatures" :key="f" :value="f">{{ f }}</option></select>
          <button class="chip" v-if="suitePick.q || suitePick.kind !== 'all' || suitePick.module"
            @click="suitePick = { q: '', kind: 'all', module: '' }">一键清除全部筛选</button>
        </div>
        <template v-for="kind in (['api', 'ui'] as const)" :key="kind">
          <div class="sect" style="font-size:13.5px">已选{{ kind === 'api' ? '接口' : ' UI' }}用例
            （{{ suiteSelected(kind).length }} 条，可上移/下移整理清单，不用取消重勾）</div>
          <p class="mut" v-if="!suiteSelected(kind).length">还没勾选{{ kind === 'api' ? '接口' : ' UI' }}用例，在下面列表勾选。</p>
          <table v-else><tr v-for="(c, i) in suiteSelected(kind)" :key="c.id">
            <td style="width:44px" class="mut">{{ i + 1 }}</td>
            <td>{{ c.fields.title }}<span class="mut mono"> · {{ c.case_uid }}</span></td>
            <td class="mut">{{ c.fields.feature }} / {{ c.fields.story }}</td>
            <td style="white-space:nowrap">
              <button class="chip" :disabled="i === 0" title="上移" @click="moveSuiteCase(kind, i, -1)">上移</button>
              <button class="chip" :disabled="i === suiteSelected(kind).length - 1" title="下移"
                @click="moveSuiteCase(kind, i, 1)">下移</button>
              <button class="chip" title="移出已选"
                @click="toggleList(suiteEdit[kind + '_case_ids'], c.id, false)">移除</button></td></tr>
          </table>
        </template>
        <p class="mut" style="margin:8px 0">当前套件共 <b>{{ suiteResolvedCount() }} 条</b>（按类型与勾选/模块/场景命中算，保存前就能核对）。
          <span v-if="!suiteResolvedCount()" style="color:var(--bad)">还没有用例，勾选或按模块选了才能保存。</span></p>
        <div class="fielderror" data-errkey="suite.cases" v-if="fieldError('suite.cases')">{{ fieldError('suite.cases') }}</div>
        <p class="mut" style="margin:8px 0">说明：上移/下移整理的是已选清单顺序并随套件保存；真正执行顺序由后端按接口「执行顺序」、UI 页签与行序决定，勾选顺序不改变执行顺序。按模块/场景命中的用例也会一并执行（取并集）。</p>
        <div class="sect">勾选接口用例 <button class="chip" @click="suitePickAll('api', true)">勾选当前筛选全部</button> <button class="chip" @click="suitePickAll('api', false)">取消当前筛选</button></div>
        <div style="max-height:220px;overflow:auto"><table>
          <tr v-for="c in suitePickCases('api')" :key="c.id">
            <td style="width:36px"><input type="checkbox" :checked="suiteEdit.api_case_ids.includes(c.id)"
              @change="toggleList(suiteEdit.api_case_ids, c.id, ($event.target as HTMLInputElement).checked)"></td>
            <td>{{ c.fields.title }}<span class="mut mono"> · {{ c.case_uid }}</span></td>
            <td class="mut">{{ c.fields.feature }} / {{ c.fields.story }}</td></tr>
        </table>
          <div class="empty" v-if="!suitePickCases('api').length">没有符合筛选的接口用例
            <button class="chip" @click="suitePick = { q: '', kind: 'all', module: '' }">一键清除全部筛选</button></div>
        </div>
        <div class="sect" style="margin-top:12px">勾选 UI 用例 <button class="chip" @click="suitePickAll('ui', true)">勾选当前筛选全部</button> <button class="chip" @click="suitePickAll('ui', false)">取消当前筛选</button></div>
        <div style="max-height:180px;overflow:auto"><table>
          <tr v-for="c in suitePickCases('ui')" :key="c.id">
            <td style="width:36px"><input type="checkbox" :checked="suiteEdit.ui_case_ids.includes(c.id)"
              @change="toggleList(suiteEdit.ui_case_ids, c.id, ($event.target as HTMLInputElement).checked)"></td>
            <td>{{ c.fields.title }}<span class="mut mono"> · {{ c.case_uid }}</span></td>
            <td class="mut">{{ c.fields.feature }} / {{ c.fields.story }}</td></tr>
        </table>
          <div class="empty" v-if="!suitePickCases('ui').length">没有符合筛选的 UI 用例
            <button class="chip" @click="suitePick = { q: '', kind: 'all', module: '' }">一键清除全部筛选</button></div>
        </div>
        <div class="stickybar">
          <button class="btn" :disabled="isBusy('saveSuite')" :title="isBusy('saveSuite') ? '保存中…' : '保存套件'"
            @click="saveSuite">保存</button>
          <button class="btn ghost" @click="cancelEdit('suite', suiteEdit, () => suiteEdit = null)">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'schedules'">
      <div class="top"><h1>定时任务</h1>
        <div class="sub">点选频率和时间，自动触发套件。时区：按服务器本地时区（平台配置 Asia/Shanghai），下次执行以列表为准。重叠策略：到点即触发，不等上一轮结束，同一套件可能并行跑两轮；服务停机错过的时间只补触发一次，不逐次补跑。失败不自动重试（没有重试设置），看报告后下一轮到点再跑。</div></div>
      <div class="card"><div class="sect">定时任务</div>
        <table v-if="schedules.length">
          <tr><th>套件</th><th>定时计划</th><th>状态</th><th>下次执行</th><th>上次执行</th><th></th></tr>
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
        <p class="mut" v-else>暂无定时任务，在下面选套件和频率新建。</p>
        <div class="sect" style="margin-top:16px">{{ scheduleForm.id ? '编辑定时任务' : '新建定时任务' }}（点选频率和时间，不用写表达式）</div>
        <div class="form">
          <div class="field"><label>套件 *</label>
            <select v-model.number="scheduleForm.suite_id">
              <option :value="null">请选择套件</option>
              <option v-for="suite in suites" :key="suite.id" :value="suite.id">{{ suite.name }}</option>
            </select>
            <div class="fielderror" data-errkey="schedule.suite" v-if="fieldError('schedule.suite')">{{ fieldError('schedule.suite') }}</div></div>
          <div class="field"><label>启用（默认启用）</label>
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
              <div class="help" v-if="!cronPick.weekdays.length" style="color:var(--bad)">至少选一天</div>
              <div class="fielderror" data-errkey="schedule.weekdays" v-if="fieldError('schedule.weekdays')">{{ fieldError('schedule.weekdays') }}</div></div>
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
            <div class="help">下次执行预览：{{ cronNextPreview(scheduleForm.cron_expr) }}（按服务器本地时区 Asia/Shanghai 预览，保存后以列表为准；到点不等上一轮结束，可能并行）</div>
            <input class="mono" :value="scheduleForm.cron_expr" readonly tabindex="-1" aria-readonly="true"
              style="margin-top:6px" v-if="!cronPick.advanced">
            <div class="help" v-if="cronPick.parseNote" style="color:var(--warn)">{{ cronPick.parseNote }}</div>
            <button class="addrow" type="button" @click="cronPick.advanced = !cronPick.advanced">
              {{ cronPick.advanced ? '收起高级手写' : '高级：手写 cron 表达式' }}</button>
            <template v-if="cronPick.advanced">
              <input class="mono" v-model="scheduleForm.cron_expr"
                placeholder="分 时 日 月 周，如 0 9 * * 1-5">
              <div class="help">5 段：分 时 日 月 周，如 0 9 * * 1-5 是工作日 9 点。手写后点选状态不再同步；点上方频率可切回点选生成。</div>
              <div class="help">当前翻译：<b>{{ describeCron(scheduleForm.cron_expr) }}</b> · 下次执行 {{ cronNextPreview(scheduleForm.cron_expr) }}（Asia/Shanghai）</div>
            </template></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px">
          <button class="btn" :disabled="!canWrite || isBusy('saveSchedule')"
            :title="isBusy('saveSchedule') ? '保存中…' : '保存定时任务'"
            @click="saveSchedule">保存</button>
          <button class="btn ghost" v-if="scheduleForm.id" @click="resetScheduleForm">取消编辑</button></div>
      </div>
    </section>

    <section v-if="page === 'vars'">
      <div class="top"><h1>变量管理</h1><span class="sp"></span>
        <button class="btn" :disabled="!canWrite" @click="newVariable">＋ 新建变量</button>
        <div class="sub">变量就是可复用的值（如 token、单号），用例里写 {{ varLabel('变量名') }}。同名时谁说了算：提取变量 &gt; 环境变量（当前 {{ envName }}）&gt; 全局变量；保密变量脱敏显示，执行时用真实值。填写用例时可点「插入变量」选择。</div></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: varTab === 'global' }" @click="varTab = 'global'">全局变量（{{ variables.filter(x => (x.scope || 'global') === 'global').length }}）</button>
        <button class="chip" :class="{ on: varTab === 'env' }" @click="varTab = 'env'">环境覆盖（{{ variables.filter(x => x.scope === 'env').length }}）</button>
        <button class="chip" :class="{ on: varTab === 'extracted' }" @click="varTab = 'extracted'">提取变量（{{ Object.keys(latestExtracted.variables || {}).length }}）</button>
        <button class="chip" :class="{ on: varTab === 'used' }" @click="varTab = 'used'">最近使用（{{ usedVars.length }}）</button>
      </div>
      <p class="mut" style="margin:0 0 10px">{{ VAR_TAB_HELP[varTab] }} 计数与下面列表同源。</p>
      <div class="card" style="padding:4px 6px" v-if="varTab === 'global' || varTab === 'env'"><table>
        <tr><th>变量名</th><th>值</th><th>说明</th><th>来源</th><th>引用</th><th></th></tr>
        <tr v-for="v in variables.filter(x => (x.scope || 'global') === varTab)" :key="v.id">
          <td class="mono">{{ v.name }}</td>
          <td class="mono mut wrapcell" :title="v.is_secret ? '保密变量，脱敏显示' : v.value">{{ v.value }}</td>
          <td class="mut wrapcell" :title="v.description">{{ v.description }}</td>
          <td><span class="tag" :class="v.is_secret ? 'warn' : 'ok'" :title="v.source_summary || ''">{{ v.scope === 'env' ? '环境 · ' + v.env_name : '全局' }}{{ v.is_secret ? ' · 保密' : '' }}</span>
            <span class="tag warn" v-if="v.multi_source" :title="v.source_summary">多来源</span>
            <div class="mut wrapcell" v-if="v.multi_source || (v.extract_sources || []).length">{{ v.source_summary }}</div></td>
          <td class="mut">被 {{ variableRefCount(v) }} 处引用</td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="editVariable(v)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteVariable(v)">删除</button></td></tr>
      </table><div class="empty" v-if="!variables.filter(x => (x.scope || 'global') === varTab).length">
        暂无{{ varTab === 'env' ? '环境' : '全局' }}变量，点「新建变量」建一个
        <button class="chip" :disabled="!canWrite" @click="newVariable">＋ 新建变量</button></div></div>
      <div class="card" v-if="variableEdit">
        <div class="sect">{{ variableEdit.id ? '编辑变量' : '新建变量' }}</div>
        <div class="form">
          <div class="field"><label>变量名 *（字母/下划线开头）</label><input class="mono" v-model="variableEdit.name" placeholder="如 token、order_no">
            <PickChips :options="['token', 'login_pwd', 'base_url', 'username', 'order_no']"
              @pick="(v: any) => variableEdit!.name = v" />
            <div class="help">只能字母、数字、下划线，不能数字开头，不能用中文和横杠。如填 D-var 不行，可改 D_var。</div>
            <button class="chip" v-if="variableEdit.name && !/^[A-Za-z_][A-Za-z0-9_]*$/.test(variableEdit.name)"
              @click="variableEdit.name = suggestVarName(variableEdit.name)">改成「{{ suggestVarName(variableEdit.name) }}」</button>
            <div class="fielderror" data-errkey="variable.name" v-if="fieldError('variable.name')">{{ fieldError('variable.name') }}</div></div>
          <div class="field"><label>值{{ variableEdit.is_secret ? '（****** 表示不修改）' : '（明文显示）' }}</label>
            <input class="mono" v-model="variableEdit.value">
            <div class="help" v-if="variableEdit._maskedPlain" style="color:var(--bad)">没开保密却没拿到明文，重新填真实值再保存</div>
            <div class="fielderror" data-errkey="variable.value" v-if="fieldError('variable.value')">{{ fieldError('variable.value') }}</div></div>
          <div class="field"><label>说明</label><input v-model="variableEdit.description"></div>
          <div class="field"><label>作用域（默认全局）</label>
            <select v-model="variableEdit.scope"><option value="global">全局变量（所有环境能用）</option>
              <option value="env">环境变量（只在所选环境，盖过同名全局）</option></select></div>
          <div class="field" v-if="variableEdit.scope === 'env'"><label>所属环境</label>
            <select v-model="variableEdit.env_name">
              <option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }}</option></select></div>
          <div class="field"><label>保密（默认否，脱敏显示）</label>
            <select v-model="variableEdit.is_secret"><option :value="false">否</option>
              <option :value="true">是</option></select></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" :disabled="isBusy('saveVariable')" :title="isBusy('saveVariable') ? '保存中…' : '保存变量'"
            @click="saveVariable">保存</button>
          <button class="btn ghost" @click="cancelEdit('variable', variableEdit, () => variableEdit = null)">取消</button></div>
      </div>
      <div class="card" v-if="varTab === 'extracted'"><div class="sect">最近一次执行提取变量
        <span class="mut" v-if="latestExtracted.run_id">· 执行 #{{ latestExtracted.run_id }}
          · {{ latestExtracted.env_name }} 环境</span></div>
        <p class="mut" v-if="!latestExtracted.run_id">还没有已完成执行。</p>
        <p class="mut" v-else-if="!Object.keys(latestExtracted.variables || {}).length">
          最近一次执行没有提取变量（接口的 JSON/SQL/正则提取、UI 的 extract_text/get_attribute 都没配或没取到）。</p>
        <div class="log" v-else>{{ JSON.stringify(latestExtracted.variables, null, 2) }}</div>
      </div>
      <div class="card" style="padding:4px 6px" v-if="varTab === 'used'"><table>
        <tr><th>变量名</th><th>被几条用例引用</th><th>现在的值从哪来</th></tr>
        <tr v-for="u in usedVars" :key="u.name">
          <td class="mono">{{ u.name }}</td><td class="mut">{{ u.count }} 条</td>
          <td class="mut">{{ u.source }}</td></tr>
      </table><div class="empty" v-if="!usedVars.length">还没有用例引用变量，在用例里写 {{ varLabel('变量名') }} 后会出现在这里</div></div>
    </section>

    <section v-if="page === 'mock'">
      <div class="top"><h1>Mock 规则</h1><span class="sp"></span>
        <button class="btn ghost" @click="page = 'tools'; toolTab = 'mock'">← 工具</button>
        <button class="btn" :disabled="!canWrite" @click="newMockRule">＋ 新建规则</button>
        <div class="sub">Mock（模拟服务）是干什么的：真接口还没好、或想测异常返回时，假装成接口按你写的规则返回。请求 /mock/路径 按规则返回（路径里 {参数} 匹配一段，* 通配）。分流靠「方法+路径」：想不同接口返回不同结果，就建不同路径/方法的规则；多条都匹配时按列表顺序第一条生效。同一路径按请求参数内容分流暂不支持。用例选「走模拟服务」并在环境里点「内建」即指向本服务。</div></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>名称</th><th>方法</th><th>路径</th><th>状态码</th><th>延迟</th><th>命中次数</th><th>响应体</th><th>启用</th><th></th></tr>
        <tr v-for="r in mockRules" :key="r.id">
          <td>{{ r.name || '—' }}</td><td><span class="tag">{{ r.method }}</span></td>
          <td class="mono">/mock{{ r.path }}</td><td class="mut">{{ r.status_code }}</td>
          <td class="mut">{{ r.delay_ms ? r.delay_ms + ' ms' : '无' }}</td>
          <td class="mut">{{ r.hit_count ?? 0 }}<span v-if="r.last_hit_at"> · 最近 {{ String(r.last_hit_at).slice(0, 16).replace('T', ' ') }}</span></td>
          <td class="mono mut" style="max-width:320px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{ r.body }}</td>
          <td><span class="tag" :class="r.enabled ? 'ok' : 'warn'">{{ r.enabled ? '启用' : '停用' }}</span></td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="editMockRule(r)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteMockRule(r)">删除</button></td></tr>
      </table><div class="empty" v-if="!mockRules.length">暂无 Mock 规则，点「新建规则」建一条
        <button class="chip" :disabled="!canWrite" @click="newMockRule">＋ 新建规则</button></div>
      <p class="mut" style="padding:8px 12px">命中次数按真实请求命中记录统计。</p></div>
      <div class="card" v-if="mockEdit">
        <div class="sect">{{ mockEdit.id ? '编辑规则' : '新建规则' }}</div>
        <div class="form">
          <div class="field"><label>名称（按填写保存，不会偷偷改名）</label><input v-model="mockEdit.name" placeholder="如 登录成功模拟">
            <div class="help">状态码是返回的 HTTP 码（200 成功、500 出错）；延迟是故意等几毫秒再返回，测超时用。</div></div>
          <div class="field"><label>方法（默认 GET）</label>
            <select v-model="mockEdit.method"><option>GET</option><option>POST</option>
              <option>PUT</option><option>DELETE</option><option>PATCH</option><option>ANY</option></select></div>
          <div class="field"><label>路径 *（如 /user/{id}、/order/*）</label>
            <input class="mono" v-model="mockEdit.path">
            <PickChips :options="['/user/{id}', '/order/*', '/auth/login']" @pick="(v: any) => mockEdit!.path = v" />
            <div class="fielderror" data-errkey="mock.path" v-if="fieldError('mock.path')">{{ fieldError('mock.path') }}</div></div>
          <div class="field"><label>状态码（默认 200）</label><input type="number" v-model.number="mockEdit.status_code">
            <PickChips :options="[200, 201, 400, 401, 404, 500].map((n: number) => ({ label: String(n), value: n }))"
              @pick="(v: any) => mockEdit!.status_code = v" />
            <div class="fielderror" data-errkey="mock.status" v-if="fieldError('mock.status')">{{ fieldError('mock.status') }}</div></div>
          <div class="field"><label>延迟毫秒（默认 0，0~5000）</label>
            <input type="number" v-model.number="mockEdit.delay_ms">
            <PickChips :options="[{label:'无延迟',value:0},{label:'100ms',value:100},{label:'500ms',value:500},{label:'1 秒',value:1000}]"
              @pick="(v: any) => mockEdit!.delay_ms = v" />
            <div class="fielderror" data-errkey="mock.delay" v-if="fieldError('mock.delay')">{{ fieldError('mock.delay') }}</div></div>
          <div class="field"><label>启用（默认启用）</label>
            <select v-model="mockEdit.enabled"><option :value="true">启用</option>
              <option :value="false">停用</option></select></div>
          <details class="advanced full"><summary>高级：响应头（headers，一般不用改）</summary>
          <div class="field full"><label>响应头（点选模板或填 JSON）</label>
            <textarea class="mono" rows="2" v-model="mockEdit.headers_text"></textarea>
            <PickChips :options="MOCK_HEADER_PICKS"
              @pick="(v: any) => mockEdit!.headers_text = v" />
            <div class="fielderror" data-errkey="mock.headers" v-if="fieldError('mock.headers')">{{ fieldError('mock.headers') }}</div></div>
          </details>
          <div class="field full"><label>响应体（返回给用例的内容，点选模板或填 JSON/纯文本）</label>
            <textarea class="mono" rows="4" v-model="mockEdit.body"></textarea>
            <PickChips :options="MOCK_BODY_PICKS"
              @pick="(v: any) => mockEdit!.body = v" />
            <div class="fielderror" data-errkey="mock.body" v-if="fieldError('mock.body')">{{ fieldError('mock.body') }}</div></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" :disabled="isBusy('saveMock')" :title="isBusy('saveMock') ? '保存中…' : '保存 Mock 规则'"
            @click="saveMockRule">保存</button>
          <button class="btn ghost" @click="cancelEdit('mock', mockEdit, () => mockEdit = null)">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'logs'">
      <div class="top"><h1>操作日志</h1>
        <div class="sub">当前项目内用例/环境/套件等增删改记录（含操作人），最近 100 条。</div></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: !logFilter }" @click="logFilter = ''; loadLogs()">全部</button>
        <button class="chip" v-for="t in [['api_case','接口用例'],['ui_case','UI用例'],['environment','环境'],['suite','套件'],['schedule','定时'],['variable','变量'],['keyword','关键字'],['assertion_method','断言方式'],['assertion_template','检查点组合（断言组合）'],['case_template','用例模板'],['mock_rule','Mock'],['project','项目'],['project_member','成员'],['datasource','数据源'],['code_tool','Python 代码'],['user','用户']]"
          :key="t[0]" :class="{ on: logFilter === t[0] }"
          @click="logFilter = t[0]; loadLogs()">{{ t[1] }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>时间</th><th>对象</th><th>名称</th><th>操作</th><th>详情</th><th>操作人</th></tr>
        <tr v-for="log in pagedLogs.rows" :key="log.id">
          <td class="mut">{{ log.created_at?.slice(0,19).replace('T',' ') }}</td>
          <td class="mut">{{ LOG_ENTITY[log.entity_type] || log.entity_type }}</td><td>{{ log.entity_name }}</td>
          <td><span class="tag">{{ LOG_ACTION[log.action] || log.action }}</span></td>
          <td class="mut">{{ log.detail }}</td><td class="mut">{{ log.actor || '—' }}</td></tr>
      </table><div class="empty" v-if="!opLogs.length">暂无操作记录，可能是类型筛选下没有记录
        <button class="chip" @click="logFilter = ''; loadLogs()">一键清除全部筛选</button></div>
      <div class="pager" v-if="pagedLogs.total">
        <span class="mut">当前筛选共 {{ pagedLogs.total }} 条 · 第 {{ pagedLogs.cur }} / {{ pagedLogs.totalPages }} 页</span>
        <button class="chip" :disabled="pagedLogs.cur <= 1" @click="logPage = pagedLogs.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedLogs.cur >= pagedLogs.totalPages" @click="logPage = pagedLogs.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
    </section>

    <section v-if="page === 'users'">
      <div class="top"><h1>用户与成员</h1>
        <div class="sub">非全局管理员只能访问加入的项目，权限以项目内角色为准。管理员能管人，编辑者能改能跑，仅查看只能看和导出。改角色/停用/删除都会先确认。</div></div>
      <div class="card"><div class="sect">权限矩阵</div>
        <table><tr><th>角色</th><th>查看/导出</th><th>新建/修改用例与环境</th><th>执行</th><th>成员与用户管理</th></tr>
          <tr><td>管理员</td><td>能</td><td>能</td><td>能</td><td>能（全局管理员管全部用户）</td></tr>
          <tr><td>编辑者</td><td>能</td><td>能</td><td>能</td><td>不能</td></tr>
          <tr><td>仅查看</td><td>能</td><td>不能</td><td>不能</td><td>不能</td></tr></table>
        <p class="mut" v-if="userMsg" :style="{ color: userMsg.kind === 'error' ? 'var(--bad)' : 'var(--ok)', marginTop: '10px' }">{{ userMsg.text }}</p>
      </div>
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
              <option value="editor">编辑者</option><option value="readonly">仅查看</option></select>
            <div class="help">{{ ROLE_HELP[memberForm.role] }}（只对当前项目）</div></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px" v-if="isGlobalAdmin">
          <button class="btn" :disabled="!memberForm.user_id || isBusy('addMember')" :title="isBusy('addMember') ? '保存中…' : '保存成员角色'" @click="addMember">保存</button>
          <button class="btn ghost" @click="deleteProject">删除当前项目</button></div>
        <p class="mut" v-else style="margin-top:10px">成员维护需项目管理员或全局管理员操作。</p>
      </div>
      <div class="card"><div class="sect">新建项目</div>
        <div class="form">
          <div class="field"><label>项目名 *</label><input v-model="projectForm.name"><div class="fielderror" data-errkey="project.name" v-if="fieldError('project.name')">{{ fieldError('project.name') }}</div></div>
          <div class="field"><label>说明</label><input v-model="projectForm.description"></div>
        </div>
        <div style="margin-top:12px"><button class="btn" :disabled="currentUser?.role === 'readonly' || isBusy('createProject')"
          @click="createProject">创建并切换</button>
          <span class="mut"> 创建者自动成为该项目管理员；用例/环境/套件按项目隔离。</span></div>
      </div>
      <div class="card" v-if="isGlobalAdmin"><div class="sect">用户管理（管理员）</div>
        <table>
          <tr><th>用户名</th><th>邮箱</th><th>全局角色</th><th>状态</th><th>创建时间</th><th></th></tr>
          <tr v-for="u in users" :key="u.id">
            <td>{{ u.username }}<span class="mut" v-if="u.is_superuser"> · 超级用户</span></td>
            <td class="mut">{{ u.email || '未填' }}</td>
            <td><select :key="u.id + ':' + u.role" :value="u.role" :disabled="isBusy('updateUser:' + u.id)" @change="updateUser(u, { role: ($event.target as HTMLSelectElement).value })">
              <option value="admin">管理员</option><option value="editor">编辑者</option>
              <option value="readonly">仅查看</option></select></td>
            <td><span class="tag" :class="u.is_active ? 'ok' : 'warn'">{{ u.is_active ? '启用' : '停用' }}</span></td>
            <td class="mut">{{ u.date_joined?.slice(0,10) }}</td>
            <td style="white-space:nowrap">
              <button class="chip" :disabled="isBusy('updateUser:' + u.id)" @click="updateUser(u, { is_active: !u.is_active })">{{ u.is_active ? '停用' : '启用' }}</button>
              <button class="chip" @click="resetUserPassword(u)">重置密码</button>
              <button class="chip" :disabled="isBusy('deleteUser:' + u.id)" @click="deleteUser(u)">删除</button></td></tr>
        </table>
        <div class="sect" style="margin-top:16px">新建用户</div>
        <div class="form">
          <div class="field"><label>用户名 *</label><input v-model="userForm.username">
            <div class="fielderror" data-errkey="user.username" v-if="fieldError('user.username')">{{ fieldError('user.username') }}</div></div>
          <div class="field"><label>初始密码 *（至少 6 位）</label>
            <input type="password" v-model="userForm.password" autocomplete="new-password">
            <div class="help">创建后把用户名和初始密码告诉本人，用它就能登录验证权限；登录后可自行修改。忘了密码管理员可在用户列表重置，重置后旧登录失效。</div>
            <div class="fielderror" data-errkey="user.password" v-if="fieldError('user.password')">{{ fieldError('user.password') }}</div></div>
          <div class="field"><label>全局角色（默认编辑者）</label>
            <select v-model="userForm.role"><option value="admin">管理员</option>
              <option value="editor">编辑者</option><option value="readonly">仅查看</option></select>
            <div class="help">{{ ROLE_HELP[userForm.role] }}</div></div>
          <div class="field"><label>邮箱（可选）</label><input type="email" v-model="userForm.email" placeholder="name@example.com">
            <div class="fielderror" data-errkey="user.email" v-if="fieldError('user.email')">{{ fieldError('user.email') }}</div></div>
          <div class="field"><label>加入项目（可选）</label>
            <select v-model.number="userForm.project_id">
              <option :value="null">暂不加入，创建后再加</option>
              <option v-for="pr in projects" :key="pr.id" :value="pr.id">{{ pr.name }}</option></select></div>
          <div class="field" v-if="userForm.project_id"><label>项目角色（默认编辑者）</label>
            <select v-model="userForm.project_role"><option value="admin">管理员</option>
              <option value="editor">编辑者</option><option value="readonly">仅查看</option></select>
            <div class="help">{{ ROLE_HELP[userForm.project_role] }}（只对这个项目）</div></div>
        </div>
        <div style="margin-top:12px"><button class="btn" :disabled="isBusy('createUser')" :title="isBusy('createUser') ? '创建中…' : '创建用户'" @click="createUser">创建用户</button>
          <span class="mut"> 选了项目会一并加入；不选则创建后到上方再加。</span></div>
      </div>
      <p class="mut" v-else>用户管理仅管理员可见；你可查看当前项目成员与新建项目。</p>
    </section>

    <section v-if="page === 'tools'">
      <div class="top"><h1>工具</h1>
        <div class="sub">按分类分页，一页只干一件事：通知 / Mock / Python 代码 / Redis / 模板下载。</div></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: toolTab === 'notify' }" @click="toolTab = 'notify'">通知</button>
        <button class="chip" :class="{ on: toolTab === 'mock' }" @click="page = 'mock'">Mock</button>
        <button class="chip" :class="{ on: toolTab === 'code' }" @click="toolTab = 'code'">Python 代码</button>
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
          <div class="c2grow"><span class="c2name">UI 关键字 · {{ keywords.length }}</span>
            <div class="c2meta">操作/断言/业务分组 · Excel 模板下载</div></div>
          <button class="c2icon chev" @click="toolOpen = toolTab === 'templates' ? '' : 'keywords'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
      </div>
      <div class="card" v-if="notify && toolTab === 'notify'"><div class="sect">通知管理（执行完成后自动发送汇总）</div>
        <p class="mut" style="margin-bottom:12px">执行完把结果发到群里或邮箱。机器人地址（webhook）就是群机器人给的一串网址，平台往这个网址发消息，群里就能收到。密钥只存平台配置，接口返回脱敏（****** 表示不修改，清空表示删除）；发送失败会如实记录在执行详情的通知记录里。飞书暂无入口，不要把飞书地址填到钉钉/企微里。</p>
        <div class="sect" style="font-size:13.5px">钉钉
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.dingtalk_enabled"> 启用</label></div>
        <div class="form">
          <div class="field full"><label>钉钉机器人地址（webhook）</label>
            <div class="help">去哪获取：钉钉群 → 群设置 → 机器人 → 添加自定义机器人，复制它的 webhook 地址粘到这里；安全设置选「加签」时把密钥填下面。</div><input class="mono" v-model="notify.dingtalk_webhook" placeholder="https://oapi.dingtalk.com/robot/send?access_token=..."><div class="fielderror" data-errkey="notify.dingtalk" v-if="fieldError('notify.dingtalk')">{{ fieldError('notify.dingtalk') }}</div></div>
          <div class="field"><label>加签密钥（机器人安全设置选「加签」时填）</label><input type="password" v-model="notify.dingtalk_secret"></div>
        </div>
        <div class="sect" style="font-size:13.5px;margin-top:16px">企业微信
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.wechat_enabled"> 启用</label></div>
        <div class="form">
          <div class="field full"><label>企业微信机器人地址（webhook）</label>
            <div class="help">去哪获取：企业微信群 → 群设置 → 群机器人 → 添加机器人，复制 webhook 地址粘到这里。</div><input class="mono" v-model="notify.wechat_webhook" placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."><div class="fielderror" data-errkey="notify.wechat" v-if="fieldError('notify.wechat')">{{ fieldError('notify.wechat') }}</div></div>
        </div>
        <div class="sect" style="font-size:13.5px;margin-top:16px">邮件通知
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.email_enabled"> 启用</label></div>
        <div class="form">
          <div class="field"><label>邮件服务器主机</label><input class="mono" v-model="notify.smtp_host" placeholder="smtp.qq.com">
            <PickChips :options="['smtp.qq.com', 'smtp.163.com', 'smtp.gmail.com', 'smtp.exmail.qq.com']"
              @pick="(v: any) => notify!.smtp_host = v" /><div class="fielderror" data-errkey="notify.smtp_host" v-if="fieldError('notify.smtp_host')">{{ fieldError('notify.smtp_host') }}</div></div>
          <div class="field"><label>邮件服务器端口</label><input type="number" v-model.number="notify.smtp_port">
            <PickChips :options="[{label:'SSL 465',value:465},{label:'STARTTLS 587',value:587},{label:'25',value:25}]"
              @pick="(v: any) => notify!.smtp_port = v" /><div class="fielderror" data-errkey="notify.smtp_port" v-if="fieldError('notify.smtp_port')">{{ fieldError('notify.smtp_port') }}</div></div>
          <div class="field"><label>邮件账号</label><input v-model="notify.smtp_user"><div class="fielderror" data-errkey="notify.smtp_user" v-if="fieldError('notify.smtp_user')">{{ fieldError('notify.smtp_user') }}</div></div>
          <div class="field"><label>邮件密码 / 授权码</label><input type="password" v-model="notify.smtp_password">
            <div class="help">去哪获取：邮箱设置里开 SMTP 后生成的授权码（QQ/163 邮箱一般填授权码，不是登录密码）。</div></div>
          <div class="field"><label>加密方式</label>
            <select v-model="notify.smtp_use_ssl"><option :value="true">SSL（常用 465 端口）</option><option :value="false">非 SSL（可勾 STARTTLS）</option></select></div>
          <div class="field"><label>加密连接（STARTTLS，非 SSL 时）</label>
            <select v-model="notify.smtp_use_tls"><option :value="true">启用</option><option :value="false">不启用</option></select></div>
          <div class="field"><label>发件人（留空用邮件账号）</label><input v-model="notify.email_from"><div class="fielderror" data-errkey="notify.from" v-if="fieldError('notify.from')">{{ fieldError('notify.from') }}</div></div>
          <div class="field"><label>收件人（多个用逗号分隔）</label><input v-model="notify.email_recipients"><div class="fielderror" data-errkey="notify.recipients" v-if="fieldError('notify.recipients')">{{ fieldError('notify.recipients') }}</div></div>
          <div class="field full"><label>报告链接（通知里附带，可留空）</label><input class="mono" v-model="notify.report_link" placeholder="https://..."><div class="fielderror" data-errkey="notify.report_link" v-if="fieldError('notify.report_link')">{{ fieldError('notify.report_link') }}</div></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn" :disabled="isBusy('saveNotify') || notifyBusy" :title="isBusy('saveNotify') ? '保存中…' : '保存通知配置'" @click="saveNotifyClick">保存</button>
          <button class="btn ghost" :disabled="notifyBusy" @click="testNotify()">发送测试消息（全部已启用）</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('dingtalk')">测钉钉</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('wechat')">测企业微信</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('email')">测邮件</button>
          <button class="chip" :disabled="!notify.dingtalk_webhook || notify.dingtalk_webhook.includes('******')"
            @click="copyText(notify.dingtalk_webhook, '钉钉机器人地址')">复制钉钉地址</button>
          <button class="chip" :disabled="!notify.wechat_webhook || notify.wechat_webhook.includes('******')"
            @click="copyText(notify.wechat_webhook, '企业微信机器人地址')">复制企微地址</button>
          <button class="chip" v-if="notifyMsg" @click="notifyMsg = ''">清空测试结果</button>
        </div>
        <p class="mut" v-if="notifyMsg" style="margin-top:8px">{{ notifyMsg }}</p>
      </div>
      

      <div class="card" v-if="toolTab === 'code'"><div class="sect">Python 代码管理（类型可自定义）</div>
        <p class="mut" style="margin-bottom:10px">需要用代码扩展的地方都放一处管，例如接口工具函数、UI 关键字实现、断言/提取扩展、数据预处理、加密解密等，包括但不限于这些。像框架里写函数一样，写好后用例里直接引用，如参数里写 <span class="mono">&#123;&#123; md5_sign(token) &#125;&#125;</span>，执行时自动算好填进去。通知、Mock、数据库/缓存连接、报告等已在各自页面选填配置，不用写代码，不放这里。</p>
        <p class="mut" style="margin-bottom:10px">边界说明：UI 关键字实现类代码目前能在 UI 步骤参数里引用、也能试运行，但不会替换 UI 执行引擎的内置关键字实现（点击、输入等仍按内置实现跑）；要改基础操作实现还需改平台代码。</p>
        <div class="toolbar">
          <button class="btn" :disabled="!canWrite" @click="newCodeTool()">＋ 新增代码</button>
          <span class="mut">从示例开始：</span>
          <button v-for="tpl in CODE_TEMPLATES" :key="tpl.label" class="chip" :disabled="!canWrite" @click="newCodeTool(tpl)">{{ tpl.label }}</button>
        </div>
        <p class="mut">上面只是预置示例，类型不限于这几个——可以自己新增、改名、删除类型，以后有别的代码也能自成一类。编辑时直接输入一个新类型名保存，就会新建这个类型。</p>
        <div class="toolbar" style="margin-top:10px">
          <span class="mut">按类型看：</span>
          <button class="chip" :class="{ on: !codeKindFilter }" @click="codeKindFilter = ''">全部 {{ codeTools.length }}</button>
          <button v-for="k in codeKinds" :key="k.name" class="chip" :class="{ on: codeKindFilter === k.name }"
            @click="codeKindFilter = k.name">{{ k.name }} {{ k.count }}</button>
          <span v-if="canWrite" style="display:inline-flex;gap:6px;align-items:center">
            <input v-model="newKindName" placeholder="输入新类型名" style="border:1px dashed var(--line);border-radius:999px;padding:6px 12px" @keyup.enter="addCodeKind">
            <button class="chip" @click="addCodeKind">＋ 新增类型</button></span>
        </div>
        <div style="overflow-x:auto"><table>
          <tr><th>名称</th><th>类型</th><th>用途</th><th>引用处</th><th>引用次数</th><th>启用</th><th></th></tr>
          <tr v-for="t in filteredCodeTools" :key="t.id">
            <td class="mono"><b>{{ t.name }}</b></td>
            <td><span class="tag">{{ t.kind }}</span></td>
            <td class="mut wrapcell" :title="t.description">{{ t.description || '—' }}
              <pre class="codepreview" :title="t.code">{{ t.code }}</pre></td>
            <td class="mono mut">{{ codeUsagePlace(t) }}</td>
            <td class="mut">{{ t.ref_count ?? 0 }} 次</td>
            <td><span class="swrow"><button type="button" class="switch" :class="{ off: !t.enabled }"
              :disabled="!canWrite" :aria-label="(t.enabled ? '停用 ' : '启用 ') + t.name"
              @click="toggleCodeTool(t)"></button><span :class="t.enabled ? 'on-t' : 'off-t'">{{ t.enabled ? '启用' : '停用' }}</span></span></td>
            <td style="white-space:nowrap">
              <button class="chip" @click="copyText('{{ ' + t.name + '() }}', '引用写法')">复制引用</button>
              <button class="chip" @click="editCodeTool(t)">{{ canWrite ? '编辑' : '查看' }}</button>
              <button class="chip" :disabled="!canWrite" @click="deleteCodeTool(t)">删除</button></td></tr>
        </table></div>
        <div class="empty" v-if="!filteredCodeTools.length">还没有这类代码，点「＋ 新增代码」或从上面的示例开始</div>
        <div class="toolbar" style="margin-top:12px">
          <span class="mut">类型管理：</span>
          <span v-for="k in codeKinds" :key="'m'+k.name" class="tag" style="padding:5px 10px">{{ k.name }}（{{ k.count }}）
            <button class="linkbtn" :disabled="!canWrite" @click="kindRename = { old: k.name, name: k.name }">改名</button> ·
            <button class="linkbtn" :disabled="!canWrite" @click="deleteCodeKind(k)">删除</button></span>
        </div>
        <div v-if="kindRename" class="toolbar">
          <span class="mut">把类型「{{ kindRename.old }}」改名为：</span>
          <input v-model="kindRename.name" style="border:1px solid var(--line);border-radius:999px;padding:6px 12px" @keyup.enter="renameCodeKind">
          <button class="btn" @click="renameCodeKind">保存</button>
          <button class="chip" @click="kindRename = null">取消</button>
        </div>
        <p class="help">删除类型前会提示有几个代码在用它，删除后代码归入「未分类」，不会删代码；改名后代码自动跟着变。停用后引用它的用例执行会明确报错，不会静默跳过。仅编辑者以上可新增/修改/试运行，仅查看只能看列表。</p>
        <div v-if="codeEdit" style="margin-top:16px;border-top:1px solid var(--line);padding-top:14px">
          <div class="sect">{{ codeEdit.id ? '编辑 ' + codeEdit.name : '新增代码' }}</div>
          <div class="form">
            <div class="field"><label>函数名（用例里引用的名字）</label>
              <input class="mono" v-model="codeEdit.name" :disabled="!canWrite" placeholder="如 md5_sign">
              <div class="help">字母或下划线开头；代码里函数名要和它一致。</div>
              <div class="fielderror" data-errkey="code.name" v-if="fieldError('code.name')">{{ fieldError('code.name') }}</div></div>
            <div class="field"><label>类型（可自定义）</label>
              <input v-model="codeEdit.kind" list="code-kind-list" :disabled="!canWrite" placeholder="选择已有类型，或直接输入新类型">
              <datalist id="code-kind-list"><option v-for="k in codeKinds" :key="k.name" :value="k.name"></option></datalist>
              <div class="help">直接输入一个新名字保存，就会新建这个类型；不用先去别处建分类。</div>
              <div class="fielderror" data-errkey="code.kind" v-if="fieldError('code.kind')">{{ fieldError('code.kind') }}</div></div>
            <div class="field"><label>说明（干什么的）</label>
              <input v-model="codeEdit.description" :disabled="!canWrite" placeholder="如 登录参数 MD5 签名"></div>
            <div class="field"><label>启用 / 停用</label>
              <div class="swrow" style="padding:7px 0">
                <button type="button" class="switch" :class="{ off: !codeEdit.enabled }" :disabled="!canWrite"
                  :aria-label="codeEdit.enabled ? '停用' : '启用'" @click="toggleCodeEdit"></button>
                <span :class="codeEdit.enabled ? 'on-t' : 'off-t'">{{ codeEdit.enabled ? '已启用' : '已停用' }}</span>
                <span class="mut">{{ codeEdit.id ? '点开关立即保存，列表里也能直接拨' : '保存后生效' }}</span></div></div>
            <div class="field full"><label>Python 代码</label>
              <div class="codeeditor">
                <pre class="codelines">{{ codeEdit.code.split('\n').map((_: any, i: number) => i + 1).join('\n') }}</pre>
                <textarea class="mono" v-model="codeEdit.code" :disabled="!canWrite" spellcheck="false"
                  rows="10" wrap="off" @keydown="onCodeKeydown"
                  placeholder="def my_tool(text):&#10;    return str(text)"></textarea>
              </div>
              <div class="help">粘贴多行代码换行和缩进原样保留，Tab 插入 4 空格。可导入：hashlib / hmac / base64 / json / time / datetime / re / math / random / uuid 等；不允许读文件、联网、执行命令，保存时自动检查并指出问题。执行在独立沙箱里跑（3 秒超时）。</div>
              <div class="fielderror" data-errkey="code.code" v-if="fieldError('code.code')">{{ fieldError('code.code') }}</div></div>
            <div class="field full"><label>试运行参数（JSON 数组）</label>
              <input class="mono" v-model="codeTestArgs" :disabled="!canWrite" placeholder='["abc"]'>
              <div class="help">按函数参数顺序填，如两个参数 ["abc", "key"]。</div></div>
          </div>
          <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <button class="btn" :disabled="!canWrite || isBusy('saveCodeTool')" @click="saveCodeTool">保存</button>
            <button class="btn ghost" :disabled="!canWrite" @click="testCodeTool">试运行</button>
            <button class="chip" @click="cancelEdit('code', codeEdit, () => codeEdit = null)">取消</button>
            <span class="mut mono" v-if="codeTestResult">{{ codeTestResult }}</span>
          </div>
        </div>
      </div>
      <div class="card" v-if="toolTab === 'templates'"><div class="sect">Excel 模板下载</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn ghost" @click="download('/api/template/api', 'api_template.xlsx', '接口用例模板已下载：api_template.xlsx（22 列）')">接口用例模板（22 列）</button>
          <button class="btn ghost" @click="download('/api/template/ui', 'ui_template.xlsx', 'UI 用例模板已下载：ui_template.xlsx（12 列）')">UI 用例模板（12 列）</button></div>
        <p class="mut" style="margin-top:8px">模板含中文表头行与字段名行，填好后在用例页「导入用例」即可。</p></div>
      <div class="card" v-if="redisCfg && toolTab === 'redis'"><div class="sect">Redis 工具</div>
        <p class="mut" style="margin-bottom:12px">Redis 是缓存：把常用数据临时存在内存里加速，如登录 token、验证码。这里配连接、看缓存里存了什么（键名匹配，上限 50 条展示）。主机填机器地址、端口默认 6379、数据库编号默认 0。配置保存需管理员，密码脱敏。</p>
        <div class="form">
          <div class="field"><label>主机（缓存在哪台机器）</label><input class="mono" v-model="redisCfg.redis_host" placeholder="如 127.0.0.1">
            <PickChips :options="['127.0.0.1', 'localhost']" @pick="(v: any) => redisCfg!.redis_host = v" /><div class="fielderror" data-errkey="redis.host" v-if="fieldError('redis.host')">{{ fieldError('redis.host') }}</div></div>
          <div class="field"><label>端口（默认 6379，范围 1~65535）</label><input type="number" v-model.number="redisCfg.redis_port">
            <PickChips :options="[{label:'默认 6379',value:6379}]" @pick="(v: any) => redisCfg!.redis_port = v" /><div class="fielderror" data-errkey="redis.port" v-if="fieldError('redis.port')">{{ fieldError('redis.port') }}</div></div>
          <div class="field"><label>数据库编号（默认 0）</label><input type="number" v-model.number="redisCfg.redis_db">
            <PickChips :options="[0,1,2,3].map((n: number) => ({ label: 'DB ' + n, value: n }))"
              @pick="(v: any) => redisCfg!.redis_db = v" /><div class="fielderror" data-errkey="redis.db" v-if="fieldError('redis.db')">{{ fieldError('redis.db') }}</div></div>
          <div class="field"><label>用户名（可选）</label><input v-model="redisCfg.redis_username"></div>
          <div class="field"><label>密码（****** 表示不修改）</label>
            <input type="password" v-model="redisCfg.redis_password"></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn" :disabled="!isGlobalAdmin || isBusy('saveRedis')" :title="isBusy('saveRedis') ? '保存中…' : '保存 Redis 配置'" @click="saveRedis">保存</button>
          <button class="btn ghost" @click="testRedis">测试连接</button>
          <input class="search" style="flex:none;width:200px" v-model="redisPattern" placeholder="键名模式，如 user:*" @keyup.enter="searchRedisKeys" @keyup.esc="redisPattern = '*'">
          <button class="chip" @click="searchRedisKeys">查看 key</button>
        </div>
        <p class="mut" v-if="redisMsg" style="margin-top:8px">{{ redisMsg }}</p>
        <table v-if="redisKeys.length" style="margin-top:10px">
          <tr><th>键名</th><th>类型</th><th>剩余秒数</th><th>值预览</th></tr>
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
      <div class="toolbar"><span class="searchwrap"><input class="search" v-model="keywordQueryInput" placeholder="搜索关键字，如 login / 点击（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('kw')" @keyup.esc="searchClear('kw')"><button v-if="keywordQueryInput" class="searchclear" title="清空搜索" aria-label="清空搜索" @click="searchClear('kw')">×</button></span>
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
          <td class="mut">被 {{ k.ref_case_count ?? 0 }} 条用例引用</td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="editKeyword(k)">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteKeyword(k)">删除</button></td></tr>
      </table><div class="empty" v-if="!filteredKeywords.length">没有符合条件的关键字
        <button class="chip" @click="clearFilters('kw')">清除筛选</button>
        <button class="chip" :disabled="!canWrite" @click="newKeyword">＋ 新增关键字</button></div>
      <div class="pager" v-if="pagedKeywords.total">
        <span class="mut">筛选后共 {{ pagedKeywords.total }} 条（全部 {{ keywords.length }} 条） · 第 {{ pagedKeywords.cur }} / {{ pagedKeywords.totalPages }} 页</span>
        <button class="chip" :disabled="pagedKeywords.cur <= 1" @click="kwPage = pagedKeywords.cur - 1">上一页</button>
        <button class="chip" :disabled="pagedKeywords.cur >= pagedKeywords.totalPages" @click="kwPage = pagedKeywords.cur + 1">下一页</button>
        <label class="mut">每页 <select class="envsel" v-model.number="pageSize">
          <option :value="10">10</option><option :value="20">20</option>
          <option :value="50">50</option><option :value="100">100</option></select> 条</label></div></div>
      <div class="card" v-if="keywordEdit">
        <div class="sect">{{ keywordEdit.id ? '编辑关键字' : '新增关键字' }}</div>
        <div class="form">
          <div class="field"><label>关键字名称 *</label><input class="mono" v-model="keywordEdit.name">
            <div class="help">改名会提示影响用例，并可同步更新引用{{ keywordEdit.id ? `；当前被 ${keywords.find(k => k.id === keywordEdit?.id)?.ref_case_count ?? 0} 条用例引用` : '' }}</div>
            <div class="fielderror" data-errkey="keyword.name" v-if="fieldError('keyword.name')">{{ fieldError('keyword.name') }}</div></div>
          <div class="field"><label>分类</label>
            <select v-model="keywordEdit.category"><option>操作</option><option>断言</option><option>业务</option></select></div>
          <div class="field full"><label>中文说明（填写用例时下拉显示）</label>
            <input v-model="keywordEdit.description"></div>
        </div>
        <p class="mut" style="margin-top:12px" v-if="keywordEdit.id">
          这一步要找页面元素吗？<b>{{ stepGuide(keywordEdit.name)?.needs_locator ? '要，填的时候选找法和文字' : '不用' }}</b> ·
          这一步要填数据吗？<b>{{ stepGuide(keywordEdit.name)?.data ? '要：' + stepGuide(keywordEdit.name)?.data?.title : '不用' }}</b> ·
          被 {{ keywords.find(k => k.id === keywordEdit?.id)?.ref_case_count ?? 0 }} 条用例引用</p>
        <p class="mut" style="margin-top:12px" v-else>新关键字先起名字、写中文说明；要找元素/要填数据由下面组合步骤决定，保存后用例里就能选。</p>
        <div class="sect" style="margin-top:16px">业务组合步骤（可选；填了即为组合关键字，执行/导出展开）</div>
        <div v-for="(st, i) in keywordEdit.steps" :key="i" class="extractrow">
          <div class="kvrow assert">
            <div><label>步骤名称</label><input v-model="st.step_name" list="step-name-suggest"></div>
            <div><label>关键字</label>
              <select v-model="st.keyword"><option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option></select></div>
            <button class="xbtn" title="删掉这一行" aria-label="删掉这一行" @click="keywordEdit.steps.splice(i, 1)">×</button>
          </div>
          <div class="form" style="margin-top:8px">
            <LocatorTpl v-if="stepNeeds(st.keyword).by" :target="st" />
            <details class="advanced full" v-if="stepNeeds(st.keyword).by">
              <summary>高级：技术定位写法（xpath / CSS，一般不用改）{{ st.by ? ' · 当前 ' + byLabel(st.by) : '' }}</summary>
              <div class="form" style="margin-top:8px">
              <div class="field"><label>定位方式</label>
                <select v-model="st.by"><option value="">— 请选择 —</option><option v-for="b in BY_OPTIONS" :key="b" :value="b">{{ byLabel(b) }}</option></select>
                <div class="help">{{ locatorGuide(st.by).help }}</div></div>
              <div class="field" v-if="stepNeeds(st.keyword).value">
                <label>{{ stepLocatorTitle(st.keyword) }}</label>
                <input class="mono" v-model="st.value" :placeholder="'例：' + locatorGuide(st.by).example"></div>
              </div></details>
            <div class="field" v-if="stepNeeds(st.keyword).data">
              <label>{{ stepDataGuide(st.keyword).title }}</label>
              <input class="mono" v-model="st.data" :placeholder="'例：' + stepDataGuide(st.keyword).example">
              <PickChips :options="stepDataPicks(st.keyword)" @pick="(v: any) => st.data = v" />
              <div class="help">{{ stepDataGuide(st.keyword).help }}</div></div>
            <p class="mut" v-if="stepUnusedNote(st.keyword)">{{ stepUnusedNote(st.keyword) }}</p>
          </div>
        </div>
        <button class="addrow" @click="keywordEdit.steps.push({ step_name: '', keyword: 'click', by: '', value: '', data: '', index: null })">＋ 加组合步</button>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" :disabled="isBusy('saveKeyword')" :title="isBusy('saveKeyword') ? '保存中…' : '保存关键字'" @click="saveKeyword">保存</button>
          <button class="btn ghost" @click="cancelEdit('keyword', keywordEdit, () => keywordEdit = null)">取消</button></div>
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
          <td class="mut">累计套用 {{ t.used_count }} 次（只增不减，删用例不回退）· 现有 {{ t.ref_case_count }} 条用例引用</td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="caseTemplateEdit = JSON.parse(JSON.stringify(t))">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteTemplate('case', t)">删除</button></td></tr>
      </table><div class="empty" v-if="!caseTemplates.length">暂无用例模板，点上方新建，或在用例列表「存模板」
        <button class="chip" :disabled="!canWrite" @click="newCaseTemplate('api')">＋ 接口模板</button></div></div>
      <div class="card" v-if="caseTemplateEdit">
        <div class="sect">{{ caseTemplateEdit.id ? '编辑用例模板' : '新增用例模板' }}</div>
        <div class="form">
          <div class="field"><label>模板名称 *</label><input v-model="caseTemplateEdit.name"><div class="fielderror" data-errkey="template.name" v-if="fieldError('template.name')">{{ fieldError('template.name') }}</div></div>
          <div class="field"><label>类型</label>
            <div class="toolbar" style="margin:0">
              <button class="chip kind-api" :class="{ on: caseTemplateEdit.kind === 'api' }" @click="setTemplateKind('api')">接口</button>
              <button class="chip kind-ui" :class="{ on: caseTemplateEdit.kind === 'ui' }" @click="setTemplateKind('ui')">UI</button>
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
          <div class="sect" style="margin-top:16px">步骤骨架（默认带打开页面 + 断言成功提示，可改可删）</div>
          <div v-for="(st, i) in caseTemplateEdit.steps" :key="i" class="extractrow">
            <div class="kvrow assert">
              <div><label>步骤名称</label><input v-model="st.fields.step_name" list="step-name-suggest"></div>
              <div><label>关键字</label>
                <select v-model="st.fields.keyword"><option v-for="k in keywords" :key="k.id" :value="k.name">{{ k.name }} · {{ k.description }}</option></select></div>
              <button class="xbtn" title="删掉这一行" aria-label="删掉这一行" @click="caseTemplateEdit.steps.splice(i, 1)">×</button>
            </div>
            <div class="form" style="margin-top:8px">
              <LocatorTpl v-if="stepNeeds(st.fields.keyword).by" :target="st.fields" />
              <details class="advanced full" v-if="stepNeeds(st.fields.keyword).by">
                <summary>高级：技术定位写法（xpath / CSS，一般不用改）{{ st.fields.by ? ' · 当前 ' + byLabel(st.fields.by) : '' }}</summary>
                <div class="form" style="margin-top:8px">
                <div class="field"><label>定位方式</label>
                  <select v-model="st.fields.by"><option value="">— 请选择 —</option><option v-for="b in BY_OPTIONS" :key="b" :value="b">{{ byLabel(b) }}</option></select>
                  <div class="help">{{ locatorGuide(st.fields.by).help }}</div></div>
                <div class="field" v-if="stepNeeds(st.fields.keyword).value">
                  <label>{{ stepLocatorTitle(st.fields.keyword) }}</label>
                  <input class="mono" v-model="st.fields.value"
                    :placeholder="'例：' + locatorGuide(st.fields.by).example"></div>
                </div></details>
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
          <button class="addrow" @click="caseTemplateEdit.steps.push({ fields: { step_num: caseTemplateEdit.steps.length + 1, step_name: '', keyword: 'click', by: '', value: '', data: '', index: null } })">＋ 加一步</button>
        </template>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" :disabled="isBusy('saveTemplate')" :title="isBusy('saveTemplate') ? '保存中…' : '保存用例模板'" @click="saveCaseTemplate">保存</button>
          <button class="btn ghost" @click="cancelEdit('template', caseTemplateEdit, () => caseTemplateEdit = null)">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'backup'">
      <div class="top"><h1>备份恢复</h1>
        <div class="sub">项目 JSON 备份/恢复与账号密码，一页只干系统维护。</div></div>
      <div class="card"><div class="sect">平台数据备份 / 恢复</div>
        <p class="mut" style="margin-bottom:8px">当前项目现在有：接口用例 {{ dash.api_cases ?? apiCases.length }} 条 · UI 用例 {{ dash.ui_cases ?? uiCases.length }} 条（{{ dash.ui_steps ?? uiCases.reduce((n: number, c: AnyObj) => n + (c.steps?.length || 0), 0) }} 步）· 套件 {{ dash.suites ?? suites.length }} 个 · 环境 {{ dash.environments ?? envs.length }} 个 · 变量 {{ dash.variables ?? variables.length }} 个（读工作台统计，与备份文件里的 counts 同源，增删后这里跟着变）。</p>
        <p class="mut" style="margin-bottom:12px">导出当前项目 JSON 备份（用例含原始单元格层、环境/变量密钥脱敏、套件/变量/Mock/定时/成员）；恢复可选新建项目或覆盖同名项目（覆盖需管理员）。</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn ghost" @click="download(`/api/backup/export?project_id=${currentProjectId}`, 'platform_backup.json', '项目备份已下载：platform_backup.json')">导出当前项目备份</button>
          <select class="envsel" v-model="backupMode">
            <option value="create_new">恢复为新项目</option>
            <option value="overwrite">覆盖同名项目（管理员）</option></select>
          <label class="btn ghost" style="cursor:pointer">选择备份文件恢复
            <input type="file" accept=".json" style="display:none" @change="onBackupFile"></label>
        </div>
        <div v-if="backupResult" style="margin-top:10px">
          <p class="mut" v-for="(r, i) in backupResult.restored" :key="i">
            已恢复项目「{{ r.name }}」：接口 {{ r.api_cases }} 条 · UI {{ r.ui_cases }} 条</p>
          <p class="mut" v-for="(x, i) in (backupResult.file_counts || []).filter((y: AnyObj) => y.counts)" :key="'fc'+i">
            备份文件 counts「{{ x.name }}」：接口 {{ x.counts.api_cases }} · UI {{ x.counts.ui_cases }}（{{ x.counts.ui_steps }} 步）· 套件 {{ x.counts.suites }} · 环境 {{ x.counts.environments }} · 变量 {{ x.counts.variables }}</p>
          <p class="mut" v-for="(w, i) in backupResult.warnings" :key="'w'+i"
            style="color:var(--warn)">⚠ {{ w }}</p>
        </div>
      </div>
      <div class="card"><div class="sect">修改密码</div>
        <div class="form">
          <div class="field"><label>原密码 *</label><input type="password" v-model="pwdForm.old_password"><div class="fielderror" data-errkey="pwd.old" v-if="fieldError('pwd.old')">{{ fieldError('pwd.old') }}</div></div>
          <div class="field"><label>新密码 *（至少 6 位）</label><input type="password" v-model="pwdForm.new_password"><div class="fielderror" data-errkey="pwd.new" v-if="fieldError('pwd.new')">{{ fieldError('pwd.new') }}</div></div>
        </div>
        <div style="margin-top:12px"><button class="btn" :disabled="isBusy('changePassword')" @click="changePassword">修改密码</button>
          <span class="mut"> 修改后其他设备登录失效。</span></div>
      </div>
      <div class="card"><div class="sect">其他工具</div>
        <table>
          <tr><td>Mock 服务</td><td><span class="tag ok">已实现</span>
            <span class="mut"> 「Mock」页维护规则，按路径返回；用例选「走模拟服务」、环境模拟地址点「内建」即指向本服务</span></td></tr>
          <tr><td>Allure 报告</td><td><span class="tag ok">已接</span>
            <span class="mut"> 执行后生成 Allure 数据；本地装了 Allure 工具时可生成离线单文件，未装时用平台单文件并标注</span></td></tr>
          <tr><td>定时任务</td><td><span class="tag ok">已实现</span>
            <span class="mut"> 「定时任务」页点选频率定时触发套件</span></td></tr>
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
          <span class="searchwrap"><input class="search" v-model="impactSearchInput" placeholder="按编号/名称过滤（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('impact')" @keyup.esc="searchClear('impact')"><button v-if="impactSearchInput" class="searchclear" title="清空搜索" aria-label="清空搜索" @click="searchClear('impact')">×</button></span>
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
          <span class="searchwrap"><input class="search" v-model="impactSearchInput" placeholder="搜索编号/名称（回车搜索，/ 聚焦）" @keyup.enter="searchEnter('impact')" @keyup.esc="searchClear('impact')"><button v-if="impactSearchInput" class="searchclear" title="清空搜索" aria-label="清空搜索" @click="searchClear('impact')">×</button></span>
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

  <div class="mask" v-if="showImport" @click.self="showImport = false" @dragover.prevent @drop.prevent="onImportDrop">
    <div class="modal">
      <h3 style="font-size:17px">导入用例</h3>
      <p class="mut" style="margin-top:6px">只接受 .xlsx 文件，自动识别两种格式：接口用例 22 列、UI 用例 12 列；
        字段、类型、页签与行序无损保留。导入到当前项目「{{ currentProject?.name }}」。</p>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        <button class="chip" @click="download('/api/template/api', 'api_template.xlsx', '接口用例模板已下载：api_template.xlsx（22 列）')">下载接口模板（22 列）</button>
        <button class="chip" @click="download('/api/template/ui', 'ui_template.xlsx', 'UI 用例模板已下载：ui_template.xlsx（12 列）')">下载 UI 模板（12 列）</button>
      </div>
      <div class="field" style="margin-top:12px"><label>编号已存在时怎么办（默认报错）</label>
        <select v-model="importConflict">
          <option value="error">报错：整批不导入，先改编号再导（默认）</option>
          <option value="overwrite">覆盖：用文件里的内容替换已有同编号用例</option>
          <option value="skip">跳过：同编号行不导入，其余正常导入</option>
        </select>
        <div class="help">{{ importConflict === 'overwrite'
          ? '注意：覆盖后已有用例内容被替换，不能撤销。'
          : importConflict === 'skip' ? '跳过的行数会在结果里报出来。'
          : '只要有一条编号冲突，整批都不导入。' }}</div></div>
      <label class="drop" style="display:block" :style="isBusy('import') ? 'opacity:.6;pointer-events:none' : ''">
        {{ isBusy('import') ? '导入中…' : '点击选择或拖入 .xlsx 文件（选好立即导入）' }}
        <input type="file" accept=".xlsx" style="display:none" :disabled="isBusy('import')"
          @change="onImportFile"></label>
      <div v-if="importResult">
        <table>
          <tr><th>识别结果</th><th>内容</th></tr>
          <tr><td>格式</td><td class="mut">{{ importResult.kind === 'ui' ? 'UI 用例（12 列）'
            : importResult.kind === 'api' ? '接口用例（22 列）' : '未识别'
            }}<template v-if="importResult.sheets?.length"> · 页签：{{ importResult.sheets.join('、') }}</template></td></tr>
          <tr><td>导入</td><td class="mut">接口 {{ importResult.imported?.api ?? 0 }} 条 · UI {{ importResult.imported?.ui ?? 0 }} 条</td></tr>
          <tr><td>校验</td><td><span class="tag" :class="importResult.errors?.length ? 'bad' : 'ok'">
            {{ importResult.errors?.length ? importResult.errors.length + ' 行有误未导入' : '通过' }}</span></td></tr>
        </table>
        <p class="mut" v-if="importResult.detail" style="color:var(--bad);margin-top:8px">{{ importResult.detail }}</p>
        <p class="mut" v-for="(c, i) in importResult.conflicts || []" :key="'c'+i">
          编号冲突：{{ c.kind === 'ui' ? 'UI' : '接口' }}用例 {{ c.case_uid }}（页签 {{ c.sheet }}）已存在</p>
        <p class="mut" v-if="importResult.skipped || importResult.overwritten">
          跳过 {{ importResult.skipped }} 条 · 覆盖 {{ importResult.overwritten }} 条</p>
        <template v-if="importResult.errors?.length">
          <div class="sect" style="margin-top:12px;font-size:13.5px">逐行错误（改好后重新导入这些行）</div>
          <p class="mut" v-for="(e, i) in importResult.errors" :key="i" style="color:var(--bad)">
            页签「{{ e.sheet }}」第 {{ e.row }} 行「{{ importColLabel(e.col) }}」列：{{ e.message }}（这一行未导入）</p>
        </template>
      </div>
      <div style="margin-top:16px;display:flex;gap:8px;justify-content:flex-end">
        <button class="btn ghost" @click="showImport = false">关闭</button></div>
    </div>
  </div>
</div>
</template>
