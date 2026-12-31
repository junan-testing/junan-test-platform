<script setup lang="ts">
import { computed, defineComponent, h, onMounted, ref } from 'vue'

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
const editingApi = ref<AnyObj | null>(null)
const editingUi = ref<AnyObj | null>(null)
const showImport = ref(false)
const importResult = ref<AnyObj | null>(null)
const message = ref('')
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
const fieldGuide = ref<AnyObj>({ api_fields: [], ui_fields: [], examples: [], notes: [] })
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
const scheduleForm = ref<AnyObj>({ suite_id: null, cron_expr: '0 9 * * 1-5', enabled: true })
const variableEdit = ref<AnyObj | null>(null)
const mockEdit = ref<AnyObj | null>(null)
const importConflict = ref('error')
const redisCfg = ref<AnyObj | null>(null)
const redisMsg = ref('')
const redisKeys = ref<AnyObj[]>([])
const redisPattern = ref('*')
const ciToken = ref<AnyObj | null>(null)
const ciGenerated = ref('')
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
const BY_OPTIONS = ['xpath', 'css selector', 'id', 'name', 'class name', 'tag name', 'link text', 'partial link text']

async function api(path: string, opts?: RequestInit) {
  const headers = { ...(opts?.headers || {}),
    ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}) }
  const r = await fetch(path, { ...opts, headers })
  if (r.status === 401) { logout(false); throw new Error('登录已失效，请重新登录') }
  if (!r.ok) {
    const text = await r.text()
    try { throw new Error(JSON.parse(text).detail || text) } catch (e) {
      if (e instanceof SyntaxError) throw new Error(text); throw e }
  }
  return r.json()
}
async function download(path: string, filename: string) {
  const r = await fetch(path, { headers: token.value ? { Authorization: `Bearer ${token.value}` } : {} })
  if (!r.ok) { message.value = '下载失败：' + (await r.text()); return }
  const url = URL.createObjectURL(await r.blob())
  const a = document.createElement('a'); a.href = url; a.download = filename; a.click()
  URL.revokeObjectURL(url)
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
  const kw = await api('/api/tools/keywords')
  keywordGroups.value = kw.groups; keywordTotal.value = kw.total
  projects.value = await api('/api/projects')
  if (!projects.value.find(p => p.id === currentProjectId.value)) {
    currentProjectId.value = projects.value[0]?.id ?? null
  }
  if (currentProjectId.value) localStorage.setItem('tp_project', String(currentProjectId.value))
  const pid = currentProjectId.value ? `?project_id=${currentProjectId.value}` : ''
  ;[dash.value, apiCases.value, uiCases.value, envs.value, runs.value, notify.value,
    fieldGuide.value, suites.value, schedules.value, variables.value,
    latestExtracted.value, mockRules.value, opLogs.value, redisCfg.value,
    ciToken.value] = await Promise.all([
    api(`/api/dashboard${pid}`), api(`/api/cases/api${pid}`), api(`/api/cases/ui${pid}`),
    api(`/api/environments${pid}`), api(`/api/runs${pid}`),
    api('/api/tools/notify-config'), api('/api/tools/field-guide'),
    api(`/api/suites${pid}`), api(`/api/schedules${pid}`), api(`/api/variables${pid}`),
    api(`/api/variables/latest-extracted${pid}`), api(`/api/mock-rules${pid}`),
    api(`/api/operation-logs${pid}`), api('/api/tools/redis-config'),
    api('/api/tools/ci-token')])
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
    await api(`/api/cases/${kind}/${id}/copy`, { method: 'POST' })
    message.value = '用例已复制'; await loadAll()
  })
}
async function deleteCase(kind: string, c: AnyObj) {
  if (!confirm(`删除用例「${c.fields.title || c.case_uid}」？`)) return
  await guard(async () => {
    await api(`/api/cases/${kind}/${c.id}`, { method: 'DELETE' })
    message.value = '用例已删除'; await loadAll()
  })
}
async function batchCases(kind: string, action: string) {
  const ids = kind === 'api' ? selectedApi.value : selectedUi.value
  if (!ids.length) return
  if (action === 'delete' && !confirm(`批量删除选中的 ${ids.length} 条用例？`)) return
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
    message.value = '套件已保存'; suiteEdit.value = null; await loadAll()
  })
}
async function deleteSuite(suite: AnyObj) {
  if (!confirm(`删除套件「${suite.name}」（其定时任务一并删除）？`)) return
  await guard(async () => {
    await api(`/api/suites/${suite.id}`, { method: 'DELETE' })
    message.value = '套件已删除'; await loadAll()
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
async function saveSchedule() {
  await guard(async () => {
    await api('/api/schedules', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(scheduleForm.value) })
    message.value = '定时任务已创建'; await loadAll()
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
  if (!confirm(`删除定时任务 ${sch.cron_expr}？`)) return
  await guard(async () => {
    await api(`/api/schedules/${sch.id}`, { method: 'DELETE' }); await loadAll()
  })
}
// 变量
function newVariable() {
  variableEdit.value = { id: null, name: '', value: '', description: '', is_secret: false }
}
async function saveVariable() {
  await guard(async () => {
    const v = variableEdit.value!
    await api(v.id ? `/api/variables/${v.id}` : '/api/variables',
      { method: v.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pidBody(v)) })
    message.value = '变量已保存'; variableEdit.value = null; await loadAll()
  })
}
async function deleteVariable(v: AnyObj) {
  if (!confirm(`删除变量 ${v.name}？`)) return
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
    message.value = 'Mock 规则已保存'; mockEdit.value = null; await loadAll()
  })
}
async function deleteMockRule(r: AnyObj) {
  if (!confirm(`删除 Mock 规则 ${r.method} ${r.path}？`)) return
  await guard(async () => {
    await api(`/api/mock-rules/${r.id}`, { method: 'DELETE' }); await loadAll()
  })
}
// 日志
async function loadLogs() {
  const pid = currentProjectId.value ? `project_id=${currentProjectId.value}&` : ''
  opLogs.value = await api(`/api/operation-logs?${pid}entity_type=${logFilter.value}`)
}
// Redis / CI / 备份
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
async function generateCiToken() {
  if (!confirm('重新生成会使旧 CI token 立即失效，确定？')) return
  await guard(async () => {
    const r = await api('/api/tools/ci-token/generate', { method: 'POST' })
    ciGenerated.value = r.token; ciToken.value = await api('/api/tools/ci-token')
  })
}
async function revokeCiToken() {
  if (!confirm('撤销 CI token 后 CI 将无法触发执行，确定？')) return
  await guard(async () => {
    await api('/api/tools/ci-token', { method: 'DELETE' })
    ciGenerated.value = ''; ciToken.value = await api('/api/tools/ci-token')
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
    message.value = '备份恢复完成'; await loadAll()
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
  if (!confirm(`删除用户 ${u.username}？`)) return
  await guard(async () => {
    await api(`/api/users/${u.id}`, { method: 'DELETE' }); await loadAll()
  })
}
async function addMember() {
  await guard(async () => {
    await api(`/api/projects/${currentProjectId.value}/members`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(memberForm.value) })
    message.value = '成员已更新'; await loadAll()
  })
}
async function removeMember(m: AnyObj) {
  if (!confirm(`把 ${m.username} 移出当前项目？`)) return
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
  if (!confirm(`删除项目「${currentProject.value.name}」？项目下有数据时会被拒绝。`)) return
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
const filteredUi = computed(() => uiCases.value.filter(c => !sheetFilter.value || c.sheet === sheetFilter.value))
const latest = computed(() => dash.value.latest_run)
const passRate = computed(() => latest.value && latest.value.total
  ? Math.round(latest.value.passed / latest.value.total * 1000) / 10 + '%' : '—')

function editApi(c: AnyObj) { editingApi.value = JSON.parse(JSON.stringify(c)); debugResult.value = null }
function newApi() { debugResult.value = null
  editingApi.value = { id: null, fields: { id: '', feature: '', story: '', order: 1, title: '', method: 'get',
    path: '', headers: '', params: '', data: '', json: '', files: '', check: '', expected: '',
    sql_check: '', sql_expected: '', jsonExData: '', sqlExData: '', reExData: '', reruns: 0, is_mock: false, is_true: true } }
}
async function debugApi() {
  debugBusy.value = true; debugResult.value = null
  try {
    debugResult.value = await api('/api/cases/api/debug', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody({ fields: editingApi.value!.fields, env_name: envName.value })) })
  } catch (err) { debugResult.value = { status: 'failed', failures: [String(err)], log: [] } }
  debugBusy.value = false
}
async function saveApi() {
  const c = editingApi.value!
  const body = JSON.stringify(pidBody({ fields: c.fields }))
  const opts = { method: c.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body }
  await api(c.id ? `/api/cases/api/${c.id}` : '/api/cases/api', opts)
  message.value = '接口用例已保存'; editingApi.value = null; await loadAll()
}
function editUi(c: AnyObj) { editingUi.value = JSON.parse(JSON.stringify(c)) }
function newUi() {
  editingUi.value = { id: null, sheet: 'Sheet1', fields: { id: '', feature: '', story: '', title: '', is_true: true },
    steps: [{ fields: { step_num: 1, step_name: '', keyword: 'open', by: '', value: '', data: '', index: null } }] }
}
async function saveUi() {
  const c = editingUi.value!
  const fields = { ...c.fields, sheet: c.sheet, steps: c.steps }
  const opts = { method: c.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' },
                 body: JSON.stringify({ fields }) }
  await api(c.id ? `/api/cases/ui/${c.id}` : '/api/cases/ui', opts)
  message.value = 'UI 用例已保存'; editingUi.value = null; await loadAll()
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
async function openRun(r: AnyObj) { currentRun.value = await api(`/api/runs/${r.id}`); page.value = 'run' }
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
const ENV_TILES = ['blue', 'teal', 'purple', 'orange', 'pink', 'green']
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
}
function newEnv() {
  envEdit.value = { id: null, name: '', base_url: '', mock_url: '', db_host: '',
    db_port: 3306, db_name: '', db_user: '', db_password: '' }
}
function editEnv(e: AnyObj) {
  envEdit.value = { ...e, db_password: e.db_password ? '******' : '' }
}
async function saveEnvEdit() {
  const e = envEdit.value!
  await guard(async () => {
    if (e.id) await api(`/api/environments/${e.id}`, { method: 'PUT',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(e) })
    else await api('/api/environments', { method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pidBody(e)) })
    message.value = `环境 ${e.name} 已保存`; envEdit.value = null; await loadAll()
  })
}
async function deleteEnv(e: AnyObj) {
  if (!confirm(`删除环境 ${e.name}？删除后不可恢复。`)) return
  await guard(async () => {
    await api(`/api/environments/${e.id}`, { method: 'DELETE' })
    message.value = `环境 ${e.name} 已删除`; await loadAll()
  })
}
const nav = [
  { key: 'dash', label: '工作台', icon: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z' },
  { key: 'api', label: '接口用例', icon: 'M8 6l-5 6 5 6M16 6l5 6-5 6' },
  { key: 'ui', label: 'UI 用例', icon: 'M3 5h18v13H3zM3 9h18M8 21h8' },
  { key: 'run', label: '执行记录', icon: 'M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM10 8l6 4-6 4z' },
  { key: 'env', label: '环境', icon: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 2v3M12 19v3M2 12h3M19 12h3' },
  { key: 'db', label: '数据库', icon: 'M12 3c5 0 8 1.3 8 3s-3 3-8 3-8-1.3-8-3 3-3 8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3' },
  { key: 'guide', label: '填写说明', icon: 'M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19a2 2 0 0 1 2-2h13M9 7h6' },
  { key: 'suites', label: '套件/定时', icon: 'M4 6h16M4 12h16M4 18h10M18 15l3 3-3 3' },
  { key: 'vars', label: '变量', icon: 'M8 3c-3 3-3 6 0 9-3 3-3 6 0 9M16 3c3 3 3 6 0 9 3 3 3 6 0 9' },
  { key: 'mock', label: 'Mock', icon: 'M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7z' },
  { key: 'logs', label: '操作日志', icon: 'M5 4h14v16H5zM9 8h6M9 12h6M9 16h4' },
  { key: 'users', label: '用户与成员', icon: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM3 21c0-3.5 2.7-5 6-5s6 1.5 6 5M16 4a4 4 0 0 1 0 7M21 21c0-3-1.8-4.6-4-5' },
  { key: 'tools', label: '工具', icon: 'M14 7a4 4 0 0 1 5.6-3.6L16 7l1 1 3.6-3.6A4 4 0 0 1 17 10l-8.5 8.5a2.1 2.1 0 0 1-3-3z' },
]
</script>

<template>
<div v-if="!token" class="loginwrap" :class="{ dark }">
  <div class="card logincard">
    <div class="logo" style="padding:0 0 6px"><i>✓</i><b>TestPlatform</b></div>
    <h1 style="font-size:20px;margin:8px 0">{{ hasUsers ? '登录' : '创建管理员账号' }}</h1>
    <p class="mut" v-if="!hasUsers">系统还没有用户，创建的第一个账号为管理员（全部权限+用户管理）。</p>
    <div class="form" style="grid-template-columns:1fr;margin-top:14px">
      <div class="field"><label>用户名</label><input v-model="loginForm.username" @keyup.enter="doLogin"></div>
      <div class="field"><label>密码</label><input type="password" v-model="loginForm.password" @keyup.enter="doLogin"></div>
    </div>
    <p class="mut" v-if="loginError" style="color:var(--bad);margin-top:10px">{{ loginError }}</p>
    <button class="btn" style="width:100%;margin-top:16px" :disabled="loginBusy" @click="doLogin">
      {{ loginBusy ? '提交中…' : hasUsers ? '登录' : '创建并登录' }}</button>
  </div>
</div>
<div v-else class="app" :class="{ dark }">
  <nav class="nav">
    <div class="logo"><i>✓</i><b>TestPlatform</b></div>
    <select class="envsel" style="width:100%;margin-bottom:8px" :value="currentProjectId"
      @change="switchProject(Number(($event.target as HTMLSelectElement).value))">
      <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}</option>
    </select>
    <div class="mut" style="padding:0 8px 8px">项目角色：{{ ({admin:'管理员',editor:'编辑者',readonly:'只读'} as AnyObj)[myRole] || '—' }}</div>
    <button v-for="n in nav" :key="n.key" :class="{ on: page === n.key }" @click="page = n.key">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path :d="n.icon" /></svg>
      <span>{{ n.label }}</span>
    </button>
    <button @click="dark = !dark"><span>{{ dark ? '浅色模式' : '深色模式' }}</span></button>
    <div class="foot">{{ currentUser?.username }} · {{ ({admin:'管理员',editor:'编辑者',readonly:'只读'} as AnyObj)[currentUser?.role] || '' }}<br>
      <button class="chip" @click="logout()">退出登录</button><br>
      Django + Vue3<br>Excel 无损导入导出</div>
  </nav>

  <div class="main">
    <p v-if="message" class="mut" style="margin-bottom:10px">{{ message }}</p>
    <p v-if="myRole === 'readonly'" class="mut" style="margin-bottom:10px;color:var(--warn)">
      当前项目为只读角色：可查看与导出，不能新建/修改/执行。</p>

    <section v-if="page === 'dash'">
      <div class="top"><h1>工作台</h1><span class="sp"></span>
        <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
        <button class="btn ghost" @click="showImport = true">导入 Excel</button>
        <button class="btn" @click="runApi()">▶ 接口全部执行</button>
        <div class="sub">接口 {{ dash.api_cases ?? 0 }} 条 · UI {{ dash.ui_cases ?? 0 }} 条（{{ dash.ui_steps ?? 0 }} 步）</div>
      </div>
      <div class="grid">
        <div class="card stat"><div class="n">{{ (dash.api_cases ?? 0) + (dash.ui_cases ?? 0) }}</div><div class="t">用例总数</div></div>
        <div class="card stat"><div class="n" style="color:var(--ok)">{{ passRate }}</div><div class="t">最近一次通过率</div>
          <div class="mut" v-if="latest">{{ latest.passed }} 通过 · {{ latest.failed }} 失败 · {{ latest.skipped }} 跳过</div>
          <div class="mut" v-else>还没有执行记录</div></div>
        <div class="card stat"><div class="n">{{ runs.length }}</div><div class="t">执行记录</div></div>
        <div class="card stat"><div class="n">{{ envs.length }}</div><div class="t">环境</div></div>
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
        <p class="mut" v-if="!runs.length">暂无执行记录，导入用例后点「接口全部执行」。</p>
        <table v-else><tr v-for="r in runs.slice(0, 7)" :key="r.id" class="clickable" @click="openRun(r)">
          <td>{{ r.kind === 'ui' ? 'UI' : '接口' }}执行 #{{ r.id }}<span class="mut"> · {{ r.env_name }}</span></td>
          <td><span class="tag" :class="r.failed ? 'bad' : 'ok'">{{ r.passed }}/{{ r.total }}</span></td>
          <td class="mono">{{ r.pass_rate === null || r.pass_rate === undefined ? '—' : r.pass_rate + '%' }}</td>
          <td class="mut">{{ r.status === 'finished' ? '已完成' : '执行中' }}</td></tr></table>
      </div>
    </section>

    <section v-if="page === 'api'">
      <div class="top"><h1>接口用例</h1><span class="sp"></span>
        <button class="btn ghost" @click="showImport = true">导入 Excel</button>
        <button class="btn ghost" @click="download(`/api/export/api?project_id=${currentProjectId}`, 'api_cases.xlsx')">导出 Excel</button>
        <button class="btn ghost" @click="download('/api/template/api', 'api_template.xlsx')">下载模板</button>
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
      <div class="toolbar"><input class="search" v-model="query" placeholder="搜索标题 / 路径 / 模块">
        <button class="chip" :class="{ on: !featureFilter }" @click="featureFilter = ''">全部</button>
        <button v-for="f in features" :key="f" class="chip" :class="{ on: featureFilter === f }" @click="featureFilter = f">{{ f }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th></th><th>ID</th><th>标题</th><th>模块</th><th>场景</th><th>请求</th><th>断言</th><th>启用</th><th></th></tr>
        <tr v-for="c in filteredApi" :key="c.id" class="clickable" @click="editApi(c)">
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
            <button class="chip" :disabled="!canWrite" @click.stop="deleteCase('api', c)">删除</button></td></tr>
      </table></div>
      <div class="card" v-if="editingApi">
        <div class="sect">{{ editingApi.id ? '编辑用例' : '新建用例' }} · {{ editingApi.fields.title || '未命名' }}</div>
        <div class="sect">基本信息</div>
        <div class="form">
          <div class="field"><label>编号 id</label><input v-model="editingApi.fields.id"></div>
          <div class="field"><label>标题 title</label><input v-model="editingApi.fields.title"></div>
          <div class="field"><label>模块 feature</label><input v-model="editingApi.fields.feature"></div>
          <div class="field"><label>场景 story</label><input v-model="editingApi.fields.story"></div>
          <div class="field"><label>执行顺序 order</label><input type="number" v-model.number="editingApi.fields.order"></div>
          <div class="field"><label>请求方式 method</label>
            <select v-model="editingApi.fields.method"><option>get</option><option>post</option><option>put</option><option>delete</option><option>patch</option></select></div>
          <div class="field full"><label>路径 path <FieldHelp :entry="guideEntry('api','path')" /></label><input class="mono" v-model="editingApi.fields.path"></div>
        </div>
        <div class="sect" style="margin-top:18px">请求</div>
        <div class="form">
          <div class="field full"><label>请求头 headers <FieldHelp :entry="guideEntry('api','headers')" /></label><textarea class="mono" rows="2" v-model="editingApi.fields.headers"></textarea></div>
          <div class="field full"><label>URL 参数 params <FieldHelp :entry="guideEntry('api','params')" /></label><textarea class="mono" rows="2" v-model="editingApi.fields.params"></textarea></div>
          <div class="field full"><label>表单参数 data（原样保存） <FieldHelp :entry="guideEntry('api','data')" /></label><textarea class="mono" rows="2" v-model="editingApi.fields.data"></textarea></div>
          <div class="field full"><label>JSON 参数 json <FieldHelp :entry="guideEntry('api','json')" /></label><textarea class="mono" rows="2" v-model="editingApi.fields.json"></textarea></div>
          <div class="field full"><label>文件参数 files（{"字段名":"服务器本地文件路径"}，multipart 上传；路径不存在执行时报错） <FieldHelp :entry="guideEntry('api','files')" /></label><textarea class="mono" rows="2" v-model="editingApi.fields.files"></textarea></div>
        </div>
        <div class="sect" style="margin-top:18px">断言</div>
        <div class="form">
          <div class="field full"><label>校验 check（多重断言填 <FieldHelp :entry="guideEntry('api','check')" /> {"status_code":200,"code":200,"str":(...),"type":(...)}，单字段填字段名）</label>
            <textarea class="mono" rows="3" v-model="editingApi.fields.check"></textarea></div>
          <div class="field full"><label>预期 expected（单字段校验的预期值） <FieldHelp :entry="guideEntry('api','expected')" /></label>
            <textarea class="mono" rows="2" v-model="editingApi.fields.expected"></textarea></div>
          <div class="field full"><label>数据库校验 sql_check（单条 SQL，或元组多条如 ("SQL1","SQL2")；须与 sql_expected 同时填写，执行时连环境数据库校验） <FieldHelp :entry="guideEntry('api','sql_check')" /></label>
            <textarea class="mono" rows="2" v-model="editingApi.fields.sql_check"></textarea></div>
          <div class="field full"><label>数据库预期 sql_expected（预期值包含在查询结果中即通过；多条时填元组与 sql_check 一一对应） <FieldHelp :entry="guideEntry('api','sql_expected')" /></label>
            <textarea class="mono" rows="2" v-model="editingApi.fields.sql_expected"></textarea></div>
        </div>
        <div class="sect" style="margin-top:18px">提取</div>
        <div class="form">
          <div class="field"><label>JSON 提取 jsonExData <FieldHelp :entry="guideEntry('api','jsonExData')" /></label><input class="mono" v-model="editingApi.fields.jsonExData"></div>
          <div class="field"><label>SQL 提取 sqlExData（{"变量名":"SQL"}，执行时查库提取整行） <FieldHelp :entry="guideEntry('api','sqlExData')" /></label><input class="mono" v-model="editingApi.fields.sqlExData"></div>
          <div class="field"><label>正则提取 reExData <FieldHelp :entry="guideEntry('api','reExData')" /></label><input class="mono" v-model="editingApi.fields.reExData"></div>
        </div>
        <div class="sect" style="margin-top:18px">执行</div>
        <div class="form">
          <div class="field"><label>重试 reruns（失败后重试次数，0 不重试） <FieldHelp :entry="guideEntry('api','reruns')" /></label><input type="number" v-model.number="editingApi.fields.reruns"></div>
          <div class="field"><label>Mock is_mock <FieldHelp :entry="guideEntry('api','is_mock')" /></label>
            <select v-model="editingApi.fields.is_mock"><option :value="true">是（走 mock_url）</option><option :value="false">否</option></select></div>
          <div class="field"><label>启用 is_true <FieldHelp :entry="guideEntry('api','is_true')" /></label>
            <select v-model="editingApi.fields.is_true"><option :value="true">启用</option><option :value="false">停用</option></select></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <button class="btn" @click="saveApi">保存</button>
          <button class="btn ghost" @click="editingApi = null">取消</button>
          <span class="sp" style="flex:1"></span>
          <select class="envsel" v-model="envName"><option v-for="e in envs" :key="e.id" :value="e.name">{{ e.name }} 环境</option></select>
          <button class="btn ghost" :disabled="debugBusy" @click="debugApi">{{ debugBusy ? '试运行中…' : '▶ 试运行' }}</button></div>
        <p class="mut" style="margin-top:6px">试运行直接执行当前表单内容（不保存、不建执行记录，只执行一次）；未保存的修改也会生效。</p>
        <p class="mut" style="margin-top:6px">变量引用（双花括号变量名）说明 <FieldHelp :entry="guideEntry('api','variables')" />
          · 函数调用 / OCR 验证码 get_res_sn_text() 说明 <FieldHelp :entry="guideEntry('api','function_call')" />
          · 全部字段见「填写说明」页</p>
        <div v-if="debugResult" style="margin-top:12px">
          <div class="sect">试运行结果
            <span class="tag" :class="debugResult.status === 'passed' ? 'ok' : 'bad'">{{ debugResult.status }}</span>
            <span class="mut" v-if="debugResult.status_code">HTTP {{ debugResult.status_code }} · {{ debugResult.duration_ms }} ms</span></div>
          <p class="mut" v-for="(f, i) in debugResult.failures" :key="i" style="color:var(--bad, #c0392b)">断言失败：{{ f }}</p>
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
        <button class="btn ghost" @click="showImport = true">导入 Excel</button>
        <button class="btn ghost" @click="download(`/api/export/ui?project_id=${currentProjectId}`, 'ui_cases.xlsx')">导出 Excel</button>
        <button class="btn ghost" @click="download('/api/template/ui', 'ui_template.xlsx')">下载模板</button>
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
      <div class="toolbar">
        <button class="chip" :class="{ on: !sheetFilter }" @click="sheetFilter = ''">全部</button>
        <button v-for="s in sheets" :key="s" class="chip" :class="{ on: sheetFilter === s }" @click="sheetFilter = s">{{ s }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th></th><th>ID</th><th>标题</th><th>模块</th><th>场景</th><th>步骤</th><th>启用</th><th></th></tr>
        <tr v-for="c in filteredUi" :key="c.id" class="clickable" @click="editUi(c)">
          <td><input type="checkbox" :checked="selectedUi.includes(c.id)" @click.stop
            @change="toggleSelect('ui', c.id, ($event.target as HTMLInputElement).checked)"></td>
          <td class="mono">{{ c.fields.id }}</td><td>{{ c.fields.title }}</td>
          <td class="mut">{{ c.fields.feature }}</td><td class="mut">{{ c.fields.story }}</td>
          <td class="mut">{{ c.steps.length }} 步</td>
          <td><span class="tag" :class="c.fields.is_true ? 'ok' : 'warn'">{{ c.fields.is_true ? '启用' : '停用' }}</span></td>
          <td style="white-space:nowrap"><button class="chip" @click.stop="runUi([c.id])">执行</button>
            <button class="chip" :disabled="!canWrite" @click.stop="copyCase('ui', c.id)">复制</button>
            <button class="chip" :disabled="!canWrite" @click.stop="deleteCase('ui', c)">删除</button></td></tr>
      </table></div>
      <div class="card" v-if="editingUi">
        <div class="sect">{{ editingUi.id ? '编辑用例' : '新建用例' }} · {{ editingUi.fields.title || '未命名' }}</div>
        <div class="form">
          <div class="field"><label>标题 title</label><input v-model="editingUi.fields.title"></div>
          <div class="field"><label>编号 id</label><input v-model="editingUi.fields.id"></div>
          <div class="field"><label>模块 feature</label><input v-model="editingUi.fields.feature"></div>
          <div class="field"><label>场景 story</label><input v-model="editingUi.fields.story"></div>
          <div class="field"><label>Sheet</label><input v-model="editingUi.sheet"></div>
          <div class="field"><label>启用 is_true <FieldHelp :entry="guideEntry('ui','is_true')" /></label>
            <select v-model="editingUi.fields.is_true"><option :value="true">启用</option><option :value="false">停用</option></select></div>
        </div>
        <div class="sect" style="margin-top:18px">步骤
          <span class="mut" style="font-weight:400">index 组元素索引说明 <FieldHelp :entry="guideEntry('ui','index')" />
          · login 业务关键字 <FieldHelp :entry="guideEntry('ui','login')" />
          · get_attribute <FieldHelp :entry="guideEntry('ui','get_attribute')" /></span></div>
        <div style="overflow-x:auto"><table>
          <tr><th>步</th><th>步骤名称 step_name</th><th>关键字 keyword <FieldHelp :entry="guideEntry('ui','keyword')" /></th><th>定位 by <FieldHelp :entry="guideEntry('ui','by')" /></th><th>元素 value <FieldHelp :entry="guideEntry('ui','value')" /></th><th>数据 data <FieldHelp :entry="guideEntry('ui','data')" /></th><th>索引 index</th></tr>
          <tr v-for="(s, i) in editingUi.steps" :key="i">
            <td><input class="mono" style="width:56px" v-model="s.fields.step_num"></td>
            <td><input v-model="s.fields.step_name"></td>
            <td><select v-model="s.fields.keyword"><option v-for="k in keywordNames" :key="k">{{ k }}</option></select></td>
            <td><select v-model="s.fields.by"><option value="">—</option><option v-for="b in BY_OPTIONS" :key="b">{{ b }}</option></select></td>
            <td><input class="mono" v-model="s.fields.value"></td>
            <td><input class="mono" v-model="s.fields.data"></td>
            <td><input class="mono" style="width:64px" v-model="s.fields.index" placeholder="留空"></td></tr>
        </table></div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveUi">保存</button>
          <button class="btn ghost" @click="editingUi = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'run'">
      <div class="top"><h1>执行记录</h1><span class="sp"></span>
        <button class="btn" @click="runApi()">▶ 接口全部执行</button>
        <div class="sub">接口与 UI 执行记录都在这里（类型列区分）；日志通过轮询刷新。点开一条看完整报告：通过率、耗时、失败原因、步骤与截图，可导出 HTML 报告。</div></div>
      <div class="card" style="padding:4px 6px"><table>
        <tr><th>#</th><th>类型</th><th>环境</th><th>结果</th><th>通过率</th><th>状态</th><th>时间</th></tr>
        <tr v-for="r in runs" :key="r.id" class="clickable" @click="openRun(r)">
          <td>{{ r.id }}</td>
          <td><span class="tag" :class="r.kind === 'ui' ? 'warn' : 'ok'">{{ r.kind === 'ui' ? 'UI' : '接口' }}</span></td>
          <td>{{ r.env_name }}</td>
          <td><span class="tag" :class="r.failed ? 'bad' : 'ok'">{{ r.passed }} 通过 / {{ r.failed }} 失败 / {{ r.skipped }} 跳过</span></td>
          <td class="mut">{{ r.status === 'finished' ? '已完成' : '执行中' }}</td>
          <td class="mut">{{ r.created_at?.slice(0, 19).replace('T', ' ') }}</td></tr>
      </table><p class="mut" v-if="!runs.length" style="padding:12px">暂无执行记录。</p></div>
      <div class="card" v-if="currentRun">
        <h3>{{ currentRun.kind === 'ui' ? 'UI' : '接口' }}执行 #{{ currentRun.id }} 报告
          <span class="mut">· {{ currentRun.env_name }} 环境</span>
          <button class="btn ghost" style="float:right" @click="download(`/api/runs/${currentRun.id}/report.html`, `run_${currentRun.id}_report.html`)">导出 HTML 报告</button></h3>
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
      <div class="top"><h1>环境</h1><div class="sub">环境与数据库配置增删改；密钥脱敏显示（****** 表示不修改），不写入用例与 Excel。</div></div>
      <div class="card c2card">
        <div class="c2group">环境与数据库<span class="c2line"></span></div>
        <div class="c2item" v-for="(e, i) in envs" :key="e.id">
          <div class="c2tile" :class="ENV_TILES[i % ENV_TILES.length]">
            <svg viewBox="0 0 24 24"><path :d="i % 2 ? ICONS.server : ICONS.db" /></svg></div>
          <div class="c2grow"><span class="c2name">{{ e.name }} 环境</span>
            <span class="tag ok" v-if="e.name === envName">当前</span>
            <div class="c2meta">{{ e.base_url || '未配置 base_url' }} · {{ e.db_host || '未配置数据库' }}<template v-if="e.db_host">:{{ e.db_port }}/{{ e.db_name }}</template>
              <template v-if="dbTestResult[e.id]"> · {{ dbTestResult[e.id].message }}</template></div></div>
          <button class="c2icon test" title="测试连接" @click="testDb(e)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.bolt" /></svg></button>
          <button class="c2icon edit" title="编辑" :disabled="!canWrite" @click="editEnv(e)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon del" title="删除" :disabled="!canWrite" @click="deleteEnv(e)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.trash" /></svg></button>
        </div>
        <p class="mut" v-if="!envs.length" style="padding:12px 4px">暂无环境，点下方新增。</p>
        <button class="c2add" :disabled="!canWrite" @click="newEnv">
          <span class="c2tile blue"><svg viewBox="0 0 24 24"><path :d="ICONS.plus" /></svg></span>新增环境</button>
        <div class="c2form" v-if="envEdit">
          <div class="sect">{{ envEdit.id ? '编辑环境 · ' + envEdit.name : '新增环境' }}</div>
          <div class="form">
            <div class="field"><label>环境名称</label><input v-model="envEdit.name" placeholder="test"></div>
            <div class="field"><label>接口地址 base_url</label><input class="mono" v-model="envEdit.base_url"></div>
            <div class="field"><label>数据库主机</label><input class="mono" v-model="envEdit.db_host"></div>
            <div class="field"><label>端口</label><input type="number" v-model.number="envEdit.db_port"></div>
            <div class="field"><label>库名</label><input v-model="envEdit.db_name"></div>
            <div class="field"><label>用户名</label><input v-model="envEdit.db_user"></div>
            <div class="field"><label>密码（****** 表示不修改）</label>
              <input type="password" v-model="envEdit.db_password"></div>
            <div class="field"><label>Mock 地址（填 builtin 指向内建 Mock）</label>
              <input class="mono" v-model="envEdit.mock_url" placeholder="builtin 或 https://mock.example.com"></div>
          </div>
          <div style="margin-top:14px;display:flex;gap:8px">
            <button class="btn" @click="saveEnvEdit">保存</button>
            <button class="btn ghost" @click="envEdit = null">取消</button></div>
          <p class="mut" style="margin-top:8px">删除二次确认；被套件/定时引用的环境删除时后端会拦截并提示影响。</p>
        </div>
      </div>
    </section>

    <section v-if="page === 'db'">
      <div class="top"><h1>数据库</h1>
        <div class="sub">各环境 MySQL 配置增删改，密码脱敏；闪电图标测试连接（后端实际连接，超时 5 秒），失败如实报错。SQL 断言/提取执行时使用此配置。</div></div>
      <div class="card c2card">
        <div class="c2group">环境与数据库<span class="c2line"></span></div>
        <div class="c2item" v-for="(e, i) in envs" :key="e.id">
          <div class="c2tile" :class="ENV_TILES[i % ENV_TILES.length]">
            <svg viewBox="0 0 24 24"><path :d="i % 2 ? ICONS.server : ICONS.db" /></svg></div>
          <div class="c2grow"><span class="c2name">{{ e.name }} 环境</span>
            <span class="tag ok" v-if="e.name === envName">当前</span>
            <div class="c2meta">{{ e.base_url || '未配置 base_url' }} · {{ e.db_host || '未配置数据库' }}<template v-if="e.db_host">:{{ e.db_port }}/{{ e.db_name }}</template>
              <template v-if="dbTestResult[e.id]"> · {{ dbTestResult[e.id].message }}</template></div></div>
          <button class="c2icon test" title="测试连接" @click="testDb(e)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.bolt" /></svg></button>
          <button class="c2icon edit" title="编辑" :disabled="!canWrite" @click="editEnv(e)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon del" title="删除" :disabled="!canWrite" @click="deleteEnv(e)">
            <svg viewBox="0 0 24 24"><path :d="ICONS.trash" /></svg></button>
        </div>
        <p class="mut" v-if="!envs.length" style="padding:12px 4px">暂无环境，点下方新增。</p>
        <button class="c2add" :disabled="!canWrite" @click="newEnv">
          <span class="c2tile blue"><svg viewBox="0 0 24 24"><path :d="ICONS.plus" /></svg></span>新增环境</button>
        <div class="c2form" v-if="envEdit">
          <div class="sect">{{ envEdit.id ? '编辑环境 · ' + envEdit.name : '新增环境' }}</div>
          <div class="form">
            <div class="field"><label>环境名称</label><input v-model="envEdit.name" placeholder="test"></div>
            <div class="field"><label>接口地址 base_url</label><input class="mono" v-model="envEdit.base_url"></div>
            <div class="field"><label>数据库主机</label><input class="mono" v-model="envEdit.db_host"></div>
            <div class="field"><label>端口</label><input type="number" v-model.number="envEdit.db_port"></div>
            <div class="field"><label>库名</label><input v-model="envEdit.db_name"></div>
            <div class="field"><label>用户名</label><input v-model="envEdit.db_user"></div>
            <div class="field"><label>密码（****** 表示不修改）</label>
              <input type="password" v-model="envEdit.db_password"></div>
            <div class="field"><label>Mock 地址（填 builtin 指向内建 Mock）</label>
              <input class="mono" v-model="envEdit.mock_url" placeholder="builtin 或 https://mock.example.com"></div>
          </div>
          <div style="margin-top:14px;display:flex;gap:8px">
            <button class="btn" @click="saveEnvEdit">保存</button>
            <button class="btn ghost" @click="envEdit = null">取消</button></div>
          <p class="mut" style="margin-top:8px">删除二次确认；被套件/定时引用的环境删除时后端会拦截并提示影响。</p>
        </div>
      </div>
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
            <td><b>{{ f.title }}</b><div class="mut">{{ f.group }}</div>
              <span v-if="f.status" class="tag warn">{{ f.status }}</span></td>
            <td class="mut" style="color:inherit">{{ f.description }}</td>
            <td><code class="mono" style="word-break:break-all">{{ f.example }}</code>
              <div style="margin-top:6px"><button class="chip" @click="copyText(f.example)">复制示例</button></div></td></tr>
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
      <div class="top"><h1>执行套件与定时任务</h1><span class="sp"></span>
        <button class="btn" :disabled="!canWrite" @click="newSuite">＋ 新建套件</button>
        <div class="sub">套件按模块 feature / 场景 story / 勾选用例组合（取并集），一键执行；定时任务用 5 段 cron（分 时 日 月 周，服务器本地时区）自动触发套件。</div></div>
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
            <input type="number" min="1" max="16" v-model.number="suiteEdit.concurrency"></div>
        </div>
        <div class="sect" style="margin-top:16px">按模块 feature 选（命中全部纳入）</div>
        <div class="toolbar">
          <label class="chip" v-for="f in allFeatures" :key="f">
            <input type="checkbox" :checked="suiteEdit.features.includes(f)"
              @change="toggleList(suiteEdit.features, f, ($event.target as HTMLInputElement).checked)"> {{ f }}</label>
          <span class="mut" v-if="!allFeatures.length">暂无模块（先建用例）</span></div>
        <div class="sect">按场景 story 选</div>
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
          <button class="btn" @click="saveSuite">保存套件</button>
          <button class="btn ghost" @click="suiteEdit = null">取消</button></div>
      </div>
      <div class="card"><div class="sect">定时任务</div>
        <table v-if="schedules.length">
          <tr><th>套件</th><th>cron</th><th>状态</th><th>下次执行</th><th>上次执行</th><th></th></tr>
          <tr v-for="sch in schedules" :key="sch.id">
            <td>{{ sch.suite_name }}</td><td class="mono">{{ sch.cron_expr }}</td>
            <td><span class="tag" :class="sch.enabled ? 'ok' : 'warn'">{{ sch.enabled ? '启用' : '停用' }}</span></td>
            <td class="mut">{{ sch.next_run_at ? sch.next_run_at.slice(0,19).replace('T',' ') : '—' }}</td>
            <td class="mut">{{ sch.last_run_at ? sch.last_run_at.slice(0,19).replace('T',' ') : '从未' }}
              <span v-if="sch.last_run_id">· 执行 #{{ sch.last_run_id }}</span></td>
            <td style="white-space:nowrap">
              <button class="chip" :disabled="!canWrite" @click="toggleSchedule(sch)">{{ sch.enabled ? '停用' : '启用' }}</button>
              <button class="chip" :disabled="!canWrite" @click="deleteSchedule(sch)">删除</button></td></tr>
        </table>
        <p class="mut" v-else>暂无定时任务。</p>
        <div class="form" style="margin-top:14px">
          <div class="field"><label>套件</label>
            <select v-model.number="scheduleForm.suite_id">
              <option :value="null">请选择套件</option>
              <option v-for="suite in suites" :key="suite.id" :value="suite.id">{{ suite.name }}</option>
            </select></div>
          <div class="field"><label>cron（分 时 日 月 周，如 0 9 * * 1-5 工作日 9 点）</label>
            <input class="mono" v-model="scheduleForm.cron_expr"></div>
          <div class="field"><label>启用</label>
            <select v-model="scheduleForm.enabled"><option :value="true">启用</option>
              <option :value="false">停用</option></select></div>
        </div>
        <div style="margin-top:12px"><button class="btn" :disabled="!canWrite || !scheduleForm.suite_id"
          @click="saveSchedule">创建定时任务</button></div>
      </div>
    </section>

    <section v-if="page === 'vars'">
      <div class="top"><h1>全局变量</h1><span class="sp"></span>
        <button class="btn" :disabled="!canWrite" @click="newVariable">＋ 新建变量</button>
        <div class="sub">执行时注入变量池，用例里用双花括号变量名引用；secret 变量接口返回脱敏，注入时用真实值。</div></div>
      <div class="card" style="padding:4px 6px"><table>
        <tr><th>变量名</th><th>值</th><th>说明</th><th>类型</th><th></th></tr>
        <tr v-for="v in variables" :key="v.id">
          <td class="mono">{{ v.name }}</td><td class="mono mut">{{ v.value }}</td>
          <td class="mut">{{ v.description }}</td>
          <td><span class="tag" :class="v.is_secret ? 'warn' : 'ok'">{{ v.is_secret ? 'secret' : '普通' }}</span></td>
          <td style="white-space:nowrap">
            <button class="chip" :disabled="!canWrite" @click="variableEdit = { ...v }">编辑</button>
            <button class="chip" :disabled="!canWrite" @click="deleteVariable(v)">删除</button></td></tr>
      </table><p class="mut" v-if="!variables.length" style="padding:12px">暂无全局变量。</p></div>
      <div class="card" v-if="variableEdit">
        <div class="sect">{{ variableEdit.id ? '编辑变量' : '新建变量' }}</div>
        <div class="form">
          <div class="field"><label>变量名（字母/下划线开头）</label><input class="mono" v-model="variableEdit.name"></div>
          <div class="field"><label>值{{ variableEdit.is_secret ? '（****** 表示不修改）' : '' }}</label>
            <input class="mono" v-model="variableEdit.value"></div>
          <div class="field"><label>说明</label><input v-model="variableEdit.description"></div>
          <div class="field"><label>secret（脱敏显示）</label>
            <select v-model="variableEdit.is_secret"><option :value="false">否</option>
              <option :value="true">是</option></select></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveVariable">保存</button>
          <button class="btn ghost" @click="variableEdit = null">取消</button></div>
      </div>
      <div class="card"><div class="sect">最近一次执行提取变量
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
        <button class="btn" :disabled="!canWrite" @click="newMockRule">＋ 新建规则</button>
        <div class="sub">内置 Mock 服务：请求 /mock/路径 按规则返回（路径支持 {参数} 单段与 * 通配）。is_mock 用例把环境 mock_url 填 builtin 即指向本服务（按当前项目隔离）。</div></div>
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
            <input class="mono" v-model="mockEdit.path"></div>
          <div class="field"><label>状态码</label><input type="number" v-model.number="mockEdit.status_code"></div>
          <div class="field"><label>延迟 delay_ms（0~5000）</label>
            <input type="number" v-model.number="mockEdit.delay_ms"></div>
          <div class="field"><label>启用</label>
            <select v-model="mockEdit.enabled"><option :value="true">启用</option>
              <option :value="false">停用</option></select></div>
          <div class="field full"><label>响应头 headers（JSON）</label>
            <textarea class="mono" rows="2" v-model="mockEdit.headers_text"></textarea></div>
          <div class="field full"><label>响应体 body（JSON 或纯文本）</label>
            <textarea class="mono" rows="4" v-model="mockEdit.body"></textarea></div>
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
        <button class="chip" v-for="t in [['api_case','接口用例'],['ui_case','UI用例'],['environment','环境'],['suite','套件'],['schedule','定时'],['variable','变量'],['mock_rule','Mock'],['project','项目'],['project_member','成员']]"
          :key="t[0]" :class="{ on: logFilter === t[0] }"
          @click="logFilter = t[0]; loadLogs()">{{ t[1] }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>时间</th><th>对象</th><th>名称</th><th>操作</th><th>详情</th><th>操作人</th></tr>
        <tr v-for="log in opLogs" :key="log.id">
          <td class="mut">{{ log.created_at?.slice(0,19).replace('T',' ') }}</td>
          <td class="mut">{{ log.entity_type }}</td><td>{{ log.entity_name }}</td>
          <td><span class="tag">{{ log.action }}</span></td>
          <td class="mut">{{ log.detail }}</td><td class="mut">{{ log.actor || '—' }}</td></tr>
      </table><p class="mut" v-if="!opLogs.length" style="padding:12px">暂无操作记录。</p></div>
    </section>

    <section v-if="page === 'users'">
      <div class="top"><h1>用户与成员</h1>
        <div class="sub">全局角色：管理员（全部+用户管理）、编辑者（用例/环境/执行）、只读（查看+导出）。非全局管理员只能访问加入的项目，权限以项目内角色为准。</div></div>
      <div class="card"><div class="sect">当前项目：{{ currentProject?.name }}
        <span class="tag">{{ ({admin:'管理员',editor:'编辑者',readonly:'只读'} as AnyObj)[myRole] }}</span></div>
        <table v-if="members.length">
          <tr><th>成员</th><th>项目角色</th><th>全局角色</th><th></th></tr>
          <tr v-for="m in members" :key="m.id">
            <td>{{ m.username }}</td>
            <td>{{ ({admin:'管理员',editor:'编辑者',readonly:'只读'} as AnyObj)[m.role] }}</td>
            <td class="mut">{{ ({admin:'管理员',editor:'编辑者',readonly:'只读'} as AnyObj)[m.global_role] }}</td>
            <td><button class="chip" :disabled="myRole !== 'admin'" @click="removeMember(m)">移出项目</button></td></tr>
        </table>
        <p class="mut" v-else>暂无成员记录（全局管理员默认可访问全部项目）。</p>
        <div class="form" style="margin-top:14px" v-if="isGlobalAdmin">
          <div class="field"><label>添加/更新成员</label>
            <select v-model.number="memberForm.user_id"><option :value="null">请选择用户</option>
              <option v-for="u in users" :key="u.id" :value="u.id">{{ u.username }}</option></select></div>
          <div class="field"><label>项目角色</label>
            <select v-model="memberForm.role"><option value="admin">管理员</option>
              <option value="editor">编辑者</option><option value="readonly">只读</option></select></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px" v-if="isGlobalAdmin">
          <button class="btn" :disabled="!memberForm.user_id" @click="addMember">保存成员</button>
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
              <option value="readonly">只读</option></select></td>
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
              <option value="editor">编辑者</option><option value="readonly">只读</option></select></div>
          <div class="field"><label>邮箱（可选）</label><input v-model="userForm.email"></div>
        </div>
        <div style="margin-top:12px"><button class="btn" @click="createUser">创建用户</button>
          <span class="mut"> 创建后到上方把用户加入项目并分配项目角色。</span></div>
      </div>
      <p class="mut" v-else>用户管理仅管理员可见；你可查看当前项目成员与新建项目。</p>
    </section>

    <section v-if="page === 'tools'">
      <div class="top"><h1>工具</h1>
        <div class="sub">工具配置增删改；点编辑图标展开对应配置，未实现的能力如实标注。</div></div>
      <div class="card c2card">
        <div class="c2group">工具配置<span class="c2line"></span></div>
        <div class="c2item">
          <div class="c2tile orange"><svg viewBox="0 0 24 24"><path :d="ICONS.bell" /></svg></div>
          <div class="c2grow"><span class="c2name">通知 · 钉钉/企微/邮件</span>
            <div class="c2meta">webhook 脱敏 · 执行完自动发送</div></div>
          <button class="c2icon edit" title="编辑" @click="toolOpen = toolOpen === 'notify' ? '' : 'notify'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon chev" @click="toolOpen = toolOpen === 'notify' ? '' : 'notify'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
        <div class="c2item">
          <div class="c2tile purple"><svg viewBox="0 0 24 24"><path :d="ICONS.cube" /></svg></div>
          <div class="c2grow"><span class="c2name">Mock 规则</span>
            <div class="c2meta">内置 /mock/{path} · 规则增删改（{{ mockRules.length }} 条）</div></div>
          <button class="c2icon edit" title="编辑" @click="page = 'mock'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon chev" @click="page = 'mock'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
        <div class="c2item">
          <div class="c2tile pink"><svg viewBox="0 0 24 24"><path :d="ICONS.bolt" /></svg></div>
          <div class="c2grow"><span class="c2name">Redis 工具</span>
            <div class="c2meta">连接配置 · 测试连接 · key 查看</div></div>
          <button class="c2icon edit" title="编辑" @click="toolOpen = toolOpen === 'redis' ? '' : 'redis'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon chev" @click="toolOpen = toolOpen === 'redis' ? '' : 'redis'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
        <div class="c2item">
          <div class="c2tile green"><svg viewBox="0 0 24 24"><path :d="ICONS.key" /></svg></div>
          <div class="c2grow"><span class="c2name">CI 触发</span>
            <div class="c2meta">POST /api/ci/run · token 脱敏</div></div>
          <button class="c2icon edit" title="编辑" @click="toolOpen = toolOpen === 'ci' ? '' : 'ci'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.edit" /></svg></button>
          <button class="c2icon chev" @click="toolOpen = toolOpen === 'ci' ? '' : 'ci'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
        <div class="c2item">
          <div class="c2tile blue"><svg viewBox="0 0 24 24"><path :d="ICONS.code" /></svg></div>
          <div class="c2grow"><span class="c2name">UI 关键字 · {{ keywordTotal }}</span>
            <div class="c2meta">基础/断言/业务分组 · Excel 模板下载</div></div>
          <button class="c2icon chev" @click="toolOpen = toolOpen === 'keywords' ? '' : 'keywords'">
            <svg viewBox="0 0 24 24"><path :d="ICONS.chev" /></svg></button></div>
      </div>
      <div class="card" v-if="notify && toolOpen === 'notify'"><div class="sect">通知管理（执行完成后自动发送汇总）</div>
        <p class="mut" style="margin-bottom:12px">钉钉 / 企业微信 webhook 与邮件 SMTP。密钥只存平台配置，接口返回脱敏（****** 表示不修改，清空表示删除）；发送失败会如实记录在执行详情的通知记录里。</p>
        <div class="sect" style="font-size:13.5px">钉钉
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.dingtalk_enabled"> 启用</label></div>
        <div class="form">
          <div class="field full"><label>钉钉 webhook</label><input class="mono" v-model="notify.dingtalk_webhook" placeholder="https://oapi.dingtalk.com/robot/send?access_token=..."></div>
          <div class="field"><label>加签密钥 secret（机器人安全设置选「加签」时填）</label><input type="password" v-model="notify.dingtalk_secret"></div>
        </div>
        <div class="sect" style="font-size:13.5px;margin-top:16px">企业微信
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.wechat_enabled"> 启用</label></div>
        <div class="form">
          <div class="field full"><label>企业微信 webhook</label><input class="mono" v-model="notify.wechat_webhook" placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."></div>
        </div>
        <div class="sect" style="font-size:13.5px;margin-top:16px">邮件 SMTP
          <label class="mut" style="font-weight:400"><input type="checkbox" v-model="notify.email_enabled"> 启用</label></div>
        <div class="form">
          <div class="field"><label>SMTP 主机</label><input class="mono" v-model="notify.smtp_host" placeholder="smtp.qq.com"></div>
          <div class="field"><label>SMTP 端口</label><input type="number" v-model.number="notify.smtp_port"></div>
          <div class="field"><label>SMTP 账号</label><input v-model="notify.smtp_user"></div>
          <div class="field"><label>SMTP 密码 / 授权码</label><input type="password" v-model="notify.smtp_password"></div>
          <div class="field"><label>加密方式</label>
            <select v-model="notify.smtp_use_ssl"><option :value="true">SSL（常用 465 端口）</option><option :value="false">非 SSL（可勾 STARTTLS）</option></select></div>
          <div class="field"><label>STARTTLS（非 SSL 时）</label>
            <select v-model="notify.smtp_use_tls"><option :value="true">启用</option><option :value="false">不启用</option></select></div>
          <div class="field"><label>发件人（留空用 SMTP 账号）</label><input v-model="notify.email_from"></div>
          <div class="field"><label>收件人（多个用逗号分隔）</label><input v-model="notify.email_recipients"></div>
          <div class="field full"><label>报告链接（通知里附带，可留空）</label><input class="mono" v-model="notify.report_link" placeholder="https://..."></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn" @click="saveNotify">保存通知配置</button>
          <button class="btn ghost" :disabled="notifyBusy" @click="testNotify()">发送测试消息（全部已启用）</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('dingtalk')">测钉钉</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('wechat')">测企业微信</button>
          <button class="chip" :disabled="notifyBusy" @click="testNotify('email')">测邮件</button>
        </div>
        <p class="mut" v-if="notifyMsg" style="margin-top:8px">{{ notifyMsg }}</p>
      </div>
      <div class="card" v-if="toolOpen === 'keywords'"><div class="sect">Excel 模板下载</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn ghost" @click="download('/api/template/api', 'api_template.xlsx')">接口用例模板（22 列）</button>
          <button class="btn ghost" @click="download('/api/template/ui', 'ui_template.xlsx')">UI 用例模板（12 列）</button></div>
        <p class="mut" style="margin-top:8px">模板含中文表头行与字段名行，填好后在用例页「导入 Excel」即可。</p></div>
      <div class="card" v-if="toolOpen === 'keywords'"><div class="sect">UI 关键字清单（共 {{ keywordTotal }} 个）</div>
        <div v-for="g in keywordGroups" :key="g.group" style="margin-bottom:14px">
          <div class="sect" style="font-size:13.5px">{{ g.group }}（{{ g.keywords.length }}）</div>
          <table><tr v-for="k in g.keywords" :key="k.name">
            <td class="mono" style="width:240px">{{ k.name }}</td><td class="mut">{{ k.description }}</td></tr></table>
        </div></div>
      <div class="card" v-if="redisCfg && toolOpen === 'redis'"><div class="sect">Redis 工具</div>
        <p class="mut" style="margin-bottom:12px">连接配置与简单 key 查看（SCAN 匹配，上限 50 条展示）。配置保存需管理员，密码脱敏。</p>
        <div class="form">
          <div class="field"><label>主机</label><input class="mono" v-model="redisCfg.redis_host" placeholder="127.0.0.1"></div>
          <div class="field"><label>端口</label><input type="number" v-model.number="redisCfg.redis_port"></div>
          <div class="field"><label>DB</label><input type="number" v-model.number="redisCfg.redis_db"></div>
          <div class="field"><label>用户名（可选）</label><input v-model="redisCfg.redis_username"></div>
          <div class="field"><label>密码（****** 表示不修改）</label>
            <input type="password" v-model="redisCfg.redis_password"></div>
        </div>
        <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button class="btn" :disabled="!isGlobalAdmin" @click="saveRedis">保存配置</button>
          <button class="btn ghost" @click="testRedis">测试连接</button>
          <input class="search" style="flex:none;width:200px" v-model="redisPattern" placeholder="key 模式，如 user:*">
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
      <div class="card" v-if="ciToken && toolOpen === 'ci'"><div class="sect">CI 触发</div>
        <p class="mut">CI 调用 <code class="mono">POST /api/ci/run</code>，请求头
          <code class="mono">X-CI-Token: &lt;token&gt;</code>，body
          <code class="mono">{"suite_id": 套件id}</code>，返回 run_id 后轮询
          <code class="mono">GET /api/runs/{id}</code>（需登录 token）。
          当前 token：{{ ciToken.configured ? '已生成（' + ciToken.masked + '，' +
            (ciToken.created_at || '').slice(0,10) + '）' : '未生成' }}</p>
        <div class="log" v-if="ciGenerated" style="margin-top:10px">{{ ciGenerated }}</div>
        <p class="mut" v-if="ciGenerated" style="color:var(--warn);margin-top:6px">
          明文仅本次显示，请立即保存到 CI 密钥配置；重新生成会使旧 token 失效。</p>
        <div style="margin-top:12px;display:flex;gap:8px">
          <button class="btn" :disabled="!isGlobalAdmin" @click="generateCiToken">生成/重新生成 token</button>
          <button class="btn ghost" :disabled="!isGlobalAdmin || !ciToken.configured"
            @click="revokeCiToken">撤销</button></div>
      </div>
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
          <tr><td>Allure 原生报告</td><td><span class="tag warn">待接</span>
            <span class="mut"> 当前提供平台 HTML 报告导出（执行详情页）；Allure 格式待接</span></td></tr>
          <tr><td>定时任务</td><td><span class="tag ok">已实现</span>
            <span class="mut"> 「套件/定时」页 cron 定时触发套件</span></td></tr>
        </table></div>
    </section>
  </div>

  <div class="mask" v-if="showImport" @click.self="showImport = false">
    <div class="modal">
      <h3 style="font-size:17px">导入 Excel 用例</h3>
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
