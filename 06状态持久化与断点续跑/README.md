# 06 状态持久化与断点续跑 —— 三个案例的代码详解

> 本目录三份脚本：**`customer-service-state-machine.py`（249 行）**、**`data-analysis-with-recovery.py`（349 行）**、**`custom-checkpointer-local-oss.py`（721 行）**。
>
> 一句话概括：**前面的章节只要「图能跑完」，这一章要回答「跑到一半崩了怎么办、进程退出后状态还在不在」。三份脚本从「没有检查点的状态机」走到「用框架的 `MemorySaver` 断点续跑」，最后掀开盖子，按 langgraph 1.2.22 的真实接口自己写一个 `BaseCheckpointSaver` 子类，把检查点落到本地 JSON 文件和阿里云 OSS。**

---

## 目录

- [1. 章节定位：05 管「接外部世界」，06 管「状态活下来」](#1-章节定位05-管接外部世界06-管状态活下来)
- [2. 三个案例对照表](#2-三个案例对照表)
- [3. 运行前准备](#3-运行前准备)
- [4. 案例一：客服对话状态机](#4-案例一客服对话状态机)
- [5. 案例二：数据分析的异常恢复与断点续跑](#5-案例二数据分析的异常恢复与断点续跑)
- [6. 案例三：自定义检查点器（本地文件 + 阿里云 OSS）](#6-案例三自定义检查点器本地文件--阿里云-oss)
- [7. 运行产物：`.artifacts/` 里到底有什么](#7-运行产物artifacts-里到底有什么)
- [8. 与教材第 7 章的差异](#8-与教材第-7-章的差异)
- [9. 密钥与安全提醒](#9-密钥与安全提醒)
- [10. 检查点相关 API 速查](#10-检查点相关-api-速查)
- [11. 动手实验](#11-动手实验)
- [12. 已知限制与未验证项](#12-已知限制与未验证项)
- [13. 常见问题](#13-常见问题)
- [14. 自查清单](#14-自查清单)

---

## 1. 章节定位：05 管「接外部世界」，06 管「状态活下来」

### 1.1 先回到 02 章那一行代码

02 章给图加记忆，只做了一件事：

```python
memory = MemorySaver()
app = workflow.compile(checkpointer=memory)
```

`MemorySaver` 把「聊天历史」存了下来，所以第二轮对话模型还能记住你的名字。但 02 章只**用了**它，没有回答三个问题：

1. 「存档」这份东西长得什么样？
2. 它是在什么时候、被谁、以什么粒度写进去的？
3. 除了框架自带的 `MemorySaver`，能不能换成文件、数据库、对象存储？

06 章就是来掀这个盖子的。05 章解决的是「节点怎么和外部世界打交道（工具 / 数据库 / API）」，06 章解决的是「图自己的状态怎么活下来」。

### 1.2 状态持久化的四个层次

把「状态存在哪、活多久」摊开，刚好对应本章的三份脚本：

| 层次 | 谁在用 | 存在哪 | 进程退出后 | 本章对应 |
|---|---|---|---|---|
| L0 完全没有 | 01 章、案例一 | 一次 `invoke` 的内存里 | 状态消失 | 案例一 |
| L1 框架内置、进程内 | 02 章、案例二上半场 | `MemorySaver`（Python 字典） | 状态消失 | 案例二 |
| L2 应用层自己存 | 教材原版、案例二下半场 | 手写的 JSON 快照 | 还在，但要自己管 | 案例二 |
| L3 自定义 checkpointer | 案例三 | 本地文件 / OSS 对象 | 还在，还能跨机器 | 案例三 |

关键区别在**粒度**：L1 / L3 是**每个 super-step 自动写一次**，所以能停在任意一步接着跑；L2 是**每次运行结束时手写一次**，只够「整个任务重跑时跳过已完成的部分」，停不到「第 3 个节点失败、从第 3 个节点继续」这么细。

### 1.3 三份脚本的递进关系

```text
案例一  无检查点的状态机
        START → extract_intent → generate_answer → END
        └─ 先把「状态 / 节点 / 边」的骨架摆清楚，故意不加 checkpointer

案例二  内置检查点器 + 本地快照
        START → read_data → clean_data → generate_report → visualize_data → END
        ├─ MemorySaver：每个 super-step 存一次 → invoke(None, config) 断点续跑
        └─ 本地 JSON 快照：进程退出后还能把状态捞回来

案例三  自己实现检查点器
        START → generate_outline → generate_content → END
        ├─ JsonCheckpointSaver：实现 BaseCheckpointSaver 协议
        ├─ LocalFileCheckpointer：一个 thread 一个 JSON 文件
        └─ OSSCheckpointer：一个 thread 一个 OSS 对象（同一套协议，只换读写）
```

---

## 2. 三个案例对照表

| 文件 | 行数 | 图形态 | 外部依赖 | 入口 / 开关 | 这一节讲什么 |
|---|---|---|---|---|---|
| [`customer-service-state-machine.py`](customer-service-state-machine.py) | 249 | 两个节点，直线 | OpenAI 兼容网关（`ChatOpenAI`） | 无参数 / `--mock` | 状态机骨架、意图白名单兜底 |
| [`data-analysis-with-recovery.py`](data-analysis-with-recovery.py) | 349 | 四个节点，直线 | 网关 + `MemorySaver` + 本地 JSON | `--mock` / `--fail-once` / `--fail-rate` | 失败后怎么恢复、什么是断点续跑 |
| [`custom-checkpointer-local-oss.py`](custom-checkpointer-local-oss.py) | 721 | 两个节点，直线 | 网关（可缺省）+ 可选 `oss2` | `--mock` / `--oss` | 检查点协议、落盘格式、存储后端抽象 |

三份脚本的模型接入口径完全一致（详见 [3.2](#32-环境变量)）：`LLM_API_KEY` 优先、回退 `deepseek_API_KEY`，地址与模型名有内置默认值，`load_dotenv()` 从脚本目录逐级向上找仓库根 `.env`，**没有密钥就自动降级为离线 mock，不会崩在启动阶段**。

---

## 3. 运行前准备

### 3.1 依赖

```bash
# 仓库根目录
pip install -r requirements.txt
```

本章真正用到的包只有 4 个：`langgraph`、`langchain-openai`、`langchain-core`（随前两者安装）、`python-dotenv`。本仓库 `.venv` 里的实测版本：

| 包 | 版本 | 说明 |
|---|---|---|
| `langgraph` | 1.2.22 | 案例三的 `put` / `list` 签名以这个版本为准 |
| `langgraph-checkpoint` | 4.3.2 | 提供 `BaseCheckpointSaver`、`WRITES_IDX_MAP` 等 |
| `langchain-openai` | 1.8.0 | `ChatOpenAI`，走 OpenAI 兼容协议 |
| `langchain-core` | 1.8.1 | `PromptTemplate`、`StrOutputParser` |
| `python-dotenv` | 1.2.4 | 加载 `.env` |
| `oss2` | **未安装** | 只有案例三 `--oss` 需要；未安装时脚本会优雅跳过 |

`requirements.txt` 里有 `oss2>=2.18`，但当前 `.venv` 并没有装它——这不是问题，案例三把 `import oss2` 放进了 `try/except ImportError`（L64–L67），`--oss` 时只会打印一句跳过提示。要真跑 OSS，先 `pip install oss2`。

### 3.2 环境变量

在仓库根目录的 `.env` 里配置（模板见 [`../.env.example`](../.env.example)）：

| 变量 | 用途 | 默认值 | 谁读 |
|---|---|---|---|
| `LLM_API_KEY` | 网关统一密钥，**优先级最高** | 无 | 三份脚本 |
| `deepseek_API_KEY` | 回退密钥（与 01 / 02 章同名） | 无 | 三份脚本 |
| `LLM_BASE_URL` | OpenAI 兼容地址 | `https://tokenrhythm.studio/v1` | 三份脚本 |
| `LLM_MODEL` | 模型名 | `deepseek-v4.1-flash-1017` | 三份脚本 |
| `OSS_ACCESS_KEY` / `OSS_SECRET_KEY` / `OSS_BUCKET` / `OSS_ENDPOINT` | 阿里云 OSS 四项配置，**缺一不可** | 无 | 案例三 `--oss` |

```ini
# 最小可用配置
LLM_BASE_URL=https://tokenrhythm.studio/v1
LLM_MODEL=deepseek-v4.1-flash-1017
LLM_API_KEY=你的网关密钥
```

> ⚠️ 当前 `.env.example` 里还**没有** `OSS_*` 那四行，需要用 `--oss` 时请自己补进 `.env`（`.env` 已被 `.gitignore` 排除，不会进仓库）。

### 3.3 运行命令速查

先设编码（Windows 中文控制台必需，否则 emoji 会触发 `UnicodeEncodeError`）：

```powershell
$env:PYTHONIOENCODING="utf-8"
```

| 场景 | 命令 | 前置条件 |
|---|---|---|
| 案例一 · 离线两轮问答 | `python "06状态持久化与断点续跑/customer-service-state-machine.py" --mock` | 无（不需要密钥、不出网） |
| 案例一 · 真调网关 | `python "06状态持久化与断点续跑/customer-service-state-machine.py"` | `.env` 里有 `LLM_API_KEY` 或 `deepseek_API_KEY` |
| 案例二 · 默认成功路径 | `python "06状态持久化与断点续跑/data-analysis-with-recovery.py" --mock` | 无；生成 `.artifacts/analysis_checkpoints/` |
| 案例二 · 演示断点续跑 | `python "06状态持久化与断点续跑/data-analysis-with-recovery.py" --mock --fail-once` | 同上；第一次运行必抛异常 |
| 案例二 · 按概率故障 | `python "06状态持久化与断点续跑/data-analysis-with-recovery.py" --mock --fail-rate 0.5` | 概率故障，跑几次才可能命中 |
| 案例二 · 真调网关出报告 | `python "06状态持久化与断点续跑/data-analysis-with-recovery.py"` | 需要密钥 |
| 案例三 · 本地文件检查点器 | `python "06状态持久化与断点续跑/custom-checkpointer-local-oss.py" --mock` | 无；生成 `.artifacts/checkpoints/` |
| 案例三 · 加跑 OSS | `python "06状态持久化与断点续跑/custom-checkpointer-local-oss.py" --mock --oss` | `pip install oss2` + 四项 `OSS_*` |

- 在**仓库根目录**执行最省事，`load_dotenv()` 会自动向上找到根目录的 `.env`。
- 案例一的退出方式：输入 `退出` / `quit` / `q` / `exit`；管道喂输入时读到 EOF 也会正常退出。
- 案例二的 `--fail-rate` 必须是 `0~1`，超范围会被 `parser.error()` 拦下。
- 案例三的 `--oss` 只是**追加**一遍 OSS 演示，前三步（本地文件）照常执行。

### 3.4 关于「管道输入时问题不显示」

案例一的对话循环用 `input()` 读入。用管道（`@("问题1","问题2") | python ...`）喂输入时，终端不会回显你输入的内容，所以实测输出里 `🙋 您的问题：` 后面是空的——这不是 bug，交互式手敲就会显示。

---

## 4. 案例一：客服对话状态机

> 文件：[`customer-service-state-machine.py`](customer-service-state-machine.py)（249 行）

### 4.1 图结构

```mermaid
flowchart LR
    S([START]) --> A[extract_intent<br/>识别意图]
    A --> B[generate_answer<br/>生成回答]
    B --> E([END])
```

这是全章最小的骨架，**故意没有 checkpointer**：编译时只调 `graph_builder.compile()`，没有 `checkpointer=` 参数。所以每次 `invoke` 都是一张新白纸，跟 01 章一样。

### 4.2 状态结构 `CustomerServiceState`（L59–L65）

| 字段 | 类型 | 谁写 | 含义 |
|---|---|---|---|
| `user_input` | `str` | 调用方（`invoke` 时提供） | 用户这一轮的原始输入 |
| `intent` | `Optional[str]` | `extract_intent` | 识别出的意图，取值严格限定在白名单 |
| `answer` | `Optional[str]` | `generate_answer` | 客服回答 |
| `step` | `str` | 两个节点都会改 | 进度标记：`input_received` → `intent_extracted` → `answer_generated` |

LangGraph 的节点只返回**自己改动的字段**，框架负责合并进总状态——所以节点函数里写的是 `return {"intent": intent, "step": "intent_extracted"}`，而不是返回整个 state。

### 4.3 逐段精讲

#### 4.3.1 文件头与依赖（L1–L34）

文件头把三件事说清楚了：改造自哪份教材代码、图长什么样、怎么运行、需要哪些环境变量。依赖只有 6 个 import，其中：

- `ChatOpenAI`：走 OpenAI 兼容协议，所以 `base_url` 可以指向任意兼容网关；
- `PromptTemplate` + `StrOutputParser`：配 `|` 组成 LCEL 管道；
- `END` / `StateGraph`：建图。

#### 4.3.2 密钥解析 `resolve_llm_settings`（L46–L53）

```python
api_key = os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")
```

一行实现「新键优先、老键兜底」。返回的字典里 `api_key` 可能是 `None`——**这里不报错**，由 `main()` 决定是否降级成离线模式。

#### 4.3.3 运行时配置 `RuntimeConfig`（L71–L88）

把「真调大模型」和「离线 mock」两套实现收进一个对象，节点函数按 `RUNTIME.mock` 分流：

| 属性 | 离线（`--mock`） | 在线 |
|---|---|---|
| `self.llm` | `None` | `ChatOpenAI(...)` 实例 |
| `self.model` | 仅用于打印 | 同左 |

关键设计：**离线时根本不构造 `ChatOpenAI`**（L78 的 `if not mock`），因为构造客户端时如果 `api_key` 是 `None`，`openai` 库会直接抛异常——把判断提前，脚本就不会崩在启动阶段。

#### 4.3.4 提示词与意图白名单（L92–L117）

两个模板：`INTENT_PROMPT` 要求模型**只返回四个类别中的一个词**（L96–L99），`ANSWER_PROMPT` 按意图给出不同的回答要求。

白名单在 L117：

```python
VALID_INTENTS = ("产品咨询", "售后问题", "投诉建议", "其他")
```

配套的兜底在 `extract_intent` 里（L153–L156）：先 `strip()` 去掉首尾空白和 `：:。.，,` 这些标点，再判断是否在白名单内，**不在就一律归为「其他」**。这样即使模型返回「产品咨询。」或「我判断这是售后问题」，也不会把脏值传给下游节点——这也是提示词工程里最常见的「模型不听话」防呆手段。

#### 4.3.5 离线规则与固定话术（L123–L140）

`guess_intent_by_rules()` 按关键词猜意图，顺序**从具体到宽泛**：先判退换修（售后），再判投诉举报，最后判价格参数（产品咨询），都不命中才是「其他」。顺序很重要——「你们的退货政策是什么价格」同时含两类词时，按售后优先。

`MOCK_ANSWERS` 是四个意图各一条固定话术，保证离线演示的输出可读、可复现。

#### 4.3.6 两个节点（L146–L171）

| 节点 | 行号 | 做什么 | 返回 |
|---|---|---|---|
| `extract_intent` | L146–L157 | 离线走关键词规则；在线走 LCEL 管道 `INTENT_PROMPT` → `llm` → `StrOutputParser()`；清洗 + 白名单兜底 | `{"intent", "step"}` |
| `generate_answer` | L160–L171 | 离线取固定话术；在线走 `ANSWER_PROMPT` → `llm` → `StrOutputParser()`；空串兜底 | `{"answer", "step"}` |

`generate_answer` 里额外有一层「双保险」（L169–L170）：模型偶尔会返回空串，这时补一句兜底话术，而不是把空回答甩给用户。

#### 4.3.7 建图（L177–L185）

```python
graph_builder = StateGraph(CustomerServiceState)
graph_builder.add_node("extract_intent", extract_intent)
graph_builder.add_node("generate_answer", generate_answer)
graph_builder.set_entry_point("extract_intent")
graph_builder.add_edge("extract_intent", "generate_answer")
graph_builder.add_edge("generate_answer", END)
return graph_builder.compile()
```

五步曲：绑状态 → 加节点 → 设入口 → 连边 → 编译。注意最后一行**没有** `checkpointer=`，这就是本章的起点。

#### 4.3.8 交互循环（L191–L226）

- 图只编译一次（L193），循环里复用。
- `input()` 包了两层异常处理：`EOFError`（管道读完 / Ctrl+D）和 `KeyboardInterrupt`（Ctrl+C）都当作正常退出，不打印堆栈。
- 退出指令不区分大小写（`user_input.lower() in ("退出", "quit", "q", "exit")`）。
- 每轮都把 `{"user_input": ..., "step": "input_received"}` 当**全新初始状态**传进去（L220–L221），所以案例一没有记忆——这正是案例二要补的能力。

#### 4.3.9 入口（L232–L245）

`main()` 做三件事：解析 `--mock`、读密钥、决定模式。降级逻辑在 L240–L243：没显式 `--mock` 又没密钥时，打印提示并自动转离线。最后 `sys.exit(main())` 把退出码交给操作系统。

### 4.4 实测输出（真跑）

在仓库根目录执行（`$env:PYTHONIOENCODING="utf-8"` 已设置）：

```powershell
@("我上周买的手机想退货，怎么操作？","这款产品的价格和参数能介绍一下吗") |
    .venv\Scripts\python.exe "06状态持久化与断点续跑\customer-service-state-machine.py" --mock
```

```text
========================================================
🎉 智能客服助手已启动
   模式：离线 mock（规则识别 + 固定话术）
   输入「退出 / quit / q / exit」结束对话
========================================================

🙋 您的问题：
🤖 客服回复：
   识别意图：售后问题
   回答内容：非常抱歉给您带来不便。请您提供订单号，我们会优先为您安排退货或换新，运费由我们承担。

🙋 您的问题：
🤖 客服回复：
   识别意图：产品咨询
   回答内容：您好，这款产品支持七天无理由退换，详细参数可以在商品详情页查看；如需进一步对比型号，请告诉我您的使用场景。

🙋 您的问题：
（输入结束，退出对话）
```

退出码 `0`。两轮分别命中「退货 / 换货」关键词和「价格 / 参数」关键词，各拿到对应话术——离线规则与在线语义在这里效果一致，这正是 mock 模式能当回归测试用的原因。

### 4.5 为什么这张图没有 checkpointer

案例一的定位是**参照物**：没有检查点，就没有跨轮状态，也没有「崩了接着跑」。带着这个印象再看案例二，`MemorySaver` 到底额外做了什么就一目了然了。

---

## 5. 案例二：数据分析的异常恢复与断点续跑

> 文件：[`data-analysis-with-recovery.py`](data-analysis-with-recovery.py)（349 行）

### 5.1 图结构

```mermaid
flowchart LR
    S([START]) --> R[read_data<br/>可注入故障]
    R --> C[clean_data]
    C --> G[generate_report<br/>调大模型]
    G --> V[visualize_data]
    V --> E([END])
```

四个节点、四条固定边，节点之间没有分支——本章的重点不在路由，而在**其中某一步失败之后**。

### 5.2 两套持久化并存

这份脚本同时用了两种「存状态」的机制，它们解决的不是同一个问题：

| 机制 | 谁实现 | 粒度 | 生命周期 | 解决什么 |
|---|---|---|---|---|
| `MemorySaver` | LangGraph 框架 | 每个 super-step 一条 | 进程内 | 同一进程里 `invoke(None, config)` 断点续跑 |
| 本地 JSON 快照 | 脚本自己（L147–L162） | 每次运行结束一条 | 跨进程 | 进程退出 / 重启后把状态捞回来 |

一句话：`MemorySaver` 管「**这张图**从哪一步接着跑」，JSON 快照管「**这个任务**上次做到哪了」。

### 5.3 状态结构 `DataAnalysisState`（L67–L75）

| 字段 | 类型 | 谁写 | 含义 |
|---|---|---|---|
| `data` | `Optional[str]` | `read_data` | 原始数据（三天的访问量 / 转化率 / 客单价） |
| `cleaned_data` | `Optional[str]` | `clean_data` | 去空行、去首尾空白后的数据 |
| `report` | `Optional[str]` | `generate_report` | 分析报告（在线调模型，离线套模板） |
| `error` | `Optional[str]` | 主流程（L277） | 最近一次异常信息，正常时为 `None` |
| `progress` | `str` | 每个节点 + 主流程 | `init → data_read → data_cleaned → report_generated → done`，失败时置 `failed` |
| `visualize_desc` | `Optional[str]` | `visualize_data` | 可视化描述（本章只描述，不真画图） |

所有业务字段都允许 `None`，是为了「从快照恢复时字段齐全、下游不 KeyError」。

### 5.4 逐段精讲

#### 5.4.1 依赖与路径（L34–L61）

除了常规 import，多出三个：`json`（快照读写）、`random`（`--fail-rate`）、`pathlib.Path`（产物目录）。

路径用 `Path(__file__).resolve().parent` 定位（L58–L59），**不依赖工作目录**——在哪个目录执行，产物都落在章节目录下的 `.artifacts/`，不会散到仓库根。

```python
ARTIFACT_DIR = Path(__file__).resolve().parent / ".artifacts"
SNAPSHOT_DIR = ARTIFACT_DIR / "analysis_checkpoints"
THREAD_ID = "analysis_task_001"
```

固定 `thread_id` 是为了让多次运行落在**同一条检查点链**上。

#### 5.4.2 故障计划 `FailurePlan`（L104–L119）

把「必失败一次」和「按概率失败」收敛成一个判断函数：

| 开关 | 内部状态 | `should_fail()` 行为 |
|---|---|---|
| 默认 | `remaining_failures=0, fail_rate=0.0` | 永远 `False`，走成功路径 |
| `--fail-once` | `remaining_failures=1` | 第一次 `True`，之后 `False`（名额只预支一次） |
| `--fail-rate 0.5` | `fail_rate=0.5` | 每次按 50% 概率 `True` |
| `--fail-once --fail-rate 0.5` | 两者都有 | 先消耗必失败名额，再进随机 |

这正是把教材里写死的「1/2 概率随机抛异常」改造成**可控开关**的地方：默认行为必须是确定的，否则没法当回归测试跑。

#### 5.4.3 本地快照（L147–L162）

`save_state_to_file()` 把**整个 state** 用 `json.dump(..., ensure_ascii=False, indent=2)` 写进 `.artifacts/analysis_checkpoints/<thread_id>.json`；`load_state_from_file()` 没有文件就返回 `None`，不抛异常。

#### 5.4.4 五个节点函数（L177–L214）

| 节点 | 行号 | 做什么 | 关键点 |
|---|---|---|---|
| `read_data` | L177–L181 | 读数据，按 `FAIL_PLAN` 决定是否抛 `RuntimeError` | 故障注入点，演示用 |
| `fixed_read_data` | L184–L186 | 去掉故障注入的版本，**100% 成功** | 断点续跑时用它替换 `read_data` |
| `clean_data` | L189–L195 | 逐行 `strip()` 去空行再拼回 | 前置检查：没有 `data` 就明确报错 |
| `generate_report` | L198–L208 | 在线调模型，离线套模板 | 模型偶尔带回「报告：」前缀，L206–L207 会去掉 |
| `visualize_data` | L211–L214 | 生成可视化描述 | 本章只描述，不落图 |

`build_analysis_graph(checkpointer, read_data_func=read_data)`（L220–L232）把「用哪个 `read_data`」做成参数——这就是「发布一次 bugfix 后重新编译图」的技术实现：**同一个 checkpointer、同一个 thread_id，换一个节点函数重新 compile**。

#### 5.4.5 主流程 `run_with_recovery`（L238–L315）

三段式，对应三个标题：

| 段 | 行号 | 做什么 |
|---|---|---|
| 准备 | L240–L263 | 建 `MemorySaver`、拼 `config`、读本地快照决定初始状态 |
| 第一次运行 | L265–L285 | `graph.invoke()`；成功就落快照，失败就把异常写进 state 并落**失败快照**，再打印框架留下的检查点 |
| 断点续跑 | L287–L302 | 失败时用 `fixed_read_data` 重新编译一张图，`invoke(None, config)` 从检查点继续 |
| 结果 | L304–L314 | 打印最终状态 + 检查点数量 |

`invoke(None, config)` 是这一节的题眼：**第一个参数传 `None` 表示「不提供新输入」**，图的初始状态由该 thread 最新检查点恢复，已完成的 super-step 不会重跑。

#### 5.4.6 入口（L321–L345）

解析三个开关、校验 `--fail-rate` 范围、决定在线 / 离线、初始化 `RUNTIME` 与 `FAIL_PLAN`，然后进主流程。

### 5.5 实测一：默认成功路径

```powershell
.venv\Scripts\python.exe "06状态持久化与断点续跑\data-analysis-with-recovery.py" --mock
```

（运行前删掉了上一轮的 `.artifacts/analysis_checkpoints/*.json`，保证从空状态开始）

```text
========================================================
数据分析工作流｜模式：离线 mock｜故障：--fail-rate 0.0
thread_id：analysis_task_001
========================================================
=== 未发现本地快照，使用初始状态 ===

=== 第一次运行 ===
✅ 第一次运行成功（未触发故障）
   检查点与快照已保存：D:\langgraph-tutorial\06状态持久化与断点续跑\.artifacts\analysis_checkpoints\analysis_task_001.json

=== 断点续跑 ===
本次运行成功，无需恢复。加 --fail-once 可以演示「失败 → 恢复」全过程。

=== 执行结果 ===
进度：done
清洗后数据：用户行为数据：
日期,访问量,转化率,客单价
2025-12-01,1000,5.2%,199
2025-12-02,1200,5.5%,210
2025-12-03,1100,5.3%,205
分析报告：本次分析覆盖 5 行用户行为数据。访问量在 1000~1200 之间波动，12-02 达到峰值，……
可视化描述：可视化图表：访问量趋势折线图、转化率柱状图、客单价饼图

检查点数量（MemorySaver）：6
最新检查点 step：4
```

（说明：为控制篇幅，长句用 `……` 截断、重复的中段输出用单独一行 `……` 省略；除此之外的字符与真实输出一致，下同。）

### 5.6 实测二：`--fail-once` 断点续跑

```powershell
.venv\Scripts\python.exe "06状态持久化与断点续跑\data-analysis-with-recovery.py" --mock --fail-once
```

```text
========================================================
数据分析工作流｜模式：离线 mock｜故障：--fail-once（第一次必失败）
thread_id：analysis_task_001
========================================================
=== 未发现本地快照，使用初始状态 ===

=== 第一次运行 ===
❌ 第一次运行失败：RuntimeError: 数据读取失败：文件不存在（本次为演示故障）
   失败快照已保存：D:\langgraph-tutorial\06状态持久化与断点续跑\.artifacts\analysis_checkpoints\analysis_task_001.json
   框架检查点里的值：{'data': None, 'cleaned_data': None, 'report': None, 'error': None, 'progress': 'init', 'visualize_desc': None}
   下一步待执行的节点：('read_data',)
   检查点元数据：{'source': 'loop', 'step': 0, 'parents': {}}

=== 断点续跑 ===
✅ 断点续跑成功
   最终快照：D:\langgraph-tutorial\06状态持久化与断点续跑\.artifacts\analysis_checkpoints\analysis_task_001.json

=== 执行结果 ===
进度：done
……
检查点数量（MemorySaver）：6
最新检查点 step：4
```

四行关键信息，逐条读：

| 输出 | 含义 |
|---|---|
| `下一步待执行的节点：('read_data',)` | 检查点里记住的「下一站」——图知道自己停在哪个节点之前 |
| `检查点元数据：{'source': 'loop', 'step': 0, 'parents': {}}` | `source='loop'` 表示这是图循环里写的档，`step=0` 表示还没跑完任何一个 super-step 的节点 |
| `框架检查点里的值 … 'progress': 'init'` | 失败前状态只走到初始值，因为异常发生在第一个节点 |
| `断点续跑成功` | `invoke(None, config)` 换 `fixed_read_data` 后跑完了 |

> ⚠️ **诚实说明**：本例故意把故障放在**第一个**节点，好处是演示路径最短；代价是「跳过已完成步骤」的收益看不出来——失败时还没有任何节点成功，续跑其实是从头跑。想看真正的「跳过」，把故障挪到第三个节点即可，实测结果见 [5.7](#57-失败后框架留下了什么探针实测)。

### 5.7 失败后框架留下了什么（探针实测）

`MemorySaver` 在这张四节点的直线图上，一次成功运行**写 6 条检查点**（实测 `len(list(graph.get_state_history(config)))`）。用一段二十来行的小探针（代码见 [11.1](#111-探针一查看-memorysaver-的检查点链)）摊开：

| 序号（新→旧） | `source` | `metadata.step` | `next` | `progress` |
|---|---|---|---|---|
| 0 | `loop` | 4 | `()` | `done` |
| 1 | `loop` | 3 | `('visualize_data',)` | `report_generated` |
| 2 | `loop` | 2 | `('generate_report',)` | `data_cleaned` |
| 3 | `loop` | 1 | `('clean_data',)` | `data_read` |
| 4 | `loop` | 0 | `('read_data',)` | `init` |
| 5 | `input` | -1 | `('__start__',)` | `None` |

规律很清楚：**一次 `invoke` 写「2 + 节点数」条**——1 条 `input`（`step=-1`，记录本次输入）+ 1 条「输入合并后的初始状态」（`step=0`）+ 每个节点各 1 条。四节点 → 6 条；案例三的两个节点 → 4 条（下面 [6.10](#610-实测输出) 实测吻合）。

**真正体现「跳过」的实测**：把故障注入到第三个节点 `generate_report`（探针脚本见 [11.2](#112-探针二验证断点续跑真的跳过已完成步骤)）：

```text
第一次运行失败： RuntimeError 报告生成失败（探针注入，第三个节点）
失败后节点执行顺序： ['read_data', 'generate_report(BAD)']
失败后 next = ('generate_report',) | progress = data_cleaned | cleaned_data 非空 = True
失败后 metadata = {'source': 'loop', 'step': 2, 'parents': {}}
续跑时节点执行顺序： ['generate_report']
续跑后 progress = done | report 前 30 字 = 本次分析覆盖 5 行用户行为数据。访问量在 1000~120
续跑后检查点数量 = 6
```

三行结论：

1. 失败后 `next = ('generate_report',)`、`cleaned_data` 已经在检查点里了；
2. 续跑只执行了 `generate_report` 一个节点，`read_data` / `clean_data` **一次都没重跑**；
3. 所以断点续跑省的是「已完成节点的重复计算」——如果是调大模型 / 查数据库这类贵操作，省的就是钱和时间。

### 5.8 本地快照存了什么

`.artifacts/analysis_checkpoints/analysis_task_001.json` 成功跑完后是一份扁平的 state 字典，顶层键就是 `DataAnalysisState` 的六个字段：

```json
{
  "data": "用户行为数据：\n    日期,访问量,转化率,客单价\n    2025-12-01,1000,5.2%,199\n    …",
  "cleaned_data": "用户行为数据：\n日期,访问量,转化率,客单价\n2025-12-01,1000,5.2%,199\n…",
  "report": "本次分析覆盖 5 行用户行为数据。…",
  "error": null,
  "progress": "done",
  "visualize_desc": "可视化图表：访问量趋势折线图、转化率柱状图、客单价饼图"
}
```

它和检查点不是一回事：这份快照没有 `v`、没有 `metadata.step`、没有 `parent_config`，**只有结果**；框架的检查点才有链式结构和版本信息。这也是案例二的价值：让你先看清「人肉持久化」能做什么、又缺什么，然后案例三补上缺的那部分。

---

## 6. 案例三：自定义检查点器（本地文件 + 阿里云 OSS）

> 文件：[`custom-checkpointer-local-oss.py`](custom-checkpointer-local-oss.py)（721 行）

### 6.1 为什么要自己写：`BaseCheckpointSaver` 的真实接口

文件头（L6–L16）直接把接口列出来了，这是整份脚本的规格说明：

```text
put(config, checkpoint, metadata, new_versions) -> RunnableConfig
put_writes(config, writes, task_id, task_path="")
get_tuple(config) -> CheckpointTuple | None
list(config=None, *, filter=None, before=None, limit=None)
delete_thread(thread_id)
以及对应的 aput / aput_writes / aget_tuple / alist / adelete_thread
```

两个容易记错的点：

- **`put` 有四个位置参数**，最后一个是 `new_versions`，返回值是**新的 config**（框架拿它当下一步的父配置）；教材版那种「转手给 `put_tuple`」的写法在 1.2.22 上不存在。
- **`before` 参数挂在 `list` 上**，不在 `get_tuple` 上。要「取某个检查点之前的 N 条」，调 `list(..., before=config, limit=N)`。

### 6.2 分层：协议在上，后端在下

```text
BaseCheckpointSaver                    ← 框架定义的抽象基类
      ↑
JsonCheckpointSaver                    ← 本章实现：检查点协议 + JSON 编解码 + 命名空间
      ├── LocalFileCheckpointer        ← 后端 A：一个 thread 一个本地 JSON 文件
      └── OSSCheckpointer              ← 后端 B：一个 thread 一个 OSS 对象
```

`JsonCheckpointSaver`（L182–L481）只干两件事：**把协议实现完**、**把一份 JSON 文档怎么读写交给子类**。子类必须实现四个 I/O 方法（L214–L228）：

| 方法 | 职责 | 本地实现 | OSS 实现 |
|---|---|---|---|
| `_load_doc(thread_id)` | 读一个 thread 的整份文档 | 读文件，不存在返回空白文档 | `object_exists` 判断后 `get_object` |
| `_save_doc(thread_id, doc)` | 整体写回 | 临时文件 + `os.replace` 原子替换 | `put_object` 整对象覆盖 |
| `_delete_doc(thread_id)` | 删除整个 thread | `unlink(missing_ok=True)` | `delete_object` |
| `_iter_thread_ids()` | 遍历所有 thread | `glob("*.json")` | `ObjectIterator(prefix=...)` |

所以「换存储后端」的成本 = 实现这四个方法，协议层零改动。

### 6.3 落盘文档结构

一个 thread 一份文档，真实结构（`.artifacts/checkpoints/writing_task_001.json`，一次完整运行后 671 行 / 8 条检查点）：

```text
{
  "thread_id": "writing_task_001",
  "format": "langgraph-json-checkpoint/v1",     ← 落盘格式标记，方便以后迁移
  "namespaces": {
    "": {                                       ← 根命名空间；子图会用到别的 ns
      "checkpoints": {
        "<checkpoint_id>": {
          "checkpoint": {
            "v": 4,                             ← 协议版本
            "ts": "...", "id": "<uuid>",
            "channel_values": {                 ← 各通道的最新值（本章按需编码）
              "topic": {"serde": "json", "data": "LangGraph 状态持久化入门"},
              "outline": {"serde": "json", "data": "…"}, …
            },
            "channel_versions": {...},          ← 各通道版本号
            "versions_seen": {...},             ← 每个节点看过的版本
            "updated_channels": [...]
          },
          "metadata": {"source": "loop", "step": 0, "parents": {}},
          "parent_checkpoint_id": "<上一个检查点 id 或 null>"
        }, …
      },
      "writes": {
        "<checkpoint_id>": [
          {"task_id": "…", "task_path": "~__pregel_pull, __start__",
           "idx": 0, "channel": "topic", "value": {"serde": "json", "data": "…"}}
        ]
      }
    }
  }
}
```

关于值的编码（L231–L276）：**能直接写成 JSON 的就直写**（`{"serde": "json", "data": 原值}`，肉眼可读）；元组、非字符串 key、`bytes` 这类 JSON 表达不了的值，退回框架的 `serde`（msgpack 等），用 base64 塞进 `data`。这套「可读优先、复杂类型兜底」的设计，是这个检查点器最值得学的部分——很多教程直接整体 base64，结果文件打不开、调试全靠猜。

### 6.4 四个协议方法逐个讲

#### 6.4.1 `put`（L285–L312）

```python
def put(self, config, checkpoint, metadata, new_versions) -> dict:
    thread_id = config["configurable"]["thread_id"]
    checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
    checkpoint_id = checkpoint["id"]
    parent_checkpoint_id = get_checkpoint_id(config)   # 当前 config 指向的旧检查点 = 父节点
    with self._lock:
        doc = self._load_doc(thread_id)
        namespace_doc = self._namespace_doc(doc, checkpoint_ns)
        namespace_doc["checkpoints"][checkpoint_id] = {
            "checkpoint": self._encode_checkpoint(checkpoint),
            "metadata": dict(metadata),
            "parent_checkpoint_id": parent_checkpoint_id,
        }
        self._save_doc(thread_id, doc)
    return {"configurable": {"thread_id": …, "checkpoint_ns": …, "checkpoint_id": …}}
```

三个细节：

1. **父指针从 config 里来**：框架传进来的 config 指向「当前最新检查点」，那就是新检查点的父亲——链是这么串起来的。
2. **`new_versions` 没用上**：版本信息本来就完整地躺在 `checkpoint["channel_versions"]` 里，所以本章直接整份存取，没有再拆一层版本表。
3. **返回值是 dict 形态的 config**：框架要用它作为下一步的父配置，漏写会导致 `parent_config` 断链。

#### 6.4.2 `put_writes`（L315–L345）

节点返回的写入**先落 pending writes，再合并进 channel**。这里有两个和框架自带实现对齐的点：

- 特殊通道（`__interrupt__` 等）用 `WRITES_IDX_MAP` 里的**负数序号**（L332），排序时才不会和普通写入打架；
- 已存在的普通写入**不覆盖**（L334–L335：`write_index >= 0 and (task_id, write_index) in existing` 就跳过），因为同一 task 重放时不应产生重复记录。

#### 6.4.3 `get_tuple`（L348–L397）

按 config 读检查点，不指定 `checkpoint_id` 时返回**该 thread 最新的一份**（L361–L362 用 `max(checkpoints)`——`checkpoint_id` 是 UUIDv6，字典序即时间序，所以取最大就是最新）。

返回的 `CheckpointTuple` 四个成分（L372–L397）：

| 成分 | 内容 |
|---|---|
| `config` | 精确指向这个检查点的 config |
| `checkpoint` | `v=4` 的结构，`channel_values` 已解码 |
| `metadata` | `step` / `source` / `parents` 等 |
| `parent_config` | 父配置；没有父就 `None` |
| `pending_writes` | `(task_id, channel, value)` 三元组，按 `writes_sort_key` 排序后回放 |

#### 6.4.4 `list`（L400–L445）

支持四种用法：指定 thread、`config=None` 遍历全部 thread、`filter` 按 metadata 过滤、`before` 游标 + `limit` 限额。排序是**新的在前**（L423 `sorted(..., reverse=True)`），和框架语义一致；`before` 的含义是「只要比它更早的」（L426–L427 `checkpoint_id >= before_checkpoint_id` 就跳过）。

`get_state_history()` 走的就是这个方法。

#### 6.4.5 `delete_thread` 与异步版（L448–L481）

`delete_thread` 删掉一个 thread 的全部检查点。异步版（`aget_tuple` / `alist` / `aput` / `aput_writes` / `adelete_thread`，L454–L481）**直接委托同步实现**——本章是教学场景，本地文件 / OSS 单次读写都在毫秒级，没必要做真异步。真上生产时再换成 `aiofiles` / `oss2` 的异步客户端。

### 6.5 框架什么时候调这些方法（探针实测）

用探针脚本（代码见 [11.3](#113-探针三记录检查点协议的调用顺序)）给四个协议方法套了计数器，跑一次 `graph.invoke(...)` 记录到的真实调用序列：

| 操作 | 实际调用序列 | 计数 |
|---|---|---|
| `graph.invoke(初始状态, config)` | `get_tuple → put → put_writes ×3 → put ×3` | `get_tuple` 1、`put` 4、`put_writes` 3 |
| `graph.get_state(config)` | `get_tuple` | 1 |
| `graph.get_state_history(config)` | `list → get_tuple ×N` | `list` 1，每条结果再各一次 `get_tuple` |
| 已跑完的 thread 再 `invoke(None, config)` | `get_tuple` | 1（读一次发现没有待执行节点，直接返回） |

对应到人话：

- **开始跑之前先 `get_tuple`**：看这个 thread 有没有历史，有的话把父配置接上。
- **每个 super-step 结束写一条 `put`**；节点返回的值先经 `put_writes` 落成 pending writes。
- **`get_state` / `get_state_history` 是纯读**，不会触发 `put`。

> 上面那张表的次序是同一次运行的真实记录；`put_writes` 与后续 `put` 的**精确交错**受框架内部写线程调度影响，不同运行可能略有出入，但「先读、再写 pending writes、每步收尾写 put」这个分工是稳定的。

### 6.6 四个名词到底指什么

| 名词 | 是什么 | 在哪能看到 |
|---|---|---|
| `v=4` | 检查点**协议版本**，不是「第 4 个检查点」 | `record["checkpoint"]["v"]` |
| `metadata.step` | 第几个 super-step 之后写的档，从 0 开始，输入那条是 -1 | `record["metadata"]["step"]` |
| `channel_values` | 该检查点时刻**每个通道的最新值**，也就是「状态快照」的本体 | `record["checkpoint"]["channel_values"]` |
| `parent_config` | 指向上一个检查点的配置，多个检查点靠它串成链 | `CheckpointTuple.parent_config` / 落盘里的 `parent_checkpoint_id` |

`v=4` 和 `metadata.step` 最容易混：前者描述「数据格式」，后者描述「时间顺序」。所以 `v` 永远是 4，而 `step` 会一直涨。

> 📌 **位置也要记牢**：`metadata.step` 在 **`CheckpointTuple.metadata`** 里，**不在 `checkpoint` 内部**。落盘时 `checkpoint` 与 `metadata` 是两个**同级**子对象（结构见 [6.3](#63-落盘文档结构)），所以取版本用 `record["checkpoint"]["v"]`、取步数用 `record["metadata"]["step"]`，路径混着写就是 `KeyError`。教材版把 `step` 塞进 checkpoint 里，在这个协议下是错的；本章的 `inspect_local_checkpoint()`（L609–L633）就是按正确层级读的。

### 6.7 本地后端：为什么必须原子写（L510–L516）

```python
temp_path = path.with_suffix(".json.tmp")
with open(temp_path, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(doc, fh, ensure_ascii=False, indent=2)
os.replace(temp_path, path)      # 原子替换（Windows 上也成立）
```

语言模型跑一次要几秒，期间进程被 kill / 断电并不罕见。如果直接往目标文件里写，崩在中间就留下半截 JSON，下次**整个 thread 都读不出来**。先写同目录临时文件再 `os.replace`，代价是一次多余的文件句柄，换来的是「要么是旧的完整档、要么是新的完整档」。

另外两个小设计：文件名用 `safe_thread_name()`（L177–L179）把 `\ / : * ? " < > |` 换成下划线，避免 Windows 路径炸掉；`self._lock` 用 `RLock`（L211），因为 LangGraph 会在**后台线程**里写检查点。

### 6.8 OSS 后端：只换读写方式（L529–L572）

`OSSCheckpointer` 的构造函数做了两级防呆（L532–L545）：缺 `oss2` 抛 `RuntimeError("未安装 oss2，请先执行：pip install oss2")`；缺任何一项 `OSS_*` 就抛「OSS 配置不完整，缺少环境变量：…」。它抛的是**带人话提示的 `RuntimeError`**，而不是裸 `ImportError` 堆栈——`main()` 在 L711–L712 用 `except Exception` 接住，打印一行 `⚠️ 跳过 OSS 测试：…` 继续往下走。

对象 key = `langgraph_checkpoints/<safe_thread_id>.json`（L547–L549），一个 thread 一个对象，和本地版一一对应。

### 6.9 状态与节点（L90–L166）

`WritingState`：

| 字段 | 类型 | 谁写 | 含义 |
|---|---|---|---|
| `topic` | `str` | 调用方 | 写作主题 |
| `outline` | `Optional[str]` | `generate_outline` | 大纲 |
| `content` | `Optional[str]` | `generate_content` | 正文 |
| `progress` | `str` | 两个节点 | `topic_set → outline_generated → content_generated` |

两个节点都只干一件事：调 `call_llm()` 然后返回增量。

`call_llm()`（**L145 定义，L159 / L165 两处调用**）是模型统一入口：离线返回 `_mock_answer()` 的假数据（L122–L142，按提示词里有没有「生成详细大纲」区分大纲 / 正文），在线才真的 `RUNTIME.llm.invoke(prompt)`。

> 📌 这个名字改过：教材版叫 `call_qwen`，但改造后它已经和 qwen 无关（有 key 走网关、无 key 走假数据），所以统一改名为 `call_llm`，语义不变。

### 6.10 实测输出

```powershell
.venv\Scripts\python.exe "06状态持久化与断点续跑\custom-checkpointer-local-oss.py" --mock
```

（运行前清空 `.artifacts/checkpoints/`，从零开始）

```text
============================================================
自定义检查点器示例｜模式：离线 mock（可复现）
thread_id：writing_task_001
============================================================

[1/4] 本地文件存储：第一次运行
   存储目录：D:\langgraph-tutorial\06状态持久化与断点续跑\.artifacts\checkpoints

执行状态机：
   主题：LangGraph 状态持久化入门
   大纲：《LangGraph 状态持久化入门》大纲 …
   正文：本文要点：自定义检查点器的本质，是把 LangGraph 每次 super-step 之后产生的 Checkpoint  …
   进度：content_generated

[2/4] 校验落盘内容（JSON 视角 + 框架视角）

[检查点文件] D:\langgraph-tutorial\06状态持久化与断点续跑\.artifacts\checkpoints\writing_task_001.json
   检查点数量：4
   最新检查点 id：1f1eb0b2-b43e-6035-8002-f83b472ea6a5
   v（协议版本，应为 4）：4
   metadata.step：2
   parent_checkpoint_id：1f1eb0b2-b43b-695a-8001-e72a0fdc6003
   channel_values 里的通道：['content', 'outline', 'progress', 'topic']
   通过 get_tuple 读回状态：
     topic = LangGraph 状态持久化入门
     outline = 《LangGraph 状态持久化入门》大纲
一、为什么需要自定义检查点器：内置 MemorySaver 只活在进程里
二
     content = 本文要点：自定义检查点器的本质，是把 LangGraph 每次 super-step 之后产生的 Checkpoint 
     progress = content_generated
   get_tuple.parent_config：{'configurable': {'thread_id': 'writing_task_001', 'checkpoint_ns': '', 'checkpoint_id': '1f1eb0b2-b43b-695a-8001-e72a0fdc6003'}}

[3/4] 同一个 thread_id 再跑一次，观察检查点链

第二次执行：
   主题：LangGraph 自定义检查点器实战
   大纲：《LangGraph 自定义检查点器实战》大纲 …
   正文：本文要点：自定义检查点器的本质，是把 LangGraph 每次 super-step 之后产生的 Checkpoint  …
   进度：content_generated

[检查点链] 共 8 个检查点，最近 3 个：
   step=6 id=1f1eb0b2… parent=1f1eb0b2… progress=content_generated
   step=5 id=1f1eb0b2… parent=1f1eb0b2… progress=outline_generated
   step=4 id=1f1eb0b2… parent=1f1eb0b2… progress=topic_set

   模拟进程重启：新建检查点器实例，从文件读回最新状态
   恢复后的 topic：LangGraph 自定义检查点器实战
   恢复后的 progress：content_generated
   下一步待执行节点：()

[4/4] 阿里云 OSS 存储（--oss 才执行）
   已跳过。加 --oss 并配置 OSS_ACCESS_KEY / OSS_SECRET_KEY / OSS_BUCKET / OSS_ENDPOINT 后重试。

============================================================
执行完成
============================================================
```

三个看点：

1. **`v=4` / `metadata.step=2` / `parent_checkpoint_id` / `channel_values` 四个通道**都在，说明落盘结构与框架预期一致；
2. **一次运行 4 条检查点**（两个节点 → 2+2），第二次运行接着涨到 8 条，`parent` 把两次运行串成**一条链**（`step=4` 的父就是第一次运行的最后一条）；
3. **换一个检查点器实例就能恢复**（L691–L697）：`restarted_saver` 只靠磁盘文件重建，`get_state` 读回了第二次运行的结果 → 这就是「进程重启后状态还在」。

`--oss` 的优雅跳过（本机 `.venv` 未安装 `oss2`）：

```powershell
.venv\Scripts\python.exe "06状态持久化与断点续跑\custom-checkpointer-local-oss.py" --mock --oss
```

```text
[4/4] 阿里云 OSS 存储（--oss 才执行）
   ⚠️  跳过 OSS 测试：RuntimeError: 未安装 oss2，请先执行：pip install oss2
```

退出码仍然是 `0`——缺依赖不该让一次演示失败。装了 `oss2` 但 `OSS_*` 配置不全时，跳过信息会变成 `RuntimeError: OSS 配置不完整，缺少环境变量：…`。

### 6.11 三个容易踩的坑

| 现象 | 原因 | 处理 |
|---|---|---|
| `parent_config` 永远是 `None` | `put()` 没返回新的 config，框架找不到父指针 | 按 L306–L312 返回 `{"configurable": {...}}` |
| `get_state_history()` 顺序反了 | `list()` 没按 `checkpoint_id` 倒序 | 参照 L423 的 `reverse=True` |
| 大文件 / 并发下 JSON 读不出来 | 直接写目标文件，进程崩在半截 | 临时文件 + `os.replace`（L510–L516） |

---

## 7. 运行产物：`.artifacts/` 里到底有什么

| 路径 | 谁写 | 内容 | 大小参考（实测） |
|---|---|---|---|
| `.artifacts/analysis_checkpoints/analysis_task_001.json` | 案例二 | 一次运行结束的完整 state（6 个字段，扁平 JSON） | 约 1.1 KB |
| `.artifacts/checkpoints/writing_task_001.json` | 案例三 | 一个 thread 的全部检查点 + pending writes | 约 26 KB / 8 条检查点 / 671 行 |

两个目录都**不进 Git**——章节目录下的 [`.gitignore`](.gitignore) 全文只有 5 行：

```gitignore
# 06 章运行产物：检查点 JSON、本地快照、调试日志都不入库
.artifacts/

# 字节码缓存
__pycache__/
```

理由很直白：这些是**运行产物**，不是源码。检查点里带着本次运行的主题、报告正文、UUID 和时间戳，提交进仓库只会制造无意义的 diff；`__pycache__` 同理。

想从头复现实测，先把这两个目录清空即可：

```powershell
Remove-Item "06状态持久化与断点续跑\.artifacts\analysis_checkpoints\*.json" -Force -ErrorAction SilentlyContinue
Remove-Item "06状态持久化与断点续跑\.artifacts\checkpoints\*.json" -Force -ErrorAction SilentlyContinue
```

---

## 8. 与教材第 7 章的差异

本章三份脚本改造自 `LangGraph-Dev-AI-Agent-Code/第7章/` 下的三份教材代码。改了什么、为什么改，逐条列清：

### 8.1 模型接入：`dashscope` / `langchain_qwen` → `ChatOpenAI` 网关

| 项 | 教材版 | 本章 |
|---|---|---|
| 客户端 | `langchain_qwen` / `dashscope` | `langchain_openai.ChatOpenAI` |
| 密钥 | 只有一个 `DASHSCOPE_API_KEY` | `LLM_API_KEY` 优先，回退 `deepseek_API_KEY` |
| 地址 | 写死 DashScope 端点 | `LLM_BASE_URL`，默认 `https://tokenrhythm.studio/v1` |
| 模型 | 写死 qwen 模型名 | `LLM_MODEL`，默认 `deepseek-v4.1-flash-1017` |
| 依赖 | 需要 `dashscope` + `langchain-qwen` | 只需 `langchain-openai`（仓库已有） |

**为什么改**：整个仓库统一走 OpenAI 兼容网关，01 / 02 / 03 / 05 都是这么接的；留着 `dashscope` 意味着多一套依赖、多一个 `.env` 变量，还会让读者以为「换个模型要改代码」。现在换模型只改 `.env`。

**为什么 `LLM_API_KEY` 优先**：`.env.example` 里统一密钥叫 `LLM_API_KEY`，而 01 / 02 章历史遗留的是 `deepseek_API_KEY`。两个都认、后者兜底，老脚本不用改配置也能跑。

### 8.2 检查点器：Compat 假类型 + `put_tuple` 补丁 → 干净的 `BaseCheckpointSaver` 子类

这是三份里改动最大的一处。

| 项 | 教材版（langgraph 1.0.5） | 本章（langgraph 1.2.22 / checkpoint 4.3.2） |
|---|---|---|
| 抽象层 | 两套假类型 `CompatCheckpointTuple` / `MinimalCompat` | 直接继承 `BaseCheckpointSaver`，用真的 `CheckpointTuple` |
| `put` | 转手给自定义的 `put_tuple()` | 按真实签名 `put(config, checkpoint, metadata, new_versions) -> config` |
| `put_writes` | 自己加了 `version` 参数 | `put_writes(config, writes, task_id, task_path="")` |
| `before` 游标 | 挂在 `get_tuple` 上 | 挂在 `list` 上（`before` 已从 `get_tuple` 移走） |
| 异步接口 | 未实现 / 打补丁 | `aget_tuple` / `alist` / `aput` / `aput_writes` / `adelete_thread` 全委托同步版 |
| 版本兼容层 | 有 | **全部删掉** |

**为什么改**：教材那套 Compat 的本质是「接口对不上，拿胶水糊住」——它能跑，但读者学不到协议长什么样，而且换个小版本就可能全崩。1.2.22 的接口已经稳定，直接按真实签名写：

- 读者看到的是**框架要求的形状**，而不是某个版本的补丁；
- 不需要 `put_tuple` 这种中间层，`put` 一次写清楚；
- `before` 挪到 `list`，是框架自己的演化方向（按时间倒序分页本来就属于「列表」语义）。

### 8.3 故障注入：写死的 1/2 随机 → 可控开关

| 项 | 教材版 | 本章 |
|---|---|---|
| 默认行为 | 每次运行 50% 概率抛异常 | **默认成功**，`--fail-rate 0.0` |
| 必失败 | 无 | `--fail-once`（只预支一次） |
| 概率失败 | 硬编码 `random.randint` | `--fail-rate 0~1`，带范围校验 |
| 回退版本 | 教材里有「修好的函数」 | `fixed_read_data`，断点续跑时替换节点 |

**为什么改**：随机失败的脚本没法当回归测试——跑两次才知道是不是代码坏了。默认成功、要故障才加开关，是「教材能演示 / 工程能复现」两头都占。

### 8.4 假 LLM：`call_qwen` → `call_llm`

教材里离线假数据的入口叫 `call_qwen`，改造后它跟 qwen 已经没关系了（有 key 走网关、无 key 走假数据），所以改名为 `call_llm`，**总行数保持 721 行不变**，只换标识符和 L100 的注释措辞。

### 8.5 产物位置：散落当前目录 → 统一 `.artifacts/`

教材版把 JSON 写在**脚本所在目录**，跑一次仓库里就多几个文件。本章统一落到 `每章/.artifacts/`，并被章节目录的 `.gitignore` 排除：

| 产物 | 教材版位置 | 本章位置 |
|---|---|---|
| 分析快照 | 脚本同级 | `.artifacts/analysis_checkpoints/` |
| 检查点文档 | 脚本同级 | `.artifacts/checkpoints/` |

**为什么改**：`git status` 干净、清理只需删一个目录、多个案例互不干扰。

### 8.6 其他小改动

| 项 | 教材版 | 本章 |
|---|---|---|
| 离线模式 | 无统一开关 | 三份都支持 `--mock`，无密钥自动降级 |
| 交互退出 | 部分脚本只认 `exit` | 案例一认 `退出 / quit / q / exit`，且 `EOFError` 优雅退出 |
| 常量 | 散落在代码里 | 顶部 `DEFAULT_BASE_URL` / `DEFAULT_MODEL` / `ARTIFACT_DIR` 集中声明 |

---

## 9. 密钥与安全提醒

- 教材 `第7章/.env` 里有**真实密钥**，本章目录**不收录** `.env`；`load_dotenv()` 只会向上找到仓库根目录的 `.env`。
- 本章三份脚本里**没有任何硬编码密钥**，全部走 `os.getenv(...)`。
- 文档与提交里不要贴运行日志的原始输出——本章实测输出已做检查，**不含密钥、模板渲染后的提示词全文、连接串**；只保留了本地路径和状态字段。
- 提交前自查：

  ```bash
  git status --short
  git diff --cached | grep -nE 'sk-[A-Za-z0-9_-]{16,}|ark-[a-f0-9]{8}-|tvly-|lsv2_|gho_'
  ```

- `.artifacts/` 已进 `.gitignore`：检查点里有主题、报告正文、UUID，虽然不含密钥，也属于运行垃圾，不进仓库。
- 若不慎把 `.env` 提交过：**立刻到服务商后台吊销并轮换**，从 Git 历史里删文件并不能阻止已泄露的密钥被使用。

---

## 10. 检查点相关 API 速查

| API | 所属 | 说明 |
|---|---|---|
| `compile(checkpointer=...)` | `StateGraph` | 挂上检查点器，每走完一个 super-step 自动写档 |
| `{"configurable": {"thread_id": ...}}` | — | 检查点定位键，也是链的隔离依据 |
| `graph.invoke(None, config)` | 编译后的图 | **不提供新输入**，从该 thread 最新检查点续跑 |
| `graph.get_state(config)` | 编译后的图 | 读最新检查点：`.values` / `.next` / `.metadata` |
| `graph.get_state_history(config)` | 编译后的图 | 读整条链（新的在前），内部走 `list()` |
| `MemorySaver()` | `langgraph.checkpoint.memory` | 进程内检查点器（`InMemorySaver` 别名） |
| `BaseCheckpointSaver` | `langgraph.checkpoint.base` | 自定义检查点器的抽象基类 |
| `CheckpointTuple` | 同上 | `get_tuple` / `list` 的返回结构 |
| `get_checkpoint_id(config)` | 同上 | 从 config 里取 `checkpoint_id`（没有返回 `None`） |
| `WRITES_IDX_MAP` | 同上 | 特殊通道的写入序号（负数） |
| `writes_sort_key(task_path, task_id, idx)` | 同上 | pending_writes 的官方排序键 |
| `put / put_writes / get_tuple / list / delete_thread` | `BaseCheckpointSaver` | 要实现的同步协议 |
| `aput / aput_writes / aget_tuple / alist / adelete_thread` | 同上 | 异步协议，可委托同步版 |

---

## 11. 动手实验

以下三段探针都是**临时脚本**，跑完即删，不进仓库。放在 `experiments/` 下执行即可。

### 11.1 探针一：查看 `MemorySaver` 的检查点链

```python
import importlib.util

P = r"D:\langgraph-tutorial\06状态持久化与断点续跑\data-analysis-with-recovery.py"
spec = importlib.util.spec_from_file_location("m", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.RUNTIME = m.RuntimeConfig(mock=True)
m.FAIL_PLAN = m.FailurePlan(False, 0.0)

from langgraph.checkpoint.memory import MemorySaver

cp = MemorySaver()
graph = m.build_analysis_graph(cp)
cfg = {"configurable": {"thread_id": "probe_001"}}
init = {"progress": "init", "error": None, "data": None,
        "cleaned_data": None, "report": None, "visualize_desc": None}
graph.invoke(init, config=cfg)
history = list(graph.get_state_history(cfg))
print("count =", len(history))
for item in history:
    print(item.metadata.get("source"), item.metadata.get("step"), item.next, item.values.get("progress"))
```

输出即 [5.7](#57-失败后框架留下了什么探针实测) 那张表。

### 11.2 探针二：验证断点续跑真的跳过已完成步骤

把故障注入到**第三个**节点，再续跑，观察节点执行顺序：

```python
import importlib.util

P = r"D:\langgraph-tutorial\06状态持久化与断点续跑\data-analysis-with-recovery.py"
spec = importlib.util.spec_from_file_location("m2", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.RUNTIME = m.RuntimeConfig(mock=True)
m.FAIL_PLAN = m.FailurePlan(False, 0.0)

from langgraph.checkpoint.memory import MemorySaver

executed = []
_orig_report = m.generate_report


def good_read(state):
    executed.append("read_data")
    return m.fixed_read_data(state)


def good_clean(state):
    executed.append("clean_data")
    return m.clean_data(state)


def bad_report(state):
    executed.append("generate_report(BAD)")
    raise RuntimeError("报告生成失败（探针注入，第三个节点）")


def good_report(state):
    executed.append("generate_report")
    return _orig_report(state)


cp = MemorySaver()
cfg = {"configurable": {"thread_id": "probe_recovery"}}
init = {"progress": "init", "error": None, "data": None,
        "cleaned_data": None, "report": None, "visualize_desc": None}

m.generate_report = bad_report
graph1 = m.build_analysis_graph(cp, read_data_func=good_read)
try:
    graph1.invoke(init, config=cfg)
except Exception as exc:
    print("第一次运行失败：", type(exc).__name__, exc)
print("失败后节点执行顺序：", executed)

state_after = graph1.get_state(cfg)
print("失败后 next =", state_after.next,
      "| progress =", state_after.values.get("progress"),
      "| cleaned_data 非空 =", bool(state_after.values.get("cleaned_data")))
print("失败后 metadata =", state_after.metadata)

executed.clear()
m.generate_report = good_report
graph2 = m.build_analysis_graph(cp, read_data_func=good_read)
final = graph2.invoke(None, config=cfg)
print("续跑时节点执行顺序：", executed)
print("续跑后 progress =", final["progress"], "| report 前 30 字 =", final["report"][:30])
print("续跑后检查点数量 =", len(list(graph2.get_state_history(cfg))))
```

关键输出是 `续跑时执行顺序： ['generate_report']`——`read_data` 和 `clean_data` 没有重跑。

### 11.3 探针三：记录检查点协议的调用顺序

给四个协议方法套计数器，看清框架什么时候调谁：

```python
import importlib.util, tempfile, os
from collections import Counter

P = r"D:\langgraph-tutorial\06状态持久化与断点续跑\custom-checkpointer-local-oss.py"
spec = importlib.util.spec_from_file_location("ckptmod", P)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.RUNTIME = m.RuntimeConfig(mock=True)

calls = []
targets = ("put", "put_writes", "get_tuple", "list", "delete_thread")
orig = {name: getattr(m.JsonCheckpointSaver, name) for name in targets}


def make_wrapper(name):
    def wrapper(self, *a, **kw):
        calls.append(name)
        return orig[name](self, *a, **kw)
    return wrapper


for k in orig:
    setattr(m.JsonCheckpointSaver, k, make_wrapper(k))

base = os.path.join(tempfile.mkdtemp(prefix="ckpt_probe_"), "ckpt")
saver = m.LocalFileCheckpointer(base_dir=base)
graph = m.build_writing_graph(saver)
cfg = {"configurable": {"thread_id": "probe_thread"}}
init = {"topic": "探针主题", "outline": None, "content": None, "progress": "topic_set"}

calls.clear(); graph.invoke(init, config=cfg)
print("invoke：", calls, dict(Counter(calls)))

calls.clear(); graph.get_state(cfg)
print("get_state：", calls)

calls.clear(); hist = list(graph.get_state_history(cfg))
print("get_state_history：", calls, "条数 =", len(hist))
```

输出对应 [6.5](#65-框架什么时候调这些方法探针实测) 那张表。

### 11.4 三个可以自己动手的改造

1. **给案例一加记忆**：照案例二的写法挂 `MemorySaver`，但每次只 invoke `{"user_input": ...}`；然后问「我上一个问题是什么」。（提示：状态里只有 `user_input` 一个字段，第二轮会把第一轮的值覆盖掉——要保历史得用 `MessagesState` 或 `Annotated[list, add]`。）
2. **把案例二的快照换成检查点**：删掉 `save_state_to_file` / `load_state_from_file`，改用案例三的 `LocalFileCheckpointer`，观察「跨进程恢复」是否也成立。
3. **给案例三加 `before` 分页**：调 `saver.list(config, before=某个 config, limit=2)`，验证「只要比它更早的」这条语义。

---

## 12. 已知限制与未验证项

本章所有结论都来自本机实测，但有两条边界必须点明，免得把「演示跑通」读成「生产可用」。

### 12.1 真实阿里云 OSS 上传：**从未验证**

本机 `.venv` **没有安装 `oss2`**（`requirements.txt` 里写了 `oss2>=2.18`，但当前环境没装），所以 OSS 这一路只验证了两件事：

- **缺依赖时优雅跳过**：`--oss` 打印 `⚠️ 跳过 OSS 测试：RuntimeError: 未安装 oss2…`，退出码 0（见 [6.10](#610-实测输出)）；
- **协议层逻辑本身跑通**：`JsonCheckpointSaver` 的 `put` / `put_writes` / `get_tuple` / `list` / `delete_thread` 已用 `LocalFileCheckpointer`（同目录真实文件）全程验证，`OSSCheckpointer` 与它的差别只在四个 I/O 方法（见 [6.2](#62-分层协议在上后端在下) 的表）。

也就是说：**装上 `oss2`、配齐 `OSS_ACCESS_KEY` / `OSS_SECRET_KEY` / `OSS_BUCKET` / `OSS_ENDPOINT` 之后，真实桶上的行为（鉴权、对象覆盖、并发写、跨区域延迟、删除语义）在本教程里没有任何实测证据**。要上生产，请先自己跑一遍 `--mock --oss`，确认真实桶能出结果再谈后面的事。

### 12.2 `safe_thread_name()` 会让文件名与 thread_id 对不上

`LocalFileCheckpointer` 落盘前会把 thread_id 里的 `\ / : * ? " < > |` 替换成 `_`（L177–L179）：

| 传入的 thread_id | 落盘文件名 stem |
|---|---|
| `writing_task_001` | `writing_task_001` |
| `user:123/v2` | `user_123_v2` |

后果是：`list(config=None)` 遍历后端时，thread 标识来自**文件名 stem**（L521–L523），所以含这些字符的 thread_id 会被「改写」，拿回来的标识和当初传入的不再一致。

单机演示无碍（本章固定用 `writing_task_001`，从未触发替换）；**多用户 / 生产场景要自己维护「原 thread_id ↔ 文件名」的映射**，或者干脆换官方的 `langgraph-checkpoint-sqlite` / `langgraph-checkpoint-postgres`。

---

## 13. 常见问题

| 问题 | 排查方向 |
|---|---|
| `api_key must be set` / `AuthenticationError` | `.env` 没配、变量名写错（`deepseek_API_KEY` 是小写 `deepseek`）、或不在仓库根目录运行 |
| 每次都从第一步重跑 | `config` 里没传 `thread_id`，或每次 `thread_id` 都变了 |
| `invoke(None)` 没恢复反而报错 | 该 thread 没有检查点（换过 `thread_id` / 清空了 `.artifacts/`） |
| 案例二提示「发现上次已完成的快照，本次开始新任务」 | 上一轮跑完了，快照 `progress=done`；要重演失败请先删快照 |
| `--fail-rate 0.5` 跑一次没失败 | 概率故障，正常；要看必失败用 `--fail-once` |
| `--oss` 直接跳过 | `oss2` 没装，或 `OSS_*` 缺项——现在会打印具体缺哪个 |
| 控制台中文 / emoji 乱码 | 先 `$env:PYTHONIOENCODING="utf-8"`（或 `chcp 65001`） |
| `parent_config` 为 `None` | 自定义检查点器里 `put()` 没返回带 `checkpoint_id` 的新 config |
| 检查点 JSON 打不开（半截） | 没做「临时文件 + `os.replace`」的原子写 |
| 想换成 SQLite / Postgres | 不用自己写：`langgraph-checkpoint-sqlite` / `langgraph-checkpoint-postgres` 已有官方实现，本章的三后端抽象可以当参考 |

---

## 14. 自查清单

读完 / 跑完这一章，应该能回答：

- [ ] 检查点（checkpoint）和状态快照（案例二的 JSON）差在哪？为什么一个能「停在第 3 个节点」，另一个不能？
- [ ] `MemorySaver` 在什么时机、按什么粒度写档？一次 invoke 写几条？（四节点图实测 6 条）
- [ ] `invoke(None, config)` 的 `None` 是什么意思？为什么不能传初始状态？
- [ ] 断点续跑省掉的到底是什么？（已完成节点的重复执行，不省「没做过的活」）
- [ ] `put()` 为什么要返回新的 config？不返回会怎样？
- [ ] `v=4` 和 `metadata.step` 分别是「格式版本」还是「第几步」？
- [ ] `before` 参数现在在 `get_tuple` 还是 `list` 上？
- [ ] 为什么自定义检查点器的落盘必须原子写？
- [ ] 想换存储后端，最少要实现哪四个方法？
- [ ] 教材那套 `CompatCheckpointTuple` / `put_tuple` 为什么可以整段删掉？

---

> 相关文档：仓库根目录 [`README.md`](../README.md) ｜ 前置章节 [`03RAG检索/RAG.py代码详解.md`](../03RAG检索/RAG.py代码详解.md) ｜ 记忆机制的入门版 [`02带记忆的机器人/README.md`](../02带记忆的机器人/README.md) ｜ 工作流形态 [`04智能体工作流/智能体工作流代码详解.md`](../04智能体工作流/智能体工作流代码详解.md)
>
> 三份脚本与本文件同目录，本章不引入任何图片素材：三张图里 **两张是 mermaid 流程图**（案例一 [4.1](#41-图结构)、案例二 [5.1](#51-图结构)），**一张是 ASCII 分层图**（案例三 [6.2](#62-分层协议在上后端在下)），直接在 GitHub / VSCode 预览即可。
