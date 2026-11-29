# 第 03 章 模型接入层

> 拆解对象：`source/packages/agent-core/src/agents.ts` 与 `source/apps/api/src/models/models.service.ts`。本章路径带 `source/` 前缀。

## 1. 本章目标

- 一份"模型配置"到底有哪些字段、哪些必填、存在哪。
- `initStreamModel` 把它们翻译成 `initChatModel` 的哪些参数，尤其是 `use_env_api_key`、`modelKwargs.enable_thinking`、`stream`。
- 服务端的 `ModelsService` 如何校验、别名兼容、按名字改键，保证配置能被 `agent-core` 正确读到。

## 2. 模块在系统中的位置

模型接入是"配置 → SDK 客户端"的一层翻译，被 `createAgent` 调用，自身不做 HTTP 请求：

```
apps/api/src/models/models.service.ts        （配置 CRUD，管 models 段的读写）
        │ 写入
        ▼
~/.imooc_claw/imooc_claw.json 的 models.<name> = { id, provider, base_url, api_key, use_env_api_key, temperature, active }
        │ 读取
        ▼
packages/agent-core/src/readConfig.ts:41-42  取出 modelConfig
        │
        ▼
packages/agent-core/src/agents.ts:initStreamModel(config, { enableThinking })
        │
        ▼
langchain 的 initChatModel(...)  →  deepagents 的 createDeepAgent({ model })
```

前端 `apps/webui/src/pages/agents-config/models/index.tsx` 只负责把这套字段填进表单（第 11 章），不参与调用。

## 3. 源码位置

| 文件 | 字节 | 行数 | 本章用到的部分 |
|:--|--:|--:|:--|
| `packages/agent-core/src/agents.ts` | 814 | 25 | 全文件即 `initStreamModel` |
| `apps/api/src/models/models.service.ts` | 10655 | 370 | 校验（147-174）、别名兼容（202-244）、按名找键（246-262）、存储形态（264-275） |
| `apps/api/src/models/models.types.ts` | 185 | 10 | `ModelDto` 字段定义 |
| `apps/api/src/models/models.controller.ts` | 948 | 34 | `/models` 五个路由，透传给 service |
| `apps/api/src/models/models.service.spec.ts` | 8402 | 323 | 服务层单测（本机跑法见第 12 章） |
| `apps/api/src/models/models.langchain.controller.ts` | 19860 | 660 | 调用 `createAgent` 时把 `enableThinking` 固定为 `true`（`:251`） |

## 4. 关键流程

### 4.1 配置字段与用途

| 字段 | 类型 | 谁写 | 谁读 | 用途 |
|:--|:--|:--|:--|:--|
| `id` | string，必填 | 前端表单 → `models.service.ts:165` | `agents.ts:5` | 传给 `initChatModel` 的**模型名**（如 `qwen-plus`） |
| `provider` | string，必填 | 同上`:163` | `agents.ts:6` → `modelProvider` | 决定用哪个 LangChain provider 适配器 |
| `base_url` | string，必填 | 同上`:166` | `agents.ts:7` → `configuration.baseURL` | 兼容 OpenAI 协议的第三方网关 |
| `api_key` | string，必填（可为空串） | 同上`:167` | `agents.ts:8,17` | 密钥本身，或"环境变量名"（见 4.3） |
| `use_env_api_key` | `0 \| 1`，必填 | 同上`:168-171` | `agents.ts:9` | 1 表示 `api_key` 字段里存的是环境变量名 |
| `temperature` | number，必填 | 同上`:172` | `agents.ts:10,18` | 采样温度 |
| `active` | `0 \| 1` | `models.service.ts:164` | 前端筛选"已启用"（`agents/index.tsx:78`） | 停用的模型不出现在 Agent 的模型下拉里 |

配置文件里这条记录的键名是"模型配置名"（前端叫 `name`），`id` 是另一回事。这个双名结构是第 11 章 `agents-config/service.ts:87` 要来回映射的原因。

### 4.2 `initStreamModel` 的参数翻译

| 代码位置 | 配置来源 | 传给 `initChatModel` 的位置 |
|:--|:--|:--|
| `agents.ts:5,13` | `modelConfig.id` | 第一个参数 `modelName` |
| `agents.ts:6,14` | `modelConfig.provider` | `modelProvider` |
| `agents.ts:7,16` | `modelConfig.base_url` | `configuration.baseURL` |
| `agents.ts:8-9,17` | `api_key` + `use_env_api_key` | `configuration.apiKey` |
| `agents.ts:10,18` | `temperature` | `configuration.temperature` |
| `agents.ts:20` | 固定 `true` | `stream: true` |
| `agents.ts:11,21-23` | `extraConfig.enableThinking` | `modelKwargs.enable_thinking` |

`stream: true` 是写死的，所以这个函数叫 `initStreamModel`——它只产出"流式模型"。`enable_thinking` 放在 `modelKwargs` 里而不是顶层，是 OpenAI 兼容接口透传额外字段的惯用位置（通义/百炼系的 `enable_thinking` 就是这么传的）。

### 4.3 `use_env_api_key` 的真实语义

