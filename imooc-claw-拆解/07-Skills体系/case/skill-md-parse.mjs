// 07 Skills体系 / 演示：SKILL.md frontmatter 解析 → 注册 → 注入 systemPrompt 片段
// 运行：node case/skill-md-parse.mjs
// 对应 source/apps/api/src/skills/skills.service.ts：parseSkillDocument(424-443)、extractFrontmatter(445-452)、
//      extractSkillContent(454-461)、readFrontmatterValue(463-494)、extractBodySummary(496-500)；
//      source/packages/agent-core/src/readConfig.ts：extractSkillContent(49-56)、isSkillEnabled(58-76)、
//      readSelectedSkillContents(78-114)（以上三项均在 readConfig.ts）；
//      注入点 source/packages/agent-core/src/index.ts：buildSystemPrompt(204-221)
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 复刻 extractFrontmatter（skills.service.ts:445-452）：取 --- 之间的第一段
function extractFrontmatter(document) {
  if (!document.startsWith('---')) return '';
  const sections = document.split(/^---\s*$/m);
  return sections[1]?.trim() ?? '';
}

// ── 复刻 extractSkillContent（454-461）：丢掉 frontmatter，返回正文
function extractSkillContent(document) {
  if (!document.startsWith('---')) return document.trim();
  const sections = document.split(/^---\s*$/m);
  return sections.slice(2).join('---').trim();
}

// ── 复刻 readFrontmatterValue（463-494）：支持单行、带引号、以及 > / | 块标量
function readFrontmatterValue(frontmatter, key) {
  if (!frontmatter) return null;
  const lines = frontmatter.split(/\r?\n/);
  for (let index = 0; index < lines.length; index += 1) {
    const match = lines[index].match(/^([A-Za-z0-9_-]+)\s*:\s*(.*)$/);
    if (!match || match[1] !== key) continue;

    const rawValue = match[2].trim();
    if (rawValue === '>' || rawValue === '|') {
      const blockLines = [];
      for (let blockIndex = index + 1; blockIndex < lines.length; blockIndex += 1) {
        const line = lines[blockIndex];
        if (!line.startsWith(' ') && !line.startsWith('\t')) break;
        blockLines.push(line.trim());
        index = blockIndex;
      }
      return blockLines.join(rawValue === '>' ? ' ' : '\n').trim();
    }
    return rawValue.replace(/^['"]|['"]$/g, '').trim();
  }
  return null;
}

// ── 复刻 extractBodySummary（496-500）：正文里第一行非空且非标题
function extractBodySummary(content) {
  return (
    content
      .split(/\r?\n/)
      .map((line) => line.trim())
      .find((line) => line && !line.startsWith('#')) ?? ''
  );
}

// ── 复刻 parseSkillDocument（424-443）：name 缺失时用目录名兜底，description 缺失时用正文摘要
function parseSkillDocument(fallbackName, document) {
  const trimmed = document.trim();
  const content = extractSkillContent(trimmed);
  const frontmatter = this_extract(trimmed);
  const name = readString(readFrontmatterValue(frontmatter, 'name')) ?? fallbackName;
  const description = readString(readFrontmatterValue(frontmatter, 'description')) ?? extractBodySummary(content);
  return { name, description, content };

  function this_extract(doc) {
    return extractFrontmatter(doc);
  }
  function readString(v) {
    if (typeof v !== 'string') return null;
    const n = v.trim();
    return n ? n : null;
  }
}

// ── 复刻 isSkillEnabled（readConfig.ts:58-76）：active/enabled 多形态归一
function isSkillEnabled(value) {
  if (!value) return false;
  if (value.active === 0 || value.active === false) return false;
  if (value.active === 1 || value.active === true) return true;
  if (value.enabled === false) return false;
  return true;
}

// ── 复刻 buildSystemPrompt 的 skill 拼接段（index.ts:204-221）
function buildSystemPrompt(basePrompt, selectedSkills) {
  const guardrail = '你运行在一个虚拟沙箱文件系统中。';
  if (selectedSkills.length === 0) {
    return [basePrompt.trim(), guardrail].filter(Boolean).join('\n\n');
  }
  const skillPrompt = selectedSkills
    .map(({ name, content }) => `## Skill: ${name}\n${content.trim()}`)
    .join('\n\n');
  return [
    basePrompt.trim(),
    guardrail,
    '以下是用户本次对话显式启用的 Skills，请在回答时严格遵循其中相关流程与约束：',
    skillPrompt,
  ].join('\n\n');
}

// ══ 演示
const sandbox = fs.mkdtempSync(path.join(os.tmpdir(), 'imooc-claw-skill-'));
// 兜底清理：断言失败提前退出时也删掉临时目录，避免 %TEMP% 积残留
const __cleanup = () => { try { fs.rmSync(sandbox, { recursive: true, force: true }); } catch {} };
process.on('exit', __cleanup);
const skillsDir = path.join(sandbox, '.imooc_claw', 'skills');

function writeSkill(dirName, content) {
  const dir = path.join(skillsDir, dirName);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, 'SKILL.md'), content, 'utf8');
  return dir;
}

