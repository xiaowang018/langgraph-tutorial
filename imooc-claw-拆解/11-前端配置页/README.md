# 第 11 章 前端配置页

> 拆解对象：`source/apps/webui/src/pages/agents-config/`（`data.ts` 68 行、`service.ts` 327 行，以及 agents / models / tools / skills 四个页面）。本章路径带 `source/` 前缀。

## 1. 本章目标

- 配置页四个子页各管一段配置，前端字段与后端字段是怎么一一映射的（尤其是 `name` 与 `id` 的双重身份）。
- 增删改在 `service.ts` 里怎么落成 POST/PUT/DELETE，为什么每次保存后都要整表重拉。
- 四种交互模式（表单卡片保存、开关乐观更新、安装命令、删除确认）各自的实现与代价。

## 2. 模块在系统中的位置

```
config/routes.ts:283-313
/agents-config  → redirect /agents-config/agents
   ├── /agents-config/agents   → pages/agents-config/agents/index.tsx
   ├── /agents-config/models   → pages/agents-config/models/index.tsx
   ├── /agents-config/tools    → pages/agents-config/tools/index.tsx
   └── /agents-config/skills   → pages/agents-config/skills/index.tsx

四个页面
  └─ service.ts（唯一出口）
       └─ request(API_BASE_URL + '/agents|/models|/tools|/skills')
            └─ apps/api 的四个 CRUD 模块（第 06 章）
                 └─ ~/.imooc_claw/imooc_claw.json
```

页面之间互为数据源：Agents 页要拉 Models 与 Tools 才能渲染下拉（`agents/index.tsx:70-80`）。

## 3. 源码位置

| 文件 | 字节 | 行数 | 说明 |
|:--|--:|--:|:--|
| `apps/webui/src/pages/agents-config/data.ts` | 1237 | 68 | 四个前端类型 + 供应商选项 + 空对象工厂 |
| `apps/webui/src/pages/agents-config/service.ts` | 8091 | 327 | 全部接口封装与字段映射 |
| `apps/webui/src/pages/agents-config/agents/index.tsx` | 11447 | 317 | 智能体卡片表单 |
| `apps/webui/src/pages/agents-config/models/index.tsx` | 11295 | 296 | 模型卡片表单 |
| `apps/webui/src/pages/agents-config/tools/index.tsx` | 4142 | 141 | 工具开关 + 统计卡 |
| `apps/webui/src/pages/agents-config/skills/index.tsx` | 6907 | 214 | 安装命令 + 开关 + 删除 |
| `apps/webui/config/routes.ts` | 7891 | — | `:283-313` 路由定义 |

## 4. 关键流程

### 4.1 字段映射表（最容易出错的地方）

| 前端字段 | 后端字段 | 方向 | 代码 |
|:--|:--|:--|:--|
| `AgentItem.id` | `agent.name` | 读 | `service.ts:62` |
| `AgentItem.modelId` | `agent.model` | 双 | `:64` / `:151` |
| `AgentItem.toolIds` | `agent.tools` | 双 | `:65` / `:152` |
| `AgentItem.enabled` | `agent.active === 1` | 双 | `:67` / `:154` |
| `ModelItem.id` | `model.name` | 读 | `:87`（注释写明"前端用 id 作持久化 key，即后端的 name"） |
| `ModelItem.model` | `model.id` | 双 | `:90` / `:201` |
| `ModelItem.baseUrl` | `model.base_url` | 双 | `:91` / `:202` |
| `ModelItem.apiKey` | `model.api_key` | 双 | `:92` / `:203` |
| `ModelItem.useEnvApiKey` | `model.use_env_api_key !== 0` | 双 | `:93` / `:204` |
| `ModelItem.enabled` | `model.active === 1` | 双 | `:95` / `:200` |
| `ToolItem.builtin` / `enabled` | `tool.builtin === 1` / `tool.active === 1` | 双 | `:116-117` / `:250-251` |
| `SkillItem.enabled` | `skill.active === 1` | 双 | `:138` / `:274` |

要点：**模型有两个名字**——配置键名（前端 `id`）和模型 ID（前端 `model`）。智能体绑定模型时传的是键名（`modelId`），后端 `agents.<name>.model` 存的也是键名。

### 4.2 增删改的请求形状

