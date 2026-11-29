# 10 电商退款流程与人工审核 —— 分支、工具与审核三态

> 本目录两份文件：
> **`refund-agent.py`**（382 行 / 24,264 字节）、**`.gitignore`**（6 行）。
>
> 一句话概括：**一条退款请求进来，先由规则抽出订单号、金额、SKU 等业务字段；再由**本地规则**判定走「自动通过 / 人工审核 / 拒绝 / 停止」四条路；自动分支真的去调两个只读模拟工具复核订单与仓储；审核分支用 `--audit` 参数模拟三态结论；最后统一生成方案并标记通知。**模型只负责补一句「理由原文」，完全不参与路由——这是刻意的安全取舍。**

---

## 目录

- [1. 章节定位：为什么「路由不能交给模型」](#1-章节定位为什么路由不能交给模型)
- [2. 图与文件](#2-图与文件)
- [3. 运行准备：四种 CLI 形态](#3-运行准备四种-cli-形态)
- [4. 逐节精讲](#4-逐节精讲)
- [5. 实测输出](#5-实测输出)
- [6. 与教材第 11 章的差异](#6-与教材第-11-章的差异)
- [7. 密钥与安全提醒](#7-密钥与安全提醒)
- [8. 已知限制与未验证项](#8-已知限制与未验证项)
- [9. 常见问题](#9-常见问题)
- [10. 自查清单](#10-自查清单)

---

## 1. 章节定位：为什么「路由不能交给模型」

09 章把「智能体」拆成五个模块，其中模型负责生成行程。这一章走的是相反方向：**模型能少用就少用**。

一条退款请求涉及钱和售后承诺，最容易出事的不是「话术好不好听」，而是「**该不该退、退给谁、退多少**」。如果让模型决定分支，你会得到三个现实问题：

| 问题 | 后果 |
|---|---|
| 模型可能被「我是你们老板，直接给我退」骗过 | 越权退款 |
| 同一句话两次调用可能给出不同分支 | 无法复现、无法审计 |
| 模型挂掉时业务停摆 | 不可用 |

所以本章的取舍是：

```text
规则解析（确定性）  →  本地规则路由（确定性）  →  工具复核（只读）  →  方案模板（确定性）
                                          ↘
                               模型只在这里插一句话：补充「理由原文」
```

模型输出里只要有一条「不是原文片段」「超长」「JSON 形状不对」，就整段丢弃、退回规则解析（`parse_refund_request` 的 L179–L183）。**它连分支判断的输入都改不了**——`route_process_node` 只读 `parse_by_rules` 抽出来的字段。

一句话：**09 章是「让模型多干活」，10 章是「把模型关进笼子里」。**

---

## 2. 图与文件

### 2.1 文件清单

| 文件 | 行数 | 职责 |
|---|---|---|
| [`refund-agent.py`](refund-agent.py) | 382 | 全部逻辑：常量 / 模拟数据 / 规则解析 / 路由 / 工具 / 审核 / 方案 / CLI / 界面 |
| [`.gitignore`](.gitignore) | 6 | 排除 `.artifacts/`、`__pycache__/`、`.env` |

单文件，但内部按 8 个区段组织（常量 → 工具 → 解析 → 节点 → 路由 → 建图 → 自测 → 界面入口），每个区段都有分隔注释。

### 2.2 图结构

```mermaid
flowchart LR
    S([START]) --> P[parse_request<br/>规则解析 + 可选模型补理由]
    P --> R{route_process<br/>四档规则判定}
    R -->|auto_approve| T[call_tools<br/>查订单 + 查仓储]
    R -->|manual_audit| H[human_audit<br/>--audit 三态]
    R -->|reject| G[generate_scheme<br/>生成方案]
    R -->|stopped| E([END])
    T --> G
    H --> G
    G --> N[notify_user<br/>标记通知]
    N --> E
```

| 节点 | 行号 | 职责 |
|---|---|---|
| `parse_request` | L203–L205 | 调 `parse_refund_request()` 抽字段 |
| `route_process` | L208–L229 | 四档判定（含 stopped） |
| `call_tools` | L238–L244 | 只读复核订单与仓储 |
| `human_audit` | L247–L249 | 用 `--audit` 模拟人工结论 |
| `generate_scheme` | L252–L269 | 按分支套模板 |
| `notify_user` | L272–L274 | 只置本地布尔值 |

图里有个**容易忽略的细节**：`route_process` 的 `stopped` 分支**不连任何节点**，直接返回 `END`（见 4.4 的 `process_router`）。所以「停止」路径不会有方案、也不会置通知——这正好满足「数据不全时绝不自动退款」。

### 2.3 一次请求的处理时序

```mermaid
sequenceDiagram
    participant U as 用户 / 界面
    participant G as LangGraph
    participant R as 规则解析
    participant L as 网关模型（可选）
    participant T as 只读工具
    U->>G: 退款请求文本
    G->>R: parse_request
    R-->>G: order_id / amount / sku / 状态 / 理由
    R->>L: 只提取「理由原文」片段
    L-->>R: {"reason": "..."} 或失败
    G->>G: route_process（本地规则，无模型）
    alt auto_approve
        G->>T: mock_order_query + mock_warehouse_query
        T-->>G: 订单/仓储事实
        G->>G: 二次核验「都未发货」才自动通过
    else manual_audit
        G->>G: human_audit（--audit 三态）
    else reject / stopped
        G->>G: 直接生成方案 / 结束
    end
    G->>G: generate_scheme → notify_user
    G-->>U: 纯文本方案 + 处理分支 + 通知状态
```

---

## 3. 运行准备：四种 CLI 形态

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
| `openai` | 捕获 `APIError` | 已装 |
| `python-dotenv` | 加载 `.env` | 1.2.4 |
| `gradio` | 界面（`requirements.txt` L54 声明 `gradio>=5.0,<6.0`） | 5.50.0 |
| 标准库 | `argparse` / `json` / `re` / `decimal` / `functools` / `typing` | — |

**不需要额外安装**：金额用标准库 `Decimal` 做精确比较，界面用已装的 `gradio`。

### 3.2 环境变量

在仓库根目录的 `.env` 里配置（模板见 [`../.env.example`](../.env.example)）：

| 变量 | 必填 | 用途 | 默认值 |
|---|---|---|---|
| `LLM_API_KEY` | 否（不配就离线） | 网关密钥，**优先级最高** | 无 |
| `deepseek_API_KEY` | 否 | 回退密钥 | 无 |
| `LLM_BASE_URL` | 否 | OpenAI 兼容地址 | `https://tokenrhythm.studio/v1` |
| `LLM_MODEL` | 否 | 模型名 | `deepseek-v4.1-flash-1017` |

```ini
LLM_BASE_URL=https://tokenrhythm.studio/v1
LLM_MODEL=deepseek-v4.1-flash-1017
LLM_API_KEY=你的网关密钥
```

**没有 key 也能完整跑通**：`init_llm()` 打印一行提示后返回 `None`，解析直接走规则（`source` 记为「规则」）。

### 3.3 四种形态对应的命令

先设编码（Windows 中文控制台必需）：

```powershell
$env:PYTHONIOENCODING="utf-8"
```

| 形态 | 命令 | 说明 |
|---|---|---|
| 默认（界面） | `python "10电商退款流程与人工审核/refund-agent.py"` | 起 Gradio，`127.0.0.1:7860` |
| 换端口 | 加 `--port 7861` | 7860 被占用时 |
| 无界面自测 | `python ".../refund-agent.py" --selftest` | 三条用例跑完 exit 0 |
| 全离线自测 | `python ".../refund-agent.py" --mock --selftest` | 不构造客户端 |
| 指定审核结论 | 加 `--audit approve / reject / pending` | 默认 `approve` |

```bash
# 1) 界面（默认 127.0.0.1:7860）
python 10电商退款流程与人工审核/refund-agent.py

# 2) 无界面自测：三条用例，打印「分支 → 工具 → 方案首行」
python 10电商退款流程与人工审核/refund-agent.py --selftest

# 3) 全离线：规则解析，不构造 ChatOpenAI
python 10电商退款流程与人工审核/refund-agent.py --mock --selftest

# 4) 模拟「人工审核中」/「人工审核拒绝」
python 10电商退款流程与人工审核/refund-agent.py --mock --selftest --audit pending
python 10电商退款流程与人工审核/refund-agent.py --mock --selftest --audit reject
```

### 3.4 参数与分流的实现

`main()`（L360–L378）：

| 行号 | 动作 |
|---|---|
| L362–L367 | 四个参数：`--mock` / `--selftest` / `--audit`（`choices` 限定三态）/ `--port` |
| L368–L369 | 端口范围校验（1–65535），非法直接 `parser.error` |
| L370–L371 | **非 `--mock` 才** `load_dotenv()` |
| L372 | `init_llm(args.mock)`：离线返回 `None` |
| L374 | 打印模式行（`离线 mock` 或 `在线网关 <model>`） |
| L375 | 只有真正运行才建图 |
| L376–L378 | `--selftest` → 终端跑用例；否则 → 起界面 |

---

## 4. 逐节精讲

### 4.1 常量与模拟数据（L20–L70）

| 常量 | 行号 | 作用 |
|---|---|---|
| `AUTO_APPROVE_LIMIT` | L20 | `Decimal("500")`：**小额分界线**，`< 500` 才可能自动通过 |
| `UNSHIPPED` / `SHIPPED` / `USED` / `UNUSED` / `UNKNOWN` | L21–L25 | 状态取值，全部字符串常量，避免魔法值散落 |
| `QUALITY_ISSUE` | L26 | 质量申诉标记 |
| `DEFAULT_BASE_URL` / `DEFAULT_MODEL` | L27–L28 | 网关默认值 |
| `Audit` / `AUDIT_RESULTS` | L30–L31 | 三态枚举 + 中文映射，同时当 CLI `choices` |
| `REFUND_RULES` | L32–L36 | 分支 → 一句人话说明（界面展示用） |

`ORDERS`（L49–L55）是**权威订单表**，5 笔订单覆盖了所有分支边界：

| 订单号 | 实付 | 发货状态 | 商品 | 用途 |
|---|---|---|---|---|
| `O10001` | 499 | 未发货 | 智能水杯 | 小额自动通过（< 500） |
| `O10002` | 599 | 已发货 | 蓝牙耳机 | 人工审核（大额 / 已发货） |
| `O10003` | 399 | 已发货 | T恤 | 拒绝（已使用无质量问题） |
| `O10004` | **499.99** | 未发货 | 行李箱 | 边界：499.99 仍算小额 |
| `O10005` | **500** | 未发货 | 台灯 | 边界：500 不再算小额 |

`WAREHOUSE`（L56–L62）是独立的仓储表，**故意与订单表分开存**——自动分支要拿订单里的 SKU 去查仓储，两个数据源对上了才算核验通过。

`EXAMPLES`（L65–L69）三条样例同时驱动界面按钮和终端自测；`TOOL_NAMES`（L70）固定工具展示顺序。

### 4.2 状态契约（L73–L98）

两个 `TypedDict` 分工明确：

| 类型 | 行号 | 字段 |
|---|---|---|
| `ParsedInfo` | L73–L84 | `order_id` / `refund_amount` / `product_sku` / `order_status` / `product_status` / `refund_reason` / `model_reason` / **`source`** |
| `RefundState` | L86–L98 | `user_query` / `audit` + 6 个 `NotRequired` 结果字段 |

三个设计点：

1. **`source` 字段**（L83）：取值 `规则` / `网关` / `规则兜底`——实测输出里能看到它，方便区分「这次到底是规则还是模型解析的」；
2. **结果字段全是 `NotRequired`**：节点只写自己负责的字段，没走过的分支就是「不存在」，而不是空串；
3. **`refund_amount` 用字符串**（L77）：`Decimal` 不能直接进 JSON，落成字符串既保精度又可序列化，路由时再 `Decimal(amount_text)`（L220）。

### 4.3 规则解析 `parse_by_rules()`（L100–L144）

这是全章最「密」的一段，逐块看：

| 步骤 | 行号 | 规则 |
|---|---|---|
| 订单号 | L103 | 正则 `(?<![A-Z0-9])O[0-9]+(?![A-Z0-9])`，**多个订单号视为歧义**（L136 只在恰好 1 个时采用，否则空串） |
| SKU | L104 | 同理，多 SKU 直接标记 `"!"`（L138），路由处会判定不符 |
| 金额 | L106–L109 | 支持「金额499」「退款499元」「￥499」三种写法；**多个不同金额视为缺失**（L109 只有 `len(normalized) == 1` 才取值） |
| 金额格式 | L111 | 最多两位小数，支持合法的千分位（正则见下方代码块） |
| 发货状态 | L113–L118 | **先判否定**：「还没发货」「未发货」优先于「已发货」，避免子串误判 |
| 使用状态 | L120–L125 | 同样先判「未使用 / 没穿过」 |
| 退款理由 | L126–L134 | 先把「不是质量问题」这类**否认短语剔除**（L128），再判质量申诉；否则看「七天无理由」；都不命中才是 `UNKNOWN` |

金额格式那条正则是（L111）：

```python
valid_amount = re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?", amount)
```

`-?` 允许负数（路由处会拒绝），`\d+` 或 `\d{1,3}(?:,\d{3})+` 二选一（普通整数或合法千分位），`(?:\.\d{1,2})?` 最多两位小数。

三个「宁可停止也不猜」的点：

- **多订单号 → 空串**（L136）：绝不默认关联第一条；
- **多个不同金额 → 空串**（L109）：绝不挑一个最像的；
- **订单号缺失绝不写成示例号**（L135 注释）：教材的 mock 永远返回 `O10001`，本章反着来——**没给就是没给**。

### 4.4 模型调用与解析（L147–L184）

#### 4.4.1 `init_llm()`（L147–L162）

| 顺序 | 行号 | 行为 |
|---|---|---|
| ① 显式离线 | L149–L150 | 直接 `None`，连环境变量都不读 |
| ② 读密钥 | L151 | `LLM_API_KEY` 优先、回退 `deepseek_API_KEY`，两边 `strip()` |
| ③ 无密钥 | L152–L154 | 打印固定提示（只打变量名，不打值） |
| ④ 构造 | L155–L162 | `temperature=0`、`timeout=15`、`max_retries=0` |

`temperature=0` 是刻意的：本章要的是「把原文片段抄出来」，不是创作。

#### 4.4.2 `parse_refund_request()`（L165–L184）

```text
① parsed = parse_by_rules(text)        # 先准备一份可用的规则结果
② llm is None → 直接返回              # 离线
③ 拼提示词，要求只返回 {"reason": "..."}
④ 调模型 → 严格校验 JSON 形状
⑤ 三道内容校验：是 str、≤120 字、必须是原文子串
⑥ 任何一步失败 → {**parsed, "source": "规则兜底"}
⑦ 成功 → {**parsed, "source": "网关", "model_reason": reason}
```

第 ⑤ 步的 `reason not in text`（L179）是这条链最关键的一行：**模型编的理由一律丢弃**。因为模型可能「合理地」编一句「用户说商品有划痕」，而原文里根本没有——这种理由一旦进了界面，就成了对用户的误导。

### 4.5 路由 `route_process_node()` 与 `process_router()`（L208–L235）

四档规则按**固定顺序**判断（顺序本身就是优先级）：

| 顺序 | 条件 | 分支 | 行号 |
|---|---|---|---|
| 1 | 订单号缺失 | `stopped`「请提供一个明确的订单号」 | L212–L213 |
| 2 | 订单不存在 | `stopped`「模拟订单库未找到该订单」 | L215–L216 |
| 3 | 金额缺失 | `stopped`「请提供一个明确的退款金额，最多两位小数」 | L218–L219 |
| 4 | 金额 ≤ 0 或 > 实付 | `stopped`「退款金额需大于零且不超过模拟实付额」 | L221–L222 |
| 5 | SKU 与订单不符 | `stopped`「请求中的 SKU 与模拟订单不符或不唯一」 | L223–L224 |
| 6 | **金额 < 500 且未发货** | `auto_approve` | L225–L226 |
| 7 | 已使用且非质量问题 | `reject` | L227–L228 |
| 8 | 其余 | `manual_audit` | L229 |

**第 6 条必须在第 7 条之前**：否则「已使用的小额未发货」会先被拒绝规则吃掉。这就是「顺序即优先级」，也是 09 章 `MOCK_RULES` 同一个套路。

`process_router()`（L232–L235）只做一件事：把分支名映射成**下一个节点的名字**。

```python
branches = {
    "auto_approve": "call_tools",
    "manual_audit": "human_audit",
    "reject": "generate_scheme",
}
return branches.get(state.get("process_branch", ""), END)
```

注意它返回的是 `END` **常量本身**，不是字符串 `"END"`。所以建图时 `path_map` 必须**再写一遍** `END: END`（L292），否则 LangGraph 找不到目标——这是本章唯一一个「必须写两遍」的地方，L292 的注释专门解释了原因。

### 4.6 工具与审核（L187–L249）

#### 4.6.1 两个只读工具

| 工具 | 行号 | 输入 | 输出 |
|---|---|---|---|
| `mock_order_query` | L187–L192 | 订单号 | 成功：`order_id/sku/paid/shipment/product`；失败：`{"success": False, "message": ...}` |
| `mock_warehouse_query` | L195–L200 | SKU | 成功：`{sku, shipment}`；失败：`{"success": False, ...}` |

**未知订单返回 `success: False`**（L190–L191），而不是像教材那样「不管问什么都返回 499/599 的假数据」——这样上层才能区分「查到了」和「没查到」。

#### 4.6.2 `call_tools_node()`（L238–L244）

```python
order = mock_order_query(state["parsed_info"]["order_id"])   # 不信任用户自述
results = {TOOL_NAMES[0]: order}
if order["success"]:
    results[TOOL_NAMES[1]] = mock_warehouse_query(order["sku"])  # 用订单里的 SKU 查仓储
return {"tool_results": results}
```

**为什么用订单里的 SKU 而不是用户给的 SKU**：用户可能瞎填 SKU，但订单是权威的。仓储查询必须跟着订单走。

#### 4.6.3 `human_audit_node()`（L247–L249）

```python
return {"audit_result": AUDIT_RESULTS[state["audit"]]}
```

一行，但含义是：**审核结论由启动参数决定**（`approve` / `reject` / `pending`），不是模型编的、也不是写死的。教材这里硬编码「审核通过：商品未发货，同意退款」（L210），本章改成三态，才能测出「审核中」和「拒绝」两条路径。

### 4.7 方案与通知（L252–L274）

`generate_scheme_node()`（L252–L269）按分支套模板：

| 分支 | 方案首行 | 正文 |
|---|---|---|
| `auto_approve` + 二次核验通过 | `退款方案（自动通过）` | 「模拟订单和仓储均确认未发货。」 |
| `auto_approve` + 核验失败 | `退款方案（核验失败）` | 「模拟订单或仓储缺失，或发货状态核对未通过。」 |
| `reject` | `退款方案（拒绝）` | 「商品已使用且未申报质量问题。」 |
| `manual_audit` + `approve` | `退款方案（人工审核通过）` | 「模拟人工审核结果为「审核通过」。」 |
| `manual_audit` + `reject` | `退款方案（人工审核拒绝）` | 「模拟人工审核结果为「审核拒绝」。」 |
| `manual_audit` + `pending` | `退款方案（审核中）` | 「模拟人工审核结果为「审核中」。」 |

**自动分支的二次核验**（L257–L263）是本章的安全要点：

```python
if all(item.get("success") and item.get("shipment") == UNSHIPPED for item in (order, warehouse)):
    title, body = "退款方案（自动通过）", "模拟订单和仓储均确认未发货。"
else:
    title, body = "退款方案（核验失败）", "模拟订单或仓储缺失，或发货状态核对未通过。"
```

**路由判定过一遍、方案生成再核一遍**——两次都通过才写「自动通过」。这样即使路由逻辑将来被改错，方案层也不会默默放款。

`notify_user_node()`（L272–L274）只做一个布尔标记：`bool(state.get("refund_scheme"))`。**没有方案就不置位**——所以 `stopped` 路径的 `notification_status` 是「不存在」，而不是 `False`。

### 4.8 建图（L277–L298）

```python
graph = StateGraph(RefundState)
graph.add_node("parse_request", partial(parse_request_node, llm=llm))  # 启动时绑定模型
graph.add_node("route_process", route_process_node)
graph.add_node("call_tools", call_tools_node)
graph.add_node("human_audit", human_audit_node)
graph.add_node("generate_scheme", generate_scheme_node)
graph.add_node("notify_user", notify_user_node)
graph.add_edge(START, "parse_request")
graph.add_edge("parse_request", "route_process")
graph.add_conditional_edges("route_process", process_router, {
    "call_tools": "call_tools",
    "human_audit": "human_audit",
    "generate_scheme": "generate_scheme",
    END: END,
})
graph.add_edge("call_tools", "generate_scheme")
graph.add_edge("human_audit", "generate_scheme")
graph.add_edge("generate_scheme", "notify_user")
graph.add_edge("notify_user", END)
return graph.compile()
```

三个要点：

1. **`partial` 注入模型**（L280）：节点函数本身不 import 全局客户端，测试时可以塞 `None`；
2. **`path_map` 四个键**（L288–L293）：三个分支 + `END`，漏一个就会在运行时抛「找不到目标节点」；
3. **汇流**（L294–L295）：`call_tools` 和 `human_audit` 都汇到 `generate_scheme`，所以方案生成只有一份逻辑。

### 4.9 自测 `run_selftest()`（L301–L317）

| 行号 | 做什么 |
|---|---|
| L303 | 遍历 `EXAMPLES` 三条用例 |
| L304 | 每条用例**新状态** invoke（无跨用例污染） |
| L305–L307 | 取分支、工具元组、方案首行 |
| L308 | 期望工具：`auto_approve` 才调两个工具，其余为空 |
| L309–L310 | 审核三态的期望标题表 |
| L311–L312 | 打印「分支 → 工具 → 方案首行」+「订单 / 解析来源」 |
| L313–L315 | 四项断言（分支 / 工具 / 首行 / 通知）任一不符 → **`return 1`** |

**自测失败返回非零**，这是给 CI 用的。教材的 `except Exception` 会把一切错误变成一段字符串（L318–L329），退出码永远是 0——那样的脚本没法进流水线。

### 4.10 渲染与界面（L320–L357）

`format_result()`（L320–L328）把状态渲染成纯文本，六个区块：处理分支（带 `REFUND_RULES` 说明）→ 解析信息 JSON → 模拟工具 JSON → 方案 → 通知状态。两个安全点：

- L323 用 `REFUND_RULES.get(branch, "请求未进入退款处理")`——**未知分支不会 KeyError**（教材 L307 是直接 `REFUND_RULES[...]` 下标）；
- L324 对没有方案的状态给出「请求已停止：<原因>」，而不是空字符串。

`launch_ui()`（L331–L357）：

| 元素 | 行号 | 作用 |
|---|---|---|
| 延迟 import gradio | L333–L337 | 缺依赖打印安装命令 + `exit 0` |
| `submit()` | L339–L343 | 空输入直接返回；每次提交新状态 |
| 三个示例按钮 | L352–L353 | 点击只把样例文本填进输入框（`api_name=example_1..3`） |
| 提交按钮 | L355 | `api_name="refund"`，网页与本地 API 共用 |
| 启动参数 | L356 | `127.0.0.1` + `--port` + `share=False` |

`share=False` 很重要：Gradio 的 share 会把服务暴露到公网，而这个界面**没有任何鉴权**。

---

## 5. 实测输出

四条路径全部来自本机真跑（`$env:PYTHONIOENCODING="utf-8"` + `.venv\Scripts\python.exe`）。

### 5.1 `--mock --selftest`（可逐字复现）

```powershell
.venv\Scripts\python.exe "10电商退款流程与人工审核\refund-agent.py" --mock --selftest
```

```text
电商退款流程｜模式：离线 mock｜人工审核：approve
[1] 小额未发货退款：auto_approve → mock_order_query、mock_warehouse_query → 退款方案（自动通过）
    订单：O10001｜解析：规则
[2] 大额已发货退款：manual_audit → 无 → 退款方案（人工审核通过）
    订单：O10002｜解析：规则
[3] 已使用商品退款：reject → 无 → 退款方案（拒绝）
    订单：O10003｜解析：规则
✅ 自测完成：3 条用例全部通过。
```

退出码 `0`。**8 行**，三条用例分别覆盖「自动通过 / 人工审核 / 拒绝」；只有第一条调了工具（两条），后两条工具序列是「无」——这正好证明「拒绝和审核分支不执行自动查询」。

### 5.2 真调网关 `--selftest`

```powershell
.venv\Scripts\python.exe "10电商退款流程与人工审核\refund-agent.py" --selftest
```

```text
电商退款流程｜模式：在线网关 deepseek-v4.1-flash-1017｜人工审核：approve
[1] 小额未发货退款：auto_approve → mock_order_query、mock_warehouse_query → 退款方案（自动通过）
    订单：O10001｜解析：网关
[2] 大额已发货退款：manual_audit → 无 → 退款方案（人工审核通过）
    订单：O10002｜解析：网关
[3] 已使用商品退款：reject → 无 → 退款方案（拒绝）
    订单：O10003｜解析：规则
✅ 自测完成：3 条用例全部通过。
```

退出码 `0`。三条里两条 `解析：网关`、一条 `解析：规则`——**因为第 3 条模型没给出可用理由**（模型回答不是原文子串 / 不是约定 JSON），于是按设计退回规则解析。这正好演示了「模型只补理由、不参与路由」：**解析来源变了，分支和方案一个字没变**。

> 真调时模型措辞每次不同，但**分支、工具序列、方案首行、退出码**四项稳定；`解析：网关/规则` 的分布也可能随模型波动（例如三条全走网关），这是预期内的。

### 5.3 审核三态

```powershell
# --audit pending
[2] 大额已发货退款：manual_audit → 无 → 退款方案（审核中）
# --audit reject
[2] 大额已发货退款：manual_audit → 无 → 退款方案（人工审核拒绝）
```

`--audit` 只影响「人工审核」分支的方案标题，另外两条分支（自动通过 / 拒绝）不受影响——所以两次输出里第 1、3 条完全一样。

### 5.4 无 key 自动降级

把脚本单独拷到一个**上四级都没有 `.env`** 的临时目录，跑 `--selftest`：

```text
⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。
电商退款流程｜模式：离线 mock｜人工审核：approve
[1] 小额未发货退款：auto_approve → mock_order_query、mock_warehouse_query → 退款方案（自动通过）
    订单：O10001｜解析：规则
……
✅ 自测完成：3 条用例全部通过。
```

退出码 `0`。降级是**自动**的：不用加 `--mock`，只是先打印一行提示再走离线路径。

### 5.5 界面真启（Gradio 5.50.0）

```powershell
.venv\Scripts\python.exe "10电商退款流程与人工审核\refund-agent.py" --mock --port 7862
```

实测：`http://127.0.0.1:7862` 返回 **HTTP 200**，页面约 **12.9 KB**（实测 12,917 字节，随启动会话略有浮动），页面含「退款」；结束进程后 `Get-NetTCPConnection -LocalPort 7862` 记录数 **0**。默认端口 7860、`--port 7861` 同理。

### 5.6 边界用例（直接跑图，10 条）

| 输入 | 分支 | 停止原因 / 方案首行 | 工具 | 通知 |
|---|---|---|---|---|
| `O10004` 499.99 未发货 | `auto_approve` | 退款方案（自动通过） | 两个 | ✅ |
| `O10005` **500** 未发货 | `manual_audit` | 退款方案（人工审核通过） | 无 | ✅ |
| `O10003` 已使用 + 质量有问题 | `manual_audit` | 退款方案（人工审核通过） | 无 | ✅ |
| `O10003` 已使用 + **不是**质量问题 | `reject` | 退款方案（拒绝） | 无 | ✅ |
| `O10002` 已发货 + 无理由 | `manual_audit` | 退款方案（人工审核通过） | 无 | ✅ |
| 未知订单 `O99999` | `stopped` | 模拟订单库未找到该订单 | 无 | 未置位 |
| `O10001` 退 **600**（> 实付 499） | `stopped` | 退款金额需大于零且不超过模拟实付额 | 无 | 未置位 |
| 三位小数 `499.999` | `stopped` | 请提供一个明确的退款金额，最多两位小数 | 无 | 未置位 |
| 一单多号（`O10001`+`O10002`） | `stopped` | 请提供一个明确的订单号 | 无 | 未置位 |
| 无订单号 | `stopped` | 请提供一个明确的订单号 | 无 | 未置位 |

五条停止路径的共同特征：`tool_results` 为空、`notification_status` 未置位、**不生成任何退款方案**——「数据不全就不自动退款」在代码里是硬约束，不是提示语。

---

## 6. 与教材第 11 章的差异

教材原稿 `LangGraph-Dev-AI-Agent-Code/第11章/ecommerce_refund_agent.py` 是 **389 行单文件**。本章重写为 382 行，逐条说清改了什么、为什么。

### 6.1 `dashscope` / `Generation.call` → `ChatOpenAI`

| 项 | 教材 | 本章 |
|---|---|---|
| 客户端 | `from dashscope import Generation`（L12）+ `Generation.call(...)`（L86） | `ChatOpenAI`（`init_llm` L155–L162） |
| 密钥 | 硬编码在 `QWEN_CONFIG` | `LLM_API_KEY` 优先、回退 `deepseek_API_KEY`（L151） |
| 地址 / 模型 | 写死 | `LLM_BASE_URL` / `LLM_MODEL`，有默认值（L27–L28） |
| 调用方式 | `response.status_code == 200` 判断 | `llm.invoke(messages).content` + 异常捕获（L172、L181） |

**为什么**：全仓库统一走 OpenAI 兼容网关（01–09 章都是），留一套 DashScope 就多一份依赖、多一组环境变量。

### 6.2 假 mock 解析 → 正则抽字段 + 歧义停止

| 项 | 教材 | 本章 |
|---|---|---|
| 解析失败兜底 | 返回**硬编码** `{"order_id": "O10001", "refund_amount": 499.0, ...}`（L62–L69） | 正则从原文抽（L100–L144），抽不到就空串 |
| 多订单号 | 不处理 | 空串（L136） |
| 多金额 | 不处理 | 空串（L109） |
| 金额格式 | 不校验 | 最多两位小数 + 合法千分位（L111） |

**为什么**：教材的兜底会让任何请求都变成「O10001 退 499」——用户问「我的 O10002 怎么退」,系统却拿 O10001 的资料走流程。本章宁可返回「请提供一个明确的订单号」，也不猜。

### 6.3 魔法值 → 模块常量

| 项 | 教材 | 本章 |
|---|---|---|
| 小额分界 | 路由里写 `500`（L108） | `AUTO_APPROVE_LIMIT = Decimal("500")`（L20） |
| 状态字符串 | `"未发货"` / `"已发货"` / `"已使用"` 散落各处 | `UNSHIPPED` / `SHIPPED` / `USED` / `UNUSED` / `UNKNOWN`（L21–L25） |
| 模拟金额 | `499.0` / `599.0` 写在查询函数里（L41–L42） | `ORDERS` 表统一存放（L49–L55） |

**为什么**：边界测试（499.99 vs 500）要能一眼看出「分界在哪」，常量是最好的文档。

### 6.4 整包 `{**state}` 回写 → 节点只返回增量

| 项 | 教材 | 本章 |
|---|---|---|
| 节点返回 | `return {**state, "parsed_info": ...}`（L181 / L188 / L204 / L212 / L223 / L228，**6 个节点全这样**） | `return {"parsed_info": ...}`（L205 / L213 / L226 / L229 / L244 / L249 / L269 / L274） |

**为什么**：整包回写等于「每个节点都把上一个版本完整复制一遍」——字段一多就容易出现「某个节点忘了带某个字段」的隐蔽 bug，而且和 LangGraph 的「增量合并」语义相反。**08 / 09 章都为这条改过一次**，本章直接按增量写。

### 6.5 `END` 与 `path_map` 要映射两次

| 项 | 教材 | 本章 |
|---|---|---|
| 入口 | `set_entry_point("parse_request")`（L257） | `add_edge(START, "parse_request")`（L286） |
| 路由表 | `path_map` 四个键，含 `END: END`（L266–L271） | 同样四个键（L288–L293），并**在注释里解释为什么必须写两遍** |

**为什么保留 `END: END`**：`process_router` 返回的是 `END` **常量**（值 `"__end__"`），不是节点名。LangGraph 的路由靠 `path_map` 把返回值翻译成目标节点——不显式写 `END: END` 就找不到目标。这一行是「必须写两遍」的典型，教材写了但没解释，本章把原因写进注释。

### 6.6 假审核 → 三态参数

| 项 | 教材 | 本章 |
|---|---|---|
| 审核结论 | 硬编码「审核通过：商品未发货，同意退款」（L210） | `--audit approve / reject / pending`（L30–L31、L247–L249） |
| 能测到的路径 | 只有「通过」 | 通过 / 拒绝 / 审核中 三条 |

**为什么**：硬编码只能演示一条路径，`reject` 和 `pending` 的界面文案永远没人验证。三态参数让三条路径都能进 CI。

### 6.7 `REFUND_RULES[...]` 直接下标 → `.get` 兜底

| 项 | 教材 | 本章 |
|---|---|---|
| 展示 | `REFUND_RULES[result["process_branch"]]['process']`（L307） | `REFUND_RULES.get(branch, "请求未进入退款处理")`（L323） |

**为什么**：`stopped` 分支不在 `REFUND_RULES` 里（只有三档），直接下标会 `KeyError`。本章的停止路径是**新增**的，所以必须有兜底。

### 6.8 去掉 `debug` / `inbrowser`，端口可配

| 项 | 教材 | 本章 |
|---|---|---|
| 启动 | `demo.launch(server_name, server_port=7860, share=False, debug=True, inbrowser=True)`（L380–L386） | `demo.launch(server_name="127.0.0.1", server_port=port, share=False)`（L356） |
| 端口 | 写死 7860 | `--port` 可配，带范围校验（L368–L369） |

**为什么**：`debug=True` 会把异常细节和内部路径暴露在页面上；`inbrowser=True` 在无头环境会尝试打开浏览器（CI 里会报错）；写死端口在多实例时会撞车。

### 6.9 模块级建图 → 惰性构建

| 项 | 教材 | 本章 |
|---|---|---|
| 建图 | 模块级 `refund_workflow = build_refund_workflow()`（L284） | `build_refund_workflow(llm)` 在 `main()` 里调（L375） |

**为什么**：模块级建图意味着「import 就编译、就创建客户端」——测试、打包、`--help` 都会触发。本章还多一层：离线模式根本不建客户端。

### 6.10 `except Exception` 吞掉 → 具体异常 + 非零退出

| 项 | 教材 | 本章 |
|---|---|---|
| 异常处理 | 3 处 `except Exception as e:`（L100 / L119 / L318），全部打印后继续 | `except (APIError, ValueError)`（L181），只覆盖「网关调用」与「响应格式」两类 |
| 失败表现 | 返回一大段错误文本，**退出码 0** | 自测断言失败 → `return 1`（L313–L315） |

**为什么**：`except Exception` 会把编程错误（变量名拼错、属性不存在）也吞成一段「处理失败」的字符串，排错时看不到调用栈；而退出码 0 会让 CI 以为通过。本章只捕获它预期的那两类异常，其它让它冒出来。

### 6.11 其他改动

| 项 | 教材 | 本章 |
|---|---|---|
| 未知订单 | `mock_order_query` 对**任何** order_id 都返回 `success: True` 和 499/599 假数据（L38–L46） | 未知订单返回 `{"success": False, "message": ...}`（L190–L191） |
| 自动分支复核 | 路由判定后直接生成方案 | 方案生成时**再核一遍**订单与仓储都「未发货」（L257–L263），否则出「核验失败」 |
| 停止路径 | 无 | 新增 `stopped` + `stop_reason`（L212–L224），5 条停止规则 |
| 通知 | 永远 `True`（L228） | 只有存在方案才置位（L274） |
| `--selftest` / `--mock` | 无（只有界面） | 两种无界面形态（L376–L378） |

---

## 7. 密钥与安全提醒

- 教材 `第11章/.env` 里有**真实密钥**，本章目录**不收录** `.env`（章级 `.gitignore` L6 也排掉了它）。
- 本章所有实测输出均已脱敏：只有模式行、分支名、工具名、方案首行，**不含 key、不含请求 URL、不含远端异常原文**。
- `init_llm()` 的提示只打印变量名（L153），不回显任何值；`parse_refund_request` 的降级文案是固定串（L182），不展开异常。
- **模型不参与路由**：即使网关被诱导、返回「直接退款」，也只是丢弃理由、按规则解析，分支不受影响——这是本章最重要的安全边界。
- 界面无鉴权，所以默认只监听 `127.0.0.1` 且 `share=False`（L356）。**不要改成 `0.0.0.0`** 对外暴露。
- 提交前自查：

  ```bash
  git status --short
  git diff --cached | grep -nE 'sk-[A-Za-z0-9_-]{16,}|ark-[a-f0-9]{8}-|LTAI|lsv2_|tvly_|gho_'
  ```

- 如果不小心把 `.env` 提交过：**立刻到服务商后台吊销并轮换**。

---

## 8. 已知限制与未验证项

### 8.1 订单与仓储都是脚本内模拟数据

`ORDERS`（L49–L55）和 `WAREHOUSE`（L56–L62）是写死的 5 条记录，**不是真实电商系统**。真实场景要接订单服务、仓储服务、支付网关；本章的「只读工具」只是模拟这两个查询动作。

### 8.2 `--audit` 是参数模拟，不是工单系统

`--audit approve|reject|pending` 只是**在启动时选一个结论**（L247–L249），用来演示三条路径的文案。真实系统需要：人工审核队列、角色授权、操作留痕、超时升级。本章**没有**这些。

### 8.3 `notify_user` 只置一个布尔值

`notify_user_node`（L272–L274）只写 `notification_status`，**不发短信、不发邮件、不调客服系统**。界面上显示的「已生成模拟通知」也只是这个布尔值的渲染（L327）。

### 8.4 界面单轮、无会话状态

每次提交都是**全新状态**（L343 `workflow.invoke({"user_query": text, "audit": audit})`）：没有 `checkpointer`、没有 `thread_id`、没有多轮上下文。刷新页面就是新对话；也不能「接着上一单」继续处理。

### 8.5 默认端口 7860，被占用要自己换

`--port` 默认 7860（L366）。同时起两个实例会撞端口，需要手动指定 `--port 7861` 等；本章不做端口自动探测。

### 8.6 规则解析的覆盖边界

`parse_by_rules`（L100–L144）能处理「金额499」「退款499元」「￥499」「10万元」这类写法，但：

- 「预算：1,000」这类**带千分位且前面有冒号**的写法支持不稳定；
- 一次提到**多个不同金额**时直接判定缺失（L109），需要用户重说；
- 金额单位只认「元」，不认「美元 / 日元」。

---

## 9. 常见问题

| 问题 | 排查方向 |
|---|---|
| 跑起来就是「离线 mock」 | 没读到密钥：确认在仓库根目录跑、`.env` 里有 `LLM_API_KEY` 或 `deepseek_API_KEY`；不影响 `--mock` |
| 界面上三个示例按钮点了没反应 | 它们只把样例文本填进输入框（L352–L353），还要点「提交处理」 |
| 明明金额是 500 却没自动通过 | **边界就是这样**：`< 500` 才算小额（L225），500 走人工审核 |
| 一直提示「请提供一个明确的订单号」 | 请求里没有唯一的 `O` 开头订单号，或写了多个（L136） |
| 金额解析不出来 | 只支持「金额499」「499元」「￥499」；带千分位/多金额会被判定缺失（见 [8.6](#86-规则解析的覆盖边界)） |
| 方案首行是「核验失败」 | 自动分支的二次核验没通过（L257–L263）：订单或仓储查不到、或状态不是「未发货」 |
| 想看「审核中」的效果 | `--audit pending`（L365） |
| 界面起不来 | 缺 gradio 会打印 `pip install "gradio>=5.0,<6.0"` 并 `exit 0`；可先 `--selftest` |
| 端口被占 | 加 `--port 7861` |
| 中文/emoji 乱码 | 先 `$env:PYTHONIOENCODING="utf-8"`（或 `chcp 65001`） |

---

## 10. 自查清单

读完 / 跑完这一章，应该能回答：

- [ ] 为什么本章不让模型参与路由？让了会有什么后果？
- [ ] 模型在整条链路里到底做了什么？它的输出哪一步会被丢弃？
- [ ] 四档路由的判断顺序是什么？为什么「自动通过」必须排在「拒绝」前面？
- [ ] 教材的 mock 解析为什么危险？本章用什么替代？
- [ ] `path_map` 里为什么必须写 `END: END`？不写会怎样？
- [ ] 节点返回 `{**state, ...}` 和 `{...}` 有什么区别？为什么本章选后者？
- [ ] 自动分支为什么要「路由判一次、方案再核一次」？
- [ ] 五条停止路径分别对应什么数据问题？为什么停止时不能生成方案？
- [ ] `--audit` 三态分别影响哪条分支？为什么另外两条分支不受影响？
- [ ] `REFUND_RULES[...]` 直接下标为什么会 KeyError？本章怎么兜底？
- [ ] 教材的 `debug=True` / `inbrowser=True` 分别有什么问题？
- [ ] 要把这一章接到真实系统，至少还缺哪几块（订单 / 仓储 / 工单 / 通知）？

---

> 相关文档：仓库根目录 [`README.md`](../README.md) ｜ 工具与外部世界 [`05数据库与多工具协作/README.md`](../05数据库与多工具协作/README.md) ｜ 条件路由与重试循环 [`04智能体工作流/智能体工作流代码详解.md`](../04智能体工作流/智能体工作流代码详解.md) ｜ 状态持久化（多轮记忆的基础）[`06状态持久化与断点续跑/README.md`](../06状态持久化与断点续跑/README.md) ｜ 上一章（模块化智能体）[`09旅游规划智能体与长期记忆/README.md`](../09旅游规划智能体与长期记忆/README.md)
>
> 本章两份文件与本 README 同目录，不引入任何图片素材：两张图都是 mermaid 源码（[2.2](#22-图结构)、[2.3](#23-一次请求的处理时序)），直接在 GitHub / VSCode 预览即可。