```
use_env_api_key === 1  →  configuration.apiKey = process.env[ api_key 字段的值 ]
use_env_api_key === 0  →  configuration.apiKey = api_key 字段的值（明文）
```

也就是说 `use_env_api_key=1` 时，`api_key` 字段里存的是**变量名**（例如 `DASHSCOPE_API_KEY`），不是密钥。判断用的是严格相等 `=== 1`（`agents.ts:9`），字符串 `"1"` 不算。

### 4.4 服务端读取时的别名兼容

`toModelDto`（`models.service.ts:202-244`）对旧配置做了双写兼容：

| 标准字段 | 兼容别名 | 代码 |
|:--|:--|:--|
| `base_url` | `baseUrl` | `:207-208` |
| `api_key` | `apiKey` | `:209-211` |
| `use_env_api_key` | `useEnvApiKey`（布尔） | `:212-215`，缺省补 `1` |
| `active` | `enabled`（布尔） | `:217-218` |

布尔一律折算成 `0/1`（`readBooleanAsActive`，`:367-369`）。写回时只用标准字段（`toStoredModelConfig`，`:264-275`），相当于读旧写新、逐步收敛格式。

### 4.5 数据形态变化

```
前端表单 ModelItem { id, name, provider, model, baseUrl, apiKey, useEnvApiKey, temperature, enabled }
  → POST/PUT body（后端字段名）{ name, provider, active, id, base_url, api_key, use_env_api_key, temperature }
  → 磁盘 models.<name> = 标准字段（无 name，键名即名字）
  → GET 响应 ModelDto[]（补回 name）
  → initStreamModel → initChatModel 参数对象
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/init-stream-model.mjs` | 四段验证：`enableThinking` 开关、`use_env_api_key=0` 的内联密钥分支、完整请求体（endpoint + body 键 + 值）、`[DRY_RUN]` 本地回环；检测到 `LLM_API_KEY` 才真发请求 |

```bash
node case/init-stream-model.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 1. enableThinking = true ===
{
  "modelName": "qwen-max",
  "options": {
    "modelProvider": "openai",
    "configuration": {
      "baseURL": "https://dashscope.aliyuncs.com/compatible-mode/v1",
      "apiKey": "<env:DASHSCOPE_API_KEY>",
      "temperature": 0.7
    },
    "stream": true,
    "modelKwargs": {
      "enable_thinking": true
    }
  }
}

=== 2. enableThinking = false ===
modelKwargs = {"enable_thinking":false}

=== 3. use_env_api_key = 0（直接内联密钥）===
apiKey 取值方式 = 内联原值

=== 4. 请求结构 ===
endpoint = https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions
body 的键 = model, messages, stream, temperature, enable_thinking
body = {
  "model": "qwen-max",
  "messages": [
    {
      "role": "user",
      "content": "用一句话说明 LangGraph 的 checkpoint 是什么"
    }
  ],
  "stream": true,
  "temperature": 0.7,
  "enable_thinking": true
}

[DRY_RUN] 未检测到 LLM_API_KEY，不向外网发起请求
[DRY_RUN] 本地回环收到的请求:
  method = POST
  url    = /chat/completions
  body   = {"model":"qwen-max","messages":[{"role":"user","content":"用一句话说明 LangGraph 的 checkpoint 是什么"}],"stream":true,"temperature":0.7,"enable_thinking":true}
[DRY_RUN] 本地回环响应状态 = 200
[DRY_RUN] 响应片段 = "data: {\"choices\":[{\"delta\":{\"content\":\"ok\"}}]}\n\ndata: [DONE]\n\n"

[OK] init-stream-model 全部断言通过
```

说明：`[DRY_RUN]` 那几行里的 `data: .../data: [DONE]` 是案例自建本地回环服务返回的 mock 片段，用来说明"发出去的请求长什么样"，不是本仓库的帧格式（第 05 章会讲本仓库用的是 NDJSON，而这里模拟的是 OpenAI 兼容接口自己的 SSE 响应）。

## 6. 逐段讲解

### 6.1 `agents.ts`

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `:1` | `import { initChatModel } from 'langchain'` | 用统一入口按 provider 动态选适配器，避免自己 if/else 引一堆包 |
| `:3` | 参数全用 `any` | 配置来自 JSON，类型在运行时才有；代价是字段缺失只能炸在运行时 |
| `:4-10` | 一次性解构出 5 个模型字段 + `enableThinking` | 后续只做映射，不再判空，所以缺字段会直接 `TypeError`（见 7.2） |
| `:13-19` | `initChatModel(modelName, { modelProvider, configuration, stream, modelKwargs })` | `configuration` 是 OpenAI 兼容层的公共出口：`baseURL`/`apiKey`/`temperature` 都在这 |
| `:17` | `modelUseEnvApiKey ? process.env[modelApiKey] : modelApiKey` | 让密钥可以只存在环境变量里，配置文件不落明文 |
| `:20` | `stream: true` | 上层 `streamEvents` 必须拿到流式模型，否则事件不会逐块产生 |
| `:21-23` | `modelKwargs.enable_thinking` | 思考开关按请求传，同一个模型配置可以被不同会话复用不同开关 |

