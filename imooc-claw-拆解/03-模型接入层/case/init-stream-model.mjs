// 03 模型接入层 / 演示：initStreamModel 的请求体组装（baseURL/model/stream/enable_thinking），无密钥走 DRY_RUN
// 运行：node case/init-stream-model.mjs
// 对应 source/packages/agent-core/src/agents.ts 全文（initChatModel 调用）、
//      source/apps/api/src/models/models.service.ts:toStoredModelConfig 的字段集(ModelDto 8 个字段)
import http from 'node:http';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 对应 agents.ts:3-25 的 initStreamModel
// 源码逻辑：解出 6 个字段 → 决定 apiKey 取值 → 交给 langchain 的 initChatModel
function initStreamModel(config, extraConfig) {
  const { modelConfig } = config;
  const modelName = modelConfig.id;
  const modelProvider = modelConfig.provider;
  const modelBaseUrl = modelConfig.base_url;
  const modelApiKey = modelConfig.api_key;
  const modelUseEnvApiKey = modelConfig.use_env_api_key === 1;
  const modelTemperature = modelConfig.temperature;
  const { enableThinking } = extraConfig;

  return {
    // initChatModel(modelName, {...}) 的第二个参数
    modelName,
    options: {
      modelProvider,
      configuration: {
        baseURL: modelBaseUrl,
        // 关键：use_env_api_key===1 时把 api_key 当作「环境变量名」去读，而不是当密钥用
        apiKey: modelUseEnvApiKey ? `<env:${modelApiKey}>` : modelApiKey,
        temperature: modelTemperature,
      },
      stream: true, // 源码写死 stream: true
      modelKwargs: {
        enable_thinking: enableThinking, // 百炼的思考开关，走 modelKwargs 透传
      },
    },
  };
}

// ── 对应 models.service.ts 的 ModelDto 字段（apps/api/src/models/models.types.ts）
const modelConfig = {
  id: 'qwen-max',
  name: 'qwen-max',
  provider: 'openai',
  active: 1,
  base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
  api_key: 'DASHSCOPE_API_KEY', // 只存环境变量名
  use_env_api_key: 1,
  temperature: 0.7,
};

const cfg = { modelConfig };

console.log('=== 1. enableThinking = true ===');
const withThinking = initStreamModel(cfg, { enableThinking: true });
console.log(JSON.stringify(withThinking, null, 2));

assert(withThinking.options.stream === true, 'stream 必须为 true');
assert(withThinking.options.modelKwargs.enable_thinking === true, 'enable_thinking 应为 true');
assert(withThinking.options.configuration.baseURL === modelConfig.base_url, 'baseURL 应取自 base_url');
assert(withThinking.options.configuration.apiKey === '<env:DASHSCOPE_API_KEY>', 'use_env_api_key=1 时应走环境变量名');

console.log('\n=== 2. enableThinking = false ===');
const noThinking = initStreamModel(cfg, { enableThinking: false });
console.log('modelKwargs =', JSON.stringify(noThinking.options.modelKwargs));
assert(noThinking.options.modelKwargs.enable_thinking === false, 'enable_thinking 应为 false');
assert(noThinking.options.stream === true, '关掉思考不影响 stream');

console.log('\n=== 3. use_env_api_key = 0（直接内联密钥）===');
const inlineCfg = { modelConfig: { ...modelConfig, use_env_api_key: 0, api_key: 'sk-placeholder-not-real' } };
const inline = initStreamModel(inlineCfg, { enableThinking: false });
console.log('apiKey 取值方式 =', inline.options.configuration.apiKey === 'sk-placeholder-not-real' ? '内联原值' : '别的');
assert(inline.options.configuration.apiKey === 'sk-placeholder-not-real', 'use_env_api_key=0 时应原样内联');

// ── 4. DRY_RUN / 真发：把上面的配置翻译成 OpenAI 兼容的 /chat/completions 请求体
// 百炼兼容模式就是 OpenAI 协议：POST {base_url}/chat/completions
const requestBody = {
  model: withThinking.modelName,
  messages: [{ role: 'user', content: '用一句话说明 LangGraph 的 checkpoint 是什么' }],
  stream: withThinking.options.stream,
  temperature: withThinking.options.configuration.temperature,
  // 百炼特有：enable_thinking 放在顶层
  enable_thinking: withThinking.options.modelKwargs.enable_thinking,
};
const endpoint = `${modelConfig.base_url}/chat/completions`;

