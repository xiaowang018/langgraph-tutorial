// 10 前端对话页 / 演示：从 chatbot/index.tsx 抽出的流解析纯函数，喂样例 NDJSON 行验证
// 运行：node case/chatbot-stream-parse.mjs
// 对应 source/apps/webui/src/pages/chatbot/index.tsx：sanitizeThinkText(252-255)、THINK_TAG_PATTERN(237-238)、
//      getReasoningStepKey(536-540)、upsertThoughtStep(558-579)、finalizeThoughtSteps(581-592)、
//      toThoughtChainItems(594-606)；source/apps/webui/src/pages/chatbot/service.ts：extractJsonLines(301-324)
import { randomUUID } from 'node:crypto';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ══════════ 一、从 chatbot/index.tsx 抽出来的纯函数（无 React 依赖）
// 对应 chatbot/index.tsx:237-238 的两个正则
const THINK_TAG_PATTERN = /<\/?think>/gi;
const THINK_TAG_PREFIX_PATTERN = /<(?:\/)?t(?:h(?:i(?:n(?:k?)?)?)?)?$/i;

// 对应 chatbot/index.tsx:252-255 —— 流式过程中 <think> 标签可能被切成两半，脏片段要剥掉
const sanitizeThinkText = (content) => content.replace(THINK_TAG_PATTERN, '').replace(THINK_TAG_PREFIX_PATTERN, '');

// 对应 chatbot/index.tsx:536-540
const REASONING_STEP_KEY = 'reasoning';
const getReasoningStepKey = (steps) =>
  steps?.find((step) => step.key === REASONING_STEP_KEY || step.key.includes('reasoning'))?.key ?? REASONING_STEP_KEY;

// 对应 chatbot/index.tsx:558-579 —— 同 key 就地合并，content/description 为空时保留旧值
const upsertThoughtStep = (steps, nextStep) => {
  const currentSteps = steps ?? [];
  const targetIndex = currentSteps.findIndex((item) => item.key === nextStep.key);
  if (targetIndex === -1) return [...currentSteps, nextStep];
  return currentSteps.map((item, index) =>
    index === targetIndex
      ? {
          ...item,
          ...nextStep,
          content: nextStep.content ?? item.content,
          description: nextStep.description ?? item.description,
        }
      : item,
  );
};

// 对应 chatbot/index.tsx:581-592 —— 流结束时把还在 loading 的步骤收口
const finalizeThoughtSteps = (steps, loadingStatus) =>
  steps?.map((step) => (step.status === 'loading' ? { ...step, status: loadingStatus } : step));

// 对应 chatbot/index.tsx:594-606 —— 转成 @ant-design/x 的 ThoughtChain items
const toThoughtChainItems = (steps, isStreaming) =>
  (steps ?? []).map((step) => ({
    key: step.key,
    title: step.title,
    description: step.description,
    content: step.content, // 源码这里渲染成 React 节点，案例里保留原始字符串
    status: step.status,
    collapsible: Boolean(step.content),
    blink: isStreaming && step.status === 'loading',
  }));

// 对应 chatbot/service.ts:301-324 —— 按 \n 切行，尾部不完整的留到下一片
const extractJsonLines = (source, flushFinalLine = false) => {
  const objects = [];
  const lines = source.split(/\r?\n/);
  const rest = lines.pop() ?? '';
  const completedLines = flushFinalLine ? [...lines, rest] : lines;
  completedLines.forEach((line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    try {
      objects.push(JSON.parse(trimmed));
    } catch {
      // 源码注释：Keep the stream resilient and skip malformed lines.
    }
  });
  return { objects, rest: flushFinalLine ? '' : rest };
};

// ══════════ 二、喂样例 NDJSON（就是第 05 章服务端会吐的那种格式）
const messages = [];

