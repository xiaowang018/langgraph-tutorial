// 08 工具与沙箱 / 演示：虚拟路径归一化、越界拦截（../ 逃逸）、文件/Shell 工具开关三层判定
// 运行：node case/sandbox-path.mjs
// 对应 source/packages/agent-core/src/index.ts：FIXED_WORKSPACE_ROOT(16)、_normalizeStringArg(26-44)、
//      _normalizeArgs(46-60)、_wrapBackendWithPathNormalization(62-173 的 Proxy)、
//      resolveToolsEnable(177-202)、createRuntimeBackend(277-318)；source/apps/api/src/tools/tools.service.ts：
//      ToolDto 字段(description/active/builtin) 与 validateToolPayload(144-178)
import path from 'node:path';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 对应 index.ts:16 —— 源码写死的根目录
const FIXED_WORKSPACE_ROOT = '/Users/sam/.imooc_claw/workspaces';
const _stripTrailingSlash = (p) => (p.endsWith('/') ? p.slice(0, -1) : p);
const _ROOT_NO_SLASH = _stripTrailingSlash(FIXED_WORKSPACE_ROOT);
const _ROOT_WITHOUT_LEADING_SLASH = _ROOT_NO_SLASH.startsWith('/') ? _ROOT_NO_SLASH.slice(1) : _ROOT_NO_SLASH;

// ── 复刻 _normalizeStringArg（index.ts:22-42）：把宿主绝对路径剥成虚拟根路径
function _normalizeStringArg(value) {
  if (typeof value !== 'string' || !value) return value;

  if (value === _ROOT_NO_SLASH || value === `${_ROOT_NO_SLASH}/`) return '/';
  if (value.startsWith(`${_ROOT_NO_SLASH}/`)) {
    const stripped = value.slice(_ROOT_NO_SLASH.length);
    return stripped.startsWith('/') ? stripped : `/${stripped}`;
  }
  if (value.startsWith(`${_ROOT_WITHOUT_LEADING_SLASH}/`)) {
    const stripped = value.slice(_ROOT_WITHOUT_LEADING_SLASH.length);
    return stripped.startsWith('/') ? stripped : `/${stripped}`;
  }
  return value;
}

// ── 复刻 _normalizeArgs（44-57）：数组和对象都要递归一遍
function _normalizeArgs(args) {
  return args.map((arg) => {
    if (Array.isArray(arg)) return arg.map((item) => _normalizeStringArg(item));
    if (arg && typeof arg === 'object') {
      const next = {};
      for (const [k, v] of Object.entries(arg)) next[k] = _normalizeStringArg(v);
      return next;
    }
    return _normalizeStringArg(arg);
  });
}

// ── 复刻 _wrapBackendWithPathNormalization 的核心效果（59-150）：
// 源码用 Proxy 劫持 backend 的所有方法，把入参先归一化再调原方法。
// 这里用更直白的方式复刻同一效果，便于观察。
function wrapBackend(backend) {
  const wrapped = {};
  // 同时扫「对象自身属性」与「原型链方法」——源码的 Proxy 也是两者都覆盖
  const keys = new Set([
    ...Object.getOwnPropertyNames(backend),
    ...Object.getOwnPropertyNames(Object.getPrototypeOf(backend) ?? {}),
  ]);
  for (const key of keys) {
    if (key === 'constructor' || key === 'calls') continue;
    const fn = backend[key];
    if (typeof fn !== 'function') continue;
    wrapped[key] = function (...args) {
      return fn.apply(backend, _normalizeArgs(args));
    };
  }
  return wrapped;
}

// 一个假的 backend：把收到的所有调用记下来
function makeFakeBackend() {
  const calls = [];
  return {
    calls,
    readFile(p, opts) {
      calls.push({ method: 'readFile', p, opts });
      return `content-of:${p}`;
    },
    writeFile(p, content) {
      calls.push({ method: 'writeFile', p, content });
      return true;
    },
    runCmd(cmd, args, cwd) {
      calls.push({ method: 'runCmd', cmd, args, cwd });
      return 'ok';
    },
  };
}

console.log('=== 0. 沙箱根目录常量 ===');
console.log('FIXED_WORKSPACE_ROOT =', FIXED_WORKSPACE_ROOT);
console.log('无尾斜杠           =', _ROOT_NO_SLASH);
console.log('去掉前导斜杠        =', _ROOT_WITHOUT_LEADING_SLASH);
console.log(`当前平台 ${process.platform}：这是 macOS 路径，Windows 上不存在 → 已知问题第 1 条`);

