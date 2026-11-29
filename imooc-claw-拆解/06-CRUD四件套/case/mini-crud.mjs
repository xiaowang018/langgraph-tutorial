// 06 CRUD四件套 / 演示：以 JSON 文件为存储的最小 CRUD，含校验与错误码（复刻 agents 模块）
// 运行：node case/mini-crud.mjs
// 对应 source/apps/api/src/agents/agents.service.ts：findAll/findOne/create/update/remove(23-127)、
//      validateAgentPayload(142-176)、toAgentDto(204-229)；agents.controller.ts 路由(10-34)；
//      shared/api-exception.filter.ts 的错误码透传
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

// ── 错误码常量（agents.service.ts:14-17）
const AGENT_NOT_FOUND = 'AGENT_NOT_FOUND';
const AGENT_ALREADY_EXISTS = 'AGENT_ALREADY_EXISTS';
const INVALID_AGENT_PAYLOAD = 'INVALID_AGENT_PAYLOAD';
const INVALID_AGENT_NAME = 'INVALID_AGENT_NAME';

// ── 复刻 Nest 的 HttpException 形态：status + { message, error }
class HttpException extends Error {
  constructor(status, body) {
    super(body.message);
    this.status = status;
    this.body = body;
  }
}
const BadRequest = (body) => new HttpException(400, body);
const NotFound = (body) => new HttpException(404, body);
const Conflict = (body) => new HttpException(409, body);

// ── 复刻 AgentsService（只保留与存储无关的校验/转换逻辑）
class AgentsService {
  constructor(configFileService) {
    this.configFileService = configFileService;
  }

  async findAll() {
    const config = this.readRootConfig();
    return Object.entries(config.agents ?? {}).map(([name, value]) => this.toAgentDto(name, value));
  }

  async findOne(name) {
    const normalizedName = this.validateName(name);
    const agents = this.getAgentMap(this.readRootConfig());
    const agent = agents[normalizedName];
    if (!agent) {
      throw NotFound({ message: `Agent "${normalizedName}" does not exist.`, error: AGENT_NOT_FOUND });
    }
    return this.toAgentDto(normalizedName, agent);
  }

  async create(payload) {
    const agentConfig = this.validateAgentPayload(payload);
    const normalizedName = agentConfig.name;
    const config = this.readRootConfig();
    const agents = this.getAgentMap(config);
    if (agents[normalizedName]) {
      throw Conflict({ message: `Agent "${normalizedName}" already exists.`, error: AGENT_ALREADY_EXISTS });
    }
    const storedAgent = this.toStoredAgentConfig(agentConfig);
    this.writeRootConfig({ ...config, agents: { ...agents, [normalizedName]: storedAgent } });
    return this.toAgentDto(normalizedName, storedAgent);
  }

  async update(name, payload) {
    const currentName = this.validateName(name);
    const agentConfig = this.validateAgentPayload(payload);
    const nextName = agentConfig.name;
    const config = this.readRootConfig();
    const agents = this.getAgentMap(config);
    if (!agents[currentName]) {
      throw NotFound({ message: `Agent "${currentName}" does not exist.`, error: AGENT_NOT_FOUND });
    }
    if (currentName !== nextName && agents[nextName]) {
      throw Conflict({ message: `Agent "${nextName}" already exists.`, error: AGENT_ALREADY_EXISTS });
    }
    const storedAgent = this.toStoredAgentConfig(agentConfig);
    const nextAgents = Object.fromEntries(
      Object.entries(agents).map(([agentName, agentValue]) =>
        agentName === currentName ? [nextName, storedAgent] : [agentName, agentValue],
      ),
    );
    this.writeRootConfig({ ...config, agents: nextAgents });
    return this.toAgentDto(nextName, storedAgent);
  }

  async remove(name) {
    const normalizedName = this.validateName(name);
    const config = this.readRootConfig();
    const agents = this.getAgentMap(config);
    if (!agents[normalizedName]) {
      throw NotFound({ message: `Agent "${normalizedName}" does not exist.`, error: AGENT_NOT_FOUND });
    }
    const { [normalizedName]: _removed, ...restAgents } = agents;
    this.writeRootConfig({ ...config, agents: restAgents }); // 注意：源码只删配置项，不删智能体的记忆文件
  }

  validateName(name) {
    const normalizedName = name?.trim();
    if (!normalizedName) {
      throw BadRequest({ message: 'Agent name must not be empty.', error: INVALID_AGENT_NAME });
    }
    return normalizedName;
  }

