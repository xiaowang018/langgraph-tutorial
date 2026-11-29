#!/usr/bin/env node
// ImoocClaw 拆解 · 结构与运行一致性自检
// 运行：node tools/verify.mjs [--no-run] [--write-baseline] [--verbose]
// 退出码：全部通过 0，否则 1
//
// 对应《00-总纲.md》第六节 8 条验收标准。设计约束：
// 1. 只用 Node 内置模块，不装依赖；
// 2. 子进程一律「重定向到临时文件」而不是 pipe —— 本机 DSH 沙箱下
//    child_process 默认 stdio:'pipe' 会 EPERM（jest fork 失败同因）；
// 3. 不读、不改 source/ 的任何文件内容（只做 sha256 比对）。

import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');           // imooc-claw-拆解/
const REPO = path.resolve(ROOT, '..');           // 仓库根
const SRC = path.join(ROOT, 'source');           // 只读副本
const TMP = path.join(ROOT, '.tools');           // 临时/基线，已 gitignore
const BASELINE = path.join(HERE, 'source-baseline.json');

const ARGS = new Set(process.argv.slice(2));
const NO_RUN = ARGS.has('--no-run');
const WRITE_BASELINE = ARGS.has('--write-baseline');
const VERBOSE = ARGS.has('--verbose');

// ---------- 冻结清单（来自总纲第三节 / 第九节） ----------
const CHAPTERS = [
  { no: '01', title: '仓库骨架与配置中心', cases: ['parse-workspace.mjs', 'config-file.mjs'] },
  { no: '02', title: 'agent-core-入口', cases: ['create-agent-flow.mjs'] },
  { no: '03', title: '模型接入层', cases: ['init-stream-model.mjs'] },
  { no: '04', title: '记忆持久化', cases: ['filesaver-demo.mjs'] },
  { no: '05', title: '流式编排协议', cases: ['stream-events-protocol.mjs'] },
  { no: '06', title: 'CRUD四件套', cases: ['mini-crud.mjs'] },
  { no: '07', title: 'Skills体系', cases: ['skill-md-parse.mjs'] },
  { no: '08', title: '工具与沙箱', cases: ['sandbox-path.mjs'] },
  { no: '09', title: '附件与多模态', cases: ['attachment-flow.mjs'] },
  { no: '10', title: '前端对话页', cases: ['chatbot-stream-parse.mjs'] },
  { no: '11', title: '前端配置页', cases: ['config-service-mock.mjs'] },
  { no: '12', title: '跑通与验收', cases: ['smoke-check.mjs'] },
];

// 总纲第四节 8 个固定小节（顺序即判定顺序）
const SECTIONS = [
  '本章目标',
  '模块在系统中的位置',
  '源码位置',
  '关键流程',
  '案例代码',
  '逐段讲解',
  '踩坑与注意',
  '本章验收',
];

// ---------- 基础工具 ----------
const exists = (p) => fs.existsSync(p);
const isDir = (p) => exists(p) && fs.statSync(p).isDirectory();
const readText = (p) => fs.readFileSync(p, 'utf8');
const rel = (p) => path.relative(ROOT, p).split(path.sep).join('/');

function walkFiles(dir, out = [], skipDirNames = new Set()) {
  if (!isDir(dir)) return out;
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      if (skipDirNames.has(ent.name)) continue;
      walkFiles(p, out, skipDirNames);
    } else if (ent.isFile()) {
      out.push(p);
    }
  }
  return out;
}

function sha256File(p) {
  const h = crypto.createHash('sha256');
  h.update(fs.readFileSync(p));
  return h.digest('hex');
}

