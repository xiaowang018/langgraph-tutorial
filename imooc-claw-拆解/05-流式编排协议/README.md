# 第 05 章 流式编排协议

> 拆解对象：`source/apps/api/src/models/models.langchain.controller.ts`（660 行）。本章路径带 `source/` 前缀。

## 1. 本章目标

- 一次对话从 HTTP 请求到"打字机效果"之间，服务端到底吐了哪几类数据块、什么顺序、怎么分帧。
- 事件名 `on_chat_model_stream` / `on_tool_start` / `on_tool_end` / `on_tool_error` 分别变成前端看到的什么。
- 这条协议**不是**标准 SSE，而是行分隔 JSON；这决定了前端为什么只能用 `fetch` + 流读取，不能用 `EventSource`。

## 2. 模块在系统中的位置

```
前端 chatbot/service.ts:streamChatCompletion()
   │ POST /models-streaming  { input, id, agentName, skillNames, attachments }
   ▼
ModelsLangchainController.streamChat()        ← 本章主体
   ├─ ModelsAttachmentsService.resolveAttachments / resolveBailianFileReferences（第 09 章）
   ├─ ModelsChatHistoryService.appendUserMessage / ensureAssistantMessage（第 04 章）
   ├─ readConfigByAgentName(agentName)        （第 02 章）
   ├─ createAgent(...)                        （第 02 章）
   ├─ agent.streamEvents(...)                 ← LangGraph 事件流
   ├─ 逐事件 → writeChunk(res, ...)           ← 本协议
   └─ finally: closeAgent()
```

它同时是"编排层"：把模型流、工具事件、思考步骤、历史落盘、附件引用串在一条循环里。

## 3. 源码位置

| 文件 | 字节 | 行数 | 本章用到的部分 |
|:--|--:|--:|:--|
| `apps/api/src/models/models.langchain.controller.ts` | 19860 | 660 | 全部；核心是 `streamChat`（183-492）与五个私有工具方法（494-659） |
| `apps/api/src/models/models.chat-history.service.ts` | 21352 | 746 | 增量落盘（`appendAssistantThinking` / `appendAssistantContent` / `upsertAssistantThoughtStep`） |
| `apps/webui/src/pages/chatbot/service.ts` | 7773 | 324 | 对端解析器 `extractJsonLines`（301-323）与读流循环（209-226） |
| `apps/api/src/common/interceptors/api-response.interceptor.ts` | 813 | 34 | 白名单 `'/models-streaming'`，决定这条流不被 JSON 信封包住 |

## 4. 关键流程

### 4.1 请求入口

| 路由 | 代码位置 | 入参来源 |
|:--|:--|:--|
| `GET /models-streaming` | `:145-166` | query：`input`、`id`、`agentName`、`skill`（逗号分隔或重复参数） |
| `POST /models-streaming` | `:168-181` | body：`input`、`id`、`agentName`、`skillNames[]`、`attachments[{token}]` |
| `GET /models-streaming/history` | `:73-76` | 会话列表 |
| `DELETE /models-streaming/history/:id` | `:78-82` | 删除会话 |
| `POST /models-streaming/attachments` | `:84-102` | `FilesInterceptor('files', 10, { fileSize: 15MB })` |
| `GET /models-streaming/workspace/tree` | `:104-107` | 工作区树 |
| `GET /models-streaming/workspace/file?path=` | `:109-115` | 单文件预览 |
| `GET /models-streaming/attachments/:token/download` | `:117-143` | 附件下载（`inline`） |

两个流式入口最后都汇到同一个 `streamChat(payload, res)`。

### 4.2 分帧：行分隔 JSON，不是 SSE

| 事实 | 代码位置 | 说明 |
|:--|:--|:--|
| 响应头 | `:211` | `Content-Type: text/plain; charset=utf-8`，**不是** `text/event-stream` |
| 每帧 | `:514-516` | `res.write(JSON.stringify(payload) + '\n')`，**没有** `data:` 前缀、没有 `event:` 行、没有空行分隔 |
| 结束 | `:454-461` | 先写一个 `done` 帧，再 `res.end()` |
| 错误 | `:466-475` | HTTP 状态仍是 200，错误以 `{type:'error', isEnd:true}` 帧返回 |