  validateAgentPayload(payload) {
    if (typeof payload !== 'object' || payload === null || Array.isArray(payload)) {
      throw BadRequest({ message: 'Agent config must be a JSON object.', error: INVALID_AGENT_PAYLOAD });
    }
    const candidate = payload;
    const name = this.validateRequiredString(candidate.name, 'name');
    const model = this.validateRequiredString(candidate.model, 'model');
    const description = this.validateRequiredString(candidate.description, 'description');
    const systemPrompt = this.validateRequiredString(candidate.systemPrompt, 'systemPrompt');
    const tools = this.validateTools(candidate.tools);
    const active = this.validateActive(candidate.active);
    return { name, model, tools, description, active, systemPrompt };
  }

  getAgentMap(config) {
    return config.agents ?? {};
  }

  toAgentDto(name, raw) {
    const candidate = raw;
    const model = this.readString(candidate.model) ?? this.readString(candidate.modelId);
    const description = this.readString(candidate.description);
    const systemPrompt = this.readString(candidate.systemPrompt);
    const tools = this.readStringArray(candidate.tools) ?? this.readStringArray(candidate.toolIds);
    const active = this.readActive(candidate.active) ?? this.readBooleanAsActive(candidate.enabled);
    if (!model || !description || !systemPrompt || !tools || active === null) {
      throw new HttpException(500, { message: `Agent "${name}" has invalid config shape.` });
    }
    return { name, model, tools, description, active, systemPrompt };
  }

  toStoredAgentConfig(agent) {
    return { model: agent.model, tools: agent.tools, description: agent.description, active: agent.active, systemPrompt: agent.systemPrompt };
  }

  validateRequiredString(value, field) {
    const v = this.readString(value);
    if (!v) throw BadRequest({ message: `Agent field "${field}" must be a non-empty string.`, error: INVALID_AGENT_PAYLOAD });
    return v;
  }
  validateTools(value) {
    const tools = this.readStringArray(value);
    if (!tools) throw BadRequest({ message: 'Agent field "tools" must be a string array.', error: INVALID_AGENT_PAYLOAD });
    return tools;
  }
  validateActive(value) {
    const active = this.readActive(value);
    if (active === null) throw BadRequest({ message: 'Agent field "active" must be 0 or 1.', error: INVALID_AGENT_PAYLOAD });
    return active;
  }
  readString(value) {
    if (typeof value !== 'string') return null;
    const n = value.trim();
    return n ? n : null;
  }
  readStringArray(value) {
    if (!Array.isArray(value)) return null;
    const n = value.map((i) => (typeof i === 'string' ? i.trim() : null)).filter(Boolean);
    return n.length === value.length ? n : null;
  }
  readActive(value) {
    return value === 0 || value === 1 ? value : null;
  }
  readBooleanAsActive(value) {
    return typeof value === 'boolean' ? (value ? 1 : 0) : null;
  }

  // 同步读写一份 JSON，等价于 ConfigFileService（第 01 章已详讲原子写）
  readRootConfig() {
    return JSON.parse(fs.readFileSync(this.configFileService, 'utf8'));
  }
  writeRootConfig(config) {
    fs.writeFileSync(this.configFileService, JSON.stringify(config, null, 2) + '\n', 'utf8');
  }
}

// ══ 演示
const sandbox = fs.mkdtempSync(path.join(os.tmpdir(), 'imooc-claw-crud-'));
// 兜底清理：断言失败提前退出时也删掉临时目录，避免 %TEMP% 积残留
const __cleanup = () => { try { fs.rmSync(sandbox, { recursive: true, force: true }); } catch {} };
process.on('exit', __cleanup);
const configPath = path.join(sandbox, 'imooc_claw.json');
fs.writeFileSync(configPath, JSON.stringify({ agents: {}, models: {}, tools: {}, skills: {} }, null, 2), 'utf8');
const svc = new AgentsService(configPath);

// 复刻 main.ts 的全局拦截器：成功包成 {code,data,msg}
function envelope(fn) {
  return async (...args) => {
    try {
      const data = await fn(...args);
      return { status: 200, body: { code: 0, data, msg: 'ok' } };
    } catch (e) {
      const status = e.status ?? 500;
      return { status, body: { code: status, data: null, msg: e.body?.message ?? e.message, error: e.body?.error } };
    }
  };
}

const payload = {
  name: 'TestAgent',
  model: 'qwen-max',
  tools: ['FileTools', 'RunCommand'],
  description: '拆解演示用的智能体',
  active: 1,
  systemPrompt: '你是一个运行在虚拟沙箱里的智能体。',
};

console.log('=== 1. POST /agents（Create）===');
const created = await envelope(svc.create.bind(svc))(payload);
console.log('status =', created.status);
console.log(JSON.stringify(created.body, null, 2));

assert(created.status === 200, '创建应成功');
assert(created.body.data.name === 'TestAgent', '返回体应含 name');
assert(fs.readFileSync(configPath, 'utf8').includes('拆解演示用的智能体'), '创建后应真正落盘');