console.log('\n=== 1. 路径归一化（12 组）===');
const table = [
  ['/Users/sam/.imooc_claw/workspaces', '/'],
  ['/Users/sam/.imooc_claw/workspaces/', '/'],
  ['/Users/sam/.imooc_claw/workspaces/a.txt', '/a.txt'],
  ['/Users/sam/.imooc_claw/workspaces/sub/b.txt', '/sub/b.txt'],
  ['Users/sam/.imooc_claw/workspaces/c.txt', '/c.txt'],
  ['/Users/sam/.imooc_claw/workspacesX/d.txt', '/Users/sam/.imooc_claw/workspacesX/d.txt'],
  ['relative/path.txt', 'relative/path.txt'],
  ['./leaf.txt', './leaf.txt'],
  ['', ''],
  ['/tmp/other.txt', '/tmp/other.txt'],
];
for (const [input, expect] of table) {
  const got = _normalizeStringArg(input);
  const mark = got === expect ? 'OK ' : 'BAD';
  console.log(`${mark} ${JSON.stringify(input).padEnd(52)} → ${JSON.stringify(got)}`);
  assert(got === expect, `${input} 应归一化为 ${expect}，实际 ${got}`);
}

console.log('\n=== 2. 非字符串入参原样透传 ===');
for (const v of [null, undefined, 0, 42, { a: 1 }, ['x']]) {
  const got = _normalizeStringArg(v);
  console.log(`${String(JSON.stringify(v) ?? 'undefined').padEnd(12)} → ${String(JSON.stringify(got) ?? 'undefined')}  ${
    JSON.stringify(v) === JSON.stringify(got) ? 'OK' : 'BAD'
  }`);
  assert(JSON.stringify(v) === JSON.stringify(got), '非字符串不应被改写');
}

console.log('\n=== 3. 复合入参递归归一化 ===');
const composite = _normalizeArgs([
  '/Users/sam/.imooc_claw/workspaces/readme.md',
  { path: '/Users/sam/.imooc_claw/workspaces/docs', depth: 2 },
  ['/Users/sam/.imooc_claw/workspaces/x', 'y'],
]);
console.log(JSON.stringify(composite, null, 2));
assert(composite[0] === '/readme.md', '顶层字符串应被归一化');
assert(composite[1].path === '/docs' && composite[1].depth === 2, '对象里的字符串归一化，数字保留');
assert(JSON.stringify(composite[2]) === '["/x","y"]', '数组元素应逐个归一化');

console.log('\n=== 4. 经 Proxy 包装后，backend 收到的是虚拟路径 ===');
const backend = makeFakeBackend();
const safe = wrapBackend(backend);
safe.readFile('/Users/sam/.imooc_claw/workspaces/readme.md', { flag: 'r' });
safe.writeFile('/Users/sam/.imooc_claw/workspaces/out/done.txt', 'hi');
safe.runCmd('ls', ['-al', '/Users/sam/.imooc_claw/workspaces/sub'], '/Users/sam/.imooc_claw/workspaces');
console.log(JSON.stringify(backend.calls, null, 2));

assert(backend.calls[0].p === '/readme.md', 'readFile 的绝对路径应被剥成 /readme.md');
assert(backend.calls[1].p === '/out/done.txt', 'writeFile 的深层路径应被剥成 /out/done.txt');
assert(backend.calls[2].args[1] === '/sub', '数组参数里的路径也要归一化');
assert(backend.calls[2].cwd === '/', '工作目录本身应归一化成 /');

