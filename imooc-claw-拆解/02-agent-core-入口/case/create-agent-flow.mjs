// 02 agent-core 入口 / 演示：复刻 createAgent 四步（读配置→建模型→建沙箱→createDeepAgent），每步打印入参
// 运行：node case/create-agent-flow.mjs
// 对应 source/packages/agent-core/src/index.ts：createAgent(320-369)、resolveToolsEnable(177-202)、
//      createRuntimeBackend(277-318)、buildSystemPrompt(204-221)；readConfig.ts：readConfigByAgentName(11-46)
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

// ── 对应 index.ts:16 —— 源码写死的沙箱根目录（第七节已知问题 1）
const FIXED_WORKSPACE_ROOT_SOURCE = '/Users/sam/.imooc_claw/workspaces';

// ── 第 0 步：准备一份配置沙盒（绝不读用户真实 ~/.imooc_claw）
const sandbox = fs.mkdtempSync(path.join(os.tmpdir(), 'imooc-claw-ag-'));
// 兜底清理：断言失败提前退出时也删掉临时目录，避免 %TEMP% 积残留
const __cleanup = () => { try { fs.rmSync(sandbox, { recursive: true, force: true }); } catch {} };
process.on('exit', __cleanup);
const configPath = path.join(sandbox, 'imooc_claw.json');
fs.writeFileSync(
  configPath,
  JSON.stringify(
    {
      agents: {
        TestAgent: {
          model: 'qwen-max',
          tools: ['FileTools', 'RunCommand'],
          description: '拆解演示用智能体',
          active: 1,
          systemPrompt: '你是一个运行在虚拟沙箱里的智能体。',
        },
      },
      models: {
        'qwen-max': {
          id: 'qwen-max',
          name: 'qwen-max',
          provider: 'openai',
          base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
          api_key: 'DASHSCOPE_API_KEY', // 注意：源码此处存的是「环境变量名」而非密钥值
          use_env_api_key: 1,
          temperature: 0.7,
          active: 1,
        },
      },
      tools: { FileTools: { description: '文件工具', active: 1, builtin: 1 } },
      skills: {},
    },
    null,
    2,
  ),
);

// ── 复刻 readConfigByAgentName(readConfig.ts:11-46)
function readConfigByAgentName(agentName, cfgPath) {
  // readConfig.ts:11-15 —— 空名直接抛「智能体不存在」
  if (!agentName) throw new Error('智能体不存在');

  try {
    const config = JSON.parse(fs.readFileSync(cfgPath, 'utf8'));
    const agentsConfig = config.agents || null;
    const modelsConfig = config.models || null;
    if (!agentsConfig || !modelsConfig) return null;

    const agentConfig = agentsConfig[agentName];
    if (!agentConfig) return null;

    const modelName = typeof agentConfig.model === 'string' ? agentConfig.model : '';
    if (!modelName) return null;

    const modelConfig = modelsConfig[modelName];
    return { agentName, agentConfig, modelName, modelConfig, rootConfig: config };
  } catch (error) {
    console.error(error.message);
    return null;
  }
}

// ── 复刻 resolveToolsEnable(index.ts:177-202)：由 agentConfig.tools 推导三个开关
function resolveToolsEnable(toolsEnable, configuredTools) {
  if (toolsEnable) return toolsEnable;
  if (!Array.isArray(configuredTools)) {
    return { fileTools: true, shellTools: true, webTools: true };
  }
  const enabledTools = new Set(configuredTools.filter((v) => typeof v === 'string'));
  return {
    fileTools: enabledTools.has('FileTools'),
    shellTools: enabledTools.has('RunCommand'),
    webTools: enabledTools.has('WebSearch'),
  };
}

// ── 复刻 createRuntimeBackend(index.ts:262-303)：shell 优先于 file
function createRuntimeBackend(toolsEnable, rootDir) {
  if (toolsEnable.shellTools) {
    return {
      kind: 'LocalShellBackend',
      opts: { rootDir, virtualMode: true, inheritEnv: true, timeout: 120, maxOutputBytes: 100_000 },
    };
  }
  if (toolsEnable.fileTools) {
    return { kind: 'FilesystemBackend', opts: { rootDir, virtualMode: true } };
  }
  return { kind: null, opts: null };
}

// ── 复刻 buildSystemPrompt(index.ts:204-221)：基础提示 + 沙箱约束 + 选中 skills
function buildSystemPrompt(basePrompt, skillNames, skills) {
  const prompt = `你运行在一个虚拟沙箱文件系统中，当前目录（./）即为你的工作区根目录。\n请直接使用相对路径（如 ./file.txt）进行文件读取、创建和修改。`;
  const selected = (skillNames ?? [])
    .map((n) => skills[n] && { name: n, content: skills[n].content })
    .filter(Boolean);
  if (selected.length === 0) return [basePrompt.trim(), prompt].filter(Boolean).join('\n\n');
  const skillPrompt = selected.map(({ name, content }) => `## Skill: ${name}\n${content.trim()}`).join('\n\n');
  return [basePrompt.trim(), prompt, skillPrompt].join('\n\n');
}

