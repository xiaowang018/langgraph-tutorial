# 第 01 章 仓库骨架与配置中心

> 拆解对象：`source/`（ImoocClaw 原样副本，只读）。本章涉及的文件均在 `source/` 下，路径前缀省略。

## 1. 本章目标

- 说清这个仓库是怎么组织的：pnpm workspace、两个应用（`apps/api`、`apps/webui`）加一个核心包（`packages/agent-core`），以及三者谁依赖谁。
- 找到整个产品的"单一配置源"：`~/.imooc_claw/imooc_claw.json`，说清它的结构、谁读、谁写、文件不存在时怎么办。
- 看懂配置写入为什么要"先写临时文件再 rename"，以及这一层为什么还要配一个全局响应拦截器和一个全局异常过滤器。

## 2. 模块在系统中的位置

配置中心不是独立服务，是 `apps/api` 里一个被所有业务 service 注入的 provider。两条独立的读取链路都指向同一个 JSON 文件，这是本仓库最重要的一个结构性事实：

```
Web 前端（agents-config / chatbot）
   │  HTTP
   ▼
apps/api 的 Controller（agents / models / tools / skills）
   │  依赖注入
   ▼
*.service.ts ──► ConfigFileService.readConfig() / writeConfig()
   │                        │
   │                        ▼
   │              ~/.imooc_claw/imooc_claw.json   ← 单一配置源
   │                        ▲
   ▼                        │ fs.readFileSync，自己解析
models.langchain.controller.ts ──► @imooc-claw/agent-core
                                    └─ readConfigByAgentName()
                                    └─ readSelectedSkillContents()
```

要点：`agent-core` **没有**复用 `ConfigFileService`，它用 `fs.readFileSync` 自己读同一个文件（见第 04 节表格与第 07 章）。所以配置文件格式是这两个包之间的隐式契约，改字段名要两边一起改。

## 3. 源码位置

### 3.1 仓库根（脚手架 + 工作区声明）

| 文件 | 字节 | 行数 | 说明 |
|:--|--:|--:|:--|
| `package.json` | 288 | 18 | 私有根包；`workspaces` 声明 `apps/*`、`packages/*`；`pnpm.onlyBuiltDependencies` 只放行 `@nestjs/core`、`@swc/core` |
| `pnpm-workspace.yaml` | 40 | 3 | `packages: apps/* → packages/*`，pnpm 真正认的工作区声明 |
| `.npmrc` | 106 | 4 | `node-linker=hoisted`、`shared-workspace-lockfile=true`、`strict-peer-dependencies=false`、`auto-install-peers=true` |
| `.gitignore` | 96 | 12 | 忽略 `node_modules/`、`dist/`、`build/`、`coverage/`、`.env*`（保留 `.env.example`） |
| `pnpm-lock.yaml` | 896043 | — | 锁文件，体积接近 0.9 MB，说明依赖面很宽 |

### 3.2 三个子包的 `package.json`

| 文件 | 字节 | 行数 | 关键字段 |
|:--|--:|--:|:--|
| `apps/api/package.json` | 2178 | 77 | `name` 仍是脚手架默认的 `nest-typescript-starter`；依赖 `@imooc-claw/agent-core: workspace:*`；脚本 `start` / `start:dev` / `build` / `test` |
| `apps/webui/package.json` | 3638 | 124 | `name` 仍是 `ant-design-pro`、`version 6.0.0-beta.4`；`start:dev` 带 `UMI_ENV=dev MOCK=none max dev` |
| `packages/agent-core/package.json` | 897 | 34 | `main: dist/index.js`；`build: tsc -p tsconfig.json`；`test: jest --config ./jest.config.cjs`；依赖 `deepagents`、`langchain`、`@langchain/langgraph` |