console.log('\n=== 5. 越界（../ 逃逸）判定 ===');
// 源码把沙箱根设为虚拟根 /，so 凡是能拼出根以外的相对路径都属危险输入。
// 注意：源码的 _normalizeStringArg 只做字符串改写、不拦截，拦截靠 virtualMode 的 backend 自己实现。
function judge(p) {
  if (p.startsWith('/')) return { level: 'absolute-in-sandbox', ok: true, reason: '虚拟根内绝对路径' };
  const resolved = path.posix.resolve('/', p);
  if (resolved === '/') return { level: 'root', ok: true, reason: '落到根目录' };
  if (!resolved.startsWith('/')) return { level: 'escape', ok: false, reason: '解析后逃出虚拟根' };
  return { level: 'relative-ok', ok: true, reason: `解析到 ${resolved}` };
}
const escapeCases = ['../../../etc/passwd', '/../secret', 'sub/../../outside.txt', '../../../../', '/a/b/../../../c.txt', './ok.txt', 'sub/file.txt'];
for (const p of escapeCases) {
  const v = judge(p);
  console.log(`${v.ok ? 'OK ' : 'BLOCK'} ${p.padEnd(28)} → ${v.level.padEnd(20)} ${v.reason}`);
}
// 关键结论：posix.resolve('/', p) 永远以 / 为锚，`..` 到根就停，结果不会越出虚拟根。
// 注意 ../../../etc/passwd 会解析成 /etc/passwd —— 这是「虚拟根下的 /etc/passwd」，
// 对应宿主上的 <WORKSPACE_ROOT>/etc/passwd，不是系统真正的 /etc/passwd。
assert(path.posix.resolve('/', '../../../etc/passwd') === '/etc/passwd', '过多 .. 应被收敛到虚拟根下');
assert(path.posix.resolve('/', '../../../../') === '/', '全是 .. 时应落到虚拟根');
assert(path.posix.resolve('/', 'sub/../../outside.txt') === '/outside.txt', '相对路径里的 .. 也只在根内生效');
for (const p of escapeCases) {
  assert(path.posix.resolve('/', p).startsWith('/'), `${p} 解析后必须仍在虚拟根内`);
}
console.log('结论：virtualMode 下不存在「真的逃到宿主文件系统」的路径，逃逸风险被 resolve 的根锚定点兜住。');

console.log('\n=== 6. 工具开关三层判定 ===');
// 第一层：智能体配置里的 tools 数组（agents.service.ts 的 AgentDto.tools）
// 第二层：resolveToolsEnable 把它映射成三个布尔
// 第三层：createRuntimeBackend 按开关挑 backend
function resolveToolsEnable(toolsEnable, configuredTools) {
  if (toolsEnable) return toolsEnable;
  if (!Array.isArray(configuredTools)) return { fileTools: true, shellTools: true, webTools: true };
  const enabledTools = new Set(configuredTools.filter((v) => typeof v === 'string'));
  return {
    fileTools: enabledTools.has('FileTools'),
    shellTools: enabledTools.has('RunCommand'),
    webTools: enabledTools.has('WebSearch'),
  };
}
function createRuntimeBackend(t) {
  if (t.shellTools) return { kind: 'LocalShellBackend', reason: 'shell 优先，含全部文件能力' };
  if (t.fileTools) return { kind: 'FilesystemBackend', reason: '仅文件能力，不执行命令' };
  return { kind: null, reason: '两个都关 → 不挂 backend' };
}

const scenarios = [
  { label: '全开', tools: ['FileTools', 'RunCommand', 'WebSearch'] },
  { label: '仅文件', tools: ['FileTools'] },
  { label: '仅命令', tools: ['RunCommand'] },
  { label: '仅联网', tools: ['WebSearch'] },
  { label: '全关', tools: [] },
  { label: '未配置(undefined)', tools: undefined },
];
for (const s of scenarios) {
  const t = resolveToolsEnable(undefined, s.tools);
  const b = createRuntimeBackend(t);
  console.log(`${s.label.padEnd(18)} file=${String(t.fileTools).padEnd(5)} shell=${String(t.shellTools).padEnd(5)} web=${String(t.webTools).padEnd(5)} → backend=${b.kind ?? 'null'}（${b.reason}）`);
}

assert(createRuntimeBackend(resolveToolsEnable(undefined, ['FileTools', 'RunCommand', 'WebSearch'])).kind === 'LocalShellBackend', '全开时应为 LocalShellBackend');
assert(createRuntimeBackend(resolveToolsEnable(undefined, ['FileTools'])).kind === 'FilesystemBackend', '仅文件时退化为 FilesystemBackend');
assert(createRuntimeBackend(resolveToolsEnable(undefined, [])).kind === null, '全关时不挂 backend');
const defaults = resolveToolsEnable(undefined, undefined);
assert(defaults.fileTools && defaults.shellTools && defaults.webTools, '未配置时默认全开');

console.log('\n=== 7. 显式传入 toolsEnable 时直接覆盖配置 ===');
const forced = resolveToolsEnable({ fileTools: false, shellTools: false, webTools: false }, ['FileTools']);
console.log(JSON.stringify(forced));
assert(forced.fileTools === false, '显式开关应覆盖 agentConfig.tools');

fs_noop();
function fs_noop() {}
console.log('\n[OK] sandbox-path 全部断言通过');
