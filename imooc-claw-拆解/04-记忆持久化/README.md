# 第 04 章 记忆持久化

> 拆解对象：`source/packages/agent-core/src/FileSaver.ts`、同目录的 `FileSaver.js`，以及读取这些落盘文件的 `source/apps/api/src/models/models.chat-history.service.ts`。本章路径带 `source/` 前缀。

## 1. 本章目标

- 一个会话的检查点（checkpoint）到底存在哪、文件长什么样、为什么内存里是 `Uint8Array` 而磁盘上是 JSON。
- `FileSaver` 相对 LangGraph 自带 `MemorySaver` 只多了什么：三个钩子 + 一次全量落盘。
- 这份"记忆"和 `chat_history` 那份"会话列表"是两套文件、两种用途，恢复会话时怎么合并。

## 2. 模块在系统中的位置

```
createAgent（第 02 章）
   └─ new FileSaver(~/.imooc_claw/memory/<threadId>.json)
        └─ extends MemorySaver（@langchain/langgraph）
             ├─ put(config, checkpoint, metadata)      ← 每个 superstep 落一次盘
             ├─ putWrites(config, writes, taskId)      ← 每次写入通道值落一次盘
             └─ deleteThread(threadId)                 ← 删会话时落一次盘
   │
   └─ createDeepAgent({ checkpointer })  → agent.streamEvents(..., { configurable: { thread_id } })

读侧（服务端列表/历史）：
apps/api/src/models/models.chat-history.service.ts
   ├─ 读 ~/.imooc_claw/chat_history/<threadId>.json（自己写的会话快照）
   └─ 读 ~/.imooc_claw/memory/<threadId>.json（FileSaver 落的检查点，按 Message 反推）
```

`threadId` 同时是文件名、LangGraph 的 `configurable.thread_id`、以及 `chat_history` 的主键——三处共用一个值（`models.langchain.controller.ts:206` 生成 `chatId`）。

## 3. 源码位置

| 文件 | 字节 | 行数 | 说明 |
|:--|--:|--:|:--|
| `packages/agent-core/src/FileSaver.ts` | 4255 | 131 | 真正被构建的实现（`tsconfig.json` 只 `include: ["src"]` 且未开 `allowJs`） |
| `packages/agent-core/src/FileSaver.js` | 3371 | 123 | 同一逻辑的 JS 副本，不经构建、`package.json` 也不引用，属于遗留文件 |
| `apps/api/src/models/models.chat-history.service.ts` | 21352 | 746 | 会话列表与历史恢复；解析检查点格式（`:292-335`，`:337-420`） |
| `packages/agent-core/src/index.ts` | 11630 | 371 | `:330-332` 决定 memory 文件路径 |
| `apps/api/src/models/models.langchain.controller.ts` | 19860 | 660 | 流式过程中把思考/正文增量写进 `chat_history`（`:319-380`） |

## 4. 关键流程

### 4.1 磁盘结构

`save()`（`FileSaver.ts:74-114`）写出的 JSON 只有两个顶层键：

```json
{
  "storage": { "<threadId>": { "<namespace>": { "<checkpointId>": [checkpoint, metadata, parentId] } } },
  "writes":  { "<checkpointId>": { "<taskId>": [taskId, channel, value] } }
}
```

| 层级 | 键 | 值形态（磁盘） | 值形态（内存） |
|:--|:--|:--|:--|
| `storage[threadId][ns][checkpointId][0]` | 检查点本体 | JSON 对象或字符串 | `Uint8Array` |
| `storage[threadId][ns][checkpointId][1]` | 元数据 | JSON 对象或字符串 | `Uint8Array` |
| `storage[threadId][ns][checkpointId][2]` | 父检查点 id | `string \| null` | 原样 |
| `writes[checkpointId][taskId][0..1]` | taskId、channel | 原样 | 原样 |
| `writes[checkpointId][taskId][2]` | 通道值 | JSON 或字符串 | `Uint8Array` |

