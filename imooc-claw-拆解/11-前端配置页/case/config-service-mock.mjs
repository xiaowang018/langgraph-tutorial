// 11 前端配置页 / 演示：agents-config/service.ts 接口封装骨架 + 内存 mock fetch
// 运行：node case/config-service-mock.mjs
// 对应 source/apps/webui/src/pages/agents-config/service.ts：API_BASE_URL(47)、getImoocClawAgentsConfig(49-71)、
//      getImoocClawModelsConfig(73-98)、getImoocClawToolsConfig(100-120)、getImoocClawSkillsConfig(122-144)、
//      saveAgentItem(146-175)、deleteAgentItem(177-192)、installSkillByCommand(294-310)
import http from 'node:http';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 对应 agents-config/service.ts:1 —— 前端用 @umijs/max 的 request；案例用 fetch 复刻它的最小行为：
// 拿到 { code, data, msg } 信封，code!==0 时抛错
const API_BASE_URL = process.env.API_BASE_URL || 'http://localhost:3000';

function makeRequest(baseUrl, fetchImpl) {
  return async (url, options) => {
    const resp = await fetchImpl(`${baseUrl}${url}`, options);
    const json = await resp.json();
    return json;
  };
}

// ── 前端 DTO ↔ 后端 DTO 的三处关键差异（agents-config/service.ts 里最容易读错的地方）：
//   1. Agent: 后端 active:0|1  → 前端 enabled:boolean
//   2. Model: 后端 name 是「配置键」、id 是「模型名」；前端 id=后端 name、model=后端 id（agents-config/service.ts:86-87 有注释）
//   3. Model: use_env_api_key 用 `!== 0` 判断，缺省当 1（agents-config/service.ts:93），而 Agents 用 `=== 1`（67）

function mapAgent(agent) {
  return {
    id: agent.name,
    name: agent.name,
    modelId: agent.model,
    toolIds: agent.tools ?? [],
    description: agent.description,
    enabled: agent.active === 1,
    systemPrompt: agent.systemPrompt,
  };
}
function mapModel(model) {
  return {
    id: model.name, // 前端用 name 作为持久化键
    name: model.name,
    provider: model.provider,
    model: model.id, // 真正的模型名
    baseUrl: model.base_url,
    apiKey: model.api_key,
    useEnvApiKey: model.use_env_api_key !== 0,
    temperature: model.temperature,
    enabled: model.active === 1,
  };
}
function mapTool(tool) {
  return {
    id: tool.name,
    name: tool.name,
    description: tool.description,
    builtin: tool.builtin === 1,
    enabled: tool.active === 1,
  };
}
function mapSkill(skill) {
  return {
    id: skill.name,
    name: skill.name,
    description: skill.description,
    enabled: skill.active === 1,
    source: skill.source,
    installCommand: skill.installCommand,
    installedAt: skill.installedAt,
  };
}

// ── 四个读取接口（agents-config/service.ts:49-144）
function makeService(request) {
  const unwrap = (response, fallbackMsg) => {
    if (response.code !== 0) throw new Error(response.msg || fallbackMsg);
    return response.data ?? [];
  };
  return {
    async getImoocClawAgentsConfig() {
      const r = await request('/agents');
      return { agents: unwrap(r, '读取 Agents 配置失败').map(mapAgent) };
    },
    async getImoocClawModelsConfig() {
      const r = await request('/models');
      return { models: unwrap(r, '读取 Models 配置失败').map(mapModel) };
    },
    async getImoocClawToolsConfig() {
      const r = await request('/tools');
      return { tools: unwrap(r, '读取 Tools 配置失败').map(mapTool) };
    },
    async getImoocClawSkillsConfig() {
      const r = await request('/skills');
      return { skills: unwrap(r, '读取 Skills 配置失败').map(mapSkill) };
    },

    // 对应 saveAgentItem(146-175)：有 id 走 PUT /agents/:id，无 id 走 POST /agents；字段先 trim
    async saveAgentItem(agent) {
      const payload = {
        name: agent.name.trim(),
        model: agent.modelId,
        tools: agent.toolIds ?? [],
        description: agent.description.trim(),
        active: agent.enabled ? 1 : 0,
        systemPrompt: agent.systemPrompt.trim(),
      };
      const requestUrl = agent.id ? `/agents/${encodeURIComponent(agent.id)}` : '/agents';
      const response = agent.id
        ? await request(requestUrl, { method: 'PUT', body: payload })
        : await request(requestUrl, { method: 'POST', body: payload });
      unwrap(response, '保存 Agent 失败');
      return this.getImoocClawAgentsConfig();
    },

    // 对应 deleteAgentItem(177-192)
    async deleteAgentItem(id) {
      const response = await request(`/agents/${encodeURIComponent(id)}`, { method: 'DELETE' });
      unwrap(response, '删除 Agent 失败');
      return this.getImoocClawAgentsConfig();
    },

    // 对应 installSkillByCommand(294-310)：把用户从 skills.sh 复制的整条命令交给后端
    async installSkillByCommand(command) {
      const response = await request('/skills/install', { method: 'POST', body: { command } });
      unwrap(response, '安装 Skill 失败');
      return this.getImoocClawSkillsConfig();
    },
  };
}

