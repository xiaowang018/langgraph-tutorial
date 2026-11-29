# 09 旅游规划智能体与长期记忆 —— 模块化拆解

> 本目录五份脚本 + 一个 `.gitignore`，合计 737 行：
> **`llm.py`**（73 行）、**`memory.py`**（116 行）、**`tools.py`**（174 行）、**`graph.py`**（204 行）、**`main.py`**（170 行）、**`.gitignore`**（7 行）。
>
> 一句话概括：**08 章把一张图做成了能上线的应用，09 章反过来把它拆开——模型接入、短期记忆、长期偏好（SQLite）、工具链、图编排各占一个文件，最后用 `main.py` 把三者（界面 / 自测 / 离线）拼起来。这是全仓库第一次用「多文件模块」组织 LangGraph 应用。**

---

## 目录

- [1. 章节定位：从「一个文件跑通」到「五个文件拆开」](#1-章节定位从一个文件跑通到五个文件拆开)
- [2. 文件与图对照](#2-文件与图对照)
- [3. 运行准备：三种 CLI 形态](#3-运行准备三种-cli-形态)
- [4. 各模块精讲](#4-各模块精讲)
- [5. 实测输出](#5-实测输出)
- [6. 章内 SQLite 与恢复码安全](#6-章内-sqlite-与恢复码安全)
- [7. 与教材第 10 章的差异](#7-与教材第-10-章的差异)
- [8. 密钥与安全提醒](#8-密钥与安全提醒)
- [9. 已知限制与未验证项](#9-已知限制与未验证项)
- [10. 常见问题](#10-常见问题)
- [11. 自查清单](#11-自查清单)

---

## 1. 章节定位：从「一个文件跑通」到「五个文件拆开」

到 08 章为止，各章的脚本基本是「一个文件装下一个应用」。09 章换了个组织方式：**同一套功能，拆成五个文件**。

拆的好处在这几个问题上立刻显现：

| 问题 | 单文件 | 模块化 |
|---|---|---|
| 换模型客户端要改几处 | 全文件搜 `ChatOpenAI(` | 只改 `llm.py` |
| 工具协议能不能单独测 | 得先 import 整个脚本 | `import tools` 就能测 |
| 短期记忆与长期偏好的边界 | 混在同一个类里 | `memory.py` 两个类分工 |
| 图的节点和「谁提供模型/工具」 | 节点里直接 new | `build_graph(llm, executor)` 注入 |

### 1.1 教材原稿有两个版本，本章只收一个

教材 `第10章/` 里有两套实现：

| 版本 | 规模 | 本章处理 |
|---|---|---|
| 单文件版 `Tourism_planning_intelligent_agent.py` | 744 行 | **不收** |
| 模块化四件套 `llm_init.py` / `memory.py` / `tools.py` / `graph.py` | 152 + 196 + 198 + 425 行 | **收**，并按本仓库规范重写 |

**为什么不收单文件版**：它和模块化版约 **80% 重复**（同样的城市表、同样的工具、同样的提示词），唯一的「新东西」是「什么都塞在一起」——而 08 章已经演示过单文件应用。744 行的注释量巨大，却没有新增知识点，收进来只会让仓库里出现两份几乎相同的代码。**模块化版本就是它的拆解**，读懂五个文件，单文件版自然就读懂了。

### 1.2 这一章比前几章多了什么

| 能力 | 前八章 | 本章 |
|---|---|---|
| 短期记忆 | 08 章 `chat_history` 渲染最近 3 轮 | `ConversationBufferMemory` 保存最近 4 轮**完整问答**（`HumanMessage` + `AIMessage`） |
| 长期记忆 | 无 | `UserPreferenceStore` 按 `user_id` 存 SQLite，跨进程、跨浏览器会话 |
| 工具链 | 07 章两个本地工具 | 四个工具，其中三个**真的发 HTTP**（高德），失败自动降级 |
| 应用入口 | 08 章 `main` 里塞界面 | 独立的 `main.py`：界面 / 自测 / 离线三种形态 |

---

## 2. 文件与图对照

### 2.1 文件清单

| 文件 | 行数 | 职责 | 对外暴露 |
|---|---|---|---|
| [`llm.py`](llm.py) | 73 | `ChatOpenAI` 初始化、调用、降级 | `PlannerLLM`、`init_llm` |
| [`memory.py`](memory.py) | 116 | 短期消息缓冲 + SQLite 长期偏好 | `ConversationBufferMemory`、`UserPreferenceStore` |
| [`tools.py`](tools.py) | 174 | 高德四工具 + 白名单调度协议 | `TravelTools`、`ToolExecutor`、`ToolInvocation` |
| [`graph.py`](graph.py) | 204 | 状态、条件边、三个节点 | `TravelPlanState`、`build_graph`、`extract_*` |
| [`main.py`](main.py) | 170 | 三种 CLI 形态 + Gradio 界面 | `main`、`run_selftest` |
| [`.gitignore`](.gitignore) | 7 | 排除 `.artifacts/`、`__pycache__/`、`.env`、`user_preferences.db` | — |

### 2.2 模块依赖

```mermaid
flowchart TD
    M[main.py<br/>入口 / 界面 / 自测]
    G[graph.py<br/>状态 + 三节点]
    L[llm.py<br/>PlannerLLM]
    MEM[memory.py<br/>短期缓冲 + SQLite]
    T[tools.py<br/>四个工具 + 调度协议]

    M --> G
    M --> L
    M --> MEM
    M --> T
    G --> L
    G --> MEM
    G --> T
```

依赖是**单向**的：`graph.py` 只通过构造函数接收 `PlannerLLM` 和 `ToolExecutor`，自己不创建任何客户端；`main.py` 是唯一知道「怎么把这些拼起来」的地方。想换模型/换工具，只动 `main.py` 的装配那几行。

### 2.3 图结构

```mermaid
flowchart LR
    S([START]) --> D[tool_decision<br/>提取城市 / 日期 / 触发工具]
    D -->|need_tool = True| C[call_tool<br/>按白名单执行工具]
    D -->|need_tool = False| G[generate_plan<br/>网关生成或本地模板]
    C --> G
    G --> E([END])
```

只有三个节点，但两条路径的语义不同：

| 路径 | 条件 | 关键动作 |
|---|---|---|
| `tool_decision → call_tool → generate_plan` | 本轮文本命中工具触发词 | 真的去查高德（失败降级模拟） |
| `tool_decision → generate_plan` | 没命中触发词 | 直接用模型或本地模板出计划 |

条件边的目标由 `get_next_node()` 从状态里读 `need_tool` 得出（`graph.py` L189–L191），路由函数本身不判断业务。

---

## 3. 运行准备：三种 CLI 形态

### 3.1 依赖

```bash
# 仓库根目录
pip install -r requirements.txt
```

| 包 | 用途 | 本仓库 `.venv` 实测 |
|---|---|---|
| `langgraph` | 建图 | 1.2.22 |
| `langchain-openai` | `ChatOpenAI` | 1.8.0 |
| `langchain-core` | 消息协议 | 1.8.1 |
| `requests` | 高德 HTTP（`requirements.txt` L21） | 已装 |
| `python-dotenv` | 加载 `.env` | 1.2.4 |
| `gradio` | 界面（`requirements.txt` L54 声明 `gradio>=5.0,<6.0`） | 5.50.0 |
| 标准库 | `sqlite3` / `json` / `re` / `dataclasses` | — |

本章**不需要额外安装**：SQLite 用标准库，高德用 `requests`，界面用已装的 `gradio`。

### 3.2 环境变量

在仓库根目录的 `.env` 里配置（模板见 [`../.env.example`](../.env.example)）：

| 变量 | 必填 | 用途 | 默认值 |
|---|---|---|---|
| `LLM_API_KEY` | 是（或回退项） | 网关密钥，**优先级最高** | 无 |
| `deepseek_API_KEY` | 是（或回退项） | 回退密钥 | 无 |
| `LLM_BASE_URL` | 否 | OpenAI 兼容地址 | `https://tokenrhythm.studio/v1` |
| `LLM_MODEL` | 否 | 模型名 | `deepseek-v4.1-flash-1017` |
| `AMAP_API_KEY` | 否 | 高德 Web 服务 key；**没有就全走模拟数据** | 无 |

```ini
# 最小可用配置
LLM_BASE_URL=https://tokenrhythm.studio/v1
LLM_MODEL=deepseek-v4.1-flash-1017
LLM_API_KEY=你的网关密钥

# 想查真实高德数据再加（不配也不影响自测）
# AMAP_API_KEY=你的高德 key
```

两个 key 的行为完全不同，别混：

- **没有大模型 key**：`init_llm()` 打印提示并返回「离线 mock」，行程用本地模板生成；
- **没有高德 key**：`TravelTools` 不读配置、不发 HTTP，四个工具里三个直接返回模拟数据（来源标记为「模拟」）。

### 3.3 三种形态对应的命令

先设编码（Windows 中文控制台必需）：

```powershell
$env:PYTHONIOENCODING="utf-8"
```

| 形态 | 命令 | 需要 key | 需要 gradio | 用途 |
|---|---|---|---|---|
| 默认（界面） | `python "09旅游规划智能体与长期记忆/main.py"` | 可选 | 是 | 浏览器里规划行程 |
| 换端口 | 加 `--port 7861` | 同上 | 是 | 7860 被占用时 |
| 无界面自测 | `python ".../main.py" --selftest` | 可选 | 否 | 验收 / CI |
| 全离线自测 | `python ".../main.py" --mock --selftest` | 否 | 否 | 无 key、无网络也能跑 |

```bash
# 1) 界面（默认 127.0.0.1:7860）
python 09旅游规划智能体与长期记忆/main.py

# 2) 无界面自测：3 条用例，打印「城市 | 日期区间（天数）→ 工具调用 → 计划首行」
python 09旅游规划智能体与长期记忆/main.py --selftest

# 3) 全离线：规则 + 模拟数据 + 本地模板，不构造 ChatOpenAI
python 09旅游规划智能体与长期记忆/main.py --mock --selftest
```

### 3.4 三种形态是怎么分流的

`main()`（`main.py` L134–L166）的分流很短：

| 行号 | 动作 |
|---|---|
| L136–L142 | 三个参数：`--mock` / `--selftest` / `--port`（默认 7860，校验 1–65535） |
| L143–L145 | 非 `--mock` 才 `load_dotenv()`，然后 `init_llm(args.mock)` |
| L146–L147 | `TravelTools(mock=llm.client is None)`：**模型离线就顺带把地图也切到模拟**，绝不发 HTTP |
| L148–L149 | 有 `--selftest` → `run_selftest()` 直接返回 |
| L150–L157 | 否则设 `GRADIO_TEMP_DIR`，延迟 import gradio；缺依赖打印提示并 `exit 0` |
| L158–L165 | 建 SQLite 存储（失败则退化为纯页面记忆）→ 建 planner → `demo.launch(127.0.0.1, port)` |

一个容易忽略的细节：**`--mock` 时会同时关掉模型和地图两条网络路径**（L146 用 `llm.client is None` 推导），所以离线自测在任何网络环境下都稳定。

---

## 4. 各模块精讲

### 4.1 `llm.py`：模型接入与降级契约（73 行）

| 位置 | 内容 |
|---|---|
| L12–L13 | 默认网关 `https://tokenrhythm.studio/v1`、默认模型 `deepseek-v4.1-flash-1017` |
| L15 | `GATEWAY_FALLBACK`：**固定文案**，不含远端响应、异常原文、请求信息 |
| L18–L23 | `PlannerLLM`：`frozen=True` 的 dataclass，只有 `client` 和 `mode` 两个字段 |
| L25–L45 | `generate()`：返回 `(正文, 提示)` |
| L48–L73 | `init_llm()`：按「显式离线 → 无密钥 → 配置 → 构造」四段选择 |

#### 4.1.1 `generate()` 的三条返回路径

```python
if self.client is None:            # ① 离线：直接返回空正文
    return "", ""
try:
    content = self.client.invoke(messages).content
except (OpenAIError, ValueError, TypeError):
    return "", GATEWAY_FALLBACK    # ② 远端异常：固定文案
```

然后对内容做归一化：

| 模型返回 | 处理 | 结果 |
|---|---|---|
| 非空 `str` | `strip()` 后返回 | 正常正文 |
| `list`（网关返回的分块） | 只取文本块，`\n` 拼接 | 有文本就算成功 |
| 空串 / `None` / 其它类型 | 走降级 | 空正文 + 固定提示 |

**为什么只捕获这三类异常**：`OpenAIError` 是 SDK 的远端/鉴权错误，`ValueError` / `TypeError` 是响应形状不对。其它异常（比如自己代码的 `NameError`）**故意不吞**——那属于 bug，要让它炸出来。

**为什么异常信息不展开**：远端异常里常含请求 URL、header、key 片段。这里只回一句固定文案，既给用户看，也不会把凭据写进日志或界面。

#### 4.1.2 `init_llm()` 的四段顺序（L48–L73）

1. **`mock=True` 直接短路**（L50–L51）：连环境变量都不读，返回 `PlannerLLM(None, "离线 mock")`；
2. **读密钥**（L53）：`LLM_API_KEY` 优先，回退 `deepseek_API_KEY`，两边都 `strip()`；
3. **没密钥打印提示并降级**（L54–L56）：图照样能跑；
4. **构造客户端**（L58–L69）：`base_url` / `model` 允许空串回退默认值；`temperature=0.3` 压行程结构变化；`max_tokens=3000` 限开销；`timeout=25` 设连接与读超时；`max_retries=0`——远端失败就立刻降级，**不让用户等重试**。

构造也可能抛异常（比如 key 格式不对），L70–L72 捕获后同样降级。

### 4.2 `memory.py`：短期缓冲 + SQLite 长期偏好（116 行）

| 位置 | 内容 |
|---|---|
| L12–L13 | `ARTIFACTS_DIR` = 章内 `.artifacts/`；`DEFAULT_DB_PATH` = `.artifacts/user_preferences.db` |
| L14–L15 | 默认偏好（`travel_style` / `food_preference`）+ 允许字段白名单 `PREFERENCE_FIELDS` |
| L18–L30 | `ChatMessageHistory`：普通 list 增删 |
| L33–L52 | `ConversationBufferMemory`：会话缓冲 |
| L60–L116 | `UserPreferenceStore`：SQLite 读写 |

#### 4.2.1 短期记忆：`ConversationBufferMemory`（L33–L52）

| 成员 | 行为 |
|---|---|
| `session_id`（L37） | 不传就 `uuid4().hex`——32 位十六进制，同时是**偏好恢复码** |
| `max_turns=4`（L36） | 最多保留 4 轮 |
| `load_memory_variables()`（L41–L43） | 返回 `list(...)` 快照，避免调用方改到内部列表 |
| `add_turn(request, plan)`（L45–L48） | 追加一对 `HumanMessage` / `AIMessage`，再按 `-(2 * max_turns)` 切片截断 |
| `clear()`（L50–L52） | 清空当前会话 |

L48 那行 `del ...[: -(2 * self.max_turns)]` 是关键：**一轮 = 两条消息**（用户 + 助手），所以要乘 2；而且用「删除前面多余的」而不是「保留最后 N 条」，列表长度永远不会超过 8。

#### 4.2.2 长期记忆：`UserPreferenceStore`（L60–L116）

表结构（L68–L74）：

```sql
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id TEXT PRIMARY KEY,
    preferences TEXT NOT NULL,
    last_updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
```

| 方法 | 行号 | 做什么 |
|---|---|---|
| `_connect()` | L76–L78 | 每次操作新建连接，`timeout=3` 等短暂写锁 |
| `get_preferences(user_id)` | L80–L94 | 读 JSON，缺失字段用默认值补齐；坏 JSON / 非对象都兜底 |
| `save_preferences(user_id, prefs)` | L96–L111 | 只保留白名单字段，UPSERT 合并 |
| `clear_preferences(user_id)` | L113–L116 | 只删当前用户的记录 |

三个设计点：

1. **每次操作独立连接**（L78），因为 Gradio 的回调跑在工作线程里，`sqlite3` 的默认「同线程」限制在这里会炸；
2. **UPSERT 里用 `json_patch` 合并**（L104–L111）：`ON CONFLICT ... DO UPDATE` 持有写锁完成「读—合并—写」一步，避免两个请求同时读旧值再互相覆盖；
3. **`json_valid` 兜底**（L107–L109）：数据库被手工改坏时，退化成整条覆盖，而不是让 `json_patch` 抛错。

### 4.3 `tools.py`：四个工具 + 调度协议（174 行）

| 位置 | 内容 |
|---|---|
| L13–L23 | `CITY_DEFAULT_PLANS`：**9 个城市**的编码 + 6 个演示景点（既是模拟数据也是离线素材） |
| L25–L26 | `AMAP_FALLBACK` 降级文案、`AMAP_ROOT` 固定域名 |
| L29–L35 | `ToolResult(source, text, notice)` |
| L38–L53 | `ToolInvocation` + `from_json()` |
| L56–L71 | `Tool`：参数名与类型的契约 |
| L74–L90 | `ToolExecutor`：白名单调度 |
| L93–L174 | `TravelTools`：四个工具实现 |

#### 4.3.1 调度协议：三个 dataclass

```python
ToolResult(source, text, notice)          # 来源 / 可读正文 / 可选降级提示
ToolInvocation(tool, tool_input)          # 工具名 + 参数字典
Tool(name, func, input_types)             # 注册项：名字 + 函数 + 参数类型
```

`ToolInvocation.from_json()`（L45–L53）是**严格**的：

| 输入 | 结果 |
|---|---|
| 合法 JSON 且恰好两个键 | 正常构造 |
| 缺字段 / 多字段 / 参数不是对象 | `ValueError("工具调用需要 tool 和 tool_input 两个字段。")` |
| 工具名不是字符串 | `ValueError("工具名必须是字符串，参数必须是 JSON 对象。")` |

`Tool.run()`（L64–L71）再做两道校验：**字段集合必须完全一致**（缺参、多参都拒），**类型必须精确相等**——注意它用的是 `type(x) is not kind`，所以 `True` 不会被当成 `int` 的 `1`。

#### 4.3.2 `ToolExecutor.invoke()`：错误也走统一协议（L80–L90）

| 输入 | 返回 |
|---|---|
| `ToolInvocation` | 查白名单 → 执行 |
| JSON 字符串 | 先 `from_json()`，失败返回 `ToolResult("错误", "工具调用 JSON 格式无效。")` |
| 未注册的工具名 | `ToolResult("错误", "工具未注册。")`——**不回显任意输入** |

#### 4.3.3 四个工具

| 工具 | 行号 | 真实行为 | 降级 |
|---|---|---|---|
| `get_city_adcode` | L110–L124 | 高德行政区查询，校验「返回城市名 == 请求城市」 | 用同城样例编码，**绝不借用别的城市** |
| `get_real_time_weather` | L126–L138 | 高德实时天气（`extensions=base`） | `{city}天气演示：多云，18℃（非实况、非预报）` |
| `get_city_attractions` | L140–L156 | 高德 POI 文本检索，最多 5 个 | 同城样例前 4 个景点 |
| `get_travel_budget` | L158–L165 | **纯本地估算**，不发请求 | — |

`get_travel_budget` 的公式（L162–L163）是「餐饮市内交通 + 住宿」两段，按天数线性放大：

```python
low  = days * 150 + max(0, days - 1) * 250
high = days * 280 + max(0, days - 1) * 550
```

以 3 天为例：`450 + 500 = 950` 到 `840 + 1100 = 1940` 元/人——实测输出就是这个区间。它还做入参校验（L160–L161）：`1 <= days <= 14` 且 `budget >= 0`，否则返回 `ToolResult("错误", ...)`。

#### 4.3.4 `_query()` 的三道校验（L99–L108）

```python
response = requests.get(..., timeout=(2, 3), allow_redirects=False)
response.raise_for_status()        # ① HTTP 状态
data = response.json()             # ② 必须是 JSON
if str(data.get("status")) != "1": # ③ 高德的业务状态码
    raise ValueError("高德业务响应无效。")
```

`timeout=(2, 3)` 是连接 2 秒、读 3 秒——自测卡不住；`allow_redirects=False` 防止重定向把 key 带到别的主机。三道里任何一道失败，都被上层 `except` 接住转成模拟数据 + 固定提示。

### 4.4 `graph.py`：状态、提取与三个节点（204 行）

| 位置 | 内容 |
|---|---|
| L16–L20 | `TOOL_TRIGGERS`：工具触发词表 |
| L23–L40 | `TravelPlanState`（`total=False`） |
| L43–L46 | `extract_city()` |
| L49–L76 | `extract_date_range()` |
| L79–L94 | `extract_preferences()` |
| L97–L119 | `tool_decision_node` |
| L122–L142 | `tool_execution_node` |
| L145–L166 | `local_plan()` |
| L169–L186 | `generate_plan_node` |
| L189–L191 | `get_next_node` |
| L194–L204 | `build_graph` |

#### 4.4.1 状态（L23–L40）

| 字段 | 写入者 | 含义 |
|---|---|---|
| `messages` | 入口 | 历史 + 本轮用户消息 |
| `user_id` | 入口 | 偏好身份 |
| `today` | 入口 | 日期基准（自测注入固定值） |
| `preferences` | 入口 | 长期偏好 + 本轮偏好的合并结果 |
| `city` / `check_in` / `check_out` / `days` | `tool_decision` | 目的地与日期区间 |
| `requested_tools` / `need_tool` / `next_node` | `tool_decision` | 路由决策 |
| `tool_results` | `tool_execution` | 工具来源与正文 |
| `current_plan` / `plan_source` / `error` | `generate_plan` | 最终结果与来源 |

`total=False` 是关键：字段**由节点逐步写入**，不是一开始就齐全——这样 `TypedDict` 才和「增量 dict」的约定一致（08 章踩过「写默认值」的坑）。

#### 4.4.2 三个提取函数

| 函数 | 行号 | 规则 | 例子 |
|---|---|---|---|
| `extract_city` | L43–L46 | 取**文本中最先出现**的样例城市；都没命中用调用方默认值 | 「上海 2 天」→ 上海 |
| `extract_date_range` | L49–L76 | 识别「N 天」与「明天/后天/今天」，再识别 ISO 日期；**最多 14 天** | 「北京 3 天」→ 次日 至 次日+3 |
| `extract_preferences` | L79–L94 | 只抽明确出现的风格 / 饮食 / 预算 | 「带老人」→ `慢节奏`；「预算 5000」→ `5000` |

两个容易忽略的细节：

- **`check_out` 是「离店日」**（L76：`check_in + days`），**不含当天**——所以「3 天」的区间是 `01-16 至 01-19`，而实际游玩是 16/17/18 三天。线上和本地模板都按这个口径写；
- **预算正则带负向断言**（L91）：`(?![0-9.万千]|[,，][0-9])` 用来排除「预算：1,000」「预算 5 万」这类未支持的写法——**宁可解析不到，也不猜错数量级**。

#### 4.4.3 三个节点

| 节点 | 行号 | 做什么 | 返回 |
|---|---|---|---|
| `tool_decision_node` | L97–L119 | 从**最新一轮**文本提城市 / 日期 / 触发词；返回增量 | 城市、日期、`need_tool`、`next_node` |
| `tool_execution_node` | L122–L142 | 天气/景点共享一次行政编码查询；按白名单拼参数 | `tool_results` |
| `generate_plan_node` | L169–L186 | 拼系统指令 + 上下文，调模型；空正文回落本地模板 | `current_plan`、`plan_source`、`error` |

三个节点**都只返回增量 dict**，没有一处 `state["x"] = ...` 再 `return state`。

`tool_execution_node` 里有个省调用的设计（L128–L131）：只要请求里除了预算以外还有别的工具，就先查一次行政编码；如果这次编码**本身降级了**（`code.notice` 非空），`adcode` 置空，后续天气/景点就不再发远端请求——避免「地图挂了还硬请求三次」。

`generate_plan_node` 的 `plan_source` 有三态（L185）：

```python
source = "网关" if content else "降级模板" if error else "本地模板"
```

| 情况 | `plan_source` |
|---|---|
| 模型正常返回 | `网关` |
| 模型异常/空返回 | `降级模板`（并带 `error` 文案） |
| 离线 mock | `本地模板` |

#### 4.4.4 建图（L194–L204）

```python
workflow.add_node("tool_decision", tool_decision_node)
workflow.add_node("call_tool", lambda state: tool_execution_node(state, executor))
workflow.add_node("generate_plan", lambda state: generate_plan_node(state, llm))
workflow.add_edge(START, "tool_decision")
workflow.add_conditional_edges("tool_decision", get_next_node, {"call_tool": "call_tool", "generate_plan": "generate_plan"})
workflow.add_edge("call_tool", "generate_plan")
workflow.add_edge("generate_plan", END)
```

**依赖注入**体现在两个 `lambda` 上：节点函数本身不 import 全局客户端，`llm` 和 `executor` 从 `build_graph` 的参数进来。这样测试时可以塞假模型/假工具，也不用担心「import 时就建了客户端」。

### 4.5 `main.py`：入口、界面与自测（170 行）

| 位置 | 内容 |
|---|---|
| L19–L24 | `SELFTEST_TODAY`（固定 `2026-01-15`）+ 三条用例 |
| L27–L70 | `TravelPlanner`：组合短期记忆、长期偏好与图 |
| L73–L90 | `run_selftest()` |
| L93–L131 | `create_gradio_interface()` |
| L134–L166 | `main()` |

#### 4.5.1 `TravelPlanner.plan()`：一轮请求的完整流程（L34–L60）

```text
① 从默认偏好开始（DEFAULT_PREFERENCES.copy()）
② 有 SQLite → 读旧偏好；读失败只记一句提示，不中断
③ extract_preferences(prompt) 抽本轮显式偏好，覆盖旧值
④ 取短期历史快照，拼状态，invoke 图
⑤ 本轮抽到偏好才写库（只写白名单字段）
⑥ add_turn 追加本轮问答（保留最近 4 轮）
⑦ 有提示就并进 state["error"]
```

三个工程细节：

- **读失败不阻断**（L38–L42）：`sqlite3.Error` 只记提示，行程照常生成；
- **只在本轮解析到偏好时才写库**（L52）：避免每轮都写一条空的 UPSERT；
- **写失败也不丢结果**（L55–L56）：行程已经生成，只把提示并进 `error`。

#### 4.5.2 `run_selftest()`：三条用例（L73–L90）

| 用例 | 期望城市 | 期望天数 | 期望工具 |
|---|---|---|---|
| 北京 3 天历史景点，顺便看看天气 | 北京 | 3 | `get_city_adcode` → `get_real_time_weather` → `get_city_attractions` |
| 上海 2 天美食，预算 5000 | 上海 | 2 | `get_city_adcode` → `get_city_attractions` → `get_travel_budget` |
| 帮我规划杭州行程，带老人 | 杭州 | 3 | 无（直接生成） |

三条用例的设计意图：**第一条测「工具全走」**、**第二条测「工具 + 显式预算」**、**第三条测「不触发工具」**。断言在 L81：城市、天数、工具序列、计划非空，四项全中才继续；否则打印失败并返回 `1`。

自测的 SQLite 用 `TemporaryDirectory(dir=ARTIFACTS_DIR)`（L75–L77）——**临时库也落在章内**，退出自动删；`today=SELFTEST_TODAY` 保证日期输出跨天可复现。

#### 4.5.3 Gradio 界面（L93–L131）

| 元素 | 行号 | 作用 |
|---|---|---|
| `gr.State(value=None)` | L97 | 每个浏览器会话一份 `ConversationBufferMemory`，互不干扰 |
| 需求输入框 | L99 | 最多 2000 字（L109 校验） |
| 恢复码输入框 | L100 | 32 位十六进制；持码者可读/清偏好（L111–L112 校验格式） |
| 提交 / 清空按钮 | L102–L103 | 共用 `concurrency_id="travel"` 串行队列（L129–L130） |
| 输出框 | L104 | 提示 + 计划 + 各工具详情（L117–L119） |

`submit_handler` 的会话创建逻辑（L113–L114）值得单独看：

```python
if memory is None or (code and code != memory.session_id):
    memory = ConversationBufferMemory(code or None)
```

- 第一次提交（`memory is None`）→ 新建会话，自动生成随机恢复码；
- 显式填了**不同的**恢复码 → 切到那个身份（读它的长期偏好）；
- 填了相同恢复码或留空 → 沿用当前会话，**不会**因为刷新而丢上下文。

## 5. 实测输出

四条路径全部来自本机真跑（`$env:PYTHONIOENCODING="utf-8"` + `.venv\Scripts\python.exe`）。

### 5.1 `--mock --selftest`（可逐字复现）

```powershell
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆\main.py" --mock --selftest
```

```text
旅行规划智能体｜模型：离线 mock｜地图：模拟
北京 | 2026-01-16 至 2026-01-19（3天） → get_city_adcode(模拟)、get_real_time_weather(模拟)、get_city_attractions(模拟) → 【北京3天行程参考】
  行程来源：本地模板
上海 | 2026-01-16 至 2026-01-18（2天） → get_city_adcode(模拟)、get_city_attractions(模拟)、get_travel_budget(估算) → 【上海2天行程参考】
  行程来源：本地模板
杭州 | 2026-01-16 至 2026-01-19（3天） → 无（直接生成） → 【杭州3天行程参考】
  行程来源：本地模板
✅ 自测完成：3 条用例全部通过。
```

退出码 `0`。这条命令**不需要任何 key、不需要网络、不需要界面依赖**，是验收主入口。

三条用例的读法：

| 用例 | 日期区间 | 工具序列 | 说明 |
|---|---|---|---|
| 北京 | 01-16 至 01-19（3 天） | 编码 → 天气 → 景点 | 触发词「景点」「天气」都命中 |
| 上海 | 01-16 至 01-18（2 天） | 编码 → 景点 → 预算 | 「N 天」被正确解析成 2 天 |
| 杭州 | 01-16 至 01-19（3 天） | 无 | 只有「带老人」→ 慢节奏偏好，不触发工具 |

### 5.2 真调网关 `--selftest`

```powershell
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆\main.py" --selftest
```

```text
旅行规划智能体｜模型：在线网关｜地图：模拟
北京 | 2026-01-16 至 2026-01-19（3天） → get_city_adcode(模拟)、get_real_time_weather(模拟)、get_city_attractions(模拟) → 北京 3 天历史景点行程（2026-01-16 至 2026-01-19，1-19 为离店日，不计入游玩）
  行程来源：网关
上海 | 2026-01-16 至 2026-01-18（2天） → get_city_adcode(模拟)、get_city_attractions(模拟)、get_travel_budget(估算) → 上海 2 天美食休闲行程（2026-01-16 至 2026-01-18，离店日 1/18 不计入行程）
  行程来源：网关
杭州 | 2026-01-16 至 2026-01-19（3天） → 无（直接生成） → 杭州 3 天带老人慢节奏行程（2026-01-16 至 2026-01-18，1-19 为离店日不计入）
  行程来源：网关
✅ 自测完成：3 条用例全部通过。
```

退出码 `0`。三条**全部** `行程来源：网关`，说明在线生成路径通了；地图侧仍是「模拟」——本机没配 `AMAP_API_KEY`，工具按设计降级。模型措辞每次不同（比如「1-19 为离店日」这类括号说明会变），但**城市、天数、工具序列、计划非空**四项断言稳定。

### 5.3 无 key 自动降级

把五个 `.py` 拷到一个**上四级都没有 `.env`** 的临时目录，跑 `--selftest`：

```text
⚠️ 未配置 LLM_API_KEY / deepseek_API_KEY，已切换为离线 mock。
旅行规划智能体｜模型：离线 mock｜地图：模拟
北京 | 2026-01-16 至 2026-01-19（3天） → get_city_adcode(模拟)、get_real_time_weather(模拟)、get_city_attractions(模拟) → 【北京3天行程参考】
……
✅ 自测完成：3 条用例全部通过。
```

退出码 `0`。降级是**自动**的：不用加 `--mock`，只是先打印一行提示再走离线路径。

### 5.4 界面真启（Gradio 5.50.0）

```powershell
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆\main.py" --mock
```

实测：`http://127.0.0.1:7860` 返回 **HTTP 200**，页面 11,312 字节，含标题「旅行规划智能体」；结束进程后 `Get-NetTCPConnection -LocalPort 7860` 记录数 **0**（端口已释放）。`--port 7861` 同样可启动（同一套 `launch(server_name, server_port, share=False)`）。

### 5.5 高德失败自动降级

本机没有可用的高德 key，用**假 key** 走一遍真实 HTTP 失败路径（这样测的是降级逻辑，不是「没配 key 就不发请求」那条短路）：

```text
get_city_adcode        -> ToolResult(source='模拟', text='110100', notice='高德查询失败或数据无效，已使用模拟数据。')
get_real_time_weather  -> ToolResult(source='模拟', text='北京天气演示：多云，18℃（非实况、非预报）', notice='高德查询失败或数据无效，已使用模拟数据。')
get_city_attractions   -> ToolResult(source='模拟', text='北京历史参考：故宫博物院、景山公园、南锣鼓巷、颐和园', notice='高德查询失败或数据无效，已使用模拟数据。')
get_travel_budget      -> ToolResult(source='估算', text='北京3天约 950–1940 元/人，用户预算上限 5000 元（不含往返大交通，非报价）', notice='')
```

三个网络工具全部降级为「模拟」并带**同一条**固定提示，预算工具照常本地估算（`notice` 为空）。整个过程**没有 traceback、没有卡住**——`timeout=(2, 3)` 保证了最坏情况也能在几秒内返回。

---

## 6. 章内 SQLite 与恢复码安全

### 6.1 数据库落在哪

| 项 | 值 |
|---|---|
| 路径 | `09旅游规划智能体与长期记忆/.artifacts/user_preferences.db` |
| 大小 | 12,288 字节（首次建表后） |
| 表 | `user_preferences(user_id TEXT PK, preferences TEXT, last_updated TEXT)` |
| 自测用库 | `.artifacts/selftest-*/user_preferences.db`（`TemporaryDirectory`，退出自动删） |

为什么必须落章内（`memory.py` L12–L13 用 `Path(__file__).resolve().parent`）：**不受启动目录影响**，在仓库根目录跑、在别的目录跑，库都在同一处；而且章级 [`.gitignore`](.gitignore) 能一次性排除——它同时排掉了 `.artifacts/`、`__pycache__/`、`.env` 和 `user_preferences.db`（防止教材那份同名库被误收）。

### 6.2 库里到底存了什么

实测（本机 `--selftest` 跑过一轮后的真实记录）：

```text
rows: 1
  user_id_len = 32 | prefs = {"budget": 5000} | ts = 2026-11-29 08:11:33
```

**只存白名单字段**：`travel_style` / `food_preference` / `budget`。用户原话、城市、日期、行程正文**都不进库**——它们要么是短期记忆（内存），要么是每轮重新生成的。

### 6.3 恢复码的权限边界

恢复码就是 `session_id`：`uuid4().hex`，**32 位十六进制**（`memory.py` L37）。界面上的 `resume_code` 输入框（`main.py` L100）拿到它之后：

| 动作 | 能力 |
|---|---|
| 读偏好 | ✅ `get_preferences(session_id)` |
| 写偏好 | ✅ `save_preferences(session_id, ...)` |
| 清偏好 | ✅ `clear_preferences(session_id)`（清空按钮） |

所以界面上的提示写得很直白：「自行保存，用于恢复长期偏好。**持码者可读取或清除此偏好**」。这是一个**演示级**的鉴权模型：

- 码是 32 位随机十六进制，猜不到（`uuid4` 的熵足够）；
- 但它**不是密码**——没有轮换、没有过期、没有二次验证，泄漏了就等于把偏好交出去；
- 生产环境应该把它换成登录态（OAuth / 短信验证），而不是让用户自己保存一串随机码。

---

## 7. 与教材第 10 章的差异

教材模块化版的四份文件（152 + 196 + 198 + 425 = 971 行）本章重写为 73 + 116 + 174 + 204 = 567 行，另外新增 `main.py` 170 行。逐条说清改了什么、为什么。

### 7.1 只收模块化版，单文件 744 行版不收

| 项 | 教材 | 本章 |
|---|---|---|
| 单文件版 | `Tourism_planning_intelligent_agent.py`（744 行） | **未收录** |
| 模块化版 | `llm_init.py`（152）/ `memory.py`（196）/ `tools.py`（198）/ `graph.py`（425） | 收录并重写 |

**为什么**：单文件版与模块化版约 80% 重复（城市表、工具、提示词都一样），而「一个文件装下所有」这件事 08 章已经演过。收两份只会让人分不清该读哪份。**模块化版就是它的拆解**，README 里把这句话写死，避免读者以为漏了文件。

### 7.2 重复定义收成单一来源

教材里同一套东西被定义了 **2–3 次**：744 行单文件版一份，模块化版又各来一份；`graph.py` 还在 `except ImportError` 分支里把 `ToolInvocation` / `Tool` / `ToolExecutor`、`init_qwen_llm`、`UserPreferenceStore` 各重写了一遍（为了「不 import 也能跑」）。按 `^\s*(class|def)` 精确点：

| 符号 | 份数 | 位置（均为教材原稿行号） |
|---|---|---|
| `ChatDashScope` | 2 | 单文件 L86、`llm_init.py` L34 |
| `init_qwen_llm` | **3** | 单文件 L164、`llm_init.py` L14、`graph.py` L146（`MockLLM` 兜底） |
| `ToolInvocation` / `Tool` / `ToolExecutor` | 各 2 | 单文件 L343 / L348 / L357、`graph.py` L90 / L96 / L106 |
| `UserPreferenceStore` | **3** | 单文件 L412、`memory.py` L92、`graph.py` L197 |
| `ALL_CITIES` / `DEFAULT_PLAN_TEMPLATE` | 各 1 | 只在单文件 L24 / L63（模块化版没有） |

**为什么是问题**：同一份语义散在三处，改一个地方要同步三四份，漏一份就会出现「单文件版和模块化版行为不一致」——这比单纯的重复代码更难查。

本章的收法：**每样东西只在它该在的文件里定义一次**。

| 东西 | 现在只在 | 行号 |
|---|---|---|
| 模型客户端 | `llm.py` | L61–L69 |
| 城市表 | `tools.py` | L13–L23 |
| 工具协议三件套 | `tools.py` | L29–L90 |
| SQLite 存储 | `memory.py` | L60–L116 |
| 图 | `graph.py` | L194–L204 |

### 7.3 `dashscope` / `Generation.call` → `ChatOpenAI`

| 项 | 教材 | 本章 |
|---|---|---|
| 客户端 | `dashscope.Generation` / 自写 `ChatDashScope` | `langchain_openai.ChatOpenAI`（`llm.py` L61） |
| 密钥 | `DASHSCOPE_API_KEY` | `LLM_API_KEY` 优先，回退 `deepseek_API_KEY`（`llm.py` L53） |
| 地址 / 模型 | 写死 | `LLM_BASE_URL` / `LLM_MODEL`，默认 `https://tokenrhythm.studio/v1` 与 `deepseek-v4.1-flash-1017`（`llm.py` L12–L13） |

**为什么**：全仓库统一走 OpenAI 兼容网关（01–08 章都是），留一套 DashScope 就多一份依赖、多一组环境变量。

### 7.4 就地改 `state` → 返回增量 dict

教材的节点是 `state["city"] = city; return state` 这种写法；本章三个节点全部 `return {...}`（`graph.py` L110–L119 / L142 / L186）。

**为什么**：LangGraph 的契约是「返回增量、框架合并」。就地改会掩盖「字段没声明」的 bug，也会让未来加并行分支时出现同一份 dict 被多节点写。**08 章已经因为同样的问题改过一遍**，这里不再犯。

### 7.5 `except Exception` 一律吞掉 → 点名具体异常 + 结构化降级

教材第 10 章**没有裸 `except`**（`except:` 0 处），但形态仍然是「吞」：单文件里 `except Exception as e:` 有 **13 处**，另有 `except requests.exceptions.Timeout` ×3、`except (AttributeError, KeyError, TypeError)` ×1、`except ValueError as ve` ×1；模块化 `tools.py` 的 L41 / L44 / L90 也是 `RequestException` / `Exception` 兜底。**问题不在「裸」，而在一律 `except Exception` + 只 `print` 不返回结构化结果。**

| 位置 | 教材 | 本章 |
|---|---|---|
| 模型调用 | `except Exception as e:` 打印后继续 | `except (OpenAIError, ValueError, TypeError)`（`llm.py` L31），返回固定降级文案 |
| 高德请求 | `except RequestException` / `except Exception` 后 `print` + 返回 `"110100"` | `requests.RequestException` + `ValueError` / `KeyError` / `IndexError` / `TypeError` / `AttributeError` **六类**（`tools.py` L121），返回 `ToolResult("模拟", …, notice)` |
| SQLite | `except Exception as e:` 打印 | `except sqlite3.Error`，并给用户一句「读取长期偏好失败…」（`main.py` L41–L42） |

**为什么**：`except Exception` 会把真正的编程错误（变量名拼错、属性不存在、类型不匹配）也吞成一句 `print`，排错时只能靠猜、看不到调用栈。本章每个 `except` 都**点名**它预期的那几类异常，其它异常让它冒出来；同时把「降级」做成**结构化结果**（`ToolResult.source` + `notice`），而不是打印完就当没发生。

### 7.6 高德真实 HTTP：失败必须降级

先纠正一个常见误读：**教材不会 traceback**——两个版本的请求都在 `try` 里（模块化 `tools.py` L31–L46 是 `try` + `except RequestException` + `except Exception`，`timeout=10`；教材单文件 L189 / L215 / L267 / L322 的 `requests.get(..., timeout=10)` 也都包在 `try` 里）。真缺陷是**失败后静默把城市换成北京编码 `"110100"`**（教材 `tools.py` L40 / L43 / L46），用户问「拉萨」却拿到北京的编码，而且只 `print` 一句、没有结构化提示。

本章：

| 保护 | 行号 | 作用 |
|---|---|---|
| `timeout=(2, 3)` | `tools.py` L102 | 连接 2s、读 3s，自测卡不住 |
| `allow_redirects=False` | L102 | 防止重定向把 key 带到别的主机 |
| 三道校验 | L104–L107 | HTTP 状态 → JSON → 高德 `status == "1"` |
| 固定降级文案 | L25 | 不展开含 key 的 URL |
| 同城样例兜底 | L123–L124 等 | 绝不用别的城市的编码/景点 |
| 失败不许静默改城市 | L123–L124 | 查不到就返回空编码 + `notice`，不拿北京顶替 |

实测见 [5.5](#55-高德失败自动降级)：假 key 打真实 HTTP，四个工具里三个降级、无 traceback。

### 7.7 工具协议写清楚

教材的 `ToolInvocation` / `Tool` / `ToolExecutor` 是「能跑就行」。本章补上契约（`tools.py` L29–L90）：

| 契约 | 内容 |
|---|---|
| 入参 | `ToolInvocation(tool: str, tool_input: dict)`——工具名 + 参数字典 |
| 出参 | `ToolResult(source, text, notice)`——来源 / 正文 / 降级提示 |
| 校验 | 字段集合必须完全一致；`type(x) is not kind`（`True` 不算 `int`） |
| 错误 | 未注册工具、坏 JSON、参数不匹配，**统一返回 `ToolResult("错误", …)`**，不抛异常 |

### 7.8 SQLite 落 `.artifacts/`，不入库

教材那份 `user_preferences.db` 默认落在**当前工作目录**（默认值见教材 `memory.py` L93，从仓库根跑就落在仓库根）；本章改成章内 `.artifacts/user_preferences.db`（`memory.py` L12–L13），并进 `.gitignore`。

**为什么**：运行产物不进仓库，`git status` 干净；自测还用 `TemporaryDirectory(dir=ARTIFACTS_DIR)` 再隔离一层。

### 7.9 补 `main.py`：教材模块化版没有入口

教材模块化版的 `graph.py` 只有 `__all__`（一堆导出），**没有应用入口**——`memory.py` / `llm_init.py` 里虽然有各自的 `if __name__ == "__main__"` 小自测块，但没有任何地方把图、工具、界面装配起来，起不了完整流程。本章新增 `main.py`（170 行），提供三种形态：

| 形态 | 教材 | 本章 |
|---|---|---|
| 界面 | 只在单文件版里 | `main.py` 默认启 Gradio |
| 自测 | 无 | `--selftest` 三条用例 |
| 离线 | 无 | `--mock` 全离线 |

**为什么**：03 章之后全仓库的约定就是「每个脚本都能 `--selftest`」，没有入口的模块化版没法验收，也没法进 CI。

---

## 8. 密钥与安全提醒

- 教材 `第10章/.env` 里有**真实密钥**，本章目录**不收录** `.env`（章级 `.gitignore` L6 也排掉了它）。
- 本章所有实测输出均已脱敏：只有模式行、城市、日期、工具名、行程首行，**不含 key、不含请求 URL、不含远端异常原文**。
- `llm.py` 的降级文案是**固定字符串**（L15），不是异常拼接——这是刻意的：远端异常里常带 URL / header / key 片段，回显出去等于自曝。
- `tools.py` 的 `AMAP_FALLBACK`（L25）同理：高德失败时只回一句固定话，不展开含 `key=` 的 URL。
- 恢复码不是密码：持码者可读/写/清偏好（见 [6.3](#63-恢复码的权限边界)）。演示可以，生产要换登录态。
- 提交前自查：

  ```bash
  git status --short
  git diff --cached | grep -nE 'sk-[A-Za-z0-9_-]{16,}|ark-[a-f0-9]{8}-|LTAI|lsv2_|tvly_|gho_'
  ```

- 如果不小心把 `.env` 提交过：**立刻到服务商后台吊销并轮换**——从 Git 历史里删文件并不能阻止已泄露的密钥被使用。

---

## 9. 已知限制与未验证项

### 9.1 真实高德接口未打通

本机没有可用的 `AMAP_API_KEY`，所以高德这条链路只验证了**失败降级**（假 key 打真实 HTTP，三个工具都降级为模拟 + 固定提示）和**无 key 短路**（不发请求）。**「配了正确 key 之后能拿到真实行政区/天气/POI」这件事，没有实测证据。**

要验证，配一个高德 Web 服务 key 后跑：

```powershell
$env:AMAP_API_KEY="你的 key"
.venv\Scripts\python.exe "09旅游规划智能体与长期记忆\main.py" --selftest
```

看工具序列里 `(高德)` 而不是 `(模拟)` 就对了。

### 9.2 只有 9 个城市

`CITY_DEFAULT_PLANS`（`tools.py` L13–L23）内置北京、上海、杭州、广州、深圳、成都、南京、武汉、西安。**其它城市会被当成「北京」处理**：`extract_city()` 的签名默认值是 `"北京"`（`graph.py` L43），但两处调用都显式传了 `""`（L100 / L104），没命中时返回空串，再由节点在 L111 兜底成「北京」。

也就是说：问「成都 3 天」能识别，问「拉萨 3 天」会得到**北京**的行程。这是教学样例的边界，不是 bug——但真上线要接城市库。

### 9.3 模拟天气不是实况也不是预报

`get_real_time_weather` 即使成功，拿到的也是**当前观测**，不是旅行日期的预报（`tools.py` L127 的 docstring 写明了）。降级文案里更直接：「多云，18℃（非实况、非预报）」。规划未来几天的行程时，这份数据只能当占位。

### 9.4 预算是估算不是报价

`get_travel_budget`（L158–L165）是本地线性公式：餐饮市内交通 + 住宿两段，按天数放大。它**不查实时房价、不查机票**，输出里也标了「不含往返大交通，非报价」。

### 9.5 单进程 SQLite，没有并发治理

- `sqlite3` 单文件 + 短超时（3s），多人同时写会排队；`timeout` 到了就抛 `sqlite3.Error`，走「本轮用默认偏好」的兜底；
- 没有用户表、没有登录、没有限流——恢复码就是全部身份；
- Gradio 侧用 `concurrency_id="travel"` 把同一页面的提交/清空串行化（`main.py` L129–L130），但跨页面仍是并发的。

### 9.6 短期记忆只在内存

`ConversationBufferMemory` 不落盘：**关掉浏览器/进程就没了**。长期偏好（SQLite）与短期对话（内存）是两套东西——刷新页面后，如果恢复码还在输入框里，偏好能读回来，但对话历史已经清空。

---

## 10. 常见问题

| 问题 | 排查方向 |
|---|---|
| 跑起来只打印「未配置 LLM_API_KEY / deepseek_API_KEY」 | 没读到密钥：确认在仓库根目录跑、`.env` 里有 `LLM_API_KEY` 或 `deepseek_API_KEY`；不影响 `--mock` |
| 工具结果全是「模拟」 | 没配 `AMAP_API_KEY`（或配了但请求失败）；这是设计内的降级，不是错误 |
| 城市识别成北京 | 只内置了 9 个城市（见 [9.2](#92-只有-9-个城市)）；换其它城市会走默认值 |
| 日期少了/多了一天 | `check_out` 是**离店日**，不含当天。「3 天」= 16/17/18 三天，区间 `16 → 19` |
| 预算没解析出来 | 只支持「预算 5000」这类写法；「预算 1,000」「预算 5 万」被负向断言排除（`graph.py` L91） |
| 刷新页面后上下文没了 | 短期记忆在内存里（见 [9.6](#96-短期记忆只在内存)）；偏好靠恢复码，对话历史不保留 |
| 想清掉长期偏好 | 界面上点「清空会话与偏好」，或删 `.artifacts/user_preferences.db` |
| 界面起不来 | 看是不是 gradio 没装：会打印 `pip install "gradio>=5.0,<6.0"`；或先用 `--selftest` |
| 端口被占 | 加 `--port 7861` |
| 中文/emoji 乱码 | 先 `$env:PYTHONIOENCODING="utf-8"`（或 `chcp 65001`） |

---

## 11. 自查清单

读完 / 跑完这一章，应该能回答：

- [ ] 为什么这一章不收教材的 744 行单文件版？它和模块化版是什么关系？
- [ ] 五个文件之间的依赖方向是什么？为什么 `graph.py` 里没有 `ChatOpenAI(`？
- [ ] 短期记忆（`ConversationBufferMemory`）和长期偏好（SQLite）分别解决什么问题？
- [ ] 为什么 `add_turn` 里要 `del ...[: -(2 * max_turns)]`，而不是「保留最后 N 条」？
- [ ] `save_preferences` 为什么要用 `json_patch` 的 UPSERT，而不是「先读再写」？
- [ ] `ToolInvocation` / `Tool` / `ToolExecutor` 三者的契约分别是什么？为什么 `True` 不算 `int`？
- [ ] 高德失败时，`adcode` 为空为什么能阻止后续两次请求？
- [ ] `check_out` 为什么是「离店日」？「3 天」的区间应该是什么？
- [ ] `plan_source` 的三种取值分别对应什么情况？
- [ ] 界面上的恢复码能做什么、不能做什么？为什么说它不是密码？
- [ ] 没有大模型 key 和没有高德 key，降级行为有什么不同？
- [ ] 要把这一章变成「多城市、多用户、可重启」的应用，至少还缺哪几块？

---

> 相关文档：仓库根目录 [`README.md`](../README.md) ｜ 状态持久化（检查点机制）[`06状态持久化与断点续跑/README.md`](../06状态持久化与断点续跑/README.md) ｜ 多智能体协作 [`07多智能体协作与主管模式/README.md`](../07多智能体协作与主管模式/README.md) ｜ 界面与追踪（上一章的交付形态）[`08界面部署与链路追踪/README.md`](../08界面部署与链路追踪/README.md)
>
> 五份脚本与本文件同目录，本章不引入任何图片素材：两张图都是 mermaid 源码（[2.2](#22-模块依赖)、[2.3](#23-图结构)），直接在 GitHub / VSCode 预览即可。
