# 第 10 章 前端对话页

> 拆解对象：`source/apps/webui/src/pages/chatbot/index.tsx`（1772 行）、`service.ts`（324 行）、`style.ts`（231 行）、`data.d.ts`（58 行）。本章路径带 `source/` 前缀。

## 1. 本章目标

- 对话页的三栏布局、会话列表、消息列表、思考链、附件区分别是哪些组件拼的，状态存在哪。
- 一条流式响应在前端是怎么被"按行切分 → 按 type 分派 → 增量写进 message"的，以及停止、错误、恢复各走什么分支。
- 为什么流式期间正文是纯文本、结束后才变 Markdown，以及每来一个 token 就 `setState` 的代价。

## 2. 模块在系统中的位置

```
config/routes.ts:318-321  →  /chatbot  →  pages/chatbot
app.tsx:73,137-138        →  菜单只保留 /welcome、/chatbot、/agents-config

pages/chatbot/index.tsx
├─ 左栏 Conversations      会话列表（chat_history）
├─ 中栏 Bubble.List        消息气泡 + ThoughtChain 思考链 + Sender 输入
└─ 右栏 Folder/FileCard    工作区文件树（workspace/tree、workspace/file）

pages/chatbot/service.ts
├─ streamChatCompletion    POST /models-streaming，读流、切行、回调 onChunk
├─ uploadChatAttachments   POST /models-streaming/attachments
├─ listChatHistory / deleteChatHistory
├─ listSelectableAgents / listSelectableSkills
└─ getWorkspaceTree / getWorkspaceFileContent
```

对话页只消费 `apps/api` 的接口，不直接调用 `agent-core`。

## 3. 源码位置

| 文件 | 字节 | 行数 | 说明 |
|:--|--:|--:|:--|
| `apps/webui/src/pages/chatbot/index.tsx` | 55112 | 1772 | 页面主体；全仓最大的单文件 |
| `apps/webui/src/pages/chatbot/service.ts` | 7773 | 324 | 所有 HTTP 调用与流解析 |
| `apps/webui/src/pages/chatbot/style.ts` | 4851 | 231 | `antd-style` 的 `createStyles`，三栏与气泡的样式令牌 |
| `apps/webui/src/pages/chatbot/data.d.ts` | 1124 | 58 | `ChatMessage`、`ConversationItem`、`AttachmentItem` 等本地类型 |
| `apps/webui/config/routes.ts` | 7891 | — | `:283-313` 配置页、`:318-321` 对话页 |
| `apps/webui/src/app.tsx` | 4976 | 175 | `:73` 可见菜单白名单，`:137-138` 过滤菜单 |

## 4. 关键流程

### 4.1 页面结构（组件 → 数据）

| 区域 | 组件（来自 `@ant-design/x`） | 数据来源 | 代码 |
|:--|:--|:--|:--|
| 左栏会话 | `Conversations` | `conversations`（`listChatHistory`） | `:852-904` |
| 中栏消息 | `Bubble.List` | `messageMap[activeKey]` | `:1691` 起 |
| 思考链 | `ThoughtChain` | `message.thoughtSteps` | `:1450` 起 |
| 输入框 | `Sender` | `inputValue` | `:1535` 起 |
| 附件 | `Attachments` + `FileCard` | `attachmentItems` | `:739` 起、`:437-460` |
| 右栏文件树 | `Folder` + 文件预览 | `workspaceTree` | `:696-716` |

布局用三块 flex 列 + 两个可拖拽分隔条（`resizeHandle`，`style.ts:194-214`），宽度下限 `MIN_LEFT_PANEL_WIDTH=220`、`MIN_RIGHT_PANEL_WIDTH=280`、`MIN_MAIN_PANEL_WIDTH=560`（`:67-69`），布局写入 `localStorage['imooc_claw.chatbot.panel_layout']`（`:47`、`:180-189`）。

### 4.2 一次发送的完整时序

| 序 | 代码位置 | 动作 |
|:--|:--|:--|
| 1 | `:1123-1146` | 守卫：正在请求 / 附件上传中 / 附件失败 / 未选 Agent，任一命中直接 `message.warning` 返回 |
| 2 | `:1148-1170` | 记录目标会话；草稿会话第一次发送时用问题前 20 字做标题 |
| 3 | `:1172-1195` | 插入两条消息：用户消息 + 占位助手消息（`id:''`、`requestId`、`status:'updating'`） |
| 4 | `:1197-1199` | `new AbortController()` 存进 `abortRef`，`setIsRequesting(true)` |
| 5 | `:1202-1273` | `streamChatCompletion(..., { onChunk })`；每个 chunk 只改 `requestId` 匹配的那条消息 |
| 6 | `:1275-1290` | 流正常结束：把残留 `loading` 步骤收尾成 `success`，消息置 `done` |
| 7 | `:1291-1317` | 捕获异常：`AbortError` → 补"已停止生成。"、步骤标 `abort`；其他 → 保留已有正文、步骤标 `error` |
| 8 | `:1318-1324` | `finally`：清 `abortRef`、`setIsRequesting(false)`、静默刷新工作区树 |

