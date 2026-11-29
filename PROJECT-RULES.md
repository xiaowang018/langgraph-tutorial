# LangGraph 教程项目总规则

> 本文件是本项目**唯一的规则权威文档**。规则散落在根 `README.md`、各章 README / 代码详解、`.gitignore`、提交历史与群公告里时，以本文为准；本文与源码冲突时，**以源码和实际文件为准**，并回来改本文。
>
> - 维护人：项目主管（本文件归项目主管维护，其他人只提建议）
> - 版本：v1.7（2026-11-29 第七次修订：补齐 09 / 10 / 11 三章口径；**取消写死提交号与提交计数**，改为按命令实时核对；清理已过时状态）
> - 最后核对日期：2026-11-29
> - **核对基准：本文档不记录具体提交号与提交计数**（写死了必然在下一个提交后失真）。核对时一律现场跑 `git rev-parse --short HEAD` 与 `git rev-list --count HEAD`，并用 `git ls-tree --name-only HEAD` 看跟踪范围、`git status --short` 看工作区；任务目录 01~11 全部已跟踪。
> - 标注约定：每条规则末尾给「依据」；没有依据、口径存疑的标 **【待确认】**，不编造

---

## 零、总纲：面向新手的学习型项目

> **本项目是面向新手学习用的项目，不是内部生产工具。** 本条是全项目第一原则：任何写法只要与「新手能不能跑起来、能不能看懂」冲突，一律让步。

> 依据：lead 2026-11-28 明确「这个项目是面向新手用户学习的项目」

### 0.1 读者画像与三条底线

读者画像：学过 Python 基础、**没写过 LangGraph**、第一次配大模型 key 的人。他要能照着一份文档把脚本跑起来，并且看懂每一步为什么这么走。

| 底线 | 具体要求 |
|---|---|
| **能跑** | 章 README 第一屏就能回答三问：这章做什么 / 一行命令怎么跑 / 跑出来什么样 |
| **能懂** | 先给流程图（见 0.2），再进逐段精讲；`StateGraph`、`checkpointer`、`tool_call`、`RAG`、`FAISS`、`faiss` 索引这些术语**首次出现处**用一句话解释，不默认读者已懂 |
| **能改** | 给出「改这里会发生什么」的提示（换模型、换问题、换 PDF、换数据库表），让读者动手；章与章只给链接，不假设必须按顺序读 |

- 不写「显然」「简单来说就懂了」这类默认读者已懂的表达；不写只有作者看得懂的缩写。
- 报错写法：**你会看到什么 → 为什么 → 怎么办** 三句，不要只写「运行失败」。
- 命令必须可整段复制（除 key 占位外不出现散文式占位符）。

### 0.2 图示纪律（每个脚本至少一张流程图）

| 要求 | 细则 |
|---|---|
| **每脚本至少一张 Mermaid 流程图** | 画清「输入 → 各节点 → 输出」；节点用代码里的**真节点名**（如 `chat`、`tools`、`planner`、`executor`、`formatter`），边上标条件分支（如 `tools_condition` 的 `tools` / `__end__`） |
| **位置** | 放在讲这个脚本的那一节**开头**：先看整体，再看细节 |
| **根 README 一张项目总览图** | 从哪章开始、各章学到什么、章与章的关系（箭头 = 进阶 / 依赖） |
| **章 README 一张「脚本 → 图形态」对照** | 表格或图都行，让读者一眼看出本章几个脚本是不是同一种结构 |
| **图与代码同源** | 改图结构 / 条件边 / 节点名，**同一提交内**改图；图留旧版等于错误文档 |
| **格式** | 一律 Mermaid（`flowchart TD` / `flowchart LR`），GitHub 与 VSCode 直接渲染；**不新增 PNG**（已有 `02带记忆的机器人/graph-structure.png`、`graph-compare.png`、`03RAG检索/rag_graph.png`、`08界面部署与链路追踪/langsmith-trace.png` 保留，最后一张是外部追踪页截图，引用时必须注明不是本章运行截图），不得引用不存在的图片 |
| **每张图配一句「怎么看这张图」** | 指明入口、出口、循环 / 重试在哪 |
| **图中零密钥** | 不写 key、不写含口令的连接串、不写真实主机名 |

**图示现状盘点（2026-11-29 实测，Mermaid 代码块数 / 图片引用数）**：

| 文档 | Mermaid 图 | 图片 | 状态 |
|---|---|---|---|
| 根 `README.md` | 1（项目总览图） | 0 | 文匠正在补 09 / 10 / 11，交付时按 0.3 复测 |
| `01基础聊天机器人/README.md` | 1 | 0 | 达标 |
| `02带记忆的机器人/README.md` | 1 | 2 | 达标 |
| `03RAG检索/RAG.py代码详解.md` | 1 | 1 | 本章**无章 README**（见下） |
| `04智能体工作流/README.md` | 3 | 0 | 达标 |
| `04智能体工作流/智能体工作流代码详解.md` | 0 | 0 | 逐段精讲缺流程图 |
| `05数据库与多工具协作/README.md` | 4 | 0 | 达标（总览图 + 3 张分图） |
| `06状态持久化与断点续跑/README.md` | 2 | 0 | 达标 |
| `07多智能体协作与主管模式/README.md` | 4 | 0 | 达标 |
| `08界面部署与链路追踪/README.md` | 2 | 1 | 达标（PNG 为外部追踪页截图，见 10.8） |
| `09旅游规划智能体与长期记忆/README.md` | 2 | 0 | 达标 |
| `10电商退款流程与人工审核/README.md` | 2 | 0 | 达标 |
| `11股票分析与趋势预测/README.md` | 2 | 2 | 达标（2 张 PNG 均为原作者素材，见 10.11） |

