"""自定义工具函数：数据预处理/加密解密等 Python 自定义函数。

安全边界：仅编辑者以上可维护；保存时 AST 校验（必须定义同名函数、
导入白名单、危险调用拦截）；执行走独立子进程（空环境、临时目录、
3 秒超时），参数/返回值 JSON 往返。用例里 {{ 函数名(参数) }} 引用。
"""
import ast, json, os, subprocess, sys, tempfile

ALLOWED_IMPORTS = {"hashlib","hmac","base64","json","time","datetime","re",
                   "urllib","urllib.parse","math","random","string","uuid",
                   "decimal","collections"}
BLOCKED_NAMES = {"open","eval","exec","compile","__import__","input","exit",
                 "quit","globals","locals","vars","getattr","setattr","delattr",
                 "breakpoint","help","memoryview"}
BLOCKED_ATTRS = {"__class__","__subclasses__","__globals__","__code__",
                 "__builtins__","__dict__","__mro__","__base__"}

def validate_code(name, code):
    """返回错误文案或 None。"""
    if not code or not code.strip():
        return "代码不能为空：至少写一个函数，如 def %s(x): return x" % name
    if len(code) > 20000:
        return "代码太长（上限 20000 字），拆成多个工具"
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        lines = code.splitlines()
        line = lines[e.lineno - 1].strip()[:80] \
            if e.lineno and e.lineno <= len(lines) else ""
        where = f"第 {e.lineno} 行"
        if e.offset:
            where += f"第 {e.offset} 列"
        hint = f"（该行：{line}）" if line else ""
        return (f"代码语法错误：{where}附近解析不了，"
                f"请检查括号、冒号和缩进{hint}")
    funcs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    if name not in funcs:
        return f"代码里必须定义函数 {name}（与工具名一致），现在定义的是：{', '.join(funcs) or '无'}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name not in ALLOWED_IMPORTS:
                    return f"不允许导入 {a.name}：只允许 {', '.join(sorted(ALLOWED_IMPORTS))}（防读文件/联网/执行命令）"
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "") not in ALLOWED_IMPORTS:
                return f"不允许从 {node.module} 导入：只允许 {', '.join(sorted(ALLOWED_IMPORTS))}"
        elif isinstance(node, ast.Name) and node.id in BLOCKED_NAMES:
            return f"不允许使用 {node.id}（危险调用拦截）"
        elif isinstance(node, ast.Attribute) and node.attr in BLOCKED_ATTRS:
            return f"不允许访问 {node.attr}（危险属性拦截）"
    return None

_RUNNER = r'''
import json, sys
payload = json.load(sys.stdin)
ns = {"__builtins__": __builtins__}
exec(compile(payload["code"], "<code_tool>", "exec"), ns)
fn = ns[payload["name"]]
result = fn(*payload.get("args", []), **payload.get("kwargs", {}))
print(json.dumps({"result": result}, ensure_ascii=False, default=str))
'''

def run_code_tool(name, code, args=None, kwargs=None, timeout=3):
    """子进程沙箱执行，返回结果；失败抛 ValueError 中文说明。"""
    err = validate_code(name, code)
    if err:
        raise ValueError(err)
    payload = json.dumps({"name": name, "code": code,
                          "args": args or [], "kwargs": kwargs or {}},
                         ensure_ascii=False, default=str)
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _RUNNER], input=payload,
            capture_output=True, text=True, timeout=timeout,
            cwd=tempfile.gettempdir(),
            env={"PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        raise ValueError(f"代码工具 {name} 执行超时（{timeout} 秒），检查死循环")
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()
        raise ValueError(f"代码工具 {name} 执行失败：{tail[-1] if tail else '未知错误'}")
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])["result"]
    except Exception:
        raise ValueError(f"代码工具 {name} 返回值不是可用的数据：{proc.stdout[:120]}")

def make_callable(tool):
    def call(*args, **kwargs):
        return run_code_tool(tool.name, tool.code, list(args), kwargs)
    call.__name__ = tool.name
    return call
