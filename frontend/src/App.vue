<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

type AnyObj = Record<string, any>
const page = ref('dash')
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
const dbEdit = ref<AnyObj | null>(null)
const dbTestResult = ref<Record<number, AnyObj>>({})
const BY_OPTIONS = ['xpath', 'css selector', 'id', 'name', 'class name', 'tag name', 'link text', 'partial link text']

async function api(path: string, opts?: RequestInit) {
  const r = await fetch(path, opts)
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}
async function loadAll() {
  const kw = await api('/api/tools/keywords')
  keywordGroups.value = kw.groups; keywordTotal.value = kw.total
  ;[dash.value, apiCases.value, uiCases.value, envs.value, runs.value] = await Promise.all([
    api('/api/dashboard'), api('/api/cases/api'), api('/api/cases/ui'),
    api('/api/environments'), api('/api/runs')])
}
onMounted(loadAll)

const features = computed(() => [...new Set(apiCases.value.map(c => c.fields.feature).filter(Boolean))])
const sheets = computed(() => [...new Set(uiCases.value.map(c => c.sheet))])
const filteredApi = computed(() => apiCases.value.filter(c =>
  (!featureFilter.value || c.fields.feature === featureFilter.value) &&
  (!query.value || `${c.fields.title}${c.fields.path}${c.fields.feature}`.includes(query.value))))
const filteredUi = computed(() => uiCases.value.filter(c => !sheetFilter.value || c.sheet === sheetFilter.value))
const latest = computed(() => dash.value.latest_run)
const passRate = computed(() => latest.value && latest.value.total
  ? Math.round(latest.value.passed / latest.value.total * 1000) / 10 + '%' : '—')

