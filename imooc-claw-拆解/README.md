# ImoocClaw 拆解 · 全册索引

> 把一个真实的多智能体产品仓库（NestJS 后端 + ant-design-pro 前端 + agent-core 核心库）按模块拆成 12 章，每章一篇说明文档 + 可实跑的案例代码。
>
> 拆解对象是 `imooc-claw-拆解/source/`（原仓库原样副本，**只读**，任何人不得修改）。本目录下的文档与案例是拆解产物，原仓库的 01–11 章教程不受影响。
>
> 规格：`00-总纲.md`（12 章清单、8 个固定小节、案例规范、验收口径）。所有章节按它写，冲突以总纲为准。

## 一、12 章一览

| 章 | 标题 | 讲什么 | 主要源码（`source/` 下） | 案例 |
|:--|:--|:--|:--|:--|
| 01 | [仓库骨架与配置中心](01-仓库骨架与配置中心/README.md) | pnpm 工作区、三个子包、单一配置源与原子写、全局响应/异常装配 | `package.json`、`pnpm-workspace.yaml`、`apps/api/src/shared/config-file.service.ts` | `parse-workspace.mjs`、`config-file.mjs` |
| 02 | [agent-core 入口](02-agent-core-入口/README.md) | `createAgent` 七步、配置判定链、后端选择、`close()` | `packages/agent-core/src/index.ts`、`readConfig.ts` | `create-agent-flow.mjs` |
| 03 | [模型接入层](03-模型接入层/README.md) | 模型配置 7 字段、`initStreamModel` 参数翻译、密钥两种来源 | `packages/agent-core/src/agents.ts`、`apps/api/src/models/models.service.ts` | `init-stream-model.mjs` |
| 04 | [记忆持久化](04-记忆持久化/README.md) | 检查点文件结构、`FileSaver` vs `MemorySaver`、两份历史的合并 | `packages/agent-core/src/FileSaver.ts`、`models.chat-history.service.ts` | `filesaver-demo.mjs` |
| 05 | [流式编排协议](05-流式编排协议/README.md) | 五类帧、NDJSON 分帧、事件到帧的映射、错误与收尾 | `apps/api/src/models/models.langchain.controller.ts` | `stream-events-protocol.mjs` |
| 06 | [CRUD 四件套](06-CRUD四件套/README.md) | 四套同构路由、校验与错误码、读-改-写并发风险 | `apps/api/src/{agents,models,tools,skills}/` | `mini-crud.mjs` |
| 07 | [Skills 体系](07-Skills体系/README.md) | `SKILL.md` 解析、安装命令解析与执行、注入 systemPrompt | `apps/api/src/skills/skills.service.ts`、`readConfig.ts` | `skill-md-parse.mjs` |
| 08 | [工具与沙箱](08-工具与沙箱/README.md) | 工具开关三层、后端选择、虚拟路径归一化、工作区越界拦截 | `apps/api/src/tools/tools.service.ts`、`agent-core/src/index.ts` | `sandbox-path.mjs` |
| 09 | [附件与多模态](09-附件与多模态/README.md) | 上传落盘、图片走 OSS、文档走百炼 fileid、模型消息组装 | `apps/api/src/models/models.attachments.service.ts` | `attachment-flow.mjs` |
| 10 | [前端对话页](10-前端对话页/README.md) | 三栏布局、流解析、思考链、停止与错误分支 | `apps/webui/src/pages/chatbot/` | `chatbot-stream-parse.mjs` |
| 11 | [前端配置页](11-前端配置页/README.md) | 字段映射、增删改请求形状、四种交互模式 | `apps/webui/src/pages/agents-config/` | `config-service-mock.mjs` |
| 12 | [跑通与验收](12-跑通与验收/README.md) | 启动顺序、编译/测试结论、已知问题总表、全册体检 | 全仓 + `agent-core-standalone/` | `smoke-check.mjs` |

## 二、阅读顺序

三条路线，按需要挑一条：

