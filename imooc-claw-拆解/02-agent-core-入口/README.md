# 第 02 章 agent-core 入口

> 拆解对象：`source/packages/agent-core/`。本章所有路径前缀 `packages/agent-core/` 省略，涉及的 API 服务端调用点单独标注。

## 1. 本章目标

- 说清 `createAgent(agentName, options)` 到底按什么顺序做了哪几件事，每一步的入参从哪来。
- 看懂 `readConfigByAgentName` 的返回结构和它的失败口径：什么时候抛错、什么时候返回 `null`。
- 明白 `createAgent` 返回的 `close()` 是在关什么，不关会怎样。

## 2. 模块在系统中的位置

`agent-core` 是纯库，没有 HTTP 入口，唯一的调用方是 `apps/api` 的流式控制器：

```
apps/api/src/models/models.langchain.controller.ts:249
   └─ createAgent(agentName, { threadId, enableThinking:true, skillNames, runtimeContext })
        ├─ readConfigByAgentName(agentName)      ← src/readConfig.ts
        ├─ initStreamModel(config, {...})        ← src/agents.ts（第 03 章）
        ├─ new FileSaver(memory/<threadId>.json) ← src/FileSaver.ts（第 04 章）
        ├─ resolveToolsEnable → createRuntimeBackend（本章）
        ├─ readSelectedSkillContents(skillNames) ← src/readConfig.ts（第 07 章）
        └─ createDeepAgent({ model, systemPrompt, checkpointer, backend, middleware })
```

再往下就是第三方库 `deepagents` 与 `langchain`，本拆解不展开它们的内部实现，只讲本仓库怎么配置它们。

## 3. 源码位置

| 文件 | 字节 | 行数 | 本章用到的部分 |
|:--|--:|--:|:--|
| `src/index.ts` | 11630 | 371 | `createAgent`（320-369）、`createRuntimeBackend`（277-318）、`buildSystemPrompt`（204-221）、路径归一化代理（62-134）、百炼 fileid 中间件（228-275） |
| `src/readConfig.ts` | 2981 | 114 | `readConfigByAgentName`（11-47）、`readSelectedSkillContents`（78-114） |
| `src/agents.ts` | 814 | 25 | `initStreamModel`，第 03 章详讲 |
| `src/FileSaver.ts` | 4255 | 131 | 检查点落盘，第 04 章详讲 |
| `src/index.spec.ts` | 3769 | 147 | 唯一的测试文件，含一个手工 stream 冒烟用例（`it.skip`） |
| `src/test.ts` | 3576 | 137 | 手写调试脚本，`test()` 直接执行，不在测试文件里 |
| `package.json` | 897 | 34 | `main: dist/index.js`，构建产物在 `dist/` |

> `src/index.ts` 里的路径归一化代理（`_normalizeStringArg` / `_normalizeArgs` / `_wrapBackendWithPathNormalization`）占了 73 行，是全包最"绕"的一段：它给 `FilesystemBackend` / `LocalShellBackend` 套了一层 Proxy，把所有字符串参数里的宿主机绝对路径前缀剥掉，改成虚拟路径。

## 4. 关键流程

### 4.1 `createAgent` 的七步

| 步 | 代码位置 | 动作 | 关键入参 |
|:--|:--|:--|:--|
| 1 | `index.ts:330-332` | 用 `homedir()` 拼 `~/.imooc_claw/memory/<threadId>.json`，`new FileSaver(...)` | `threadId` 直接进文件名 |
| 2 | `index.ts:334-337` | `readConfigByAgentName(agentName)`；返回 `null` 就抛 `未找到智能体配置: <name>` | `agentName` |
| 3 | `index.ts:339` | `initStreamModel(config, { enableThinking })` | 配置里的 `modelConfig` |
| 4 | `index.ts:341` | `resolveToolsEnable(toolsEnable, agentConfig.tools)` | 没显式传就用配置里的 `tools` 数组反推 |
| 5 | `index.ts:342-345` | `buildSystemPrompt(systemPrompt, skillNames)` | 基础提示词 + 沙箱护栏 + 选中 Skill 内容 |
| 6 | `index.ts:347` | `createRuntimeBackend(resolvedToolsEnable)` | 按 shell/file 开关建 `LocalShellBackend` 或 `FilesystemBackend` |
| 7 | `index.ts:360-366` | `createDeepAgent({ model, systemPrompt, checkpointer, backend, middleware })` | 上面所有产物 |

最后返回 `{ model, agent, config, close }`（`index.ts:368`），`close` 来自第 6 步的后端，用于关闭 shell 后端。

