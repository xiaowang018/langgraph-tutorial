# 第 06 章 CRUD 四件套

> 拆解对象：`source/apps/api/src/{agents,models,tools,skills}/` 四个模块的 controller / service / module / types。本章路径带 `source/` 前缀。

## 1. 本章目标

- 四个模块的 CRUD 骨架为什么几乎一模一样：路由形状、错误码、校验方式、别名兼容。
- 每次写操作其实都是"读整个 JSON → 改一段 → 全量写回"，这个模型带来哪些并发风险。
- 四个 service 之间**不一致**的地方在哪（这类差异最容易在改代码时踩坑）。

## 2. 模块在系统中的位置

```
AppModule（app.module.ts:10）
├── AgentsModule   → /agents   → AgentsService   → ConfigFileService
├── ModelsModule   → /models   → ModelsService   → ConfigFileService
│                    /models-streaming（第 05 章）
├── ToolsModule    → /tools    → ToolsService    → ConfigFileService
└── SkillsModule   → /skills   → SkillsService   → ConfigFileService
                                                    │
                                                    ▼
                                    ~/.imooc_claw/imooc_claw.json
```

四个模块都在自己的 `providers` 里列了 `ConfigFileService`（`agents.module.ts:8`、`models.module.ts:14`、`tools.module.ts:8`、`skills.module.ts:8`），它**不是** `@Global` 单例——每个模块各有一个实例，但指向同一个文件。

## 3. 源码位置

四个模块各一套「controller / service / module / types」，逐个列全（字节数实测，行数用 `splitlines()` 复核）：

| 模块 | 文件（`source/apps/api/src/` 下） | 字节 | 行数 | 职责 |
|:--|:--|--:|--:|:--|
| agents | `agents/agents.controller.ts` | 948 | 34 | 5 条路由，`@Controller('agents')` |
| agents | `agents/agents.service.ts` | 8673 | 308 | 智能体 CRUD、校验、别名兼容 |
| agents | `agents/agents.module.ts` | 341 | 10 | 装配 controller + service + ConfigFileService |
| agents | `agents/agents.types.ts` | 146 | 8 | `AgentDto`（6 字段） |
| models | `models/models.controller.ts` | 948 | 34 | 5 条路由，`@Controller('models')` |
| models | `models/models.service.ts` | 10655 | 370 | 模型 CRUD、`findModelStorageKeyByName` 兼容改名 |
| models | `models/models.module.ts` | 760 | 20 | 多挂了 `ModelsLangchainController` 与四个 service |
| models | `models/models.types.ts` | 185 | 10 | `ModelDto`（8 字段） |
| tools | `tools/tools.controller.ts` | 931 | 34 | 5 条路由，`@Controller('tools')` |
| tools | `tools/tools.service.ts` | 7341 | 264 | 工具配置 CRUD |
| tools | `tools/tools.module.ts` | 334 | 10 | 装配 |
| tools | `tools/tools.types.ts` | 103 | 6 | `ToolDto`（4 字段） |
| skills | `skills/skills.controller.ts` | 991 | 34 | 5 条路由，多一条 `POST install` |
| skills | `skills/skills.service.ts` | 21762 | 734 | Skill 安装 / CRUD / SKILL.md 解析（第 07 章） |
| skills | `skills/skills.module.ts` | 341 | 10 | 装配 |
| skills | `skills/skills.types.ts` | 210 | 12 | `SkillDto`（6 字段）+ `InstallSkillDto` |

配套单测（不在本章逐段讲，但改了 service 必须同步）：

| 文件 | 字节 | 行数 |
|:--|--:|--:|
| `agents/agents.service.spec.ts` | 6253 | 239 |
| `models/models.service.spec.ts` | 8402 | 323 |
| `tools/tools.service.spec.ts` | 4986 | 207 |

补充：`app.controller.ts`（274 字节 / 12 行）+ `app.service.ts`（142 字节 / 8 行）是脚手架自带的 `GET /` 健康检查；`app.module.ts`（519 字节 / 14 行）的 `imports`（第 10 行）把四个业务模块装在一起。