### 4.3 五种 chunk 在前端的分派

| `type` | 影响字段 | 代码 |
|:--|:--|:--|
| `thinking_delta` | `rawThinkContent` 追加 → `sanitizeThinkText` → `thinkContent`；按 reasoning key upsert 一条 `深度思考` 步骤 | `:1216-1234` |
| `content_delta` | `content` 追加，`isThinking:false` | `:1235-1240` |
| `thought_step` | 按 `step.key` upsert；reasoning 步骤的 content 用本地 `thinkContent` 兜底 | `:1241-1250` |
| `error` | 保留已有正文，否则用 `chunk.error`；步骤收尾为 `error` | `:1251-1260` |
| `done` | 步骤 `success`，消息 `done` | `:1261-1266` |

`chunk.id` 会覆盖占位消息的 `id:''`（`:1215`），此后服务端返回的会话历史就能与这条前端消息对上。

### 4.4 流解析：按行切 JSON

`service.ts:170-226` 的读流循环：

| 步 | 代码 | 说明 |
|:--|:--|:--|
| 1 | `:195-198` | `response.body.getReader()`，不拿到就抛"未获取到可读流" |
| 2 | `:200-201` | `TextDecoder('utf-8')` + 字符串 `buffer` |
| 3 | `:209-218` | 每次 `read()` 追加到 buffer，调 `flushBuffer()` |
| 4 | `:301-323` | `extractJsonLines`：按 `\r?\n` 切，最后一段留作 `rest`；逐行 `trim` 后 `JSON.parse`，失败**静默跳过** |
| 5 | `:220-225` | 流结束后把 decoder 残余 + 最后一段一起 flush |

因为服务端每帧都以 `\n` 结尾（第 05 章），这里天然按帧切分；`JSON.parse` 失败只可能是半帧或脏数据，跳过即可。

### 4.5 数据形态变化

```
输入框字符串 + 已上传附件
  → request body {input, id, agentName, skillNames, attachments:[{token}]}
  → 服务端 NDJSON 帧（5 类）
  → extractJsonLines → ChatStreamChunk[]
  → message 增量：content 累加 / rawThinkContent 累加 / thoughtSteps 按 key 覆盖
  → 渲染：流式中纯文本（pre-wrap），结束后 XMarkdown
  → 结束后刷新工作区树
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/chatbot-stream-parse.mjs` | 十段演示：`sanitizeThinkText` 六种输入（含被切一半的 `<thi`）、分 6 片喂 NDJSON、坏行跳过、`upsertThoughtStep` 合并、`getReasoningStepKey`、`finalizeThoughtSteps`、`toThoughtChainItems`、`error` 分支、标签被拦腰切成 `<thi | nk>` 时正则的真实漏判、草稿会话 key 形态 |

```bash
node case/chatbot-stream-parse.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴，第 9 段是重点）：

```text
=== 1. sanitizeThinkText：剥掉 <think> 标签 ===
"正常内容"                       → "正常内容"
"<think>推理中</think>"         → "推理中"
"前缀被切 <thi"                  → "前缀被切 "
"<think>完整块</think>尾巴"       → "完整块尾巴"
"<THINK>大写</THINK>"          → "大写"
"没有标签但以 < 结尾 <"              → "没有标签但以 < 结尾 <"

=== 2. 分片喂 NDJSON（模拟网络切断）===
分 6 片接收，最终消费 10 个事件（期望 10）
思考文本    = "先读一下 >配置文件"
回答文本    = "目录里有两个文件：a.txt 与 b.txt。"

=== 3. 容错：坏行跳过，不影响后续 ===
输入 4 行（含 2 行坏数据），解析出 2 条

=== 4. upsertThoughtStep 的合并语义 ===
新增 → 条数 1 {"key":"k1","title":"步骤1","description":"开始","content":"body-1","status":"loading"}
同 key 更新 → {"key":"k1","title":"步骤1","description":"进行中","content":"body-1","status":"success"}

=== 5. getReasoningStepKey ===
空 → reasoning
有 reasoning → x:reasoning
有 reasoning-hit → y:reasoning-hit

=== 6. finalizeThoughtSteps ===
[{"key":"a","status":"abort"},{"key":"b","status":"success"},{"key":"c","status":"abort"}]

=== 7. toThoughtChainItems ===
深度思考             status=success  collapsible=false blink=false
调用工具 ls          status=success  collapsible=true blink=false
生成回答             status=success  collapsible=false blink=false
可折叠（有 content）的条目 = [ 'asst-web-001:tool:ls' ]