### 4.2 配置读取的判定顺序

`readConfigByAgentName` 是一条短路链，任一环节不满足就返回 `null`：

| 序 | 代码位置 | 判定 | 不满足时 |
|:--|:--|:--|:--|
| 0 | `readConfig.ts:12-14` | `agentName` 为空 | 抛 `Error('智能体不存在')`，注意这是唯一的抛错分支 |
| 1 | `readConfig.ts:17-21` | 拼 `~/.imooc_claw/imooc_claw.json` | — |
| 2 | `readConfig.ts:25` | `readFileSync` + `JSON.parse` | 进 catch → `console.error` → 返回 `null` |
| 3 | `readConfig.ts:28-32` | `agents` 与 `models` 都存在 | 返回 `null` |
| 4 | `readConfig.ts:33-36` | `agents[agentName]` 存在 | 返回 `null` |
| 5 | `readConfig.ts:37-40` | `agentConfig.model` 是非空字符串 | 返回 `null` |
| 6 | `readConfig.ts:41-42` | 取 `models[modelName]`，不校验其是否存在 | 返回 `modelConfig: undefined` |

返回形态：`{ agentName, agentConfig, modelName, modelConfig, rootConfig }`（`readConfig.ts:42`）。注意第 6 步只"取"不"验"，`modelConfig` 缺失时会一路带到 `initStreamModel` 里炸在 `modelConfig.id` 上。

### 4.3 工具开关与后端类型

`resolveToolsEnable`（`index.ts:177-202`）把"配置里勾了哪些工具名"翻译成三个布尔：

| 配置 `tools` 里的名字 | 打开 | 后端类型 |
|:--|:--|:--|
| `RunCommand` | `shellTools: true` | `LocalShellBackend`（`index.ts:285-300`） |
| `FileTools` | `fileTools: true` | `FilesystemBackend`（`index.ts:302-312`） |
| `WebSearch` | `webTools: true` | 不影响后端选择 |

优先级：`shellTools` 为真时用 `LocalShellBackend`（它本身也能读写文件），否则才降级到 `FilesystemBackend`，两者都关就返回 `backend: undefined`。`tools` 不是数组时三个开关全给 `true`（`index.ts:185-191`），这是"老配置没有 tools 字段"的兜底。

`LocalShellBackend.create` 的参数：`rootDir`、`virtualMode: true`、`inheritEnv: true`、`timeout: 120`（秒）、`maxOutputBytes: 100_000`（`index.ts:286-292`）。

### 4.4 数据形态变化

```
agentName: string
  → { agentName, agentConfig, modelName, modelConfig, rootConfig }
  → systemPrompt: string（基础提示词 + 沙箱护栏 [+ Skill 段落]）
  → resolvedToolsEnable: { fileTools, shellTools, webTools }
  → backend: LocalShellBackend | FilesystemBackend | undefined
  → CreateAgentResult { model, agent, config, close }
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/create-agent-flow.mjs` | 复刻 `createAgent` 的主链：读配置 → 组装 `initStreamModel` 入参 → 判定工具开关与后端类型 → 拼 systemPrompt → 打印 `createDeepAgent` 入参；最后用「空名 / 不存在的名字」两个边界用例印证 7.1 的测试 bug |

```bash
node case/create-agent-flow.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 步骤 0：读取智能体配置 ===
config 读取结果: agent=TestAgent model=qwen-max
modelConfig.api_key = DASHSCOPE_API_KEY（这是环境变量名，不是密钥值）
modelConfig.use_env_api_key = 1 → 运行时取 process.env[api_key]

=== 步骤 1：初始化流式模型（agents.ts:initStreamModel）===
{
  "model": "qwen-max",
  "modelProvider": "openai",
  "configuration": {
    "baseURL": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "apiKey": "process.env[DASHSCOPE_API_KEY]",
    "temperature": 0.7
  },
  "stream": true,
  "modelKwargs": {
    "enable_thinking": true
  }
}

=== 步骤 2：解析工具开关与沙箱 ===
toolsEnable = {"fileTools":true,"shellTools":true,"webTools":false}
backend = LocalShellBackend
backend.opts = {
  "rootDir": "/Users/sam/.imooc_claw/workspaces",
  "virtualMode": true,
  "inheritEnv": true,
  "timeout": 120,
  "maxOutputBytes": 100000
}

--- 已知问题 1：沙箱根目录被写死为 macOS 路径 ---
源码常量 = /Users/sam/.imooc_claw/workspaces
当前平台 = win32
在本机存在吗 = false

=== 步骤 3：拼装 systemPrompt ===
你是一个运行在虚拟沙箱里的智能体。

你运行在一个虚拟沙箱文件系统中，当前目录（./）即为你的工作区根目录。
请直接使用相对路径（如 ./file.txt）进行文件读取、创建和修改。

=== 步骤 4：createDeepAgent 入参 ===
{
  "model": "<initChatModel 返回的实例>",
  "systemPrompt": "<见上>",
  "checkpointer": "FileSaver(<home>\\.imooc_claw\\memory\\demo-thread-0001.json)",
  "backend": "LocalShellBackend"
}

=== 边界用例 ===
空名 → throws: 智能体不存在
不存在的名字 → null（随后 index.ts:335-337 抛「未找到智能体配置」）

[OK] create-agent-flow 全部断言通过（沙盒已清理）
```