## 4. 关键流程

### 4.1 四套路由的统一形状

| 方法 | 路径 | 入参 | 返回 | 出错 |
|:--|:--|:--|:--|:--|
| GET | `/agents`、`/models`、`/tools`、`/skills` | — | `Dto[]` | 500（配置读不了） |
| GET | `/<资源>/:name` | 路径参数 | `Dto` | 400 名字空 / 404 不存在 |
| POST | `/<资源>` | JSON body | `Dto` | 400 字段不合法 / 409 重名 |
| PUT | `/<资源>/:name` | 路径参数 + body | `Dto` | 400 / 404 / 409 |
| DELETE | `/<资源>/:name` | 路径参数 | `{deleted:true}` | 400 / 404 |

`skills` 多一个 `POST /skills/install`（`skills.controller.ts:19-22`），body 是 `{command}`，第 07 章详讲。

### 4.2 一次 create 的六步（以 agents 为例）

| 步 | 代码位置 | 动作 |
|:--|:--|:--|
| 1 | `agents.controller.ts:19-22` | `@Post()` 把 body 原样当 `unknown` 交给 service |
| 2 | `agents.service.ts:142-176` | `validateAgentPayload` 逐字段校验并归一化 |
| 3 | `:49` | 读整个配置文件 |
| 4 | `:52-57` | 按键名查重，重名抛 409 `AGENT_ALREADY_EXISTS` |
| 5 | `:59-70` | `toStoredAgentConfig` 裁掉 `name`，拼出新 `agents` 对象，写回 |
| 6 | `:69` | 用 `name` + 存储对象拼 DTO 返回 |

### 4.3 校验与错误码

| 资源 | 错误码常量 | 触发条件 |
|:--|:--|:--|
| agents | `INVALID_AGENT_NAME` / `INVALID_AGENT_PAYLOAD` / `AGENT_NOT_FOUND` / `AGENT_ALREADY_EXISTS` | `agents.service.ts:14-17` |
| models | `INVALID_MODEL_NAME` / `INVALID_MODEL_PAYLOAD` / `MODEL_NOT_FOUND` / `MODEL_ALREADY_EXISTS` | `models.service.ts:14-17` |
| tools | `INVALID_TOOL_NAME` / `INVALID_TOOL_PAYLOAD` / `TOOL_NOT_FOUND` / `TOOL_ALREADY_EXISTS` | `tools.service.ts:18-21` |
| skills | `INVALID_SKILL_NAME` / `INVALID_SKILL_PAYLOAD` / `SKILL_NOT_FOUND` / `INVALID_INSTALL_COMMAND`（无 `ALREADY_EXISTS`，安装是幂等覆盖） | `skills.service.ts:44-47` |

错误码放在 `response.error` 里（`api-exception.filter.ts:29-36` 组装），前端 `agents-config/service.ts:56-58` 只判 `code !== 0` 后直接抛 `msg`。

### 4.4 各资源的字段校验差异

| 资源 | 必填字符串 | 0/1 标志 | 特殊 |
|:--|:--|:--|:--|
| agents | `name`、`model`、`description`、`systemPrompt` | `active` | `tools` 必须是 `string[]`（`readStringArray` 要求"每项都是字符串且 trim 后非空"，否则整个数组算非法） |
| models | `name`、`provider`、`id`、`base_url` | `active`、`use_env_api_key` | `api_key` 允许空串（`validateStringField`）；`temperature` 必须是有限数字 |
| tools | `name`、`description` | `active`、`builtin` | 没有别名外的额外字段 |
| skills | `name`（`description`/`source`/`installCommand`/`installedAt` 允许空串） | `active` | `installedAt` 由安装流程写 ISO 字符串 |

### 4.5 数据形态变化

