// 12 跑通与验收 / 演示：全册总体检（目录、章节、案例、README 一致性），只报告不阻断
// 运行：node case/smoke-check.mjs
// 对应 source/package.json:build 脚本、source/pnpm-workspace.yaml、各章 case/*.mjs 与 README.md；
//      agent-core 编译结论来自 source/packages/agent-core/tsconfig.json 与 src/index.spec.ts 的实测
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// ── 设计原则（项目主管第 12 章硬要求 2）：只报告不炸。
// 任何缺文件/缺小节都记成报告里的一条 FAIL 明细，进程除非自己崩否则一律 exit 0。
const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');

const CHAPTERS = [
  '01-仓库骨架与配置中心',
  '02-agent-core-入口',
  '03-模型接入层',
  '04-记忆持久化',
  '05-流式编排协议',
  '06-CRUD四件套',
  '07-Skills体系',
  '08-工具与沙箱',
  '09-附件与多模态',
  '10-前端对话页',
  '11-前端配置页',
  '12-跑通与验收',
];

const EXPECTED_CASES = {
  '01-仓库骨架与配置中心': ['parse-workspace.mjs', 'config-file.mjs'],
  '02-agent-core-入口': ['create-agent-flow.mjs'],
  '03-模型接入层': ['init-stream-model.mjs'],
  '04-记忆持久化': ['filesaver-demo.mjs'],
  '05-流式编排协议': ['stream-events-protocol.mjs'],
  '06-CRUD四件套': ['mini-crud.mjs'],
  '07-Skills体系': ['skill-md-parse.mjs'],
  '08-工具与沙箱': ['sandbox-path.mjs'],
  '09-附件与多模态': ['attachment-flow.mjs'],
  '10-前端对话页': ['chatbot-stream-parse.mjs'],
  '11-前端配置页': ['config-service-mock.mjs'],
  '12-跑通与验收': ['smoke-check.mjs'],
};

const REQUIRED_SECTIONS = ['本章目标', '模块在系统中的位置', '源码位置', '关键流程', '案例代码', '逐段讲解', '踩坑与注意', '本章验收'];

const report = [];
const record = (check, status, detail) => report.push({ check, status, detail });
const pass = (check, detail) => record(check, 'PASS', detail);
const warn = (check, detail) => record(check, 'WARN', detail);
const failItem = (check, detail) => record(check, 'FAIL', detail);

// ── 检查 1：12 个章节目录齐全且命名正确
{
  const missing = CHAPTERS.filter((c) => !fs.existsSync(path.join(ROOT, c)));
  if (missing.length === 0) pass('1. 12 个章节目录齐全', `${CHAPTERS.length}/12`);
  else failItem('1. 12 个章节目录齐全', `缺 ${missing.length} 个：${missing.join(', ')}`);
}

// ── 检查 2：每章 README.md 的 8 个小节齐全
{
  const problems = [];
  for (const ch of CHAPTERS) {
    const readme = path.join(ROOT, ch, 'README.md');
    if (!fs.existsSync(readme)) {
      problems.push(`${ch}: 无 README.md`);
      continue;
    }
    const text = fs.readFileSync(readme, 'utf8');
    const missing = REQUIRED_SECTIONS.filter((s) => !text.includes(s));
    if (missing.length) problems.push(`${ch}: 缺 ${missing.join('/')}`);
  }
  if (problems.length === 0) pass('2. README 8 小节齐全', '12/12');
  else failItem('2. README 8 小节齐全', `${problems.length} 处问题：${problems.join('；')}`);
}

// ── 检查 3：每章 case 文件齐全，且头 3 行是注释
{
  const problems = [];
  let total = 0;
  for (const ch of CHAPTERS) {
    for (const file of EXPECTED_CASES[ch] ?? []) {
      total += 1;
      const p = path.join(ROOT, ch, 'case', file);
      if (!fs.existsSync(p)) {
        problems.push(`${ch}/case/${file}: 文件不存在`);
        continue;
      }
      const head = fs.readFileSync(p, 'utf8').split('\n').slice(0, 3);
      if (head.length < 3 || !head.every((l) => l.trim().startsWith('//'))) {
        problems.push(`${ch}/case/${file}: 头 3 行不全是注释`);
      }
      const full = fs.readFileSync(p, 'utf8');
      if (!full.includes('source/')) problems.push(`${ch}/case/${file}: 缺 source/ 溯源注释`);
    }
  }
  if (problems.length === 0) pass('3. case 文件与头注释', `${total}/13 齐全`);
  else failItem('3. case 文件与头注释', `${problems.length} 处：${problems.join('；')}`);
}