// 在沙箱下安全的子进程执行：stdout/stderr 写临时文件，不建 pipe
function runProcess(cmd, argv, cwd, timeoutMs = 120000) {
  fs.mkdirSync(TMP, { recursive: true });
  const stamp = `${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const outPath = path.join(TMP, `verify-${stamp}.out`);
  const errPath = path.join(TMP, `verify-${stamp}.err`);
  const outFd = fs.openSync(outPath, 'w');
  const errFd = fs.openSync(errPath, 'w');
  const t0 = Date.now();
  let res;
  try {
    res = spawnSync(cmd, argv, {
      cwd,
      stdio: ['ignore', outFd, errFd],
      timeout: timeoutMs,
      windowsHide: true,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    });
  } finally {
    fs.closeSync(outFd);
    fs.closeSync(errFd);
  }
  const ms = Date.now() - t0;
  const read = (p) => (exists(p) ? fs.readFileSync(p, 'utf8') : '');
  const out = { status: res.status, signal: res.signal, error: res.error, ms, stdout: read(outPath), stderr: read(errPath) };
  for (const p of [outPath, errPath]) {
    try { fs.unlinkSync(p); } catch { /* 忽略 */ }
  }
  return out;
}

// CJK 显示宽度，用于表格对齐
function dw(s) {
  let w = 0;
  for (const ch of String(s)) {
    const c = ch.codePointAt(0);
    const wide =
      (c >= 0x1100 && c <= 0x115f) || c === 0x2329 || c === 0x232a ||
      (c >= 0x2e80 && c <= 0xa4cf && c !== 0x303f) ||
      (c >= 0xac00 && c <= 0xd7a3) || (c >= 0xf900 && c <= 0xfaff) ||
      (c >= 0xfe30 && c <= 0xfe6f) || (c >= 0xff00 && c <= 0xff60) ||
      (c >= 0xffe0 && c <= 0xffe6) || (c >= 0x20000 && c <= 0x3fffd);
    w += wide ? 2 : 1;
  }
  return w;
}
const pad = (s, n) => s + ' '.repeat(Math.max(0, n - dw(s)));
const trunc = (s, n) => {
  s = String(s).replace(/\s+/g, ' ').trim();
  return dw(s) <= n ? s : s.slice(0, n) + '…';
};

// ---------- 检查项 1：12 个章节目录 ----------
function checkChapters() {
  const details = [];
  const warns = [];
  if (!isDir(ROOT)) return { pass: false, details: [`根目录不存在：${ROOT}`], warns };

  const dirs = fs.readdirSync(ROOT, { withFileTypes: true })
    .filter((e) => e.isDirectory() && /^\d{2}-/.test(e.name))
    .map((e) => e.name);

  const norm = (s) => s.replace(/[\s\-_]/g, '').toLowerCase();
  const found = new Map();
  for (const ch of CHAPTERS) {
    if (dirs.includes(`${ch.no}-${ch.title}`)) {
      found.set(ch.no, { name: `${ch.no}-${ch.title}`, exact: true });
      continue;
    }
    const cands = dirs.filter((d) => d.startsWith(`${ch.no}-`));
    const hit = cands.find((d) => norm(d.slice(3)) === norm(ch.title));
    if (hit) {
      found.set(ch.no, { name: hit, exact: false });
      warns.push(`${hit} 命名与总纲不完全一致，建议 ${ch.no}-${ch.title}`);
    } else {
      found.set(ch.no, null);
      details.push(`缺少章节目录：${ch.no}-${ch.title}${cands.length ? `（现有：${cands.join('、')}）` : ''}`);
    }
  }
  const extra = dirs.filter((d) => !CHAPTERS.some((c) => d.startsWith(`${c.no}-`)));
  for (const d of extra) warns.push(`多余目录：${d}`);
  return { pass: details.length === 0, details, warns };
}

// ---------- 检查项 2：每章 README 的 8 个小节 ----------
function normHeading(h) {
  let s = h.replace(/^#{1,6}\s*/, '').trim();
  s = s.replace(/^第\s*\d+\s*节\s*/, '');
  s = s.replace(/^[（(]?\s*\d+\s*[)）.、]\s*/, '');
  s = s.replace(/^[一二三四五六七八九十]+\s*[、.]\s*/, '');
  s = s.replace(/[*_`]/g, '');
  return s.trim();
}