所以正确的叫法是「NDJSON（newline-delimited JSON）」，前端按 `\n` 切行、逐行 `JSON.parse`（`chatbot/service.ts:301-323`）。这一点很关键：用浏览器的 `EventSource` 收不到任何数据，因为它按 SSE 语法解析 `data:` 字段。

### 4.3 五类帧

| `type` | 结构 | 产生时机 | 代码 |
|:--|:--|:--|:--|
| `thinking_delta` | `{id, type, delta}` | `on_chat_model_stream` 里 `additional_kwargs.reasoning_content` 非空 | `:303-324` |
| `content_delta` | `{id, type, delta}` | 同一事件里 `chunk.content` 非空 | `:349-380` |
| `thought_step` | `{id, type, step:{key,title,description,content,status}}` | 思考开始/结束、工具开始/结束/失败、任务分配、生成回答 | `:306-311,332-346,362-367,396-427` |
| `done` | `{id, type, isEnd:true}` | 流正常结束 | `:454-461` |
| `error` | `{id, type, error, isEnd:true}` | 任意异常 | `:466-475` |

`thought_step.status` 的四个值是 `loading | success | error | abort`（`:25`）。服务端只会发前三个，`abort` 是前端在用户点"停止"时自己补的（`chatbot/index.tsx:1309`）。

### 4.4 一次正常请求的帧顺序

| 序 | 触发 | 输出 |
|:--|:--|:--|
| 1 | 第一个思考增量 | `thought_step`（`key=<msgId>:reasoning`，`深度思考`，`loading`） |
| 2 | 思考增量持续 | 多个 `thinking_delta` |
| 3 | 出现工具调用 | `thought_step`（reasoning → `success`，描述改为"分析完成，开始执行任务"） |
| 4 | 同上 | `thought_step`（`key=<msgId>:plan:<toolCallId>`，`任务分配`，`success`，content 是编号计划） |
| 5 | `on_tool_start` | `thought_step`（`key=tool_call_id`，`工具: <name>`，`loading`） |
| 6 | `on_tool_end` | 同 key 的 `thought_step`（`success`，content 是工具输出） |
| 7 | 第一个正文增量 | `thought_step`（`key=<msgId>:answer`，`生成回答`，`loading`） |
| 8 | 正文增量持续 | 多个 `content_delta` |
| 9 | 流结束 | `thought_step`（reasoning、answer 收尾为 `success`）+ `done` |

`key` 的设计让前端可以"同 key 覆盖"而不是"追加新步骤"：`upsertThoughtStep`（`chatbot/index.tsx:558-579`）与 `upsertAssistantThoughtStep`（`models.chat-history.service.ts:174-201`）都是按 key 覆盖。

### 4.5 数据形态变化

```
agent.streamEvents() 事件
  on_chat_model_stream → AIMessageChunk { content, additional_kwargs.reasoning_content, tool_calls }
  on_tool_start        → { name, run_id, data.input }
  on_tool_end          → { name, run_id, data.output }
        │  归一化（normalizeChunkText / normalizeToolCalls / serializeToolPayload）
        ▼
ChatStreamChunk（5 类之一）→ JSON.stringify + '\n'
        ▼
前端按行切分 → JSON.parse → 按 type 分派到 message 的 content / thinkContent / thoughtSteps
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/stream-events-protocol.mjs` | 用假的 LangGraph 事件序列（思考 → 工具 → 正文 → 结束）复刻 `streamChat` 的分帧逻辑，打印每一帧的原始字节，并演示按 `\n` 切行解析回来后如何还原消息 |