转换由两个纯函数完成：`uint8ToPlainText`（`:5-12`，先 `TextDecoder` 再尝试 `JSON.parse`，失败就留原文）与 `plainTextToUint8`（`:14-17`，字符串原样、其余 `JSON.stringify` 后 `TextEncoder`）。**能 JSON 化的存 JSON，不能的原样存字符串**，这就是 `load` 里要"尝试 parse"的原因。

### 4.2 一次写入的生命周期

| 阶段 | 代码位置 | 动作 |
|:--|:--|:--|
| 构造 | `:22-26` | 记下 `filePath`，立刻 `load()` |
| 加载 | `:29-71` | 文件不存在直接返回；存在则解析并重建 `storage`/`writes`，逐条把文本转回 `Uint8Array` |
| 加载失败 | `:68-70` | `console.error('加载记忆失败', error)` 后继续——坏文件被当成空记忆 |
| 写检查点 | `:116-120` | `await super.put(...)` 后 `this.save()` |
| 写通道值 | `:122-125` | `await super.putWrites(...)` 后 `this.save()` |
| 删会话 | `:127-130` | `await super.deleteThread(...)` 后 `this.save()` |
| 落盘 | `:74-114` | 把整个内存结构重建为普通对象 → `mkdirSync` 保证目录 → `writeFileSync` 全量覆盖 |

### 4.3 与 `MemorySaver` 的行为差异

| 维度 | `MemorySaver` | `FileSaver` |
|:--|:--|:--|
| 存储位置 | 进程内存 | 进程内存 + 每次写操作后全量覆盖磁盘文件 |
| 进程退出后 | 丢失 | 保留（下次构造时 `load` 回内存） |
| 同 `threadId` 二次启动 | 全新空记忆 | 接着上次的检查点继续 |
| 写入成本 | O(1) 内存操作 | O(文件大小) 序列化 + 全量写盘 |
| 并发安全 | 无（单进程内） | 无（无文件锁，后写覆盖先写） |
| 多实例部署 | 不适用 | 会互相覆盖同一文件 |

`FileSaver` 没有覆写 `getTuple`/`list`，读路径仍走 `MemorySaver` 的内存结构，所以"磁盘只是镜像，真值在内存"。

### 4.4 两套文件如何合并出"历史会话"

`ModelsChatHistoryService.listConversations()`（`:66-76`）先把 `chat_history/*.json` 读成会话，再把 `memory/*.json` 里能反推出消息的会话补进来（去重后按 `updatedAt` 倒序）。`readConversationById`（`:91-104`）对同一 `threadId` 的两份数据调用 `mergeConversationSources`（`:542-588`）：

| 情况 | 取值 |
|:--|:--|
| 两条消息角色不一致 | 用 `chat_history` 的 |
| 检查点里的 `thoughtSteps` 更多 | 用检查点的 |
| `chat_history` 只有一条"深度思考"（被视为被压缩过） | 用检查点的 |
| `rawThinkContent` | 两边取非空的那个 |

### 4.5 数据形态变化

```
LangGraph checkpoint（内存：Uint8Array + 对象）
  → save()：JSON.stringify（可 JSON 化则存对象，否则存字符串）
  → memory/<threadId>.json（磁盘：纯 JSON）
  → load()：TextDecoder → try JSON.parse → Uint8Array
  → MemorySaver.getTuple（LangGraph 读）

chat_history/<threadId>.json（服务端自己写的快照，消息是扁平的数组）
  + memory/<threadId>.json（按 checkpoint 的 messages 反推）
  → mergeConversationSources → 前端可见的历史列表
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/filesaver-demo.mjs` | 用内存版 `MemorySaver`（手写最小复刻）对比 `FileSaver`：两次 `put` 后重启"进程"（重新构造），看内存版丢失、文件版恢复；并打印落盘 JSON 的键结构 |