const apiKeyEnv = process.env.LLM_API_KEY;
// 强制 DRY_RUN 开关：即使终端环境里有密钥，只要 IMOOC_DRY_RUN=1 就一律走 mock，
// 防止终验/CI 环境误发外网请求（超时或计费）。
const FORCE_DRY_RUN = process.env.IMOOC_DRY_RUN === '1';
console.log('\n=== 4. 请求结构 ===');
console.log('endpoint =', endpoint);
console.log('body 的键 =', Object.keys(requestBody).join(', '));
console.log('body =', JSON.stringify(requestBody, null, 2));
if (FORCE_DRY_RUN) {
  console.log('IMOOC_DRY_RUN = 1 → 强制走 DRY_RUN，忽略已有密钥');
}

assert(requestBody.stream === true, '请求体必须带 stream:true');
assert('enable_thinking' in requestBody, '请求体应带 enable_thinking');
assert(!JSON.stringify(requestBody).includes('sk-'), '请求体不应含任何真实密钥');

if (!apiKeyEnv || FORCE_DRY_RUN) {
  // 无密钥：只打印将要发送的请求，然后用本地 mock 服务器验证「请求长什么样」
  // 默认路径（无密钥）下的这句话必须一字不改，README 第 5 节引用了它；
  // 只有「有密钥但被 IMOOC_DRY_RUN 强制」时才换成另一句，避免默认输出漂移。
  if (apiKeyEnv) {
    console.log('\n[DRY_RUN] IMOOC_DRY_RUN=1 已强制 mock，即使存在 LLM_API_KEY 也不发起外网请求');
  } else {
    console.log('\n[DRY_RUN] 未检测到 LLM_API_KEY，不向外网发起请求');
  }

  // 用一个本地 HTTP 服务接收请求，证明请求体确实是上面这个结构（不碰真实 API）
  const seen = [];
  const server = http.createServer((req, res) => {
    let body = '';
    req.on('data', (c) => (body += c));
    req.on('end', () => {
      seen.push({ method: req.method, url: req.url, body: JSON.parse(body) });
      res.writeHead(200, { 'Content-Type': 'text/event-stream' });
      // 回两条 NDJSON 风格的分片，模拟流式
      res.write('data: {"choices":[{"delta":{"content":"ok"}}]}\n\n');
      res.end('data: [DONE]\n\n');
    });
  });

  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;

  const resp = await fetch(`http://127.0.0.1:${port}/chat/completions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer <DRY_RUN>' },
    body: JSON.stringify(requestBody),
  });

  console.log('[DRY_RUN] 本地回环收到的请求:');
  console.log('  method =', seen[0].method);
  console.log('  url    =', seen[0].url);
  console.log('  body   =', JSON.stringify(seen[0].body));
  console.log('[DRY_RUN] 本地回环响应状态 =', resp.status);

  const text = await resp.text();
  console.log('[DRY_RUN] 响应片段 =', JSON.stringify(text));

  assert(seen.length === 1, '本地回环应恰好收到 1 个请求');
  assert(seen[0].body.model === 'qwen-max', '请求体 model 应为 qwen-max');
  assert(seen[0].body.stream === true, '请求体 stream 应为 true');
  assert(resp.status === 200, '本地回环应返回 200');
  assert(text.includes('[DONE]'), '流应以 [DONE] 结束');

  await new Promise((r) => server.close(r));
} else {
  // 有密钥：才真发。这里仍然只打到 endpoint，不打印任何密钥值
  console.log('[LIVE] 检测到 LLM_API_KEY，发送真实请求到', endpoint);
  const resp = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${apiKeyEnv}` },
    body: JSON.stringify(requestBody),
  });
  console.log('[LIVE] status =', resp.status);
  assert(resp.ok, `真实请求应成功，实际 ${resp.status}`);
  const text = await resp.text();
  console.log('[LIVE] 响应前 200 字符 =', JSON.stringify(text.slice(0, 200)));
}

console.log('\n[OK] init-stream-model 全部断言通过');