```bash
node case/stream-events-protocol.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；第 2 段那条超长原始字节流已截断，其余照贴）：

```text
=== 0. 协议性质 ===
Content-Type      = text/plain; charset=utf-8
分帧方式          = JSON.stringify(payload) + "\n"  → NDJSON
标准 SSE 前缀     = 无（没有 data: / event: / \n\n 双换行）

=== 1. 服务端产生的事件序列 ===
thought_step(reasoning, loading)
thinking_delta
thinking_delta
thought_step(reasoning, success)
thought_step(plan:call_1, success)
thought_step(tool:ls, loading)
thought_step(tool:ls, success)
thought_step(answer, loading)
content_delta
content_delta
thought_step(answer, success)
done

去重后的 thought_step 键 = [
  'asst-demo-001:reasoning',
  'asst-demo-001:plan:call_1',
  'asst-demo-001:tool:ls',
  'asst-demo-001:answer'
]

=== 2. 序列化成线上字节流（NDJSON）===
原始字节流（\n 转义显示）:
[已截断：单行 1.8 KB 左右的转义 JSON，内容与下方"可读形式"逐行一一对应]

可读形式:
{"id":"asst-demo-001","type":"thought_step","step":{"key":"asst-demo-001:reasoning","title":"深度思考","description":"模型正在分析问题并规划执行步骤","status":"loading"}}
{"id":"asst-demo-001","type":"thinking_delta","delta":"先看"}
{"id":"asst-demo-001","type":"thinking_delta","delta":"一下目录"}
{"id":"asst-demo-001","type":"thought_step","step":{"key":"asst-demo-001:reasoning","title":"深度思考","description":"分析完成，开始执行任务","status":"success"}}
{"id":"asst-demo-001","type":"thought_step","step":{"key":"asst-demo-001:plan:call_1","title":"任务分配","description":"已规划待执行任务","content":"[\n  {\n    \"id\": \"call_1\",\n    \"name\": \"ls\",\n    \"args\": {\n      \"path\": \".\"\n    }\n  }\n]","status":"success"}}
{"id":"asst-demo-001","type":"thought_step","step":{"key":"asst-demo-001:tool:ls","title":"调用工具 ls","description":"正在调用工具","content":"{\n  \"path\": \".\"\n}","status":"loading"}}
{"id":"asst-demo-001","type":"thought_step","step":{"key":"asst-demo-001:tool:ls","title":"调用工具 ls","description":"工具调用完成","content":"\"file1.txt\\nsub/\"","status":"success"}}
{"id":"asst-demo-001","type":"thought_step","step":{"key":"asst-demo-001:answer","title":"生成回答","description":"整理并输出最终答复","status":"loading"}}
{"id":"asst-demo-001","type":"content_delta","delta":"目录里"}
{"id":"asst-demo-001","type":"content_delta","delta":"有两个条目。"}
{"id":"asst-demo-001","type":"thought_step","step":{"key":"asst-demo-001:answer","title":"生成回答","description":"最终答复已完成","status":"success"}}
{"id":"asst-demo-001","type":"done","isEnd":true}

行数 = 12，与事件数一致 = true

=== 3. 客户端解析（复刻 chatbot/service.ts:extractJsonLines）===
分 4 片接收，最终解析出 12 个事件（期望 12）

=== 4. 用真实 HTTP 走一遍（本地回环，不碰外网）===
响应状态 = 200
Content-Type = text/plain; charset=utf-8
reader.read() 次数 = 2（>1 说明确实是分片流式）
解析出事件数 = 12

=== 5. 四类事件的数据形态 ===
{
  "thinking_delta": {
    "id": "string",
    "type": "thinking_delta",
    "delta": "string"
  },
  "content_delta": {
    "id": "string",
    "type": "content_delta",
    "delta": "string"
  },
  "thought_step": {
    "id": "string",
    "type": "thought_step",
    "step": {
      "key": "string",
      "title": "string",
      "description": "string?",
      "content": "string?",
      "status": "loading|success|error|abort"
    }
  },
  "done": {
    "id": "string",
    "type": "done",
    "isEnd": true
  },
  "error": {
    "id": "string?",
    "type": "error",
    "error": "string",
    "isEnd": true
  }
}