> 判断哪些是"本产品新写的"：`apps/webui/src` 下 `dashboard/`、`form/`、`list/`、`profile/`、`account/`、`user/`、`result/`、`exception/` 这一大批是 ant-design-pro 模板自带的演示页；本项目真正新增且在 `config/routes.ts` 里保留的是 `/welcome`、`/chatbot`、`/agents-config/*`（`routes.ts:283`、`routes.ts:318`）。`apps/api` 则是完整的 NestJS 脚手架骨架（`main.ts`/`app.module.ts`/`app.controller.ts`）上长出来的业务模块。

### 3.3 配置中心与全局装配（本章核心）

| 文件 | 字节 | 行数 | 作用 |
|:--|--:|--:|:--|
| `apps/api/src/shared/config-file.service.ts` | 2859 | 102 | 配置文件的读、写、归一化、原子替换 |
| `apps/api/src/main.ts` | 556 | 15 | 全局拦截器 + 全局过滤器 + 监听 3000 |
| `apps/api/src/app.module.ts` | 519 | 14 | 装配 Agents / Models / Tools / Skills 四个模块 |
| `apps/api/src/common/interceptors/api-response.interceptor.ts` | 813 | 34 | 统一成功响应 `{code:0,data,msg}`，白名单放行流式接口 |
| `apps/api/src/common/filters/api-exception.filter.ts` | 3147 | 123 | 统一错误响应 `{code:status,data:null,msg,error}` |
| `apps/api/src/common/interfaces/api-response.interface.ts` | 96 | 6 | `ApiResponse<T>` 类型定义 |

## 4. 关键流程

### 4.1 一次读取配置：从文件到对象

| 步骤 | 代码位置 | 发生了什么 | 数据形态 |
|:--|:--|:--|:--|
| 1 | `config-file.service.ts:26-30` | 构造时算出配置路径（`homedir()/.imooc_claw/imooc_claw.json`） | `string` |
| 2 | `config-file.service.ts:37` | 先确保目录存在 | 目录被 `mkdir -p` |
| 3 | `config-file.service.ts:40-42` | 读文件并 `JSON.parse` | `unknown` |
| 4 | `config-file.service.ts:43-45` | 不是纯对象就抛错（数组、`null`、字符串都拒绝） | 校验失败 → `Error` |
| 5 | `config-file.service.ts:47` | `normalizeRootConfig` 补齐四类容器 | `RootConfig`，`agents/models/tools/skills` 一定是对象 |
| 6 | `config-file.service.ts:49-52` | 文件不存在（ENOENT）时写默认配置并返回 | 磁盘出现新文件，返回值是默认对象 |

### 4.2 一次写入配置：为什么必须 tmp → rename

| 步骤 | 代码位置 | 发生了什么 |
|:--|:--|:--|
| 1 | `config-file.service.ts:61` | 先归一化，保证写回去的结构合法 |
| 2 | `config-file.service.ts:62` | `JSON.stringify(normalized, null, 2)` 再加一个换行 |
| 3 | `config-file.service.ts:63` | 临时文件名带上 `randomUUID()`，同目录 |
| 4 | `config-file.service.ts:65-66` | `writeFile(tempPath)` 后 `rename(tempPath, configPath)` |

`rename` 在同一文件系统内是原子操作，因此进程在写入中途被杀，磁盘上的旧配置不会被截断成半个 JSON。这里没有做 fsync，也没有保留旧文件备份，进程崩溃最多丢"最后一次写入"。

### 4.3 启动与一次 HTTP 请求的装配顺序

