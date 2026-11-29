// 05 流式编排协议 / 演示：thinking_delta/content_delta/thought_step/done 四类事件与 NDJSON 分帧
// 运行：node case/stream-events-protocol.mjs
// 对应 source/apps/api/src/models/models.langchain.controller.ts：ChatStreamChunk 联合类型(35-61)、
//      streamChat 的 streamEvents 循环(293-476)、writeChunk(514-516)、emitThoughtStep(518-534)
import http from 'node:http';

const fail = (msg) => {
  console.error(`[FAIL] ${msg}`);
  process.exit(1);
};
const assert = (cond, msg) => {
  if (!cond) fail(msg);
};

// ── 协议结论（第七节外的独立事实，已由源码核对）
// 源码用的是 `res.write(JSON.stringify(payload) + '\n')`（models.langchain.controller.ts:515），
// Content-Type 是 text/plain; charset=utf-8，**没有** `data: ` 前缀、没有空行分隔。
// 所以这是 NDJSON（每行一个 JSON），不是标准 SSE。

console.log('=== 0. 协议性质 ===');
console.log('Content-Type      = text/plain; charset=utf-8');
console.log('分帧方式          = JSON.stringify(payload) + "\\n"  → NDJSON');
console.log('标准 SSE 前缀     = 无（没有 data: / event: / \\n\\n 双换行）');

// ── 服务端：把 agent 事件翻译成 ChatStreamChunk（复刻 models.langchain.controller.ts:296-476 的分支结构）
function* fakeAgentEvents() {
  yield { event: 'on_chat_model_stream', data: { chunk: { additional_kwargs: { reasoning_content: '先看' } } } };
  yield { event: 'on_chat_model_stream', data: { chunk: { additional_kwargs: { reasoning_content: '一下目录' } } } };
  yield { event: 'on_chat_model_stream', data: { chunk: { content: '' , tool_calls: [{ id: 'call_1', name: 'ls', args: { path: '.' } }] } } };
  yield { event: 'on_tool_start', name: 'ls', data: { input: { path: '.' } } };
  yield { event: 'on_tool_end', name: 'ls', data: { output: 'file1.txt\nsub/' } };
  yield { event: 'on_chat_model_stream', data: { chunk: { content: '目录里' } } };
  yield { event: 'on_chat_model_stream', data: { chunk: { content: '有两个条目。' } } };
}