// 一个极简的「消费一个 chunk」函数，模拟 chatbot/index.tsx 里 onChunk 的分发逻辑
function consume(chunk, state) {
  if (chunk.type === 'thinking_delta') {
    if (!state.hasReasoning) {
      state.hasReasoning = true;
      state.steps = upsertThoughtStep(state.steps, {
        key: `${state.id}:reasoning`,
        title: '深度思考',
        description: '模型正在分析问题',
        status: 'loading',
      });
    }
    state.thinkBuffer += sanitizeThinkText(chunk.delta);
    return;
  }
  if (chunk.type === 'content_delta') {
    if (!state.hasAnswer) {
      state.hasAnswer = true;
      state.steps = upsertThoughtStep(state.steps, {
        key: `${state.id}:answer`,
        title: '生成回答',
        description: '整理并输出最终答复',
        status: 'loading',
      });
    }
    state.answer += sanitizeThinkText(chunk.delta);
    return;
  }
  if (chunk.type === 'thought_step') {
    state.steps = upsertThoughtStep(state.steps, chunk.step);
    return;
  }
  if (chunk.type === 'done') {
    state.steps = finalizeThoughtSteps(state.steps, 'success');
    state.done = true;
    return;
  }
  if (chunk.type === 'error') {
    state.steps = finalizeThoughtSteps(state.steps, 'error');
    state.error = chunk.error;
  }
}

const assistantId = 'asst-web-001';
const ndjson = [
  { id: assistantId, type: 'thought_step', step: { key: `${assistantId}:reasoning`, title: '深度思考', description: '模型正在分析问题并规划执行步骤', status: 'loading' } },
  // 注意：这里刻意让标签落在「同一片的两端」（<thi 结尾、> 开头），这正是源码正则能覆盖的情形；
  // 下一节第 8 步会单独展示切成 nk> 时的漏网现象。
  { id: assistantId, type: 'thinking_delta', delta: '先读一下 <thi' },
  { id: assistantId, type: 'thinking_delta', delta: '>配置文件</think>' },
  { id: assistantId, type: 'thought_step', step: { key: `${assistantId}:reasoning`, title: '深度思考', description: '分析完成，开始执行任务', status: 'success' } },
  { id: assistantId, type: 'thought_step', step: { key: `${assistantId}:tool:ls`, title: '调用工具 ls', description: '正在调用工具', content: '{"path":"."}', status: 'loading' } },
  { id: assistantId, type: 'thought_step', step: { key: `${assistantId}:tool:ls`, title: '调用工具 ls', description: '工具调用完成', content: 'a.txt\\nb.txt', status: 'success' } },
  { id: assistantId, type: 'thought_step', step: { key: `${assistantId}:answer`, title: '生成回答', description: '整理并输出最终答复', status: 'loading' } },
  { id: assistantId, type: 'content_delta', delta: '目录里有两个文件：' },
  { id: assistantId, type: 'content_delta', delta: 'a.txt 与 b.txt。' },
  { id: assistantId, type: 'done', isEnd: true },
]
  .map((c) => JSON.stringify(c) + '\n')
  .join('');

console.log('=== 1. sanitizeThinkText：剥掉 <think> 标签 ===');
const thinkCases = [
  ['正常内容', '正常内容'],
  ['<think>推理中</think>', '推理中'],
  ['前缀被切 <thi', '前缀被切 '],
  ['<think>完整块</think>尾巴', '完整块尾巴'],
  ['<THINK>大写</THINK>', '大写'],
  ['没有标签但以 < 结尾 <', '没有标签但以 < 结尾 <'],
];
for (const [input, expect] of thinkCases) {
  const got = sanitizeThinkText(input);
  console.log(`${JSON.stringify(input).padEnd(28)} → ${JSON.stringify(got)}`);
  assert(got === expect, `${input} 应清洗为 ${expect}，实际 ${got}`);
}

console.log('\n=== 2. 分片喂 NDJSON（模拟网络切断）===');
const cutPoints = [37, 120, 260, 400, 700, ndjson.length];
let buffer = '';
let cursor = 0;
const state = { id: assistantId, steps: undefined, thinkBuffer: '', answer: '', hasReasoning: false, hasAnswer: false, done: false, error: null };
let totalChunks = 0;