> 上表用 Python 统计 `` ```mermaid `` 块与真正的 Markdown 图片语法 `![…](…)`（正则里的 `(?![0-9.])` 这类不算图片）；根 README 正由文匠补 09 / 10 / 11，交付时按 0.3 复测，不以本表为交付结论。

> 依据：2026-11-28 用 Python 逐文件统计「Mermaid 代码块」与「图片引用 `![`」出现次数；05 章 README 正处于补图重写中，故只标「在建」
> **【待确认】** `03RAG检索/` 目录没有 `README.md`（只有代码详解与环境修复说明），与 6.1「章 README 是入口、不得缺失」冲突。是补一份章 README，还是承认「代码详解即本章入口」？需 lead 定（补文档归文匠）。

### 0.3 新手可读性验收（并入 7.5）

1. 章 README 首屏三问齐全（做什么 / 怎么跑 / 跑出来什么样）。
2. 每个脚本有 Mermaid 流程图，且**节点名能用 `Select-String` 在源码里搜到**——搜不到说明图与代码脱节。
3. 命令块可整段复制，无省略号、无散文占位。
4. 「已知限制与未验证项」必填（没跑过的照实写）。
5. 术语表或首次出现解释齐全。

> 依据：本节为 2026-11-28 新增规则（lead 要求）

---

## 一、项目概览与目录

### 1.1 项目定位

LangGraph 教程仓库（GitHub `xiaowang018/langgraph-tutorial`），跟着 LangGraph 一步一步写实战代码。**一个任务 = 一个章目录 = 可运行脚本 + 中文文档**；任务之间彼此独立，规则按任务分别适用（见 1.3 与第十节）。

> 依据：`README.md` L1-3；各章目录实际内容

### 1.2 任务结构（以版本库实际跟踪为准）

| 任务目录 | 主题 | 入库状态 | 任务文档 |
|---|---|---|---|
| `01基础聊天机器人/` | 最小聊天机器人，单向图 `START → chatbot → END` | 已跟踪 | `README.md`（409 行） |
| `02带记忆的机器人/` | 工具调用 + 多轮记忆（ReAct 循环 + `MemorySaver`） | 已跟踪 | `README.md`（537 行）+ 2 张 PNG |
| `03RAG检索/` | RAG：PDF → FAISS → 条件分支图，含 `--mock` / `--doctor` / `--rebuild` | 已跟踪 | `RAG.py代码详解.md`（696 行）、`环境修复说明.md`（246 行） |
| `04智能体工作流/` | 线性 / 条件路由+重试 / 多智能体数据分析 | 已跟踪 | `README.md`（493 行）、`智能体工作流代码详解.md`（869 行） |
| `05数据库与多工具协作/` | 工具调用 + 数据库问答：天气 / 多工具 / NL2SQL | 已跟踪 | `README.md`（435 行，含四张 Mermaid 流程图） |
| `06状态持久化与断点续跑/` | 状态机、异常恢复与断点续跑 | 已跟踪 | `README.md`（1211 行） |
| `07多智能体协作与主管模式/` | 主管分类 → 分发 → 汇总、专职 agent、工具调用与输出解析 | 已跟踪 | `README.md`（1147 行） |
| `08界面部署与链路追踪/` | Gradio 界面、LangSmith 追踪、意图路由客服应用 | 已跟踪 | `README.md`（870 行）+ `langsmith-trace.png` |
| `09旅游规划智能体与长期记忆/` | 模块化五文件、SQLite 长期偏好、高德工具链（无 key 降级） | 已跟踪 | `README.md`（849 行）+ 5 个 `.py` |
| `10电商退款流程与人工审核/` | 规则路由（模型不参与决策）、`--audit` 三态模拟审核、边界停止路径 | 已跟踪 | `README.md`（749 行） |
| `11股票分析与趋势预测/` | akshare 真实行情、MA/RSI 指标、一元线性回归预测（教学演示） | 已跟踪 | `README.md`（832 行）+ 2 张 PNG + 2 个 `.py` |

> 依据：`git ls-tree --name-only HEAD`（01~11 + 根文件）；各章 README 用 Python 实测行数
> 范围现状：**01~11 十一个任务全部已入库**。未验证项按章写在第十节（08 的真实 trace / 截图内容、11 的预测性质等），不在这里重复。

### 1.3 任务单元与编号

- **一个任务 = 一个章目录**，编号即目录序号（01~11）。编号不复用、不跳号、不在中间插章；新任务顺延到最大编号 +1。
- 每个任务的交付物固定三件：脚本（码匠）、章文档（文匠）、验证与提交（验匠）。
- 每个任务的**专属规则单独写在第十节**；专属条款与通用条款冲突时，**以第十节为准**。
- 任务清单（行数为 2026-11-28 实测含空行总数）：

| 任务 | 脚本（行数） | 外部依赖 | 状态 |
|---|---|---|---|
| 01 基础聊天机器人 | `basic-chatbot.py`（64） | 大模型网关 | 已入库、已实测 |
| 02 带记忆的机器人 | `Memory-Tool-Chatbots.py`（76） | 大模型网关（Tavily 已注释，未启用） | 已入库、已实测 |
| 03 RAG 检索 | `RAG.py`（921） | 大模型网关 + 火山方舟豆包向量 | 已入库、已实测（`--doctor` 全绿） |
| 04 智能体工作流 | `linear-workflow.py`（146）、`non-linear-workflow.py`（536）、`multi-agent-data-analysis-workflow.py`（605） | 大模型网关（多智能体脚本可离线） | 已入库、已实测 |
| 05 数据库与多工具协作 | `weather_query_deepseek.py`（352）、`LangGraph_Multi-tool_Collaborative_AI_Assistant.py`（720）、`LangGraph_database_connection_and_operation.py`（511） | 网关 + OpenWeather + 高德 + 本地 MySQL | 已入库、已实测（多工具脚本缺高德 key，仅静态校验） |
| 06 状态持久化与断点续跑 | `customer-service-state-machine.py`（249）、`data-analysis-with-recovery.py`（349）、`custom-checkpointer-local-oss.py`（721） | 网关（三个脚本均可 `--mock` 离线） | 已入库、已实测（真实 OSS 未验证） |
| 07 多智能体协作与主管模式 | `ecommerce-multi-agent-collaboration.py`（280）、`finance-agent-with-tool-dispatch.py`（266）、`supervisor-multi-domain-agent.py`（305）、`tool-call-and-output-parsing.py`（441） | 网关（四个脚本均可 `--mock` 离线） | 已入库、已实测 |
| 08 界面部署与链路追踪 | `customer-support-bot.py`（453） | 网关 + Gradio 5.50.0（**已装、界面已真启**）+ LangSmith（无 key） | 已入库；界面已验证，真实 trace / 截图内容**未验证** |
| 09 旅游规划智能体与长期记忆 | `llm.py`（73）、`memory.py`（116）、`tools.py`（174）、`graph.py`（204）、`main.py`（170） | 网关 + 高德（可选，无 key 降级为样本数据）+ SQLite（标准库） | 已入库、已实测（真实高德未打通） |
| 10 电商退款流程与人工审核 | `refund-agent.py`（382） | 网关（只用来写文案，不参与路由） | 已入库、已实测（订单与仓储为模拟数据） |
| 11 股票分析与趋势预测 | `stock-agent.py`（716）、`env-check.py`（68） | 网关 + `akshare`（实时行情）+ `plotly` + `scikit-learn` + Gradio（可选） | 已入库、已实测（真实行情随日期变化） |

> 依据：各目录实际文件，行数用 Python `read().splitlines()` 逐文件实测（2026-11-29）；`git ls-tree --name-only HEAD` / `git status --short`
> 口径提醒：本机 PowerShell 的 `Get-Content` 统计行数会偏少（实测 409 行的文件被数成 336 行），**行数一律用 Python 统计**，别用 `Get-Content` / `Measure-Object -Line` 下结论。

### 1.4 根目录必备文件

`README.md`、`requirements.txt`、`.env.example`、`.gitignore`、`.gitattributes`。新增根文件前先问：能不能放进章目录？根目录只放全仓共用的东西。

> 依据：`git ls-tree --name-only HEAD` 根层只有这 5 个文件

---

## 二、命名与文件放置

### 2.1 目录

- 章目录：`NN主题/`，两位数字序号 + 中文主题，**中间不加空格、不加下划线**（`03RAG检索`、`05数据库与多工具协作`）。
- 新章按现有序号顺延，序号一旦发布不再改（会牵连所有文档链接）。

> 依据：现有 11 个章目录命名（01~11）；`README.md` 目录结构树（文匠收尾中）

### 2.2 脚本文件

- 项目原创脚本用**英文短横线小写**：`basic-chatbot.py`、`linear-workflow.py`、`non-linear-workflow.py`、`multi-agent-data-analysis-workflow.py`。
- **沿用原文件名的脚本不再改名**（下划线 / 大小写混排都不动）：`Memory-Tool-Chatbots.py`、`weather_query_deepseek.py`、`LangGraph_Multi-tool_Collaborative_AI_Assistant.py`、`LangGraph_database_connection_and_operation.py`、`customer-service-state-machine.py`、`data-analysis-with-recovery.py`。
- 07 / 08 两章同样遵守：`supervisor-multi-domain-agent.py`、`finance-agent-with-tool-dispatch.py`、`ecommerce-multi-agent-collaboration.py`、`tool-call-and-output-parsing.py`、`customer-support-bot.py` 全部小写短横线。
- 09 / 10 / 11 同样遵守：`stock-agent.py`、`refund-agent.py`、`env-check.py` 小写短横线；09 章按模块拆成 `llm.py` / `memory.py` / `tools.py` / `graph.py` / `main.py`，**模块名只用单词、不加前缀**。
- 文件名一旦发布不改（会牵连文档里的链接与行号锚点）。
- 一个章目录内脚本不超过 3~4 个；再多就该拆章。

> 依据：`05数据库与多工具协作/README.md` L3「保持原文件名与原业务逻辑」；各目录实际文件名

### 2.3 文档文件

| 文档类型 | 命名 | 例子 |
|---|---|---|
| 根总览 | `README.md` | 根目录 |
| 章级导读（定位 / 怎么跑 / 跑出来什么样） | `README.md` | `04智能体工作流/README.md` |
| 逐段代码详解 | `<脚本名>代码详解.md` 或 `<主题>代码详解.md` | `RAG.py代码详解.md`、`智能体工作流代码详解.md` |
| 环境 / 修复记录 | `环境修复说明.md` | `03RAG检索/环境修复说明.md` |

一个章可以只有章 README，也可以「章 README + 代码详解 + 环境说明」三件套。**章 README 是入口，不得缺失**（06 章 2026-11-28 已补齐，1211 行）。

> 依据：`04智能体工作流/README.md` L3-5；`README.md` L21-42；`06状态持久化与断点续跑/README.md`

### 2.4 图片与二进制

- 图放**对应章目录**，与引用它的 md 同级，用相对路径 `./xxx.png` / `../xxx/xxx.png` 引用。
- 命名语义化：`graph-structure.png`（单图结构）、`graph-compare.png`（对比图）、`rag_graph.png`（运行流程图）。
- 二进制由 `.gitattributes` 统一声明，不做换行转换。
- **新图一律用 Mermaid 内联写在 md 里**（见 0.2），不再新增 PNG；已有四张 PNG 保留，不删不改。
- 既有 PNG：`02带记忆的机器人/` 两张（图结构 / 对比图）、`03RAG检索/rag_graph.png`、`08界面部署与链路追踪/langsmith-trace.png`（**外部追踪页截图**，非本章运行截图，引用时必须写明，见 10.8）。

> 依据：`02带记忆的机器人/` 两张 PNG；`03RAG检索/rag_graph.png`；`.gitattributes` L17-30

### 2.5 一个脚本一个主题

脚本只做它文档里写的那件事。要演示第二种写法，另建脚本（04 章的三个脚本就是三种形态各一份），不要把多个演示塞进一个文件加 `if` 开关。

> 依据：`04智能体工作流/README.md` L39-44、L138-142

---

## 三、环境与运行

### 3.1 解释器

- Python **3.10+，64 位**；本项目实际使用 **3.12.3**，虚拟环境固定在仓库根 `.venv/`。
- 一律用 `.venv\Scripts\python.exe`（或激活后的 `python`）跑脚本。**依赖装在哪个解释器，就必须用哪个解释器运行** ——「明明装了却提示缺依赖」基本都是解释器不一致。
- 可用解释器路径：`D:\langgraph-tutorial\.venv\Scripts\python.exe`。

> 依据：`03RAG检索/环境修复说明.md` L29-32；`.venv\Scripts\python.exe -V` = Python 3.12.3

### 3.2 Windows 中文控制台先设编码

跑任何带 emoji / 中文输出的脚本前：

```powershell
$env:PYTHONIOENCODING = "utf-8"
```

否则 `✅ 📊 🚀` 之类字符会触发 `UnicodeEncodeError` / 乱码。03 章另有代码级兜底（只放宽 `errors`，不改编码）。

> 依据：`README.md` L128；`03RAG检索/RAG.py代码详解.md` L77-97

### 3.3 从哪里运行

- 在**仓库根目录**运行最稳：`load_dotenv()` 会向上查找并加载根 `.env`。
- 03 章例外：它用 `Path(__file__).resolve()` 定位，脚本在任意工作目录都能找到 `test.pdf` 与索引；但文档里的命令示例以 `03RAG检索` 目录为准。
- 新增脚本**必须**用 `Path(__file__).resolve().parent` 而不是相对路径定位自己的资源。

> 依据：`02带记忆的机器人/README.md` L81；`RAG.py代码详解.md` L133-138

### 3.4 依赖管理

- 依赖统一写进根 `requirements.txt`，从根目录安装：`pip install -r requirements.txt`。
- 章专用依赖在 `requirements.txt` 里按章分块注释，**不另建章级 requirements**。
- 安装统一用 `python -m pip`（不用 `pip.exe`）；慢时可加阿里云 HTTPS 镜像。PowerShell `Invoke-WebRequest` 报 TLS 错不代表网络真不通（pip 走 Python 自己的 SSL）。

> 依据：`requirements.txt` L28-61；`03RAG检索/环境修复说明.md` L51-73

### 3.5 各章标准运行命令

```powershell
$env:PYTHONIOENCODING = "utf-8"

# 01 / 02
.venv\Scripts\python.exe "01基础聊天机器人/basic-chatbot.py"
.venv\Scripts\python.exe "02带记忆的机器人/Memory-Tool-Chatbots.py"

# 03：自检 → 首次建库+测试 → 直接提问 → 强制重建 → 离线演示
.venv\Scripts\python.exe 03RAG检索/RAG.py --doctor
.venv\Scripts\python.exe 03RAG检索/RAG.py
.venv\Scripts\python.exe 03RAG检索/RAG.py "这份文档主要讲了什么？"
.venv\Scripts\python.exe 03RAG检索/RAG.py --rebuild
.venv\Scripts\python.exe 03RAG检索/RAG.py --mock

# 04
.venv\Scripts\python.exe 04智能体工作流/linear-workflow.py
.venv\Scripts\python.exe 04智能体工作流/non-linear-workflow.py
.venv\Scripts\python.exe 04智能体工作流/multi-agent-data-analysis-workflow.py

# 05：天气 / 多工具 / NL2SQL（都是交互循环，exit 退出）
.venv\Scripts\python.exe "05数据库与多工具协作/weather_query_deepseek.py"
.venv\Scripts\python.exe "05数据库与多工具协作/LangGraph_Multi-tool_Collaborative_AI_Assistant.py"
.venv\Scripts\python.exe "05数据库与多工具协作/LangGraph_database_connection_and_operation.py"

# 06：离线全绿 → 演示断点续跑 → 按概率失败 → 自定义检查点器（--oss 需 OSS_* 配置）
.venv\Scripts\python.exe 06状态持久化与断点续跑/customer-service-state-machine.py --mock
.venv\Scripts\python.exe 06状态持久化与断点续跑/data-analysis-with-recovery.py --mock
.venv\Scripts\python.exe 06状态持久化与断点续跑/data-analysis-with-recovery.py --fail-once
.venv\Scripts\python.exe 06状态持久化与断点续跑/data-analysis-with-recovery.py --fail-rate 0.5
.venv\Scripts\python.exe 06状态持久化与断点续跑/custom-checkpointer-local-oss.py --mock
.venv\Scripts\python.exe 06状态持久化与断点续跑/custom-checkpointer-local-oss.py --oss   # 需 oss2 + OSS_* 四项

# 07：四个案例，无参数走网关、--mock 走离线（跑完即退，不是交互循环）
.venv\Scripts\python.exe "07多智能体协作与主管模式/supervisor-multi-domain-agent.py" --mock
.venv\Scripts\python.exe "07多智能体协作与主管模式/finance-agent-with-tool-dispatch.py" --mock
.venv\Scripts\python.exe "07多智能体协作与主管模式/ecommerce-multi-agent-collaboration.py" --mock
.venv\Scripts\python.exe "07多智能体协作与主管模式/tool-call-and-output-parsing.py" --mock

# 08：默认启 Gradio（127.0.0.1:7860，--port 换端口）/ --selftest 无界面 / --mock 离线
.venv\Scripts\python.exe "08界面部署与链路追踪/customer-support-bot.py"
.venv\Scripts\python.exe "08界面部署与链路追踪/customer-support-bot.py" --port 7861
.venv\Scripts\python.exe "08界面部署与链路追踪/customer-support-bot.py" --selftest
.venv\Scripts\python.exe "08界面部署与链路追踪/customer-support-bot.py" --mock --selftest

# 09：模块化五文件，main.py 默认/自检/离线（默认 7860，--port 可换）
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆/main.py"
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆/main.py" --selftest
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆/main.py" --mock --selftest
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆/main.py" --mock --port 7862

# 10：四条 CLI 形态，--audit 选人工审核的模拟结果
.venv\Scripts\python.exe "10电商退款流程与人工审核/refund-agent.py"
.venv\Scripts\python.exe "10电商退款流程与人工审核/refund-agent.py" --selftest
.venv\Scripts\python.exe "10电商退款流程与人工审核/refund-agent.py" --mock --selftest
.venv\Scripts\python.exe "10电商退款流程与人工审核/refund-agent.py" --mock --selftest --audit approve|reject|pending
.venv\Scripts\python.exe "10电商退款流程与人工审核/refund-agent.py" --mock --port 7862

# 11：真实行情（需网络）/ --mock 固定样本 / env-check 依赖体检 / 界面
.venv\Scripts\python.exe "11股票分析与趋势预测/stock-agent.py" --selftest
.venv\Scripts\python.exe "11股票分析与趋势预测/stock-agent.py" --mock --selftest
.venv\Scripts\python.exe "11股票分析与趋势预测/stock-agent.py" --mock --port 7864
.venv\Scripts\python.exe "11股票分析与趋势预测/env-check.py"
```

- 交互式脚本的退出词：01 是 `quit` / `exit` / `q`；02 是 `exit` / `quit` / `退出`；05 三个脚本都是 `exit`。**04 / 06 / 07 / 08 都不是交互循环**，跑完即退（06 参数化、07 跑内置用例、08 `--selftest` 跑 5 条用例）。
- **08 的界面**：本机 `.venv` 已装 `gradio 5.50.0`（`requirements.txt` 声明 `gradio>=5.0,<6.0`，**故意不钉死**，方便换平台安装），默认启动与 `--port 7861` 均实测 HTTP 200；**缺依赖时仍优雅降级**——打印 `pip install "gradio>=5.0,<6.0"` 与「可用 --selftest 无界面验证」后 exit 0（见 10.8）。
- 09 / 10 / 11 各有本地 Gradio 界面（默认端口同为 7860），同时开会撞端口，演示时用 `--port` 错开（7862 / 7864）。
- **11 章的真实行情依赖网络**：非交易日或接口变动时可能取不到数据；`--mock` 走内置固定样本，输出可逐字复现，演示与验收优先用它。
- 换 PDF 或换向量模型后必须 `--rebuild`；索引指纹（PDF 名/大小/时间、向量模型、切分参数）变了会自动重建。

> 依据：`README.md` L73-96、L117-126；`03RAG检索/环境修复说明.md` L140-152；`05数据库与多工具协作/README.md` L290-292；`06状态持久化与断点续跑/*.py` 的 `add_argument`；`07多智能体协作与主管模式/README.md` L139-146；`08界面部署与链路追踪/README.md` 第 3 节（三种 CLI 形态 L161-165）与 5.3 / 5.4 代码块；09 / 10 / 11 各章 README 的「运行准备」与 `add_argument`（`--mock` / `--selftest` / `--port` / `--audit`）

### 3.6 没有 Key 时的行为（已知差异，必须照实写）

| 脚本 | 无 Key 行为 |
|---|---|
| 03 `RAG.py` | 自动降级 `--mock`，全流程可跑 |
| 04 `multi-agent-data-analysis-workflow.py` | 自动离线模式，仍出完整报告 |
| 04 `linear-workflow.py` / `non-linear-workflow.py` | **模块导入阶段就构造 `ChatOpenAI`，没 Key 直接抛错** |
| 05 天气问答 | 天气数据降级成错误串，两次模型调用照常发生 |
| 05 多工具协同 | 顶层校验 `AMAP_API_KEY`，缺了直接抛 |
| 06 三个脚本 | 无 `LLM_API_KEY` / `deepseek_API_KEY` 时自动切 `--mock` 并打印中文提示，全流程可跑 |
| 06 `--oss` | 缺 `oss2` 时**优雅跳过**（打印跳过原因、不报错退出）；协议层逻辑已用本地文件后端跑通 |
| 07 四个脚本 | 无 Key 且不加 `--mock` 也**不崩**：打印「未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式」后照常跑完 |
| 08 默认（已装 gradio 5.50.0） | 正常启动界面，监听 `127.0.0.1:7860`（`--port` 可换）；默认端口与 7861 实测均 HTTP 200 |
| 08 缺 gradio（降级路径仍保留） | 打印 `pip install "gradio>=5.0,<6.0"` + 「可用 --selftest 无界面验证」后 exit 0，**不启界面** |
| 08 在线且装了 gradio 但无 Key | `get_llm()` 惰性构造 `ChatOpenAI(api_key=None)` 时抛 `OpenAIError: Missing credentials`（实测），所以无 Key 演示必须加 `--mock` |
| 09 无大模型 Key | 自动切「离线 mock」并打印中文提示；模型网关配置无效时同样降级（`llm.py` L48-72） |
| 09 无 `AMAP_API_KEY` | 工具层降级为**样本数据**并附「已使用模拟数据」提示，不中断流程（`tools.py` L25、L97-153） |
| 10 无大模型 Key | 自动切离线 mock，**规则路由照常执行**（模型只负责文案，不参与分支判断） |
| 11 缺依赖 | 缺 `akshare` 时真行情路径抛中文错误并提示改用 `--mock`；`--mock` 只用内置样本，不调 akshare、不调模型 |
| 11 无大模型 Key | 真行情照跑，模型静默降级成规则文本（实跑 43 行、指标不变，验收已确认） |

> 依据：`README.md` L51-53；`04智能体工作流/README.md` L85；`05数据库与多工具协作/README.md` L289-291；`06状态持久化与断点续跑/README.md` 12.1；`07多智能体协作与主管模式/README.md` L150；`08界面部署与链路追踪/README.md` 11.1 + `.venv` 实测

### 3.7 「真实运行」不等于随便 `import`

`linear-workflow.py` 没有 `if __name__ == "__main__":` 保护，**`import` 它就会真跑一次工作流、消耗一次模型调用**。验证脚本时优先 `python <脚本>` 或 `python -m py_compile`，不要为了「看一眼」去 import 有顶层副作用的脚本。

> 依据：`04智能体工作流/README.md` L48

---

## 四、模型与密钥纪律

### 4.1 密钥只进 `.env`，不进代码

- 所有真实密钥放根目录 `.env`（或 `05数据库与多工具协作/.env`，同样被忽略），代码里只 `os.getenv(...)`。
- 严禁把密钥写进 `.py`、`.md`、`.env.example`、README、提交信息、日志、截图、聊天记录。
- **不打印密钥**：脚本和文档都不要 `print` key / 连接串。05 章改造时已删除打印 key 的分支；但 NL2SQL 仍会打印含口令的 MySQL 连接串（历史行为，未改），因此**别在共享终端/录屏里跑 NL2SQL，也别把输出贴到群里**。

> 依据：`README.md` L152-162；`05数据库与多工具协作/README.md` L226-229、L259；`02带记忆的机器人/README.md` L175

### 4.2 变量名（只写名字，不写值）

| 变量 | 用途 | 谁在用 |
|---|---|---|
| `deepseek_API_KEY` | 01 / 02 / 04 读的网关密钥（变量名**小写 `deepseek` 开头**，历史上就这么写） | 01、02、04 |
| `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | 项目统一网关地址 / 模型名 / 统一密钥（03 / 05 / 06 / 07 / 08 / 09 / 10 / 11 优先读 `LLM_API_KEY`，未配时回退 `deepseek_API_KEY`） | 03、05~11 |
| `ARK_BASE_URL` / `ARK_API_KEY` | 火山方舟（豆包向量） | 03 |
| `EMBEDDING_MODEL` / `EMBEDDING_FALLBACKS` / `EMBEDDING_BATCH_SIZE` | 首选 / 备用豆包向量模型、批大小（豆包单批上限 10） | 03 |
| `WEATHER_API_KEY` / `AMAP_API_KEY` | OpenWeather / 高德（高德在 09 章可选，缺了降级为样本数据） | 05、09 |
| `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` / `DB_NAME` | 本地 MySQL 演示库（只读 `users` 表） | 05 |
| `OSS_ENDPOINT` / `OSS_BUCKET` / `OSS_ACCESS_KEY` / `OSS_PREFIX` | 阿里云 OSS 检查点器（`--oss` 才用；`oss2` 未装时优雅跳过） | 06 |
| `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` / `LANGSMITH_ENDPOINT` | LangSmith 链路追踪（`LANGSMITH_PROJECT` 默认 `customer-support-bot`；无 key 就跳过追踪，不影响对话） | 08 |

大小写必须一致（`deepseek_API_KEY` 写成别的样子会拿到 `None`）。新章节引入新 key，先在 `.env.example` 加**占位符**，再改代码。

> 依据：`.env.example` L12-48；`02带记忆的机器人/README.md` L73、L177；`05数据库与多工具协作/README.md` L257；`03RAG检索/环境修复说明.md` L79-90；`06状态持久化与断点续跑/custom-checkpointer-local-oss.py` L532-543

### 4.3 模型与网关（全项目统一，不得各自为政）

**大模型网关统一使用下面这一套，全仓唯一口径**（lead 2026-11-28 明确）：

```dotenv
# 网关地址
LLM_BASE_URL=https://tokenrhythm.studio/v1
# 模型名：deepseek-v4.1-flash-1017 就是这台网关上注册的名字
LLM_MODEL=deepseek-v4.1-flash-1017
```

- 所有章（01~11）都走这台网关、这个模型名；**不新开端点、不换模型名、不按章各用一套**。
- 密钥仍只写变量名：01 / 02 / 04 读 `deepseek_API_KEY`；03 / 05 / 06 / 07 / 08 优先 `LLM_API_KEY`，未配时回退 `deepseek_API_KEY`（见 4.2、4.4）。
- 温度按章保持现状：01 / 04 为 0，02 为 0.7。要改温度属于行为改动，走码匠 + 章 README 记录，不夹在「只加注释」里。
- **火山方舟只用于向量（豆包 embedding）**，模型名是**短横线**版本，与网关的带点名**不能互换**：把带点名发给方舟会 404，把短横线名发给网关也不行。所以地址和模型名必须是两个独立配置项，且大模型侧只认上面这套。
- 首选向量模型在当前方舟账号下未开通时会 404，脚本按 `EMBEDDING_FALLBACKS` 顺序自动回退并打印「已自动回退」，**不要为此改代码**。

> 依据：lead 2026-11-28 明确（本版口径）；`.env.example` L14-23；`04智能体工作流/README.md` L83；`03RAG检索/环境修复说明.md` L100-132
> **【待确认】** `.env.example` L20-23 仍保留「若改用火山方舟直连大模型」的注释块（`deepseek-v4-1-flash-261017`），与「统一网关唯一口径」略有出入；是否删掉那段注释，请 lead 定（属文匠范围）。

### 4.4 客户端类型：一律 `ChatOpenAI`，禁直连 SDK

- 所有章一律用 `langchain_openai.ChatOpenAI`（OpenAI 兼容协议）连网关。**禁止** `dashscope`、`langchain_qwen`、通义千问直连 SDK，以及自写 `BaseChatModel` 包装类。
- 理由是「换模型只改 `.env`」：多一套 SDK 就多一套依赖、多一个 key 变量、多一段版本兼容代码。
- `load_dotenv()` 用默认行为（从脚本目录向上逐级找根 `.env`），**章内不放 `.env`**；import 阶段不得因缺 Key 报错（应延迟到构造客户端时，或直接降级）。
- 每个脚本提供 `--mock` 离线模式；无 Key 时自动降级并打印中文提示。
- 01 / 02 / 04 目前只读 `deepseek_API_KEY`（历史命名，可跑，见 4.2），03 / 05 / 06 优先 `LLM_API_KEY`、回退 `deepseek_API_KEY`。

> 依据：03 / 05 / 06 三章实证（`RAG.py` L136-142、`weather_query_deepseek.py` L40-46、`customer-service-state-machine.py` L47-52）；`05数据库与多工具协作/README.md` L110、L257-258；`06状态持久化与断点续跑/README.md` 8.1
> **已解决（2026-11-28）**：`05数据库与多工具协作/LangGraph_database_connection_and_operation.py` 曾残留 `langchain_qwen` / `dashscope` 双导入，经码匠改造后实测 L29 为 `from langchain_openai import ChatOpenAI`，`ChatQwen` 类与 `print(api_key)` 分支已删；全文 `langchain_qwen|ChatQwen|dashscope` 只剩 1 处**注释**里的改造说明，无功能性接入。
> **注意**：`LangGraph_Multi-tool_Collaborative_AI_Assistant.py` 全文**不调用任何模型**（正则拆意图 → dispatch → 真实 HTTP 工具 → 计算器），是「纯规则驱动」对照组，不是漏改网关；它唯一的外部 key 是 `AMAP_API_KEY`。

### 4.5 密钥泄露应急

发现密钥进了版本库：立刻在服务商后台**吊销并轮换**，光从 Git 历史删文件没用。

> 依据：`README.md` L162

---

## 五、代码改动纪律

### 5.1 「只加注释」的硬标准（五关全过才算完成）

1. **去掉注释后与源文件逐行等价**（忽略行尾空白）；
2. **`py_compile` 通过**；
3. **AST 等价**：字符串常量（含 f-string 与三引号 prompt 内文本）逐字节相同；
4. **三引号 / prompt 内部零改动**，未合并或拆分任何语句；
5. **真实运行一次**（交互式脚本至少跑通一轮；无 Key 会降级的，要写明走了哪条降级路径）。

> 依据：`05数据库与多工具协作/README.md` L204-209（1~4 关原文）；第 5 关为团队约定，文档里暂无
> **已澄清（2026-11-29）**：第 5 关按 7.5 的第 2、3 条执行——`--mock` 输出块逐字并贴进章 README，真调网关输出按「同结构、关键字段一致」判并注明是实测；跑不到的条件（缺 MySQL / 缺第三方 key / 缺依赖）照实写「未真跑」。05 章 README 已按此写完各脚本验证状态。

### 5.2 prompt / 提示词字符串禁改

三引号 prompt、`ChatPromptTemplate` 里的消息文本、f-string 里的示例 JSON，**一个字符都不许动**。原因：prompt 决定模型行为，改动等于改业务逻辑，且这类改动最容易被「只是加注释」的授权掩盖。

要大改 prompt，走「改写版」路线（04 章那类重写 + 修 bug 的脚本），并在章 README 里列差异清单。

> 依据：`05数据库与多工具协作/README.md` L208-209、L236、L263-265

### 5.3 什么可以改、什么不能改

| 类别 | 允许 | 依据 |
|---|---|---|
| 模型接入层（网关地址、key 变量、客户端类型） | **允许集中改造**，需在章 README 记录差异 | `05数据库与多工具协作/README.md` L253-265 |
| 业务逻辑（图结构、`@tool`、SQL 生成、缺省值） | 「只加注释」任务中**不许动**，问题只记录 | 同上 L263 |
| 代码里已知的保真问题（如 `result_state` 类型错误、`http://` 地理编码、打印口令） | **只记录、不修**，进章 README「已知的保真问题」表 | 同上 L234-247 |
| 修 bug | 只允许在**改写版**脚本里做（04 / 05 / 06），并写修复清单 | `04智能体工作流/README.md` L4-5、L142 |

### 5.4 编码与路径

- `.py` 一律 UTF-8，文件头保留编码声明；换行由 `.gitattributes` 统一（`.py`/`.md`/`.txt` = LF）。
- 资源路径用 `Path(__file__).resolve().parent` 推导，不写死盘符、不依赖当前工作目录。
- 中文路径是已知雷区：faiss 原生 `save_local` 在中文路径下失败，本项目改用 pickle 字节序列化保存索引 —— 别「优化」回去。

> 依据：`.gitattributes` L1-15；`RAG.py代码详解.md` L133-138；`03RAG检索/环境修复说明.md` L154-163

### 5.5 原稿对照：两种档位

参考原稿放在 `LangGraph-Dev-AI-Agent-Code/`（被 `.git/info/exclude` 排除，**永不入库**；其中 `.env` 含真实 key，禁止拷贝、禁止贴值）。按任务选档位，并在交付物里写清是哪一档：

| 档位 | 允许做什么 | 自查项 | 用在哪 |
|---|---|---|---|
| **保真档** | 只加逐行中文注释，不改任何语句 | ① 去注释等价；② 字节级还原；③ AST 等价；④ 字符串常量逐字节相同 | 01 / 02 / 03 |
| **改写档** | 允许重构、修 bug、换模型接入层 | 除上面四项外，必须在章 README「与原稿的差异」里逐条写「改了什么、为什么」 | 04~11 |

- 代码统一**逐行中文注释**；多行 prompt 的三引号字符串**内部不插 `#`**（否则会进模型输入）。
- 文件编码统一 LF、UTF-8 无 BOM、**结尾留一个换行**。

> 依据：`05数据库与多工具协作/README.md` L204-209、L253-265；`06状态持久化与断点续跑/README.md` 8；`.git/info/exclude` L8-10

### 5.6 原稿的缺陷不照抄

原稿里这几类问题**一律改掉**，并在章 README「已知限制」里如实写明「原稿怎么写的、这里为什么这么改」：

- 假的 `CompatCheckpointTuple` / `MinimalCompat` 类型补丁 + 给 `put_tuple` 打补丁；
- 把 `metadata.step` 塞进 checkpoint 内部（正确位置是 `CheckpointTuple.metadata`，与 `checkpoint` 同级）；
- 用随机抛异常冒充失败演示（应给 `--fail-once` / `--fail-rate` 这类**显式开关**，默认走成功分支）；
- `print` 出 key / 含口令的连接串。

> 依据：`06状态持久化与断点续跑/README.md` 8.2、12.1；`04智能体工作流/README.md` L4-5；`05数据库与多工具协作/README.md` L234-247

### 5.7 依赖版本以 `.venv` 实测为准

原稿写的版本号**不作数**，一律以仓库 `.venv` 实际安装为准（2026-11-28 实测：`langgraph` **1.2.22**、`langgraph-checkpoint` **4.3.2**、`langchain-openai` **1.8.0**、Python **3.12.3**）。文档里写版本号前必须用 `importlib.metadata.version()` 现场核对。

> 依据：`.venv\Scripts\python.exe -c "..."` 实测；`06状态持久化与断点续跑/README.md` 8.2 的版本列

### 5.8 谁来改代码

代码只由**码匠**改；项目主管不动 `.py`；文匠不动 `.py`；验匠跑验证、不改业务逻辑。要改代码，在群里转给码匠。

> 依据：团队分工（lead 派工口径）

---

## 六、文档纪律

### 6.1 必备内容

- **根 `README.md`**：项目一句话介绍、当前进度表（目录/主题/状态）、目录结构树、**一张项目总览 Mermaid 图（见 0.2）**、环境要求、各章快速开始、各脚本差别、密钥安全。
- **章 `README.md`**：首屏三问（做什么 / 怎么跑 / 跑出来什么样）、文件清单（文件名/行数/一句话）、运行前准备（依赖版本 + 环境变量 + 命令）、**每个脚本一张 Mermaid 流程图（见 0.2）**、实测输出、常见问题。
- **`代码详解.md`**：整体架构 / 图结构图 / 关键流程的分步图 / 逐段精讲（带行号）/ 设计决策 / 常见坑 / 自检清单。

> 依据：`README.md` L5-53；`04智能体工作流/README.md` L9-19；`02带记忆的机器人/README.md` L10-22

### 6.2 事实标准

- 行号、行数、版本号、函数名**必须从当前源码核对**，不凭记忆写；加注释后行号会整体位移，改完代码要回查文档里的 `#Lxx` 链接。
- 章 README 与代码详解的**分工不重叠**：README 讲定位与怎么跑，详解讲为什么这么写；同一段解释不要两边各写一份。
- 贴输出必须是**实测**的、脱敏的；没跑过的不要编（05 章就明确写「静态校验，未真跑」）。
- **统计行数一律用 Python**（`len(open(p, encoding='utf-8').read().splitlines())`）。本机 PowerShell 的 `Get-Content` / `Measure-Object -Line` 会把行数数少（2026-11-28 实测：409 行的 README 报成 336 行），拿它写进文档必错。

> 依据：`05数据库与多工具协作/README.md` L198-202；`04智能体工作流/README.md` L3-5

### 6.3 密钥脱敏写法

文档里出现 key 只能用 `sk_tr_****` 这种**统一脱敏片段**（前缀 + 固定星号）。**不许**出现「前缀 + … + 真后缀」这种可推测片段。

> 依据：`README.md` L155
> **已解决（2026-11-29，`6c13068`）**：`03RAG检索/环境修复说明.md` 原先的「前缀 + 省略号 + 后缀」片段已改成纯星号脱敏（`sk_tr_****` / `ark-****` / `sk-****`），全文不再有可推测片段。

### 6.4 文档之间必须互相可点

- 根 README 的目录树与实际目录**必须同步**；新增章要在进度表加一行。
- 章文档结尾提供「相关文档」链接（根 README、前后章、代码详解）。
- 章内目录（TOC）用锚点，与标题文字严格对应。

> 依据：`README.md` L144-150；`05数据库与多工具协作/README.md` L299-304

### 6.5 谁来写文档

文档只由**文匠**写；项目主管只维护本文件 `PROJECT-RULES.md`。

> 依据：团队分工

### 6.6 长章 README 的结构模板（1000 行以上或多案例）

章 README 超过约 1000 行、或一章含多个案例时，按下面顺序写（06 章 1211 行为实证模板）：

`目录 → ①章节定位 → ②案例/脚本对照表 → ③运行前准备（依赖 + 环境变量 + 命令）→ ④~⑥逐节精讲（每个脚本一节，带行号锚点）→ ⑦运行产物 → ⑧与原稿的差异 → ⑨密钥与安全提醒 → ⑩API 速查〔可插〕→ ⑪动手实验〔可插〕→ ⑫已知限制与未验证项 → ⑬常见问题 → ⑭自查清单 → 相关文档`

- 「已知限制与未验证项」是**必填节**：没验证的、缺依赖的、行为被改写的，都在这里写明「没验证什么、为什么」。
- 结尾「相关文档」给相对链接（根 README、前后章、代码详解）。
- 图文：按 0.2 的**硬要求**，每个脚本一张 Mermaid 流程图（不是「能用就用」）；ASCII 分层图可作补充，章内**不得引用不存在的图片文件**。

> 依据：`06状态持久化与断点续跑/README.md`（14 节标题实测）、`05数据库与多工具协作/README.md` L198-202、`04智能体工作流/README.md` L3-5

---

## 七、提交与发布

### 7.1 提交信息前缀（现有历史全部遵守）

| 前缀 | 用途 | 历史例子 |
|---|---|---|
| `feat:` | 新增脚本 / 新增章节代码 | `feat: 03 RAG 检索（LangGraph + FAISS + 豆包向量，含代码详解与流程图）` |
| `fix:` | 修依赖、修 bug | `fix: requirements 补齐 faiss-cpu / pypdf / openai 依赖并修正注释` |
| `docs:` | 只动文档 / README / `.env.example` 说明 | `docs: 新增 01/04 章 README，根 README 补目录与进度行` |

格式：`<type>: <一句话中文说明>`，说明里点明**章节号 + 改了什么**。一次提交只做一类事（代码和文档分开提，除非是「新增章 + 该章文档」这种天然一体的）。

> 依据：`git log --oneline -20`（17 条历史全部符合 `feat:` / `fix:` / `docs:` 前缀）

### 7.2 提交前自检（必须全绿）

```powershell
git status --short          # 确认没有 .env / 临时文件混进来
git diff --cached           # 逐行看
git diff --cached | Select-String -Pattern 'sk-[A-Za-z0-9_-]{16,}|ark-[a-f0-9]{8}-|tvly-|lsv2_|gho_'
```

- 暂存区里出现 `.env`、`sk-`、`ark-`、`gho_` 之类：**立即停下**，从暂存区撤掉。
- 只提交「本次任务相关」的文件；别人正在改的东西（根 `README.md`、`03RAG检索/RAG.py代码详解.md`、本规则文件）不要顺手带上。

> 依据：`README.md` L156-160；`05数据库与多工具协作/README.md` L230

### 7.3 推送方式

- 远端：`origin` = `https://github.com/xiaowang018/langgraph-tutorial.git`，主线 `main`，**直接在 `main` 上提交推送**（历史提交全在 `main`，无分支 PR 流程，具体条数用 `git rev-list --count HEAD` 现查）。当前仓库是**公开**仓库，入库即公开。
- `gh` 已登录账号 `xiaowang018`（token scope 含 `repo`，https 协议），本机 `gh version 2.102.0`。
- 推送用「一次性 http extraHeader + 禁用交互提示」的方式，避免凭据落盘和卡在密码提示：

```powershell
$env:GIT_TERMINAL_PROMPT = "0"
$token = gh auth token
git -c http.extraHeader="Authorization: Basic $([Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("x-access-token:$token")))" push origin main
```

- 推送后核对远端 SHA：
  1. `git rev-parse HEAD` 与 `git rev-parse origin/main` 应一致；
  2. 若 `git ls-remote` 连不上 github.com（curl 28 / 443 超时），**不要反复重试**，改用 `gh api repos/xiaowang018/langgraph-tutorial/git/ref/heads/main --jq .object.sha`（走 api.github.com，不同线路）；
  3. 推完复查 `git config --local --get-regexp 'extraheader|credential'` 应为空，token 不落盘。

> 依据：`git remote -v`、`git rev-parse --abbrev-ref '@{u}'`、`gh auth status`（均 2026-11-28 实测）；推送命令与 `gh api` 兜底为 06 章推送实证（`a8deb88`）
> **【待确认】** 该推送方式是否长期固定下来写进规则；另外是否允许开分支 + PR 也没定。

### 7.4 谁推送

**验匠**负责跑验证并提交推送；项目主管不推送，码匠 / 文匠不直接推。

> 依据：团队分工

### 7.5 验收清单（三级：码匠自查 → 文匠自查 → 验匠复验）

**提交前必须全绿**，任何一项红就退回上一环：

1. `py_compile` 全过（`.venv` 解释器）。
2. 真跑：有 Key 走网关真模型 + `--mock` 各一次，全部 exit 0；跑不了的（缺 MySQL / 缺第三方 key / 缺 `oss2` / 缺 LangSmith key）**照实写「未真跑」**，不许把没跑过的输出当实测。
3. 文档：行号锚点 0 越界；**`--mock` 输出块要求逐字复现**；**真调网关的输出受模型非确定性影响，按「同结构、关键字段一致」判**，不逐字比对；对不上退回文匠。
4. 新手可读性（0.3）：首屏三问齐全；每脚本有 Mermaid 流程图且节点名能在源码里搜到；命令块可直接复制。
5. 密钥扫描：`sk-` / `ark-` / `LTAI` / 含口令连接串 0 命中；staged 内容里没有 `.env`。
6. 编码：staged blob 全部 LF、无 BOM、尾部有换行（`git diff --cached --check` + blob 抽查）。
7. 提交范围：只显式 `git add <具体路径>`，**禁止 `git add .`**；不动别的章、不动根 README（除非本任务就是改它）。
8. 提交 `feat:` / `fix:` / `docs:` 前缀，push `main`，报 commit 号 + 远端 SHA。
9. **未验证项必须显式标注**：章 README 的「已知限制与未验证项」要写明「没验证什么、为什么、怎么才算验证过」；不许把「缺依赖优雅降级」写成「功能已验证」。
10. **带图章节只能做格式校验**：当前模型不支持图像输入（`read_image` 直接报错），PNG/JPG 只能核格式、尺寸、字节数与二进制内是否嵌凭据；**内容级核对必须由人来做**，文档里要写清「未目视核对」。
11. **依赖真实网络数据的章节**（实时行情、实时天气等）：数字会随日期变化，必须①在章 README 写明**采集日期**；②提供固定样本的 `--mock`，其输出要能**逐字复现**；③真跑数字按「同结构、关键字段一致」判，验收人**自己跑一遍并记录当天数字**，不许拿别人的数字充数、网络不可用就如实写「只验了 mock 与降级」。

> 依据：06 / 07 / 08 / 11 章验收轮逐项实测（11 章复跑拿到 MA5 / MA20 / RSI / 置信度并记日期）；`05数据库与多工具协作/README.md` L198-209；`08界面部署与链路追踪/README.md` 11.1-11.3；`11股票分析与趋势预测/README.md` 第 9 节；`README.md` L152-162

### 7.6 版本基线的核对方式（不写死）

**本文件不记录「当前 HEAD 是哪个提交」「一共多少提交」这类数字**——写死了，本文档自己一提交就落后一个，还会误导后来对照的人。核对时现场跑：

```powershell
git rev-parse --short HEAD          # 当前提交
git rev-parse --short origin/main   # 远端主线
git rev-list --count HEAD           # 提交总数
git log --oneline -5                # 最近改动
git ls-tree --name-only HEAD        # 跟踪范围
```

- 判据只有一条：`HEAD` 与 `origin/main` **同点**即视为已同步；不同点就要报告差在哪个提交。
- 历史事实（哪一章由哪次提交入库、哪一轮验收暴露了什么）照常记录在第十节的「状态」与第十一节的变更记录里，但**不写成「当前 HEAD 是什么」**。
- 作者为同一账号；个人邮箱等身份信息不写进本文件。

> 依据：2026-11-29 发现「写死基线→自己一提交就落后」；本节改为命令化核对

---

## 八、团队分工与协作

### 8.1 角色

| 角色 | 干什么 | 不干什么 |
|---|---|---|
| lead（Chief） | 分派任务、定口径、裁决待确认项 | 不直接写码写文档 |
| 项目主管 | 维护本文件 `PROJECT-RULES.md`；核对事实；列待确认项 | **不改 `.py`、不改教程正文** |
| 码匠 | 写 / 改 `.py`、装环境、依赖问题 | 不写教程文档、不推送 |
| 文匠 | 写 / 改 `.md` 文档、README、代码详解 | 不改 `.py`、不推送 |
| 验匠 | 跑验证（AST / py_compile / 真实运行）、提交、推送 | 不改业务逻辑、不写文档正文 |

> 依据：lead 派工口径（团队约定）

### 8.2 协作规则

1. 一个任务一个负责人，跨角色的需求在群里转交，不私自越界改别人的文件。
2. 交接必须带**可复现的信息**：文件路径、运行命令、期望输出、已知问题。
3. 发现规则冲突 / 缺失 / 与现状不符：**项目主管不擅自决定**，列「待确认项」报 lead。
4. 每次规则变化，本文件同步更新并在第十一节追加一行变更记录。
5. 汇报固定四段：文档路径与篇幅、章节目录、核对过的现状事实、待确认项。
6. 文档评审以 0.3 新手可读性为准：图看不懂、命令跑不通、术语没解释的，退回文匠重写，不以「作者觉得清楚」结案。

> 依据：项目主管职责说明；本文第十一节

---

## 九、仓库卫生与临时文件

### 9.1 绝对不能提交

`.env` / `.env.*`（保留 `.env.example`）、`*.key`、`*.pem`、`secrets/`、`.venv/`、`__pycache__/`、`*.py[cod]`、`*.log`、`*.db` / `*.sqlite3`、`chroma_db/`、`output/`、`.idea/`、`.vscode/`。

> 依据：`.gitignore` L2-47（现有规则）；`03RAG检索/.gitignore` L4-11（章级额外排除 `.env`、`faiss_rag_index/`、`faiss_rag_index_mock/`、`__pycache__/`）

### 9.2 已知临时垃圾（2026-11-29 实测，**均未入库**）

| 位置 | 内容 | 是否被 ignore |
|---|---|---|
| `pip-build-tracker-*/`（5）、`pip-ephem-wheel-cache-*/`（4）、`pip-install-*/`（4） | pip 安装过程残留，**实测全是空目录** | ✅ 已 ignore（`.gitignore` L29-31） |
| `pip-unpack-*/`（5 个，其中 3 个含 1 个文件）、`pip-download-*`（1 个空目录） | pip 解包 / 下载残留；3 个非空的在 `git status` 里以 `??` 出现 | ❌ **未 ignore** |
| `tmp7y3h2wx5`（398 KB）、`tmppwkhlvb8`（4.6 KB）、`tmpy7isai9_`（107 KB） | PyPI 元数据转储 | ✅ 已 ignore（`/tmp*`） |
| `.tmp_probe.py`（1.5 KB） | 调试探针（历史遗留） | ❌ **未 ignore**（`/tmp*` 不匹配 `.tmp*`） |
| `.pip_tmp/`（空目录）、`.pip_install.log` | pip 临时目录、安装日志 | 目录 ❌ 未 ignore；日志 ✅（`*.log`） |
| `1oxvnhpy`、`qwxhe15i`、`vhfl8vul`、`x17xz6je`、`yy5adwkm`（5 个 4 字节无扩展名文件） | 疑似 pip 临时标记 | ❌ 未 ignore |
| `05数据库与多工具协作/.env` | 本章真实密钥 | ✅ 章内 `.env` **实测 0 个**（2026-11-28 收口时已删），根 `.gitignore` 的 `.env` 规则仍兜底 |
| `06` / `07` / `08` / `09` / `11` 的 `.artifacts/`、各章 `__pycache__/` | 运行产物（checkpoint JSON、probe 脚本、SQLite 偏好库、图表、调试日志） | ✅ 已由**章级 `.gitignore`** 排除（`git check-ignore` 实测命中；09 章另排 `user_preferences.db` 与 `.env`） |

**规则**：这些**一律不提交**。要提交章目录时，必须 `git add` 指定具体文件，**不许 `git add .`**。
**【待确认】** 上表标 ❌ 的几项怎么处理：(a) 直接删除；(b) 补进 `.gitignore`（建议补 `/pip-unpack-*/`、`/pip-download-*/`、`/.tmp*`、`/.pip_tmp/`、5 个 4 字节随机名文件）。清垃圾属仓库维护，需 lead 点头后交验匠执行。

> **【待确认】** `.gitattributes` 第 2 行已有 `* text=auto`，但**没有配 `eol=lf`**；本机 `core.autocrlf=true`，所以新克隆后**无扩展名文件**（`.gitignore` 等）会检出成 CRLF。要不要补成 `* text=auto eol=lf`（或给 `.gitignore` 单独加 `eol=lf`），需 lead 定；属仓库级策略，本轮未擅自动。

### 9.3 本地私有排除（不进版本库、也不在 `.gitignore` 里）

`.git/info/exclude` 排除了三个目录：`/LangGraph-Dev-AI-Agent-Code/`（旧版参考代码，**含真实 key 的 `.env`**）、`/experiments/`、`/tools/`。

- 这是**本机私有设置**，clone 到别的机器不会带上 → 别人拿到的仓库里会多出这三个目录（若本地存在）。
- **`LangGraph-Dev-AI-Agent-Code/` 里的 `.env` 是真实密钥，永远不许拷进章目录、更不许提交。**
- 需要长期生效的排除项要写进 `.gitignore`，不要依赖 `.git/info/exclude`。

> 依据：`.git/info/exclude` L8-10；`05数据库与多工具协作/README.md` L194、L220、L226

### 9.4 生成物归位

索引、图表、checkpoint 等运行产物一律落在**章目录内的固定子目录**（`faiss_rag_index/`、`.artifacts/`），不落仓库根。04 多智能体脚本的 PNG 会落在**当前工作目录** —— 所以在根目录跑就会把图吐到根目录，跑完要么删、要么在章目录里跑。

- 有产物的章必须建**章级 `.gitignore`**，至少排掉 `.artifacts/`、`__pycache__/`（03 章另排 `faiss_rag_index/`、`faiss_rag_index_mock/`、`.env`）。
- `.artifacts/probe/*.py` 是验证探针，**不是交付物**，不许当示例脚本引用。
- 09 章的 SQLite 偏好库固定落 `.artifacts/user_preferences.db`（原稿那份同名库不进仓）；11 章的图表与导出也落 `.artifacts/`。
- 根目录不得留 `*.png`、`*.log`、`checkpoint*.json`。

> 依据：`README.md` L129；`03RAG检索/环境修复说明.md` L142-152；`06状态持久化与断点续跑/.gitignore`、`03RAG检索/.gitignore`

---

## 十、各章任务专属规则

> 本节按**任务**逐个给出专属条款。通用条款（三、四、五、六、七、九节）仍然适用；本节与通用条款冲突时以本节为准。

### 10.1 任务 01 基础聊天机器人

| 项 | 内容 |
|---|---|
| 脚本 | `basic-chatbot.py`（64 行） |
| 图 | `START → chatbot → END`，单向、无记忆、无工具 |
| 命令 | `.venv\Scripts\python.exe "01基础聊天机器人/basic-chatbot.py"` |
| 交互 | `while True` + `input()`，退出词 `quit` / `exit` / `q` |
| 密钥 | `deepseek_API_KEY`；`temperature=0` |
| 文档 | `README.md`（409 行） |

**专属纪律**：这是全项目的地基，02 章的对比叙述、根 README 的脚本差别都以它为准 —— 改本章等于改全项目的参照系，任何改动要同步根 README 与 02 章文档。本章**不引入**工具、记忆、检索。
**状态**：已入库、已实测。

### 10.2 任务 02 带记忆的机器人

| 项 | 内容 |
|---|---|
| 脚本 | `Memory-Tool-Chatbots.py`（76 行） |
| 图 | `chat ⇄ tools` 循环图，`tools_condition` 路由 + `MemorySaver` |
| 命令 | `.venv\Scripts\python.exe "02带记忆的机器人/Memory-Tool-Chatbots.py"` |
| 交互 | 退出词 `exit` / `quit` / `退出` |
| 密钥 | `deepseek_API_KEY`；`temperature=0.7` |
| 文档 | `README.md`（537 行）+ `graph-structure.png`、`graph-compare.png` |

**专属纪律**：
- **不许把「搜索」写成已具备的能力**：脚本标题写「支持记忆和搜索」，但 Tavily 三行是注释状态（第 3、24、26 行），实际只有 `get_date` 一个工具。
- 记忆是进程内的：`MemorySaver` 重启即丢；`thread_id` 硬编码 `user_session_1`，等于「永远只有一个用户」。文档必须写清这两点，不许说成「持久记忆」。
- 要真启用搜索，需 `langchain-tavily` + `TAVILY_API_KEY`，且要同步 `.env.example`。

> **【待确认】** `.env.example` 里目前**没有** `TAVILY_API_KEY` 占位；若要开放「启用搜索」这条路，得补模板（文匠）+ 装依赖说明（码匠）。
**状态**：已入库、已实测。

### 10.3 任务 03 RAG 检索

| 项 | 内容 |
|---|---|
| 脚本 | `RAG.py`（921 行） |
| 命令 | `--doctor` 自检 / 直接跑（首次建库 + 内置测试）/ `"问题"` 直接提问 / `--rebuild` 重建 / `--mock` 离线 / `--top-k N` |
| 密钥 | `LLM_BASE_URL` / `LLM_MODEL` / `deepseek_API_KEY`（或 `LLM_API_KEY`）、`ARK_BASE_URL` / `ARK_API_KEY`、`EMBEDDING_MODEL` / `EMBEDDING_FALLBACKS` / `EMBEDDING_BATCH_SIZE` |
| 文档 | `RAG.py代码详解.md`（696 行）、`环境修复说明.md`（246 行）、`rag_graph.png` |

**专属纪律**：
- 知识库文件固定为**与脚本同级**的 `test.pdf`；换文档就同名覆盖 + `--rebuild`。
- 真实 / 模拟**两套索引目录不可混用**（维度 2048 vs 256）：`faiss_rag_index/`、`faiss_rag_index_mock/`，由章级 `.gitignore` 排除。
- 中文路径下 faiss 原生 `save_local` 会失败，现用 pickle 字节序列化 —— **不许「优化」回去**。
- 「是否需要检索」判断节点**故意不限 `max_tokens`**（限小了会返回空串导致判错），不要顺手加限制。
- 没有 Key 时自动降级 `--mock`，但文档里仍要先写真实路径与自检命令。
**状态**：已入库、已实测（`--doctor` 全绿）。

### 10.4 任务 04 智能体工作流

| 项 | 内容 |
|---|---|
| 脚本 | `linear-workflow.py`（146）、`non-linear-workflow.py`（536）、`multi-agent-data-analysis-workflow.py`（605） |
| 形态 | 纯线性 / 条件路由 + 重试循环 / 多智能体角色流水线 |
| 命令 | 见 3.5；三份脚本**都不是交互循环**，跑完即退 |
| 密钥 | `deepseek_API_KEY`；`temperature=0` |
| 文档 | `README.md`（493 行）、`智能体工作流代码详解.md`（869 行） |

**专属纪律**：
- ⚠️ `linear-workflow.py` **没有 `if __name__ == "__main__":` 保护**，`import` 即真跑并烧一次模型调用 —— 只许直接执行或 `py_compile`（见 3.7）。
- `linear-workflow.py`、`non-linear-workflow.py` 在导入阶段就构造 `ChatOpenAI`，**没 Key 直接抛错**；只有多智能体脚本会降级离线。
- 多智能体脚本的 PNG **落在当前工作目录**：在根目录跑就会污染根目录，跑完清理或在章目录里跑。
- 本章是**改写版**（不是只加注释），允许修 bug，但必须在章 README 写修复清单与差异说明。
**状态**：已入库、已实测。

### 10.5 任务 05 数据库与多工具协作

| 项 | 内容 |
|---|---|
| 脚本 | `weather_query_deepseek.py`（352）、`LangGraph_Multi-tool_Collaborative_AI_Assistant.py`（720）、`LangGraph_database_connection_and_operation.py`（511）—— 均为**加注释后**实测行数（源行数 189 / 415 / 592） |
| 外部依赖 | 大模型网关 + OpenWeather（地理编码 / 实时天气）+ 高德 Web 服务 + 本地 MySQL `test_db.users` |
| 密钥 | `LLM_API_KEY`（回退 `deepseek_API_KEY`）、`WEATHER_API_KEY`、`AMAP_API_KEY`、`DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` / `DB_NAME` |
| 文档 | `README.md`（435 行，含总览图 + 3 张分图；文件清单同时给「源行数」与「现版行数」两列） |

**专属纪律**：
- **只改模型接入层**（统一网关、key 变量、客户端类型），**业务逻辑零改动**：图结构、`@tool`、两段式 SQL、`DB_*` 缺省值都不动。
- 已知的保真问题**只记录不修**：`DB_PASSWORD` 有一个**教学用硬编码缺省口令**（值不在本文记录）、`print(connection_url)` 会把含口令的连接串打到终端、其余调试 print、`http://` 地理编码——进章 README「已知的保真问题」表。**唯一例外**：`print("result_state=" + result_state)` 的类型错误已由 lead 批准改为 f-string（原稿自带缺陷，2026-11-28 修复）。
- 多工具脚本**全文不调模型**是设计（纯规则驱动对照组），文档不许写成「漏改网关」「应该调模型」。
- `05数据库与多工具协作/.env` **不许提交**；本章目录里 `.env` / `.env.*` 实测为 **0 个**（2026-11-28 收口时已删），提交前仍要复核。
- 依赖 MySQL / 第三方 key，**不许把没跑过的输出写成实测**；缺条件就照实写「静态校验，未真跑」。
- 提交本章要 `git add` 指定具体文件，**不许 `git add .`**（根 `.gitignore` 里 `.env` 规则仍在兜底）。
- README 文件清单同时给「源行数」和「现版行数」两列，别让读者拿旧数字去对照。
- 图示按 0.2：总览图 + 每个脚本一张分图，节点名与源码一致。
**状态**：已入库（`4ab7201`，`feat:` 提交）。脚本侧：天气 352 行已真跑（含降级路径）；NL2SQL 511 行已换 `ChatOpenAI`、桩库 + 真网关跑通两段式 SQL；多工具 720 行仅静态校验（缺 `AMAP_API_KEY`）。文档侧：README 435 行、四张图已定稿。

### 10.6 任务 06 状态持久化与断点续跑

| 项 | 内容 |
|---|---|
| 脚本 | `customer-service-state-machine.py`（249）、`data-analysis-with-recovery.py`（349）、`custom-checkpointer-local-oss.py`（721） |
| 运行参数 | `--mock`（离线，三个脚本都有）、`--fail-once`（第一次必抛，演示断点续跑）、`--fail-rate 0.5`（按概率抛）、`--oss`（额外跑阿里云 OSS 检查点器） |
| 产物 | `.artifacts/`（checkpoint JSON、probe 脚本），已由章级 `.gitignore` 排除 |
| 依赖 | 版本口径 `langgraph` 1.2.22 / `langgraph-checkpoint` 4.3.2（见 5.7）；`oss2` 已写进 `requirements.txt` 但**本机 `.venv` 未安装** |
| 文档 | `README.md`（1211 行，14 节，含「已知限制与未验证项」） |

**专属纪律**：
- 断点续跑的前提是**同一个 `thread_id`** + 换掉失败节点的实现后 `invoke(None, config)`；文档要写清「代码修复 + 状态恢复」这个组合，不许简化成「重跑一遍」。
- `--fail-once` / `--fail-rate` / `--oss` 是**演示开关**，默认路径必须走成功分支（`--fail-rate` 默认 0.0）。
- `metadata.step` 在 `CheckpointTuple.metadata`，**不在 checkpoint 内部**；落盘时 `checkpoint` 与 `metadata` 同级。
- **真实阿里云 OSS 上传从未验证**：本机无 `oss2`，只验证了「缺依赖优雅跳过」和用本地文件后端跑通的协议层逻辑。装上 `oss2` + 配齐四项 `OSS_*` 之前，任何「OSS 可用」的表述都不许写。
- 自定义检查点器的落盘必须**原子写**（先写临时文件再 replace），不许「优化」成直接覆盖。
**状态**：已入库（`a8deb88`，`feat:` 提交）、三份脚本 + README 已验收；真实 OSS 与真实 MySQL 类外部依赖未验证。

> **【待确认】** `oss2>=2.18` 已在 `requirements.txt` L51，但 `.venv` 未安装、真实桶零实测；`.env.example` 里也**没有** `OSS_*` 四项占位。要不要装依赖 + 补模板 + 做一次真实上传验证（需 lead 提供 OSS 配置），还是维持「已知限制」里的声明不变。装依赖归码匠，补 `.env.example` 归文匠。

### 10.7 任务 07 多智能体协作与主管模式

| 项 | 内容 |
|---|---|
| 脚本 | `supervisor-multi-domain-agent.py`（305）、`finance-agent-with-tool-dispatch.py`（266）、`ecommerce-multi-agent-collaboration.py`（280）、`tool-call-and-output-parsing.py`（441） |
| 形态 | 3 节点直线（主管分诊 → 分发 → 汇总）/ 1 节点（工具调度）/ 4 节点直线（三 agent 串行 + 主管合并）/ 3 节点直线（工具协议演示） |
| 命令 | 见 3.5；无参数走网关，`--mock` 离线；**四个都不是交互循环**，跑完即退 |
| 密钥 | `LLM_API_KEY` 优先，回退 `deepseek_API_KEY`；另需 `LLM_BASE_URL` / `LLM_MODEL` |
| 文档 | `README.md`（1147 行，4 张 Mermaid 图） |
| 产物 | `.artifacts/`，已由章级 `.gitignore` 排除 |

**专属纪律**：
- `messages` 通道挂了 `operator.add` 之后，节点**只能返回新增消息**，**不许把旧列表拼回来**（拼回去就会消息翻倍）。验收时核一次「打印的 `messages` 条数 == 本轮经过的节点数」。
- 状态 `TypedDict` **不写默认值**：可能不存在的字段用 `NotRequired[...]` 声明「可以没有」。写默认值会让每次状态合并都带上旧值，主管判断会看错上一层的结果。
- 自定义 `BaseTool` 子类**必须声明 `args_schema`**（pydantic v2 模型），调用走 `invoke({"字段": 值})`；不声明 `args_schema` 就只能靠位置或裸字符串传参，参数名一错就静默失败。
- 主管模式是固定三节点 `classifier → dispatcher → summarizer`：`unknown` 分诊走兜底话术但**仍会进 `summarizer`**（在线模式再调一次模型改写）。文档必须写清，别让读者以为「兜底就跳过了」。
- 章节是**改写档**（见 5.5），修了什么必须在 README「与原稿的差异」里逐条写。
**状态**：已入库（`f6a09f3`，`feat:` 提交）、四份脚本 + README 已验收；`--mock` 输出与真调网关均实测。

### 10.8 任务 08 界面部署与链路追踪

| 项 | 内容 |
|---|---|
| 脚本 | `customer-support-bot.py`（453） |
| 三种形态 | 默认启 Gradio（`127.0.0.1:7860`，`--port` 换端口）/ `--selftest` 无界面自测 / `--mock` 离线；`--mock --selftest` 是 CI 与验收入口 |
| 密钥 | `LLM_API_KEY` 优先，回退 `deepseek_API_KEY`；`LANGSMITH_API_KEY` 可选（无则跳过追踪） |
| 文档 | `README.md`（870 行，13 节）+ `langsmith-trace.png`（234,558 B / 1920×1080） |
| 界面依赖 | `gradio 5.50.0`（`requirements.txt` 声明 `>=5.0,<6.0`，不钉死）；安装副作用：`pydantic` →2.12.3、`pandas` →2.3.3、`pillow` →11.3.0，`pip check` 干净 |

**专属纪律**：
- **未验证项必须显式标注**，一条不许包装成「已验证」：① ~~界面路径未验证~~ **已于 2026-11-29 解除**——`gradio 5.50.0` 真启，`7860` 与 `--port 7861` 均 HTTP 200、`gr.ChatInterface` 渲染与浏览器对话已验，杀进程后端口释放；② 无真实 `LANGSMITH_API_KEY`，**从未产生真实 trace**，只有「无 key 跳过」与「假 key 时配置分支正确」两条证据；③ PNG 只做了格式/尺寸校验，**未目视核对内容**。
- 降级路径**不许删**：界面装好之后，缺 `gradio` 时的「打印安装提示 + exit 0」仍要保留并测过；提示文案必须与 `requirements.txt` 的范围一致（现为 `pip install "gradio>=5.0,<6.0"`，脚本 L393），改版本范围时**脚本提示、`requirements.txt`、各处文档引用三处同时改**。
- `gradio` **必须延迟导入**（写在 `launch_ui()` 里），模块顶层 import 会让 `--selftest` / `--mock` 也依赖界面包；缺依赖要打印安装命令后 exit 0。
- LangSmith 开关只在**真拿到 key** 时才置 `LANGSMITH_TRACING=true`；项目名单点常量 `DEFAULT_PROJECT`，不许三处各写一份；无 key 时 `trace_context()` 返回 `nullcontext`，有 key 时必须返回真上下文管理器（验收脚本要断言不是 `nullcontext`）。
- 贴图不得冒充本章运行截图：这张 PNG 是**外部追踪页截图**，文档里写明「不是本章运行截图」。
- 界面路径与截图内容的验收**只能由人来做**（当前模型不支持图像输入，见 7.5 第 10 条）。
**状态**：已入库（`feat:` 提交；gradio 相关修正随后续提交入库）。`--mock --selftest` 11 行与 README 逐字一致，真调网关 5 条意图顺序全对，无 key 降级与 LangSmith 假 key 分支实测通过；**界面已真启验证（200）**；**真实 trace / 截图内容仍未验证**（见十二）。

### 10.9 任务 09 旅游规划智能体与长期记忆

| 项 | 内容 |
|---|---|
| 脚本 | `llm.py`（73）、`memory.py`（116）、`tools.py`（174）、`graph.py`（204）、`main.py`（170） |
| 形态 | 模块化五文件：模型客户端 / 长期偏好记忆 / 高德工具 / 图 / CLI 入口 |
| 命令 | 见 3.5；默认启动 Gradio（7860），`--selftest` 跑三条终端用例，`--mock` 全离线 |
| 外部依赖 | 高德 Web 服务（可选，无 key 降级样本数据）；SQLite 用标准库，无需安装 |
| 文档 | `README.md`（849 行，2 张 Mermaid 图，无图片） |

**专属纪律**：
- 模块拆分只按职责：`llm`（模型客户端）/ `memory`（长期偏好）/ `tools`（高德工具）/ `graph`（图结构）/ `main`（CLI 与组装）。**不许把模型调用、工具、图混回一个文件**；`main.py` 不做业务逻辑。
- SQLite 偏好库必须落章内 **`.artifacts/user_preferences.db`**（代码默认值即此，`memory.py` L12-13）；原稿那份 `user_preferences.db` **不入库**，章级 `.gitignore` 已排 `user_preferences.db` 与 `.env`。
- 高德无 key 或请求失败**必须自动降级为样本数据**并附「已使用模拟数据」提示，不许抛错中断流程；真实高德 API 尚未打通，属已知限制。
- 恢复码（recovery code）是「**持码即可访问**」，不是密码；文档要写明安全边界——知道码就能读到偏好，示例里不许放真实个人信息。
**状态**：已入库、已实测（`--mock` 与 `--selftest`）；真实高德 API 未打通。

### 10.10 任务 10 电商退款流程与人工审核

| 项 | 内容 |
|---|---|
| 脚本 | `refund-agent.py`（382） |
| 形态 | 规则路由 + 模拟工具 + 人工审核节点；`--audit` 三态模拟审核结果 |
| 命令 | 见 3.5；默认启动 Gradio（7860），`--selftest` 跑三条用例，`--mock` 全离线 |
| 文档 | `README.md`（749 行，2 张 Mermaid 图，无图片） |

**专属纪律（硬规矩）**：
- **业务分支只能由本地规则决定，模型给的文字不参与路由**。模型只负责把方案写成话术；任何「让模型解析出分支再走」的写法都算回归，必须退回重写。
- 金额阈值必须抽常量并**测边界**：`AUTO_APPROVE_LIMIT = Decimal("500")`，`499.99` 走小额自动分支、`500` 不走——两个样本都要在 `--selftest` 里出现。
- 人工审核用 `--audit approve|reject|pending` 参数模拟，**文档必须写明这是模拟、不是真实工单系统**；真实系统要接工单与授权回调。
- 未知订单、超实付、多订单号歧义等情况一律走**停止 / 拒绝路径**，不许自动通过。
**状态**：已入库、已实测；订单与仓储为模拟数据。

### 10.11 任务 11 股票分析与趋势预测

| 项 | 内容 |
|---|---|
| 脚本 | `stock-agent.py`（716）、`env-check.py`（68） |
| 命令 | 见 3.5；`--selftest` 真行情、`--mock` 内置样本、`--port 7864` 界面、`env-check.py` 依赖体检 |
| 外部依赖 | `akshare`（实时行情）、`plotly`、`scikit-learn`、Gradio（可选） |
| 素材 | `architecture.png`（1,389×1,190）、`screenshot.png`（1,920×3,743）——**均为原作者素材，不是本章运行截图** |
| 文档 | `README.md`（832 行，2 张 Mermaid 图） |

**专属纪律**：
- 依赖真实行情的章**必须提供固定样本的 `--mock`**，且 mock 输出逐字可复现；README 里真行情的数字要标**采集日期**（换一天 MA / RSI / 置信度都会变）。
- 上游接口改名要**双名兼容**：`stock_zh_a_hist_em` 优先、`stock_zh_a_hist` 兜底（本机 akshare 1.20.70 实测只有前者），这类上游变动要记进「已知限制」。
- 线性回归预测必须显式声明「**教学演示，不构成投资建议**」，并写清方法：收盘价 vs 交易日序号、样本量区间、外推天数、置信度算法。
- 外部素材必须标注「原作者素材，不是本章运行截图」，不得暗示是本机运行结果。
- 改依赖后先跑 `env-check.py` 体检，再做其它验证。
**状态**：已入库、已实测（mock 逐字 + 真行情自己跑并记日期）；预测属教学演示。

---

## 十一、变更记录

| 日期 | 改了什么 | 为什么 |
|---|---|---|
| 2026-11-28 | 首次归档，建立 v1：一、项目概览与目录；二、命名与文件放置；三、环境与运行；四、模型与密钥纪律；五、代码改动纪律；六、文档纪律；七、提交与发布；八、团队分工与协作；九、仓库卫生与临时文件；十、变更记录 | 规则散落在根 README、5 份章文档、`.gitignore`、提交历史与群公告里，没有唯一权威来源；本次按源码与实际文件核对后收拢成一份 |
| 2026-11-28 | 4.3 条改写为硬口径：大模型网关全项目统一 `LLM_BASE_URL=https://tokenrhythm.studio/v1`、`LLM_MODEL=deepseek-v4.1-flash-1017`；方舟只用于豆包向量；新增 1 处待确认（`.env.example` L20-23 方舟直连注释块） | lead 2026-11-28 明确「大模型网关统一使用这一套」，把原先的「默认网关」提为唯一口径，避免各章各配端点 |
| 2026-11-28 | 全文清除对外部素材编号的引用（原 1.3「素材章号对照」整节移除、2.2 / 4.1 / 5.3 / 9.3 措辞改写）；1.3 改为「任务单元与编号」并加任务清单表；新增第十节「各章任务专属规则」（10.1~10.6 每任务一小节）；变更记录顺延为十一 | lead 2026-11-28 要求：文档只讲本项目自身规则，不引外部素材；且规则要按每个项目任务单独成节 |
| 2026-11-28 | 升 v1.3：新增 4.4「客户端类型一律 `ChatOpenAI`，禁 `dashscope` / `langchain_qwen`」、5.5「原稿对照两档位（保真档 / 改写档）」、5.6「原稿缺陷不照抄」、5.7「依赖版本以 `.venv` 为准（langgraph 1.2.22 / checkpoint 4.3.2）」、6.6「长章 README 结构模板」、7.5「三级验收清单」；7.3 补 `gh api` 核对远端 SHA 兜底与 token 不落盘复查；1.2 / 1.3 / 2.3 / 3.5 / 3.6 / 9.2 / 9.4 / 10.5 / 10.6 同步 06 章入库事实；7.6 版本基线改为按命令现场核对（不再写死提交号）；新增 6 项待确认（05 NL2SQL 与 README 冲突、05 源行数口径、05 未入库收口、`oss2` 未装、外部编号引用范围、`.gitattributes` 无 `eol=lf`） | 06 章验收通过并推送（`a8deb88`），把该轮实证的章节产出规范、模型接入口径、原稿改造档位、验收清单固化；同时把核对中发现的 05 章文档/源码不一致与换行符策略缺口列为待确认，不擅自改 |
| 2026-11-28 | 升 v1.4：新增「**零、总纲：面向新手的学习型项目**」——0.1 读者画像与三条底线（能跑 / 能懂 / 能改）、0.2 图示纪律（每脚本一张 Mermaid 流程图、总览图、图与代码同源、不新增 PNG、图示现状盘点）、0.3 新手可读性验收；2.4 增加「新图一律 Mermaid」；6.1 / 6.6 把「能用 mermaid 就用」升为硬要求；7.5 验收清单新增第 4 条新手可读性（后续顺延为 8 条）；8.2 新增第 6 条以 0.3 评审文档；10.5 同步 05 章实测（脚本 352 / 720 / 511、NL2SQL 已换 `ChatOpenAI`、L447 已修、多工具不调模型是设计）；新增 1 处待确认（03 章无 README，与 6.1 冲突） | lead 2026-11-28 要求：本项目面向新手用户学习，并要新增图示让读者更清楚代码流程；据此把「可读性 + 流程图」从建议升为项目第一原则与验收项 |
| 2026-11-29 | 升 v1.5：入库前**可公开性复核**（删作者个人邮箱、删教学缺省口令的值、把凭据类表述统一成「含口令 / 教学用缺省口令（值不记录）」）；补 **10.7 任务 07**（`operator.add` 只能返回新增消息、`TypedDict` 不写默认值用 `NotRequired`、`BaseTool` 必须声明 `args_schema` 并 `invoke({"字段": 值})`）与 **10.8 任务 08**（界面 / 真实 trace / 截图三项未验证必须显式标注、`gradio` 延迟导入、LangSmith 开关与 `DEFAULT_PROJECT` 单点）；3.5 补 05 / 07 / 08 运行命令与 08 界面降级说明；3.6 补 07 / 08 无 Key 行为；4.2 补 `LANGSMITH_*`；4.3 / 4.4 / 5.5 扩到 01~08；7.5 验收清单补「`--mock` 逐字 / 真调按结构判」「未验证项显式标注」「带图只能格式校验」三条；0.2 图示盘点重测；9.2 更新章级 ignore 与 `.env` 实测；10.5 改为已入库；新增**第十二节「待确认项清单（已解决 / 仍待用户定）」** | 08 章入库后，规则文件在入库前需完成公开性与口径复核：本文件一提交即公开，故清掉一切可能的凭据与个人信息；同时把 07/08 实证的纪律与「未验证项不许包装成已验证」的验收判据固化，并把散落的待确认项收成一张总表 |
| 2026-11-29 | 升 v1.6：gradio 口径落定——3.5 与 3.6 改为「本机已装 `gradio 5.50.0`，`7860` 与 `--port 7861` 均实测 HTTP 200，缺依赖时仍降级打印 `pip install "gradio>=5.0,<6.0"` 并 exit 0」；1.2 / 1.3 / 10.8 同步「已装、界面已验」；10.8 新增「降级路径不许删、版本范围三处同改」纪律与安装副作用（pydantic / pandas / pillow 降级、`pip check` 干净）；12.1 增 4 条已解决（界面真启、gradio 版本口径统一、03 脱敏、根 README 收尾） | `gradio 5.50.0` 装上并真启成功（两端口 200），08 章「界面未验证」这条限制已实质解除；原 `>=4.0` 提示与 `requirements.txt` 的 `>=5.0,<6.0` 不一致，照旧提示会装到未验证的 6.x，故把提示、范围、文档三处口径一次对齐 |
| 2026-11-29 | 升 v1.7：①**取消写死基线**——页首与 7.6 改为「按 `git rev-parse --short HEAD` / `git rev-list --count HEAD` 现场核对，文档不记录提交号与计数」，并清掉散落各处的硬编码数字；②补 **10.9 / 10.10 / 10.11** 三章专属规则（模块化五文件与 `.artifacts/` 偏好库、恢复码安全边界；规则路由优先于模型、`499.99`/`500` 边界、`--audit` 是模拟、未知与歧义走停止路径；真实行情章必须有固定样本 `--mock`、akshare 双名兼容、预测声明「教学演示不构成投资建议」、外部素材标注）；③3.5 补 09 / 10 / 11 运行命令与端口错开、3.6 补三章无 Key / 缺依赖行为、4.2 扩到 05~11 与 09 章高德；④7.5 新增第 11 条「依赖真实网络数据的章节要标采集日期 + mock 逐字可复现 + 验收人自跑」；⑤1.2 / 1.3 / 0.2 / 2.1 / 2.2 / 9.2 同步 09~11 与图示盘点；⑥12.1 / 12.2 重排 | 09 / 10 / 11 三章全部入库，规则需要覆盖到最后一章；同时「HEAD 写死」导致本文件每提交一次就自相矛盾，改为命令化核对；并把 11 章暴露的两个坑（akshare 改名、行情数字随日期变）固化成通用验收项 |

---

## 十二、待确认项清单（已解决 / 仍待用户定）

> 本节是全文待确认项的**总表**；正文里的【待确认】保留上下文，以本节为准。已解决的移到 12.1 留痕，不删除。

### 12.1 已解决（留痕）

| 项 | 原问题 | 结论与依据 |
|---|---|---|
| 05 章未入库 | 长期是 `??`，正式范围是否含它 | 已随 `4ab7201` 入库，脚本 + README（435 行）定稿 |
| 05 NL2SQL 客户端冲突 | 代码仍是 `langchain_qwen` / `dashscope`，README 已写「换成 `ChatOpenAI`」 | 已改造：`from langchain_openai import ChatOpenAI`（L29），`ChatQwen` 类与打印 key 分支已删 |
| 05「源行数」口径 | README 只写源行数，与注释后行数混用 | 已改为「源行数 / 现版行数」双列（1196 / 1583） |
| 06 章范围与 README | 是否纳入正式范围、要不要补章 README | 已入库 `a8deb88`，README 1211 行 |
| `.gitattributes` 事实 | 曾误记为「只有 `*.py` / `*.md` 配了 `eol=lf`」 | 实为第 2 行已有 `* text=auto`，缺的是 `eol=lf`（剩余项见 12.2 第 1 条） |
| 版本基线 | 简报里的旧 commit 号与实测不符；本文件写死 HEAD 后自己一提交就失真 | 改为命令化核对（见 7.6），文档不再记录提交号与计数 |
| 06 章 `.artifacts/` 未忽略 | 产物可能被 `git add` 带上 | 06 / 07 / 08 均已建章级 `.gitignore`，`git check-ignore` 实测命中 |
| 05 章目录内的 `.env` | 章目录里放过真实密钥 | 2026-11-28 收口时已删，实测 0 个 |
| 08 界面路径未验证 | `gradio` 两次下载中断，界面从未真启 | 2026-11-29 装上 `gradio 5.50.0` 并真启：`7860` 与 `--port 7861` 均 HTTP **200**，端口释放、进程清理；根 README 与 08 README 已同步 |
| gradio 版本口径不一 | `requirements.txt` 写 `>=4.0`、脚本提示写 `>=4.0`，与实测的 5.x 不符 | 已统一为 `gradio>=5.0,<6.0`（不钉死 5.50.0），脚本 L393 提示与 4 处文档引用同步 |
| 03 章 key 脱敏片段 | `环境修复说明.md` 是「前缀 + 省略号 + 后缀」可推测片段 | 已改为纯星号脱敏（`6c13068`） |
| 根 README 补 06–08 | 进度表 / 目录树 / 运行命令 / 学习路线图停在 05 之前 | 已补齐 06/07/08（8 行进度表 + 项目总览 mermaid + 三章运行小节 + gradio 口径）；09~11 的补录仍是待办，见 12.2 |
| 09 / 10 / 11 三章入库 | 最后一章尚未入库，规则文件还停在 08 | 三章均已 `feat:` 提交入库；本次补 10.9 / 10.10 / 10.11 与运行命令、无 Key 行为、变量清单 |

### 12.2 仍待用户定（只列事实，不替用户决定）

| # | 项 | 现状事实 | 该谁动 |
|---|---|---|---|
| 1 | 无扩展名文件的换行符 | `.gitattributes` 有 `* text=auto` 但无 `eol=lf`；本机 `core.autocrlf=true`，新克隆后 `.gitignore` 等会被检成 CRLF | 验匠（仓库级策略） |
| 2 | `oss2` 未装 | `requirements.txt` L51 有声明，`.venv` 无；真实 OSS 上传零实测；`.env.example` 无 `OSS_*` 占位 | 码匠 + 文匠 |
| 3 | 无真实 LangSmith trace | 只有「无 key 跳过」「假 key 配置分支正确」两条证据，没产生过 trace | 用户提供 key，或维持现状 |
| 4 | 外部素材的来源与内容 | 08 的 `langsmith-trace.png`（234,558 B）与 11 的 `architecture.png` / `screenshot.png` 都是**原作者素材**；模型不支持看图，内容未目视核对 | 人做内容核对；来源授权待确认 |
| 5 | 03 章无章 README | 只有 `RAG.py代码详解.md` 与 `环境修复说明.md`，与 6.1「章 README 不得缺失」冲突 | 文匠（若补） |
| 6 | 根 README 补 09~11 | 进度表只到 09 附近，目录树、运行命令、学习路线图还没接 09 / 10 / 11 | 文匠（进行中） |
| 7 | 根目录历史垃圾 | `.tmp_probe.py`、5 个 4 字节随机名文件、3 个 `pip-unpack-*` 仍在 `git status` 里（`.tmp_verify/` 已不存在） | 验匠（需用户点头） |
| 8 | `LLM_API_KEY` 是否推广 | 01 / 02 / 04 只读 `deepseek_API_KEY`；03 与 05~11 优先 `LLM_API_KEY` | 码匠（属行为改动） |
| 9 | `.env.example` 方舟直连块 | L20-23 仍写「改用火山方舟直连大模型」，与 4.3 的唯一网关口径不一致 | 文匠 |
| 10 | `TAVILY_API_KEY` 占位 | `.env.example` 无该变量；02 章的搜索功能是注释状态 | 文匠（模板）+ 码匠（依赖） |
| 11 | 章 README 的外部编号引用 | 05 / 07 / 08 / 09 / 10 / 11 的 README 有「第 N 章」式指代；本规则文件已 0 处 | 用户/lead 定范围，文匠改 |
| 12 | 05 章教学缺省口令 | 05 README 公开写有教学用缺省口令与含口令连接串的形态（值不在本文件） | 文匠（若脱敏） |
| 13 | 09 章真实高德未打通 | 工具层已按「无 key / 失败降级样本数据」实现并验证；真实高德 API 一次没调过 | 用户提供 key，或维持现状 |
| 14 | 分支 + PR 流程 | 历史提交全在 `main`，没有 PR 流程约定 | 用户/lead 定 |

---

<!--
维护备忘（不属于规则正文）：
- 核对命令：git log --oneline -10 / git status --short / git ls-tree --name-only HEAD / git check-ignore -v <path>
- 本文件不记录任何密钥值，只记录变量名与路径。
- 每次改本文件：改对应章节 + 在第十一节追加一行 + 更新页首「最后核对日期」；**不要写死提交号与提交计数**（见 7.6）。
- 核对基线一律现场跑：git rev-parse --short HEAD / git rev-list --count HEAD / git ls-tree --name-only HEAD / git status --short。
-->