| 阶段 | 代码位置 | 行为 |
|:--|:--|:--|
| 启动 | `main.ts:7-9` | `NestFactory.create(AppModule)`，logger 级别显式给到 `debug` |
| 启动 | `main.ts:10` | `app.enableCors()`，前端 8000 调后端 3000 靠它 |
| 启动 | `main.ts:11` | 注册全局拦截器 `ApiResponseInterceptor` |
| 启动 | `main.ts:12` | 注册全局过滤器 `ApiExceptionFilter` |
| 启动 | `main.ts:13` | `listen(3000)` |
| 请求 | `api-response.interceptor.ts:21-23` | `url` 精确等于 `/models-streaming` 时直接放行 |
| 请求 | `api-response.interceptor.ts:25-31` | 否则包成 `{code:0,data,msg:'success'}` |
| 异常 | `api-exception.filter.ts:17-19` | 响应头已发出就直接返回，不再二次写 |
| 异常 | `api-exception.filter.ts:21-27` | `HttpException` 取自带状态码，其余一律 500 |
| 异常 | `api-exception.filter.ts:29-36` | 组装 `{code,data:null,msg,error}` 并按状态码写出 |

### 4.4 数据形态变化（配置文件 → 前端）

```
磁盘 JSON（可能缺字段）
  → RootConfig（四类容器保证是对象）
  → ModelDto[] / AgentDto[] / ToolDto[] / SkillDto[]（字段裁剪、类型收敛）
  → {code:0, data:[...], msg:'success'}（拦截器加壳）
  → 前端 agents-config/service.ts 里的 map（后端 name → 前端 id）
```

## 5. 案例代码

| 文件 | 演示什么 | 依赖 |
|:--|:--|:--|
| `case/parse-workspace.mjs` | 解析 `pnpm-workspace.yaml` 与三个 `package.json`，打印应用/包依赖图 | 仅 Node 内置模块 |
| `case/config-file.mjs` | 复刻 `config-file.service.ts`：读写、归一化、ENOENT 建默认文件、tmp→rename 原子写 | 仅 Node 内置模块 |

在章节目录下运行（`case/` 与 `README.md` 同级）：

```bash
node case/parse-workspace.mjs
node case/config-file.mjs
```

真实 stdout（本机 Node v24.11.1，两个文件均退出码 0；全文照贴）：

`node case/parse-workspace.mjs`：

```text
=== 1. pnpm-workspace.yaml ===
{
  "packages": [
    "apps/*",
    "packages/*"
  ]
}

=== 2. workspace 里的包 ===
apps/api                     name=nest-typescript-starter  deps= 6  workspace:@imooc-claw/agent-core
apps/webui                   name=ant-design-pro           deps=17  workspace:-
packages/agent-core          name=@imooc-claw/agent-core   deps= 9  workspace:-

=== 3. workspace 内部依赖图 ===
nest-typescript-starter  ->  @imooc-claw/agent-core   (packages/agent-core)

=== 4. 根 package.json ===
workspaces = ["apps/*","packages/*"]
scripts.build = npm run build -w packages/agent-core

[OK] parse-workspace 全部断言通过
```

`node case/config-file.mjs`：

```text
=== 1. 首次读取（文件不存在）===
文件已生成: true
内容: {"agents":{},"models":{},"tools":{},"skills":{}}

=== 2. normalizeRootConfig 对脏数据的处理 ===
输入: {"agents":"not-an-object","models":null,"tools":[1,2],"skills":{"s1":{"active":1}},"extra":"keep-me"}
输出: {"agents":{},"models":{},"tools":{},"skills":{"s1":{"active":1}},"extra":"keep-me"}

=== 3. 原子写 ===
临时文件路径模式: imooc_claw.json.<uuid>.tmp
写入后临时文件是否残留: false
目标文件已存在: true

=== 4. 落盘格式 ===
{
  "agents": {
    "TestAgent": {
      "model": "qwen-max"
    }
  },
  "models": {},
  "tools": {},
  "skills": {}
}

[OK] config-file 全部断言通过（沙盒已清理）
```

`config-file.mjs` 在临时沙盒目录里造数据、跑完清理，不碰真实的 `~/.imooc_claw/imooc_claw.json`；`parse-workspace.mjs` 只读 `source/` 里的工作区声明与三个 `package.json`，不写任何文件。

## 6. 逐段讲解

