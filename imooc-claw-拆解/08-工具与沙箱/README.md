# 第 08 章 工具与沙箱

> 拆解对象：`source/apps/api/src/tools/tools.service.ts`（264 行）、`source/packages/agent-core/src/index.ts` 的后端与路径归一化部分、`source/apps/api/src/models/models.workspace.service.ts`（115 行）。本章路径带 `source/` 前缀。

## 1. 本章目标

- "工具"在这个项目里到底指什么：它是配置项（名字 + 描述 + 开关），真正的工具实现来自 `deepagents`，不是本仓库写的。
- 智能体开启工具后，`agent-core` 怎么选后端（Shell / 文件 / 无），以及"虚拟路径"是怎么被强行掰回来的。
- 工作区预览接口自己又实现了一套路径校验，和沙箱是两套独立防线；两套都可能被绕。

## 2. 模块在系统中的位置

```
前端 tools/index.tsx ──► PUT /tools/:name {active} ──► ToolsService ──► 配置 tools.<name>
                                                             │
前端 agents/index.tsx ──► Agent 表单勾选工具 ──► agents.<name>.tools = ['FileTools','RunCommand',...]

运行时会话：
createAgent
  ├─ resolveToolsEnable(toolsEnable?, agentConfig.tools)
  │     └─ FileTools→fileTools / RunCommand→shellTools / WebSearch→webTools
  ├─ createRuntimeBackend(开关)
  │     ├─ shellTools → new LocalShellBackend({ rootDir: '/Users/sam/.imooc_claw/workspaces', virtualMode:true, inheritEnv:true, timeout:120, maxOutputBytes:100000 })
  │     ├─ fileTools  → new FilesystemBackend({ rootDir: 同根, virtualMode:true })
  │     └─ 都没有     → undefined
  └─ _wrapBackendWithPathNormalization(backend)   ← Proxy 剥掉宿主机路径前缀

另一条独立通道（HTTP 预览）：
GET /models-streaming/workspace/tree|file → ModelsWorkspaceService（自己的 WORKSPACE_ROOT 与校验）
```

## 3. 源码位置

| 文件 | 字节 | 行数 | 本章用到的部分 |
|:--|--:|--:|:--|
| `apps/api/src/tools/tools.service.ts` | 7341 | 264 | 工具配置 CRUD；`toToolDto`（192-212） |
| `apps/api/src/tools/tools.types.ts` | 103 | 6 | `{name, description, active, builtin}` |
| `apps/api/src/tools/tools.controller.ts` | 931 | 34 | 五个路由 |
| `packages/agent-core/src/index.ts` | 11630 | 371 | `FIXED_WORKSPACE_ROOT`（16）、`_normalizeStringArg`（26-44）、`_wrapBackendWithPathNormalization`（62-134）、`resolveToolsEnable`（177-202）、`createRuntimeBackend`（277-318） |
| `apps/api/src/models/models.workspace.service.ts` | 3518 | 115 | 工作区树、文件预览、`resolveWorkspacePath`（97-114） |
| `apps/api/large_tool_results/call_bfadc83bc3c746b1b13bce4f.txt` | 103598 | 1958 | 运行时残留（见 7.5） |

## 4. 关键流程

### 4.1 工具开关的三层来源

| 层 | 位置 | 作用 |
|:--|:--|:--|
| 工具配置 | `tools.<name>.active` | 只影响前端下拉：`agents/index.tsx:78-79` 只把启用的工具放进选项 |
| 智能体绑定 | `agents.<name>.tools: string[]` | **运行时唯一依据**：`resolveToolsEnable` 只看这个数组 |
| 请求覆盖 | `createAgent(..., { toolsEnable })` | 显式传入则完全覆盖上面两层（`index.ts:181-183`） |

数组里三个关键字映射成布尔：`FileTools`→`fileTools`、`RunCommand`→`shellTools`、`WebSearch`→`webTools`（`index.ts:197-201`）。数组里出现这三个之外的名字会被忽略；`tools` 不是数组时三个全开（`:185-191`）。

### 4.2 后端选择与参数

| 条件 | 后端 | 参数 | 代码 |
|:--|:--|:--|:--|
| `shellTools` 为真 | `LocalShellBackend.create` | `rootDir: FIXED_WORKSPACE_ROOT`、`virtualMode: true`、`inheritEnv: true`、`timeout: 120`（秒）、`maxOutputBytes: 100_000` | `:285-300` |
| 否则 `fileTools` 为真 | `new FilesystemBackend` | `rootDir` 同上、`virtualMode: true` | `:302-312` |
| 都关 | `undefined` | 智能体没有文件/命令能力 | `:314-317` |