console.log('=== 1. 标准 SKILL.md（带完整 frontmatter）===');
writeSkill(
  'code-reviewer',
  `---
name: code-reviewer
description: 按团队规范审查 TypeScript 代码
---
# 代码审查

先看命名，再看类型，最后看错误处理。
`,
);
const std = fs.readFileSync(path.join(skillsDir, 'code-reviewer', 'SKILL.md'), 'utf8');
const stdParsed = parseSkillDocument('code-reviewer', std);
console.log('name        =', stdParsed.name);
console.log('description =', stdParsed.description);
console.log('content 前 40 字符 =', JSON.stringify(stdParsed.content.slice(0, 40)));

assert(stdParsed.name === 'code-reviewer', '应解析出 name');
assert(stdParsed.description === '按团队规范审查 TypeScript 代码', '应解析出 description');
assert(!stdParsed.content.includes('name: code-reviewer'), '正文不应包含 frontmatter');

console.log('\n=== 2. 边界：没有 frontmatter ===');
const noFm = parseSkillDocument('plain-skill', '# 纯正文\n\n没有任何 frontmatter。\n');
console.log('name        =', noFm.name, '(兜底：目录名)');
console.log('description =', noFm.description, '(兜底：正文第一行非标题行)');
assert(noFm.name === 'plain-skill', '无 name 时应回退到目录名');
assert(noFm.description === '没有任何 frontmatter。', '无 description 时应回退到正文摘要');

console.log('\n=== 3. 边界：字段为空 ===');
const emptyField = parseSkillDocument('empty-name', '---\nname: ""\ndescription:   \n---\n真实描述在正文里。\n');
console.log('name        =', emptyField.name, '(空字符串 → 落回目录名)');
console.log('description =', emptyField.description, '(空白 → 落回正文摘要)');
assert(emptyField.name === 'empty-name', 'name 为空串应回退目录名');
assert(emptyField.description === '真实描述在正文里。', 'description 为空白应回退正文摘要');

console.log('\n=== 4. 块标量（> 折行 / | 保留换行）===');
const folded = parseSkillDocument('folded', '---\ndescription: >\n  第一行\n  第二行\n---\n正文\n');
const literal = parseSkillDocument('literal', '---\ndescription: |\n  第一行\n  第二行\n---\n正文\n');
console.log('> 折行结果 =', JSON.stringify(folded.description));
console.log('| 保留结果 =', JSON.stringify(literal.description));
assert(folded.description === '第一行 第二行', '> 应把多行折成一行空格分隔');
assert(literal.description === '第一行\n第二行', '| 应保留换行');