for (const cut of cutPoints) {
  buffer += ndjson.slice(cursor, cut);
  cursor = cut;
  const { objects, rest } = extractJsonLines(buffer);
  buffer = rest;
  for (const obj of objects) {
    consume(obj, state);
    totalChunks += 1;
  }
}
if (buffer) {
  for (const obj of extractJsonLines(buffer, true).objects) {
    consume(obj, state);
    totalChunks += 1;
  }
}

console.log(`分 ${cutPoints.length} 片接收，最终消费 ${totalChunks} 个事件（期望 10）`);
assert(totalChunks === 10, '应完整消费 10 个事件');
assert(state.done === true, '应收到 done');
console.log('思考文本    =', JSON.stringify(state.thinkBuffer));
console.log('回答文本    =', JSON.stringify(state.answer));
// 第一片 "<thi" 被 THINK_TAG_PREFIX_PATTERN（末尾锚定）剥掉；第二片以 ">" 开头，两个正则都不匹配，于是 ">" 残留——见第 9 步。
// 注：这段输出故意如实保留源码的行为，不做美化。

assert(state.thinkBuffer === '先读一下 >配置文件', '思考文本应按源码行为保留残留的 >');
assert(!state.thinkBuffer.includes('<'), '残缺的 <thi 应被剥掉');
assert(state.answer === '目录里有两个文件：a.txt 与 b.txt。', '回答应完整拼接');

console.log('\n=== 3. 容错：坏行跳过，不影响后续 ===');
const dirty = '{"type":"content_delta","delta":"好"}\n这不是JSON\n{坏行}\n{"type":"done","isEnd":true}\n';
const dirtyParsed = extractJsonLines(dirty, true).objects;
console.log('输入 4 行（含 2 行坏数据），解析出', dirtyParsed.length, '条');
assert(dirtyParsed.length === 2, '坏行应被静默跳过');
assert(dirtyParsed[0].delta === '好' && dirtyParsed[1].type === 'done', '好行应正常解析');

console.log('\n=== 4. upsertThoughtStep 的合并语义 ===');
let steps = undefined;
steps = upsertThoughtStep(steps, { key: 'k1', title: '步骤1', description: '开始', content: 'body-1', status: 'loading' });
console.log('新增 → 条数', steps.length, JSON.stringify(steps[0]));
assert(steps.length === 1, '首次应新增');

steps = upsertThoughtStep(steps, { key: 'k1', description: '进行中', status: 'success' });
console.log('同 key 更新 →', JSON.stringify(steps[0]));
assert(steps.length === 1, '同 key 不应新增一条');
assert(steps[0].status === 'success', 'status 应被更新');
assert(steps[0].content === 'body-1', 'content 为空时应保留旧值');
assert(steps[0].description === '进行中', 'description 有新值时应覆盖');

steps = upsertThoughtStep(steps, { key: 'k2', title: '步骤2', status: 'loading' });
assert(steps.length === 2, '不同 key 应各占一条');

console.log('\n=== 5. getReasoningStepKey ===');
console.log('空 →', getReasoningStepKey(undefined));
console.log('有 reasoning →', getReasoningStepKey([{ key: 'x:reasoning' }]));
console.log('有 reasoning-hit →', getReasoningStepKey([{ key: 'y:reasoning-hit' }]));
assert(getReasoningStepKey(undefined) === 'reasoning', '没有 steps 时应回退常量');
assert(getReasoningStepKey([{ key: 'y:reasoning-hit' }]) === 'y:reasoning-hit', '包含 reasoning 的 key 应被识别');