```bash
node case/filesaver-demo.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 1. MemorySaver：纯内存，进程结束即丢 ===
内存里的 thread 数 = 1
磁盘上有没有文件 = false

=== 2. FileSaver：写入即落盘 ===
文件已生成 = true
目录 = .imooc_claw/memory
落盘内容（checkpoint 已从 Uint8Array 转成可读 JSON）:
{
  "storage": {
    "demo-thread": {
      "": {
        "cp-1": [
          {
            "id": "cp-1",
            "channel_values": {
              "messages": [
                {
                  "role": "user",
                  "content": "你好"
                }
              ]
            }
          },
          {
            "step": 0,
            "source": "input"
          },
          null
        ]
      }
    }
  },
  "writes": {}
}

=== 3. 补写一条 checkpoint 与 write ===
checkpoint 数量 = 2
writes 键 = [ 'task-1' ]

=== 4. 换一个实例重新 load（模拟进程重启）===
读回的 checkpoint 内容 = {"id":"cp-2","channel_values":{"messages":[{"role":"assistant","content":"你好，我是 ImoocClaw"}]}}
内存里是否已恢复为 Uint8Array = true

=== 5. deleteThread ===
删除后 storage = {}
删除后 writes  = {}

=== 6. 一句话总结差异 ===
MemorySaver：只活在本进程内存里，重启丢失；适合单元测试与临时会话。
FileSaver  ：继承 MemorySaver，每次 put/putWrites/deleteThread 后整体覆写一个 JSON 文件；重启可续跑。

[OK] filesaver-demo 全部断言通过（沙盒已清理）
```

第 2 段落盘内容就是真实的 `memory/<threadId>.json` 结构（`storage[threadId][""][checkpointId] = [checkpoint, metadata, parentId]`）；第 4 段验证了 `load()` 把文本转回 `Uint8Array`；第 6 段是案例作者对差异的总结，与 4.3 节的表格一致。

## 6. 逐段讲解

> 表格里不带文件名的行号（如 `:29-71`）默认指 `packages/agent-core/src/FileSaver.ts`；行内写了文件名的（如 `models.chat-history.service.ts:292-335`）以行内为准。

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `FileSaver.ts:1-3` | `node:fs`、`node:path`、`MemorySaver` | 继承而不是组合：LangGraph 的 checkpointer 接口方法很多，继承只需覆写三个写方法 |
| `:5-12` | `uint8ToPlainText`：解码 + 尝试 `JSON.parse` | 检查点里既有 JSON 结构也有纯文本（如 system prompt 片段），统一成"能解析就解析" |
| `:14-17` | `plainTextToUint8`：字符串原样、其余 `JSON.stringify` | 与上一条严格互逆，保证"存进去什么、读出来什么" |
| `:19-26` | 继承 `MemorySaver`，构造即 `load()` | 让"新进程接着旧记忆"对上层透明，`createAgent` 不需要知道文件格式 |
| `:29-71` | `load`：三层 `Object.entries` 重建 `storage`，两层重建 `writes` | 磁盘是普通对象，内存要求 `Uint8Array`，只能逐层转换；用 `saver as any` 是因为 `storage` 是父类私有字段 |
| `:38-53` | 只有 `data.storage` 存在才重建 | 兼容"第一次运行、文件是空对象"的情况 |
| `:55-67` | `writes` 的第二、三项顺序与 `storage` 不同 | `writes` 的第三项才是值，前两项是 taskId/channel，转换只针对第三项 |
| `:68-70` | 解析失败只打日志 | 记忆损坏不应阻断启动；代价是坏数据被静默丢弃 |
| `:74-114` | `save`：全量重建 → `mkdirSync` → `writeFileSync` | 实现简单、无追加日志，代价是 O(n) 写放大；`mkdirSync(recursive)` 让首次写入自动建目录 |
| `:108-111` | 目录不存在就建 | `createAgent` 只保证 `~/.imooc_claw/memory` 由本函数创建，不依赖外部初始化 |
| `:116-130` | 三个钩子都是"先 `super`，再 `save`" | 必须先让父类更新内存，落盘才是最新状态；`await` 保证顺序 |
| `FileSaver.js:19-123` | 同逻辑但直接访问 `this.storage`/`this.writes` | 早期手写 JS 版；TS 版为了过 `strict` 才加了 `as any` |
| `models.chat-history.service.ts:292-335` | 从 `rawData.storage[threadId]['']` 取检查点，按 `ts` 取最新 | 只认根命名空间 `''`；有多个命名空间（子图）时会漏 |
| `models.chat-history.service.ts:337-420` | 按 `message.id[2]` 判 `HumanMessage`/`AIMessage`/`ToolMessage` | 检查点里存的是序列化后的 LangChain 消息，类型信息在 `id` 数组第 3 位 |