// ══ 内存 mock 服务端（不落盘、不联网）
function createMockServer(state) {
  const seen = [];
  const server = http.createServer((req, res) => {
    let body = '';
    req.on('data', (c) => (body += c));
    req.on('end', () => {
      const url = decodeURIComponent(req.url);
      const method = req.method;
      const parsed = body ? JSON.parse(body) : undefined;
      seen.push({ method, url, body: parsed });

      const ok = (data) => {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ code: 0, data, msg: 'ok' }));
      };
      const err = (msg, error) => {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ code: 400, data: null, msg, error }));
      };

      if (method === 'GET' && url === '/agents') return ok(state.agents);
      if (method === 'GET' && url === '/models') return ok(state.models);
      if (method === 'GET' && url === '/tools') return ok(state.tools);
      if (method === 'GET' && url === '/skills') return ok(state.skills);

      if (method === 'POST' && url === '/agents') {
        state.agents.push({ ...parsed, active: parsed.active });
        return ok(state.agents);
      }
      const putAgent = url.match(/^\/agents\/(.+)$/);
      if (method === 'PUT' && putAgent) {
        const idx = state.agents.findIndex((a) => a.name === putAgent[1]);
        if (idx === -1) return err(`Agent "${putAgent[1]}" does not exist.`, 'AGENT_NOT_FOUND');
        state.agents[idx] = { ...parsed };
        return ok(state.agents);
      }
      if (method === 'DELETE' && putAgent) {
        const idx = state.agents.findIndex((a) => a.name === putAgent[1]);
        if (idx === -1) return err(`Agent "${putAgent[1]}" does not exist.`, 'AGENT_NOT_FOUND');
        state.agents.splice(idx, 1);
        return ok({ deleted: true });
      }
      if (method === 'POST' && url === '/skills/install') {
        if (!String(parsed?.command ?? '').startsWith('npx skills add')) {
          return err('当前仅支持 skills.sh 的 `npx skills add ...` 安装命令。', 'INVALID_INSTALL_COMMAND');
        }
        state.skills.push({
          name: 'installed-skill',
          description: '刚装上的 skill',
          active: 1,
          source: 'skills.sh',
          installCommand: parsed.command,
          installedAt: new Date().toISOString(),
        });
        return ok(state.skills);
      }
      return err(`unknown route ${method} ${url}`, 'NOT_FOUND');
    });
  });
  return { server, seen };
}