输出里的 `/Users/sam/.imooc_claw/workspaces` 是作者本机的真实常量，不是美化后的变量——它就是第 08 章 7.4、第 12 章 7.6 里那条已知问题，照实保留。

注意「空名 → throws: 智能体不存在」与「不存在的名字 → null」这两行：它们正是 7.1 节那个测试用例写错参数的证据——`createAgent('TestAgent')` 拿到的是 `null`，随后抛的是 `未找到智能体配置`。

## 6. 逐段讲解

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `index.ts:1-14` | 引 `node:fs/os/path`、`langchain` 的 `createMiddleware`、`deepagents` 的 `createDeepAgent` + 两个 Backend、本包三个模块 | 入口文件同时承担"装配工厂"职责，所有依赖都在这里落地 |
| `index.ts:16` | `FIXED_WORKSPACE_ROOT = '/Users/sam/.imooc_claw/workspaces'` | 作者本机路径写死，是第 08 章的头号问题；这里决定沙箱根 |
| `index.ts:18-24` | 预先算出去掉尾斜杠、去掉前导斜杠两种形态 | 路径归一化要同时匹配 `/Users/sam/...` 和 `Users/sam/...` 两种模型输出 |
| `index.ts:26-44` | `_normalizeStringArg`：整串等于根 → `'/'`；以根开头 → 剥前缀 | 模型经常把虚拟路径写成宿主机绝对路径，这里在工具调用入参上做纠正 |
| `index.ts:46-60` | `_normalizeArgs`：数组逐项归一化；对象逐字段归一化（只处理一层） | 覆盖 `path`、`paths`、`{ path: ... }` 这类常见入参形状，不递归到底 |
| `index.ts:62-134` | `_wrapBackendWithPathNormalization`：Proxy 拦截所有方法，绑定 `this` 后再归一化入参 | 不修改第三方 Backend 源码，只在调用边界上改参数；`then/catch/finally` 返回 `undefined` 是为了不让 Proxy 被误判成 thenable |
| `index.ts:136-173` | `AttachmentFileReference`、`BailianFileReference`、`CreateAgentOptions`、`CreateAgentResult` | `threadId` 必填、`enableThinking` 默认 `true`、`runtimeContext` 承载附件 fileId |
| `index.ts:177-202` | `resolveToolsEnable` | 显式开关优先；否则按配置里勾选的工具名反推；再否则全开 |
| `index.ts:204-221` | `buildSystemPrompt`：基础提示词 + 沙箱护栏 + Skill 段落 | 护栏把"不要用宿主机绝对路径"写进提示词，与 62-134 的代理形成双保险 |
| `index.ts:223-226` | `getWorkspaceRoot()`：`mkdirSync` 后返回写死的根 | 保证后端构造时目录存在；但也意味着在 Windows 上会真的去建 `D:\Users\sam\...` |
| `index.ts:228-238` | `buildFileReferenceSystemContent`：把非图片附件的 `fileId` 拼成 `fileid://a,fileid://b` | 百炼文档直读的协议要求 system 里带 `fileid://` 引用（第 09 章） |
| `index.ts:240-275` | 中间件只在有 fileId 时创建，`wrapModelCall` 里 `systemMessage.concat(new SystemMessage(...))` | 用 LangChain 中间件而不是改 messages，保证每轮模型调用都带上引用 |
| `index.ts:277-318` | `createRuntimeBackend`：shell 优先，其次 file，都没有就 `undefined` | 三个后端的 `close()` 语义不同，这里统一成 `() => Promise<void>` |
| `index.ts:320-369` | `createAgent` 主流程 | 先落 checkpointer 再读配置：即使配置读取失败，也不会留下半开的 file 句柄（`FileSaver` 只是读文件，无句柄） |
| `index.ts:371` | `export { readConfigByAgentName } from './readConfig'` | 服务端 `models.langchain.controller.ts:18` 直接从这里导入，避免再依赖内部路径 |
| `readConfig.ts:12-14` | 空名抛 `智能体不存在` | 唯一抛错分支，也是第 7.1 节测试 bug 的焦点 |
| `readConfig.ts:28-32` | `agents`、`models` 任一缺失就 `null` | 把"配置文件结构不对"和"没有这个智能体"合并成同一个 `null`，调用方无法区分 |
| `readConfig.ts:43-46` | catch 里 `console.error` + `return null` | 吞掉异常，只留日志；服务端因此只能报 `未找到智能体配置` |