两种后端都会先被 `getWorkspaceRoot()` 创建目录（`fs.mkdirSync(..., {recursive:true})`，`:223-226`）再套上路径归一化 Proxy。

### 4.3 路径归一化的三条规则

`_normalizeStringArg`（`index.ts:26-44`）对**每一个字符串参数**依次判断：

| 输入形态 | 输出 | 目的 |
|:--|:--|:--|
| 空串 / 非字符串 | 原样 | 不做无意义处理 |
| 等于工作区根（带不带尾斜杠都算） | `'/'` | 模型常把"根目录"写成宿主机绝对路径 |
| 以 `<工作区根>/` 开头（带前导斜杠） | 去掉该前缀，保留 `/xxx` | 防止后端把绝对路径当成相对路径再拼一次，变成嵌套目录 |
| 以 `<工作区根>/` 开头（模型丢了前导斜杠） | 同上 | 兜住 `Users/sam/...` 这种写法 |
| 其他 | 原样 | 相对路径、普通字符串不碰 |

`_normalizeArgs`（`:46-60`）只下钻一层：数组逐项、对象逐字段。嵌套对象里的路径不会被处理。

### 4.4 工作区预览接口的独立校验

`resolveWorkspacePath`（`models.workspace.service.ts:97-114`）：

| 步 | 动作 | 失败 |
|:--|:--|:--|
| 1 | 去掉前导 `/` | — |
| 2 | `path.resolve(WORKSPACE_ROOT, safeRelativePath)` | — |
| 3 | 结果必须等于根或以 `根 + path.sep` 开头 | 400 `只允许访问工作区目录内的文件` |
| 4 | 目标必须存在 | 404 `文件不存在：<path>` |

树接口另外过滤符号链接（`:78`），并按"目录在前、`localeCompare('zh-Hans-CN')`"排序（`:79-84`）。预览只读文本扩展名白名单（`:22-27`），最多 256 KB（`:21`、`:67-72`）。

这套校验是**字符串级**的：它只判断 `path.resolve` 之后的前缀，不解析符号链接。因此工作区内若有一个指向外部的符号链接，`GET /models-streaming/workspace/file?path=<link>` 仍会被 `fs.readFileSync` 跟随读出目标文件；树接口虽然过滤了符号链接（`:78`），单文件接口没有同样的检查。这是 4.4 与 7.x 里"两套防线"说法的准确边界。

### 4.5 数据形态变化

```
配置 tools.<name> = { description, active, builtin }
  + agents.<name>.tools = ['FileTools','RunCommand']
        │ resolveToolsEnable
        ▼
{ fileTools: true, shellTools: true, webTools: false }
        │ createRuntimeBackend
        ▼
LocalShellBackend(rootDir=/Users/sam/..., virtualMode) ──Proxy──► 参数里所有宿主机前缀被剥成虚拟路径
        ▼
工具调用（模型发起）→ 后端读写工作区；输出超 100 KB 被截断
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/sandbox-path.mjs` | 七段演示：沙箱根常量与平台差异、12 组路径归一化、非字符串透传、复合入参、经 Proxy 后后端收到的虚拟路径、`../` 越界尝试的判定、工具开关 → 后端类型（含显式覆盖） |