| 动作 | 请求 | 代码 |
|:--|:--|:--|
| 新建 Agent | `POST /agents`（`id` 为空时） | `service.ts:157-168` |
| 保存 Agent | `PUT /agents/<encodeURIComponent(id)>`（`id` 非空时） | 同上 |
| 删除 Agent | `DELETE /agents/<id>` | `:177-192` |
| 新建 / 保存 Model | `POST /models` 或 `PUT /models/<id>` | `:207-218` |
| 删除 Model | `DELETE /models/<name>` | `:227-242` |
| 保存 Tool | 只有 `PUT /tools/<id>`，没有新建 | `:244-266` |
| 保存 Skill | `PUT /skills/<id>` | `:268-292` |
| 安装 Skill | `POST /skills/install {command}` | `:294-310` |
| 删除 Skill | `DELETE /skills/<id>` | `:312-327` |

所有写操作成功后都返回"重新拉取的整表"（例如 `saveAgentItem` 最后 `return getImoocClawAgentsConfig()`，`:174`），页面直接用返回结果覆盖表单值。

### 4.3 四种交互模式

| 模式 | 代表 | 做法 | 代价 |
|:--|:--|:--|:--|
| 卡片表单 + 单卡保存 | Agents、Models | `Form.List` 渲染 N 张卡；保存前只校验该卡的字段路径（`agents/index.tsx:96-105`） | 每张卡独立保存，未保存的改动在重拉时丢失 |
| 开关乐观更新 | Tools、Skills | 先改本地 state，请求失败回滚（`tools/index.tsx:49-72`、`skills/index.tsx:72-95`） | 失败提示只给一句"保存失败" |
| 命令式操作 | Skills 安装 | 文本框 + 按钮，安装期间 `loading`，成功后清空输入 | 没有超时，npx 慢就一直转 |
| 删除确认 | 全部 | `Popconfirm` 二次确认，删除后整表刷新 | Agents/Models 在只剩一张卡时不显示删除按钮 |

### 4.4 联动关系

| 联动 | 位置 | 行为 |
|:--|:--|:--|
| Agent 的模型下拉 | `agents/index.tsx:50-57,78` | 拉 `/models`，只保留 `enabled`，标签带"（已停用）"后缀逻辑（实际已过滤） |
| Agent 的工具下拉 | `:59-68,79` | 拉 `/tools`，只保留 `enabled` |
| 保存 Agent 前过滤工具 | `:113-119` | `toolIds` 只保留当前仍启用的工具 id |
| 工具至少选一个 | `:251-258` | `type:'array', min:1` |
| 模型温度范围 | `models/index.tsx:273-279` | `min:0 max:2 step:0.1`，缺省 0.7 |

### 4.5 数据形态变化

```
GET /agents → ApiResponse<BackendAgentItem[]> → {code,data,msg}
  → code!==0 抛 Error(msg)
  → data.map(后端字段 → 前端字段) → {agents: AgentItem[]}
  → form.setFieldsValue({agents})
  → 用户编辑 → 单卡校验 → 前端字段 → 后端字段 → POST/PUT
  → 返回值再次拉整表 → 覆盖表单
```

## 5. 案例代码

| 文件 | 演示什么 |
|:--|:--|
| `case/config-service-mock.mjs` | 用内存 `fetch` mock 复刻 `service.ts` 的封装骨架：信封解包、`code!==0` 抛错、前后端字段互转、`id` 决定 POST/PUT、写后重拉；打印每次请求的方法与路径 |

```bash
node case/config-service-mock.mjs
```

真实 stdout（本机 Node v24.11.1，退出码 0；全文照贴）：