// ══ 演示
const state = {
  agents: [
    { name: 'TestAgent', model: 'qwen-max', tools: ['FileTools', 'RunCommand'], description: '测试智能体', active: 1, systemPrompt: '你是助手。' },
  ],
  models: [
    { name: 'qwen-max', provider: 'openai', active: 1, id: 'qwen-max-latest', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', api_key: 'DASHSCOPE_API_KEY', use_env_api_key: 1, temperature: 0.7 },
    { name: 'local-llm', provider: 'openai', active: 1, id: 'llama-3', base_url: 'http://127.0.0.1:11434/v1', api_key: 'x', temperature: 0.2 },
  ],
  tools: [
    { name: 'FileTools', description: '文件读写', active: 1, builtin: 1 },
    { name: 'RunCommand', description: '执行命令', active: 0, builtin: 1 },
  ],
  skills: [],
};

const { server, seen } = createMockServer(state);
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;
const baseUrl = `http://127.0.0.1:${port}`;

console.log('=== 0. 基址 ===');
console.log('service.ts 默认 API_BASE_URL =', API_BASE_URL);
console.log('本案例实际使用（本地回环）    =', baseUrl);

const request = makeRequest(baseUrl, (url, opts) =>
  fetch(url, {
    ...opts,
    headers: { 'Content-Type': 'application/json' },
    body: opts?.body ? JSON.stringify(opts.body) : undefined,
  }),
);
const svc = makeService(request);

console.log('\n=== 1. 读 Agents ===');
const agentsRes = await svc.getImoocClawAgentsConfig();
console.log(JSON.stringify(agentsRes, null, 2));
assert(agentsRes.agents.length === 1, '应读到 1 个 agent');
assert(agentsRes.agents[0].enabled === true, 'active:1 应映射成 enabled:true');
assert(Array.isArray(agentsRes.agents[0].toolIds), 'tools 应映射成 toolIds');

console.log('\n=== 2. 读 Models（注意 name 与 id 的错位）===');
const modelsRes = await svc.getImoocClawModelsConfig();
console.log(JSON.stringify(modelsRes, null, 2));
const first = modelsRes.models[0];
console.log(`前端 id = ${first.id}（= 后端 name，用作持久化键）`);
console.log(`前端 model = ${first.model}（= 后端 id，真正的模型名）`);
assert(first.id === 'qwen-max', '前端 id 应取后端 name');
assert(first.model === 'qwen-max-latest', '前端 model 应取后端 id');
assert(first.useEnvApiKey === true, 'use_env_api_key:1 → useEnvApiKey:true');
assert(modelsRes.models[1].useEnvApiKey === true, 'use_env_api_key 缺省时按 !==0 判定为 true（源码:93）');

console.log('\n=== 3. 读 Tools（active / builtin 双开关）===');
const toolsRes = await svc.getImoocClawToolsConfig();
for (const t of toolsRes.tools) {
  console.log(`${t.name.padEnd(14)} builtin=${String(t.builtin).padEnd(5)} enabled=${t.enabled}`);
}
assert(toolsRes.tools[0].builtin === true && toolsRes.tools[0].enabled === true, 'FileTools 内置且启用');
assert(toolsRes.tools[1].enabled === false, 'RunCommand 被停用');

console.log('\n=== 4. 读 Skills（空列表）===');
const skillsRes = await svc.getImoocClawSkillsConfig();
console.log(JSON.stringify(skillsRes));
assert(skillsRes.skills.length === 0, '初始没有 skill');

console.log('\n=== 5. 新建 Agent（无 id → POST）===');
const createRes = await svc.saveAgentItem({
  name: '  NewAgent  ',
  modelId: 'qwen-max',
  toolIds: ['FileTools'],
  description: '  新建的  ',
  enabled: true,
  systemPrompt: '  你是新助手。  ',
});
console.log('请求 =', JSON.stringify(seen.findLast((x) => x.method !== 'GET')));
console.log('结果 =', createRes.agents.map((a) => a.name));
const postReq = seen.findLast((x) => x.method !== 'GET');
assert(postReq.method === 'POST' && postReq.url === '/agents', '无 id 应走 POST /agents');
assert(postReq.body.name === 'NewAgent', 'name 应被 trim');
assert(postReq.body.active === 1, 'enabled:true 应转成 active:1');
assert(createRes.agents.length === 2, '保存后应返回最新列表');

console.log('\n=== 6. 修改 Agent（有 id → PUT /agents/:id）===');
const current = createRes.agents.find((a) => a.name === 'NewAgent');
const updateRes = await svc.saveAgentItem({ ...current, description: '改过的描述', enabled: false });
const putReq = seen.findLast((x) => x.method !== 'GET');
console.log('请求 =', JSON.stringify({ method: putReq.method, url: putReq.url }));
assert(putReq.method === 'PUT', '有 id 应走 PUT');
assert(putReq.url === '/agents/NewAgent', 'URL 应带 encodeURIComponent 后的 id');
assert(updateRes.agents.find((a) => a.name === 'NewAgent').enabled === false, '停用后 enabled 应为 false');

console.log('\n=== 7. 删除 Agent ===');
const delRes = await svc.deleteAgentItem('NewAgent');
const delReq = seen.findLast((x) => x.method !== 'GET');
console.log('请求 =', JSON.stringify({ method: delReq.method, url: delReq.url }));
console.log('剩余 =', delRes.agents.map((a) => a.name));
assert(delReq.method === 'DELETE', '应走 DELETE');
assert(delRes.agents.length === 1, '删除后应剩 1 个');

console.log('\n=== 8. 删除不存在 → 抛出后端 msg ===');
try {
  await svc.deleteAgentItem('Ghost');
  fail('删除不存在的应抛错');
} catch (e) {
  console.log('异常信息 =', e.message);
  assert(e.message.includes('does not exist'), '应抛出后端返回的 msg');
}

console.log('\n=== 9. 安装 Skill（把 skills.sh 命令整体交给后端）===');
const installed = await svc.installSkillByCommand('npx skills add https://github.com/x/y --skill demo --copy --yes --agent claude-code');
console.log('请求 body =', JSON.stringify(seen.findLast((x) => x.method !== 'GET').body));
console.log('结果 =', installed.skills.map((s) => `${s.name}(${s.source})`));
assert(seen.findLast((x) => x.method !== 'GET').url === '/skills/install', '应 POST /skills/install');
assert(installed.skills.length === 1, '安装后应有 1 个 skill');
assert(installed.skills[0].enabled === true, '新装 skill 默认启用');

console.log('\n=== 10. 非法安装命令 → 后端拒绝 ===');
try {
  await svc.installSkillByCommand('rm -rf /');
  fail('非法命令应被拒绝');
} catch (e) {
  console.log('异常信息 =', e.message);
  assert(e.message.includes('npx skills add'), '应提示只支持 npx skills add');
}

console.log('\n=== 11. 本次全部请求流水 ===');
seen.forEach((s, i) => console.log(`${String(i + 1).padStart(2)}. ${s.method.padEnd(6)} ${s.url}`));

await new Promise((r) => server.close(r));
console.log('\n[OK] config-service-mock 全部断言通过（纯内存 mock，无落盘）');