### 6.1 `config-file.service.ts`

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `:7,9-22` | 定义 `ConfigEntry`、`RootConfig`、`DEFAULT_ROOT_CONFIG` | 配置是"无 schema 的 JSON"，只能用宽类型 + 运行时归一化兜底 |
| `:26-30` | `configPath` 用 `homedir()` 拼，不用相对路径 | 服务可能被任意 cwd 启动，配置必须锚定用户主目录 |
| `:32-34` | `getConfigPath()` 暴露路径 | 装 Skill 时要写日志、报错要能指路，`skills.service.ts:141` 就用了它 |
| `:37` | 读之前先 `ensureDirectoryExists()` | 否则首次启动 `mkdir` 会失败在写入那一步，错误信息更难懂 |
| `:39-47` | `readFile` → `JSON.parse` → 纯对象校验 → 归一化 | 把"文件坏了"和"结构不对"区分开：前者抛原始错误，后者抛 `Root config must be a JSON object.` |
| `:48-53` | 只有 ENOENT 才写默认并返回 | 权限错误（EACCES）、JSON 语法错误必须往外抛，不能静默覆盖用户配置 |
| `:58-67` | 写入：归一化 → 序列化 → 临时文件 → rename | 见 4.2；缩进 2 空格 + 尾换行是为了人和 git diff 都可读 |
| `:73-89` | `normalizeRootConfig` 强制四个键为对象 | 上游 `agents: null`、`tools: []` 这类脏数据在这里被抹平，业务层就不必到处判空 |
| `:91-101` | `isPlainObject` / `isMissingFileError` | 后者用 `'code' in error` 判断 `NodeJS.ErrnoException`，比 `instanceof Error` 更准确 |

### 6.2 `main.ts` 与全局横切

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `main.ts:1-2` | 显式 import 过滤器与拦截器 | 它们不在 `AppModule` 的 providers 里，必须手动 `new` |
| `main.ts:11-12` | `useGlobalInterceptors` / `useGlobalFilters` | 一次装配，所有 controller 生效，避免每个 handler 手写返回结构 |
| `main.ts:13` | 端口写死 3000 | 前端 `chatbot/service.ts:4`、`agents-config/service.ts:47` 的默认 baseURL 也是 3000，属于"约定大于配置" |
| `interceptor:11` | `whiteList = ['/models-streaming']` | 流式接口直接 `res.write`，不能被包成 JSON 信封 |
| `interceptor:22` | `whiteList.includes(args.url)` | 精确匹配，不是前缀匹配（后果见 7.3） |
| `filter:17-19` | `headersSent || writableEnded` 直接返回 | 流式响应中途抛错时，头已经发出，再 `res.status().json()` 会二次写 |
| `filter:69-88` | 优先用 `exceptionResponse.error`，否则按状态码映射 | 业务层抛的是 `{message, error:'MODEL_NOT_FOUND'}`，要把自定义错误码透传给前端 |

### 6.3 仓库骨架

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| 根 `package.json:5-8` | 同时声明 `workspaces` | 兼容 npm/yarn 的工作区语义；pnpm 实际以 `pnpm-workspace.yaml` 为准，属重复声明 |
| 根 `package.json:9-14` | `onlyBuiltDependencies` 白名单 | pnpm v10 默认禁止依赖跑安装脚本，`@nestjs/core`、`@swc/core` 需要放行 |
| 根 `package.json:15-17` | `build` 只构建 `packages/agent-core` | 前后端各自有自己的 `build`，根脚本只负责核心包（`npm run -w` 写法，pnpm 下等价 `pnpm --filter`） |
| `.npmrc:1` | `node-linker=hoisted` | 用平铺 node_modules 换兼容性，代价是丢掉 pnpm 的严格隔离（这也是本机 `jest` 能直接找到依赖的原因） |
| `.npmrc:3` | `strict-peer-dependencies=false` | 12 条 peer 冲突不阻断安装，属于"先装上再说"的取舍 |

## 7. 踩坑与注意