```text
=== 0. 基址 ===
service.ts 默认 API_BASE_URL = http://localhost:3000
本案例实际使用（本地回环）    = http://127.0.0.1:56565

=== 1. 读 Agents ===
{
  "agents": [
    {
      "id": "TestAgent",
      "name": "TestAgent",
      "modelId": "qwen-max",
      "toolIds": [
        "FileTools",
        "RunCommand"
      ],
      "description": "测试智能体",
      "enabled": true,
      "systemPrompt": "你是助手。"
    }
  ]
}

=== 2. 读 Models（注意 name 与 id 的错位）===
{
  "models": [
    {
      "id": "qwen-max",
      "name": "qwen-max",
      "provider": "openai",
      "model": "qwen-max-latest",
      "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
      "apiKey": "DASHSCOPE_API_KEY",
      "useEnvApiKey": true,
      "temperature": 0.7,
      "enabled": true
    },
    {
      "id": "local-llm",
      "name": "local-llm",
      "provider": "openai",
      "model": "llama-3",
      "baseUrl": "http://127.0.0.1:11434/v1",
      "apiKey": "x",
      "useEnvApiKey": true,
      "temperature": 0.2,
      "enabled": true
    }
  ]
}
前端 id = qwen-max（= 后端 name，用作持久化键）
前端 model = qwen-max-latest（= 后端 id，真正的模型名）

=== 3. 读 Tools（active / builtin 双开关）===
FileTools      builtin=true  enabled=true
RunCommand     builtin=true  enabled=false

=== 4. 读 Skills（空列表）===
{"skills":[]}

=== 5. 新建 Agent（无 id → POST）===
请求 = {"method":"POST","url":"/agents","body":{"name":"NewAgent","model":"qwen-max","tools":["FileTools"],"description":"新建的","active":1,"systemPrompt":"你是新助手。"}}
结果 = [ 'TestAgent', 'NewAgent' ]

=== 6. 修改 Agent（有 id → PUT /agents/:id）===
请求 = {"method":"PUT","url":"/agents/NewAgent"}

=== 7. 删除 Agent ===
请求 = {"method":"DELETE","url":"/agents/NewAgent"}
剩余 = [ 'TestAgent' ]

=== 8. 删除不存在 → 抛出后端 msg ===
异常信息 = Agent "Ghost" does not exist.

=== 9. 安装 Skill（把 skills.sh 命令整体交给后端）===
请求 body = {"command":"npx skills add https://github.com/x/y --skill demo --copy --yes --agent claude-code"}
结果 = [ 'installed-skill(skills.sh)' ]

=== 10. 非法安装命令 → 后端拒绝 ===
异常信息 = 当前仅支持 skills.sh 的 `npx skills add ...` 安装命令。

=== 11. 本次全部请求流水 ===
 1. GET    /agents
 2. GET    /models
 3. GET    /tools
 4. GET    /skills
 5. POST   /agents
 6. GET    /agents
 7. PUT    /agents/NewAgent
 8. GET    /agents
 9. DELETE /agents/NewAgent
10. GET    /agents
11. DELETE /agents/Ghost
12. POST   /skills/install
13. GET    /skills
14. POST   /skills/install

[OK] config-service-mock 全部断言通过（纯内存 mock，无落盘）
```

第 2 段就是 4.1 节说的"模型有两个名字"：后端 `name`（配置键）映射成前端 `id`，后端 `id`（模型名）映射成前端 `model`。第 11 段的请求流水还能看出 4.2 节"写后重拉"的代价——14 次请求里有 6 次是写操作后紧跟的 `GET /agents`。

## 6. 逐段讲解

| 代码位置 | 做了什么 | 为什么这么写 |
|:--|:--|:--|
| `data.ts:1-39` | 四个前端类型 | 前端类型独立于后端 DTO，靠 `service.ts` 手工映射 |
| `data.ts:41-46` | `MODEL_PROVIDER_OPTIONS` 四项（openai/anthropic/deepseek/qwen） | 后端 `provider` 是自由字符串，前端只给常用选项；选不到的只能改配置 |
| `data.ts:48-67` | `createEmptyAgent` / `createEmptyModel` 工厂 | 新建时字段必须齐全，否则受控表单会报警告 |
| `service.ts:47` | `API_BASE_URL = process.env.API_BASE_URL \|\| 'http://localhost:3000'` | umi 在构建期替换 `process.env`；改地址要重新构建，不是运行时配置 |
| `service.ts:49-71` | `getImoocClawAgentsConfig`：解包 + 映射 | 后端 `name` 同时当前端 `id` 与 `name`，因为改名走"路径旧名 + body 新名" |
| `service.ts:87` | 注释：前端 `id` 是后端 `name` | 这一行是本文件最容易被误读的地方，保留注释很有价值 |
| `service.ts:146-175` | `saveAgentItem`：按 `agent.id` 决定 PUT/POST | 有 id 即已存在；新建时 id 为空 |
| `service.ts:157-159` | `encodeURIComponent(agent.id)` | 名字里可能有中文/空格，必须编码 |
| `service.ts:194-225` | `saveModelItem`：`temperature ?? 0.7` | 后端要求 number，空值兜底 |
| `service.ts:244-266` | `saveToolItem` 只有 PUT | 工具由配置/后端预置，前端不负责创建 |
| `service.ts:294-310` | `installSkillByCommand` | 只传 `{command}`，解析与执行都在后端 |
| `agents/index.tsx:40-48` | `Form.useForm` + `Form.useWatch('agents')` | 卡片标题要实时显示正在编辑的名字，必须 watch |
| `agents/index.tsx:70-89` | `refreshPageData` 并发拉三个接口 | `Promise.all` 减少往返；失败会一起抛 |
| `agents/index.tsx:95-128` | `handleSave`：局部校验 → 过滤工具 → 保存 → 重拉 | 只校验当前卡，避免一张卡没填完就不能保存另一张 |
| `agents/index.tsx:141-313` | 页面结构：PageContainer + Card + Form.List | 每个 Agent 一张 Card，`extra` 放保存/删除 |
| `agents/index.tsx:192-220` | 只有 `fields.length > 1` 才显示删除 | 防止把最后一条删掉后页面空白 |
| `models/index.tsx:61-95` | `handleSave`：trim 后再保存 | 名字/URL 前后空格最容易导致 404 |
| `models/index.tsx:247-266` | API Key 用 `Input.Password`，旁边一个"从环境变量读取"开关 | 掩码保护肩窥；开关语义见第 03 章 4.3 |
| `tools/index.tsx:25-33` | 两个统计卡：已启用数、内置数 | 纯展示，数据来自列表 |
| `tools/index.tsx:49-72` | 开关乐观更新 + 失败回滚 | 开关点击必须即时响应 |
| `skills/index.tsx:52-70` | 安装：非空校验 → 调用 → 用返回列表覆盖 | 安装接口直接返回受影响项，省一次 GET |
| `skills/index.tsx:139-208` | 每个 Skill 一张卡：描述、来源、安装时间、命令 | 命令用 `copyable` 方便复用 |