```bash
node case/sandbox-path.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 0. 沙箱根目录常量 ===
FIXED_WORKSPACE_ROOT = /Users/sam/.imooc_claw/workspaces
无尾斜杠           = /Users/sam/.imooc_claw/workspaces
去掉前导斜杠        = Users/sam/.imooc_claw/workspaces
当前平台 win32：这是 macOS 路径，Windows 上不存在 → 已知问题第 1 条

=== 1. 路径归一化（12 组）===
OK  "/Users/sam/.imooc_claw/workspaces"                  → "/"
OK  "/Users/sam/.imooc_claw/workspaces/"                 → "/"
OK  "/Users/sam/.imooc_claw/workspaces/a.txt"            → "/a.txt"
OK  "/Users/sam/.imooc_claw/workspaces/sub/b.txt"        → "/sub/b.txt"
OK  "Users/sam/.imooc_claw/workspaces/c.txt"             → "/c.txt"
OK  "/Users/sam/.imooc_claw/workspacesX/d.txt"           → "/Users/sam/.imooc_claw/workspacesX/d.txt"
OK  "relative/path.txt"                                  → "relative/path.txt"
OK  "./leaf.txt"                                         → "./leaf.txt"
OK  ""                                                   → ""
OK  "/tmp/other.txt"                                     → "/tmp/other.txt"

=== 2. 非字符串入参原样透传 ===
null         → null  OK
undefined    → undefined  OK
0            → 0  OK
42           → 42  OK
{"a":1}      → {"a":1}  OK
["x"]        → ["x"]  OK

=== 3. 复合入参递归归一化 ===
[
  "/readme.md",
  {
    "path": "/docs",
    "depth": 2
  },
  [
    "/x",
    "y"
  ]
]

=== 4. 经 Proxy 包装后，backend 收到的是虚拟路径 ===
[
  {
    "method": "readFile",
    "p": "/readme.md",
    "opts": {
      "flag": "r"
    }
  },
  {
    "method": "writeFile",
    "p": "/out/done.txt",
    "content": "hi"
  },
  {
    "method": "runCmd",
    "cmd": "ls",
    "args": [
      "-al",
      "/sub"
    ],
    "cwd": "/"
  }
]

=== 5. 越界（../ 逃逸）判定 ===
OK  ../../../etc/passwd          → relative-ok          解析到 /etc/passwd
OK  /../secret                   → absolute-in-sandbox  虚拟根内绝对路径
OK  sub/../../outside.txt        → relative-ok          解析到 /outside.txt
OK  ../../../../                 → root                 落到根目录
OK  /a/b/../../../c.txt          → absolute-in-sandbox  虚拟根内绝对路径
OK  ./ok.txt                     → relative-ok          解析到 /ok.txt
OK  sub/file.txt                 → relative-ok          解析到 /sub/file.txt
结论：virtualMode 下不存在「真的逃到宿主文件系统」的路径，逃逸风险被 resolve 的根锚定点兜住。

=== 6. 工具开关三层判定 ===
全开                 file=true  shell=true  web=true  → backend=LocalShellBackend（shell 优先，含全部文件能力）
仅文件                file=true  shell=false web=false → backend=FilesystemBackend（仅文件能力，不执行命令）
仅命令                file=false shell=true  web=false → backend=LocalShellBackend（shell 优先，含全部文件能力）
仅联网                file=false shell=false web=true  → backend=null（两个都关 → 不挂 backend）
全关                 file=false shell=false web=false → backend=null（两个都关 → 不挂 backend）
未配置(undefined)     file=true  shell=true  web=true  → backend=LocalShellBackend（shell 优先，含全部文件能力）

=== 7. 显式传入 toolsEnable 时直接覆盖配置 ===
{"fileTools":false,"shellTools":false,"webTools":false}

[OK] sandbox-path 全部断言通过
```

第 5 段是本章最容易读错的地方：`../../../etc/passwd` 并没有被"抛错拦截"，而是被 `resolve` 锚定成虚拟根内的 `/etc/passwd`——逃逸不成立，但也不会报错。真正会抛 400 的是工作区预览接口的 `resolveWorkspacePath`（4.4 节），两套机制不要混。

## 6. 逐段讲解

> 表格里不带文件名的行号（如 `:26-44`）默认指 `packages/agent-core/src/index.ts`；行内写了文件名的（`tools.service.ts`、`models.workspace.service.ts`）以行内为准。

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `index.ts:16` | `FIXED_WORKSPACE_ROOT = '/Users/sam/.imooc_claw/workspaces'` | 作者本机绝对路径写死；Windows 上会落到当前盘符的 `\Users\sam\...` |
| `:18-24` | 预算出"带斜杠/不带斜杠"两种根形态 | 归一化要同时匹配两种写法，避免每次比较都做字符串处理 |
| `:26-44` | `_normalizeStringArg` 三分支 | 只处理"等于根""以根开头""无斜杠根开头"，其余原样——避免误伤描述文本、命令参数 |
| `:46-60` | `_normalizeArgs` 只下钻一层 | 工具入参通常是 `{path}` 或 `{paths:[...]}`，一层足够；深挖会误改数据内容 |
| `:62-134` | Proxy 包装后端：取方法 → 绑定 → 归一化参数 → 调用 | 第三方后端的 `this` 必须绑定原对象；`then/catch/finally` 返回 `undefined` 防止被当成 Promise |
| `:69-71` | 不可配置的原始值直接返回 | 避免 `defineProperty` 在不可写属性上抛错 |
| `:101-122` | 把原函数的自有属性/`name` 复制到包装函数 | 有的框架用 `fn.name` 做路由/日志，包装后要保留 |
| `:177-202` | `resolveToolsEnable` | 配置里的工具名是唯一口径；请求可覆盖 |
| `:223-226` | `getWorkspaceRoot` 建目录 | 后端构造要求目录存在；也正因此 Windows 上会真的建出畸形路径 |
| `:286-292` | `LocalShellBackend.create` 的五个参数 | `inheritEnv: true` 让 Shell 继承服务进程环境（见 7.3）；`timeout: 120` 是单条命令上限 |
| `:304-309` | `FilesystemBackend` 只给根与 `virtualMode` | 只读写、不执行命令，风险面更小 |
| `tools.service.ts:144-164` | 工具配置校验：`description` 非空、`active`/`builtin` 必须 0/1 | 工具是纯配置，没有代码字段 |
| `tools.service.ts:192-212` | `toToolDto` 兼容 `enabled` 布尔 | 旧配置用 `enabled`，新配置用 `active` |
| `models.workspace.service.ts:20` | 又写死一份 `WORKSPACE_ROOT` | 与 `agent-core` 的常量重复，改一处会不一致（见 7.4） |
| `models.workspace.service.ts:44-73` | 预览：目录拒绝、非白名单扩展名给说明、超限截断 | 前端只做"看一眼"，不做编辑器；截断提示写进正文 |
| `models.workspace.service.ts:97-114` | `resolveWorkspacePath` 越界拦截 | `startsWith(root + sep)` 是防 `../` 的标准写法，但根是写死的 |

