// 01 仓库骨架与配置中心 / 演示：解析 pnpm-workspace.yaml 与各包 package.json，打印应用/包依赖图
// 运行：node case/parse-workspace.mjs
// 对应 source/pnpm-workspace.yaml 全文、source/package.json 全文、source/apps/api/package.json 的 dependencies
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// ── 定位仓库根：本案例在 <root>/01-.../case/ 下，向上两级
const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..', 'source');

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 1. 解析 pnpm-workspace.yaml
// 真实文件只有 packages 一个键，值是 - "apps/*" / - "packages/*" 两行 glob。
// 这里手写最小 YAML 解析：只认「顶层 key:」和「- 值」两种形态，够用且不引依赖。
function parseWorkspaceYaml(text) {
  const result = {};
  let currentKey = null;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.replace(/#.*$/, '').trimEnd();
    if (!line.trim()) continue;

    const listItem = line.match(/^\s*-\s+"?([^"]+)"?\s*$/);
    if (listItem && currentKey) {
      result[currentKey].push(listItem[1]);
      continue;
    }
    const kv = line.match(/^([A-Za-z0-9_-]+):\s*$/);
    if (kv) {
      currentKey = kv[1];
      result[currentKey] = [];
    }
  }
  return result;
}

const wsText = fs.readFileSync(path.join(REPO, 'pnpm-workspace.yaml'), 'utf8');
const workspace = parseWorkspaceYaml(wsText);

console.log('=== 1. pnpm-workspace.yaml ===');
console.log(JSON.stringify(workspace, null, 2));

assert(
  Array.isArray(workspace.packages) && workspace.packages.length === 2,
  `pnpm-workspace.yaml 应有 2 条 packages 规则，实际 ${JSON.stringify(workspace.packages)}`,
);

// ── 2. 把 glob 展开成真实包目录
// 只支持末尾的 /* 形态（仓库实际只用这一种），避免引 glob 库。
function expandGlobs(patterns) {
  const dirs = [];
  for (const pattern of patterns) {
    const m = pattern.match(/^([^*]+)\/\*$/);
    if (!m) continue;
    const base = path.join(REPO, m[1]);
    if (!fs.existsSync(base)) continue;
    for (const entry of fs.readdirSync(base, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const pkgJson = path.join(base, entry.name, 'package.json');
      if (fs.existsSync(pkgJson)) dirs.push(path.join(base, entry.name));
    }
  }
  return dirs;
}

const pkgDirs = expandGlobs(workspace.packages);

// ── 3. 读取每个包的 name / 依赖 / workspace:* 引用
const packages = pkgDirs.map((dir) => {
  const json = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'));
  const deps = json.dependencies ?? {};
  const workspaceDeps = Object.entries(deps)
    .filter(([, v]) => String(v).startsWith('workspace:'))
    .map(([k]) => k);
  return {
    dir: path.relative(REPO, dir).replace(/\\/g, '/'),
    name: json.name,
    version: json.version,
    workspaceDeps,
    depCount: Object.keys(deps).length,
  };
});

console.log('\n=== 2. workspace 里的包 ===');
for (const p of packages) {
  console.log(`${p.dir.padEnd(28)} name=${p.name.padEnd(24)} deps=${String(p.depCount).padStart(2)}  workspace:${p.workspaceDeps.join(',') || '-'}`);
}

assert(packages.length >= 3, `至少应解析出 3 个包，实际 ${packages.length}`);
const api = packages.find((p) => p.name === 'nest-typescript-starter');
assert(api, '未找到 apps/api（name=nest-typescript-starter）');
assert(
  api.workspaceDeps.includes('@imooc-claw/agent-core'),
  `apps/api 应通过 workspace: 引用 @imooc-claw/agent-core，实际 ${JSON.stringify(api.workspaceDeps)}`,
);

// ── 4. 打印依赖图（只画 workspace 内部引用）
console.log('\n=== 3. workspace 内部依赖图 ===');
const byName = new Map(packages.map((p) => [p.name, p]));
for (const p of packages) {
  for (const dep of p.workspaceDeps) {
    const target = byName.get(dep);
    console.log(`${p.name}  ->  ${dep}${target ? `   (${target.dir})` : '   (不在 workspace 内)'}`);
  }
}

// ── 5. 根 package.json 的 build 脚本
const rootPkg = JSON.parse(fs.readFileSync(path.join(REPO, 'package.json'), 'utf8'));
console.log('\n=== 4. 根 package.json ===');
console.log(`workspaces = ${JSON.stringify(rootPkg.workspaces)}`);
console.log(`scripts.build = ${rootPkg.scripts?.build ?? '(none)'}`);

assert(
  String(rootPkg.scripts?.build ?? '').includes('packages/agent-core'),
  '根 build 脚本应只构建 packages/agent-core',
);

console.log('\n[OK] parse-workspace 全部断言通过');