function checkReadmes(dirs) {
  const details = [];
  const warns = [];
  const readmeOf = (ch) => {
    const d = dirs.get(ch.no);
    return d ? path.join(ROOT, d.name, 'README.md') : null;
  };
  for (const ch of CHAPTERS) {
    const p = readmeOf(ch);
    if (!p) { details.push(`${ch.no}：章节目录缺失，README 无从检查`); continue; }
    if (!exists(p)) { details.push(`${rel(p)} 不存在`); continue; }
    const raw = readText(p);
    if (/PENDING:case-output/.test(raw)) {
      warns.push(`${rel(p)} 第 5 节仍是 PENDING 占位（需补真实 stdout）`);
    }
    const lines = raw.split(/\r?\n/);
    const heads = [];
    lines.forEach((line, i) => {
      if (/^#{1,6}\s+\S/.test(line)) heads.push({ i, text: normHeading(line) });
    });
    const hits = SECTIONS.map((sec) => {
      const idx = heads.findIndex((h) => h.text.startsWith(sec));
      return idx >= 0 ? { sec, idx, line: heads[idx].i + 1 } : { sec, idx: -1 };
    });
    const missing = hits.filter((h) => h.idx < 0).map((h) => h.sec);
    if (missing.length) {
      details.push(`${rel(p)} 缺小节：${missing.join('、')}`);
      continue;
    }
    // 顺序必须递增
    const order = hits.map((h) => h.idx);
    const bad = [];
    for (let i = 1; i < order.length; i++) {
      if (order[i] < order[i - 1]) bad.push(`${SECTIONS[i]}(第 ${hits[i].line} 行)`);
    }
    if (bad.length) details.push(`${rel(p)} 小节顺序错：${bad.join('、')}`);
    const empty = hits.filter((h) => {
      const start = h.line; // 1-based 标题行
      const next = hits.map((x) => x.line).filter((l) => l > start).sort((a, b) => a - b)[0] ?? lines.length + 1;
      return lines.slice(start, next - 1).join('').trim().length < 20;
    }).map((h) => h.sec);
    if (empty.length) warns.push(`${rel(p)} 疑似空小节：${empty.join('、')}`);
  }
  return { pass: details.length === 0, details, warns };
}

// ---------- 检查项 3：case 文件存在 + 头 3 行注释 ----------
function checkCaseFiles(dirs) {
  const details = [];
  const warns = [];
  for (const ch of CHAPTERS) {
    const d = dirs.get(ch.no);
    if (!d) { details.push(`${ch.no}：章节目录缺失，case/ 无从检查`); continue; }
    const caseDir = path.join(ROOT, d.name, 'case');
    if (!isDir(caseDir)) { details.push(`${d.name}/case/ 不存在`); continue; }
    const present = fs.readdirSync(caseDir).filter((f) => f.endsWith('.mjs'));
    for (const want of ch.cases) {
      const p = path.join(caseDir, want);
      if (!exists(p)) { details.push(`缺少案例：${d.name}/case/${want}`); continue; }
      const text = readText(p);
      const head = text.split(/\r?\n/).slice(0, 3);
      const badLine = head.findIndex((l, i) => l.trim() === '' && i < 3) ;
      const notComment = head.filter((l) => !l.trim().startsWith('//')).length;
      if (head.length < 3 || notComment > 0 || badLine >= 0) {
        details.push(`${d.name}/case/${want} 头 3 行不是完整注释（实际：${head.map((l) => trunc(l, 24)).join(' | ')}）`);
      }
      // 软检查：注释里应写明「对应 source/... 的第几行/哪个函数」
      if (!/source\/[A-Za-z0-9_./-]+\.(?:ts|tsx|js|mjs)/.test(text)) {
        warns.push(`${d.name}/case/${want} 缺「对应 source/...」溯源注释`);
      }
    }
    const extra = present.filter((f) => !ch.cases.includes(f));
    for (const f of extra) warns.push(`${d.name}/case/${f} 不在冻结清单内`);
  }
  return { pass: details.length === 0, details, warns };
}

// ---------- 检查项 4：逐条实跑 ----------
function checkRun(dirs) {
  const details = [];
  const warns = [];
  const rows = [];
  if (NO_RUN) return { pass: true, skipped: true, details: ['--no-run：跳过实跑'], warns, rows };

  for (const ch of CHAPTERS) {
    const d = dirs.get(ch.no);
    if (!d) continue;
    const caseDir = path.join(ROOT, d.name, 'case');
    for (const f of ch.cases) {
      const p = path.join(caseDir, f);
      if (!exists(p)) continue;
      const r = runProcess(process.execPath, [p], path.dirname(caseDir), 120000);
      const out = r.stdout.trim();
      const ok = r.status === 0 && out.length > 0;
      const first = out.split(/\r?\n/).find((l) => l.trim()) || '';
      const errTail = r.stderr.trim().split(/\r?\n/).slice(-3).join(' ⏎ ');
      rows.push({ ch: ch.no, file: `${d.name}/case/${f}`, ok, ms: r.ms, first });
      if (!ok) {
        const why = r.error
          ? `spawn 失败：${r.error.code || r.error.message}`
          : r.signal
            ? `被信号终止：${r.signal}（超时或崩溃）`
            : r.status !== 0
              ? `退出码 ${r.status}`
              : 'stdout 为空';
        details.push(`${d.name}/case/${f} → ${why}${errTail ? `｜stderr: ${trunc(errTail, 160)}` : ''}`);
      } else if (VERBOSE) {
        details.push(`OK ${d.name}/case/${f} (${r.ms}ms) → ${trunc(first, 70)}`);
      }
    }
  }
  const total = rows.length;
  const passed = rows.filter((r) => r.ok).length;
  const expected = CHAPTERS.reduce((n, c) => n + c.cases.length, 0);
  details.unshift(`实跑 ${total}/${expected} 条（已落地），通过 ${passed} 条${NO_RUN ? '' : `，耗时 ${rows.reduce((a, b) => a + b.ms, 0)}ms`}`);
  // 缺文件由检查 3 判定；这里只保证「已落地的每一条」都退出码 0 且 stdout 非空
  return { pass: details.slice(1).length === 0 && (NO_RUN || total > 0), details, warns, rows };
}

// ---------- 检查项 5：source/ 只读副本完整性 ----------
function checkSource() {
  const details = [];
  const warns = [];
  if (!isDir(SRC)) return { pass: false, details: ['source/ 不存在'], warns };

  const files = walkFiles(SRC, [], new Set(['node_modules'])).map(rel).sort();
  const current = new Map(files.map((f) => [f, sha256File(path.join(ROOT, f))]));

  if (WRITE_BASELINE) {
    const payload = {
      note: 'source/ 只读副本基线（不含 node_modules）。任何改动都应视为不合格。',
      generatedAt: new Date().toISOString(),
      root: 'source',
      exclude: ['**/node_modules/**'],
      count: current.size,
      files: Object.fromEntries([...current.entries()].sort(([a], [b]) => a.localeCompare(b))),
    };
    fs.writeFileSync(BASELINE, JSON.stringify(payload, null, 2) + '\n', 'utf8');
    details.push(`已写入基线 ${rel(BASELINE)}（${current.size} 个文件）`);
  }

  if (!exists(BASELINE)) {
    details.push(`缺少基线 ${rel(BASELINE)}，先运行：node tools/verify.mjs --write-baseline`);
  } else {
    let base;
    try {
      base = JSON.parse(readText(BASELINE));
    } catch (e) {
      details.push(`基线文件损坏：${e.message}`);
      base = null;
    }
    if (base) {
      const b = base.files || {};
      const changed = [], added = [], removed = [];
      for (const [f, h] of current) {
        if (!(f in b)) added.push(f);
        else if (b[f] !== h) changed.push(f);
      }
      for (const f of Object.keys(b)) if (!current.has(f)) removed.push(f);
      if (changed.length) details.push(`被改动 ${changed.length} 个：${changed.slice(0, 8).join('、')}${changed.length > 8 ? '…' : ''}`);
      if (added.length) details.push(`新增 ${added.length} 个：${added.slice(0, 8).join('、')}${added.length > 8 ? '…' : ''}`);
      if (removed.length) details.push(`被删除 ${removed.length} 个：${removed.slice(0, 8).join('、')}${removed.length > 8 ? '…' : ''}`);
      if (!changed.length && !added.length && !removed.length) {
        details.push(`sha256 比对一致：${current.size} 个文件（基线 ${base.generatedAt || '未知时间'}）`);
      }
    }
  }

  // 必须被 .gitignore 忽略，避免 source/ 被误提交
  const g = runProcess('git', ['check-ignore', '-q', 'imooc-claw-拆解/source/package.json'], REPO, 20000);
  if (g.error) warns.push(`git 不可用，跳过忽略检查：${g.error.code || g.error.message}`);
  else if (g.status === 0) details.push('source/ 已被 .gitignore 忽略（不可误提交）');
  else details.push('source/ 未被 .gitignore 忽略 —— 有误提交风险，请在仓库根 .gitignore 补 /imooc-claw-拆解/source/');

  const hardFail = details.some((d) => /被改动|新增 |被删除|缺少基线|不存在|未被/.test(d));
  return { pass: !hardFail, details, warns };
}

// ---------- 检查项 6：文档引用的源码路径真实存在 ----------
const EXT_RE = /\.(ts|tsx|js|jsx|mjs|cjs|json|md|yaml|yml|css|less|scss|env|txt)$/i;

function extractPathTokens(md) {
  const out = [];
  let inFence = false;
  md.split(/\r?\n/).forEach((line, lineNo) => {
    if (/^\s*(```|~~~)/.test(line)) { inFence = !inFence; return; }
    if (inFence) return;
    const re = /`([^`\n]+)`/g;
    let m;
    while ((m = re.exec(line))) {
      let tok = m[1].trim();
      tok = tok.replace(/[，。；、）)]+$/, '').replace(/:\d+(-\d+)?$/, '');
      if (!tok.includes('/')) continue;
      if (/[\s<>{}*…]/.test(tok)) continue;
      if (/\.\.\./.test(tok)) continue; // 省略写法，如 12-.../case/xxx.mjs
      if (tok.includes('://') || tok.includes('~')) continue;
      if (/^(node:|npm|pnpm|git|https?)/.test(tok)) continue;
      if (!/^[A-Za-z0-9_./\\-]+$/.test(tok)) continue;
      if (/(^|\/)\.\.?(\/|$)/.test(tok)) continue;
      // 家目录配置（.imooc_claw/imooc_claw.json）与编译产物（dist/）不是源码树路径
      if (tok.startsWith('.')) continue;
      if (/^(dist|node_modules|build|coverage|out)\//i.test(tok)) continue;
      const isDirTok = tok.endsWith('/');
      const clean = tok.replace(/\/+$/, '');
      if (!isDirTok && !EXT_RE.test(clean)) continue;
      out.push({ token: tok, lineNo: lineNo + 1 });
    }
  });
  return out;
}

// source/ 下全部文件（除 node_modules），用于「简写路径」后缀匹配
let SRC_FILES = null;
function sourceFiles() {
  if (SRC_FILES) return SRC_FILES;
  SRC_FILES = walkFiles(SRC, [], new Set(['node_modules']))
    .map((p) => path.relative(SRC, p).split(path.sep).join('/'));
  return SRC_FILES;
}

// 返回 null 表示不存在；返回 true 表示单段裸名（case/、dist/ 这类约定写法）不判定
function resolveToken(tok, chapterDir) {
  const clean = tok.replace(/\/+$/, '').replace(/\\/g, '/');
  // 只有一段（如 case/、dist/）属泛化写法，真实目录由检查 1/3 覆盖
  if (!clean.includes('/')) return true;

  const cands = [];
  if (clean.startsWith('imooc-claw-拆解/')) cands.push(path.join(ROOT, clean.slice('imooc-claw-拆解/'.length)));
  cands.push(path.join(ROOT, clean), path.join(SRC, clean), path.join(chapterDir, clean), path.join(REPO, clean));
  const hit = cands.find((p) => exists(p));
  if (hit) return hit;

  // 简写：chatbot/index.tsx 这类省略了 source/apps/webui/src/pages/ 前缀的引用
  const suffix = '/' + clean.toLowerCase();
  const suffixHit = sourceFiles().find((f) => f.toLowerCase().endsWith(suffix));
  return suffixHit ? suffixHit : null;
}

function checkDocPaths(dirs) {
  const details = [];
  const warns = [];
  const docs = [{ label: '00-总纲.md', p: path.join(ROOT, '00-总纲.md'), dir: ROOT }];
  const rootReadme = path.join(ROOT, 'README.md');
  if (exists(rootReadme)) docs.push({ label: 'README.md', p: rootReadme, dir: ROOT });
  for (const ch of CHAPTERS) {
    const d = dirs.get(ch.no);
    if (!d) continue;
    const p = path.join(ROOT, d.name, 'README.md');
    if (exists(p)) docs.push({ label: `${d.name}/README.md`, p, dir: path.join(ROOT, d.name) });
  }
  let totalTokens = 0;
  let badTotal = 0;
  for (const doc of docs) {
    const tokens = extractPathTokens(readText(doc.p));
    totalTokens += tokens.length;
    const bad = [];
    for (const t of tokens) {
      if (!resolveToken(t.token, doc.dir)) bad.push(`${t.token}（第 ${t.lineNo} 行）`);
    }
    badTotal += bad.length;
    if (bad.length) details.push(`${doc.label}：${bad.length} 条路径不存在 → ${bad.slice(0, 6).join('、')}${bad.length > 6 ? '…' : ''}`);
    else if (VERBOSE) details.push(`${doc.label}：${tokens.length} 条路径全部命中`);
  }
  if (!docs.length) details.push('没有任何 README 可检查');
  else if (!badTotal) details.push(`共 ${totalTokens} 条路径引用全部命中（${docs.length} 个文档）`);
  return { pass: docs.length > 0 && badTotal === 0, details, warns };
}

// ---------- 检查项 7：密钥扫描 ----------
const SECRET_PATTERNS = [
  { name: 'sk- 密钥', re: /sk-[A-Za-z0-9_-]{16,}/g },
  { name: '阿里云 AK', re: /\bLTAI[A-Za-z0-9]{12,}\b/g },
  { name: 'AWS AK', re: /\bAKIA[A-Z0-9]{16}\b/g },
  { name: 'Bearer token', re: /Bearer\s+[A-Za-z0-9._-]{24,}/g },
  { name: 'key=明文', re: /\b(api[_-]?key|app[_-]?key|secret[_-]?key|access[_-]?key|client[_-]?secret|token|password|passwd)\s*[:=]\s*["'`]([^"'`\s]{12,})["'`]/gi },
];
const SECRET_PLACEHOLDER = /^(?:your|YOUR|\$\{|\$env|process\.env|<|\*{3,}|x{3,}|\.{3}|placeholder|change_?me)/i;
// 测试夹具标注语：命中行或上下两行出现，且值不符合真实密钥形态时，不计泄露
const FIXTURE_MARKERS = /no[-_]such|invalid|unknown|placeholder|demo|fixture|not[-_]real|dummy|fake|redacted|sample[-_]?token|bad[-_]?token/i;

// 值是否符合真实密钥形态（sk- / 云厂商 AK / Bearer / 32 位以上高熵串）
function looksLikeRealSecret(sample, val) {
  if (/sk-[A-Za-z0-9_-]{16,}/.test(sample)) return true;
  if (/\b(?:LTAI|AKIA|ASIA)[A-Za-z0-9]{8,}\b/.test(sample)) return true;
  if (/Bearer\s+[A-Za-z0-9._-]{24,}/.test(sample)) return true;
  const v = (val || '').trim();
  if (v.length >= 32 && /[a-z]/.test(v) && /[A-Z0-9]/.test(v) && !/[\s-]/.test(v)) return true;
  return false;
}

function secretHits(text) {
  const hits = [];
  const skipped = [];
  const lines = text.split(/\r?\n/);
  for (const { name, re } of SECRET_PATTERNS) {
    const flags = re.flags.includes('g') ? re.flags : re.flags + 'g';
    const rx = new RegExp(re.source, flags);
    lines.forEach((line, i) => {
      rx.lastIndex = 0;
      let m;
      while ((m = rx.exec(line))) {
        const sample = m[0];
        const val = m[2] || '';
        if (SECRET_PLACEHOLDER.test(val)) continue;
        if (/^[A-Z][A-Z0-9_]{5,}$/.test(val)) continue; // 环境变量名，如 DASHSCOPE_API_KEY
        if (/process\.env|os\.environ|\$env:|DSH_SECRET/i.test(sample)) continue;
        // 命中行上下两行的上下文，用于识别测试夹具
        const ctx = [lines[i - 2], lines[i - 1], line, lines[i + 1], lines[i + 2]]
          .filter((x) => x !== undefined).join('\n');
        if (/placeholder|not-real|dummy|fake|example|redacted|\*{3,}|xxxx/i.test(sample)) {
          skipped.push(`${name}@L${i + 1}`);
          continue;
        }
        if (!looksLikeRealSecret(sample, val) && FIXTURE_MARKERS.test(ctx)) {
          skipped.push(`${name}@L${i + 1}`);
          continue;
        }
        hits.push({ name, line: i + 1, sample: trunc(sample, 60) });
      }
    });
  }
  return { hits, skipped };
}

function checkSecrets(dirs) {
  const details = [];
  const warns = [];
  const files = [];
  const addIf = (p) => { if (exists(p) && fs.statSync(p).isFile()) files.push(p); };
  addIf(path.join(ROOT, '00-总纲.md'));
  addIf(path.join(ROOT, 'README.md'));
  for (const ch of CHAPTERS) {
    const d = dirs.get(ch.no);
    if (!d) continue;
    addIf(path.join(ROOT, d.name, 'README.md'));
    const caseDir = path.join(ROOT, d.name, 'case');
    if (isDir(caseDir)) for (const f of fs.readdirSync(caseDir)) if (f.endsWith('.mjs')) addIf(path.join(caseDir, f));
  }
  for (const f of fs.readdirSync(HERE)) if (f.endsWith('.mjs')) addIf(path.join(HERE, f));

  let totalHits = 0;
  let totalSkipped = 0;
  const skippedInfo = [];
  for (const p of files) {
    const { hits, skipped } = secretHits(readText(p));
    totalHits += hits.length;
    totalSkipped += skipped.length;
    for (const s of skipped) skippedInfo.push(`${rel(p)}:${s}`);
    if (hits.length) {
      details.push(`${rel(p)}：${hits.length} 处 → ${hits.slice(0, 3).map((h) => `${h.name}[L${h.line}:${h.sample}]`).join('、')}`);
    }
  }
  if (!totalHits) details.push(`扫描 ${files.length} 个文件，0 处命中（测试夹具白名单跳过 ${totalSkipped} 处）`);
  if (VERBOSE && skippedInfo.length) details.push(`白名单明细：${skippedInfo.join('、')}`);
  return { pass: totalHits === 0, details, warns };
}

// ---------- 检查项 8：拆解根 README 索引 ----------
function checkRootIndex() {
  const p = path.join(ROOT, 'README.md');
  const details = [];
  const warns = [];
  if (!exists(p)) return { pass: false, details: ['拆解根 README.md 不存在（文匠负责）'], warns };
  const text = readText(p);
  const lines = text.split(/\r?\n/);
  const missing = CHAPTERS.filter((ch) => {
    const numRe = new RegExp(`(^|[^0-9])${ch.no}([^0-9]|$)`);
    return !lines.some((l) => numRe.test(l) && (l.includes(ch.title) || l.includes(`-${ch.title}`) || l.includes('|')));
  }).map((ch) => `${ch.no}-${ch.title}`);
  if (missing.length) details.push(`索引缺章节：${missing.join('、')}`);
  const hasQuick = lines.some((l) => /^#{1,6}\s.*快速开始|^#{1,6}\s.*Quick\s*Start/i.test(l));
  if (!hasQuick) details.push('缺「快速开始」小节');
  if (!/node\s+case\//.test(text)) warns.push('快速开始里没看到 node case/xxx.mjs 命令');
  if (!details.length) details.push(`索引完整：12 章 + 快速开始（${lines.length} 行）`);
  return { pass: details.length === 1, details, warns };
}

// ---------- 检查项 9（软检查）：临时文件残留 ----------
// 只报告不阻断：探针脚本、临时文件、依赖目录、备份文件不得留在交付目录里。
const INFRA_DIRS = new Set(['source', '.tools', '.bin', '.corepack', '.npm-cache', 'agent-core-standalone']);
const RESIDUE_RULES = [
  { label: '探针/临时脚本', re: /^\.probe/ },
  { label: '临时脚本', re: /^\.force-rm\.mjs$/ },
  { label: '临时文件', re: /^tmp|\.tmp$/i },
  { label: '备份文件', re: /\.(bak|orig|swp)$/i },
  { label: '依赖目录', re: /^node_modules$/, dirOnly: true },
];

function checkResidue(dirs) {
  const hits = [];
  const scan = (dir, scope) => {
    if (!isDir(dir)) return;
    for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
      if (ent.isDirectory() && INFRA_DIRS.has(ent.name)) continue;
      for (const r of RESIDUE_RULES) {
        if (r.dirOnly && !ent.isDirectory()) continue;
        if (r.re.test(ent.name)) hits.push(`${scope}${ent.name}（${r.label}）`);
      }
    }
  };
  scan(ROOT, '');
  for (const ch of CHAPTERS) {
    const d = dirs.get(ch.no);
    if (!d) continue;
    const base = path.join(ROOT, d.name);
    scan(base, `${d.name}/`);
    scan(path.join(base, 'case'), `${d.name}/case/`);
  }
  if (hits.length) return { pass: true, softWarn: hits.length, details: hits, warns: [] };
  return { pass: true, softWarn: 0, details: ['根目录与各章目录无临时文件残留'], warns: [] };
}

// ---------- 检查项 10：文档与 case 的行号引用（tools/scan-line-refs.py） ----------
function findPython() {
  const cands = [
    process.env.PYTHON,
    path.join(REPO, '.venv', 'Scripts', 'python.exe'),
    path.join(REPO, '.venv', 'bin', 'python'),
  ].filter(Boolean);
  for (const c of cands) if (exists(c)) return c;
  for (const c of ['python', 'python3', 'py']) {
    const r = runProcess(c, ['--version'], REPO, 15000);
    if (!r.error && r.status === 0) return c;
  }
  return null;
}

function checkLineRefs() {
  const script = path.join(HERE, 'scan-line-refs.py');
  if (!exists(script)) return { pass: false, details: ['缺少 tools/scan-line-refs.py'], warns: [] };
  const py = findPython();
  if (!py) return { pass: false, details: ['找不到 python（试过 PYTHON、.venv、python/py）'], warns: [] };
  const r = runProcess(py, [script], REPO, 300000);
  const lines = `${r.stdout}\n${r.stderr}`.split(/\r?\n/).filter((l) => l.trim());
  const summary = lines.filter((l) => /^(case|README|简名|结果)\s*[:：]/.test(l)).join('；');
  const amb = Number((/简名\s*[:：]\s*必须改\s*(\d+)\s*处/.exec(r.stdout) || [])[1] || 0);
  if (r.status === 0) {
    return { pass: true, softWarn: amb, details: [summary || '行号引用核查通过'], warns: [] };
  }
  const bad = lines.filter((l) => /^\s{2}\S/.test(l)).slice(0, 6).join('；');
  return { pass: false, details: [`${summary || '行号引用核查失败'}${bad ? `；${bad}` : ''}`], warns: [] };
}

// ---------- 主流程 ----------
function main() {
  const t0 = Date.now();
  console.log('ImoocClaw 拆解 · 自检');
  console.log(`根目录 : ${ROOT}`);
  console.log(`模式   : ${NO_RUN ? '结构检查（--no-run）' : '结构 + 实跑'}${WRITE_BASELINE ? ' + 重写基线' : ''}`);
  console.log(`Node   : ${process.version} / ${process.platform}\n`);

  const dirs = new Map();
  if (isDir(ROOT)) {
    for (const ent of fs.readdirSync(ROOT, { withFileTypes: true })) {
      if (!ent.isDirectory()) continue;
      const m = /^(\d{2})-/.exec(ent.name);
      if (m) dirs.set(m[1], { name: ent.name });
    }
  }

  const timed = (id, name, fn) => {
    const s = Date.now();
    const r = fn();
    return { id, name, ms: Date.now() - s, ...r };
  };
  const checks = [];
  checks.push(timed(1, '12 个章节目录齐全', checkChapters));
  checks.push(timed(2, '每章 README 8 小节齐全', () => checkReadmes(dirs)));
  checks.push(timed(3, 'case 文件齐全且头 3 行注释', () => checkCaseFiles(dirs)));
  checks.push(timed(4, '每条案例实跑退出码 0', () => checkRun(dirs)));
  checks.push(timed(5, 'source/ 未被改动', checkSource));
  checks.push(timed(6, '文档源码路径真实存在', () => checkDocPaths(dirs)));
  checks.push(timed(7, '全文无密钥泄露', () => checkSecrets(dirs)));
  checks.push(timed(8, '拆解根 README 索引完整', checkRootIndex));
  checks.push(timed(9, '临时文件残留（软检查）', () => checkResidue(dirs)));
  checks.push(timed(10, '行号引用核查（case+README）', checkLineRefs));

  const wId = Math.max(dw('#'), ...checks.map((c) => dw(String(c.id))));
  const wName = Math.max(14, ...checks.map((c) => dw(c.name)));
  console.log(`${pad('#', wId)}  ${pad('检查项', wName)}  结果   明细`);
  console.log(`${'-'.repeat(wId)}  ${'-'.repeat(wName)}  ----   ----`);
  for (const c of checks) {
    const verdict = c.softWarn ? 'WARN' : (c.pass ? (c.skipped ? 'SKIP' : 'PASS') : 'FAIL');
    const detail = (c.details?.[0] || '').replace(/^OK /, '');
    console.log(`${pad(String(c.id), wId)}  ${pad(c.name, wName)}  ${pad(verdict, 4)}  ${trunc(detail, 90)}`);
  }

  const showAll = checks.some((c) => !c.pass) || VERBOSE;
  const warnCount = checks.reduce((n, c) => n + (c.warns?.length || 0), 0);
  if (showAll || warnCount) {
    console.log('\n明细');
    for (const c of checks) {
      for (const d of c.details || []) console.log(`  [${c.id}] ${d}`);
      for (const w of c.warns || []) console.log(`  [${c.id}] 警告: ${w}`);
    }
  }

  if (NO_RUN) {
    const cs = checks[3];
    if (cs.rows && cs.rows.length) {
      console.log('\n实跑清单（--no-run 未执行）');
      for (const r of cs.rows) console.log(`  - ${r.file}`);
    }
  }

  const failed = checks.filter((c) => !c.pass);
  const warns = warnCount;
  console.log(`\n总计：${checks.length - failed.length}/${checks.length} 通过，${failed.length} 失败，${warns} 条警告，耗时 ${((Date.now() - t0) / 1000).toFixed(2)}s`);
  console.log(`分项耗时：${checks.map((c) => `${c.id}=${(c.ms / 1000).toFixed(2)}s`).join('  ')}`);
  if (failed.length) console.log(`未通过：${failed.map((c) => `${c.id}.${c.name}`).join('；')}`);
  console.log(failed.length ? '结论：FAIL' : '结论：PASS');
  process.exit(failed.length ? 1 : 0);
}

main();