### 6.2 `models.service.ts`

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `:14-17` | 四个错误码常量 | 前端按 `error` 字段区分 404/409/400，比读 `msg` 文案稳 |
| `:23-28` | `findAll`：`Object.entries(config.models)` → DTO | 键名即名字，所以遍历时把键当 `name` 传进去 |
| `:30-45` | `findOne`：先校验名字，再按"键名或内部 name"找 | 支持改名后仍能按新名字查到 |
| `:47-71` | `create`：校验 → 查重 → 写回 | 查重用 `findModelStorageKeyByName`（`:246-262`），键名和内部 `name` 都算 |
| `:73-112` | `update`：允许改名；改名时把对象键也换掉 | 用 `Object.fromEntries(...)` 重建整个 `models`，保证顺序与内容一致 |
| `:89-94` | 改名撞名才报 409 | 名称不变、只改内容的保存不会误报冲突 |
| `:114-132` | `remove`：按 storage key 删除 | 先按名字解析出真实键，再解构剔除 |
| `:147-174` | `validateModelPayload` 一次性收敛所有字段 | 校验集中在一处，controller 不写任何判断 |
| `:167` | `api_key` 只要求"是字符串" | 允许空串，因为 `use_env_api_key=1` 时它存的是变量名，也允许先建后填 |
| `:220-232` | DTO 组装后统一做一次形状校验，不合格抛 500 | 把"磁盘上被人手改坏"的情况显式暴露，而不是返回半个对象 |
| `:342-365` | `readString` 会 `trim` 且空串归 `null`；`readNullableString` 不 trim 成空 | 名字类字段不能是空白；密钥类字段允许空串原样保留 |

## 7. 踩坑与注意

### 7.1 `use_env_api_key` 填 1/true 的歧义

- 现象：字段名叫 `use_env_api_key`，直觉会填 `1` 当布尔用；但代码里 `1` 的含义是"`api_key` 存的是变量名"，随后 `process.env[api_key]` 取值。
- 后果：如果 `api_key` 里直接放了密钥又开了 `1`，`process.env['sk-xxx']` 是 `undefined`，请求头里 `Authorization: Bearer undefined`，报 401。
- 规避：要么 `use_env_api_key=0` + 明文密钥，要么 `use_env_api_key=1` + 变量名。本拆解文档从不抄密钥值，只写变量名。

### 7.2 `modelConfig` 缺失时的报错不可读

- 现象：`agents.ts:5` 直接 `modelConfig.id`，而 `packages/agent-core/src/readConfig.ts:41-42` 允许 `modelConfig` 为 `undefined`。
- 后果：`TypeError: Cannot read properties of undefined (reading 'id')`，与"模型名写错"这个真实原因无关。
- 规避：建完模型后在配置里核对 `agents.<name>.model` 与 `models` 下的键名完全一致（区分大小写、区分首尾空格——`readString` 会 trim 键名以外的地方，但键名本身不 trim）。

### 7.3 `temperature` 只接受 number

- 现象：`models.service.ts:359-361` 要求 `typeof value === 'number' && Number.isFinite(value)`；前端传字符串 `"0.7"` 会 400（`Model field "temperature" must be a finite number.`）。
- 后果：手写 curl 或旧前端容易踩。
- 规避：前端 `models/index.tsx:85` 用 `?? 0.7` 兜底，后端不会替你转字符串。

### 7.4 明文密钥落在用户目录

- 现象：`toStoredModelConfig`（`:264-275`）把 `api_key` 原样写进 `~/.imooc_claw/imooc_claw.json`。
- 后果：该文件是明文 JSON，任何能读用户目录的进程都能看到密钥；仓库 `source/.gitignore` 只忽略 `.env*`，不覆盖这个路径（它在用户主目录，不在仓库内）。
- 规避：优先 `use_env_api_key=1`；不要把该文件拷进任何仓库或截图。

### 7.5 pnpm 的 peer 冲突（本机实测背景）

- 现象：`packages/agent-core` 依赖里同时有 `deepagents`、`langchain 1.5.4`、`@langchain/langgraph 1.4.4`、`@langchain/core ^1.2.4`，安装时出现一批 peer 警告。
- 为什么没炸：`source/.npmrc:3-4` 设了 `strict-peer-dependencies=false` + `auto-install-peers=true`，警告不升级为失败。
- 规避：这属于"能装上、能编译、能跑测试"的前提；具体哪 12 条、有无影响运行，以第 12 章汇总的结论为准。

## 8. 本章验收

- [ ] 能列出模型配置的 7 个字段，并说出 `id` 与配置键名的区别。
- [ ] 能解释 `use_env_api_key` 的两种取值分别让 `apiKey` 从哪里来。
- [ ] 能说出 `initStreamModel` 里哪两个参数是写死的（`stream: true`、`enable_thinking` 来自入参）。
- [ ] 能解释 `update` 改名时为什么要重建整个 `models` 对象。
- [ ] `node case/init-stream-model.mjs` 退出码 0，无密钥时输出带 `[DRY_RUN]`。