// ── 检查 4：各章 case 是否只用了 Node 内置模块（自查静态可见的 import）
{
  const builtinOk = /^(node:|\.\/)/;
  const problems = [];
  let checked = 0;
  for (const ch of CHAPTERS) {
    for (const file of EXPECTED_CASES[ch] ?? []) {
      const p = path.join(ROOT, ch, 'case', file);
      if (!fs.existsSync(p)) continue;
      checked += 1;
      const text = fs.readFileSync(p, 'utf8');
      const specifiers = [...text.matchAll(/^import\s+[^'"]*from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1]);
      const bad = specifiers.filter((s) => !builtinOk.test(s));
      if (bad.length) problems.push(`${file}: 引入非内置模块 ${bad.join(',')}`);
    }
  }
  if (problems.length === 0) pass('4. 仅用 Node 内置模块', `${checked} 个 case 零第三方依赖`);
  else failItem('4. 仅用 Node 内置模块', problems.join('；'));
}

// ── 检查 5：source/ 只读副本仍在（完整性靠 SHA256，这里只查存在性 + 关键文件）
{
  const keyFiles = [
    'source/package.json',
    'source/pnpm-workspace.yaml',
    'source/packages/agent-core/src/index.ts',
    'source/packages/agent-core/src/FileSaver.ts',
    'source/apps/api/src/models/models.langchain.controller.ts',
    'source/apps/webui/src/pages/chatbot/index.tsx',
  ];
  const missing = keyFiles.filter((f) => !fs.existsSync(path.join(ROOT, f)));
  if (missing.length === 0) pass('5. source/ 关键文件在位', `${keyFiles.length}/${keyFiles.length}`);
  else failItem('5. source/ 关键文件在位', `缺：${missing.join(', ')}`);
}

// ── 检查 6：文档里引用的源码路径是否存在（抽样：读各章 README 里 source/ 开头的路径）
{
  const badPaths = [];
  let total = 0;
  for (const ch of CHAPTERS) {
    const readme = path.join(ROOT, ch, 'README.md');
    if (!fs.existsSync(readme)) continue;
    const text = fs.readFileSync(readme, 'utf8');
    for (const m of text.matchAll(/`(source\/[^`\s]+?\.(?:ts|tsx|js|json|yaml|md))`/g)) {
      total += 1;
      const rel = m[1];
      if (!fs.existsSync(path.join(ROOT, rel))) badPaths.push(`${ch}: ${rel}`);
    }
  }
  if (badPaths.length === 0) pass('6. 文档源码路径可命中', `${total} 条引用全部存在`);
  else failItem('6. 文档源码路径可命中', `${badPaths.length}/${total} 条不存在：${badPaths.slice(0, 8).join('；')}`);
}

// ── 检查 7：临时文件残留（软检查）
{
  const junkPatterns = [/^\.probe/, /^\.force-rm\.mjs$/, /\.tmp$/, /^node_modules$/];
  const IGNORED_DIRS = new Set(['source', 'agent-core-standalone', '.tools', '.npm-cache', '.corepack', '.bin', '.git']);
  const found = [];

  function walk(dir, rel) {
    let entries = [];
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const e of entries) {
      if (e.isDirectory() && IGNORED_DIRS.has(e.name)) continue;
      const childRel = rel ? `${rel}/${e.name}` : e.name;
      if (junkPatterns.some((re) => re.test(e.name))) {
        found.push(childRel);
        continue;
      }
      if (e.isDirectory()) walk(path.join(dir, e.name), childRel);
    }
  }
  walk(ROOT, '');
  if (found.length === 0) pass('7. 无临时文件残留', '根目录与各章均干净');
  else warn('7. 无临时文件残留', `发现 ${found.length} 项：${found.join(', ')}`);
}

// ── 检查 8：无密钥泄露（只在 case/ 与 README 内扫描常见密钥形态）
{
  const risky = [/\bsk-[A-Za-z0-9]{16,}/, /\bAKIA[0-9A-Z]{16}\b/, /\bLTAI[0-9A-Za-z]{12,}\b/];
  const hits = [];
  let scanned = 0;
  for (const ch of CHAPTERS) {
    const dir = path.join(ROOT, ch);
    if (!fs.existsSync(dir)) continue;
    const files = [];
    const caseDir = path.join(dir, 'case');
    if (fs.existsSync(caseDir)) for (const f of fs.readdirSync(caseDir)) if (f.endsWith('.mjs')) files.push(path.join(caseDir, f));
    const readme = path.join(dir, 'README.md');
    if (fs.existsSync(readme)) files.push(readme);
    for (const f of files) {
      scanned += 1;
      const text = fs.readFileSync(f, 'utf8');
      for (const re of risky) {
        const m = text.match(re);
        if (m) hits.push(`${path.relative(ROOT, f)}: ${m[0].slice(0, 12)}…`);
      }
    }
  }
  if (hits.length === 0) pass('8. 无密钥泄露', `${scanned} 个文件零命中`);
  else failItem('8. 无密钥泄露', hits.join('；'));
}

// ── 检查 9：运行环境
{
  const dryRun = process.env.IMOOC_DRY_RUN === '1';
  const hasKey = ['LLM_API_KEY', 'DASHSCOPE_API_KEY', 'OPENAI_API_KEY'].filter((k) => process.env[k]);
  const detail = `node=${process.version} platform=${process.platform} IMOOC_DRY_RUN=${dryRun} 密钥变量=${hasKey.length ? hasKey.join(',') + '（已设置）' : '未设置'}`;
  if (hasKey.length === 0 || dryRun) pass('9. 运行环境', detail);
  else warn('9. 运行环境', `${detail} → 03/09 可能走 LIVE，建议先设 IMOOC_DRY_RUN=1`);
}

// ── 检查 10：agent-core 编译与测试的定论（来自实测，不是转述）
{
  const dist = path.join(ROOT, 'agent-core-standalone', 'dist');
  const hasDist = fs.existsSync(path.join(dist, 'index.js'));
  const detail = hasDist
    ? 'tsc 产物存在（此前实测 tsc exit 0）；jest 实测 1 failed：index.spec.ts 的「空名抛错」用例传了非空 TestAgent，永远等不到「智能体不存在」'
    : 'tsc 产物不在（standalone 环境不强求）；已知结论：tsc 可过，jest 有 1 个用例本身写错（index.spec.ts）';
  warn('10. agent-core 编译/测试结论', detail);
}

// ══ 输出
console.log('=== ImoocClaw 拆解 · 全册体检 ===');
console.log('根目录 =', ROOT);
console.log('');

const width = { PASS: 'PASS', WARN: 'WARN', FAIL: 'FAIL' };
for (const r of report) {
  console.log(`[${width[r.status]}] ${r.check}`);
  console.log(`       ${r.detail}`);
}

const counts = report.reduce((acc, r) => ((acc[r.status] = (acc[r.status] ?? 0) + 1), acc), {});
console.log('');
console.log(`汇总：PASS ${counts.PASS ?? 0} / WARN ${counts.WARN ?? 0} / FAIL ${counts.FAIL ?? 0}（共 ${report.length} 项）`);

const failures = report.filter((r) => r.status === 'FAIL');
if (failures.length) {
  console.log('\n需要处理：');
  failures.forEach((r) => console.log(`  - ${r.check}: ${r.detail}`));
} else {
  console.log('\n所有硬检查项通过。');
}

// 硬要求：本案例只报告，进程退出码始终 0（除非自身崩溃）
console.log('\n[OK] smoke-check 完成（只报告不阻断，exit 0）');
process.exit(0);