## 7. 踩坑与注意

### 7.1 Tools 页无法新建工具

- 现象：`service.ts` 里没有 `POST /tools`，`tools/index.tsx` 只有开关。
- 后果：新环境里 `tools` 段是空的，页面显示"暂无工具配置"，Agents 页的工具下拉也是空的，而表单要求"至少选一个工具"——**新建的智能体保存不了**。
- 规避：先用 `curl` 或直接编辑 `~/.imooc_claw/imooc_claw.json` 预置 `tools`（至少 `FileTools`、`RunCommand`、`WebSearch` 三个），再去配 Agent。

### 7.2 唯一的 Agent/Model 删不掉

- 现象：`agents/index.tsx:192`、`models/index.tsx:160` 都是 `fields.length > 1 ? <Popconfirm> : null`。
- 后果：只剩一条配置时，界面上没有删除入口。
- 规避：先加一条新的再删旧的；或直接走 `DELETE /agents/:name`。

### 7.3 `API_BASE_URL` 是构建期变量

- 现象：`service.ts:47` 用 `process.env.API_BASE_URL`；umi 用 define 替换，浏览器里没有 `process`。
- 后果：`API_BASE_URL=http://x npm run start:dev` 才有意义；运行时改环境变量无效，改端口要重新构建。
- 规避：本地默认就是 `http://localhost:3000`，与后端端口一致，一般不需要改。

### 7.4 保存后整表重拉，未保存的编辑会丢

- 现象：`saveAgentItem` / `saveModelItem` 都 `return get...Config()`；页面直接 `form.setFieldsValue` 覆盖（`agents/index.tsx:123`、`models/index.tsx:90`）。
- 后果：编辑了 A 卡没保存，去保存 B 卡，A 的改动被服务端数据覆盖。
- 规避：一次只改一张卡；或改造成局部替换（按 id 合并返回值）。

### 7.5 重名没有前端校验

- 现象：报表单只校验非空/类型，不查重。
- 后果：重名提交后由后端 409 拦下，前端弹出的是后端英文 `message`（如 `Agent "x" already exists.`）。
- 规避：接受这套"后端兜底"；要友好提示得在前端维护已用名字集合。

### 7.6 API Key 以明文存在表单状态里

- 现象：`getImoocClawModelsConfig` 把 `api_key` 原样放进 `ModelItem.apiKey`（`:92`），表单用 `Input.Password` 只是视觉掩码。
- 后果：密钥存在于内存、React DevTools、以及任何前端日志里；保存时又原样回传。
- 规避：只用 `use_env_api_key=1` + 变量名；不要把开发者工具截图外发。本拆解文档不记录任何密钥值。

## 8. 本章验收

- [ ] 能说出 `ModelItem.id` 与 `ModelItem.model` 分别对应后端哪个字段，以及 Agent 绑定的是哪一个。
- [ ] 能说出四类写操作的请求方法与路径，以及"写后重拉"体现在哪。
- [ ] 能解释 Tools 页为什么建不出工具，以及空工具列表如何卡住 Agent 新建。
- [ ] 能说出开关乐观更新的实现与失败回滚方式。
- [ ] `node case/config-service-mock.mjs` 退出码 0，输出里能看到 POST/PUT 的选择逻辑与字段往返转换。