console.log('\n=== 5. 引号与大小写键 ===');
const quoted = parseSkillDocument('quoted', '---\nname: "带引号的名字"\ndescription: \'single-quoted\'\n---\n正文\n');
console.log('name        =', quoted.name);
console.log('description =', quoted.description);
assert(quoted.name === '带引号的名字', '双引号应被剥掉');
assert(quoted.description === 'single-quoted', '单引号应被剥掉');

console.log('\n=== 6. 启停规则 isSkillEnabled ===');
const cases = [
  [{ active: 1 }, true],
  [{ active: 0 }, false],
  [{ active: true }, true],
  [{ active: false }, false],
  [{ enabled: false }, false],
  [{}, true],
  [undefined, false],
];
for (const [value, expect] of cases) {
  const got = isSkillEnabled(value);
  console.log(`${String(JSON.stringify(value) ?? 'undefined').padEnd(22)} → ${got}`);
  assert(got === expect, `${JSON.stringify(value)} 应为 ${expect}`);
}

console.log('\n=== 7. 注册表：把配置里的 skills 与磁盘目录对齐 ===');
const rootConfig = {
  skills: {
    'code-reviewer': { active: 1, source: 'skills.sh', installCommand: 'npx skills add ...', installedAt: '2026-11-29T00:00:00Z' },
    'plain-skill': { active: 0 },
    ghost: { active: 1 }, // 配置里有，磁盘上没有 SKILL.md
  },
};

function readSelectedSkillContents(skillNames, config) {
  if (!Array.isArray(skillNames) || skillNames.length === 0) return [];
  const skillsConfig = config.skills ?? {};
  return skillNames
    .map((n) => n.trim())
    .filter(Boolean)
    .filter((n) => isSkillEnabled(skillsConfig[n]))
    .map((n) => {
      const skillPath = path.join(skillsDir, n, 'SKILL.md');
      if (!fs.existsSync(skillPath)) return null;
      return { name: n, content: extractSkillContent(fs.readFileSync(skillPath, 'utf8')) };
    })
    .filter(Boolean);
}

const requested = ['code-reviewer', 'plain-skill', 'ghost'];
const selected = readSelectedSkillContents(requested, rootConfig);
console.log('请求 =', requested);
console.log('生效 =', selected.map((s) => s.name));
assert(selected.length === 1, '只有 code-reviewer 同时满足「已启用」与「文件存在」');
assert(selected[0].name === 'code-reviewer', 'plain-skill 被停用、ghost 无文件，都应被过滤');

console.log('\n=== 8. 注入 systemPrompt ===');
const promptWith = buildSystemPrompt('你是一个代码助手。', selected);
console.log(promptWith);
console.log('\n--- 空选择时 ---');
const promptWithout = buildSystemPrompt('你是一个代码助手。', readSelectedSkillContents([], rootConfig));
console.log(promptWithout);

assert(promptWith.includes('## Skill: code-reviewer'), '启用后应拼出 Skill 段');
assert(promptWith.includes('先看命名，再看类型'), 'Skill 正文应被完整注入');
assert(!promptWith.includes('frontmatter'), '注入的正文不应含 frontmatter 键名');
assert(!promptWithout.includes('## Skill:'), '没有选中 skill 时不应出现 Skill 段');

console.log('\n=== 9. 多 skill 合并 ===');
writeSkill('tester', '---\nname: tester\ndescription: 写测试\n---\n先写失败用例。\n');
const multi = readSelectedSkillContents(['code-reviewer', 'tester'], { skills: { 'code-reviewer': { active: 1 }, tester: { active: 1 } } });
const multiPrompt = buildSystemPrompt('你是一个代码助手。', multi);
console.log(multiPrompt);
console.log('\n合并后 Skill 段数 =', (multiPrompt.match(/^## Skill: /gm) ?? []).length);
assert(multi.length === 2, '应同时选中两个 skill');
assert((multiPrompt.match(/^## Skill: /gm) ?? []).length === 2, '两个 skill 应各占一段、用空行分隔');

fs.rmSync(sandbox, { recursive: true, force: true });
console.log('\n[OK] skill-md-parse 全部断言通过（沙盒已清理）');