function buildServerChunks(assistantMessageId) {
  const reasoningStepKey = `${assistantMessageId}:reasoning`;
  const answerStepKey = `${assistantMessageId}:answer`;
  const chunks = [];
  let hasReasoning = false;
  let reasoningCompleted = false;
  let hasAnswer = false;

  const write = (payload) => chunks.push(payload);

  for (const event of fakeAgentEvents()) {
    if (event.event === 'on_chat_model_stream') {
      const chunk = event.data.chunk;
      const thinkingDelta = chunk.additional_kwargs?.reasoning_content;
      const contentDelta = chunk.content;

      if (thinkingDelta) {
        if (!hasReasoning) {
          hasReasoning = true;
          write({
            id: assistantMessageId,
            type: 'thought_step',
            step: { key: reasoningStepKey, title: '深度思考', description: '模型正在分析问题并规划执行步骤', status: 'loading' },
          });
        }
        write({ id: assistantMessageId, type: 'thinking_delta', delta: thinkingDelta });
      }

      const toolCalls = chunk.tool_calls ?? [];
      if (toolCalls.length > 0) {
        if (hasReasoning && !reasoningCompleted) {
          reasoningCompleted = true;
          write({
            id: assistantMessageId,
            type: 'thought_step',
            step: { key: reasoningStepKey, title: '深度思考', description: '分析完成，开始执行任务', status: 'success' },
          });
        }
        write({
          id: assistantMessageId,
          type: 'thought_step',
          step: { key: `${assistantMessageId}:plan:${toolCalls[0].id}`, title: '任务分配', description: '已规划待执行任务', content: JSON.stringify(toolCalls, null, 2), status: 'success' },
        });
      }

      if (contentDelta) {
        if (hasReasoning && !reasoningCompleted) {
          reasoningCompleted = true;
          write({
            id: assistantMessageId,
            type: 'thought_step',
            step: { key: reasoningStepKey, title: '深度思考', description: '分析完成，开始组织最终回答', status: 'success' },
          });
        }
        if (!hasAnswer) {
          hasAnswer = true;
          write({
            id: assistantMessageId,
            type: 'thought_step',
            step: { key: answerStepKey, title: '生成回答', description: '整理并输出最终答复', status: 'loading' },
          });
        }
        write({ id: assistantMessageId, type: 'content_delta', delta: contentDelta });
      }
      continue;
    }

    if (event.event === 'on_tool_start') {
      write({
        id: assistantMessageId,
        type: 'thought_step',
        step: { key: `${assistantMessageId}:tool:${event.name}`, title: `调用工具 ${event.name}`, description: '正在调用工具', content: JSON.stringify(event.data.input, null, 2), status: 'loading' },
      });
      continue;
    }

    if (event.event === 'on_tool_end') {
      write({
        id: assistantMessageId,
        type: 'thought_step',
        step: { key: `${assistantMessageId}:tool:${event.name}`, title: `调用工具 ${event.name}`, description: '工具调用完成', content: JSON.stringify(event.data.output), status: 'success' },
      });
    }
  }

  if (hasReasoning && !reasoningCompleted) {
    write({ id: assistantMessageId, type: 'thought_step', step: { key: reasoningStepKey, title: '深度思考', description: '分析完成', status: 'success' } });
  }
  if (hasAnswer) {
    write({ id: assistantMessageId, type: 'thought_step', step: { key: answerStepKey, title: '生成回答', description: '最终答复已完成', status: 'success' } });
  }
  write({ id: assistantMessageId, type: 'done', isEnd: true });
  return chunks;
}

const assistantMessageId = 'asst-demo-001';
const serverChunks = buildServerChunks(assistantMessageId);

console.log('\n=== 1. 服务端产生的事件序列 ===');
for (const c of serverChunks) {
  const label = c.type === 'thought_step' ? `thought_step(${c.step.key.split(':').slice(1).join(':')}, ${c.step.status})` : c.type;
  console.log(`${label.padEnd(40)} ${c.type === 'done' ? '' : ''}`);
}

const types = serverChunks.map((c) => c.type);
assert(types.includes('thinking_delta'), '应出现 thinking_delta');
assert(types.includes('content_delta'), '应出现 content_delta');
assert(types.includes('thought_step'), '应出现 thought_step');
assert(types.at(-1) === 'done', '最后一条必须是 done');

const steps = serverChunks.filter((c) => c.type === 'thought_step');
const stepKeys = new Set(steps.map((s) => s.step.key));
console.log('\n去重后的 thought_step 键 =', [...stepKeys]);
// reasoning 与 answer 各只有一条 key，前者 loading→success，后者 loading→success
const reasoningSteps = steps.filter((s) => s.step.key.endsWith(':reasoning'));
assert(reasoningSteps.length === 2, 'reasoning 步应有 loading 与 success 两条');
assert(reasoningSteps[0].step.status === 'loading' && reasoningSteps.at(-1).step.status === 'success', 'reasoning 应 loading→success');

console.log('\n=== 2. 序列化成线上字节流（NDJSON）===');
const wire = serverChunks.map((c) => JSON.stringify(c) + '\n').join('');
console.log('原始字节流（\\n 转义显示）:');
console.log(JSON.stringify(wire));
console.log('\n可读形式:');
process.stdout.write(wire);

const lines = wire.split('\n').filter(Boolean);
console.log(`\n行数 = ${lines.length}，与事件数一致 = ${lines.length === serverChunks.length}`);
assert(lines.length === serverChunks.length, '每行恰好一个事件');
assert(!wire.includes('data: '), 'NDJSON 不应出现 SSE 的 data: 前缀');
assert(!wire.includes('\n\n'), 'NDJSON 不应出现 SSE 的空行分隔');