console.log('\n=== 2. GET /agents（List）===');
const list = await envelope(svc.findAll.bind(svc))();
console.log('status =', list.status, ' 数量 =', list.body.data.length);
console.log(JSON.stringify(list.body.data, null, 2));
assert(list.body.data.length === 1, '列表应只有 1 条');

console.log('\n=== 3. GET /agents/:name（Read）===');
const one = await envelope(svc.findOne.bind(svc))('TestAgent');
console.log('status =', one.status, ' name =', one.body.data.name);
assert(one.status === 200 && one.body.data.model === 'qwen-max', '读取应返回完整配置');

const missing = await envelope(svc.findOne.bind(svc))('NoSuch');
console.log('不存在的名字 → status =', missing.status, ' error =', missing.body.error);
assert(missing.status === 404 && missing.body.error === AGENT_NOT_FOUND, '不存在应返回 404 + AGENT_NOT_FOUND');

console.log('\n=== 4. PUT /agents/:name（Update，含改名）===');
const updated = await envelope(svc.update.bind(svc))('TestAgent', { ...payload, name: 'RenamedAgent', temperature: 0.3 });
console.log('status =', updated.status, ' name =', updated.body.data.name);
const afterUpdate = await envelope(svc.findAll.bind(svc))();
console.log('更新后的全部 key =', afterUpdate.body.data.map((a) => a.name));
assert(updated.body.data.name === 'RenamedAgent', '改名应生效');
assert(!afterUpdate.body.data.some((a) => a.name === 'TestAgent'), '旧名字应消失');
assert(updated.body.data.temperature === undefined, 'DTO 不含 temperature，多余字段被丢弃');

console.log('\n=== 5. 校验失败 = 400（逐条）===');
const badCases = [
  ['非对象', []],
  ['缺 name', { ...payload, name: '' }],
  ['tools 不是字符串数组', { ...payload, tools: [1, 2] }],
  ['active 不是 0/1', { ...payload, active: 2 }],
];
for (const [label, body] of badCases) {
  const r = await envelope(svc.create.bind(svc))(body);
  console.log(`${label.padEnd(20)} → ${r.status} ${r.body.error}  ${r.body.msg}`);
  assert(r.status === 400 && r.body.error === INVALID_AGENT_PAYLOAD, `${label} 应返回 400 + INVALID_AGENT_PAYLOAD`);
}

console.log('\n=== 6. 冲突 = 409 ===');
// 注意：第 4 步已把 TestAgent 改名为 RenamedAgent，此刻 TestAgent 是不存在的，所以必须先重建再重复建
const recreated = await envelope(svc.create.bind(svc))(payload);
console.log('重建 TestAgent → status =', recreated.status, ' name =', recreated.body.data?.name);
assert(recreated.status === 200, '改名后原名应可重新创建');
const dup = await envelope(svc.create.bind(svc))(payload);
console.log('重复创建 → status =', dup.status, ' error =', dup.body.error);
assert(dup.status === 409 && dup.body.error === AGENT_ALREADY_EXISTS, '重复创建应 409');

console.log('\n=== 7. DELETE /agents/:name ===');
const del = await envelope(svc.remove.bind(svc))('RenamedAgent');
console.log('status =', del.status, ' body =', JSON.stringify(del.body.data));
const afterDelete = await envelope(svc.findAll.bind(svc))();
console.log('删除后剩余 =', afterDelete.body.data.map((a) => a.name));
// 第 6 步重建过 TestAgent，所以此时应只剩它
assert(!afterDelete.body.data.some((a) => a.name === 'RenamedAgent'), 'RenamedAgent 应已被删除');
assert(afterDelete.body.data.length === 1 && afterDelete.body.data[0].name === 'TestAgent', '应只剩第 6 步重建的 TestAgent');

const delMissing = await envelope(svc.remove.bind(svc))('RenamedAgent');
console.log('再次删除 → status =', delMissing.status, ' error =', delMissing.body.error);
assert(delMissing.status === 404, '删除不存在的应 404');

// 收尾：把 TestAgent 也删掉，验证能清空
await envelope(svc.remove.bind(svc))('TestAgent');
const finalList = await envelope(svc.findAll.bind(svc))();
console.log('清空后剩余 =', finalList.body.data.length);
assert(finalList.body.data.length === 0, '全部删除后列表应为空');

console.log('\n=== 8. 错误码一览（源码常量，前端按它做提示）===');
console.log([AGENT_NOT_FOUND, AGENT_ALREADY_EXISTS, INVALID_AGENT_PAYLOAD, INVALID_AGENT_NAME].join('\n'));

fs.rmSync(sandbox, { recursive: true, force: true });
console.log('\n[OK] mini-crud 全部断言通过（沙盒已清理）');