// ══ 四步走（与 index.ts:320-369 的 createAgent 一一对应）
const threadId = 'demo-thread-0001';

console.log('=== 步骤 0：读取智能体配置 ===');
const cfg = readConfigByAgentName('TestAgent', configPath);
console.log('config 读取结果:', cfg ? `agent=${cfg.agentName} model=${cfg.modelName}` : 'null');
assert(cfg, '应成功读到 TestAgent 配置');
console.log(`modelConfig.api_key = ${cfg.modelConfig.api_key}（这是环境变量名，不是密钥值）`);
console.log(`modelConfig.use_env_api_key = ${cfg.modelConfig.use_env_api_key} → 运行时取 process.env[api_key]`);

console.log('\n=== 步骤 1：初始化流式模型（agents.ts:initStreamModel）===');
const modelUseEnvApiKey = cfg.modelConfig.use_env_api_key === 1;
const modelInit = {
  model: cfg.modelConfig.id,
  modelProvider: cfg.modelConfig.provider,
  configuration: {
    baseURL: cfg.modelConfig.base_url,
    apiKey: modelUseEnvApiKey ? `process.env[${cfg.modelConfig.api_key}]` : '<inline>',
    temperature: cfg.modelConfig.temperature,
  },
  stream: true,
  modelKwargs: { enable_thinking: true },
};
console.log(JSON.stringify(modelInit, null, 2));
assert(modelInit.stream === true, 'initStreamModel 必须开流式');
assert(modelInit.modelKwargs.enable_thinking === true, 'enable_thinking 应作为模型参数透传');

console.log('\n=== 步骤 2：解析工具开关与沙箱 ===');
const toolsEnable = resolveToolsEnable(undefined, cfg.agentConfig.tools);
console.log('toolsEnable =', JSON.stringify(toolsEnable));
const backend = createRuntimeBackend(toolsEnable, FIXED_WORKSPACE_ROOT_SOURCE);
console.log(`backend = ${backend.kind}`);
console.log('backend.opts =', JSON.stringify(backend.opts, null, 2));

assert(toolsEnable.fileTools === true, 'tools 含 FileTools，fileTools 应为 true');
assert(toolsEnable.shellTools === true, 'tools 含 RunCommand，shellTools 应为 true');
assert(toolsEnable.webTools === false, 'tools 不含 WebSearch，webTools 应为 false');
assert(backend.kind === 'LocalShellBackend', 'shellTools 为真时应优先选 LocalShellBackend');

console.log('\n--- 已知问题 1：沙箱根目录被写死为 macOS 路径 ---');
console.log(`源码常量 = ${FIXED_WORKSPACE_ROOT_SOURCE}`);
console.log(`当前平台 = ${process.platform}`);
console.log(`在本机存在吗 = ${fs.existsSync(FIXED_WORKSPACE_ROOT_SOURCE)}`);
if (process.platform === 'win32') {
  assert(!fs.existsSync(FIXED_WORKSPACE_ROOT_SOURCE), 'Windows 上该 macOS 路径必然不存在 → 必须改为可配置');
}

console.log('\n=== 步骤 3：拼装 systemPrompt ===');
const systemPrompt = buildSystemPrompt(cfg.agentConfig.systemPrompt, [], cfg.rootConfig.skills);
console.log(systemPrompt);
assert(systemPrompt.includes('虚拟沙箱'), 'systemPrompt 应包含沙箱约束段');
assert(systemPrompt.startsWith(cfg.agentConfig.systemPrompt), 'systemPrompt 应以智能体自带提示开头');

console.log('\n=== 步骤 4：createDeepAgent 入参 ===');
const createDeepAgentArgs = {
  model: '<initChatModel 返回的实例>',
  systemPrompt: '<见上>',
  checkpointer: `FileSaver(${path.join('<home>', '.imooc_claw', 'memory', `${threadId}.json`)})`,
  backend: backend.kind,
  middleware: undefined, // 无百炼 fileId 引用时为 undefined
};
console.log(JSON.stringify(createDeepAgentArgs, null, 2));

console.log('\n=== 边界用例 ===');
try {
  readConfigByAgentName('', configPath);
} catch (e) {
  console.log(`空名 → throws: ${e.message}`);
  assert(e.message === '智能体不存在', '空名应抛「智能体不存在」');
}
const missing = readConfigByAgentName('NoSuchAgent', configPath);
console.log(`不存在的名字 → ${missing === null ? 'null（随后 index.ts:335-337 抛「未找到智能体配置」）' : 'unexpected'}`);
assert(missing === null, '不存在的智能体应返回 null');

fs.rmSync(sandbox, { recursive: true, force: true });
console.log('\n[OK] create-agent-flow 全部断言通过（沙盒已清理）');