console.log('\n=== 3. 客户端解析（复刻 chatbot/service.ts:extractJsonLines）===');
// 关键：网络分片会切断 JSON，所以必须先按 \n 切、留下不完整的尾部
function extractJsonLines(source, flushFinalLine = false) {
  const objects = [];
  const all = source.split(/\r?\n/);
  const rest = all.pop() ?? '';
  const completedLines = flushFinalLine ? [...all, rest] : all;
  for (const line of completedLines) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    try {
      objects.push(JSON.parse(trimmed));
    } catch {
      // 源码注释：Keep the stream resilient and skip malformed lines.
    }
  }
  return { objects, rest: flushFinalLine ? '' : rest };
}

// 模拟网络把字节流切成不规则的 4 段
const cuts = [40, 130, 300, wire.length];
let received = '';
const parsed = [];
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8');
let cursor = 0;

for (const cut of cuts) {
  const piece = wire.slice(cursor, cut);
  cursor = cut;
  received += decoder.decode(encoder.encode(piece), { stream: true });
  const { objects, rest } = extractJsonLines(received);
  received = rest;
  parsed.push(...objects);
}
const tail = decoder.decode();
if (tail) received += tail;
parsed.push(...extractJsonLines(received, true).objects);

console.log(`分 ${cuts.length} 片接收，最终解析出 ${parsed.length} 个事件（期望 ${serverChunks.length}）`);
assert(parsed.length === serverChunks.length, `解析结果应为 ${serverChunks.length} 条`);
assert(JSON.stringify(parsed) === JSON.stringify(serverChunks), '解析结果应与服务端事件逐条相等');

console.log('\n=== 4. 用真实 HTTP 走一遍（本地回环，不碰外网）===');
const server = http.createServer((req, res) => {
  res.setHeader('Content-Type', 'text/plain; charset=utf-8');
  // 源码：res.write(JSON.stringify(payload) + '\n')
  for (const c of serverChunks.slice(0, 3)) res.write(JSON.stringify(c) + '\n');
  setTimeout(() => {
    for (const c of serverChunks.slice(3)) res.write(JSON.stringify(c) + '\n');
    res.end();
  }, 20);
});

await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;

const resp = await fetch(`http://127.0.0.1:${port}/models-streaming`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ input: '列出当前目录' }),
});
console.log('响应状态 =', resp.status);
console.log('Content-Type =', resp.headers.get('content-type'));

const reader = resp.body.getReader();
const httpDecoder = new TextDecoder('utf-8');
let buffer = '';
const httpParsed = [];
let readCount = 0;

while (true) {
  const { done, value } = await reader.read();
  if (done) break;
  readCount += 1;
  buffer += httpDecoder.decode(value, { stream: true });
  const { objects, rest } = extractJsonLines(buffer);
  buffer = rest;
  httpParsed.push(...objects);
}
const restTail = httpDecoder.decode();
if (restTail) buffer += restTail;
httpParsed.push(...extractJsonLines(buffer, true).objects);

console.log(`reader.read() 次数 = ${readCount}（>1 说明确实是分片流式）`);
console.log(`解析出事件数 = ${httpParsed.length}`);
assert(httpParsed.length === serverChunks.length, 'HTTP 流解析应为完整事件序列');
assert(JSON.stringify(httpParsed) === JSON.stringify(serverChunks), 'HTTP 流解析结果应与服务端一致');
assert(resp.headers.get('content-type').startsWith('text/plain'), 'Content-Type 应为 text/plain（不是 text/event-stream）');

await new Promise((r) => server.close(r));

console.log('\n=== 5. 四类事件的数据形态 ===');
console.log(JSON.stringify({
  thinking_delta: { id: 'string', type: 'thinking_delta', delta: 'string' },
  content_delta: { id: 'string', type: 'content_delta', delta: 'string' },
  thought_step: { id: 'string', type: 'thought_step', step: { key: 'string', title: 'string', description: 'string?', content: 'string?', status: 'loading|success|error|abort' } },
  done: { id: 'string', type: 'done', isEnd: true },
  error: { id: 'string?', type: 'error', error: 'string', isEnd: true },
}, null, 2));

console.log('\n[OK] stream-events-protocol 全部断言通过');
