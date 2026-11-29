// 01 仓库骨架与配置中心 / 演示：复刻 config-file.service.ts 的读写 + 归一化 + tmp→rename 原子写
// 运行：node case/config-file.mjs
// 对应 source/apps/api/src/shared/config-file.service.ts：DEFAULT_ROOT_CONFIG(17-22)、normalizeRootConfig(73-89)、
//      writeConfig(58-67) 的 `${path}.${randomUUID()}.tmp` → rename、readConfig 的 ENOENT 兜底(48-55)
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomUUID } from 'node:crypto';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 源码里的默认根配置（config-file.service.ts:17-22）
const DEFAULT_ROOT_CONFIG = {
  agents: {},
  models: {},
  tools: {},
  skills: {},
};

// ── 复刻 ConfigFileService
class ConfigFileService {
  constructor(configPath) {
    this.configPath = configPath;
  }

  // 复刻 normalizeRootConfig(73-89)：四个区块不是纯对象时一律重置为 {}
  normalizeRootConfig(config) {
    const isPlainObject = (v) => typeof v === 'object' && v !== null && !Array.isArray(v);
    return {
      ...config,
      agents: isPlainObject(config.agents) ? config.agents : {},
      models: isPlainObject(config.models) ? config.models : {},
      tools: isPlainObject(config.tools) ? config.tools : {},
      skills: isPlainObject(config.skills) ? config.skills : {},
    };
  }

  // 复刻 readConfig(36-56)：文件缺失 → 写默认配置并返回
  async readConfig() {
    fs.mkdirSync(path.dirname(this.configPath), { recursive: true }); // ensureDirectoryExists
    try {
      const parsed = JSON.parse(await fs.promises.readFile(this.configPath, 'utf8'));
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        throw new Error('Root config must be a JSON object.');
      }
      return this.normalizeRootConfig(parsed);
    } catch (error) {
      if (error.code === 'ENOENT') {
        await this.writeConfig(DEFAULT_ROOT_CONFIG);
        return { ...DEFAULT_ROOT_CONFIG };
      }
      throw error;
    }
  }

  // 复刻 writeConfig(58-67)：写到临时文件再 rename，保证读者永远看不到半截 JSON
  async writeConfig(config) {
    fs.mkdirSync(path.dirname(this.configPath), { recursive: true });
    const normalized = this.normalizeRootConfig(config);
    const serialized = `${JSON.stringify(normalized, null, 2)}\n`;
    const tempPath = `${this.configPath}.${randomUUID()}.tmp`;
    await fs.promises.writeFile(tempPath, serialized, 'utf8');
    await fs.promises.rename(tempPath, this.configPath);
    return tempPath;
  }
}

// ── 在系统临时目录里建一个隔离沙盒，绝不碰用户真实 ~/.imooc_claw
const sandbox = fs.mkdtempSync(path.join(os.tmpdir(), 'imooc-claw-cfg-'));
// 兜底清理：断言失败提前退出时也删掉临时目录，避免 %TEMP% 积残留
const __cleanup = () => { try { fs.rmSync(sandbox, { recursive: true, force: true }); } catch {} };
process.on('exit', __cleanup);
const configPath = path.join(sandbox, '.imooc_claw', 'imooc_claw.json');
const svc = new ConfigFileService(configPath);

// 1) 文件不存在 → 自动生成默认配置
const first = await svc.readConfig();
console.log('=== 1. 首次读取（文件不存在）===');
console.log('文件已生成:', fs.existsSync(configPath));
console.log('内容:', JSON.stringify(first));

assert(fs.existsSync(configPath), '首次读取后应自动创建配置文件');
assert(JSON.stringify(first) === JSON.stringify(DEFAULT_ROOT_CONFIG), '首次读取应返回默认四个空区块');

// 2) 归一化：脏数据被就地修正
const dirty = { agents: 'not-an-object', models: null, tools: [1, 2], skills: { s1: { active: 1 } }, extra: 'keep-me' };
const normalized = svc.normalizeRootConfig(dirty);
console.log('\n=== 2. normalizeRootConfig 对脏数据的处理 ===');
console.log('输入:', JSON.stringify(dirty));
console.log('输出:', JSON.stringify(normalized));

assert(normalized.agents && typeof normalized.agents === 'object' && !Array.isArray(normalized.agents), 'agents 应被重置为对象');
assert(JSON.stringify(normalized.models) === '{}', 'models=null 应被重置为空对象');
assert(Array.isArray(dirty.tools) && JSON.stringify(normalized.tools) === '{}', '数组应被重置为空对象');
assert(JSON.stringify(normalized.skills) === '{"s1":{"active":1}}', '合法的 skills 应完整保留');
assert(normalized.extra === 'keep-me', '未知顶层键应原样保留（源码用 ...config 展开）');

// 3) 原子写：写完后临时文件不残留
const tmp = await svc.writeConfig({ ...first, agents: { TestAgent: { model: 'qwen-max' } } });
console.log('\n=== 3. 原子写 ===');
console.log('临时文件路径模式:', path.basename(tmp).replace(/[0-9a-f-]{36}/, '<uuid>'));
console.log('写入后临时文件是否残留:', fs.existsSync(tmp));
console.log('目标文件已存在:', fs.existsSync(configPath));

assert(!fs.existsSync(tmp), 'rename 之后 .tmp 文件不应残留');
const reread = await svc.readConfig();
assert(reread.agents.TestAgent.model === 'qwen-max', '重新读取应拿回刚写入的 agents.TestAgent');

// 4) 文件内容形态：2 空格缩进 + 末尾换行
const raw = fs.readFileSync(configPath, 'utf8');
console.log('\n=== 4. 落盘格式 ===');
console.log(raw.trimEnd());

assert(raw.endsWith('}\n'), '写出的文件应以 }\n 结尾（源码 `${JSON.stringify(normalized, null, 2)}\n`）');
assert(raw.includes('\n  "agents"'), '应为 2 空格缩进');

// 清理沙盒
fs.rmSync(sandbox, { recursive: true, force: true });
console.log('\n[OK] config-file 全部断言通过（沙盒已清理）');