**路线 A：后端主线（建议先走）**
01 → 02 → 03 → 04 → 05 → 06 → 07 → 08 → 09 → 12

读完能回答：配置从哪来、智能体怎么建、模型怎么接、记忆怎么落、流式协议怎么设计、四类配置怎么管、Skill/工具/附件怎么接进来、怎么跑起来。

**路线 B：前端线**
01 → 05（先看协议）→ 10 → 11 → 12

读完能回答：对话页怎么消费流、配置页怎么改配置、前后端字段怎么对齐。

**路线 C：只看"怎么跑"**
12 → 各章第 5 节（案例）→ 需要时再回头看第 4 节（关键流程）

## 三、快速开始

### 3.1 只跑案例（不需要任何密钥、不需要装依赖）

```bash
cd imooc-claw-拆解
node 01-仓库骨架与配置中心/case/parse-workspace.mjs
node 01-仓库骨架与配置中心/case/config-file.mjs
node 02-agent-core-入口/case/create-agent-flow.mjs
# …按上表逐章运行
node 12-跑通与验收/case/smoke-check.mjs
```

要求：Node ≥ 20（本机 v24.11.1 实测）。所有案例只用 Node 内置模块，退出码 0 为通过、1 为断言失败。

### 3.2 跑真实服务（需要装依赖，耗时较长）

```bash
# 0) 先删掉被误打包的 node_modules（否则安装会非常慢）
rm -rf source/node_modules source/apps/webui/node_modules

# 1) 只装核心包（最小可用）
cd source && pnpm --filter @imooc-claw/agent-core install
cd packages/agent-core && pnpm build

# 2) 后端（:3000）
cd ../../apps/api && pnpm install && pnpm start:dev

# 3) 前端（:8000）
cd ../webui && pnpm install && pnpm start:dev
```

然后在 `http://localhost:8000` 依次配置：**Models → Tools → Agents → Skills**，再进 `/chatbot`。

注意：Tools 页不能新建工具（第 11 章 7.1），首次需要预置 `tools` 段，否则 Agents 表单会因为"至少选一个工具"保存不了。

## 四、目录结构

```
imooc-claw-拆解/
├── 00-总纲.md                     ← 规格（主管维护）
├── README.md                      ← 本文件（全册索引）
├── 01-仓库骨架与配置中心/
│   ├── README.md                  ← 8 个固定小节
│   └── case/                      ← 可实跑案例（.mjs）
├── 02-agent-core-入口/
├── 03-模型接入层/
├── 04-记忆持久化/
├── 05-流式编排协议/
├── 06-CRUD四件套/
├── 07-Skills体系/
├── 08-工具与沙箱/
├── 09-附件与多模态/
├── 10-前端对话页/
├── 11-前端配置页/
├── 12-跑通与验收/
├── tools/verify.mjs               ← 结构 + 运行一致性自检
├── source/                        ← 原仓库副本（只读，不提交）
└── agent-core-standalone/         ← 核心包独立可跑副本（不提交）
```

## 五、每章的固定结构（8 个小节）

| 小节 | 回答什么 |
|:--|:--|
| 1 本章目标 | 读完能回答哪几个问题 |
| 2 模块在系统中的位置 | 上游谁调用它、它调用谁（文字调用链） |
| 3 源码位置 | 真实路径 + 字节数/行数，标明哪些是脚手架默认页 |
| 4 关键流程 | 步骤 / 时序 / 数据形态变化（能用表格就用表格） |
| 5 案例代码 | 文件清单、运行命令、**真实 stdout** |
| 6 逐段讲解 | 代码位置 → 做了什么 → 为什么这么写 |
| 7 踩坑与注意 | 现象 / 根因 / 规避，含源码自身 bug |
| 8 本章验收 | 可自检的勾选项 |

行数统计统一用 `python -c "print(len(open(p,encoding='utf-8').read().splitlines()))"` 复核；`Measure-Object -Line` 会少算，不用。