[OK] stream-events-protocol 全部断言通过
```

第 0 段是本章最重要的一行证据：`标准 SSE 前缀 = 无`。案例还起了本地回环 HTTP 服务实打实跑了一遍（第 4 段），`Content-Type` 仍是 `text/plain`、`reader.read()` 超过一次，说明确实是分片流，但不是 SSE 分帧。

## 6. 逐段讲解

> 表格里不带文件名的行号（如 `:211`）默认指 `apps/api/src/models/models.langchain.controller.ts`；行内写了文件名的以行内为准。

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `:25-61` | 定义 `ThoughtStepStatus`、`ThoughtStepChunk`、`ChatStreamChunk` 联合类型 | 协议用 TS 联合类型固定下来，前端 `chatbot/service.ts:51-77` 有同名镜像；两边只能靠手抄保持一致 |
| `:63` | `@Controller('models-streaming')` | 路由前缀与拦截器白名单 `'/models-streaming'` 对应 |
| `:73-82` | 历史列表 / 删除 | 删除只做文件删除，不校验进行中的流 |
| `:84-102` | 附件上传，最多 10 个、单文件 15 MB | 限制写在装饰器里，超限由 Nest 直接 413/400 |
| `:117-143` | 下载：`Content-Disposition: inline` + `encodeURIComponent(name)` | 中文文件名不编码会在部分浏览器乱码；`inline` 让图片能直接预览 |
| `:193-201` | `input` 与 `attachments` 都为空直接返回 `''` | 不写任何帧、不建会话，避免产生空对话 |
| `:206-208` | `chatId` 缺省 `randomUUID()`，另外生成 assistant/user 两个消息 id | 前端首次发消息不带 id，由服务端兜底；两个消息 id 用于增量落盘定位 |
| `:212` | `agentName` 缺省 `'TestAgent'` | 与 `index.spec.ts` 里的写死名字同源，换机器必失效（见 7.4） |
| `:216` | 无输入但有附件时，正文固定为"请阅读并分析我上传的附件内容。" | 让纯附件消息也能进入模型 |
| `:228-231` | 先 `readConfigByAgentName`，取不到直接 400 | 早失败，避免建了 agent 再报错 |
| `:249-257` | `createAgent(..., { enableThinking: true })` 写死开启思考 | 本控制器只服务"带思考过程"的对话页 |
| `:277-287` | `agent.streamEvents({messages}, { configurable: { thread_id: chatId } })` | `thread_id` 必须与 checkpointer 的文件名一致，否则记忆对不上 |
| `:293-429` | 单个 `for await` 循环分派所有事件 | 顺序处理保证帧序与模型事件序一致；每帧同步 `res.write` |
| `:319-323` / `:375-379` | 每帧同时写 `chat_history` | 进程崩了也能从 `chat_history` 恢复已输出的部分 |
| `:326-347` | 工具调用出现时先收尾 reasoning，再发"任务分配" | 前端把"任务分配"渲染成计划清单，必须在工具真正执行前给出 |
| `:385-405` | `on_tool_start` → `loading` 帧 | 前端立刻显示"正在调用工具" |
| `:407-417` | `on_tool_end` → 同 key `success` 帧 | 用同 key 覆盖，避免步骤列表越滚越长 |
| `:419-428` | `on_tool_error` → `error` 帧 | 前端把该步标红，但整体消息状态仍可能是 `done` |
| `:431-447` | 循环结束后补收尾帧 | 模型没产生工具调用时，reasoning 只能在这里收尾 |
| `:448-452` | `finalizeAssistantMessage(chatId, msgId, 'done')` 把残留 `loading` 步骤改 `success` | 服务端兜底，防止前端一直转圈 |
| `:481-490` | `finally` 里 `closeAgent()`，异常只打日志 | 不能让关闭失败覆盖真实业务异常 |
| `:494-512` | 两种 skill 入参归一化：body 是数组，query 是逗号串 | GET 与 POST 共用一套下游逻辑 |
| `:536-556` | `normalizeChunkText`：字符串原样；数组取 `text` 字段拼接 | 新版模型 content 可能是 `[{type:'text',text:'...'}]` |
| `:567-582` | `getStepKey`：优先 `tool_call_id`，其次 `run_id`，最后拼名字 | 工具并行时靠 `tool_call_id` 区分同名工具 |
| `:584-599` | `serializeToolPayload`：字符串 trim；对象包成 ` ```json ` 代码块 | 前端用 Markdown 渲染 thought_step 的 content |
| `:642-658` | `serializeToolPlan`：把多个工具调用编号成计划文本 | 一个回合可能并行调多个工具，计划要一次给全 |

