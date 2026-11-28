# 05 数据库与多工具协作 —— 教材第 6 章原版代码（逐行注释）

> 本目录收录教材第 6 章的 **3 个脚本**，保持**原文件名与原业务逻辑**；模型接入已改为项目统一网关（差异见第 10 节），其余只补逐行中文注释。
>
> 定位：**工具调用 + 数据库问答**。04 章讲的是「图怎么连」（线性 / 条件路由 / 多智能体），05 章讲的是「节点怎么调用外部世界」—— 天气 API、股票行情、计算器、MySQL。

---

## 目录

- [1. 本章定位：从「编排流程」到「调用工具」](#1-本章定位从编排流程到调用工具)
- [2. 文件清单：文件名 → 主题](#2-文件清单文件名--主题)
- [3. 三个脚本分别做什么](#3-三个脚本分别做什么)
- [4. 工具清单](#4-工具清单)
- [5. 运行前置条件](#5-运行前置条件)
- [6. 验证状态：逐脚本说明](#6-验证状态逐脚本说明)
- [7. 未收录的 `testdb.py`](#7-未收录的-testdbpy)
- [8. 安全提醒（跑之前必读）](#8-安全提醒跑之前必读)
- [9. 已知的保真问题](#9-已知的保真问题)
- [10. 与原书的差异：网关接入 + 去掉 key 打印](#10-与原书的差异网关接入--去掉-key-打印)
- [11. 与 04 章的区别](#11-与-04-章的区别)
- [12. 常见问题](#12-常见问题)
- [13. 延伸阅读](#13-延伸阅读)

---

## 1. 本章定位：从「编排流程」到「调用工具」

04 章的三个脚本回答的是「多个步骤/角色怎么按图流转」；05 章回答的是「**一个节点内部怎么真正把事做成**」：

| 维度 | 04 章 | 05 章（本章） |
|---|---|---|
| 关键词 | 工作流编排 | 工具调用、数据库问答 |
| 节点里干什么 | 调模型、拼报告、造数据 | 打外部 API、执行 SQL、跑计算器 |
| 典型难点 | 路由、循环、状态合并 | 密钥配置、外部服务容错、SQL 安全 |
| 与 03 章的关系 | 03 是 RAG（检索知识），04/05 都不依赖向量库 | 05 的数据库问答是「结构化数据检索」，与 RAG 互补 |

一句话：**04 学「图」，05 学「工具」**。三份脚本都不是多智能体协作，而是单节点 + 工具调用的三种写法。

三份脚本的形态对比（概括图）：

```mermaid
flowchart LR
    subgraph W[天气问答：3 节点链 + 2 次模型调用]
        W1[parse_request<br/>LLM 解析城市] --> W2[weather_tool<br/>查 OpenWeather] --> W3[format_response<br/>LLM 组织回复]
    end
    subgraph M[多工具协同：规则解析 + 条件分发]
        M1[local_parse<br/>正则拆意图] --> M2{有 tool_calls?}
        M2 -->|tool| M3[tool_execution<br/>天气 / 股票 / 计算器]
        M2 -->|format| M4[result_format]
        M3 --> M4
    end
    subgraph S[NL2SQL：固定三步 + 两段式 SQL]
        S1[sql_planner<br/>LLM 出工具调用] --> S2[sql_executor<br/>describe → LLM 生成 SQL → 查询] --> S3[result_formatter<br/>LLM 转自然语言]
    end
    classDef llm fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    classDef local fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef ext fill:#fff3e0,stroke:#ef6c00,color:#e65100
    classDef cond fill:#fffde7,stroke:#f9a825,color:#f57f17
    classDef term fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
    class W1,W3,S1,S3 llm
    class M1,M4 local
    class W2,M3,S2 ext
    class M2 cond
```

> **图例**（下面三张分图沿用同一套配色）：蓝＝模型调用；绿＝本地函数 / 规则；橙＝外部 API 或数据库；黄＝条件判断；紫＝开始 / 结束。图中 `START` / `END` 在 `draw_mermaid()` 导出文本里显示为 `__start__` / `__end__`。

三张分图都从代码真实导出（`graph.get_graph().draw_mermaid()`）后整理，节点名与边同源码一致。

---

## 2. 文件清单：文件名 → 主题

| 文件名 | 源行数 | 现版行数 | 主题 | 核心机制 | 外部依赖 | 入口 |
|---|---|---|---|---|---|---|
| [`weather_query_deepseek.py`](weather_query_deepseek.py) | 189 | 352 | 城市天气问答 | 3 节点固定边：解析请求 → 查天气 → 组织回复；每次问答 2 次模型调用 | OpenWeather（地理编码 + 实时天气）、项目统一网关 | `main()` 交互，`exit` 退出 |
| [`LangGraph_Multi-tool_Collaborative_AI_Assistant.py`](LangGraph_Multi-tool_Collaborative_AI_Assistant.py) | 415 | 720 | 天气 / 股票 / 计算器三工具协同 | 正则解析 → 条件边分流 → `ToolMessage` → 格式化；**全程不调模型** | 高德天气、新浪财经（行情接口免 key） | `__main__` 交互，`exit` 退出 |
| [`LangGraph_database_connection_and_operation.py`](LangGraph_database_connection_and_operation.py) | 592 | 511 | NL2SQL 数据库问答 | 3 节点固定边：规划 → 执行 → 格式化；`@tool` 三件套 + SQL 白名单 | 本地 MySQL `test_db.users`、项目统一网关 | `__main__`：先跑 2 条测试查询再进交互 |

> 源行数合计 **1196 行**。定稿版 **352 / 720 / 511 行**（合计 1583）：天气与多工具是纯加注释，行数增加；NL2SQL 因为删掉了 Qwen 双导入和自定义 `ChatQwen` 类、做了网关改造，592 → 511。

---

## 3. 三个脚本分别做什么

### 3.1 `weather_query_deepseek.py`：天气问答

```mermaid
flowchart TD
    START([START]) --> P[parse_request<br/>LLM 解析城市]
    P --> W[weather_tool<br/>本地函数 → OpenWeather]
    W --> F[format_response<br/>LLM 组织回复]
    F --> END([END])
    classDef llm fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    classDef ext fill:#fff3e0,stroke:#ef6c00,color:#e65100
    classDef term fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
    class P,F llm
    class W ext
    class START,END term
```

流程：`parse_request` 把用户原话交给模型，只让它吐城市名（`需要追问城市` / `非天气问题` 也是合法输出）；`weather_tool` 用 `get_weather()` 先做地理编码预校验、再查实时天气；`format_response` 把结构化数据交给模型写成自然语言。**两次模型调用、一次外部 API 往返，三节点固定串联，没有分支。**

- **两个模型调用点**：解析节点让模型只吐出城市名（还处理「没给城市」「不是天气问题」两种情况）；格式化节点把结构化天气数据改写成带 emoji 的回复。
- **城市解析的兜底**：内置 8 个高频城市的中文 → 英文映射，先做 OpenWeather 地理编码预校验，失败再用中文原文重试一次，避免中文城市名直接查天气失败。
- **模型接入**：改走项目统一网关（`LLM_BASE_URL` / `LLM_MODEL`），密钥优先 `LLM_API_KEY`、回退 `deepseek_API_KEY`；不再硬编码百炼端点，差异见第 10 节。
- **容错**：天气 API 的 401 / 429 / 超时分别有专门文案；网关 key 缺失时返回错误串而不是抛异常。
- 图是**固定边**的三节点直线，没有条件边。

源码结构总览（定稿版 352 行）：

| 行号 | 段落 | 作用 |
|---|---|---|
| [L29](weather_query_deepseek.py#L29) | 状态 `WeatherState` | `messages` / `weather_data` / `error` 三个字段 |
| [L39](weather_query_deepseek.py#L39) | 加载 `.env` | `load_dotenv()` |
| [L42–L52](weather_query_deepseek.py#L42) | 环境配置 | 网关密钥（`LLM_API_KEY` → `deepseek_API_KEY`）、网关地址、模型名、天气端点 |
| [L42–L46](weather_query_deepseek.py#L42) | 网关接入 | 地址/模型可用 `DEEPSEEK_API_URL` / `DEEPSEEK_MODEL` 覆盖，最后落到 `LLM_BASE_URL` / `LLM_MODEL` 或项目默认值 |
| [L52](weather_query_deepseek.py#L52) | 地理编码端点 | 注意写的是 `http://`（见第 9 节） |
| [L58](weather_query_deepseek.py#L58) | 中英文城市映射 | 8 个高频城市，避免模型拼音/英文解析失败 |
| [L68](weather_query_deepseek.py#L68) | `call_deepseek()` | OpenAI 兼容请求 + 超时/HTTP 错误文案 |
| [L108](weather_query_deepseek.py#L108) | `geocode_city()` | 城市预校验，返回经纬度与标准名 |
| [L132](weather_query_deepseek.py#L132) | `get_weather()` | 映射 → 预校验 → 中文重试 → 查天气 |
| [L211](weather_query_deepseek.py#L211) | `parse_request_node()` | 模型解析城市（调用点在 [L220](weather_query_deepseek.py#L220)） |
| [L235](weather_query_deepseek.py#L235) | `weather_tool_node()` | 调天气工具（[L245](weather_query_deepseek.py#L245)） |
| [L257](weather_query_deepseek.py#L257) | `format_response_node()` | 模型组织友好回复（[L281](weather_query_deepseek.py#L281)） |
| [L294](weather_query_deepseek.py#L294) | 建图 | 3 节点 + 入口 + 3 条固定边（[L296–L308](weather_query_deepseek.py#L296)） |
| [L313](weather_query_deepseek.py#L313) | `main()` | 交互循环，`exit` 退出（[L350](weather_query_deepseek.py#L350) 为入口） |

### 3.2 `LangGraph_Multi-tool_Collaborative_AI_Assistant.py`：多工具协同

```mermaid
flowchart TD
    START([START]) --> P[local_parse<br/>正则拆意图]
    P -->|tool| T[tool_execution<br/>高德 / 新浪 / 计算器]
    P -->|format| R[result_format<br/>取最后一条结果]
    T --> R
    R --> END([END])
    classDef local fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef ext fill:#fff3e0,stroke:#ef6c00,color:#e65100
    classDef term fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
    class P,R local
    class T ext
    class START,END term
```

流程：`local_parse` 用三条正则拆出意图，命中就手工构造 `tool_calls`；`should_call_tool` 检查最后一条消息有没有 `tool_calls`——有就进 `tool_execution` 真正执行工具、产出 `ToolMessage`，没有就直接进 `result_format`；`result_format` 把最后一条工具结果当成回复。**全程不调用模型**，这条条件边是图里唯一的分支。

- **三个工具**：`query_weather_real`（高德实时天气，带重试 + LRU 缓存）、`query_stock_real`（新浪财经 A 股 / 港股行情）、`calculator`（白名单字符 + `eval` 受限执行）。
- **解析不靠模型**：`LocalToolDispatcher.parse_query` 用三条正则识别「X的实时天气」「6 位代码 / hk 代码」「计算 表达式」，命中就直接构造 `tool_calls`，`need_llm=False`。
- **条件边**：`should_call_tool` 看最后一条消息有没有 `tool_calls`，有就走 `tool_execution`，没有就走 `result_format`（`path_map={"tool": ..., "format": ...}`）。
- **名字里的「AI」不要期待太高**：脚本本身**没有调用任何大模型**，是「规则解析 + 工具调用」的本地助手；它的价值是把 `tool_calls → ToolMessage → 回复` 这条链路跑通。

源码结构总览（定稿版 720 行）：

| 行号 | 段落 | 作用 |
|---|---|---|
| [L40](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L40) | 状态 `MessagesState` | `messages` 用 `operator.add` 追加 |
| [L46](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L46) | 加载 `.env` | `load_dotenv()` |
| [L48](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L48) | 高德密钥 | 缺 `AMAP_API_KEY` 导入即 `ValueError` |
| [L71](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L71) | `LocalToolDispatcher` | 正则解析 + 工具分发表 |
| [L203](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L203) | `@tool query_weather_real` | 高德实时天气（重试 + LRU 缓存） |
| [L293](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L293) | `@tool query_stock_real` | 新浪财经 A 股 / 港股 |
| [L493](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L493) | `@tool calculator` | 白名单表达式求值 |
| [L530](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L530) | `local_parse_node()` | 解析意图、构造 `tool_calls` |
| [L563](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L563) | `tool_execution_node()` | 执行工具、写 `ToolMessage` |
| [L599](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L599) | `result_format_node()` | 取最后一条结果作为回复 |
| [L615](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L615) | `should_call_tool()` | 条件边路由函数 |
| [L624](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L624) | `build_local_agent_graph()` | 3 节点、1 条条件边、2 条固定边（[L628–L640](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L628)） |
| [L664](LangGraph_Multi-tool_Collaborative_AI_Assistant.py#L664) | 测试入口 | 交互循环，`exit` 退出 |

### 3.3 `LangGraph_database_connection_and_operation.py`：NL2SQL

```mermaid
flowchart TD
    START([START]) --> P[sql_planner<br/>LLM 出 JSON 工具调用]
    P --> X[sql_executor<br/>describe_table → LLM 生成 SQL → 查询]
    X --> R[result_formatter<br/>LLM 转自然语言]
    R --> END([END])
    classDef llm fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    classDef ext fill:#fff3e0,stroke:#ef6c00,color:#e65100
    classDef term fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
    class P,R llm
    class X ext
    class START,END term
```

流程：`sql_planner` 让模型按提示词输出 `{"name":…,"parameters":…}` 的 **JSON 文本**（脚本没有 `bind_tools`，靠文本解析拿工具调用）；`sql_executor` 先执行 `describe_table` 拿到表结构，**再让模型基于结构生成 SELECT**，然后执行 `query_sql_db`；`result_formatter` 把查询结果交给模型改写成自然语言。图是 `START → planner → executor → formatter → END` 固定串联，**没有条件边**。

- **数据库**：`SQLDatabase.from_uri` 连 MySQL，`include_tables=["users"]` 只暴露 users 表，表结构信息附带 2 行样本。
- **三个 `@tool`**：`list_tables`（列可用表）、`describe_table`（看表结构与样本，只允许 users）、`query_sql_db`（执行 SELECT，双重限制：必须以 `SELECT` 开头、`FROM` 后必须是 users，且禁止 CREATE/DROP/ALTER/INSERT/UPDATE/DELETE/TRUNCATE/REPLACE）。
- **两段式 SQL 生成**：规划节点先让模型给出「调 describe_table」的计划；执行节点真的拿到表结构后，**再让模型据此生成 SELECT**，然后递归执行 `query_sql_db`——这是脚本里最值得看的设计。
- **模型层已改造**：原教材的双导入（`langchain_qwen` / `dashscope`）+ 自定义 `ChatQwen` 类，已整体换成 `ChatOpenAI` 走统一网关；fallback 分支及其调试打印一并移除。`SQLDatabase`、三个 `@tool`、两段式 SQL 生成与图结构保持原样。
- **状态兼容**：`SQLState` 用 Pydantic `BaseModel`，同时提供 `from_dict` / `to_dict`，节点接受「字典或模型」两种输入，为了兼容不同 LangGraph 版本。
- 图是**固定边**三节点直线，注释里也写了「无任何条件边，最稳定写法」。
- 入口先跑两条测试查询（「查询所有用户的姓名和邮箱」「查询 id 为 1 的用户信息」），再进交互循环。

源码结构总览（定稿版 511 行）：

| 行号 | 段落 | 作用 |
|---|---|---|
| [L32](LangGraph_database_connection_and_operation.py#L32) | 加载 `.env` | `load_dotenv()` |
| [L35](LangGraph_database_connection_and_operation.py#L35) | `DB_CONFIG` | `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` / `DB_NAME` |
| [L44](LangGraph_database_connection_and_operation.py#L44) | `LLM_CONFIG` | `LLM_MODEL` / `LLM_BASE_URL` / `LLM_API_KEY`（回退 `deepseek_API_KEY`） |
| [L58](LangGraph_database_connection_and_operation.py#L58) | `ChatOpenAI` | 走统一网关，成功提示只打印网关与模型名 |
| [L72](LangGraph_database_connection_and_operation.py#L72) | `create_db_connection()` | `mysql+pymysql` 连接 + `SELECT 1` 自检 |
| [L104](LangGraph_database_connection_and_operation.py#L104) | `@tool list_tables` | 列出可用表 |
| [L113](LangGraph_database_connection_and_operation.py#L113) | `@tool describe_table` | 表结构与样本（只允许 users） |
| [L124](LangGraph_database_connection_and_operation.py#L124) | `@tool query_sql_db` | 受限 SELECT（首词 + FROM 表名 + 关键字黑名单） |
| [L172](LangGraph_database_connection_and_operation.py#L172) | 状态 `SQLState` | Pydantic 模型 + `from_dict` / `to_dict` |
| [L198](LangGraph_database_connection_and_operation.py#L198) | `sql_planner_node()` | 模型出 JSON 工具调用 |
| [L255](LangGraph_database_connection_and_operation.py#L255) | `sql_executor_node()` | 执行工具；describe 后二次生成 SQL |
| [L333](LangGraph_database_connection_and_operation.py#L333) | `result_formatter_node()` | 结果转自然语言 |
| [L399](LangGraph_database_connection_and_operation.py#L399) | `build_sql_graph()` | 3 节点 + 4 条固定边（[L410–L418](LangGraph_database_connection_and_operation.py#L410)） |
| [L428](LangGraph_database_connection_and_operation.py#L428) | `run_sql_query()` | 组装初始状态并 invoke |
| [L478](LangGraph_database_connection_and_operation.py#L478) | 测试入口 | 先跑 2 条测试查询，再进交互 |

---

## 4. 工具清单

| 所属脚本 | 工具 / 函数 | 是什么 | 外部服务 | 需要什么 |
|---|---|---|---|---|
| 天气问答 | `get_weather()`、`geocode_city()` | 普通函数（不是 `@tool`），在节点里直接调用 | OpenWeather 地理编码 + 实时天气 | `WEATHER_API_KEY` |
| 多工具协同 | `@tool query_weather_real` | 高德实时天气，内置城市 adcode 表 | `restapi.amap.com` | `AMAP_API_KEY` |
| 多工具协同 | `@tool query_stock_real` | 新浪财经 A 股 / 港股行情（GBK 解码 + 反爬头） | `hq.sinajs.cn` | 无 key |
| 多工具协同 | `@tool calculator` | 白名单数学表达式求值 | 本地执行 | 无 |
| 数据库问答 | `@tool list_tables` | 列出数据库中的表 | 本地 MySQL | 数据库连接 |
| 数据库问答 | `@tool describe_table` | 查看 users 表结构与样本 | 本地 MySQL | 数据库连接 |
| 数据库问答 | `@tool query_sql_db` | 执行受限 SELECT | 本地 MySQL | 数据库连接 |

> 三份脚本对「工具」的用法正好是三个层次：直接函数（天气）→ `@tool` + 手动构造 `tool_calls`（多工具）→ `@tool` + 模型自己决定调用（NL2SQL）。

---

## 5. 运行前置条件

### 5.1 依赖

```bash
pip install -r requirements.txt
```

`requirements.txt` 已含 `langchain-community`、`langchain-openai`、`tenacity`、`requests`。**还缺一样**，需要手动补：

```bash
pip install pymysql   # NL2SQL 连 MySQL 用；requirements.txt 未列
```

改造后 05 章不再需要 `langchain-qwen` 或 `dashscope` SDK（`requirements.txt` 里的 `dashscope` 是 03 章用的）。

### 5.2 本地 MySQL

NL2SQL 脚本需要本地有一个 `test_db` 库，里面有一张 `users` 表。脚本里出现的字段名包括 `id`、姓名、邮箱、电话、`create_time`，建表 DDL 请按自己的演示数据准备（脚本只负责查询，不建表）。

连接参数全部从环境变量读，缺省值如下：

| 变量 | 缺省 | 说明 |
|---|---|---|
| `DB_USER` | `root` | MySQL 用户 |
| `DB_PASSWORD` | `1111` | 代码里的**教学用缺省口令**，真实环境请用 `DB_PASSWORD` 覆盖 |
| `DB_HOST` | `localhost` | 主机 |
| `DB_PORT` | `3306` | 端口 |
| `DB_NAME` | `test_db` | 库名 |

### 5.3 密钥与模型配置

模型统一走项目网关，不再使用教材的百炼直连变量：

| 变量 | 谁用 | 是否必需 | 说明 |
|---|---|---|---|
| `LLM_API_KEY` | 天气问答、NL2SQL | 可选（优先） | 项目统一网关密钥；未配置时回退到 `deepseek_API_KEY` |
| `deepseek_API_KEY` | 天气问答、NL2SQL | 已配置 | 根 `.env` 现有变量，作为 `LLM_API_KEY` 的回退 |
| `LLM_BASE_URL` / `LLM_MODEL` | 天气问答、NL2SQL | 可选 | 网关地址 / 模型名，缺省为项目统一值（见 `.env.example`） |
| `WEATHER_API_KEY` | 天气问答 | 必需（缺了降级） | OpenWeather key；缺了天气数据返回错误串，图仍能跑通 |
| `AMAP_API_KEY` | 多工具协同 | **必需** | 模块导入时就校验，缺了直接 `ValueError` |
| `DEEPSEEK_API_URL` / `DEEPSEEK_MODEL` | 天气问答 | 可选 | 教材遗留的覆盖项，改造后保留 |
| `WEATHER_API_URL` | 天气问答 | 可选 | 缺省 OpenWeather 当前天气端点 |

> **接模型只需一把网关 key**：`LLM_API_KEY` 或根 `.env` 里的 `deepseek_API_KEY` 二选一即可，不需要再申请百炼的 `QWEN_API_KEY` / `DASHSCOPE_API_KEY`。但要完整跑通 NL2SQL，还需要本地 MySQL 的 `test_db.users` 表。
>
> 天气问答只差 OpenWeather 的 key；NL2SQL 还差本地 MySQL。两个 key 都不配时，天气脚本会在节点内返回「未配置密钥」的错误串，NL2SQL 则在导入阶段直接报错。

### 5.4 运行命令

```powershell
# Windows 中文控制台先设编码（脚本里有大量 emoji）
$env:PYTHONIOENCODING = "utf-8"

python "05数据库与多工具协作/weather_query_deepseek.py"
python "05数据库与多工具协作/LangGraph_Multi-tool_Collaborative_AI_Assistant.py"
python "05数据库与多工具协作/LangGraph_database_connection_and_operation.py"
```

三个脚本都是**交互式**：输入 `exit` 退出。NL2SQL 启动时会先自动跑两条测试查询。

> `.env` 放在仓库根目录或 `05数据库与多工具协作/` 下都可以（`load_dotenv()` 从脚本目录向上找）。**不要把 `LangGraph-Dev-AI-Agent-Code/第6章/.env` 拷进来**——那里面是真实 key（见第 8 节）。

---

## 6. 验证状态：逐脚本说明

三份脚本的验证程度不一样，如实写在这里：

| 脚本 | 状态 | 证据 |
|---|---|---|
| 天气问答 | **真跑通**（真实网关） | 管道喂「北京天气」→ `exit`，exit 0、10.3 s；两次模型调用确认；缺 `WEATHER_API_KEY` 时天气数据降级为错误串，模型仍组织出完整回复 |
| NL2SQL | **半真跑** | 本机 MySQL 3306 不通，用桩库替换 `SQLDatabase` + 真实网关跑通模型层与两段式链路（planner 出 JSON 工具调用 → describe_table → 二次生成 SQL → 查询 → 格式化）；数据库段未接真实库 |
| 多工具协同 | **仅静态校验** | 导入硬性要求 `AMAP_API_KEY`，根 `.env` 里没有；逐行注释的四项自查（去注释等价 / 字节级还原 / AST / 字符串常量）通过 |

本 README 只写关键结论，**不贴完整终端输出**；真机输出里可能有敏感信息，见第 8 节。

其余校验（针对三份定稿脚本）：

- 去掉注释后与源文件逐行内容等价（忽略行尾）；
- `py_compile` 通过；
- AST 等价、字符串常量（含 f-string 与三引号 prompt 内文本）逐字节相同；
- 三引号 / prompt 内部零改动，未合并或拆分任何语句。

---

## 7. 未收录的 `testdb.py`

`LangGraph-Dev-AI-Agent-Code/第6章/testdb.py`（29 行）是一个 MySQL 连库自检脚本，本章**不收**：

- 它把连接串写死在代码里，形如 `mysql+pymysql://root:<口令>@localhost:3306/test_db`，属于**明文口令**，为它破一次「不入库明文凭据」的规矩不值得；
- 功能（建连接 + `SELECT 1` 自检）已被 NL2SQL 脚本的 `create_db_connection()` 覆盖。

**去向**：原文件留在 `LangGraph-Dev-AI-Agent-Code/第6章/`，不移动、不删除。该目录整体被 `.git/info/exclude` 排除，**不进版本库**，GitHub 上看不到。

---

## 8. 安全提醒（跑之前必读）

1. **`.env` 一律不拷、不提交。** `LangGraph-Dev-AI-Agent-Code/第6章/.env` 里是真实 key，该目录本来就被 git 排除；05 目录只提交 `.py` 和本文档，`.env` 不入库（根 `.gitignore` 已排除 `.env` / `.env.*`，`05数据库与多工具协作/.env` 同样被忽略）。
2. **NL2SQL 仍会打印含口令的连接串**：`create_db_connection` 会把完整 `mysql+pymysql://...` 打出来（教材原版行为，本次未改动）。原书 fallback 分支里 `print` API key 的那几行已随网关改造删除，但连接串这条还在——所以**别在共享终端/录屏/公开日志里跑**，也别把输出贴到群里。
3. **缺省口令是 `1111`**：只适用于本地教学库；连任何真实库前，用 `DB_PASSWORD` 覆盖掉。
4. **脚本只应指向本地演示库**：NL2SQL 虽然只允许 `SELECT` + 只允许 `users`，但白名单是「首词 / FROM 后第一个词」级别，不是 SQL 解析器，别拿生产库做实验。
5. 提交前扫一遍暂存内容里有没有 `sk-`、`ark-` 之类的字符串（根 README 有现成命令）。

---

## 9. 已知的保真问题

以下是改造后仍然存在、或教材原版就有的问题。除第 10 节的网关接入与一处教材 bug 修复外，本章不再改代码，所以**只记录、不修改**；要连业务逻辑一起改，请在 04 章那类改写版里做。

| 脚本 | 现象 | 影响 |
|---|---|---|
| NL2SQL | `create_db_connection` 打印含口令的连接串（[L79](LangGraph_database_connection_and_operation.py#L79)） | 口令进终端历史 |
| NL2SQL | `table_part`（[L139](LangGraph_database_connection_and_operation.py#L139)）与 `query_clean`（[L154–L155](LangGraph_database_connection_and_operation.py#L154)）的调试打印，后者连打两次 | 输出噪音，调试期无害 |
| NL2SQL | 工具列表里的 `list_tables` 实际不会被规划节点的 prompt 要求调用（prompt 明说「无需调用」） | 该工具只作展示/扩展用 |
| 多工具协同 | 标题是「AI 助手」，但全程没有调用模型，靠正则解析 | 别按「大模型 Agent」的预期理解它 |
| 天气问答 | 地理编码 URL 是 `http://` 而不是 `https://`（[L52](weather_query_deepseek.py#L52)） | 明文传输查询参数（城市名 + key） |
| 天气问答 | 每问一次天气要 2 次模型调用（解析 + 格式化，[L220](weather_query_deepseek.py#L220)、[L281](weather_query_deepseek.py#L281)） | 成本是普通问答的两倍 |

---

## 10. 与原书的差异：网关接入 + 去掉 key 打印

本章不是纯「只加注释」：教材第 6 章原版只认阿里云百炼，本项目统一走 OpenAI 兼容网关，所以对**模型接入层**做了一次集中改造；另外修了一处教材 bug。业务逻辑（数据库、工具、提示词、图结构）全部保留。

### 10.1 改造白名单（天气 1 处 + NL2SQL 9 处 + 教材 bug 1 处）

| # | 改动点 | 原书 | 现在 | 原因 |
|---|---|---|---|---|
| 天气 | 天气脚本模型接入 | 读 `DASHSCOPE_API_KEY`、打 `dashscope.aliyuncs.com`、模型 `deepseek-v3.2` | 读 `LLM_API_KEY`（回退 `deepseek_API_KEY`）、打项目网关、模型 `deepseek-v4.1-flash-1017`；`DEEPSEEK_API_URL` / `DEEPSEEK_MODEL` 保留覆盖 | 与 01 / 02 / 04 统一，根 `.env` 一把 key 通用 |
| 1 | NL2SQL 顶部 import | 带 `ClassVar`；`json` 藏在 fallback 分支里 | 去掉 `ClassVar`，`import json` 提到顶部 | `ClassVar` 只服务被删的类；主路径解析工具调用要用 `json` |
| 2 | NL2SQL 模型导入 | 96 行 `langchain_qwen` / `dashscope` 双导入 try/except | `from langchain_openai import ChatOpenAI` | 统一网关，不再需要两套 Qwen 接入 |
| 3 | NL2SQL 自定义类 | `ChatQwen(BaseChatModel)`，`_generate` 里 6 个调试 print（含 `print(api_key)`） | 整段删除 | 密钥会进 stdout；兼容接口下该类已无意义 |
| 4 | NL2SQL 导入方式记录 | `QWEN_IMPORT_METHOD` + 两套安装提示 `raise ImportError` | 删除 | 没有导入分支可选 |
| 5 | NL2SQL 配置 | `QWEN_CONFIG`（`QWEN_MODEL` / `QWEN_API_KEY`） | `LLM_CONFIG`（`LLM_MODEL` / `LLM_BASE_URL` / `LLM_API_KEY or deepseek_API_KEY`） | 网关口径，与 01 / 02 / 03 / 04 / 05-天气一致 |
| 6 | NL2SQL 缺 key 报错 | 「请配置 QWEN_API_KEY」 | 「请配置 LLM_API_KEY（或根 .env 的 deepseek_API_KEY）」 | 同上 |
| 7 | NL2SQL 客户端 | `ChatQwen(...)`，成功提示带导入方式 | `ChatOpenAI(..., base_url=...)`，只打印网关与模型名 | 不打印密钥 |
| 8 | NL2SQL 工具调用解析注释 | 注释写「适配两种导入方式 / dashscope 格式」 | 注释改成「原生 tool_calls / 模型把 JSON 当文本输出」 | **代码未动**：提示词让模型输出 JSON 文本，这段文本解析是主路径 |
| 9 | NL2SQL 界面文案 | 「通义千问 SQL 查询助手」「两种通义千问导入方式」 | 「NL2SQL 数据库查询助手（项目网关版）」「接入：项目统一网关」 | 文案与事实对齐 |
| 10 | NL2SQL 教材 bug | `print("result_state=" + result_state)` 必抛 `TypeError`，图跑完后再手工重跑三节点 | 改成 f-string，图正常走完 | 教材 bug，经确认后修复；工具序列不再出现两遍 |

> 第 8 条值得单独说明：那段不是「旧格式兼容」，而是**真正驱动工具调用的主路径**——脚本没有 `bind_tools`，模型只会把 `{"name":…,"parameters":…}` 当文本吐出来，删掉它整条链路就断了。所以只改注释、保留代码。

### 10.2 保持不动

`SQLDatabase` 连接、三个 `@tool`、两段式 SQL 生成、提示词、图结构（NL2SQL 3 节点固定链 / 多工具 3 节点 + 1 条条件边）、`DB_*` 缺省值与 `1111`、`create_db_connection` 的口令打印、其余调试 print——属于业务与原书行为，只在第 9 节记录。

### 10.3 改造后的验证边界

| 脚本 | 验证到哪一步 | 没验证的部分 |
|---|---|---|
| 天气问答 | 真实网关端到端跑通（exit 0、10.3 s、2 次模型调用、缺天气 key 降级正常） | 无 |
| NL2SQL | 桩库 + 真实网关：模型层与 planner → describe → 二次生成 SQL → 查询 → 格式化链路跑通 | 未接真实 MySQL（本机 3306 不通） |
| 多工具协同 | 仅静态校验（`py_compile`、去注释等价、AST、字符串常量） | 未真跑（缺 `AMAP_API_KEY`） |

如果要拿本章对照原书：差异集中在上表各行，其余代码与教材一致。

---

## 11. 与 04 章的区别

| 维度 | 04 章 | 05 章（本章） |
|---|---|---|
| 素材来源 | 工作流教程素材重写 | 教材第 6 章原版 |
| 核心能力 | 节点编排（固定边 / 条件边 / 多角色） | 工具调用（HTTP API / SQL / 计算） |
| 外部依赖 | 一个模型网关即可跑 | 模型 + MySQL + 两个第三方 API |
| 可跑性 | 已配好网关并实测 | 天气问答用现有网关 key 可跑通；NL2SQL 需本地 MySQL；本章未真跑 |
| 改动口径 | 重写 + 修 bug，跑得通优先 | 只改模型接入（统一网关），业务逻辑零改动 |
| 适合谁看 | 想搭业务流程的人 | 想对着教材学「节点怎么接外部世界」的人 |

两份文档可以对照着读：先看 05 的原版写法，再看 04 里对应的改写（[`04 章 README`](../04智能体工作流/README.md)、[`代码详解`](../04智能体工作流/智能体工作流代码详解.md)）。

---

## 12. 常见问题

| 问题 | 回答 |
|---|---|
| 没装 MySQL 能跑哪个？ | 天气问答、多工具协同都不需要数据库；NL2SQL 会直接 `exit(1)` |
| 只有网关 key 行不行？ | 天气问答可以（缺 OpenWeather key 时天气数据降级成错误提示，图照常跑通）；NL2SQL 还需要 MySQL；多工具协同还需要高德 key |
| 原来书上的 `QWEN_API_KEY` / `DASHSCOPE_API_KEY` 还要配吗？ | 不用。改造后两个接模型的脚本统一读 `LLM_API_KEY`，没有就回退 `deepseek_API_KEY` |
| 为什么 `import` 某脚本就报 `ValueError`？ | 多工具协同在模块顶层校验 `AMAP_API_KEY`，缺了直接抛；NL2SQL 缺数据库或网关配置时会报错退出；天气脚本不抛，只在节点里回错误串 |
| 多工具协同为什么不用大模型？ | 教材这版的定位是「规则解析 + 工具调用」，`need_llm` 字段留了扩展位 |
| 股票查询返回 403 | 新浪财经有反爬限制，脚本已带 UA / Referer 和重试，仍失败时换时间重试 |
| 天气查不到城市 | 内置中文映射只覆盖 8 个城市，其他城市建议用英文名（如 `Paris`） |
| 控制台乱码 / `UnicodeEncodeError` | 先 `$env:PYTHONIOENCODING="utf-8"` |

---

## 13. 延伸阅读

- 04 章（工作流编排）：[`04 智能体工作流 README`](../04智能体工作流/README.md) ｜ [`代码详解`](../04智能体工作流/智能体工作流代码详解.md)
- 03 章（检索增强，和本章的「数据库问答」正好互补）：[`03 RAG 代码详解`](../03RAG检索/RAG.py代码详解.md)
- 前两章：[`01`](../01基础聊天机器人/README.md) ｜ [`02`](../02带记忆的机器人/README.md)
- 仓库总览、环境要求与密钥约定：[根目录 `README.md`](../README.md)

---

> 本章脚本： [`weather_query_deepseek.py`](weather_query_deepseek.py) ｜ [`LangGraph_Multi-tool_Collaborative_AI_Assistant.py`](LangGraph_Multi-tool_Collaborative_AI_Assistant.py) ｜ [`LangGraph_database_connection_and_operation.py`](LangGraph_database_connection_and_operation.py)