```
HTTP body（宽松 unknown）
  → validate*Payload：必填字符串 trim 后非空、标志位折成 0/1、数组逐项校验
  → toStored*Config：裁掉 name（键名承载），只留业务字段
  → 磁盘 <资源>.<name> = 存储形态
  → to*Dto：补回 name，兼容别名（baseUrl/apiKey/enabled 等）
  → {code:0, data, msg:'success'}
```

### 4.6 四套路由同构但字段不同（差异表）

路由形状一样，字段与行为并不一样。改代码时最容易踩的就是"照着 agents 改 models，忘了它们本来就不同"：

| 维度 | agents | models | tools | skills |
|:--|:--|:--|:--|:--|
| 必填字符串 | `name`、`model`、`description`、`systemPrompt` | `name`、`provider`、`id`、`base_url` | `name`、`description` | `name` |
| 0/1 标志 | `active` | `active`、`use_env_api_key` | `active`、`builtin` | `active` |
| 数组字段 | `tools`（必填，每项 trim 后非空，否则整组非法） | 无 | 无 | 无 |
| 数字字段 | 无 | `temperature`（必须是有限数字） | 无 | 无 |
| 允许空串的字符串 | 无 | `api_key` | 无 | `description`、`source`、`installCommand`、`installedAt` |
| 查重方式 | 只比键名 | 键名**或**内部 `name`（`findModelStorageKeyByName`） | 只比键名 | 键名；安装走 upsert，不报冲突 |
| 是否支持改名 | 支持（重建整个 map） | 支持（同上） | 支持（同上） | 不支持（`name` 被强制回填当前值） |
| 删除副作用 | 只删配置项 | 只删配置项 | 只删配置项 | 删 `~/.imooc_claw/skills/<name>/` 目录 + 配置项 |
| 额外路由 | 无 | 无（流式接口在 `models.langchain.controller.ts`） | 无 | `POST /skills/install` |
| 错误码 | 4 个 | 4 个 | 4 个 | 4 个（无 `ALREADY_EXISTS`，多 `INVALID_INSTALL_COMMAND`） |
| 校验失败文案 | 英文 | 英文 | 英文 | 中文 |
| 存储形态（裁掉的字段） | 去掉 `name` | 去掉 `name` | 去掉 `name` | 去掉 `name` |

这张表直接对应三处真实的实现差异：查重口径不一致（7.3）、`skills` 删除会连目录一起删（7.6 提到的顺序问题）、`skills` 的 update 不能改名（第 07 章 7.5）。

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/mini-crud.mjs` | 以 JSON 文件为存储，复刻四件套骨架：内存路由 + `findAll/findOne/create/update/remove` + 与源码一致的错误码（400/404/409）+ 四类校验文案；最后打印四个错误码常量 |

```bash
node case/mini-crud.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 1. POST /agents（Create）===
status = 200
{
  "code": 0,
  "data": {
    "name": "TestAgent",
    "model": "qwen-max",
    "tools": [
      "FileTools",
      "RunCommand"
    ],
    "description": "拆解演示用的智能体",
    "active": 1,
    "systemPrompt": "你是一个运行在虚拟沙箱里的智能体。"
  },
  "msg": "ok"
}

=== 2. GET /agents（List）===
status = 200  数量 = 1
[
  {
    "name": "TestAgent",
    "model": "qwen-max",
    "tools": [
      "FileTools",
      "RunCommand"
    ],
    "description": "拆解演示用的智能体",
    "active": 1,
    "systemPrompt": "你是一个运行在虚拟沙箱里的智能体。"
  }
]

=== 3. GET /agents/:name（Read）===
status = 200  name = TestAgent
不存在的名字 → status = 404  error = AGENT_NOT_FOUND

=== 4. PUT /agents/:name（Update，含改名）===
status = 200  name = RenamedAgent
更新后的全部 key = [ 'RenamedAgent' ]