## 六、环境要求

| 项 | 要求 | 说明 |
|:--|:--|:--|
| Node | ≥ 20，本机 v24.11.1 | 案例与服务都依赖原生 `fetch`/`FormData` |
| pnpm | 仓库自带 `.npmrc`（`node-linker=hoisted`） | 也可用 npm，但工作区行为以 pnpm 为准 |
| 操作系统 | 案例跨平台；真实服务当前按 macOS 写死路径 | 见"已知问题"第 1 条 |
| 密钥 | **跑案例不需要** | 涉及模型/附件的案例默认 `[DRY_RUN]`，检测到环境变量才真发 |
| 外部服务 | 图片需 OSS 凭证；文档需百炼 `dashscope` 域名 | 缺了会 400，不影响案例 |

## 七、验收口径（8 条）

| # | 检查项 | 判定 |
|:--|:--|:--|
| 1 | 12 个章节目录齐全、命名一致 | 目录存在性 |
| 2 | 每章 README 8 个小节齐全 | 标题匹配 |
| 3 | `case/` 下案例文件齐全、头 3 行是注释 | 文件 + 头部 |
| 4 | 每条案例 `node case/xxx.mjs` 退出码 0、输出非空 | 逐个实跑 |
| 5 | `source/` 零改动 | 与原 zip 比对 / `git status` |
| 6 | 文档引用的源码路径全部存在 | 路径校验 |
| 7 | 全文无密钥泄露 | `sk-`、`api_key=`、AK/SK 明文扫描 |
| 8 | 本索引有 12 章、阅读顺序、快速开始 | 人工核对 |

`tools/verify.mjs` 会把 1、2、3、4、6、7 自动化；5 与 8 需人工/`git` 核对。

## 八、已知问题（全册汇总，详见各章）

| # | 问题 | 位置 | 详见 |
|:--|:--|:--|:--|
| 1 | 工作区根硬编码 `/Users/sam/...`（三处） | `agent-core/src/index.ts:16`、`models.workspace.service.ts:20`、`chatbot/index.tsx:276` | 02 / 08 / 10 章 |
| 2 | `index.spec.ts`「空名抛错」用例传了非空 `'TestAgent'`，必失败 | `packages/agent-core/src/index.spec.ts:134-141` | 02 章 7.1、12 章 4.3 |
| 3 | 调试残留 `.dbg/chatbot-update-loop.env`（只记键名，不记值） | `source/.dbg/` | 01 章 7.4 |
| 4 | 运行时脏数据 `large_tool_results/`（103598 字节，作者本机 `ls -al`） | `apps/api/large_tool_results/` | 08 章 7.5 |
| 5 | `node_modules` 被打进压缩包 | `source/node_modules`（656 个）、`source/apps/webui/node_modules`（45 个） | 12 章 7.1 |
| 6 | `FileSaver.js` 与 `FileSaver.ts` 双份，`.js` 不生效 | `packages/agent-core/src/` | 04 章 7.1 |
| 7 | 附件 `token` 未做格式校验，存在路径穿越 | `models.attachments.service.ts:576-578` | 09 章 7.3 |
| 8 | `tools.service.ts` 的 `builtin` 布尔兼容写法无效 | `tools.service.ts:195-199` | 06 章 7.2 |

## 九、约定与维护

- **`source/` 只读**：发现代码 bug 只在文档里记录，不修改源码。
- **案例可实跑**：文档第 5 节的输出必须是本机真实 stdout，不许设想；案例改了就重跑并同步输出。
- **不抄密钥**：任何文档/案例只写变量名（如 `LLM_API_KEY`、`ALIBABA_CLOUD_ACCESS_KEY_ID`），不写值。
- **新增章节**：先改 `00-总纲.md` 的章表与案例清单，再按 8 小节补齐，最后回来更新本索引的 12 章表、目录结构与快速开始。
- **不引用外部资料编号**：讲解只基于本仓库代码与实测。