## 7. 踩坑与注意

### 7.1 两份实现并存，改一处必漏另一处

- 现象：`src/FileSaver.ts`（131 行）和 `src/FileSaver.js`（123 行）逻辑几乎一样。
- 根因：`tsconfig.json` 只 `include: ["src"]` 且没有 `allowJs`，`.js` 不会被 `tsc` 编译；`package.json` 的 `main` 指向 `dist/index.js`，而 `index.ts` 引的是 `./FileSaver`（解析到 `.ts`）。等于 `.js` 是死代码。
- 风险：有人改 `.js` 以为生效，实际线上跑 `.ts` 版本；两者变量名已经不同（`result` vs `res`、`saver` vs `this`）。
- 规避：以 `.ts` 为准；本拆解案例只复刻 `.ts` 的行为。

### 7.2 全量覆盖写，写放大明显

- 现象：每次 `put` / `putWrites` 都把整个 `storage`+`writes` 序列化后覆盖写一次。一个多轮工具调用的会话，检查点数量随步数线性增长。
- 后果：长会话下每次 token 增量都可能触发一次几十 KB 到 MB 级的同步写（`writeFileSync` 是阻塞的），会卡住事件循环。
- 规避：生产上换 `@langchain/langgraph-checkpoint-sqlite` 之类的增量后端；本仓库只适合单机演示。

### 7.3 没有并发保护

- 现象：两个请求用同一个 `threadId` 并发跑，两个 `FileSaver` 实例各自 `load` 一份内存，最后 `save` 时后写覆盖先写。
- 后果：丢失另一个会话刚写入的检查点，表现为"聊着聊着历史断片"。
- 规避：前端一个会话同时只允许一个请求（`chatbot/index.tsx:1133` 的 `isRequesting` 就是干这个的），不要在服务端并发复用 `threadId`。

### 7.4 坏文件被静默当成空记忆

- 现象：`load()` 的 catch 只 `console.error`。JSON 被手工改坏、或写入中断留下半个文件时，下次启动会从头开始。
- 后果：用户看到"历史会话消失"，但服务端没有 5xx，日志里只有一行 `加载记忆失败`。
- 规避：备份 `~/.imooc_claw/memory/`；真要修，先用 `JSON.parse` 校验再决定是否删除。

### 7.5 `chat_history` 与 `memory` 可能不一致

- 现象：流式过程中两份文件都在写（`:319-380` 写 `chat_history`，checkpointer 写 `memory`），中途崩进程会导致一边有、一边没有。
- 后果：历史列表里会出现"有正文没思考步骤"或反之，靠 `mergeConversationSources` 兜。
- 规避：不要手工编辑这两份文件；排查时两份一起看。

## 8. 本章验收

- [ ] 能画出 `memory/<threadId>.json` 的 `storage`/`writes` 两层键结构，并说出哪一项是 `Uint8Array`。
- [ ] 能说出 `FileSaver` 相对 `MemorySaver` 只覆写了哪三个方法。
- [ ] 能解释为什么"全量覆盖写"在长会话下会卡事件循环。
- [ ] 能说出 `FileSaver.js` 为什么不生效。
- [ ] `node case/filesaver-demo.mjs` 退出码 0，且输出里能看到"内存版丢失 / 文件版恢复"的对比。