=== 8. 错误分支：收到 error 事件 ===
error = 模型调用超时  steps = [{"key":"x","title":"t","status":"error"}]

=== 9. 源码正则的真实局限：标签被切成 <thi | nk> ===
两片分别 sanitize 后拼接 = "先读一下 nk>配置文件"
期望（不残留标签残片）    = "先读一下 配置文件"
是否残留 nk>              = true
左片剥后（<thi 在末尾）  = "先读一下 "
右片剥后（> 在开头）     = ">配置文件"
结论：只处理「末尾残缺前缀」，不处理「开头残缺后缀」，所以标签被拦腰切断时一定漏。

=== 10. 草稿会话 key 形态（index.tsx:261 crypto.randomUUID）===
draft key = 36c2af38-ae8c-4059-8766-58c9d96cced3  长度 = 36

[OK] chatbot-stream-parse 全部断言通过（纯内存，无落盘）
```

第 9 段是这个案例存在的意义：`sanitizeThinkText` 只清理"结尾残留的半个前缀"（`THINK_TAG_PREFIX_PATTERN`，`index.tsx:238`），当模型把 `<think>` 从中间切开、右半片以 `nk>` 开头时，`nk>` 会原样留在正文里（`是否残留 nk> = true`）。这不是案例编的边界，而是 7.x 之外、源码正则本身的真实局限。

第 10 段的 `draft key` 是 `crypto.randomUUID()`（`index.tsx:261`），每次运行都不同；上面贴的是本次运行的值，其余行逐字一致。

## 6. 逐段讲解

> 表格里不带文件名的行号（如 `:1123-1146`）默认指 `apps/webui/src/pages/chatbot/index.tsx`；行内写了文件名的（`service.ts`）以行内为准。

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `index.tsx:41-47` | 欢迎语、三个 localStorage key、URL query key | 所有"用户偏好"都放浏览器本地，服务端不存 UI 状态 |
| `:63-69` | 默认面板宽度与三个下限 | 窄屏下不至于把主区挤没 |
| `:71-154` | 会话→Agent、会话→Skills 两张 map 的读写 | 每个会话可以绑不同的智能体和技能，切换时不互相影响 |
| `:156-209` | 面板布局持久化 + 会话 id 写回 URL | 刷新后还原布局；URL 带 `conversationId` 便于分享/回退 |
| `:211-235` | `TypewriterTitle` 打字机欢迎语 | 纯装饰；用 `setInterval` 逐字显示 |
| `:237-255` | `sanitizeThinkText`：去掉 `<think>`/`</think>`，并清掉被截断的前缀（如 `<thi`） | 模型把思考标签混进正文时，流式切分会在任意位置断开，必须处理"半个标签" |
| `:276-279` | 前端也写死 `WORKSPACE_ROOT` | 文件树给的 `path` 是相对的，前端只在需要拼绝对路径时用它；与后端重复（见 7.4） |
| `:281-312` | 会话分组：今天 / 昨天 / `YYYY-MM-DD` | 只按本地日期算差值，不做时区换算 |
| `:314-327` | 附件大小格式化 | 1024 进制，展示用 |
| `:437-460` | 附件用 `FileCard.List` 渲染，图片传 `src` | 图片可直接预览，其他给文件名/大小/kind |
| `:462-510` | `toRestoredChatMessage`：把服务端历史转成前端消息 | 历史里只有 `rawThinkContent` 时补一条"深度思考"步骤，保证界面一致 |
| `:512-521` | 流式用 `div[pre-wrap]`，结束用 `XMarkdown` | 流式时 Markdown 反复解析代价太高，且半截语法会闪烁 |
| `:530-540` | `REASONING_STEP_KEY='reasoning'` + `getReasoningStepKey` 兼容 `*:reasoning` | 服务端 key 带消息 id 前缀，前端要能复用已有步骤 |
| `:558-579` | `upsertThoughtStep` 按 key 覆盖 | 同一步骤的 loading→success 不该产生两条 |
| `:581-592` | `finalizeThoughtSteps` 把残留 loading 改成 success/error/abort | 防止"永远转圈" |
| `:594-606` | `toThoughtChainItems`：`collapsible` 取决于有无 content，`blink` 取决于 loading | ThoughtChain 的动画/折叠全由这两个布尔控制 |
| `:668-682` | 当前会话选中的 Agent/Skill：存的值必须还在选项里才生效 | 配置页删掉智能体后，旧会话自动回落到第一个可用 Agent |
| `:683-689` | `uploadedAttachments` 只取 `status==='done'` 的 | 上传中的附件不能进请求体 |
| `:739-800` | 单文件上传：逐个 `uploadChatAttachments([file])` | 一次一个，失败只影响该文件 |
| `:852-904` | 加载历史：`listChatHistory` → 分组 → 消息 map | 首次进入要决定激活哪个会话（URL 优先） |
| `:906-945` | 加载可选 Agent/Skill：只保留 `active===1` | 与后端"启用"语义一致 |
| `:947-1005` | 选项变化时清理失效的选择并写回 localStorage | 避免存着不存在的名字 |
| `:1022-1024` | 切换会话只改 `activeKey` | 每个会话的消息都在 `messageMap` 里，切回来即恢复 |
| `:1071-1121` | 思考链展开状态按消息缓存 | 流式刷新时不要重置用户手动展开的步骤 |
| `:1327-1355` | 新建会话：先建草稿，再复制当前 Agent/Skill 选择 | 新会话沿用当前上下文，符合直觉 |
| `:1361-1420` | 删除会话：非草稿才调 `DELETE /history/:id`，失败直接返回 | 删除失败不能假装成功 |
| `service.ts:113-150` | 六个 URL 构造函数，统一补尾斜杠 | `new URL(relative, base)` 要求 base 以 `/` 结尾，否则会吃掉最后一段路径 |
| `service.ts:152-168` | `parseApiResponse` 兼容"有信封"和"裸数据" | 流式接口绕过了拦截器，普通接口有信封 |
| `service.ts:301-323` | `extractJsonLines` | 见 4.4；`catch` 里注释就写着"keep the stream resilient and skip malformed lines" |

## 7. 踩坑与注意

### 7.1 每个 token 都 `setState`，长回答会明显卡

- 现象：`onChunk` 里 `setMessageMap` 用 `map` 重建整个会话数组（`:1209-1271`），每个 `thinking_delta`/`content_delta` 触发一次。
- 后果：一段几千字的回答会产生上千次重渲染；同时 `ThoughtChain`、`Bubble.List`、Markdown 组件都在同一棵树里。
- 规避：流式期间正文是纯文本（`renderMarkdownContent` 的 `isStreaming` 分支），已经是优化；进一步应按帧批量提交（`requestAnimationFrame` 合并）。

### 7.2 `isRequesting` 是全局开关

- 现象：`:1133` `if (isRequesting) return;`，与当前会话无关。
- 后果：一个会话在生成时，切到另一个会话也发不出去，且没有提示（直接 return，不弹 warning）。
- 规避：知道这个限制即可；要并发得把状态改成"按会话"。

### 7.3 占位消息 `id` 是空串

- 现象：`:1187` 新助手消息 `id:''`，直到第一个 chunk 才写入真实 id（`:1215`）。
- 后果：流式期间如果按 id 做 key，React 会认为这是新节点；代码里用 `requestId` 区分（`:1212`），避免了这个坑。
- 规避：改这块代码时保持"用 requestId 定位，不要用 id"。

### 7.4 前端第三份写死的工作区根

- 现象：`index.tsx:276` `WORKSPACE_ROOT = '/Users/sam/.imooc_claw/workspaces'`。
- 后果：与后端两处常量一起构成"三份真相"；换机器时前端拼出的绝对路径不对。
- 规避：文件树里的 `path` 都是相对的，只有在需要展示绝对路径时才用到它；修改时三处一起改（第 08 章 7.4）。

### 7.5 坏帧被静默丢弃

- 现象：`extractJsonLines` 的 `catch` 是空的（`:318-320`）。
- 后果：服务端如果发出半帧（网络中断导致最后一行不完整），这一帧直接消失，界面表现为"少了一段话"且没有任何提示。
- 规避：流结束时 `flushBuffer(true)` 会把最后一段也尝试解析（`:220-225`），能救回"最后一帧没换行"的情况，但救不回 JSON 本身被截断的帧。

### 7.6 停止生成后历史里仍有半截内容

- 现象：`abort()` 只 abort 浏览器请求（`:1357-1359`），服务端循环不受影响（第 05 章 7.6）。
- 后果：前端显示"已停止生成。"，刷新历史却能看到服务端多写了几段。
- 规避：这是协议层限制；前端不会自动重拉历史，肉眼看不出来，但 `chat_history` 与界面会短暂不一致。

## 8. 本章验收

- [ ] 能说出三栏分别由哪些 `@ant-design/x` 组件构成、各自数据来自哪个接口。
- [ ] 能按顺序说出一次发送的 8 步，并指出"占位消息用 requestId 定位"的原因。
- [ ] 能解释五种 chunk 分别改哪些字段。
- [ ] 能说明为什么流式期间不渲染 Markdown，以及这样做的代价。
- [ ] `node case/chatbot-stream-parse.mjs` 退出码 0，半帧/坏 JSON 都被正确处理。