console.log('\n=== 6. finalizeThoughtSteps ===');
const before = [
  { key: 'a', status: 'loading' },
  { key: 'b', status: 'success' },
  { key: 'c', status: 'loading' },
];
const after = finalizeThoughtSteps(before, 'abort');
console.log(JSON.stringify(after));
assert(after.filter((s) => s.status === 'abort').length === 2, '所有 loading 应被改成 abort');
assert(after[1].status === 'success', '已完成的步骤不应被改动');
assert(before[0].status === 'loading', '不应原地修改入参（React 需要新数组）');

console.log('\n=== 7. toThoughtChainItems ===');
const items = toThoughtChainItems(state.steps, true);
for (const item of items) {
  console.log(`${String(item.title).padEnd(16)} status=${String(item.status).padEnd(8)} collapsible=${item.collapsible} blink=${item.blink}`);
}
assert(items.length === state.steps.length, '条目数应与步骤数一致');
assert(items.every((i) => typeof i.key === 'string' && typeof i.title === 'string'), '每项应有 key 与 title');
const withContent = items.filter((i) => i.collapsible);
console.log('可折叠（有 content）的条目 =', withContent.map((i) => i.key.trim()));

console.log('\n=== 8. 错误分支：收到 error 事件 ===');
const errState = { id: 'asst-err', steps: undefined, thinkBuffer: '', answer: '', hasReasoning: true, hasAnswer: true, done: false, error: null };
errState.steps = [{ key: 'x', title: 't', status: 'loading' }];
consume({ type: 'error', error: '模型调用超时', isEnd: true }, errState);
console.log('error =', errState.error, ' steps =', JSON.stringify(errState.steps));
assert(errState.error === '模型调用超时', '应记录错误信息');
assert(errState.steps[0].status === 'error', 'loading 步骤应收口为 error');
assert(errState.done === false, 'error 不是 done');

console.log('\n=== 9. 源码正则的真实局限：标签被切成 <thi | nk> ===');
// sanitizeThinkText 只处理「每片字符串的结尾处有残缺标签前缀」（THINK_TAG_PREFIX_PATTERN 用 $ 锚定），
// 以及完整的 <think> / </think>。若网络把 "<think" 正好切成 "<thi" 和 "nk>"，
// 第二片以 "nk" 开头、既不匹配完整标签、也不在结尾，于是 "nk>" 会漏进正文。
const splitCase = ['先读一下 <thi', 'nk>配置文件'];
const naive = splitCase.map(sanitizeThinkText).join('');
console.log('两片分别 sanitize 后拼接 =', JSON.stringify(naive));
console.log('期望（不残留标签残片）    =', JSON.stringify('先读一下 配置文件'));
console.log('是否残留 nk>              =', naive.includes('nk>'));
assert(naive.includes('nk>'), '源码正则确实处理不了这种切法（已知局限，如实记录）');

// 对照：只要残缺的 '<' 落在「片段末尾」，源码的正则就能把它剥掉；但下一片开头的 '>' 永远剥不掉
const alignedL = sanitizeThinkText('先读一下 <thi');
const alignedR = sanitizeThinkText('>配置文件');
console.log('左片剥后（<thi 在末尾）  =', JSON.stringify(alignedL));
console.log('右片剥后（> 在开头）     =', JSON.stringify(alignedR));
assert(alignedL === '先读一下 ', '末尾的残缺 <thi 可以被剥掉');
assert(alignedR === '>配置文件', '开头的 > 剥不掉——这是正则以 $ 锚定带来的必然结果');
console.log('结论：只处理「末尾残缺前缀」，不处理「开头残缺后缀」，所以标签被拦腰切断时一定漏。');

// 生成一个会话 id，说明前端用 crypto.randomUUID 建草稿会话（chatbot/index.tsx:261）
console.log('\n=== 10. 草稿会话 key 形态（index.tsx:261 crypto.randomUUID）===');
const draftKey = randomUUID();
console.log('draft key =', draftKey, ' 长度 =', draftKey.length);

console.log('\n[OK] chatbot-stream-parse 全部断言通过（纯内存，无落盘）');
