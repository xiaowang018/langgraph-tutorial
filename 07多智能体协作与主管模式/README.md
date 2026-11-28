# 07 多智能体协作与主管模式 —— 四个案例的代码详解

> 本目录四份脚本，合计 1292 行：
> **`supervisor-multi-domain-agent.py`**（305 行）、**`finance-agent-with-tool-dispatch.py`**（266 行）、**`ecommerce-multi-agent-collaboration.py`**（280 行）、**`tool-call-and-output-parsing.py`**（441 行）。
>
> 一句话概括：**前面几章是「一个节点干什么」，这一章是「几个角色怎么分工」——主管只做分诊和汇总，专业判断交给专职 agent，工具调用走一套可验证的协议。四个案例分别演示主管模式、单 agent 工具调度、三 agent 串行协作、以及工具调用协议与输出解析。**

---

## 目录

- [1. 章节定位：主管 + 专职成员](#1-章节定位主管--专职成员)
- [2. 四个案例对照表](#2-四个案例对照表)
- [3. 运行准备](#3-运行准备)
- [4. 案例一：多领域智能体主管](#4-案例一多领域智能体主管)
- [5. 案例二：专职财务 Agent 的工具调度](#5-案例二专职财务-agent-的工具调度)
- [6. 案例三：电商客服三 agent 串行协作](#6-案例三电商客服三-agent-串行协作)
- [7. 案例四：工具调用协议与输出解析](#7-案例四工具调用协议与输出解析)
- [8. 运行产物](#8-运行产物)
- [9. 与教材第 8 章的差异](#9-与教材第-8-章的差异)
- [10. 密钥与安全提醒](#10-密钥与安全提醒)
- [11. 已知限制与未验证项](#11-已知限制与未验证项)
- [12. 常见问题](#12-常见问题)
- [13. 自查清单](#13-自查清单)

---

## 1. 章节定位：主管 + 专职成员

### 1.1 和 04 章的多智能体有什么区别

04 章也出现过「多智能体数据分析」，但那是**流水线**：需求解析 → 造数画图 → 分析 → 报告，四个节点按固定顺序接力，谁也不是谁的主管。

07 章讲的是另一种组织方式——**主管模式（Supervisor）**：

| | 04 章的多智能体流水线 | 07 章的主管模式 |
|---|---|---|
| 谁决定下一步 | 建图时写死的边 | 主管根据问题内容**动态分诊** |
| 角色关系 | 上下游接力 | 主管 + 若干平级专职成员 |
| 未知输入 | 流水线照跑，可能输出空结果 | 主管必须走**兜底分支**，不许硬猜 |
| 典型风险 | 顺序错就整条跑偏 | 分诊错就派给错的专家 |

### 1.2 四个案例的递进关系

```text
案例一  主管模式（3 节点串行）
        START → classifier → dispatcher → summarizer → END
        └─ 分诊（分类）→ 分发（派给专家）→ 汇总（写成一段人话）

案例二  单 agent + 工具调度（1 节点）
        START → finance_agent → END
        └─ 模型只负责「听懂意图」，数字由本地纯函数算

案例三  三 agent 串行协作（4 节点串行）
        START → order_agent → product_agent → refund_agent → merge_results → END
        └─ 后一个 agent 依赖前一个的结果，所以是串行不是并行

案例四  工具调用协议（3 节点串行）
        START → tool_call_parser → tool_execution → output_parser → END
        └─ 模型输出 JSON → 查注册表 → BaseTool.invoke → 解析结果
```

### 1.3 这一章没有 checkpointer

四份脚本都**没有**挂 `MemorySaver`：每次 `invoke` 都是全新状态，跑完即弃。

这不是偷懒，而是分工——06 章已经把「状态怎么活下来」讲透了（检查点、断点续跑、自定义存储后端），07 章聚焦「多个角色怎么协作」，再叠一层持久化只会让图更难读。要组合两者，见 [13. 自查清单](#13-自查清单) 的最后一题。

---

## 2. 四个案例对照表

| 文件 | 行数 | 图形态 | 外部依赖 | 入口 / 开关 | 教学点 |
|---|---|---|---|---|---|
| [`supervisor-multi-domain-agent.py`](supervisor-multi-domain-agent.py) | 305 | 3 节点直线 | 网关（`ChatOpenAI`） | 无参数 / `--mock` | 主管的分诊—分发—汇总、未知类型兜底 |
| [`finance-agent-with-tool-dispatch.py`](finance-agent-with-tool-dispatch.py) | 266 | 1 节点 | 网关 + 本地纯函数工具 | 无参数 / `--mock` | 意图识别 + 参数抽取 + 工具调度 |
| [`ecommerce-multi-agent-collaboration.py`](ecommerce-multi-agent-collaboration.py) | 280 | 4 节点直线 | 网关 + 模拟数据库 | 无参数 / `--mock` | 三 agent 串行协作 + 主管合并 |
| [`tool-call-and-output-parsing.py`](tool-call-and-output-parsing.py) | 441 | 3 节点直线 | 网关 + `BaseTool` + pydantic | 无参数 / `--mock` | `BaseTool` 契约、JSON 输出解析容错 |

四份脚本的模型接入口径完全一致（详见 [3.2](#32-环境变量)）：`LLM_API_KEY` 优先、回退 `deepseek_API_KEY`，地址与模型名有内置默认值，`load_dotenv()` 从脚本目录逐级向上找仓库根 `.env`，**没有密钥就自动降级为离线 mock 并打印中文提示，不会崩在 import 或启动阶段**。

---

## 3. 运行准备

### 3.1 依赖

```bash
# 仓库根目录
pip install -r requirements.txt
```

本章四份脚本用到的包：

| 包 | 用到的地方 | 版本（本仓库 `.venv` 实测） |
|---|---|---|
| `langgraph` | 四份都要建图 | 1.2.22 |
| `langchain-openai` | `ChatOpenAI` | 1.8.0 |
| `langchain-core` | `messages` / `ChatPromptTemplate` / `BaseTool` / `JsonOutputParser` | 1.8.1 |
| `pydantic` | 案例四的 `args_schema`（v2 写法） | 随 `langchain-core` 安装 |
| `python-dotenv` | 加载 `.env` | 1.2.4 |

案例四的 `BaseTool` 契约是按 `langchain-core 1.8` 的真实签名写的（`args_schema` + `_run(...)` + `invoke({字段: 值})`），换老版本可能对不上。

### 3.2 环境变量

在仓库根目录的 `.env` 里配置（模板见 [`../.env.example`](../.env.example)）：

| 变量 | 用途 | 默认值 | 谁读 |
|---|---|---|---|
| `LLM_API_KEY` | 网关密钥，**优先级最高** | 无 | 四份脚本 |
| `deepseek_API_KEY` | 回退密钥（与 01 / 02 章同名） | 无 | 四份脚本 |
| `LLM_BASE_URL` | OpenAI 兼容地址 | `https://tokenrhythm.studio/v1` | 四份脚本 |
| `LLM_MODEL` | 模型名 | `deepseek-v4.1-flash-1017` | 四份脚本 |

```ini
# 最小可用配置
LLM_BASE_URL=https://tokenrhythm.studio/v1
LLM_MODEL=deepseek-v4.1-flash-1017
LLM_API_KEY=你的网关密钥
```

优先级写死在这里（四份都一样，案例一见 L54–L60）：

```python
"api_key": os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")
```

### 3.3 运行命令速查

先设编码（Windows 中文控制台必需，否则输出里的 emoji / 中文可能乱码）：

```powershell
$env:PYTHONIOENCODING="utf-8"
```

| 场景 | 命令 | 前置条件 |
|---|---|---|
| 案例一 · 离线 | `python "07多智能体协作与主管模式/supervisor-multi-domain-agent.py" --mock` | 无（不出网） |
| 案例一 · 真调网关 | 去掉 `--mock` | `.env` 有密钥 |
| 案例二 · 离线 | `python "07多智能体协作与主管模式/finance-agent-with-tool-dispatch.py" --mock` | 无 |
| 案例二 · 真调网关 | 去掉 `--mock` | `.env` 有密钥 |
| 案例三 · 离线 | `python "07多智能体协作与主管模式/ecommerce-multi-agent-collaboration.py" --mock` | 无 |
| 案例三 · 真调网关 | 去掉 `--mock` | `.env` 有密钥 |
| 案例四 · 离线 | `python "07多智能体协作与主管模式/tool-call-and-output-parsing.py" --mock` | 无 |
| 案例四 · 真调网关 | 去掉 `--mock` | `.env` 有密钥 |

- 在**仓库根目录**执行最省事，`load_dotenv()` 会自动向上找到根目录的 `.env`。
- 四份脚本都**只往 stdout 打印**，不写任何文件，也不进对话循环——跑完就退出，退出码 0。
- 无密钥时不加 `--mock` 也不会崩：会打印 `⚠️ 未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。` 然后照常跑完。

### 3.4 「messages 条数」这行是防回归的探针

每个用例跑完都会打印一行：

```text
messages 条数：3（三个节点应各 1 条）
```

这是本章特意留的**断言式输出**：教材版在 11 个节点里既用了 `operator.add` 归约器、又把旧消息拼了回去，导致消息成倍增长。现在节点只返回新增消息，条数必须等于节点数。看到 3 变 6、变 12，就是归约器又被重复拼接了。

---

## 4. 案例一：多领域智能体主管

> 文件：[`supervisor-multi-domain-agent.py`](supervisor-multi-domain-agent.py)（305 行）

### 4.1 图结构

```mermaid
flowchart LR
    S([START]) --> C[classifier<br/>分诊：finance/tech/health/unknown]
    C --> D{dispatcher<br/>按 task_type 分发}
    D -->|finance| FA[财务专家]
    D -->|tech| TA[技术专家]
    D -->|health| HA[健康专家]
    D -->|unknown| FB[兜底话术<br/>不调模型]
    FA --> SUM[summarizer<br/>汇总成最终回复]
    TA --> SUM
    HA --> SUM
    FB --> SUM
    SUM --> E([END])
```

图里只有三个节点是**真的**（`classifier`、`dispatcher`、`summarizer`），专家分派是 `dispatcher` 内部的一次字典查表（L223），不是 LangGraph 的条件边——这一点和「主管模式」的常见画法不同，值得注意：**分工是业务语义上的，不必非得画成边**。

### 4.2 状态结构 `SupervisorState`（L82–L87）

| 字段 | 类型 | 谁写 | 含义 |
|---|---|---|---|
| `messages` | `Annotated[list[BaseMessage], operator.add]` | 三个节点各追加 1 条 | 对话轨迹；归约器负责追加，节点**只返回新增消息** |
| `user_query` | `str` | 调用方 | 用户原始问题 |
| `task_type` | `NotRequired[Literal["finance","tech","health","unknown"]]` | `classifier` | 分诊结果，白名单四选一 |
| `agent_response` | `NotRequired[str]` | `dispatcher` | 专业智能体（或兜底）的答复 |
| `final_response` | `NotRequired[str]` | `summarizer` | 面向用户的最终回复 |

两个设计点：

1. **`NotRequired` 代替默认值**。教材版写成 `task_type: Literal[...] = "unknown"`，在 `TypedDict` 里这等于是「声明了一个不存在的默认行为」——`TypedDict` 只是类型标注，运行时不会填默认值，反而误导读者以为字段一定有值。现在用 `NotRequired` 明确表达「节点写入后才存在」。
2. **`Literal` 白名单**。类型层面就把取值限死，配合 [4.3.5](#435-分诊与归一化l176l202) 的运行时归一化，双保险。

### 4.3 逐段精讲

#### 4.3.1 依赖与惰性单例（L27–L74）

| 位置 | 内容 |
|---|---|
| L54–L60 | `resolve_llm_settings()`：密钥优先级 + 默认地址 / 模型名 |
| L63–L74 | `get_llm()`：**惰性单例**，第一次真要调模型时才 `ChatOpenAI(...)` |

惰性单例解决两个问题：① 离线模式下根本不构造客户端（没有密钥也不会抛 `api_key must be set`）；② 四个用例复用同一个客户端，不做无谓的重复初始化。

#### 4.3.2 专业智能体 `SpecialistAgent`（L93–L112）

一个类 + 三份配置，而不是三个几乎一样的类：

| 成员 | 领域 | 角色提示词（在线） | 离线兜底话术 |
|---|---|---|---|
| `FINANCE_AGENT`（L116） | finance | 严谨的个人财务顾问 | 「财务分析结果：{query} - 建议咨询专业财务顾问…」 |
| `TECH_AGENT`（L121） | tech | 资深软件工程师 | 「技术分析结果：{query} - 建议使用最新技术栈…」 |
| `HEALTH_AGENT`（L126） | health | 健康管理师 | 「健康分析结果：{query} - 建议保持规律作息…」 |

`handle()`（L101–L112）在线时**用 f-string 拼提示词**而不是 `ChatPromptTemplate`，因为专家提示词里可能带花括号，模板化反而要转义；离线时直接 `fallback.format(query=query)`。

`AGENTS`（L133–L137）是「任务类型 → 实例」的注册表，**故意不注册 `unknown`**——未知类型在分发节点走兜底分支，从结构上保证「猜不出来就不猜」。

#### 4.3.3 两条提示词（L144–L157）

`CLASSIFY_PROMPT`（L144）要求模型「只返回任务类型名称」；`SUMMARY_PROMPT`（L152）把「用户问题 + 智能体回复」整理成最终回复。两条都是 `ChatPromptTemplate.from_messages`，占位符只有 `{query}` / `{agent_response}`。

#### 4.3.4 离线关键词分诊（L160–L173）

```python
MOCK_KEYWORDS = {
    "finance": ("投资", "年终奖", "理财", "基金", "股票", "财务", "收益", "税务"),
    "tech": ("python", "代码", "性能", "系统", "技术", "开发", "架构", "程序"),
    "health": ("健康", "熬夜", "饮食", "运动", "睡眠", "身体", "作息"),
}
```

`classify_by_rules()`（L167）先把问题转小写（英文关键词不区分大小写），再**按字典顺序**逐个匹配，第一个命中就返回；都不命中返回 `unknown`。顺序是有讲究的：写在前面的类别优先，避免「投资健康」这种跨领域问题被后定义的类别抢走。

#### 4.3.5 分诊与归一化（L176–L202）

`classify_task()`（L176）在线时对模型输出做**三层归一化**：

1. 取 `message.content`，`strip().lower()`；
2. 用四个类别名做**子串**匹配——这样「任务类型：finance」「finance（财务）」都能救回来；
3. 还是不行，再匹配中文别名（财务 / 技术 / 健康）；
4. 最后仍不命中 → `unknown`，**绝不硬猜**。

`summarize_result()`（L196）离线用模板拼接（`已为你整理好建议：{agent_response}`），在线才调 `SUMMARY_PROMPT`。

#### 4.3.6 三个节点（L208–L236）

| 节点 | 行号 | 做什么 | 返回 |
|---|---|---|---|
| `task_classifier_node` | L208–L214 | 调 `classify_task()` | `task_type` + **一条**新消息 |
| `task_dispatcher_node` | L217–L227 | 查 `AGENTS`；`unknown` 直接兜底 | `agent_response` + 一条新消息 |
| `result_summarizer_node` | L230–L236 | 调 `summarize_result()` | `final_response` + 一条新消息 |

三个节点的返回值都是 `"messages": [AIMessage(...)]`——**注意方括号里只有这一条**。教材版写的是 `state["messages"] + [AIMessage(...)]`，配上 `operator.add` 归约器就会指数式翻倍（详见 [9.3](#93-消息翻倍11-处)）。

#### 4.3.7 建图与用例（L242–L278）

```python
graph_builder.add_node("classifier", task_classifier_node)
graph_builder.add_node("dispatcher", task_dispatcher_node)
graph_builder.add_node("summarizer", result_summarizer_node)
graph_builder.set_entry_point("classifier")
graph_builder.add_edge("classifier", "dispatcher")
graph_builder.add_edge("dispatcher", "summarizer")
graph_builder.add_edge("summarizer", END)
```

`TEST_QUERIES`（L259–L264）是教材三个用例 + 一个未知类型边界：「今天有什么好看的电影推荐吗？」——它既不是财务、技术也不是健康，**必须落到 `unknown`**。

#### 4.3.8 入口（L284–L301）

解析 `--mock`、读配置、无密钥自动降级，打印模式行（`在线大模型 deepseek-v4.1-flash-1017` 或 `离线 mock（规则分诊 + 固定话术）`），然后跑全部用例。

### 4.4 实测输出

#### 4.4.1 离线（`--mock`）

```powershell
.venv\Scripts\python.exe "07多智能体协作与主管模式\supervisor-multi-domain-agent.py" --mock
```

```text
============================================================
多领域智能体主管｜模式：离线 mock（规则分诊 + 固定话术）
============================================================

=== 测试1：财务问题 ===
用户问题：我该如何规划我的年终奖投资？
任务类型：finance
最终回复：已为你整理好建议：财务分析结果：我该如何规划我的年终奖投资？ - 建议咨询专业财务顾问，合理规划收支
messages 条数：3（三个节点应各 1 条）

=== 测试2：技术问题 ===
用户问题：Python项目如何进行性能优化？
任务类型：tech
最终回复：已为你整理好建议：技术分析结果：Python项目如何进行性能优化？ - 建议使用最新技术栈，确保系统稳定性和安全性
messages 条数：3（三个节点应各 1 条）

=== 测试3：健康问题 ===
用户问题：长期熬夜对身体有什么危害？
任务类型：health
最终回复：已为你整理好建议：健康分析结果：长期熬夜对身体有什么危害？ - 建议保持规律作息，均衡饮食，适度运动
messages 条数：3（三个节点应各 1 条）

=== 测试4：边界-未知类型 ===
用户问题：今天有什么好看的电影推荐吗？
任务类型：unknown
最终回复：已为你整理好建议：无法识别的任务类型，请提供更具体的问题
messages 条数：3（三个节点应各 1 条）
```

四个用例 `messages` 恒为 3，说明三个节点各只追加一条。

#### 4.4.2 真调网关

```powershell
.venv\Scripts\python.exe "07多智能体协作与主管模式\supervisor-multi-domain-agent.py"
```

```text
多领域智能体主管｜模式：在线大模型 deepseek-v4.1-flash-1017

=== 测试1：财务问题 ===
用户问题：我该如何规划我的年终奖投资？
任务类型：finance
最终回复：年终奖到账后，建议按“先安全、再增值”的顺序来安排，可以分四步：

**1. 先保证安全**
- 补足 3–6 个月生活费的应急金。
……
messages 条数：3（三个节点应各 1 条）

=== 测试4：边界-未知类型 ===
用户问题：今天有什么好看的电影推荐吗？
任务类型：unknown
最终回复：抱歉，我这边暂时没法直接获取“今天”的实时电影排片/片单信息～

为了更准确地推荐，可以告诉我：你喜欢的类型（喜剧/悬疑/爱情/科幻等）、想看院线新片还是流媒体、所在地区，以及有没有想避开的内容。我再帮你缩小范围推荐。
messages 条数：3（三个节点应各 1 条）
```

（长回复用 `……` 截断，下同。）

两个值得看的对比：

- **分诊一致**：四个用例的 `task_type` 与离线完全一样，说明关键词规则和模型判断在这个测试集上结论相同；
- **回复风格不同**：离线是「已为你整理好建议：」+ 固定结论，在线是一条带小标题的完整建议——**汇总节点确实把专家答复改写成了人话**。

### 4.5 这一节真正要记住的

> **主管自己不解决专业问题。** 它只做三件事：分诊（判断类型）、分发（找对专家）、汇总（写成用户能读的话）。专业判断在 `FINANCE_AGENT` / `TECH_AGENT` / `HEALTH_AGENT` 里，未知类型走兜底而不硬猜。

---

## 5. 案例二：专职财务 Agent 的工具调度

> 文件：[`finance-agent-with-tool-dispatch.py`](finance-agent-with-tool-dispatch.py)（266 行）

### 5.1 图结构

```mermaid
flowchart LR
    S([START]) --> F[finance_agent<br/>识别意图 → 抽参 → 调工具]
    F --> E([END])
```

整张图只有一个节点。这不是退化，而是刻意把复杂度收在节点内部：**一个 agent 的核心逻辑就是「听懂 → 抽参 → 调工具 → 说人话」**，这四步用函数表达比用四个节点表达更清楚（真要拆成节点，见 [13](#13-自查清单) 的练习）。

### 5.2 状态结构 `AgentState`（L188–L192）

| 字段 | 类型 | 谁写 | 含义 |
|---|---|---|---|
| `messages` | `Annotated[list[BaseMessage], operator.add]` | 节点追加 1 条 | 轨迹；条数恒为 1 |
| `input_text` | `str` | 调用方 | 用户自然语言 |
| `intent` | `NotRequired[str]` | 节点 | 识别到的意图（`tax_calculation` / `investment_analysis` / `unknown`） |
| `final_answer` | `NotRequired[str]` | 节点 | 工具执行后的回答 |

「只是为了观察中间结果」的字段（比如识别到的意图）本章直接放进状态里（`intent`）：单节点图里没有别的观测手段，而把它写进状态后，打印结果时就能同时看到「决策」和「结论」。

### 5.3 两个本地工具（L78–L98）

工具是**纯函数**，不调模型——这是本节的核心设计。

#### 5.3.1 `calculate_tax`（L78–L88）

简化三档累进，具体口径：

| 月收入区间 | 税额公式 |
|---|---|
| `≤ 5000` | `0`（起征点以内） |
| `(5000, 8000]` | `(income - 5000) × 3%` |
| `(8000, 17000]` | `3000 × 3% + (income - 8000) × 10%` |
| `> 17000` | `3000 × 3% + 9000 × 10% + (income - 17000) × 20%` |

以实测用例 `20000` 为例：`90 + 900 + (3000 × 20% = 600) = 1590` → 输出「应缴个税1590.00元，税后收入18410.00元」。

> ⚠️ **这不是税法口径**，只是教学用的三档累进演示，别拿去报税。真实个税还有专项扣除、累计预扣等一整套规则，代码里在 L79 的 docstring 也写明了这一点。

#### 5.3.2 `analyze_investment`（L91–L98）

按风险等级映射一句示例配置建议：

| 风险等级 | 建议 |
|---|---|
| `低风险` | 货币基金、国债，年化约 2-3% |
| `中风险` | 指数基金、债券基金，年化约 5-8% |
| `高风险` | 股票、股票基金，年化约 8-15%（波动较大） |
| 其他 | `风险等级无效` |

### 5.4 参数抽取（L104–L120）

`extract_amount()`（L104）用一条正则同时兼容**千分位**和**「万」单位**：

```python
match = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(万)?", text)
```

- `20000元` → `20000.0`；
- `10万元` → `100000.0`（`match.group(2)` 命中「万」就 ×10000）；
- `1,200` → `1200.0`（先 `replace(",", "")`）；
- 抽不到 → `0.0`，由调用方给出「请提供具体金额」的引导。

`extract_risk()`（L115）按固定顺序命中「低/中/高风险」三个词，没有就返回空串。

> 这里的设计取舍：**用正则抽参而不是让模型输出参数**。模型只负责判断「这是什么意图」，数字交给确定性的正则——同一个输入永远得到同一个税额，换模型也不影响算出来的钱。

### 5.5 意图识别与调度（L127–L182）

#### 5.5.1 提示词与离线关键词（L127–L147）

`INTENT_PROMPT_TEMPLATE`（L127）把取值限死成三个词；`MOCK_INTENT_KEYWORDS`（L136）的顺序也是有意的——**投资类词排在个税前面**，否则「我的投资收入要不要交个税」会被「税」抢先判成个税。

#### 5.5.2 `classify_intent`（L150–L161）

在线时调一次模型，然后做子串白名单归一化（`"tax_calculation" in raw`），认不出来就 `unknown`。

#### 5.5.3 `dispatch_tool`（L164–L182）

```python
def dispatch_tool(user_input: str) -> tuple[str, str]:
    intent = classify_intent(user_input)
    if intent == "tax_calculation": ...
    if intent == "investment_analysis": ...
    return intent, "无法识别你的需求，请说明是要计算个税还是分析投资建议"
```

返回值是**元组 `(intent, answer)`**，而不是直接返回字符串——这样节点可以把意图也写进状态，观察「决策过程」，而不只是看结果。

三条分支各有兜底：金额缺失、风险等级缺失、意图未知，都给出明确的引导语而不是抛异常。

### 5.6 节点与建图（L195–L214）

`finance_agent_node`（L195）只做三件事：调 `dispatch_tool`、写 `intent` / `final_answer`、追加**一条**消息。

`build_agent_graph()`（L208）三步：绑状态 → `add_node("finance_agent", ...)` → `set_entry_point` + 直连 `END`。

### 5.7 实测输出

#### 5.7.1 离线（`--mock`）

```text
============================================================
财务 Agent 工具调度｜模式：离线 mock（关键词意图识别）
============================================================

=== 测试1：计算个税 ===
用户输入：我的月收入是20000元，请问要交多少个人所得税？
识别意图：tax_calculation
最终回答：收入20000元，应缴个税1590.00元，税后收入18410.00元
messages 条数：1（单节点应为 1 条）

=== 测试2：投资分析 ===
用户输入：我有10万元想投资，风险承受能力是中风险，有什么建议？
识别意图：investment_analysis
最终回答：投资金额100000元，建议配置指数基金、债券基金，年化收益约5-8%
messages 条数：1（单节点应为 1 条）

=== 测试3：边界-未知意图 ===
用户输入：今天上海天气怎么样？
识别意图：unknown
最终回答：无法识别你的需求，请说明是要计算个税还是分析投资建议
messages 条数：1（单节点应为 1 条）
```

#### 5.7.2 真调网关

```text
财务 Agent 工具调度｜模式：在线大模型 deepseek-v4.1-flash-1017

=== 测试1：计算个税 ===
用户输入：我的月收入是20000元，请问要交多少个人所得税？
识别意图：tax_calculation
最终回答：收入20000元，应缴个税1590.00元，税后收入18410.00元
messages 条数：1（单节点应为 1 条）

=== 测试2：投资分析 ===
用户输入：我有10万元想投资，风险承受能力是中风险，有什么建议？
识别意图：investment_analysis
最终回答：投资金额100000元，建议配置指数基金、债券基金，年化收益约5-8%
messages 条数：1（单节点应为 1 条）
```

**在线和离线的数字完全一致**——这正是 5.3 那个设计的意义：模型只决定「走哪条分支」，金额和税额由纯函数算，所以两种模式输出同一个 1590.00。

### 5.8 这一节真正要记住的

> **模型负责理解，代码负责计算。** 把「不可靠的部分」压缩到最小（只判断意图），把「必须确定的部分」放在纯函数里（税率、风险映射），结果就可复现、可测试、可审计。

---

## 6. 案例三：电商客服三 agent 串行协作

> 文件：[`ecommerce-multi-agent-collaboration.py`](ecommerce-multi-agent-collaboration.py)（280 行）

### 6.1 图结构

```mermaid
flowchart LR
    S([START]) --> O[order_agent<br/>查订单]
    O --> P[product_agent<br/>查产品]
    P --> R[refund_agent<br/>判退款]
    R --> M[merge_results<br/>主管合并]
    M --> E([END])
```

**为什么是串行而不是并行？** 因为后一个 agent 依赖前一个的结果：

- 退款怎么处理，取决于订单状态（已发货 → 需退货后退款；待发货 → 可直接退款）；
- 产品信息用来在最终回复里补上型号 / 质保，省得用户再问一轮。

如果三个 agent 并行，`refund_agent` 就拿不到 `order_info`——依赖关系决定了拓扑顺序。

### 6.2 三个无状态 agent（L77–L145）

| 函数 | 行号 | 输入 | 输出 | 依赖 |
|---|---|---|---|---|
| `query_order` | L91–L96 | 用户问题 | 订单 dict 或 `{"error": ...}` | 模拟订单表 `MOCK_ORDERS`（L77） |
| `query_product` | L99–L104 | 用户问题 | 产品 dict 或 `{"error": ...}` | 模拟产品表 `MOCK_PRODUCTS`（L82） |
| `process_refund` | L107–L115 | 订单 dict | 退款结论 dict | 上一步的 `order_info` |
| `merge_results` | L118–L145 | 整个 state | 最终回复文本 | 三份结果（在线才调模型） |

三个 agent 都是**纯函数**（没有 `self`、没有构造 LLM 实例），只有最后合并才需要模型。教材版给每个 agent 都塞了一个 `self.llm` 却从来没调用过，还把 agent 实例化写在节点里——那是纯开销。

订单号抽取用 `re.findall(r"\d{6}", query)`（L93）：匹配**任意位置的 6 位连续数字**，所以「订单123456」和「123456 这个订单」都能命中。

退款规则（L107–L115）是三段式：

| 订单状态 | 退款结论 | 时限 | 条件 |
|---|---|---|---|
| 有 `error` | 无法退款 | — | 原因取自订单错误 |
| `已发货` | 需退货后退款 | 7-15 个工作日 | 商品完好 |
| `待发货` | 可直接退款 | 1-3 个工作日 | 无 |
| 其他 | 无法退款 | — | 订单状态异常 |

### 6.3 状态结构 `CollaborationState`（L151–L158）

| 字段 | 类型 | 谁写 | 含义 |
|---|---|---|---|
| `messages` | `Annotated[list[BaseMessage], operator.add]` | 四个节点各 1 条 | 对话轨迹，实测恒为 4 |
| `user_query` | `str` | 调用方 | 用户问题 |
| `order_info` | `NotRequired[dict]` | `order_agent` | 订单结果 |
| `product_info` | `NotRequired[dict]` | `product_agent` | 产品结果 |
| `refund_info` | `NotRequired[dict]` | `refund_agent` | 退款结论 |
| `collaboration_results` | `Annotated[list[str], operator.add]` | 三个 agent 各追加 1 条 | 每步的一行摘要，供打印 |
| `final_answer` | `NotRequired[str]` | `merge_results` | 最终回复 |

这里有**两个** `operator.add` 归约通道：`messages` 和 `collaboration_results`。它们都要求节点只返回新增项：

```python
"collaboration_results": [content],   # 对；归约器会追加
# "collaboration_results": state["collaboration_results"] + [content]  ← 错，会翻倍
```

### 6.4 四个节点与建图（L164–L221）

| 节点 | 行号 | 做什么 |
|---|---|---|
| `order_agent_node` | L164–L172 | 查订单，写 `order_info` + 一条摘要 |
| `product_agent_node` | L175–L183 | 查产品，写 `product_info` + 一条摘要 |
| `refund_agent_node` | L186–L194 | 读 `state["order_info"]` 判退款 |
| `merge_results_node` | L197–L203 | 调 `merge_results()` 出最终回复 |

建图用 `START` 常量显式声明起点（L216），后面四条固定边一路串到 `END`。

### 6.5 实测输出

#### 6.5.1 离线（`--mock`）

```text
============================================================
电商客服多智能体协作｜模式：离线 mock（模板合并）
============================================================

=== 测试1：教材主用例 ===
用户问题：我的订单123456是智能手机，现在想退款，请问该怎么处理？
各智能体执行结果：
  1. 订单查询结果：{'order_id': '123456', 'status': '已发货', 'product': '智能手机', 'price': 2999}
  2. 产品信息查询结果：{'型号': 'X100', '质保': '1年', '售后': '全国联保'}
  3. 退款处理结果：{'status': '需退货后退款', 'time': '7-15个工作日', 'condition': '商品完好'}
最终整合回复：你的订单 123456（智能手机）当前状态为已发货。退款结论：需退货后退款（预计 7-15个工作日，条件：商品完好）。产品信息：X100，质保 1年，售后 全国联保。
messages 条数：4（四个节点应各 1 条）

=== 测试2：边界-订单不存在 ===
用户问题：我的订单999999想退款，请问怎么处理？
各智能体执行结果：
  1. 订单查询结果：{'error': '订单不存在'}
  2. 产品信息查询结果：{'error': '未识别到产品名称'}
  3. 退款处理结果：{'status': '无法退款', 'reason': '订单不存在'}
最终整合回复：抱歉，订单不存在，请核对订单号后再试。
messages 条数：4（四个节点应各 1 条）
```

#### 6.5.2 真调网关

```text
电商客服多智能体协作｜模式：在线大模型 deepseek-v4.1-flash-1017

=== 测试1：教材主用例 ===
用户问题：我的订单123456是智能手机，现在想退款，请问该怎么处理？
各智能体执行结果：
  1. 订单查询结果：{'order_id': '123456', 'status': '已发货', 'product': '智能手机', 'price': 2999}
  2. 产品信息查询结果：{'型号': 'X100', '质保': '1年', '售后': '全国联保'}
  3. 退款处理结果：{'status': '需退货后退款', 'time': '7-15个工作日', 'condition': '商品完好'}
最终整合回复：订单123456（X100智能手机）目前为“已发货”，退款需先退货后退款。处理方式：

1. 在订单页申请“退货退款”，或联系客服提交退货申请。
2. 按售后提供的退货地址寄回手机，确保商品完好、配件齐全。
……
messages 条数：4（四个节点应各 1 条）

=== 测试2：边界-订单不存在 ===
用户问题：我的订单999999想退款，请问怎么处理？
各智能体执行结果：
  1. 订单查询结果：{'error': '订单不存在'}
  2. 产品信息查询结果：{'error': '未识别到产品名称'}
  3. 退款处理结果：{'status': '无法退款', 'reason': '订单不存在'}
最终整合回复：系统未查询到订单999999，因此无法办理退款。请先核对订单号是否准确；若确认无误，请联系购买渠道客服进一步核实处理。
messages 条数：4（四个节点应各 1 条）
```

对比两种模式：**前面三步的三份结构化结果完全一样**（它们不调模型），差别只在最后的合并——离线是模板拼接，在线是一段分步骤的处理说明。

### 6.6 这一节真正要记住的

> **依赖关系决定拓扑顺序。** 退款依赖订单、合并依赖前三步，所以必须串行。三个 agent 都写成纯函数，才能既在图里跑、又能单独测。

---

## 7. 案例四：工具调用协议与输出解析

> 文件：[`tool-call-and-output-parsing.py`](tool-call-and-output-parsing.py)（441 行）

这一节最长，因为它讲的是**协议**：模型怎么表达「我要用哪个工具、参数是什么」，代码怎么安全地执行并把结果翻译回人话。

### 7.1 图结构

```mermaid
flowchart LR
    S([START]) --> P[tool_call_parser<br/>模型输出 JSON]
    P --> X[tool_execution<br/>查注册表 + invoke]
    X --> O[output_parser<br/>解析 JSON → 人话]
    O --> E([END])
```

三段拆开的好处是**每一段都能单独验证**：

| 段 | 输入 | 输出 | 出错时 |
|---|---|---|---|
| `tool_call_parser` | 用户问题 | `{tool_name, tool_input}` | 返回带 `error` 的字典 |
| `tool_execution` | 工具名 + 入参 | 工具返回的 JSON 文本 | 未知工具 / 执行异常都变成 `{"error": ...}` |
| `output_parser` | 工具名 + JSON 文本 | 一句中文回复 | 解析失败 → `执行失败：…` |

### 7.2 `BaseTool` 契约（L86–L153）

四个要素，缺一个 `invoke` 就会报错：

| 要素 | 本章写法 | 作用 |
|---|---|---|
| `name` | `"WeatherTool"` / `"TranslationTool"` | 模型输出必须与它一致，注册表也靠它对齐 |
| `description` | 一句中文说明 | 给模型看的「工具说明书」 |
| `args_schema` | `WeatherInput` / `TranslationInput`（pydantic v2） | 声明入参结构，有了它才能按字段传参 |
| `_run(...)` | 返回 JSON 字符串 | 真正的执行逻辑 |

入参结构（L86–L95）：

```python
class WeatherInput(BaseModel):
    city: str = Field(description="城市名称，例如 上海")

class TranslationInput(BaseModel):
    input_json: str = Field(description="包含 text 和 target_language 的 JSON 字符串")
```

两个工具（L101–L145）：`WeatherTool` 按城市查模拟天气表（北京/上海/广州/深圳），`TranslationTool` 解析 JSON 入参再查模拟词表（你好/谢谢/再见 × en/fr/ja）。工具**统一返回 JSON 文本**，因为下游 `output_parser` 就是按 JSON 解析的。

注册表（L150–L153）：

```python
TOOLS = {
    "WeatherTool": (WeatherTool(), "city"),
    "TranslationTool": (TranslationTool(), "input_json"),
}
```

名字 → **(工具实例, 该工具唯一的入参字段名)**。执行节点不用 `if/else` 猜参数，直接 `tool.invoke({arg_name: tool_input})`（L340）。

### 7.3 为什么不能 `.strip("```")`（L159–L169）

教材版的清理逻辑是：

```python
llm_output.strip().strip("```").strip("json")
```

`str.strip(chars)` 的参数是**字符集**，不是子串：它会从两端不断剥掉 `` ` ``、`j`、`s`、`o`、`n` 这些字符。于是 `{"tool_name": "WeatherTool", ...}` 结尾的 `n`、甚至正文开头的 `j` 都可能被吃掉，JSON 直接坏掉。

正确做法是正则抽代码块（L166）：

```python
fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
if fence:
    return fence.group(1).strip()
return cleaned
```

`DOTALL` 让 `.` 能匹配换行（模型经常多行输出），`IGNORECASE` 容忍 `JSON` / `Json`；**没有代码块就原样返回**，不强拆。

### 7.4 提示词用 `json.dumps` 生成示例（L172–L194）

教材手写示例 JSON，靠一层层反斜杠转义，非常容易错。本章改成：

```python
example_weather = json.dumps({"tool_name": "WeatherTool", "tool_input": "北京"}, ensure_ascii=False)
translation_input = json.dumps({"text": "你好", "target_language": "fr"}, ensure_ascii=False)
example_translate = json.dumps({"tool_name": "TranslationTool", "tool_input": translation_input}, ensure_ascii=False)
```

用代码生成「正确的 JSON 长什么样」，顺带解决了两件事：转义不会再错；改示例不用数反斜杠。

提示词里还有一条关键约束（L189）：**「如果用户查询与这两个工具都无关，tool_name 和 tool_input 都输出空字符串」**——这就是「订机票」这类越界问题不进工具分支的第一道闸。

### 7.5 解析器 `ToolCallParser`（L197–L221）

```python
message = get_llm().invoke(build_tool_call_prompt(query))
raw = message.content
cleaned = strip_code_fence(raw)
parsed = self.parser.parse(cleaned)       # JsonOutputParser
tool_name = parsed.get("tool_name") or ""
tool_input = parsed.get("tool_input")
if tool_input is None:
    tool_input = ""
elif not isinstance(tool_input, str):
    tool_input = json.dumps(tool_input, ensure_ascii=False)
```

三个容错点：

1. **`or ""`**：模型偶尔返回 `null`，`parsed.get("tool_name")` 拿到 `None`，`None or ""` 归一成空串；
2. **`tool_input` 为 `None` 时归一成空串**，避免往下传字面量 `"None"`；
3. **入参不是字符串时（对象/数组）转成 JSON 文本**——注册表约定下游只处理字符串。

解析失败（`OutputParserException` / `JSONDecodeError`）返回带 `error` 的字典，交给节点决定怎么展示，而不是让整个图崩掉。

### 7.6 离线规则解析（L223–L237）

`--mock` 时不调模型，走规则：

- 含「天气」→ `WeatherTool`，城市名在四个候选里找，找不到默认「北京」；
- 含「翻译」→ `TranslationTool`，从引号里取待译文本，从「日语/日文/法语/英文/英语」映射目标语言代码（`ja` / `fr` / `en`）；
- 都不是 → 空工具名，交给执行节点兜底。

### 7.7 输出解析器 `OutputParser`（L243–L298）

`parse_tool_output()`（L246）先 `json.loads`，再按工具名分支：天气 → `_parse_weather_output`，翻译 → `_parse_translation_output`，其余 → 未知。

这里修掉了教材的一个 `KeyError`：教材的 `format_response` 直接写 `parsed_output["type"]`，如果传进来的是只有 `error` 键的字典（未知工具的错误就是这样），就会 `KeyError: 'type'`。

本章的写法（L285–L298）：

```python
if parsed_output.get("error"):          # 先处理错误分支
    return f"执行失败：{parsed_output['error']}"
output_type = parsed_output.get("type", "unknown")   # 不能直接 ["type"]
```

配合 `parse_tool_output` 里「未知工具且带 error → `{"type": "unknown", "error": ...}`」的补分支（L256–L257），错误信息能被完整地带到最终回复。

### 7.8 三个节点（L314–L358）

| 节点 | 行号 | 做什么 | 容错 |
|---|---|---|---|
| `tool_call_parser_node` | L314–L326 | 解析出工具名/入参 | 解析失败也把 `error` 拼进消息 |
| `tool_execution_node` | L329–L346 | 查表 + `invoke` | **大小写容错**；未知工具、执行异常都变 JSON 错误 |
| `output_parser_node` | L349–L358 | 解析输出并生成回复 | 解析失败 → `执行失败：…` |

大小写容错（L334）：

```python
resolved_name = next((name for name in TOOLS if name.lower() == tool_name.strip().lower()), "")
```

模型偶尔把 `WeatherTool` 写成 `weathertool`，这一步把它救回来；救不回来就得到 `{"error": "未知工具：XXX"}`。

调用方式是 `tool.invoke({arg_name: tool_input})`（L340）——**按字段名传字典**，这是当前 `langchain-core` 的 `BaseTool` 契约。教材那种「传 JSON 字符串 + `except AttributeError` 回退 `run`」的写法已经不需要了（字符串入参在实测里也能进，但那要靠兜底，不是契约）。

### 7.9 协议边界自检（L406–L414）

用例 1–3 要经过模型（或离线规则），结论会随模型波动。所以额外加了一条**不经过模型**的确定性自检：

```python
state = {"user_query": "(手工构造)", "messages": [], "tool_name": "FlightTool", "tool_input": "北京"}
executed = tool_execution_node(state)
parsed = output_parser_node({**state, **executed})
```

手工塞一个不在注册表里的工具名，稳定命中「未知工具」分支，再验证错误能被 `output_parser` 格式化。这条用例保证：**协议层的错误路径永远有人测**。

### 7.10 状态与建图（L304–L374）

| 字段 | 类型 | 谁写 |
|---|---|---|
| `messages` | `Annotated[list[BaseMessage], operator.add]` | 三节点各 1 条（实测恒为 3） |
| `user_query` | `str` | 调用方 |
| `tool_name` / `tool_input` | `NotRequired[str]` | `tool_call_parser` |
| `tool_output` | `NotRequired[str]` | `tool_execution` |
| `parsed_output` | `NotRequired[dict[str, Any]]` | `output_parser` |
| `final_response` | `NotRequired[str]` | `output_parser` |

建图三步串行（L364–L374）：`tool_call_parser` → `tool_execution` → `output_parser` → `END`。

### 7.11 实测输出

#### 7.11.1 离线（`--mock`）

```text
============================================================
工具调用与输出解析｜模式：离线 mock（规则解析工具调用）
============================================================

=== 测试1：天气查询 ===
用户问题：查询上海的天气
工具名称：WeatherTool
工具输入：上海
工具输出：{"temperature": "8℃", "condition": "多云", "wind": "2级"}
解析结果：{'type': 'weather', 'temperature': '8℃', 'condition': '多云', 'wind': '2级', 'error': ''}
最终回复：天气信息：温度8℃，多云，风力2级
messages 条数：3（三个节点应各 1 条）

=== 测试2：翻译 ===
用户问题：把'谢谢'翻译成日语
工具名称：TranslationTool
工具输入：{"text": "谢谢", "target_language": "ja"}
工具输出：{"original_text": "谢谢", "target_language": "ja", "translated_text": "ありがとう"}
解析结果：{'type': 'translation', 'original': '谢谢', 'target_lang': 'ja', 'translated': 'ありがとう', 'error': ''}
最终回复：翻译结果：谢谢 → ありがとう（ja）
messages 条数：3（三个节点应各 1 条）

=== 测试3：边界-未知工具 ===
用户问题：帮我订一张明天去北京的机票
工具名称：（空）
工具输入：（空）
工具输出：{"error": "未知工具：（空）"}
解析结果：{'type': 'unknown', 'error': '未知工具：（空）'}
最终回复：执行失败：未知工具：（空）
messages 条数：3（三个节点应各 1 条）

=== 测试4：协议边界自检（不经过模型）===
工具名称：FlightTool（手工构造，不在注册表）
工具输出：{"error": "未知工具：FlightTool"}
最终回复：执行失败：未知工具：FlightTool
```

#### 7.11.2 真调网关

```text
工具调用与输出解析｜模式：在线大模型 deepseek-v4.1-flash-1017

=== 测试1：天气查询 ===
用户问题：查询上海的天气
工具名称：WeatherTool
工具输入：上海
工具输出：{"temperature": "8℃", "condition": "多云", "wind": "2级"}
解析结果：{'type': 'weather', 'temperature': '8℃', 'condition': '多云', 'wind': '2级', 'error': ''}
最终回复：天气信息：温度8℃，多云，风力2级
messages 条数：3（三个节点应各 1 条）

=== 测试2：翻译 ===
用户问题：把'谢谢'翻译成日语
工具名称：TranslationTool
工具输入：{"text": "谢谢", "target_language": "ja"}
工具输出：{"original_text": "谢谢", "target_language": "ja", "translated_text": "ありがとう"}
解析结果：{'type': 'translation', 'original': '谢谢', 'target_lang': 'ja', 'translated': 'ありがとう', 'error': ''}
最终回复：翻译结果：谢谢 → ありがとう（ja）
messages 条数：3（三个节点应各 1 条）

=== 测试3：边界-未知工具 ===
用户问题：帮我订一张明天去北京的机票
工具名称：（空）
工具输入：（空）
工具输出：{"error": "未知工具：（空）"}
解析结果：{'type': 'unknown', 'error': '未知工具：（空）'}
最终回复：执行失败：未知工具：（空）
messages 条数：3（三个节点应各 1 条）

=== 测试4：协议边界自检（不经过模型）===
工具名称：FlightTool（手工构造，不在注册表）
工具输出：{"error": "未知工具：FlightTool"}
最终回复：执行失败：未知工具：FlightTool
```

在线模式下模型输出的是 JSON，`strip_code_fence` 和 `JsonOutputParser` 把它转成结构化调用，最终打印的每一行都和离线一致——**协议稳定时，换解析来源（模型 / 规则）不改变下游行为**。

### 7.12 这一节真正要记住的

> **工具调用是一份协议，不是一次「让模型自由发挥」。** 模型只负责产出 `{tool_name, tool_input}`；执行靠注册表和 `BaseTool.invoke`；结果解析必须容错（空串、`null`、非字符串、未知工具、坏 JSON）。

---

## 8. 运行产物

本章四份脚本**只往 stdout 打印，不写任何文件**：没有检查点、没有日志、没有中间 JSON。所以跑完之后，目录里除了源码和 `__pycache__/` 不会有新东西。

章节目录下的 [`.gitignore`](.gitignore) 全文只有 5 行：

```gitignore
# 07 章运行产物：探针脚本、调试日志都不入库
.artifacts/

# 字节码缓存
__pycache__/
```

| 路径 | 说明 |
|---|---|
| `.artifacts/` | 本章留空的产物占位目录，与 06 章口径一致（将来加持久化演示时直接用） |
| `__pycache__/` | 跑脚本时 Python 自动生成的字节码缓存，不入库 |

两个都被排除，`git status` 保持干净。想复现实测，直接重跑命令即可，不需要清任何状态——这本身也是「无状态」设计的好处。

---

## 9. 与教材第 8 章的差异

本章四份脚本改造自 `LangGraph-Dev-AI-Agent-Code/第8章/` 的四份教材代码（共 834 行）。教材代码能跑通，但踩了一串坑；下表逐条对应，每条都写清「改了什么、为什么」。

### 9.1 `Tongyi` → `ChatOpenAI`

| 项 | 教材版 | 本章 |
|---|---|---|
| 客户端 | `langchain_community.llms.Tongyi` | `langchain_openai.ChatOpenAI` |
| 出现次数 | 4 个 import + 8 处实例化 = **12 处** | 0 处 |
| 密钥 | `DASHSCOPE_API_KEY`，共 **13 处** | 0 处；统一 `LLM_API_KEY` > `deepseek_API_KEY` |
| 地址 / 模型 | 写死 DashScope / `qwen-turbo` | `LLM_BASE_URL` / `LLM_MODEL`，有默认值 |
| 温度 | 每个类各写一遍 | 每份脚本一个惰性单例，温度按任务定（分诊 0.2 / 意图 0.1 / 合并 0.3 / 工具 0.0） |

**为什么改**：整个仓库统一走 OpenAI 兼容网关（01–06 章都是），留一套 DashScope 意味着多一份依赖、多一组 `.env` 变量，还会让读者误以为「换模型要改代码」。现在换模型只改 `.env`。

顺带解决了一个真问题：教材把 `Tongyi` 实例化写进了 `AgentSupervisor.__init__`、`dispatch_tool()` 等**每次运行都会走到的地方**，而本章统一成模块级 `get_llm()` 惰性单例——离线模式完全不构造客户端，在线模式一个进程只建一个。

### 9.2 TypedDict 里写默认值 → `NotRequired`

| 项 | 教材版 | 本章 |
|---|---|---|
| 写法 | `task_type: Literal[...] = "unknown"`、`final_answer: str = ""` | `task_type: NotRequired[Literal[...]]`、`final_answer: NotRequired[str]` |
| 涉及 | 四份脚本的**所有**状态类 | 四份全部改完 |

**为什么改**：`TypedDict` 只是类型标注，**运行时不会填默认值**。写 `= ""` 会让人误以为字段「一定有值」，而实际首次 `invoke` 时它压根不存在——`state["final_answer"]` 照样 `KeyError`。`NotRequired` 才是准确表达：「这个键可能还没被节点写入」。

### 9.3 消息翻倍（11 处）

教材在四份脚本里都写了：

```python
messages: Annotated[Sequence[...], operator.add]     # 通道负责追加
...
return {"messages": state["messages"] + [AIMessage(...)]}   # 节点又拼了一遍
```

`operator.add` 归约器已经把**返回值**追加到旧列表上，节点再拼一次旧消息，就会一步变两步、两步变四步。教材里的分布是 **11 处**：

| 文件 | 教材原稿位置 | 处数 |
|---|---|---|
| 主管 | L108、L117、L130 | 3 |
| 财务 | L110 | 1 |
| 电商 | L134、L144、L154、L163 | 4 |
| 工具 | L195、L221、L233 | 3 |

本章的改法：**节点只返回新增消息**，例如主管的 L213：

```python
"messages": [AIMessage(content=f"任务分类结果：{task_type}")],   # 只追加这一条
```

并且把 `messages 条数` 打进每条用例的输出（[3.4](#34-messages-条数这行是防回归的探针)），一旦回归立刻能看见：主管 3、财务 1、电商 4、工具 3。

### 9.4 `.strip("```").strip("json")` → 正则抽代码块

教材原稿在工具脚本 L118：

```python
clean_output = llm_output.strip().strip("```").strip("json")
```

`str.strip(chars)` 是**按字符集**剥离，`j` / `s` / `o` / `n` 都会被吃，JSON 正文可能被削掉首尾字符。本章改成 `strip_code_fence()`（L159），用 `re.search(r"```(?:json)?\s*(.*?)```", ..., re.DOTALL|re.IGNORECASE)` 只剥真正的代码块标记，没有标记就原样返回。

**为什么改**：这不是「风格问题」，而是**会静默毁数据的 bug**——坏了以后表现为 `parse 失败`，但根因很难想到是 `strip` 干的。

### 9.5 `parsed_output["type"]` 的 `KeyError`

教材 `format_response` 直接下标取 `type`（工具脚本 L179 / L181）。当传入的是「只有 `error` 键」的字典（未知工具的错误就是这种形态），直接 `KeyError`。

本章（L285–L298）：先判 `error`，再用 `.get("type", "unknown")` 取类型，未知类型原样展示；同时在 `parse_tool_output`（L256–L257）里给「未知工具 + error」补了显式的 `{"type": "unknown", "error": ...}` 分支。

### 9.6 三个 agent 每次新建 + `self.llm` 从没用过

教材电商脚本里，`OrderAgent` / `ProductAgent` / `RefundAgent` 的 `__init__` 各建了一个 `Tongyi`（L33 / L59 / L86），但**三个类里没有一处调用 `self.llm`**——纯开销；而每个节点里又 `OrderAgent()` 重新 new 一次（L129 / L139 / L149），`CollaborationSupervisor()` 也是（L159）。

本章：三个 agent 改成**无状态纯函数**（`query_order` L91、`query_product` L99、`process_refund` L107），没有 `self`、不构造任何客户端；只有 `merge_results`（L118）需要模型，且走 `get_llm()` 单例。

**为什么改**：① 纯函数能单独测；② 省掉每次调用都建客户端的开销；③ 「agent 需要模型」这个假设本身就是错的，这三个 agent 查的是本地字典。

### 9.7 `dispatch_tool` 每次新建 LLM → 惰性单例

教材财务脚本的 `dispatch_tool()` 在**函数体内** `Tongyi(...)`（L46），每次调度都新建一次客户端。本章改成 `get_llm()`（L61）惰性单例：第一次需要时才创建，之后复用。

### 9.8 `BaseTool._run` 契约

| 项 | 教材版 | 本章 |
|---|---|---|
| 入参声明 | 无 `args_schema`，靠 `_run(self, input_json: str)` 猜 | pydantic v2 的 `WeatherInput` / `TranslationInput`（L86–L95）显式声明 |
| 调用方式 | `tool.invoke(tool_input)` 传裸字符串，失败就 `except AttributeError` 回退 `run()` | `tool.invoke({arg_name: tool_input})`（L340），按字段传字典 |
| 失败处理 | 靠异常类型兜底蒙过去 | 未知工具 / 执行异常都转成 `{"error": ...}` JSON |

**为什么改**：`except AttributeError` 那种写法等于「先猜，猜错再换一个」，把契约问题藏成了运行时兜底。声明 `args_schema` + 按字段传参是当前 `langchain-core` 的正式契约，`invoke` 不做异常吞并。

> 实测备注：传裸字符串在当前版本**也能进**（`WeatherTool` / `TranslationTool` 都不需要 `AttributeError` 兜底），但那是实现细节，不是接口约定；本章仍按 `args_schema` + 字典传参写，换版本不会碎。

### 9.9 其他改进

| 项 | 教材版 | 本章 |
|---|---|---|
| 离线模式 | 无，没 key 直接打印警告退出 | 四份都有 `--mock`，无 key 自动降级并打印中文提示 |
| 回归防护 | 无 | 每条用例打印 `messages 条数`，翻倍立刻暴露 |
| 边界用例 | 只有happy path | 补「未知任务类型」「未知订单号」「未知工具名」，外加一条**不经过模型**的协议自检（L406） |
| 工具名容错 | 无 | 大小写不敏感匹配（L334）+ `null` 归一化（L214–L219） |
| 个税公式 | 简化三档，未说明 | 保留同一公式，**docstring 注明「不是真实税法口径」**（L79） |
| 提示词转义 | 手写 JSON 示例，层层反斜杠 | `json.dumps` 生成示例（L174–L182），不会转义错 |
| 结构化校验 | 无 | `Literal` 白名单 + 运行时归一化双保险（主管 L85 / L176） |

---

## 10. 密钥与安全提醒

- 教材 `第8章/.env` 里有**真实密钥**，本章目录**不收录** `.env`；`load_dotenv()` 只会向上找到仓库根目录的 `.env`。
- 四份脚本里**没有任何硬编码密钥**，全部走 `os.getenv(...)`。
- 本文所有实测输出均已脱敏：只保留模式行、任务类型、工具名与结果，**不含密钥、请求头、连接串**。
- 提交前自查：

  ```bash
  git status --short
  git diff --cached | grep -nE 'sk-[A-Za-z0-9_-]{16,}|ark-[a-f0-9]{8}-|LTAI|tvly-|lsv2_|gho_'
  ```

- 若有脚本要把提示词、完整响应打日志，**先在本地脱敏再贴**——模型响应里可能回显 `.env` 的内容（提示词注入）。

---

## 11. 已知限制与未验证项

### 11.1 真实模型对越界问题偶尔仍会「猜」工具

案例四的第三道闸是提示词（L189：「都无关就输出空工具名」）。但提示词不是强制约束：**首次实测时模型把「帮我订一张明天去北京的机票」判成了 `WeatherTool`**。之后收紧了提示词措辞，本次复跑该用例已正确返回空工具名、走「未知工具：（空）」分支。

结论：**这类判断不能只靠提示词**。本章的对策是加一条不经过模型的确定性自检（L406–L414），保证「未知工具」这条协议路径永远有人测；但在真实业务里，涉及钱和外部动作的调用，仍应在执行前加一层校验（工具白名单 + 参数范围），而不是信任模型的自律。

### 11.2 `unknown` 任务仍然会调一次模型

主管图是固定三节点：`classifier → dispatcher → summarizer`。分诊为 `unknown` 时，`dispatcher` 直接给兜底话术（**不调模型**），但流程仍会走进 `summarizer`，在线模式下**再调一次模型**把兜底话术改写成更自然的回复。

也就是说：`unknown` 路径省掉了「专业分析」那一次调用，但没省掉「汇总」那一次。要彻底省掉，可以在 `dispatcher` 后加条件边直接去 `END`——代价是图里要多一个分支，本章为了保持「主管三步」的教学清晰度没这么做。

### 11.3 模拟数据只够演示

- 电商案例的 `MOCK_ORDERS` / `MOCK_PRODUCTS`（L77–L85）只有 2 条记录，退款规则也只有「已发货 / 待发货」两种状态；
- 工具案例的天气表只有 4 个城市，翻译词表只有 3 个词 × 3 种语言；
- 财务案例的税率是**教学用的三档简化**，`analyze_investment` 的收益区间是示例文案。

这些都不影响「协作模式 / 工具协议」的教学结论，但**不能当成业务实现**。接真实系统时，替换的是数据源（DAO / 远程接口），图结构不用动。

### 11.4 工具注册表假设「单字段入参」

`TOOLS`（L150–L153）把每个工具的入参存成一个字段名（`city` / `input_json`），执行节点按 `{arg_name: value}` 传参。这对本章两个工具成立，但**多字段工具需要扩展**：要么把注册表改成「名字 → (实例, 字段列表)」，要么统一从 `args_schema.model_fields` 里推导。本章为了把协议讲清楚，保留了这个简化。

### 11.5 没有能力做「多轮协作」

四份脚本都是一次 `invoke` 跑完就结束：没有 `checkpointer`、没有 `thread_id`、没有多轮记忆。要让多个 agent 来回讨论几轮再收尾，需要把 06 章的检查点能力和本章的角色分工组合起来——那是下一步的练习，不是本章已实现的功能。

---

## 12. 常见问题

| 问题 | 排查方向 |
|---|---|
| `api_key must be set` / `AuthenticationError` | `.env` 没配、变量名写错（`deepseek_API_KEY` 是小写 `deepseek`）、或不在仓库根目录运行 |
| 不加 `--mock` 却输出「离线 mock」 | 没读到密钥，触发了自动降级——看它的提示，确认 `.env` 位置和变量名 |
| 分诊结果老是 `unknown` | 在线时模型可能在解释而不是输出类别；看 `classify_task` 的归一化（L176–L193），可临时调低温度 |
| `messages 条数` 变成 6 / 12 | 节点又把 `state["messages"]` 拼回去了；检查返回值是否只含新增消息 |
| 工具报 `未知工具：XXX` | 模型给的工具名不在 `TOOLS` 里（或为空）；先看 `tool_name` 那一行打印 |
| `JsonOutputParser` 解析失败 | 模型输出不是纯 JSON；`strip_code_fence`（L159）只处理代码块包裹，其余要看原始输出 |
| `ValidationError: args_schema` | `_run` 的形参名必须和 `args_schema` 的字段名一致（`city` / `input_json`） |
| `tool.invoke` 报缺少参数 | 本章约定按字段传字典 `invoke({arg_name: value})`；传裸字符串属于实现细节 |
| 中文 / emoji 乱码 | 先 `$env:PYTHONIOENCODING="utf-8"`（或 `chcp 65001`） |
| 想接真实数据库 / API | 替换 `query_order`、`query_product`、`WeatherTool._run` 的实现即可，图结构不用改 |

---

## 13. 自查清单

读完 / 跑完这一章，应该能回答：

- [ ] 04 章的「多智能体流水线」和本章的「主管模式」差在哪？谁决定下一步？
- [ ] 主管模式里，为什么 `unknown` 必须走兜底而不是「让模型猜一个最接近的」？
- [ ] 教材的 `messages` 翻倍是怎么产生的？为什么「节点只返回新增消息」就修好了？
- [ ] `TypedDict` 里写 `= "unknown"` 为什么是错的？`NotRequired` 表达了什么？
- [ ] 案例二里，为什么让模型只判断意图、金额交给正则？这样换来什么？
- [ ] 电商案例为什么必须串行？如果并行会缺什么？
- [ ] `operator.add` 归约器要求节点返回什么形态的 messages？
- [ ] `BaseTool` 要写哪四个要素？为什么 `args_schema` 不能省？
- [ ] `.strip("```")` 到底错在哪？换成什么才对？
- [ ] `format_response` 只拿到 `{"error": ...}` 时，怎么避免 `KeyError`？
- [ ] 为什么协议层要加一条「不经过模型」的自检用例？
- [ ] 如果要把本章的协作图变成需要多轮讨论的图，应该从 06 章借什么？

---

> 相关文档：仓库根目录 [`README.md`](../README.md) ｜ 工作流形态与条件路由 [`04智能体工作流/智能体工作流代码详解.md`](../04智能体工作流/智能体工作流代码详解.md) ｜ 工具与外部世界 [`05数据库与多工具协作/`](../05数据库与多工具协作/) ｜ 状态持久化与断点续跑 [`06状态持久化与断点续跑/README.md`](../06状态持久化与断点续跑/README.md)
>
> 四份脚本与本文件同目录，本章不引入任何图片素材：四张图都是 mermaid 源码（[4.1](#41-图结构)、[5.1](#51-图结构)、[6.1](#61-图结构)、[7.1](#71-图结构)），直接在 GitHub / VSCode 预览即可。
