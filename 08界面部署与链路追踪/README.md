# 08 界面部署与链路追踪 —— 从脚本到能用的应用

> 本目录三份文件：
> **`customer-support-bot.py`**（453 行）、**`langsmith-trace.png`**（1920×1080，234,558 字节）、**`.gitignore`**（5 行）。
>
> 一句话概括：**前七章的图都在终端里跑，这一章把「状态 + 节点 + 条件边」装进一个能交付的形态——浏览器里的 Gradio 聊天界面、LangSmith 上的调用链路追踪，外加三种 CLI 形态（界面 / 无界面自测 / 全离线），让它在没有浏览器、没有密钥的机器上也能被验证。**

---

## 目录

- [1. 章节定位：图没变，外面包了三层](#1-章节定位图没变外面包了三层)
- [2. 目录结构与图形态](#2-目录结构与图形态)
- [3. 运行准备：三种 CLI 形态](#3-运行准备三种-cli-形态)
- [4. 代码逐段精讲](#4-代码逐段精讲)
- [5. Gradio 界面这一层](#5-gradio-界面这一层)
- [6. LangSmith 追踪这一层](#6-langsmith-追踪这一层)
- [7. 实测输出](#7-实测输出)
- [8. 运行产物](#8-运行产物)
- [9. 与教材第 9 章的差异](#9-与教材第-9-章的差异)
- [10. 密钥与安全提醒](#10-密钥与安全提醒)
- [11. 已知限制与未验证项](#11-已知限制与未验证项)
- [12. 常见问题](#12-常见问题)
- [13. 自查清单](#13-自查清单)

---

## 1. 章节定位：图没变，外面包了三层

01–07 章反复在终端里 `invoke` 各种图，直到 07 章结束，读者手里的东西还是「一个能跑通的脚本」。这一章要回答的是**交付**问题：

| 问题 | 前七章 | 这一章 |
|---|---|---|
| 谁用它 | 你自己在终端里敲 | 浏览器里的普通用户 |
| 怎么知道它跑得好不好 | 看 print | LangSmith 上逐条看节点耗时与模型请求 |
| 怎么在没有界面 / 没有 key 的机器上验证 | 跑一遍看退出码 | `--selftest` + `--mock`，CI 里也能跑 |

图本身其实很简单（意图识别 + 四条出口），本章的含金量在**外面这三层包装**：

```text
          ┌─────────────────────────────────────────┐
          │ 第 3 层：三种 CLI 形态                    │
          │   默认 → Gradio 界面                      │
          │   --selftest → 无界面 5 条用例            │
          │   --mock → 全离线                          │
          ├─────────────────────────────────────────┤
          │ 第 2 层：LangSmith 追踪                   │
          │   有 key 才启用；没有就 nullcontext()      │
          ├─────────────────────────────────────────┤
          │ 第 1 层：LangGraph 图                     │
          │   identify_intent → 条件边 → 四个出口 → END│
          └─────────────────────────────────────────┘
```

一句话：**图是骨架，界面是入口，追踪是可观测性，三种 CLI 是可验证性。**

---

## 2. 目录结构与图形态

### 2.1 文件清单

| 文件 | 行数 / 大小 | 作用 |
|---|---|---|
| [`customer-support-bot.py`](customer-support-bot.py) | 453 行 | 全部逻辑：图、界面、追踪、自测 |
| [`langsmith-trace.png`](langsmith-trace.png) | 1920×1080 / 234,558 字节 | **教材作者**在 LangSmith 网站上的追踪截图（[第 6 节](#6-langsmith-追踪这一层)说明） |
| [`.gitignore`](.gitignore) | 5 行 | 排除 `.artifacts/` 与 `__pycache__/` |

单文件，没有子模块、没有 `requirements-local.txt`、没有配置文件——把工程复杂度压到最低，是「从脚本到应用」这一章刻意的取舍。

### 2.2 图结构

```mermaid
flowchart LR
    S([START]) --> I[identify_intent<br/>意图识别]
    I --> R{route_by_intent<br/>按 intent 查 ROUTING_MAP}
    R -->|faq| F[answer_faq]
    R -->|technical| T[handle_technical]
    R -->|complaint| C[handle_complaint]
    R -->|other / transfer| H[transfer_to_human]
    F --> E([END])
    T --> E
    C --> E
    H --> E
```

这张图有两个和前几章不一样的地方：

1. **条件边用的是 `path_map`**（L322–L326）：路由函数只返回一个「路由键」，具体去哪个节点由 `ROUTING_MAP` 决定。这样路由函数不需要知道节点名，改节点名只改映射表。
2. **四条边都指向 `END`，没有回边**（L327–L332）：这是教材强调的「无循环、单次问答」流程——每个意图处理完就结束，不会回到识别节点，所以不存在递归或死循环。注释里把这个设计意图写明白了，**保留四条 `add_edge(x, END)` 而不是合并成一个出口**，是为了让「四个出口」在图上肉眼可见。

### 2.3 意图与出口的对应关系

这张表很关键，因为 `other` 和 `transfer` 都落到同一个节点：

| 意图 | 谁产生 | 路由到 | 离线回复 |
|---|---|---|---|
| `faq` | 模型 / 关键词 | `answer_faq` | 修改密码话术 |
| `technical` | 模型 / 关键词 | `handle_technical` | 无法启动排查话术 |
| `complaint` | 模型 / 关键词 | `handle_complaint` | 道歉 + 24 小时回电 |
| `other` | 归一化兜底 | `transfer_to_human` | 转人工固定话术 |
| `transfer` | 用户明确要求 | `transfer_to_human` | 转人工固定话术 |

所以实测里 `[other]` 那一条打印的也是转人工话术（首行「非常抱歉，我暂时无法解答你的问题。」）——**不是 bug**，是设计：认不出来的问题宁可转人工，也不让模型瞎答。

---

## 3. 运行准备：三种 CLI 形态

### 3.1 依赖

```bash
# 仓库根目录
pip install -r requirements.txt
```

| 包 | 用途 | 本仓库 `.venv` 实测状态 |
|---|---|---|
| `langgraph` | 建图 | 已装（1.2.22） |
| `langchain-openai` | `ChatOpenAI` | 已装（1.8.0） |
| `langchain-core` | `tracing_v2_enabled` 等 | 已装（1.8.1） |
| `langsmith` | 追踪 SDK（`langchain-core` 会带） | **已装** |
| `gradio` | 网页界面 | **已装 5.50.0**（界面已真启验证，见 [5.3](#53-界面启动实测)）；`requirements.txt` L53–L54 声明的是 `gradio>=5.0,<6.0` |

> ✅ **界面路径已真实验证**：本机 `.venv` 装了 `gradio 5.50.0`，默认端口 `7860` 与 `--port 7861` 两次启动都拿到 HTTP **200**（见 [5.3](#53-界面启动实测)）。脚本仍保留缺依赖时的优雅降级：没装 gradio 时打印安装提示并 `exit 0`（见 [5.4](#54-缺-gradio-时的降级行为)）。

### 3.2 环境变量

在仓库根目录的 `.env` 里配置（模板见 [`../.env.example`](../.env.example)）：

| 变量 | 必填 | 用途 | 默认值 |
|---|---|---|---|
| `LLM_API_KEY` | 是（或回退项） | 网关密钥，**优先级最高** | 无 |
| `deepseek_API_KEY` | 是（或回退项） | 回退密钥 | 无 |
| `LLM_BASE_URL` | 否 | OpenAI 兼容地址 | `https://tokenrhythm.studio/v1` |
| `LLM_MODEL` | 否 | 模型名 | `deepseek-v4.1-flash-1017` |
| `LANGSMITH_API_KEY` | 否 | LangSmith 密钥（也认 `LANGCHAIN_API_KEY`） | 无 → 跳过追踪 |
| `LANGSMITH_PROJECT` | 否 | LangSmith 项目名 | `customer-support-bot` |

```ini
# 最小可用配置（不配 LangSmith 也能跑）
LLM_BASE_URL=https://tokenrhythm.studio/v1
LLM_MODEL=deepseek-v4.1-flash-1017
LLM_API_KEY=你的网关密钥

# 想开追踪再加这两行
# LANGSMITH_API_KEY=lsv2_...
# LANGSMITH_PROJECT=customer-support-bot
```

### 3.3 三种形态对应的命令

先设编码（Windows 中文控制台必需）：

```powershell
$env:PYTHONIOENCODING="utf-8"
```

| 形态 | 命令 | 需要 key | 需要 gradio | 用途 |
|---|---|---|---|---|
| 默认（界面） | `python "08界面部署与链路追踪/customer-support-bot.py"` | 可选（没有就降级离线） | **是** | 真正给人用 |
| 换端口 | 加 `--port 7861` | 同上 | 是 | 端口冲突时 |
| 无界面自测 | `python ".../customer-support-bot.py" --selftest` | 可选 | 否 | 验收 / CI |
| 全离线自测 | `python ".../customer-support-bot.py" --mock --selftest` | 否 | 否 | 无 key、无网络也能跑 |
| 全离线界面 | `python ".../customer-support-bot.py" --mock` | 否 | 是 | 离线演示界面 |

三个开关可以组合（`--mock` 管模型、`--selftest` 管交互形态、`--port` 只管界面端口），互不干扰。

### 3.4 三种形态是怎么分流的

`main()`（L426–L449）最后只有两行决定了形态：

```python
if args.selftest:      # 无界面自测：给 CI / 验收用
    return run_selftest()
return launch_ui(args.port)   # 默认：启动界面
```

而 `--mock` 和「无 key 自动降级」在更早的地方就把 `MOCK_MODE` 置成了 `True`（L435–L439），所以 `--mock --selftest` 和「没有 key 的 `--selftest`」走的是同一条离线路径。

---

## 4. 代码逐段精讲

### 4.1 导入与全局开关（L29–L55）

| 位置 | 内容 |
|---|---|
| L35 | `nullcontext`：未启用追踪时给 `with` 一个空上下文 |
| L36 | `NotRequired`：状态里「节点写入后才存在」的字段用这个声明 |
| L39 | `tracing_v2_enabled`：LangSmith 的追踪上下文 |
| L41 | `END` / `StateGraph` |
| L48–L50 | 三个默认值：网关、模型、**LangSmith 项目名** |
| L52–L55 | 四个全局开关：`MOCK_MODE` / `TRACING_ENABLED` / `_LLM` / `_GRAPH` |

`DEFAULT_PROJECT = "customer-support-bot"`（L50）这行看着不起眼，却是教材的一个坑的修复点：项目名只能有**这一处**来源，环境变量和 `tracing_v2_enabled(project_name=...)` 都从它派生（详见 [9.3](#93-项目名两套改成单一来源)）。

`_LLM` 和 `_GRAPH` 都是 `None`，代表「还没建」——**import 阶段不建图、不建客户端**，这是 [9.6](#96-import-时建图改成惰性获取) 的修复点。

### 4.2 模型配置与惰性客户端（L58–L78）

`resolve_llm_settings()`（L58–L64）沿用全仓库统一口径：`LLM_API_KEY` 优先、回退 `deepseek_API_KEY`；地址与模型名有默认值。

`get_llm()`（L67–L78）是惰性单例，`temperature=0.3`——客服回复允许一点自然语气，但别太飘。**离线模式根本不会调用它**，所以没有密钥也不会在启动阶段抛 `api_key must be set`。

### 4.3 LangSmith 追踪：只在有 key 时启用（L81–L102）

#### 4.3.1 `configure_tracing()`（L81–L95）

```python
key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")
if not key:
    print("ℹ️  未配置 LANGSMITH_API_KEY，本次不启用 LangSmith 追踪（不影响对话）。")
    return False
project = os.getenv("LANGSMITH_PROJECT", DEFAULT_PROJECT)
os.environ["LANGSMITH_TRACING"] = "true"
os.environ["LANGSMITH_API_KEY"] = key
os.environ["LANGSMITH_PROJECT"] = project
os.environ.setdefault("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")
TRACING_ENABLED = True
```

四个细节：

1. **没有 key 就明确跳过**，不把空串写进 `os.environ`（教材的写法会把 `""` 塞进去，SDK 拿到空 key 会直接鉴权报错）；
2. **只有真有 key 才设 `LANGSMITH_TRACING=true`**——追踪开关和 key 同时生效，不会出现「开关开了但没有 key」的半吊子状态；
3. **项目名三处一致**：`os.environ["LANGSMITH_PROJECT"]` 与 `trace_context()` 里的 `project_name` 都读同一个环境变量，而它的默认值来自 `DEFAULT_PROJECT`；
4. **`LANGSMITH_ENDPOINT` 用 `setdefault`**：用户自己配了自建 / 代理地址就不覆盖。

#### 4.3.2 `trace_context()`（L98–L102）

```python
if TRACING_ENABLED:
    return tracing_v2_enabled(project_name=os.getenv("LANGSMITH_PROJECT", DEFAULT_PROJECT))
return nullcontext()
```

返回一个「上下文管理器」而不是布尔值，调用方就可以无条件写 `with trace_context():`（见 `chat_interface` L351）——**启用与不启用，调用方的代码形状完全一样**。这是把可选依赖藏进抽象里的标准手法。

### 4.4 状态结构（L108–L112）

| 字段 | 类型 | 谁写 | 含义 |
|---|---|---|---|
| `user_input` | `str` | 调用方 | 用户这一句话 |
| `chat_history` | `list` | 调用方 | 界面历史（**原始结构**，节点里再渲染） |
| `intent` | `NotRequired[str]` | `identify_intent` | 五选一：`faq` / `technical` / `complaint` / `other` / `transfer` |
| `response` | `NotRequired[str]` | 四个出口节点 | 最终回复 |

`TypedDict` 里一个默认值都没有：`user_input` / `chat_history` 必须由调用方给，`intent` / `response` 用 `NotRequired` 声明「可能还没写」。

### 4.5 意图体系：白名单 + 清洗 + 转人工优先（L119–L177）

#### 4.5.1 三组常量

| 常量 | 位置 | 内容 | 作用 |
|---|---|---|---|
| `MODEL_INTENTS` | L119 | `faq` / `technical` / `complaint` / `other` | 模型只被要求返回这四类 |
| `VALID_INTENTS` | L120 | 上面四类 + `transfer` | `transfer` 是保留类别，**不由模型输出** |
| `CHINESE_INTENT_HINTS` | L123–L129 | 技术 / 故障 / 投诉 / 常见问题 / 其他 | 模型回中文时用来清洗 |
| `TRANSFER_KEYWORDS` | L132 | 转人工 / 人工客服 / 找人工 / 真人客服 / 人工服务 | 命中就短路 |
| `MOCK_RULES` | L135–L139 | 投诉 → 技术 → 常见问题 | 离线关键词表，**顺序即优先级** |

`MOCK_RULES` 的顺序有讲究：投诉词排第一，因为「退款」这种词既像投诉又像常见问题，用户的情绪状态更值得优先响应。

#### 4.5.2 `wants_human()`（L153–L155）

```python
return any(keyword in user_input for keyword in TRANSFER_KEYWORDS)
```

这是**最高优先级**的判断：在 `identify_intent_node` 里，它排在模型调用之前（L221–L222），命中就直接返回 `{"intent": "transfer"}`，连一次模型调用都省了。

#### 4.5.3 `normalize_intent()`（L158–L167）

模型输出是不可信的，这里做两层清洗：

1. 先 `strip().lower()`，再按**英文类别名做子串匹配**——「faq：常见问题」「类型是 technical」这类多余文字都能救回来；
2. 再按中文别名兜一层——模型直接回「技术问题」也能映射成 `technical`；
3. 都认不出来 → `other`，交给转人工分支。

这修掉了教材的「精确匹配」问题：教材只判 `intent in valid_intents`，模型回「faq：常见问题」就掉到 `other` 去了。

#### 4.5.4 `classify_by_rules()`（L170–L177）

离线路径：先判转人工，再按 `MOCK_RULES` 顺序匹配，都不命中返回 `other`。

#### 4.5.5 意图提示词（L142–L150）

`INTENT_PROMPT` 是一个多行字符串，里面只有业务文案、不写注释；结尾停在「用户问题：」，调用时拼上原句（L225：`INTENT_PROMPT + state["user_input"]`）。

### 4.6 聊天历史渲染（L183–L200）

这一节是教材的第三个坑：**Gradio 传进来的 `history` 是对象列表，不能直接塞进 prompt**。教材那么做，等于把 `[{"role": "user", "content": "..."}]` 这样的 Python 结构体拼成字符串丢给模型。

`render_history()` 做三件事：

| 处理 | 说明 |
|---|---|
| 兼容两种历史结构 | 新版 `{"role": ..., "content": ...}`（L189–L193）；旧版 `[用户, 助手]` 二元组（L194–L199） |
| 渲染成文本 | 每行「用户：…」或「助手：…」，空内容跳过 |
| 只取最近 N 轮 | `history[-max_turns:]`，默认 3 轮（L188），避免 prompt 无限膨胀 |

没有历史时返回「（无历史对话）」（L186），而不是空串——这样 prompt 的结构始终完整。

### 4.7 模型调用（L206–L213）

```python
try:
    message = get_llm().invoke(prompt)
    content = message.content
    return content.strip() if isinstance(content, str) else str(content)
except Exception as exc:
    return f"模型调用出错：{exc}"
```

**异常不往外抛**：这是面向用户的应用，一次网络抖不该让整张图崩掉，也不该让界面上出现一坨堆栈。错误变成一句可读文案，继续走完图。

### 4.8 节点函数（L219–L285）

#### 4.8.1 `identify_intent_node`（L219–L226）

三条分支，顺序就是优先级：

```python
if wants_human(...):   return {"intent": "transfer"}     # ① 用户明确要人
if MOCK_MODE:          return {"intent": classify_by_rules(...)}   # ② 离线规则
raw = call_llm(...)    # ③ 在线：一次模型调用
return {"intent": normalize_intent(raw)}
```

三处 `return` 全是**增量 dict**，没有一处写 `state["intent"] = ...` 再 `return state`——这是 [9.1](#91-就地修改-state-改成返回增量-dict) 的修复点。

#### 4.8.2 出口节点共用的回答逻辑（L229–L239）

三个「会调模型」的出口（faq / technical / complaint）共用 `_answer_with_role()`：

```python
if MOCK_MODE:
    return {"response": mock_reply}          # 离线：固定话术
prompt = (
    f"{role_prompt}\n"
    f"最近对话：\n{render_history(state['chat_history'])}\n\n"
    f"用户问题：{state['user_input']}\n\n"
    "请给出你的回答："
)
return {"response": call_llm(prompt)}
```

每个出口只提供两样东西：**角色提示词**和**离线话术**（L242–L269）：

| 节点 | 行号 | 角色设定 | 角色提示词要求 |
|---|---|---|---|
| `answer_faq_node` | L242–L249 | 专业客服助手 | 友好简洁、准确易懂、避免术语 |
| `handle_technical_node` | L252–L259 | 技术支持专家 | 步骤清晰、先概述再分步 |
| `handle_complaint_node` | L262–L269 | 投诉处理专员 | 先道歉、记录投诉、给措施与时限 |

#### 4.8.3 转人工（L273–L285）

`TRANSFER_MESSAGE`（L273–L280）是**写死的固定话术**（含工作时间、电话、邮箱），`transfer_to_human_node`（L283–L285）直接返回它，**不调用模型**——转人工这种兜底路径必须是确定性的。

### 4.9 条件路由：映射只留一份（L293–L307）

```python
ROUTING_MAP = {
    "faq": "answer_faq",
    "technical": "handle_technical",
    "complaint": "handle_complaint",
    "other": "transfer_to_human",
    "transfer": "transfer_to_human",
}
DEFAULT_ROUTE = "transfer"
```

两个设计点：

1. **`ROUTING_MAP` 是唯一来源**：它既被路由函数用（判断合法性），又原样传给 `add_conditional_edges(path_map=...)`（L325）。教材里维护了两份等价字典（`routing_map` 和 `path_map` 各一份），改一处忘一处就是路由 bug。
2. **`DEFAULT_ROUTE` 明确写出默认分支**（L301）：`route_by_intent()`（L304–L307）读不到或认不出意图时返回 `transfer`，最终落到 `transfer_to_human`——「不确定就问人」这条策略在代码里是显式的，不是隐式的 `else`。

### 4.10 建图与惰性获取（L313–L341）

`build_support_graph()`（L313–L333）五步：

```python
graph.add_node("identify_intent", identify_intent_node)
graph.add_node("answer_faq", answer_faq_node)
graph.add_node("handle_technical", handle_technical_node)
graph.add_node("handle_complaint", handle_complaint_node)
graph.add_node("transfer_to_human", transfer_to_human_node)
graph.set_entry_point("identify_intent")
graph.add_conditional_edges(source="identify_intent", path=route_by_intent, path_map=ROUTING_MAP)
graph.add_edge("answer_faq", END)  # 四个出口都直接结束
...
return graph.compile()
```

L327–L328 的两行注释值得读：教材强调这是「无循环、单次问答」，所以四个出口各自直连 `END`，**保留四条边是为了让四个出口在图上可见**，而不是为了凑代码。

`get_support_graph()`（L336–L341）是惰性单例：第一次真要跑图时才 `build_support_graph()`。这样 `import` 这个模块不会有任何副作用（[9.6](#96-import-时建图改成惰性获取)）。

### 4.11 界面回调（L347–L355）

```python
def chat_interface(message: str, history: list) -> str:
    try:
        initial_state = {"user_input": message, "chat_history": history}
        with trace_context():
            result = get_support_graph().invoke(initial_state)
        return result.get("response") or "（没有生成回复，请重试）"
    except Exception as exc:
        return f"处理出错：{exc}\n请检查模型配置或稍后重试。"
```

三层保护：`trace_context()` 让追踪可选、`or` 兜底空回复、`except` 把异常变成用户能看懂的提示。**界面层永远不抛堆栈。**

### 4.12 自测（L362–L382）

`SELFTEST_CASES`（L362–L368）是五条用例，覆盖四种意图 + 一条明确转人工：

| 标签 | 输入 | 期望意图 |
|---|---|---|
| `faq` | 如何修改我的账户密码？ | `faq` |
| `technical` | 我的软件安装后无法启动怎么办？ | `technical` |
| `complaint` | 我对你们的服务非常不满意！ | `complaint` |
| `other` | 帮我写一首关于春天的诗 | `other` |
| `转人工` | 我要转人工客服 | `transfer` |

`run_selftest()`（L371–L382）先打印图里的节点名（L374），再逐条 `invoke` 并把回复**取首行**打印（L379–L380），最后打印完成行并返回 `0`。

首行而不是全文，是有意的：真实模型的回复可能几十行，验收时只需要「走对了分支」这个信号。

### 4.13 入口与形态分流（L426–L449）

| 行号 | 内容 |
|---|---|
| L428–L432 | 三个参数：`--mock` / `--selftest` / `--port`（默认 7860） |
| L434–L439 | 读配置；没有密钥且没 `--mock` → 打印提示并降级 |
| L441–L445 | 打印模式行，调 `configure_tracing()`，打印分隔线 |
| L447–L449 | `--selftest` → `run_selftest()`；否则 → `launch_ui(port)` |

注意 `configure_tracing()` 在自测路径上也会执行——所以 `--selftest` 时你能看到「未配置 LANGSMITH_API_KEY，本次不启用」这句，确认追踪开关的真实状态。

---

## 5. Gradio 界面这一层

### 5.1 `launch_ui()`（L388–L420）

| 步骤 | 行号 | 内容 |
|---|---|---|
| 延迟导入 | L390–L391 | `import gradio as gr` 放在函数内——`--selftest` / `--mock` 不需要这个依赖 |
| 缺依赖降级 | L392–L395 | 打印安装命令 + 提示可用 `--selftest`，返回 `0`（不抛异常） |
| 追踪状态文案 | L397 | 界面描述里显示「已启用 / 未启用（缺 LANGSMITH_API_KEY）」 |
| 聊天界面 | L398–L412 | `gr.ChatInterface` + 标题 + 描述 + 4 条示例问题 |
| 启动参数 | L414–L419 | `server_name="127.0.0.1"`、`server_port=port`、`share=False`、`show_error=True` |

四个启动参数各有原因：

- **只监听 `127.0.0.1`**：不暴露到局域网，避免把没有鉴权的界面开给整个网段；
- **`share=False`**：不生成公网分享链接（Gradio 的 share 会把服务暴露出去）；
- **`show_error=True`**：异常显示在页面上，比看终端日志快；
- **`server_port=port`**：配合 `--port` 解决 7860 被占用的情况。

上面这套 `ChatInterface(...)` + `launch(...)` 的写法在 `gradio 5.50.0` 上**全部有效**，没有参数被改名或删除——`show_error` 也还在。真实启动验证见 [5.3](#53-界面启动实测)。

### 5.2 对话一次发生了什么

```mermaid
sequenceDiagram
    participant U as 浏览器
    participant G as Gradio ChatInterface
    participant C as chat_interface
    participant S as LangGraph
    U->>G: 输入一句话
    G->>C: (message, history)
    C->>S: invoke({user_input, chat_history})
    S->>S: identify_intent → 条件边 → 出口节点
    S-->>C: {intent, response}
    C-->>G: response 文本
    G-->>U: 气泡里显示回复
```

`history` 由 Gradio 自己维护并每轮回传，脚本**不保存任何会话状态**——这既是它的简单之处，也是它的限制（见 [11.5](#115-没有会话记忆与并发控制)）。

### 5.3 界面启动实测

装好 `gradio 5.50.0` 之后真启动过一次，不是「装完就算」：

```powershell
# 1) 后台启动（--mock 只为省掉模型调用，界面行为与在线模式一致）
.venv\Scripts\python.exe "08界面部署与链路追踪\customer-support-bot.py" --mock

# 2) 另开一个终端请求首页
Invoke-WebRequest http://127.0.0.1:7860 -UseBasicParsing
```

请求能通时终端里已经打印了：

```text
🚀 界面启动中：http://127.0.0.1:7860 （Ctrl+C 退出）
```

实测结果：

| 检查项 | 结果 |
|---|---|
| `http://127.0.0.1:7860` 状态码 | **200** |
| 页面字节数 | 约 44.2 KB（实测 44,212–44,214，随启动会话略有几十字节波动，不必当固定值） |
| 页面含 Gradio 前端脚本 | ✅ |
| 页面含标题「客户支持」 | ✅ |
| `--port 7861` 换端口 | 同样 **200**（页面同样约 44.2 KB） |
| 结束进程后端口占用 | `Get-NetTCPConnection -LocalPort 7860` 记录数 **0** |

结论：**默认形态真的能开出一个 Gradio 应用页**，`--port` 换端口同样生效；验证完把进程杀掉，7860 不会残留占用。

> 环境副作用：`gradio 5.50.0` 的依赖约束把 `pydantic` 从 2.14.3 降到 2.12.3、`pandas` 3.1.1 → 2.3.3、`pillow` 13.0.0 → 11.3.0；`pip check` 无冲突，`pandas` + `matplotlib` 冒烟通过。本章脚本不 import 这三个包，前七章的用法也不受影响。

### 5.4 缺 gradio 时的降级行为

本机已经装了 gradio，这条分支是用**拦截 import** 的方式复现的（把 `sys.modules` 里的 `gradio` 置空再调 `launch_ui()`），输出如下：

```text
⚠️  未安装 gradio，无法启动界面。请先执行：pip install "gradio>=5.0,<6.0"
    也可以用无界面方式验证整张图：python customer-support-bot.py --selftest
[exit=0]
```

退出码 `0` 而不是 `1`：缺一个可选依赖不该让整个程序失败，也不该被 CI 判成红灯。

---

## 6. LangSmith 追踪这一层

### 6.1 追踪在代码里的位置

追踪只在**一个地方**起作用——`chat_interface` 里那一行 `with trace_context():`（L351）。图本身、节点函数、路由函数里**没有任何 LangSmith 代码**，这就是 LangChain 系追踪的设计：挂在执行器外面，不侵入业务。

### 6.2 教材作者的真实追踪截图

![教材作者的 LangSmith 追踪截图](langsmith-trace.png)

> 图 ｜ [`langsmith-trace.png`](langsmith-trace.png)（1920×1080，234,558 字节）
>
> **来源说明**：这张图取自教材压缩包 `第9章\Smith网站显示的结果.docx` 内的 `word/media/image1.png`，是**教材作者**在自己的 LangSmith 网站上跑出来的追踪页面截图，**不是本章的运行截图**。本章本机没有 `LANGSMITH_API_KEY`，没有产生任何真实 trace（见 [11.2](#112-没有真实-trace)）。

从这类页面上能看到什么：一次对话被拆成若干 span（图节点一次、模型调用一次），每个 span 有耗时、输入输出、错误状态；节点名就是你在 `add_node` 里起的名字——这也是「节点名要起得有意义」的实际回报。

### 6.3 启用追踪后会设置哪些环境变量

`configure_tracing()`（L81–L95）设置四个：

| 变量 | 值 | 说明 |
|---|---|---|
| `LANGSMITH_TRACING` | `"true"` | 只有真有 key 才设 |
| `LANGSMITH_API_KEY` | 你的 key | 从 `.env` 读，不硬编码 |
| `LANGSMITH_PROJECT` | `LANGSMITH_PROJECT` 或 `customer-support-bot` | 与 `tracing_v2_enabled(project_name=...)` 保持一致 |
| `LANGSMITH_ENDPOINT` | `https://api.smith.langchain.com` | 用 `setdefault`，用户配了就不覆盖 |

### 6.4 没有 key 时

```text
ℹ️  未配置 LANGSMITH_API_KEY，本次不启用 LangSmith 追踪（不影响对话）。
```

对话照常进行，`trace_context()` 返回 `nullcontext()`，`with` 语句空转。**这是本机实测的真实状态。**

---

## 7. 实测输出

三个 CLI 形态、四条路径，全部来自本机真跑（`$env:PYTHONIOENCODING="utf-8"` + `.venv\Scripts\python.exe`）。

### 7.1 `--mock --selftest`（可逐字复现）

```powershell
.venv\Scripts\python.exe "08界面部署与链路追踪\customer-support-bot.py" --mock --selftest
```

```text
============================================================
客户支持聊天机器人｜模式：离线 mock（规则 + 模板）
ℹ️  未配置 LANGSMITH_API_KEY，本次不启用 LangSmith 追踪（不影响对话）。
============================================================
图节点：['identify_intent', 'answer_faq', 'handle_technical', 'handle_complaint', 'transfer_to_human']
[faq] 意图=faq → （离线演示）修改密码可以在「账户设置 → 安全中心 → 修改密码」完成，需要先验证手机号。
[technical] 意图=technical → （离线演示）软件无法启动时，请先确认安装包完整、以管理员身份运行，并查看日志里的第一条报错。
[complaint] 意图=complaint → （离线演示）非常抱歉给你带来不好的体验，我们已记录你的投诉，会在 24 小时内回电跟进。
[other] 意图=other → 非常抱歉，我暂时无法解答你的问题。
[转人工] 意图=transfer → 非常抱歉，我暂时无法解答你的问题。
✅ 自测完成：5 条用例全部跑通
```

退出码 `0`。这条命令**不需要 key、不需要界面依赖**，是验收和 CI 的主入口。

### 7.2 真调网关 `--selftest`

```powershell
.venv\Scripts\python.exe "08界面部署与链路追踪\customer-support-bot.py" --selftest
```

```text
============================================================
客户支持聊天机器人｜模式：在线大模型 deepseek-v4.1-flash-1017
ℹ️  未配置 LANGSMITH_API_KEY，本次不启用 LangSmith 追踪（不影响对话）。
============================================================
图节点：['identify_intent', 'answer_faq', 'handle_technical', 'handle_complaint', 'transfer_to_human']
[faq] 意图=faq → 您好！修改密码一般可以这样操作：
[technical] 意图=technical → ## 解决方案概述
[complaint] 意图=complaint → 非常抱歉给您带来了不好的服务体验，我完全理解您的不满，也感谢您愿意直接向我们反馈。您的意见对我们非常重要。
[other] 意图=other → 非常抱歉，我暂时无法解答你的问题。
[转人工] 意图=transfer → 非常抱歉，我暂时无法解答你的问题。
✅ 自测完成：5 条用例全部跑通
```

退出码 `0`。逐条看：

| 用例 | 意图判定 | 回复首行 | 说明 |
|---|---|---|---|
| faq | `faq` | 「您好！修改密码一般可以这样操作：」 | 模型自行组织，后面是步骤 |
| technical | `technical` | 「## 解决方案概述」 | 角色提示词要求「先给概述」，模型用了 Markdown 标题 |
| complaint | `complaint` | 「非常抱歉给您带来了不好的服务体验…」 | 先道歉，符合角色要求 |
| other | `other` | 转人工固定话术 | 路由到 `transfer_to_human` |
| 转人工 | `transfer` | 转人工固定话术 | 命中关键词，**没调模型** |

真实模型的措辞每次都会变（fixture 不可复现），但**结构稳定**：意图判定一致、首行所属分支一致、`other` / `transfer` 两条永远是固定话术。

### 7.3 无 key 自动降级

把脚本单独拷到一个**上下四级都没有 `.env`** 的临时目录，跑 `--selftest`：

```text
⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。
    在项目根目录 .env 里配置密钥后即可调用真实模型。
============================================================
客户支持聊天机器人｜模式：离线 mock（规则 + 模板）
ℹ️  未配置 LANGSMITH_API_KEY，本次不启用 LangSmith 追踪（不影响对话）。
============================================================
图节点：['identify_intent', 'answer_faq', 'handle_technical', 'handle_complaint', 'transfer_to_human']
[faq] 意图=faq → （离线演示）修改密码可以在「账户设置 → 安全中心 → 修改密码」完成，需要先验证手机号。
……
✅ 自测完成：5 条用例全部跑通
```

退出码 `0`。降级是**自动**的：不传 `--mock` 也能跑，只是打印两行提示后走离线路径。

### 7.4 缺 gradio 时的降级输出

```powershell
.venv\Scripts\python.exe "08界面部署与链路追踪\customer-support-bot.py"
```

```text
============================================================
客户支持聊天机器人｜模式：在线大模型 deepseek-v4.1-flash-1017
ℹ️  未配置 LANGSMITH_API_KEY，本次不启用 LangSmith 追踪（不影响对话）。
============================================================
⚠️  未安装 gradio，无法启动界面。请先执行：pip install "gradio>=5.0,<6.0"
    也可以用无界面方式验证整张图：python customer-support-bot.py --selftest
```

退出码 `0`。当前环境已装 `gradio 5.50.0`，默认启动不会再走到这段——上面是用 import 拦截复现的**降级分支**（见 [5.4](#54-缺-gradio-时的降级行为)）。带 `--mock` 时同样是这段，只是模式行变成「离线 mock（规则 + 模板）」。

---

## 8. 运行产物

脚本**只往 stdout 打印，不写任何文件**：没有检查点、没有日志文件、没有截图。

| 路径 | 说明 |
|---|---|
| `.artifacts/` | 章级产物占位目录，与 06/07 章口径一致（本章目前为空） |
| `__pycache__/` | 跑脚本时自动生成的字节码缓存 |

两者都被章级 [`.gitignore`](.gitignore) 排除（全文 5 行）：

```gitignore
# 08 章运行产物：探针、界面截图、调试日志都不入库
.artifacts/

# 字节码缓存
__pycache__/
```

注意区分：`langsmith-trace.png` **不是**运行产物，它是随章入库的教材素材（讲追踪长什么样），所以**.gitignore 只排 `.artifacts/`，不排 PNG**。

---

## 9. 与教材第 9 章的差异

教材原稿 `LangGraph-Dev-AI-Agent-Code/第9章/customer_support_bot.py`（251 行）能跑，但有一串会在真实环境里咬人的坑。逐条列清。

### 9.1 就地修改 state 改成返回增量 dict

| 项 | 教材版 | 本章 |
|---|---|---|
| 节点写法 | `state["intent"] = ...; return state` | `return {"intent": ...}`（L222 / L224 / L226） |
| 四个出口 | 同样就地改 `state["response"]` | `return {"response": ...}`（L232 / L239 / L285） |

**为什么改**：LangGraph 的节点契约是「返回状态**增量**」，由框架合并。就地改再 `return state` 有三个后患：① 掩盖「字段没在 TypedDict 里声明」的 bug；② 归约器（`add_messages` 之类）拿不到增量，行为异常；③ 换并行分支时会出现同一份 dict 被多节点乱改。

### 9.2 `LANGSMITH_API_KEY ... or ""` → 有 key 才设置

| 项 | 教材版 | 本章 |
|---|---|---|
| 无 key 行为 | `os.environ["LANGSMITH_API_KEY"] = os.getenv(...) or ""` 把**空串**写进环境变量，SDK 随后鉴权报错 | `if not key: 打印提示并 return False`（L85–L87） |
| 追踪开关 | 直接开 | `LANGSMITH_TRACING="true"` 只在有 key 时设（L89） |
| 调用方 | 可能直接 `with tracing_v2_enabled(...)` | `trace_context()` 返回 `nullcontext()` 兜底（L98–L102） |

**为什么改**：「设置了空 key」比「没设置」更糟——前者让 SDK 以为要追踪，然后在后台报鉴权失败，日志里全是噪音，用户还搞不清是自己的问题还是网络问题。

### 9.3 项目名两套改成单一来源

| 项 | 教材版 | 本章 |
|---|---|---|
| 项目名 | `LANGCHAIN_PROJECT="客户支持聊天机器人-无递归版"` 一套，`tracing_v2_enabled(project_name="客户支持聊天机器人")` 另一套 | `DEFAULT_PROJECT = "customer-support-bot"`（L50）唯一来源，环境变量与 `project_name` 都从它派生（L88 / L91 / L101） |

**为什么改**：两套项目名会让 trace 分裂到两个项目里，排查时你在一片里找不到另一半记录。

### 9.4 Gradio history 直接塞进 prompt → 显式渲染

| 项 | 教材版 | 本章 |
|---|---|---|
| 历史 | `chat_history` 对象直接进 prompt 字符串 | `render_history()`（L183–L200）渲染成「用户：/助手：」文本 |
| 轮数 | 全量 | 最近 3 轮（`max_turns=3`，L188） |
| 结构兼容 | 只认一种 | 新版 dict 与旧版二元组都认（L189–L199） |

**为什么改**：`history` 里是 `{"role": ..., "content": ...}` 字典或二元组，拼进 prompt 会变成一段 Python 字面量——模型能看懂一部分，但要么浪费 token，要么把你的角色标记当正文。显式渲染才可控。

### 9.5 意图精确匹配 → 子串清洗 + 中文别名

| 项 | 教材版 | 本章 |
|---|---|---|
| 判定 | `intent in valid_intents` 精确相等 | `normalize_intent()`（L158–L167）先子串、再中文别名、最后 `other` |
| 例子 | 模型回「faq：常见问题」→ 判成 `other` → 转人工 | 能正确还原成 `faq` |

**为什么改**：提示词要求「只返回类别名」是请求，不是保证。工程上必须假设模型会多说几个字。

### 9.6 import 时建图改成惰性获取

| 项 | 教材版 | 本章 |
|---|---|---|
| 建图 | 模块级 `support_graph = build_support_graph()`，import 即执行 | `get_support_graph()`（L336–L341）第一次用时才建 |
| 客户端 | 同样可能在模块级创建 | `get_llm()`（L67–L78）惰性；`--mock` 完全不建 |

**为什么改**：import 有副作用的模块不能安全地被别的代码引用（测试、打包、`--help` 都会触发建图）；`--mock` 时更不该构造客户端。

### 9.7 `routing_map` 与 `path_map` 重复 → 一份映射

| 项 | 教材版 | 本章 |
|---|---|---|
| 映射 | 路由函数里一份 `routing_map`，`add_conditional_edges(path_map=...)` 又一份 | `ROUTING_MAP`（L293–L299）唯一来源，传给 `path_map`（L325）；`DEFAULT_ROUTE`（L301）显式声明默认分支 |

**为什么改**：两份等价字典是典型的「改一处忘一处」bug 温床；默认分支写出来也比隐式 `else` 更容易读。

### 9.8 四个 `add_edge(x, END)` 保留并注释原因

| 项 | 教材版 | 本章 |
|---|---|---|
| 出口边 | 四条 `add_edge(x, END)` | 保留（L329–L332） |
| 注释 | 无 | L327–L328 写明「教材强调无循环、单次问答，每个意图处理完即结束」 |

**为什么保留**：合并成一个虚拟出口节点确实更「省」，但会让图上看不出「四个意图分支各自结束」这个教学点。这一章的目标是让人一眼看懂结构，所以选可读性。

### 9.9 其他改动

| 项 | 教材版 | 本章 |
|---|---|---|
| 模型客户端 | `dashscope` / `Generation.call` | 全部删除，统一 `ChatOpenAI` + 网关（同 01–07 章口径） |
| CLI 形态 | 只有「跑起来」（默认启界面） | 三种：界面 / `--selftest` / `--mock`，可组合 |
| 界面依赖 | 顶层 `import gradio` | 延迟导入（L391），缺依赖优雅降级、exit 0；本机已装 `gradio 5.50.0`，降级分支仍保留并用 import 拦截验证过 |
| 追踪上下文 | 直接 `with tracing_v2_enabled(...)` | `trace_context()` 返回 `nullcontext()` 兜底（L98–L102） |
| 自测 | 无 | 5 条用例 + 图节点打印（L362–L382） |
| 异常处理 | 模型异常可能冒到界面 | `call_llm` 捕获并返回可读文案（L206–L213） |

---

## 10. 密钥与安全提醒

- 教材 `第9章/.env` 里有**真实密钥**，本章目录**不收录** `.env`；`load_dotenv()` 只会向上找到仓库根目录的 `.env`。
- 脚本里**没有硬编码密钥**：大模型 key 走 `resolve_llm_settings()`，LangSmith key 走 `os.getenv("LANGSMITH_API_KEY")`。
- 本文所有实测输出均来自本机真跑，**不含 key、不含请求头、不含 LangSmith token**。
- `langsmith-trace.png` 取自**教材作者的 LangSmith 页面**，属于第三方截图：它展示的是追踪界面结构，发布时请自行确认其中是否含作者的账号、项目名等信息。
- 界面默认只监听 `127.0.0.1` 且 `share=False`：**不要为了「让别人也能访问」把它改成 `0.0.0.0`**，脚本没有任何鉴权。
- 提交前自查：

  ```bash
  git status --short
  git diff --cached | grep -nE 'sk-[A-Za-z0-9_-]{16,}|lsv2_|ark-[a-f0-9]{8}-|LTAI|tvly-|gho_'
  ```

---

## 11. 已知限制与未验证项

### 11.1 gradio 已安装，界面已真启验证

本机 `.venv` 现在装的是 **gradio 5.50.0**（配套 `gradio-client 1.14.0`）：默认 `7860` 与 `--port 7861` 两次启动都返回 HTTP **200**，页面里能读到 Gradio 前端脚本与「客户支持」标题，验证完进程已杀、端口已释放（见 [5.3](#53-界面启动实测)）。

安装过程不算顺利：直连 PyPI 与阿里云 / 清华镜像多次卡在下载阶段（`gradio 6.32.0` 的 31.4 MB wheel 下到一半没有 TCP 连接），最后用「先解析索引 → 可断点续传下载 wheel（约 63 MB）→ `pip install --no-deps` 装本地轮子」的方式完成，成功路径约 10 分钟。

`gradio 5.50.0` 与脚本现有写法完全兼容：`gr.ChatInterface(fn=..., title=..., description=..., examples=...)` 和 `iface.launch(server_name=..., server_port=..., share=False, show_error=True)` 都没有参数被改名或删除，**代码零改动**（脚本仍是 453 行 / 22,201 字节）。

缺依赖的降级分支仍然保留，且已用 import 拦截复现验证（见 [5.4](#54-缺-gradio-时的降级行为)）：没装 gradio 时打印安装提示与 `--selftest` 替代路径，退出码 `0`。

### 11.2 没有真实 trace

本机没有 `LANGSMITH_API_KEY`，所以 LangSmith 这条路只验证了：

- **无 key 跳过**：打印「未配置 LANGSMITH_API_KEY，本次不启用…」，对话照常（实测，见 [7.1](#71---mock---selftest可逐字复现)）；
- **有 key 时的配置分支正确**：设一个假 `LANGSMITH_API_KEY` 调 `configure_tracing()`，实测返回 `True`，并写入 `LANGSMITH_TRACING=true`、`LANGSMITH_PROJECT=customer-support-bot`、`LANGSMITH_ENDPOINT=https://api.smith.langchain.com`；此时 `trace_context()` 返回的是真实的上下文管理器（不是 `nullcontext()`），项目名与 `tracing_v2_enabled(project_name=…)` 一致。

**没有产生任何真实 trace**，所以「追踪页面上能看到节点耗时」这件事在本章是**引用教材截图**说明的（[6.2](#62-教材作者的真实追踪截图)），不是本机实证。

### 11.3 截图只做了格式校验，没有目视核对内容

`langsmith-trace.png` 实测为 **PNG / 1920×1080 / 234,558 字节**，与教材 docx 里的 `word/media/image1.png` 一致。但当前模型**不支持图像输入**，所以图里画的到底是哪个项目的哪次调用，没有做内容级核对——文中对它的描述只到「它是教材作者的追踪页面截图」这一层。

### 11.4 真模型的回复风格没做清洗

实测 `[technical]` 的回复首行是 `## 解决方案概述`——模型按角色提示词用了 Markdown 标题。在 Gradio 里会按 Markdown 渲染（看起来还行），但没有做统一格式化。如果要做「回复必须纯文本」的产品，需要在 `call_llm` 之后加一层清洗。

### 11.5 没有会话记忆与并发控制

- 每一轮 `invoke` 都是**全新状态**（`chat_history` 由 Gradio 传进来再渲染，框架侧没有 checkpointer），关掉浏览器再打开就是新对话；
- 没有 `thread_id`、没有 `MemorySaver`，所以也不支持「接着上次聊」；
- Gradio 单进程默认配置下，多个用户共享同一个进程，没有会话隔离与限流。

要把「多轮记忆 + 多用户隔离」补上，需要 06 章的检查点能力（`thread_id` 按会话分配）。

---

## 12. 常见问题

| 问题 | 排查方向 |
|---|---|
| 启动后只打印「未安装 gradio」 | 说明当前环境又缺依赖（换了解释器 / 卸过包）：`pip install "gradio>=5.0,<6.0"`（本机实测 5.50.0 可用）；或先用 `--selftest` 验证图 |
| 没有弹浏览器 / 端口被占 | 换 `--port 7861`；确认脚本仍在运行（`launch` 是阻塞调用） |
| 打印「自动切换为离线 mock 模式」 | 没读到密钥：确认在仓库根目录跑、`.env` 里有 `LLM_API_KEY` 或 `deepseek_API_KEY` |
| 界面里显示「处理出错：…」 | 看提示里的异常信息；常见是密钥失效或网关不可达 |
| 追踪页面里没有记录 | 确认设置了 `LANGSMITH_API_KEY`；没有 key 时会明确打印「未启用」 |
| trace 跑到别的项目里 | 检查 `LANGSMITH_PROJECT`；本章只有 `DEFAULT_PROJECT` 一处来源，若外部环境变量覆盖了它就会跑偏 |
| 意图总被判成 `other` | 在线时模型可能在解释而不是返回类别；`normalize_intent` 已做子串 + 中文别名清洗，仍失败就检查提示词输出 |
| 用户说「转人工」但没转 | 检查 `TRANSFER_KEYWORDS`（L132）里有没有覆盖这种说法 |
| 多轮对话里模型不记得上文 | 本章无 checkpointer；`chat_history` 只渲染最近 3 轮（L188） |
| `--port` 不生效 | 只有界面形态才用端口；`--selftest` 不启服务 |

---

## 13. 自查清单

读完 / 跑完这一章，应该能回答：

- [ ] 这一章相比 07 章，图本身变复杂了吗？变的是什么？
- [ ] 为什么节点的返回值必须是「增量 dict」，而不能就地改 `state` 再 `return state`？
- [ ] 无 LangSmith key 时，为什么**不能**把空串写进 `LANGSMITH_API_KEY`？
- [ ] `trace_context()` 返回 `nullcontext()` 有什么好处？调用方因此可以怎么写？
- [ ] 项目名为什么只能有一处来源？两套会造成什么后果？
- [ ] Gradio 的 `history` 为什么不能直接拼进 prompt？`render_history` 做了哪三件事？
- [ ] `normalize_intent` 的两层清洗分别解决什么情况？
- [ ] `ROUTING_MAP` 为什么可以直接当 `path_map` 用？`DEFAULT_ROUTE` 的意义是什么？
- [ ] `other` 和 `transfer` 都路由到同一个节点，为什么这样设计？
- [ ] 四个出口为什么各写一条 `add_edge(x, END)` 而不是合并？
- [ ] `gradio` 为什么放在函数里 import？缺依赖时为什么返回 `0` 而不是 `1`？
- [ ] `--selftest` 为什么只打印回复首行？
- [ ] 要把这一章变成「有记忆、多用户」的应用，应该接哪一章的能力？

---

> 相关文档：仓库根目录 [`README.md`](../README.md) ｜ 工作流形态 [`04智能体工作流/智能体工作流代码详解.md`](../04智能体工作流/智能体工作流代码详解.md) ｜ 状态持久化（多轮记忆的基础）[`06状态持久化与断点续跑/README.md`](../06状态持久化与断点续跑/README.md) ｜ 多智能体协作 [`07多智能体协作与主管模式/README.md`](../07多智能体协作与主管模式/README.md)
>
> 本章唯一一张图片是 [`langsmith-trace.png`](langsmith-trace.png)（教材作者的 LangSmith 截图，见 [6.2](#62-教材作者的真实追踪截图)）；图结构本身用 mermaid 源码表示，无其他图片素材。