## 7. 踩坑与注意

### 7.1 关掉工具配置不影响已绑定的智能体

- 现象：`tools.<name>.active=0` 后，`agents/index.tsx:78-79` 的下拉里不再出现它，但已保存的 `agents.<name>.tools` 里仍有该名字。
- 后果：`resolveToolsEnable` 仍按名字打开对应能力——"停用工具"只是"不能再选"，不是"禁用"。
- 规避：停用工具后要逐个智能体把该工具从 `tools` 数组里去掉。

### 7.2 `tools` 数组混入非法项会被整组丢弃

- 现象：`readStringArray`（`agents.service.ts:289-299`）要求"每项 trim 后都非空"，长度不变才返回数组；否则 `null` → 400 `Agent field "tools" must be a string array.`。
- 后果：手写配置时多一个空字符串就整组失效。
- 规避：数组里只放三个已知名字；空数组是合法的（表示不启用任何工具）。

### 7.3 `inheritEnv: true` 把服务进程的环境变量暴露给 Shell 工具

- 现象：`index.ts:289`。
- 后果：模型若被诱导执行 `env` / `echo $XXX`，能读到大模型 API Key、数据库口令等所有环境变量；工作区隔离挡不住这一点。
- 规避：生产上把 `inheritEnv` 设为 `false` 并显式白名单；不要把密钥放进 api 进程环境（用 `use_env_api_key` 也仍在该进程里，属于同一暴露面）。

### 7.4 两份写死的工作区根，改一处会不一致

- 现象：`agent-core/src/index.ts:16` 与 `models.workspace.service.ts:20` 各自写死 `/Users/sam/.imooc_claw/workspaces`；前端 `chatbot/index.tsx:276` 还有第三份。
- 后果：只改后端其中一处时，会出现"智能体写到了 A、预览接口读的是 B"。
- 规避：修的时候三处一起改成 `os.homedir()` 派生；或抽成环境变量。

### 7.5 `large_tool_results/` 是运行时脏数据，代码里没有任何引用

- 现象：`apps/api/large_tool_results/call_bfadc83bc3c746b1b13bce4f.txt`（103598 字节、1958 行），内容是作者本机 `ls -al` 的输出（含 `sam` 用户、`.DS_Store`、`.idea`、`.qoder` 等目录）。
- 根因：`grep -r large_tool_results source/apps/api` 无任何匹配，说明不是本仓库代码写的，而是 `deepagents` 工具后端在输出过大时落盘的调用残留（文件名是 `call_<hex>.txt`）。
- 后果：被打进仓库，暴露作者本机目录结构；也会让 `nest build`/`tsc` 之外的工具扫描变慢。
- 规避：删除并加 `.gitignore`；本拆解不提交 `source/`。

### 7.6 Windows 上的沙箱根

- 现象：`fs.mkdirSync('/Users/sam/.imooc_claw/workspaces')` 在 Windows 解释为当前盘的根相对路径。
- 后果：创建 `D:\Users\sam\...`；`_normalizeStringArg` 的匹配前缀依旧是 `/Users/sam/...`，而实际写入路径可能是 `D:\Users\...`，两边对不上。
- 规避：本机只跑案例，不启动真实智能体会话；要跑先改常量。

## 8. 本章验收

- [ ] 能说出三处"工具开关"分别影响什么，以及运行时唯一依据是哪一处。
- [ ] 能解释 `_normalizeStringArg` 的三条规则，并说明为什么只下钻一层。
- [ ] 能说出 `shellTools` 与 `fileTools` 各对应哪个后端、`inheritEnv` 的风险是什么。
- [ ] 能指出 `resolveWorkspacePath` 的越界判定方式，以及它和沙箱是两套防线。
- [ ] `node case/sandbox-path.mjs` 退出码 0，能看懂第 5 段"越界尝试被锚定在虚拟根内"与 4.4 节"预览接口直接抛 400"是两套不同的处理方式。