### 7.1 `node_modules` 被打进压缩包（仓库卫生问题，实测）

- 现象：`source/node_modules` 有 656 个顶级目录，`source/apps/webui/node_modules` 还有 45 个。根 `.gitignore` 虽然写了 `node_modules/`，但压缩包是打包时直接带的，不走 git 规则。
- 后果：解压后体积巨大；`pnpm install` 在已有 `node_modules` 的目录里会花大量时间做链接校验。本机实测整仓安装被打断、改为只装 `packages/agent-core` 后约 4 分半（第 03、12 章复述）。
- 规避：解压后先删这两个目录再装；或只用 `pnpm --filter @imooc-claw/agent-core install`。

### 7.2 配置路径依赖 `homedir()`，但工作区路径写死 macOS

- 现象：`config-file.service.ts` 用 `homedir()` 拼配置路径，跨平台没问题；但配置文件里的 `agents` 只决定"读哪个"；真正写死的是 `packages/agent-core/src/index.ts:16` 的 `FIXED_WORKSPACE_ROOT = '/Users/sam/.imooc_claw/workspaces'`，以及 `models.workspace.service.ts:20` 的同名常量。
- 后果：Windows/Linux 上智能体的沙箱根目录指向一个不存在的 macOS 路径，`getWorkspaceRoot()` 会真的去 `mkdirSync('/Users/sam/...')`——在 Windows 上会创建出 `D:\Users\sam\...` 这种畸形目录。
- 规避：改这两个常量（属于源码自身问题，见第 08 章），或把 `source/` 视为只读、只跑本拆解案例。

### 7.3 响应拦截器的白名单是精确匹配

- 现象：`api-response.interceptor.ts:22` 用 `whiteList.includes(args.url)`，`args.url` 是含 query 的原始 URL。`POST /models-streaming` 能命中白名单，`GET /models-streaming?input=...`（`models.langchain.controller.ts:145`）命中不了。
- 根因：白名单写的是不带 query 的路径字面量。
- 影响：GET 流式分支里 handler 已经 `res.end()`，拦截器仍会尝试 `map` 成 `{code,data,msg}`，属于"靠响应已结束才没出错"的脆弱写法。前端 `chatbot/service.ts:174` 走的是 POST，所以日常不受影响。

### 7.4 调试残留文件 `.dbg/chatbot-update-loop.env`

- 现象：`source/.dbg/chatbot-update-loop.env`（82 字节）被打进仓库，里面只有两个键：`DEBUG_SERVER_URL`、`DEBUG_SESSION_ID`。按本拆解约定，键值一律不抄进文档。
- 后果：暴露了作者本机调试链路（本地起了一个调试服务 + 会话号），对读代码的人没有价值，反而容易被误当成正式配置。
- 规避：视为垃圾文件，不要在任何章节引用；本拆解目录提交时不包含 `source/`。

### 7.5 根 `package.json` 的 `workspaces` 与 `pnpm-workspace.yaml` 双份声明

- 现象：两处都声明了 `apps/*`、`packages/*`。
- 风险：改一处忘另一处时，不同包管理器行为不一致（npm 认 `workspaces`，pnpm 认 yaml）。
- 规避：以 `pnpm-workspace.yaml` 为准，改动时同步两处。

## 8. 本章验收

- [ ] 能说出配置文件的绝对路径规则（`homedir()` + `.imooc_claw/imooc_claw.json`），并说明它由哪个 service 负责读写。
- [ ] 能解释 `readConfig()` 在"文件缺失"和"JSON 非法"两种情况下行为不同，以及为什么后者不能静默修复。
- [ ] 能复述 `writeConfig()` 的 tmp→rename 流程，并说清它保证什么、不保证什么。
- [ ] `node case/parse-workspace.mjs` 与 `node case/config-file.mjs` 均退出码 0。
- [ ] 能指出 `ApiResponseInterceptor` 的白名单为什么对带 query 的流式请求失效。