function editApi(c: AnyObj) { editingApi.value = JSON.parse(JSON.stringify(c)) }
function newApi() {
  editingApi.value = { id: null, fields: { id: '', feature: '', story: '', order: 1, title: '', method: 'get',
    path: '', headers: '', params: '', data: '', json: '', files: '', check: '', expected: '',
    sql_check: '', sql_expected: '', jsonExData: '', sqlExData: '', reExData: '', reruns: 0, is_mock: false, is_true: true } }
}
async function saveApi() {
  const c = editingApi.value!
  const body = JSON.stringify({ fields: c.fields })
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
  importResult.value = await api('/api/import', { method: 'POST', body: form })
  await loadAll()
}
async function runApi(ids: number[] = []) {
  const run = await api('/api/runs', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ case_ids: ids, env_name: envName.value }) })
  page.value = 'run'; currentRun.value = run
  const timer = setInterval(async () => {
    currentRun.value = await api(`/api/runs/${run.id}`)
    if (currentRun.value?.status === 'finished') { clearInterval(timer); await loadAll() }
  }, 800)
}
async function openRun(r: AnyObj) { currentRun.value = await api(`/api/runs/${r.id}`); page.value = 'run' }
function assertSummary(c: AnyObj) {
  const check = String(c.fields.check || '').trim()
  const kind = !check ? '无断言' : check.startsWith('{') ? '多重断言' : `单字段：${check}`
  return { kind, sql: !!String(c.fields.sql_check || '').trim() }
}
function editDb(e: AnyObj) { dbEdit.value = { ...e, db_password: e.db_password ? '******' : '' } }
async function saveDb() {
  const e = dbEdit.value!
  await api('/api/environments', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(e) })
  message.value = `环境 ${e.name} 数据库配置已保存`; dbEdit.value = null; await loadAll()
}
async function testDb(e: AnyObj) {
  dbTestResult.value[e.id] = { ok: null, message: '连接中…' }
  try { dbTestResult.value[e.id] = await api(`/api/environments/${e.id}/db-test`, { method: 'POST' }) }
  catch (err) { dbTestResult.value[e.id] = { ok: false, message: String(err) } }
}
const envForm = ref<AnyObj>({ name: '', base_url: '', mock_url: '', db_host: '', db_port: 3306, db_name: '', db_user: '', db_password: '' })
async function saveEnv() {
  await api('/api/environments', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(envForm.value) })
  message.value = '环境已保存'; await loadAll()
}
const nav = [
  { key: 'dash', label: '工作台', icon: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z' },
  { key: 'api', label: '接口用例', icon: 'M8 6l-5 6 5 6M16 6l5 6-5 6' },
  { key: 'ui', label: 'UI 用例', icon: 'M3 5h18v13H3zM3 9h18M8 21h8' },
  { key: 'run', label: '执行记录', icon: 'M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM10 8l6 4-6 4z' },
  { key: 'env', label: '环境', icon: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 2v3M12 19v3M2 12h3M19 12h3' },
  { key: 'db', label: '数据库', icon: 'M12 3c5 0 8 1.3 8 3s-3 3-8 3-8-1.3-8-3 3-3 8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3' },
  { key: 'tools', label: '工具', icon: 'M14 7a4 4 0 0 1 5.6-3.6L16 7l1 1 3.6-3.6A4 4 0 0 1 17 10l-8.5 8.5a2.1 2.1 0 0 1-3-3z' },
]
</script>

<template>
<div class="app" :class="{ dark }">
  <nav class="nav">
    <div class="logo"><i>✓</i><b>TestPlatform</b></div>
    <button v-for="n in nav" :key="n.key" :class="{ on: page === n.key }" @click="page = n.key">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path :d="n.icon" /></svg>
      <span>{{ n.label }}</span>
    </button>
    <button @click="dark = !dark"><span>{{ dark ? '浅色模式' : '深色模式' }}</span></button>
    <div class="foot">FastAPI + Vue3<br>Excel 无损导入导出</div>
  </nav>

  <div class="main">
    <p v-if="message" class="mut" style="margin-bottom:10px">{{ message }}</p>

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
      <div class="card"><h3>最近执行</h3>
        <p class="mut" v-if="!runs.length">暂无执行记录，导入用例后点「接口全部执行」。</p>
        <table v-else><tr v-for="r in runs.slice(0, 7)" :key="r.id" class="clickable" @click="openRun(r)">
          <td>接口执行 #{{ r.id }}<span class="mut"> · {{ r.env_name }}</span></td>
          <td><span class="tag" :class="r.failed ? 'bad' : 'ok'">{{ r.passed }}/{{ r.total }}</span></td>
          <td class="mut">{{ r.status === 'finished' ? '已完成' : '执行中' }}</td></tr></table>
      </div>
    </section>

    <section v-if="page === 'api'">
      <div class="top"><h1>接口用例</h1><span class="sp"></span>
        <button class="btn ghost" @click="showImport = true">导入 Excel</button>
        <a class="btn ghost" href="/api/export/api">导出 Excel</a>
        <a class="btn ghost" href="/api/template/api">下载模板</a>
        <button class="btn" @click="newApi">＋ 新建用例</button>
        <div class="sub">字段与 kdt-excel-pytest 的 Excel 22 列一一对应，导入导出无损往返</div></div>
      <div class="toolbar"><input class="search" v-model="query" placeholder="搜索标题 / 路径 / 模块">
        <button class="chip" :class="{ on: !featureFilter }" @click="featureFilter = ''">全部</button>
        <button v-for="f in features" :key="f" class="chip" :class="{ on: featureFilter === f }" @click="featureFilter = f">{{ f }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>ID</th><th>标题</th><th>模块</th><th>场景</th><th>请求</th><th>断言</th><th>启用</th><th></th></tr>
        <tr v-for="c in filteredApi" :key="c.id" class="clickable" @click="editApi(c)">
          <td class="mono">{{ c.fields.id }}</td><td>{{ c.fields.title }}</td>
          <td class="mut">{{ c.fields.feature }}</td><td class="mut">{{ c.fields.story }}</td>
          <td><span class="tag" :class="String(c.fields.method).toLowerCase()">{{ String(c.fields.method || '').toUpperCase() }}</span>
              <span class="mono"> {{ c.fields.path }}</span></td>
          <td><span class="tag" :class="assertSummary(c).kind === '无断言' ? 'warn' : 'ok'">{{ assertSummary(c).kind }}</span>
              <span v-if="assertSummary(c).sql" class="tag warn" title="SQL 断言执行为 P1，当前未执行">SQL 断言</span></td>
          <td><span class="tag" :class="c.fields.is_true ? 'ok' : 'warn'">{{ c.fields.is_true ? '启用' : '停用' }}</span></td>
          <td><button class="chip" @click.stop="runApi([c.id])">执行</button></td></tr>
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
          <div class="field full"><label>路径 path</label><input class="mono" v-model="editingApi.fields.path"></div>
        </div>
        <div class="sect" style="margin-top:18px">请求</div>
        <div class="form">
          <div class="field full"><label>请求头 headers</label><textarea class="mono" rows="2" v-model="editingApi.fields.headers"></textarea></div>
          <div class="field full"><label>URL 参数 params</label><textarea class="mono" rows="2" v-model="editingApi.fields.params"></textarea></div>
          <div class="field full"><label>表单参数 data（原样保存）</label><textarea class="mono" rows="2" v-model="editingApi.fields.data"></textarea></div>
          <div class="field full"><label>JSON 参数 json</label><textarea class="mono" rows="2" v-model="editingApi.fields.json"></textarea></div>
          <div class="field full"><label>文件参数 files</label><textarea class="mono" rows="2" v-model="editingApi.fields.files"></textarea></div>
        </div>
        <div class="sect" style="margin-top:18px">断言</div>
        <div class="form">
          <div class="field full"><label>校验 check（多重断言填 {"status_code":200,"code":200,"str":(...),"type":(...)}，单字段填字段名）</label>
            <textarea class="mono" rows="3" v-model="editingApi.fields.check"></textarea></div>
          <div class="field full"><label>预期 expected（单字段校验的预期值）</label>
            <textarea class="mono" rows="2" v-model="editingApi.fields.expected"></textarea></div>
          <div class="field full"><label>数据库校验 sql_check（执行为 P1，当前只保存不执行）</label>
            <textarea class="mono" rows="2" v-model="editingApi.fields.sql_check"></textarea></div>
          <div class="field full"><label>数据库预期 sql_expected</label>
            <textarea class="mono" rows="2" v-model="editingApi.fields.sql_expected"></textarea></div>
        </div>
        <div class="sect" style="margin-top:18px">提取</div>
        <div class="form">
          <div class="field"><label>JSON 提取 jsonExData</label><input class="mono" v-model="editingApi.fields.jsonExData"></div>
          <div class="field"><label>SQL 提取 sqlExData（执行为 P1，当前只保存）</label><input class="mono" v-model="editingApi.fields.sqlExData"></div>
          <div class="field"><label>正则提取 reExData</label><input class="mono" v-model="editingApi.fields.reExData"></div>
        </div>
        <div class="sect" style="margin-top:18px">执行</div>
        <div class="form">
          <div class="field"><label>重试 reruns</label><input type="number" v-model.number="editingApi.fields.reruns"></div>
          <div class="field"><label>Mock is_mock</label>
            <select v-model="editingApi.fields.is_mock"><option :value="true">是（走 mock_url）</option><option :value="false">否</option></select></div>
          <div class="field"><label>启用 is_true</label>
            <select v-model="editingApi.fields.is_true"><option :value="true">启用</option><option :value="false">停用</option></select></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveApi">保存</button>
          <button class="btn ghost" @click="editingApi = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'ui'">
      <div class="top"><h1>UI 用例</h1><span class="sp"></span>
        <button class="btn ghost" @click="showImport = true">导入 Excel</button>
        <a class="btn ghost" href="/api/export/ui">导出 Excel</a>
        <a class="btn ghost" href="/api/template/ui">下载模板</a>
        <button class="btn" @click="newUi">＋ 新建用例</button>
        <div class="sub">步骤字段与 kdt-ui-auto-framework 的 Excel 12 列对应。UI 执行为 P1，当前版本只做用例维护与导入导出，不提供执行。</div></div>
      <div class="toolbar">
        <button class="chip" :class="{ on: !sheetFilter }" @click="sheetFilter = ''">全部</button>
        <button v-for="s in sheets" :key="s" class="chip" :class="{ on: sheetFilter === s }" @click="sheetFilter = s">{{ s }}</button></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>ID</th><th>标题</th><th>模块</th><th>场景</th><th>步骤</th><th>启用</th></tr>
        <tr v-for="c in filteredUi" :key="c.id" class="clickable" @click="editUi(c)">
          <td class="mono">{{ c.fields.id }}</td><td>{{ c.fields.title }}</td>
          <td class="mut">{{ c.fields.feature }}</td><td class="mut">{{ c.fields.story }}</td>
          <td class="mut">{{ c.steps.length }} 步</td>
          <td><span class="tag" :class="c.fields.is_true ? 'ok' : 'warn'">{{ c.fields.is_true ? '启用' : '停用' }}</span></td></tr>
      </table></div>
      <div class="card" v-if="editingUi">
        <div class="sect">{{ editingUi.id ? '编辑用例' : '新建用例' }} · {{ editingUi.fields.title || '未命名' }}</div>
        <div class="form">
          <div class="field"><label>标题 title</label><input v-model="editingUi.fields.title"></div>
          <div class="field"><label>编号 id</label><input v-model="editingUi.fields.id"></div>
          <div class="field"><label>模块 feature</label><input v-model="editingUi.fields.feature"></div>
          <div class="field"><label>场景 story</label><input v-model="editingUi.fields.story"></div>
          <div class="field"><label>Sheet</label><input v-model="editingUi.sheet"></div>
          <div class="field"><label>启用 is_true</label>
            <select v-model="editingUi.fields.is_true"><option :value="true">启用</option><option :value="false">停用</option></select></div>
        </div>
        <div class="sect" style="margin-top:18px">步骤</div>
        <div style="overflow-x:auto"><table>
          <tr><th>步</th><th>步骤名称 step_name</th><th>关键字 keyword</th><th>定位 by</th><th>元素 value</th><th>数据 data</th></tr>
          <tr v-for="(s, i) in editingUi.steps" :key="i">
            <td><input class="mono" style="width:56px" v-model="s.fields.step_num"></td>
            <td><input v-model="s.fields.step_name"></td>
            <td><select v-model="s.fields.keyword"><option v-for="k in keywordNames" :key="k">{{ k }}</option></select></td>
            <td><select v-model="s.fields.by"><option value="">—</option><option v-for="b in BY_OPTIONS" :key="b">{{ b }}</option></select></td>
            <td><input class="mono" v-model="s.fields.value"></td>
            <td><input class="mono" v-model="s.fields.data"></td></tr>
        </table></div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveUi">保存</button>
          <button class="btn ghost" @click="editingUi = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'run'">
      <div class="top"><h1>执行记录</h1><span class="sp"></span>
        <button class="btn" @click="runApi()">▶ 接口全部执行</button>
        <div class="sub">日志通过轮询刷新；UI 用例执行为 P1，当前未实现。</div></div>
      <div class="card" style="padding:4px 6px"><table>
        <tr><th>#</th><th>环境</th><th>结果</th><th>状态</th><th>时间</th></tr>
        <tr v-for="r in runs" :key="r.id" class="clickable" @click="openRun(r)">
          <td>{{ r.id }}</td><td>{{ r.env_name }}</td>
          <td><span class="tag" :class="r.failed ? 'bad' : 'ok'">{{ r.passed }} 通过 / {{ r.failed }} 失败 / {{ r.skipped }} 跳过</span></td>
          <td class="mut">{{ r.status === 'finished' ? '已完成' : '执行中' }}</td>
          <td class="mut">{{ r.created_at?.slice(0, 19).replace('T', ' ') }}</td></tr>
      </table><p class="mut" v-if="!runs.length" style="padding:12px">暂无执行记录。</p></div>
      <div class="card" v-if="currentRun">
        <h3>执行 #{{ currentRun.id }} 详情</h3>
        <div class="log">{{ currentRun.log || '执行中…' }}</div>
      </div>
    </section>

    <section v-if="page === 'env'">
      <div class="top"><h1>环境</h1><div class="sub">密钥只存平台配置，接口返回时脱敏，不写入用例与 Excel。通知配置为 P1，当前未实现。</div></div>
      <div class="card" style="padding:4px 6px"><table>
        <tr><th>名称</th><th>base_url</th><th>mock_url</th><th>数据库</th><th>密码</th></tr>
        <tr v-for="e in envs" :key="e.id"><td><b>{{ e.name }}</b></td>
          <td class="mono mut">{{ e.base_url }}</td><td class="mono mut">{{ e.mock_url || '—' }}</td>
          <td class="mono mut">{{ e.db_host }}:{{ e.db_port }}/{{ e.db_name }}</td>
          <td class="mono mut">{{ e.db_password || '未配置' }}</td></tr>
      </table></div>
      <div class="card"><div class="sect">新增 / 更新环境</div>
        <div class="form">
          <div class="field"><label>名称</label><input v-model="envForm.name" placeholder="test"></div>
          <div class="field"><label>base_url</label><input class="mono" v-model="envForm.base_url"></div>
          <div class="field"><label>mock_url</label><input class="mono" v-model="envForm.mock_url"></div>
          <div class="field"><label>数据库主机</label><input v-model="envForm.db_host"></div>
          <div class="field"><label>数据库名</label><input v-model="envForm.db_name"></div>
          <div class="field"><label>数据库用户</label><input v-model="envForm.db_user"></div>
          <div class="field"><label>数据库密码</label><input type="password" v-model="envForm.db_password"></div>
        </div>
        <div style="margin-top:14px"><button class="btn" @click="saveEnv">保存环境</button></div>
      </div>
    </section>

    <section v-if="page === 'db'">
      <div class="top"><h1>数据库</h1>
        <div class="sub">各环境 MySQL 配置，密码脱敏显示；「测试连接」由后端实际连接验证（超时 5 秒），失败如实报错。SQL 断言/提取执行为 P1。</div></div>
      <div class="card" style="padding:4px 6px;overflow-x:auto"><table>
        <tr><th>环境</th><th>主机 host</th><th>端口</th><th>库名</th><th>用户</th><th>密码</th><th>连接测试</th><th></th></tr>
        <tr v-for="e in envs" :key="e.id"><td><b>{{ e.name }}</b></td>
          <td class="mono mut">{{ e.db_host || '未配置' }}</td><td class="mono mut">{{ e.db_port }}</td>
          <td class="mono mut">{{ e.db_name || '—' }}</td><td class="mono mut">{{ e.db_user || '—' }}</td>
          <td class="mono mut">{{ e.db_password || '未配置' }}</td>
          <td><span v-if="dbTestResult[e.id]" class="tag" :class="dbTestResult[e.id].ok === null ? 'warn' : dbTestResult[e.id].ok ? 'ok' : 'bad'">
            {{ dbTestResult[e.id].message }}</span><span v-else class="mut">未测试</span></td>
          <td style="white-space:nowrap"><button class="chip" @click="testDb(e)">测试连接</button>
            <button class="chip" @click="editDb(e)">编辑</button></td></tr>
      </table><p class="mut" v-if="!envs.length" style="padding:12px">暂无环境，先到「环境」页新增。</p></div>
      <div class="card" v-if="dbEdit">
        <div class="sect">编辑数据库配置 · {{ dbEdit.name }} 环境</div>
        <div class="form">
          <div class="field"><label>主机 db_host</label><input class="mono" v-model="dbEdit.db_host"></div>
          <div class="field"><label>端口 db_port</label><input type="number" v-model.number="dbEdit.db_port"></div>
          <div class="field"><label>库名 db_name</label><input v-model="dbEdit.db_name"></div>
          <div class="field"><label>用户 db_user</label><input v-model="dbEdit.db_user"></div>
          <div class="field"><label>密码 db_password（****** 表示不修改）</label>
            <input type="password" v-model="dbEdit.db_password"></div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px">
          <button class="btn" @click="saveDb">保存</button>
          <button class="btn ghost" @click="dbEdit = null">取消</button></div>
      </div>
    </section>

    <section v-if="page === 'tools'">
      <div class="top"><h1>工具</h1>
        <div class="sub">UI 关键字、Excel 模板与平台工具状态；未实现的能力如实标注 P1。</div></div>
      <div class="card"><div class="sect">Excel 模板下载</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <a class="btn ghost" href="/api/template/api">接口用例模板（22 列）</a>
          <a class="btn ghost" href="/api/template/ui">UI 用例模板（12 列）</a></div>
        <p class="mut" style="margin-top:8px">模板含中文表头行与字段名行，填好后在用例页「导入 Excel」即可。</p></div>
      <div class="card"><div class="sect">UI 关键字清单（共 {{ keywordTotal }} 个）</div>
        <div v-for="g in keywordGroups" :key="g.group" style="margin-bottom:14px">
          <div class="sect" style="font-size:13.5px">{{ g.group }}（{{ g.keywords.length }}）</div>
          <table><tr v-for="k in g.keywords" :key="k.name">
            <td class="mono" style="width:240px">{{ k.name }}</td><td class="mut">{{ k.description }}</td></tr></table>
        </div></div>
      <div class="card"><div class="sect">其他工具</div>
        <table>
          <tr><td>Mock 服务</td><td><span class="tag warn">P1 未实现</span>
            <span class="mut"> 当前 is_mock 用例走环境 mock_url，平台内建 Mock 服务待 P1</span></td></tr>
          <tr><td>通知（钉钉 / 企业微信 / 邮件）</td><td><span class="tag warn">P1 未实现</span>
            <span class="mut"> 执行结果通知待 P1</span></td></tr>
          <tr><td>定时任务</td><td><span class="tag warn">P1 未实现</span>
            <span class="mut"> 定时执行待 P1</span></td></tr>
        </table></div>
    </section>
  </div>

  <div class="mask" v-if="showImport" @click.self="showImport = false">
    <div class="modal">
      <h3 style="font-size:17px">导入 Excel 用例</h3>
      <p class="mut" style="margin-top:6px">自动识别接口（22 列）与 UI（12 列）两种格式；字段、类型、Sheet 与行序无损保留。</p>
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
        <p class="mut" v-for="(e, i) in importResult.errors" :key="i">
          {{ e.sheet }} 第 {{ e.row }} 行 {{ e.col }}：{{ e.message }}</p>
      </div>
      <div style="margin-top:16px;display:flex;gap:8px;justify-content:flex-end">
        <button class="btn ghost" @click="showImport = false">关闭</button></div>
    </div>
  </div>
</div>
</template>