## 7. 踩坑与注意

### 7.1 用 `EventSource` 收不到数据

- 现象：协议看起来像 SSE，但响应头是 `text/plain`，帧里也没有 `data:`。
- 根因：`:211` 与 `:514-516`。
- 规避：只能用 `fetch` + `response.body.getReader()`（`chatbot/service.ts:195-226`）；本拆解案例也是按行解析。

### 7.2 长思考期间没有任何帧，容易被中间层掐断

- 现象：模型"想"很久时不产生 `reasoning_content`，服务端一个字节都不写。
- 后果：经过 Nginx/网关时可能触发空闲超时（默认 60s 量级）；前端看起来像卡死。
- 规避：反代上调 `proxy_read_timeout`；或加心跳帧（本仓库没有，属于可改进点）。

### 7.3 没有背压控制

- 现象：`:514` 直接 `res.write`，不检查返回值。
- 后果：客户端读得慢（或前端标签页被挂起）时，Node 的写缓冲会持续增长；工具输出被整段塞进 `thought_step.content`，单帧可能很大。
- 规避：前端不要挂着不读；服务端可对工具输出做截断（`LocalShellBackend` 的 `maxOutputBytes: 100_000` 只限制 shell，不限制 thought_step 的 content）。

### 7.4 `TestAgent` 默认值换机器必炸

- 现象：`:212` `payload.agentName?.trim() || 'TestAgent'`。
- 后果：请求没带 `agentName` 时，服务端会去配置里找 `TestAgent`；没有这个智能体就 400 `未找到智能体配置: TestAgent`。
- 规避：前端始终显式传 `agentName`（`chatbot/index.tsx:1205` 传的是选中的智能体）；服务端这个兜底值是历史遗留。

### 7.5 错误帧的 HTTP 状态仍是 200

- 现象：`:466-475` 把异常写成 `{type:'error'}` 帧，HTTP 状态码保持 200（因为流已经开始写）。
- 后果：抓包/看 Network 面板看不到红色失败，只有前端按 `type` 处理才会显示错误。
- 规避：判断成败要看帧内容；`fetch` 的 `response.ok` 在流式场景不足以判断。

### 7.6 断线后服务端继续跑

- 现象：客户端 `AbortController.abort()` 只断开 HTTP；服务端 `for await` 循环没有 `req.on('close')` 检查。
- 后果：模型继续生成、继续落盘，`closeAgent()` 要等循环自然结束才执行。
- 规避：前端停止后历史里仍会出现这一轮的部分内容，属预期行为；要彻底停需服务端监听 `close` 事件（本仓库未实现）。

## 8. 本章验收

- [ ] 能说出这条协议为什么不是标准 SSE，并举出两个证据。
- [ ] 能列出五类帧的字段，以及 `thought_step` 的 `key` 有哪几种前缀。
- [ ] 能复述一次正常请求的 9 个阶段，说明哪两类帧是"同 key 覆盖"。
- [ ] 能解释 `enableThinking` 为什么在这条链路上写死为 `true`，它最终传到了哪。
- [ ] `node case/stream-events-protocol.mjs` 退出码 0，输出里能看到逐帧字节与还原后的消息。