=== 5. 校验失败 = 400（逐条）===
非对象                  → 400 INVALID_AGENT_PAYLOAD  Agent config must be a JSON object.
缺 name               → 400 INVALID_AGENT_PAYLOAD  Agent field "name" must be a non-empty string.
tools 不是字符串数组        → 400 INVALID_AGENT_PAYLOAD  Agent field "tools" must be a string array.
active 不是 0/1        → 400 INVALID_AGENT_PAYLOAD  Agent field "active" must be 0 or 1.

=== 6. 冲突 = 409 ===
重建 TestAgent → status = 200  name = TestAgent
重复创建 → status = 409  error = AGENT_ALREADY_EXISTS

=== 7. DELETE /agents/:name ===
status = 200  body = undefined
删除后剩余 = [ 'TestAgent' ]
再次删除 → status = 404  error = AGENT_NOT_FOUND
清空后剩余 = 0

=== 8. 错误码一览（源码常量，前端按它做提示）===
AGENT_NOT_FOUND
AGENT_ALREADY_EXISTS
INVALID_AGENT_PAYLOAD
INVALID_AGENT_NAME

[OK] mini-crud 全部断言通过（沙盒已清理）
```

案例把 `AgentsService` 的读-改-写模型复刻到一个 JSON 文件上，并用内存路由模拟 HTTP，所以输出里能看到真实的状态码与错误码。第 5 段的四条 400 对应 `agents.service.ts:241-278` 的四个校验分支；第 7 段 `body = undefined` 是因为删除只回状态码，与 `agents.controller.ts:29-33` 返回 `{deleted:true}` 的实现细节不同（案例简化了响应体），这一点以源码为准。

## 6. 逐段讲解

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `agents.controller.ts:1` | 从 `@nestjs/common` 引 5 个装饰器 | 一个 controller 只做路由声明，不写业务 |
| `:5` | `@Controller('agents')` | 资源名即路由前缀，四个模块命名完全对齐 |
| `:9-33` | 五个方法全部一行 `return this.xxxService.yyy(...)` | 保持"薄 controller"，便于 service 层单测（`agents.service.spec.ts` 239 行） |
| `:29-33` | `remove` 是 `async`，`await` 后返回 `{deleted:true}` | 删除成功也要有响应体，前端 `parseApiResponse` 需要 JSON |
| `agents.service.ts:11-12` | `RawAgentConfig`/`AgentMap` 类型别名 | 磁盘里是"无 schema 的对象"，只有 DTO 才有强类型 |
| `:23-28` | `findAll`：`Object.entries` + `toAgentDto` | 键名即名字；`toAgentDto` 内部还会抛 500（配置形状坏了） |
| `:46-70` | `create`：校验 → 读 → 查重 → 存储 → 写 → 返回 | 查重必须在写之前，且用同一个 `agents` 快照 |
| `:72-108` | `update` 支持改名：`Object.fromEntries` 重建整个 map | 对象键不能原地改，只能重建；顺序保持原样 |
| `:86-91` | 只有"改名且新名已存在"才 409 | 名称不变时保存不会误报 |
| `:110-127` | `remove`：先确认存在，再解构剔除 | 不存在要 404 而不是静默成功 |
| `:142-176` | `validateAgentPayload` 一次性返回 DTO | 校验与转换合一，避免两套字段列表 |
| `:204-229` | `toAgentDto` 做别名兼容 + 最终形状校验 | 别名（`modelId`/`toolIds`/`enabled`）兼容旧配置；形状不合格抛 500 而不是返回假数据 |
| `:280-299` | `readString` trim 后空串归 `null`；`readStringArray` 要求"长度不变" | 数组里混进 `null`/数字时整组判非法，比静默丢弃更安全 |
| `models.service.ts:246-262` | `findModelStorageKeyByName` 同时匹配键名与内部 `name` | 支持"键名与 name 不一致"的历史数据 |
| `models.service.ts:89-94` | 改名撞名检查 | 与 agents 同构 |
| `tools.service.ts:192-212` | `toToolDto` 里 `readFlag(candidate.builtin) ?? readBooleanAsFlag(candidate.builtin)` | 两次调用同一个字段是笔误，第二个 `readBooleanAsFlag` 永远拿不到值（见 7.2） |
| `skills.service.ts:110-113` | 安装后一个 `SKILL.md` 都没有就 400 | 失败要显式失败，不能写个空配置进去 |
| `skills.service.ts:130-137` | 安装是"覆盖式 upsert"：已存在保留 `active` | 重装不应把用户手动停用的技能重新打开 |
| `skills.service.ts:225-233` | 删除先 `rm` 目录再写配置 | 顺序反了会留下"配置没了但文件还在"的孤儿目录 |
| `agents.service.ts:23,30,46,72,110` | 五个 CRUD 入口：`findAll` / `findOne` / `create` / `update` / `remove` | 顺序就是 REST 的 List / Read / Create / Update / Delete，方法体都只有十几行 |
| `agents.service.ts:129` | `validateName`：`trim` 后为空就 400 | 所有入口第一步，防止 `undefined` 进 `Object.entries` |
| `agents.service.ts:142` | `validateAgentPayload`：一次性返回 DTO | 校验与转换合一，字段列表只维护一处 |
| `agents.service.ts:204` | `toAgentDto`：别名兼容 + 形状校验 | 磁盘上可能是 `modelId`/`toolIds`/`enabled` 的老格式 |
| `agents.service.ts:231` | `toStoredAgentConfig`：去掉 `name` | 键名承载名字，存进去再存一份会不一致 |
| `models.service.ts:23,30,47,73,114` | 五个 CRUD 入口，与 agents 同构 | 唯一差别在 `findOne`/`create`/`update` 都走 `findModelStorageKeyByName` |
| `models.service.ts:134` | `validateName`：模型名不能空 | 与 agents 相同的入口守卫 |
| `models.service.ts:147` | `validateModelPayload`：8 个字段一次收敛 | 比 agents 多 `use_env_api_key` 与 `temperature` 两个带类型的字段 |
| `models.service.ts:202` | `toModelDto`：`baseUrl`/`apiKey`/`useEnvApiKey`/`enabled` 四个别名 | 兼容旧配置；`api_key` 允许空串但必须是字符串 |
| `models.service.ts:246` | `findModelStorageKeyByName`：键名或内部 `name` 都算命中 | 支持"键名与 name 不一致"的历史数据（其他三个模块没这层） |
| `models.service.ts:264` | `toStoredModelConfig`：只留 8 个标准字段 | 读旧写新，逐步把配置收敛到一种形状 |
| `tools.service.ts:27,34,50,76,112` | 五个 CRUD 入口 | 字段最少（4 个），所以整个 service 只有 264 行 |
| `tools.service.ts:131` | `validateName` | 同上 |
| `tools.service.ts:144` | `validateToolPayload`：`name`/`description` + 两个 0/1 | `builtin` 是"内置工具"标记，纯展示字段 |
| `tools.service.ts:192` | `toToolDto`：`enabled` 布尔兼容 | 兼容旧配置；注意 7.2 说的 `builtin` 兼容写错了 |
| `tools.service.ts:214` | `toStoredToolConfig`：只留 4 个字段 | 与 DTO 一一对应，没有别名 |
| `skills.service.ts:56,66,86,172,211` | 五个入口，但 `create` 换成了 `install` | 技能不是"填表创建"，而是"跑 npx 装进来" |
| `skills.service.ts:237` | `validateInstallPayload`：只收非空 `command` 字符串 | 安装参数就一个命令，其余都在后端解析 |
| `skills.service.ts:260` | `parseInstallCommand`：解析 `npx skills add <source> [--skill x]` | 不允许任意命令，只认 skills.sh 的安装格式 |
| `skills.service.ts:336` | `runSkillsInstall`：`execFile('npx', args)` | 参数是数组，免 shell 注入 |
| `skills.service.ts:424` | `parseSkillDocument`：frontmatter + 正文 | 安装与列表共用同一套解析（第 07 章详讲） |
| `skills.service.ts:621` | `toSkillDto`：每次读一次 `SKILL.md` 补描述 | 保证描述与磁盘一致，代价是列表 N 次文件读 |

## 7. 踩坑与注意

### 7.1 四个模块各有一个 `ConfigFileService` 实例，且没有文件锁

- 现象：`ConfigFileService` 不是 `@Global`，四个 module 都写在 `providers` 里；`readConfig` → 改 → `writeConfig` 之间没有锁。
- 后果：两个请求并发写不同资源（例如一个改 `agents`、一个改 `models`）时，后写的那份基于旧快照，会把前一个的修改整个覆盖掉（lost update）。
- 规避：单用户本地工具问题不大；多人/多实例部署必须换成带锁的存储（SQLite 事务或文件锁）。本拆解案例 `mini-crud.mjs` 会把这个窗口显式演示出来。

### 7.2 `tools.service.ts` 里 `builtin` 的布尔兼容是死代码

- 现象：`toToolDto`（`:195-199`）写的是
  `readFlag(candidate.builtin) ?? readBooleanAsFlag(candidate.builtin)`。
- 根因：两次都读 `builtin`，第一次返回 `null` 时第二次也必然返回 `null`（同一个值不可能是布尔又不是 0/1）。想写的应该是 `candidate.enabled` 之类的旧字段。
- 后果：旧配置里 `builtin: true`（布尔）会被人为判成非法，抛 500 `Tool "x" has invalid config shape.`。
- 规避：配置里 `builtin` 只写 `0/1`；修源码时应把第二个参数改成正确的旧字段名。

### 7.3 agents/tools 的查重只看键名，models 会看内部 `name`

- 现象：`agents.service.ts:52`、`tools.service.ts:56` 直接 `if (agents[normalizedName])`；`models.service.ts:53` 用的是 `findModelStorageKeyByName`。
- 后果：如果历史配置里键名是 `a`、内部 `name` 是 `b`，再 `POST /agents` 传 `name: "b"` 会成功，磁盘上出现两个"同名"智能体，前端下拉里出现重复项。
- 规避：手改配置时保证键名与 `name` 一致；或把 agents/tools 的查重也换成按内部 name 找。

### 7.4 删除不级联

- 现象：`DELETE /models/:name` 只删 `models` 段，不检查 `agents.*.model` 是否还引用它。
- 后果：删掉模型后，绑定它的智能体会在 `initStreamModel` 阶段炸（`modelConfig` 为 `undefined`，见第 03 章 7.2）。
- 规避：先改绑智能体再删模型；前端也没做引用检查（第 11 章）。

### 7.5 `description` / `systemPrompt` 是必填，老配置会 500

- 现象：`toAgentDto`（`:215-219`）要求 `description`、`systemPrompt` 都非空；`validateAgentPayload` 同样必填。
- 后果：手工建的最小配置（只写 `model` + `tools`）会在列表接口直接 500 `Agent "x" has invalid config shape.`。
- 规避：建配置时四个字符串字段都给上（可以是占位文案）。

### 7.6 错误码是散落的字符串常量

- 现象：四个 service 各定义一份，没有共享枚举；`INVALID_INSTALL_COMMAND` 只在 skills 出现。
- 后果：前端要按 `error` 分支时得硬编码字符串；改名没有编译期保护。
- 规避：本拆解只在前端 `apps/webui/src/pages/agents-config/service.ts` 用 `msg`，不依赖 `error`；要依赖就把常量提到 `shared/` 下。

## 8. 本章验收

- [ ] 能列出四套路由的 5 个统一形状，以及 skills 多出来的那一个。
- [ ] 能说出一次 `create` 的六步，并指出查重发生在写之前。
- [ ] 能解释为什么"读整个文件再全量写回"在并发下会丢更新。
- [ ] 能说出 `tools.service.ts` 的 `builtin` 兼容写法错在哪。
- [ ] `node case/mini-crud.mjs` 退出码 0，输出里能看到 400/404/409 三类状态码与四条校验文案。
