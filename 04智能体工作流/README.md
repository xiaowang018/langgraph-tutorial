# 04 智能体工作流 —— 章级导读（linear / non-linear / multi-agent）

> 本目录三份脚本，覆盖 LangGraph 的三种工作流形态：**纯线性**、**条件路由 + 重试循环**、**多智能体角色流水线**。
> 章级入口只做「定位、怎么跑、跑出来长什么样」；每个节点的逐行拆解、状态字段、路由细节与修复清单，见同目录的
> [`智能体工作流代码详解.md`](智能体工作流代码详解.md)。

---

## 目录

- [1. 本章讲什么](#1-本章讲什么)
- [2. 文件清单与定位](#2-文件清单与定位)
- [3. 运行前准备](#3-运行前准备)
- [4. 线性工作流 `linear-workflow.py`](#4-线性工作流-linear-workflowpy)
- [5. 条件路由 + 重试 `non-linear-workflow.py`](#5-条件路由--重试-non-linear-workflowpy)
- [6. 多智能体数据分析 `multi-agent-data-analysis-workflow.py`](#6-多智能体数据分析-multi-agent-data-analysis-workflowpy)
- [7. 三者横向对比](#7-三者横向对比)
- [8. 常见问题](#8-常见问题)
- [9. 延伸阅读](#9-延伸阅读)

---

## 1. 本章讲什么

前三章讲的都是「对话机器人」：01 单向问答、02 记忆 + 工具、03 检索增强。`04` 换了个角度 —— 不再围绕聊天，而是把「状态 + 节点 + 边」当成**业务编排工具**：

| 形态 | 回答的问题 | 对应脚本 |
|---|---|---|
| 线性 | 一串步骤必须按顺序跑完，怎么组织？ | `linear-workflow.py` |
| 条件路由 + 循环 | 不同输入要走不同分支，结果不合格还要回炉，怎么控制？ | `non-linear-workflow.py` |
| 多智能体 | 多个「角色」各干一段、只通过状态通信，怎么写？ | `multi-agent-data-analysis-workflow.py` |

三份脚本共用同一套五步骨架：**定义状态 → `StateGraph` → `add_node` → `add_edge` / `add_conditional_edges` → `compile`**。把这三份看懂，LangGraph 的日常用法基本就齐了。

---

## 2. 文件清单与定位

| 文件 | 行数 | 一句话定位 | 图形态 | 每次运行 LLM 调用 |
|---|---|---|---|---|
| [`linear-workflow.py`](linear-workflow.py) | 146 | 文本清洗 → LLM 摘要 → 格式美化 | 3 节点直线，固定边 | 1 次 |
| [`non-linear-workflow.py`](non-linear-workflow.py) | 536 | 智能客服：分类 → 分流 → 校验 → 重试 | 6 节点、2 处条件边、1 条回边 | 每个用例 2~3 次 |
| [`multi-agent-data-analysis-workflow.py`](multi-agent-data-analysis-workflow.py) | 605 | 一句需求 → 造数画图 → 统计 → 中文报告 | 4 节点直线，节点 = 角色 | 1 次（离线 0 次） |
| [`智能体工作流代码详解.md`](智能体工作流代码详解.md) | 869 | 逐段精讲、状态/路由细节、修复清单、FAQ | — | — |

三份脚本都在**模块顶层**定义图，其中：

- `linear-workflow.py` **没有** `if __name__ == "__main__":` 保护，文件末尾直接 `invoke` + `print` —— `import` 它就会真的跑一次工作流、消耗一次模型调用。
- `non-linear-workflow.py`、`multi-agent-data-analysis-workflow.py` 有 `__main__` 保护：直接运行才跑测试用例，被 `import` 时只建图。

---

## 3. 运行前准备

### 3.1 依赖

```bash
# 仓库根目录
pip install -r requirements.txt
```

本机实测版本（2026-11-28，仓库根 `.venv`）：

| 包 | 版本 | 谁需要 |
|---|---|---|
| Python | 3.12.3 | 全部 |
| `langgraph` | 1.2.22 | 全部 |
| `langchain-core` | 1.8.1 | 全部（线性示例用其中的提示词模板与解析器） |
| `langchain-openai` | 1.8.0 | 全部 |
| `python-dotenv` | 1.2.4 | 全部 |
| `pandas` | 3.1.1 | 仅多智能体 |
| `numpy` | 2.5.5 | 仅多智能体 |
| `matplotlib` | 3.11.2 | 仅多智能体 |

### 3.2 环境变量

根目录 `.env`（模板见 `.env.example`），三份脚本读的是同一个变量：

```ini
deepseek_API_KEY=sk-xxxxxxxxxxxxxxxx
```

- 模型统一为 `deepseek-v4.1-flash-1017`，网关 `https://tokenrhythm.studio/v1`，`temperature=0`。
- 变量名是小写开头的 `deepseek_API_KEY`（历史原因），写成别的大小写会拿到 `None`。
- ⚠️ 只有多智能体脚本做了「无 Key → 离线模式」的判断；`linear-workflow.py` / `non-linear-workflow.py` 在**导入阶段**就构造 `ChatOpenAI`，没 Key 会直接抛 `OpenAIError`。

### 3.3 运行命令总览

```powershell
# 0) Windows 中文控制台先设编码，避免脚本里的 emoji 触发 UnicodeEncodeError
$env:PYTHONIOENCODING = "utf-8"

# 1) 线性工作流（1 次模型调用，几秒）
python "04智能体工作流/linear-workflow.py"

# 2) 条件路由 + 重试（内置 5 个客服用例，几十秒到几分钟）
python "04智能体工作流/non-linear-workflow.py"

# 3) 多智能体数据分析（1 次模型调用，几秒；无 Key 自动离线）
python "04智能体工作流/multi-agent-data-analysis-workflow.py"
```

用项目虚拟环境的解释器（不激活 venv 时）：

```powershell
& "d:/langgraph-tutorial/.venv/Scripts/python.exe" "d:/langgraph-tutorial/04智能体工作流/linear-workflow.py"
```

---

## 4. 线性工作流 `linear-workflow.py`

### 4.1 它做什么

输入一段文档，输出一段带 `### 文档摘要` 标题的摘要。三个节点严格顺序执行，中间没有分支、没有循环：

```
raw_document ──► process_doc ──► generate_summary ──► format_summary ──► END
                 清洗文本        调 LLM 摘要          加标题/分段
```

- 输入：`{"raw_document": "..."}`（只需这一个字段）
- 输出：`{"processed_text": ..., "summary": ...}`，终端打印 `result["summary"]`

### 4.2 图结构

```mermaid
flowchart LR
    START([START]) --> process[process_doc<br/>换行符压成空格]
    process --> gen[generate_summary<br/>prompt → llm → StrOutputParser]
    gen --> fmt[format_summary<br/>加标题、按句分段]
    fmt --> END([END])
```

*由 `summary_graph.get_graph().draw_mermaid()` 实际导出确认：`__start__ → process_doc → generate_summary → format_summary → __end__`，全为固定边。*

### 4.3 运行

```powershell
$env:PYTHONIOENCODING = "utf-8"
python "04智能体工作流/linear-workflow.py"
```

### 4.4 实测输出

```text
最终摘要：
### 文档摘要

LangGraph 是 LangChain 生态中用于构建有状态、可循环工作流的框架。它基于状态机思想，允许开发者定义节点和边，并通过状态对象管理工作流中的数据流转。相比传统线性脚本，LangGraph 具有更好的可扩展性和可观测性，适合 LLM 应用中的复杂流程编排，如多轮对话、文档分析和工具调用链等。其核心组件包括 StateGraph、State、Node 和 Edge，共同构成灵活强大的工作流系统。
```

*来源：本机实测，2026-11-28，`temperature=0`。与[《代码详解》2.8](智能体工作流代码详解.md#L259) 记录的历史输出措辞略有不同 —— 同参数也不保证逐字复现。*

### 4.5 读代码时盯住这四点

1. **状态只有 3 个字段**：`raw_document`（输入）、`processed_text`（节点 1 写）、`summary`（节点 2 写、节点 3 覆盖）。
2. **LCEL 链**：`summary_prompt | llm | StrOutputParser()`，一行把「填模板 → 调模型 → 取纯文本」串起来，不写这层的话拿到的是 `AIMessage`，要自己 `.content`。
3. **两种合法的节点返回值**：`process_document` 先原地改 `state["processed_text"]` 再 `return state`；`generate_summary` / `format_summary` 只 `return {"summary": ...}`。后者更推荐 —— 节点只声明「我改了什么」。
4. **`compile()` 在模块顶层执行**，所以「import 即运行」是这份脚本的固有属性。

### 4.6 已知小坑

| 现象 | 原因 | 说明 |
|---|---|---|
| `linear-workflow` import 后莫名跑了一次模型 | 文件末尾直接 `invoke`，没有 `__main__` 保护 | 封装成模块时需自己补 |
| 中文摘要不分段 | `summary.replace(". ", ".\n")` 只对「英文句号 + 空格」生效 | 中文要用 `re.sub` 按 `。！？` 切 |
| 没 Key 直接崩 | `ChatOpenAI(...)` 在顶层执行，`api_key=None` 抛 `OpenAIError` | 照抄多智能体脚本的懒初始化 |
| 原文里写着「状态ful」 | 测试文本的中英混写，不影响运行 | 复制到别处时顺手改掉 |

> 逐段解析见[《代码详解》第二章](智能体工作流代码详解.md#L162)。

---

## 5. 条件路由 + 重试 `non-linear-workflow.py`

### 5.1 它做什么

模拟智能客服。一次 `invoke` 的流程：

1. `classify_query`：让模型把问题分成「订单问题 / 产品咨询 / 投诉建议」；若是订单问题，再抽一次订单号；
2. 条件边 `route_after_classify` 分流到三个处理节点；
3. 处理节点生成 `response`，并把 `retry_count` 加 1；
4. 三个分支统一汇合到 `validate_response`：投诉直接放行、重试到上限强制放行、其余让模型判「完整 / 不完整」；
5. 条件边 `route_after_validation`：完整 → `END`，不完整 → 回到对应处理节点重试。

### 5.2 图结构

```mermaid
flowchart TD
    START([START]) --> classify[classify_query<br/>LLM 分类 + 抽订单号]
    classify -->|订单问题| order[handle_order]
    classify -->|产品咨询| product[handle_product]
    classify -->|投诉建议| record[handle_complaint_record]
    classify -->|其他 / 分类异常| product
    record -->|固定边| forward[handle_complaint_forward]
    order --> validate[validate_response]
    product --> validate
    forward --> validate
    validate -->|is_complete = True| END([END])
    validate -->|不完整：订单| order
    validate -->|不完整：产品| product
    validate -->|不完整：投诉| forward
```

*按 `add_conditional_edges` 与两个路由函数的返回值整理；图中「不完整：投诉」这条回边代码里存在，但投诉分支在 `validate_response` 里直接放行，实际走不到。*

### 5.3 运行

```powershell
$env:PYTHONIOENCODING = "utf-8"
python "04智能体工作流/non-linear-workflow.py"
```

入口 `run_all_tests()` 一次跑 5 个用例，单个用例异常不会中断整个套件（`try/except` + `traceback`）。

| # | 查询 | 覆盖的分支 |
|---|---|---|
| 1 | 我的订单号是OD123456，请问什么时候发货？ | 订单 + 有单号 |
| 2 | 你们的智能音箱支持蓝牙5.0吗？怎么连接手机？ | 产品咨询（详细版） |
| 3 | 我对昨天收到的商品不满意，质量有问题，希望退款或换货。 | 投诉建议（记录 → 转人工 → 直通） |
| 4 | 我的订单什么时候能到？ | 订单 + 缺单号 → 请用户补充 |
| 5 | 我想问一下这个产品怎么用 | 简短产品咨询 |

### 5.4 实测输出（节选）

```text
测试 1: 订单问题
问题分类结果：订单问题
提取订单号：OD123456
订单问题响应：你好！订单OD123456当前状态：已发货，物流单号：SF123456789，预计明日送达。 若有其他需求，请随时告知。
响应校验结果：完整
最终响应：你好！订单OD123456当前状态：已发货，物流单号：SF123456789，预计明日送达。 若有其他需求，请随时告知。
重试次数：1

测试 3: 投诉建议
问题分类结果：投诉建议
已记录投诉建议：我对昨天收到的商品不满意，质量有问题，希望退款或换货。
投诉转人工响应：你好！你的反馈已收到，我们将在24小时内安排专属客服与你联系。感谢您的支持！
投诉建议已记录并转人工，跳过校验
重试次数：1

测试 4: 订单问题但没提供订单号
问题分类结果：订单问题
提取订单号：无
订单问题响应：为了帮你查询订单状态，请提供你的订单号（6-12位数字或字母+数字组合）。
重试次数：1

所有测试完成，共运行 5 个测试用例
```

*来源：本机实测，2026-11-28，5 个用例全部一次通过，没有触发重试；模型回复原文较长，这里只截取关键行。*

### 5.5 设计要点：三重防死循环

「条件边 + 回边」天生有死循环风险，脚本用了三道保险：

1. **重试上限**：`retry_count >= 2` 时强制判完成，处理节点最多执行两次；
2. **投诉直通**：投诉分支根本不参与循环判断；
3. **异常放行**：校验调用模型失败时直接按「完整」处理，绝不因接口抖动反复重试。

另外 `retry_count` 只增不减（每个处理节点返回时 `+1`），这是循环图的基本纪律 —— 计数不涨，上限就永远到不了。

> `retry_count` 名字叫「重试次数」，实际语义是「处理节点被执行了几次」：初始 0，跑一次变 1。所以输出里看到的 `重试次数：1` 不代表重试过。

### 5.6 已知可改进点

- `handle_product` 的「一句话简答」分支要求 `retry_count > 1`，而处理节点第二次执行时拿到的是 1，所以实际走不到；想生效改成 `>= 1`。
- 投诉转人工的「升级处理」话术同理走不到（投诉不重试）。
- `from typing import ... Literal` 导入未使用。

> 逐段解析、状态字段表、路由细节见[《代码详解》第三章](智能体工作流代码详解.md#L282)。

---

## 6. 多智能体数据分析 `multi-agent-data-analysis-workflow.py`

### 6.1 它做什么

输入一句自然语言需求，输出一份六段式中文报告 + 一张 PNG 图表：

```
"请分析2025年1月1日到2025年1月10日的日销售额趋势，生成分析报告和趋势图"
        │
        ▼
结构化目标 {"metric": "销售额", "time_range": "2025-01-01-2025-01-10", "analysis_type": "趋势分析"}
        │
        ▼
模拟数据表（10 天）+ PNG（左折线、右柱状）
        │
        ▼
统计结果（趋势方向 / 起止值 / 变化率 / 峰值日期……）
        │
        ▼
六段式报告（需求概述 → 核心结论 → 数据概览 → 可视化说明 → 业务建议 → 后续建议）
```

四个节点各扮一个「智能体」，彼此不直接调用，只通过共享的 `AnalysisState` 通信 —— 这就是「多智能体」在工程上的最小形态。

### 6.2 图结构

```mermaid
flowchart LR
    START([START]) --> demand[demand_parser<br/>自然语言 → JSON]
    demand --> collect[data_collector<br/>造数 + 画图]
    collect --> analyze[data_analyst<br/>趋势/均值/峰值统计]
    analyze --> report[report_generator<br/>六段式报告]
    report --> END([END])
```

*由 `analysis_graph.get_graph().draw_mermaid()` 实际导出确认，四条固定边，无分支。*

### 6.3 运行（在线 / 离线）

```powershell
$env:PYTHONIOENCODING = "utf-8"

# 在线模式：有 Key，需求解析走真实模型
python "04智能体工作流/multi-agent-data-analysis-workflow.py"
```

**离线模拟模式**：这份脚本没有 CLI 参数，靠**有没有 Key 自动判断** —— 第 29 行 `OFFLINE_MODE = not bool(DEEPSEEK_API_KEY)`。根目录没有 `.env`（或 `.env` 里没配 `deepseek_API_KEY`）时，需求解析跳过一次模型调用，直接用默认目标 `{销售额, 2025-01-01-2025-01-10, 趋势分析}`，后续造数、画图、统计、报告全部照常执行。

想在本机主动演示离线模式，最稳妥的做法是**在一个没有 `.env` 的环境里跑**；不要为此改动仓库根目录的 `.env`（里面有真实密钥）。

### 6.4 实测输出（在线，节选）

```text
模式: 在线模式（DeepSeek 网关）
查询: 请分析2025年1月1日到2025年1月10日的日销售额趋势，生成分析报告和趋势图

[需求解析智能体] 正在解析用户需求...
✅ 需求解析结果: {'metric': '销售额', 'time_range': '2025-01-01-2025-01-10', 'analysis_type': '趋势分析'}

[数据采集智能体] 正在采集数据...
[可视化完成] 图表已保存: 销售额_trend_analysis.png
✅ 数据采集完成
   数据量: 10 条记录
   时间范围: 2025-01-01 到 2025-01-10
   指标范围: 235 到 465

[数据分析智能体] 正在执行数据分析...
✅ 数据分析完成
   分析类型: 趋势分析
   趋势方向: 上升
   起始值: 302.0
   结束值: 417.0
   变化量: 115.0
   变化率: 38.08%
   最大值: 465.0
   最小值: 235.0
   平均值: 343.6
   最大值日期: 2025-01-07
   最小值日期: 2025-01-04

📊 数据分析报告
============================================================

📋 一、需求概述
   用户需求: 请分析2025年1月1日到2025年1月10日的日销售额趋势，生成分析报告和趋势图
   分析指标: 销售额
   时间范围: 2025-01-01-2025-01-10
   分析类型: 趋势分析

📈 二、核心分析结论
   整体趋势: 上升
   起始数值: 302.0
   结束数值: 417.0
   变化幅度: 115.0 (38.08%)
   峰值表现: 2025-01-07 达到峰值 465.0

📊 三、数据概览
   数据点数量: 10
   时间跨度: 2025-01-01 至 2025-01-10
   数据摘要: 平均值 343.60, 标准差 70.29

📸 四、可视化说明
   图表文件: 销售额_trend_analysis.png
   图表内容: 包含销售额的趋势线和柱状图对比

💡 五、业务建议
   1. 数据呈上升趋势，建议继续保持当前策略
   2. 关注峰值日期的成功因素，尝试复现
   3. 考虑扩大优势，加大投入

🔍 六、后续建议
   1. 可扩展分析维度，如同比、环比对比
   2. 建议结合其他业务指标进行综合分析
   3. 设置数据监控告警，及时发现异常

============================================================
📄 报告生成完成

📈 可视化图表已保存至: 销售额_trend_analysis.png
   请查看当前目录下的PNG文件

📊 原始数据预览（前5行）：
        date  销售额
0 2025-01-01  302
1 2025-01-02  391
2 2025-01-03  311
3 2025-01-04  235
4 2025-01-05  346
```

*来源：本机实测，2026-11-28。报告中的「分析时间」每次不同，其余数字由 `np.random.seed(42)` 固定，可复现。*

### 6.5 实测输出（离线，节选）

```text
⚠️ 警告: 未找到deepseek_API_KEY，将使用离线模式运行
模式: 离线模式
查询: 请分析2025年1月1日到2025年1月10日的日销售额趋势，生成分析报告和趋势图

[需求解析智能体] 正在解析用户需求...
[需求解析错误] 使用离线模式: 离线模式：未初始化 LLM，跳过模型调用
✅ 需求解析结果: {'metric': '销售额', 'time_range': '2025-01-01-2025-01-10', 'analysis_type': '趋势分析'}
...
📄 报告生成完成
📈 可视化图表已保存至: 销售额_trend_analysis.png
```

*来源：本机实测，2026-11-28。验法：把脚本复制到一个没有 `.env` 的临时目录运行（仓库文件未改动）。离线与在线在默认需求下得到同一份目标和同一组数据，报告结构完全一致。*

### 6.6 产物与位置

- **PNG 图表**：文件名形如 `销售额_trend_analysis.png`，保存在**进程的当前工作目录**，不是脚本所在目录。在仓库根目录运行就落在根目录；本次实测特意换了一个临时工作目录运行，图片确实落在那个目录里。
- **报告**：只打印到终端，没有落盘（想存文件的话，见[《代码详解》4.10](智能体工作流代码详解.md#L720)）。
- **数据表**：`raw_data` 是一个 `pandas.DataFrame`，报告之后会打印前 5 行和 `describe()` 统计。

### 6.7 已知小坑

| 现象 | 原因 | 说明 |
|---|---|---|
| 日志出现 `findfont: Failed to find font weight bold for SimHei` | 缺 SimHei 粗体字重 | 只是退化成正文字重，**不影响出图**；中文显示成方块才是真缺字体 |
| 找不到生成的 PNG | 图片存到 cwd | 在哪个目录运行就在哪找，或先 `cd` 到脚本目录再跑 |
| 每次数据一模一样 | `fetch_data` 固定了 `np.random.seed(42)` | 想让数据随机，删掉这行 |
| 「最近一周 / 上个月」都变成 1 月 1~10 日 | 相对时间还没实现，统一落到默认 10 天窗口 | 属于已知限制，不是 bug |
| 在线报告缺标题 | 原 `3.py` 的问题，已修复 | 报告头现在无条件拼接，在线/离线都完整 |

> 逐段解析与相对原 `3.py` 的 6 条修复清单见[《代码详解》第四章](智能体工作流代码详解.md#L485)。

---

## 7. 三者横向对比

| 维度 | `linear-workflow.py` | `non-linear-workflow.py` | `multi-agent-data-analysis-workflow.py` |
|---|---|---|---|
| 图形态 | 纯线性 | 条件分支 + 回边循环 | 纯线性（多角色） |
| 节点数 | 3 | 6 | 4 |
| 条件边 | 无 | 2 处 | 无 |
| 循环 / 重试 | 无 | 有，上限 1 次（三重保险） | 无 |
| 状态字段 | 3 | 6 | 6 |
| 单次 LLM 调用 | 1 | 每用例 2~3 | 1（离线 0） |
| 副作用 | 无 | 模拟查单、模拟落库 | 造数、画图存 PNG、拼报告 |
| 无 Key 时 | 导入即报错 | 导入即报错 | 自动离线，可跑完整流程 |
| 输出 | 终端摘要 | 5 个用例的最终响应 | 六段报告 + PNG |
| 典型用途 | 文档加工、内容审核 | 客服分流、校验重试 | 多角色协作的数据分析 |

共同点：都是「状态 + 节点 + 边」；节点签名都是 `(state) -> dict`；都用 `END` 收尾；都靠 `compile()` 得到可执行对象。

---

## 8. 常见问题

| 问题 | 处理 |
|---|---|
| `UnicodeEncodeError: 'gbk' codec can't encode ...` | 先 `$env:PYTHONIOENCODING="utf-8"`，脚本里的 ✅ 📊 🚀 在 GBK 控制台无法编码 |
| `OpenAIError: Missing credentials` | 根目录 `.env` 没配 `deepseek_API_KEY`；线性 / 非线性脚本在导入阶段就会崩，多智能体会转离线 |
| 运行完找不到图 | PNG 在当前工作目录，不在脚本目录 |
| 为什么 `import linear-workflow` 会跑一次模型 | 没有 `__main__` 保护，末尾直接 `invoke` |
| 想换模型 / 网关 | 改三处：`model`、`base_url`、`.env` 里的 Key 名；三份脚本配置一致 |
| 运行要多久、贵不贵 | 线性 1 次调用几秒；非线性 5 个用例、每例 2~3 次调用，几十秒到几分钟；多智能体 1 次调用。都是 `temperature=0`、输出短 |

更完整的排错表见[《代码详解》第八章](智能体工作流代码详解.md#L810)。

---

## 9. 延伸阅读

- 三份脚本的图结构（ASCII 版）、状态字段表、节点逐个拆解、修复清单：[`智能体工作流代码详解.md`](智能体工作流代码详解.md)
  - [一、先看全局：三种工作流形态](智能体工作流代码详解.md#L15)
  - [二、linear-workflow.py](智能体工作流代码详解.md#L162)
  - [三、non-linear-workflow.py](智能体工作流代码详解.md#L282)
  - [四、multi-agent-data-analysis-workflow.py](智能体工作流代码详解.md#L485)
  - [五、三个脚本横向对比](智能体工作流代码详解.md#L730)
  - [八、常见问题](智能体工作流代码详解.md#L810)
- 前几章：[`01 基础聊天机器人`](../01基础聊天机器人/README.md) ｜ [`02 带记忆的机器人`](../02带记忆的机器人/README.md) ｜ [`03 RAG 检索`](../03RAG检索/RAG.py代码详解.md)
- 仓库总览与运行命令：[根目录 `README.md`](../README.md)

---

> 本章脚本： [`linear-workflow.py`](linear-workflow.py) ｜ [`non-linear-workflow.py`](non-linear-workflow.py) ｜ [`multi-agent-data-analysis-workflow.py`](multi-agent-data-analysis-workflow.py)