## 7. 踩坑与注意

### 7.1 `index.spec.ts` 的"空名抛错"用例本身写错了（源码 bug）

- 现象：`src/index.spec.ts:134-141` 的用例名叫 `throws when agentName is empty`，断言 `rejects.toThrow('智能体不存在')`，但传的是 `createAgent('TestAgent', {...})`——非空字符串。
- 根因：`readConfigByAgentName` 只在 `!agentName` 时抛 `智能体不存在`（`readConfig.ts:12-14`）；传 `'TestAgent'` 会走到 `index.ts:334-337`，配置里没有该智能体时抛的是 `未找到智能体配置: TestAgent`。
- 附加问题：`'TestAgent'` 这个名字来自作者本机 `~/.imooc_claw/imooc_claw.json`（`models.langchain.controller.ts:212` 也把它当默认 agent 名），换一台机器必然读不到。
- 结论：用例意图（空名抛错）与断言一致，**参数写错了**。两种修法：把参数改成 `''` 触发空名分支；或把断言改成 `未找到智能体配置` 并把用例重命名。本拆解不改 `source/`，只记录。
- 规避：跑测试前先接受这条会失败；要看 agent-core 真实行为，用本章案例或 `src/test.ts`（需要真实模型配置，无密钥跑不通）。

### 7.2 `readConfigByAgentName` 把所有失败都变成 `null`

- 现象：JSON 语法错误、权限不足、结构缺失、智能体不存在，全都是 `null`。
- 后果：服务端只能抛一个笼统的 `未找到智能体配置: xxx`，排查时容易误判成"名字写错"。
- 规避：看服务端日志里的 `console.error` 原始堆栈；或直接用本章案例的复刻逻辑打印每一步判定。

### 7.3 `modelConfig` 缺失不报错，直到建模型时才炸

- 现象：`readConfig.ts:41-42` 只是 `modelsConfig[modelName]`，取不到就是 `undefined`，函数仍返回"成功"。
- 后果：`initStreamModel` 里 `modelConfig.id` 直接抛 `TypeError: Cannot read properties of undefined`，错误信息与本意（模型名写错）完全对不上。
- 规避：配置里 `agents.<name>.model` 必须能在 `models` 下找到同名项；第 06 章的 CRUD 也不校验这层引用关系。

### 7.4 `close()` 必须被调用

- 现象：`createRuntimeBackend` 在 shell 模式下返回的 `close` 是 `backend.close()`；`models.langchain.controller.ts:481-489` 在 `finally` 里调用，并捕获异常。
- 后果：不调用时 `LocalShellBackend` 的进程/句柄不会释放，长时间流式会话会攒住资源。
- 规避：任何自己写 `createAgent` 调用方，都要在 `finally` 里 `await close()`。

### 7.5 Windows 上的沙箱根目录

- 现象：`index.ts:16` 的 `/Users/sam/...` 在 Windows 上被 `path`/`fs` 当成"当前盘符下的相对根"，`mkdirSync` 会创建 `D:\Users\sam\.imooc_claw\workspaces`。
- 后果：不报错，但工作区落在意料之外的位置；`_normalizeStringArg` 的路径剥离也跟着失效。
- 规避：改成 `path.join(os.homedir(), '.imooc_claw', 'workspaces')`（源码修复，见第 08 章），或在本机只跑不依赖沙箱的案例。

## 8. 本章验收

- [ ] 能按顺序说出 `createAgent` 的七步，并指出第几步可能抛错、抛什么。
- [ ] 能写出 `readConfigByAgentName` 的六条判定，并说明哪一条是唯一抛错分支。
- [ ] 能解释 `resolveToolsEnable` 的三个布尔与两种 Backend 的对应关系，以及 `close()` 该在哪调用。
- [ ] 能说明 `index.spec.ts`「空名抛错」用例为什么必失败，以及两种修法。
- [ ] `node case/create-agent-flow.mjs` 退出码 0，输出里能看到七步的中间产物。
