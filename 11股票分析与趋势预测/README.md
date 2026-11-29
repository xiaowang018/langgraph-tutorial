# 11 股票分析与趋势预测 —— 一条完整的数据流水线

> 本目录六份文件：
> **`stock-agent.py`**（716 行 / 33,126 字节）、**`env-check.py`**（68 行 / 2,736 字节）、**`.gitignore`**（7 行）、
> **`architecture.png`**（1,389×1,190 / 119,036 字节）、**`screenshot.png`**（1,920×3,743 / 579,143 字节）。
>
> 一句话概括：**输入一个 6 位股票代码和日期区间，脚本依次完成「取行情 → 清洗 → 算指标 → 画 K 线 → 写技术面 → 线性回归外推 3 日 → 给保守建议 → 汇总 Markdown 报告」八步，最后嵌进 Gradio 界面。前七步是纯确定性的数据计算，只有「文字解读」这一步可选地调模型润色。**
>
> ⚠️ **本章是教学演示，不是投资建议**：预测用的是「收盘价对交易日序号的一元线性回归」，没有基本面、没有消息面。

---

## 目录

- [1. 章节定位：一条「数据流水线」](#1-章节定位一条数据流水线)
- [2. 图与文件](#2-图与文件)
- [3. 运行准备：四种形态](#3-运行准备四种形态)
- [4. 逐节精讲](#4-逐节精讲)
- [5. 数据与预测口径](#5-数据与预测口径)
- [6. 实测输出](#6-实测输出)
- [7. 与教材第 12 章的差异](#7-与教材第-12-章的差异)
- [8. 密钥与安全提醒](#8-密钥与安全提醒)
- [9. 已知限制与未验证项](#9-已知限制与未验证项)
- [10. 常见问题](#10-常见问题)
- [11. 自查清单](#11-自查清单)

---

## 1. 章节定位：一条「数据流水线」

前面几章的主题是「编排」：04 章的工作流、07 章的多智能体、10 章的退款分支。这一章换了个方向——**做一条真的能跑出数、能画图、能出报告的数据流水线**，而且它跟前面所有章都不一样：

| 对比项 | 04 章多智能体数据分析 | 本章 |
|---|---|---|
| 数据来源 | `numpy` 随机造的模拟数据 | **akshare 真实 A 股日线**（可 `--mock` 降级到内置样本） |
| 计算内容 | 按类型统计 | **MA5/10/20、RSI14、日涨跌幅、一元线性回归** |
| 可视化 | matplotlib 落 PNG | **plotly 交互式 K 线**（嵌在页面里） |
| 模型角色 | 四个「智能体」各调一次模型 | **只在「文字解读」这一步可选调用**，不参与任何计算 |
| 产物 | 报告 + 图 | 一份完整 Markdown 报告（四节 + 风险提示） |

所以本章的「主角」不是模型，是**数据口径**：样本多少行、均线窗口多大、RSI 怎么算、回归的外推几天、置信度怎么定义。模型只在最后被请来「把一段规则文本说得顺一点」——而且**失败就退回规则文本，报告照出**。

### 1.1 一条请求的八步

```text
取数（akshare / mock 样本）→ 清洗（列名英文化 + 排序）→ 算指标（MA / RSI / 涨跌幅）
→ 画图（plotly K 线 + 均线 + 成交量）→ 技术面文字（规则 + 可选模型润色）
→ 预测（一元线性回归外推 3 日）→ 建议（保守模板 + 风险提示）→ 汇总（Markdown）
```

八步全是**固定边**，没有任何条件分支——这也是本章和 10 章最直观的差别：**确定性流程不需要路由**。

---

## 2. 图与文件

### 2.1 文件清单

| 文件 | 行数 / 大小 | 职责 |
|---|---|---|
| [`stock-agent.py`](stock-agent.py) | 716 行 / 33,126 字节 | 全部逻辑：取数、指标、画图、回归、报告、界面、CLI |
| [`env-check.py`](env-check.py) | 68 行 / 2,736 字节 | 依赖自检：10 个包逐个报版本，缺核心依赖返回 `1` |
| [`.gitignore`](.gitignore) | 7 行 | 排除 `.artifacts/`、`__pycache__/`、`*.py[cod]`、`.env` |
| [`architecture.png`](architecture.png) | 1,389×1,190 / 119,036 字节 | 教材作者的架构图（**不是本章运行截图**） |
| [`screenshot.png`](screenshot.png) | 1,920×3,743 / 579,143 字节 | 教材作者的界面截图（**不是本章运行截图**） |

### 2.2 架构图（教材原作者素材）

![架构图（教材原作者提供）](architecture.png)

> 图 ｜ [`architecture.png`](architecture.png)（1,389×1,190）
>
> **来源说明**：这张图与 [`screenshot.png`](screenshot.png) 都从教材 `第12章/` 原样复制（原名 `架构图.png` / `股票趋势预测智能分析系统.png`），是**教材作者**提供的素材，**不是本章的运行截图**。本章程序的实际节点名以下面 2.3 的 mermaid 为准。

### 2.3 图结构（与 `add_node` 完全一致）

```mermaid
flowchart LR
    S([START]) --> A[get_data<br/>校验 + 取行情]
    A --> B[preprocess<br/>列名英文化 + 排序]
    B --> C[calc_indicators<br/>MA / RSI / 涨跌幅]
    C --> D[generate_chart<br/>plotly K 线]
    D --> E[analyze<br/>技术面文字]
    E --> F[predict<br/>线性回归外推]
    F --> G[advice<br/>保守建议]
    G --> H[integrate<br/>汇总 Markdown]
    H --> E2([END])
```

| 节点 | 行号 | 做什么 | 失败时 |
|---|---|---|---|
| `get_data` | L441–L449 | 校验代码/日期 → 取数 | 写 `error`，链路中止 |
| `preprocess` | L452–L460 | 列名英文化、按日期排序、样本量检查 | 写 `error` |
| `calc_indicators` | L463–L472 | MA5/10/20、RSI14、涨跌幅 | 写 `error` |
| `generate_chart` | L475–L481 | 画 K 线；没 plotly 返回 `None` | **不中止**（图可选） |
| `analyze` | L484–L496 | 技术面文字（规则 + 可选模型） | 写 `error` |
| `predict` | L499–L508 | 线性回归外推 3 日 | 写 `error`（如缺 sklearn） |
| `advice` | L511–L523 | 保守建议 + 风险提示 | 写 `error` |
| `integrate` | L526–L544 | 拼 Markdown 报告 | 写 `error` |

**没有条件边**：八个节点用七条 `add_edge` 串成一条直线（L564–L572），每个节点只返回自己改的字段（增量），上游出错时后续节点原样透传 `error` 并且不再计算（见 [4.11](#411-八个节点l434l544)）。

### 2.4 数据流与降级路径

```mermaid
flowchart TD
    Q[6 位代码 + 日期区间] --> V{参数校验}
    V -->|不合法| X[error 字段 + 报告不出]
    V -->|合法| M{mock?}
    M -->|是| S1[内置 30 行样本<br/>MOCK_OHLC_ROWS]
    M -->|否| S2[akshare 真实日线<br/>stock_zh_a_hist_em]
    S2 -->|网络/接口失败| X
    S2 -->|空数据| X
    S1 --> P[清洗 + 指标 + 回归]
    P --> R[Markdown 报告]
    R --> U[Gradio 页面 / 终端]
    P -.可选.-> L[网关模型润色文字]
    L -.失败.-> P
```

三个降级点：**mock 换数据源**、**模型失败退回规则文本**、**plotly 缺失只出文字**——三处都不影响「报告能出」。

---

## 3. 运行准备：四种形态

### 3.1 依赖

```bash
# 仓库根目录
pip install -r requirements.txt
```

本仓库 `.venv` 实测版本（`env-check.py` 的输出，10 个包全绿）：

| 包 | 版本 | 用途 | 缺了会怎样 |
|---|---|---|---|
| `langgraph` | 1.2.22 | 工作流编排 | 跑不起来 |
| `langchain-openai` | 1.8.0 | 统一网关 | 文字解读退回规则 |
| `akshare` | 1.20.70 | A 股日线 | 只能 `--mock` |
| `plotly` | 7.2.0 | K 线图 | 只出文字报告 |
| `scikit-learn` | 1.9.1 | 线性回归 | 无法预测 |
| `pandas` | 2.3.3 | 数据清洗 | 跑不起来 |
| `numpy` | 2.5.5 | 数值计算 | 无法回归 |
| `gradio` | 5.50.0 | 网页界面 | 只能 `--selftest` |
| `python-dotenv` | 1.2.4 | 读根 `.env` | 需手动 export |
| `requests` | 2.34.2 | akshare 底层 HTTP | akshare 不可用 |

三个「顶层包不暴露子模块」的坑，本章用惰性导入绕开了（见 [4.1](#41-依赖与配置l28l79)）：`plotly.graph_objects`、`sklearn.linear_model` 都必须用 `importlib.import_module` 显式拿子模块。

### 3.2 环境变量

在仓库根目录的 `.env` 里配置（模板见 [`../.env.example`](../.env.example)）：

| 变量 | 必填 | 用途 | 默认值 |
|---|---|---|---|
| `LLM_API_KEY` | 否 | 网关密钥，**优先级最高** | 无 → 只走规则文本 |
| `deepseek_API_KEY` | 否 | 回退密钥 | 无 |
| `LLM_BASE_URL` | 否 | OpenAI 兼容地址 | `https://tokenrhythm.studio/v1` |
| `LLM_MODEL` | 否 | 模型名 | `deepseek-v4.1-flash-1017` |

```ini
LLM_BASE_URL=https://tokenrhythm.studio/v1
LLM_MODEL=deepseek-v4.1-flash-1017
LLM_API_KEY=你的网关密钥
```

**不配也能跑**：`call_llm()` 发现没有 key 直接返回空串（L374–L375），技术面和投资建议都用规则模板。**akshare 不需要 key**（公开接口）。

### 3.3 四种形态对应的命令

先设编码（Windows 中文控制台必需）：

```powershell
$env:PYTHONIOENCODING="utf-8"
```

| 形态 | 命令 | 说明 |
|---|---|---|
| 默认（界面） | `python "11股票分析与趋势预测/stock-agent.py"` | 起 Gradio，`127.0.0.1:7860` |
| 换端口 | 加 `--port 7861` | 7860 被占用时 |
| 无界面自测 | `python ".../stock-agent.py" --selftest` | 固定代码 + 固定区间跑整条链路 |
| 全离线自测 | `python ".../stock-agent.py" --mock --selftest` | 内置样本，不调 akshare、不调模型 |
| 环境自检 | `python "11股票分析与趋势预测/env-check.py"` | 10 个包逐个报版本 |

```bash
# 1) 界面（默认 127.0.0.1:7860）
python 11股票分析与趋势预测/stock-agent.py

# 2) 无界面自测：用 akshare 真实行情
python 11股票分析与趋势预测/stock-agent.py --selftest

# 3) 全离线：内置 30 行样本，不联网
python 11股票分析与趋势预测/stock-agent.py --mock --selftest

# 4) 环境自检
python 11股票分析与趋势预测/env-check.py
```

### 3.4 缺依赖时的行为

`main()` 在非 `--mock` 模式下会先 `check_dependencies()`（L683–L689）查 `akshare` / `plotly` / `sklearn` 三个顶层包：

```text
⚠️  缺少依赖 akshare, plotly, sklearn，无法获取真实行情。akshare：pip install akshare；plotly：pip install plotly；sklearn：pip install scikit-learn
    也可以直接用离线样本跑：python stock-agent.py --mock --selftest
```

**退出码 0**，不是 1——缺一个可选依赖不该让 CI 判红。缺 gradio 时同理：打印 `pip install "gradio>=5.0,<6.0"` 并 `return 0`（L649–L654）。

---

## 4. 逐节精讲

### 4.1 依赖与配置（L28–L79）

| 位置 | 内容 |
|---|---|
| L31–L35 | `MISSING_HINTS`：缺失依赖 → 安装命令 |
| L39–L43 | `pandas` 是硬依赖，缺了直接 `SystemExit(0)` |
| L45–L50 | `_optional_import()`：`__import__` 失败返回 `None` |
| L53–L58 | `_optional_import_submodule()`：**用 `importlib` 拿子模块** |
| L63–L72 | 业务常量（见下） |
| L75–L79 | 网关配置 + 股票代码正则 |

业务常量是本章「口径」的第一层：

| 常量 | 行号 | 值 | 含义 |
|---|---|---|---|
| `DEFAULT_STOCK_CODE` | L64 | `600519` | 默认样本股（贵州茅台） |
| `DEFAULT_START` / `DEFAULT_END` | L65–L66 | `2025-11-01` / `2025-12-31` | **固定区间**，保证自测可复现 |
| `FUTURE_DAYS` | L67 | `3` | 回归外推 3 个交易日 |
| `MIN_ROWS` | L68 | `25` | 少于 25 行算不出 MA20，直接判「样本不足」 |
| `MAX_ROWS` | L69 | `250` | 超过截断，避免单次请求过大 |
| `MA_WINDOWS` | L70 | `(5, 10, 20)` | 短期 / 中期 / 月线 |
| `RSI_WINDOW` | L71 | `14` | RSI 周期 |
| `ADVICE_TREND_THRESHOLD` | L72 | `0.01` | 日均斜率超过 1% 才算「明显趋势」 |

**为什么用 `importlib` 拿子模块**：`import plotly` 只执行 `plotly/__init__.py`，`plotly.graph_objects` 是子模块，顶层包不自动暴露；`import sklearn` 同理拿不到 `LinearRegression`。这两处如果只写 `__import__("plotly")`，后面 `plotly.graph_objects` 会 `AttributeError`。

### 4.2 内置样本 `MOCK_OHLC_ROWS`（L81–L135）

**30 行**手工构造的日线（2025-11-03 ~ 2025-12-12），价格围绕 1500 元缓慢上行 + 回撤：

| 列 | 含义 |
|---|---|
| 日期 | 交易日（跳过周末） |
| 开盘 / 最高 / 最低 / 收盘 | 盘中价，围绕收盘小幅偏移 |
| 成交量（手） | 3 万手上下 |

`load_mock_dataframe()`（L122–L135）把它转成与 akshare **同列名**的 `DataFrame`，这样 `preprocess()` 不用为两条数据源写两套逻辑。

**为什么要有 mock**：① 真实行情每天变，没有固定样本就没法做「逐字复现」的验收；② 非交易日 / 停牌时 akshare 可能返回空；③ 换机器没网也能跑。**它不是任何真实股票的历史**（见 [9.3](#93-内置样本是手工构造的)）。

### 4.3 状态 `AgentState`（L138–L156）

`TypedDict(total=False)`，11 个字段：

| 字段 | 写入者 | 含义 |
|---|---|---|
| `stock_code` / `start_date` / `end_date` / `mock` | 调用方 | 输入参数 |
| `stock_data` | `get_data` | 原始 DataFrame |
| `processed_data` | `preprocess` / `calc_indicators` | 清洗后的 DataFrame（**带指标列**） |
| `technical_indicators` | `calc_indicators` | 最新一根 K 线的 8 项指标 |
| `analysis_report` | `analyze` | 技术面文字 |
| `trend_chart` | `generate_chart` | plotly `Figure`（可能为 `None`） |
| `trend_prediction` | `predict` | 预测 dict（方向 / 置信度 / 未来 3 日价格） |
| `investment_advice` | `advice` | 建议 + 风险提示 |
| `final_report` | `integrate` | 最终 Markdown |
| `error` | 任何节点 | **非空即中止**，后续节点透传 |

`total=False` 是刻意的：字段由节点逐步写入，`error` 只在失败时存在。

### 4.4 参数校验（L162–L182）

| 函数 | 行号 | 校验 |
|---|---|---|
| `validate_stock_code()` | L162–L168 | 去掉 `.SH` / `.SZ` 后缀后**必须是 6 位数字**（`^\d{6}$`），否则 `ValueError` |
| `validate_date_range()` | L171–L182 | `YYYY-MM-DD` 格式、起点不晚于终点、**跨度不超过 400 天** |

教材的写法是「不是 `.SH` / `.SZ` 结尾就直接拼 `.SH`」（L74–L75）——任何字符串都能过，包括 `abc`、`12345678`、`DROP TABLE`。本章两道校验把「非法输入」挡在取数之前，错误信息还是中文的。

### 4.5 取数 `fetch_stock_data()`（L185–L213）

```text
mock=True  → load_mock_dataframe() 后按区间过滤
mock=False → import akshare → 取 stock_zh_a_hist_em（回退旧名 stock_zh_a_hist）
           → 捕获任何异常 → 转成中文 RuntimeError
           → 空数据 → 「非交易日或代码无效」
           → tail(MAX_ROWS)
```

三个关键点：

1. **接口改名**（L197–L200）：akshare 1.20.46 起 `stock_zh_a_hist` 改名为 `stock_zh_a_hist_em`，旧名会抛错。本章用 `getattr(akshare, "stock_zh_a_hist_em", None) or getattr(akshare, "stock_zh_a_hist", None)` **双名兼容**；
2. **前复权**（L207 `adjust="qfq"`）：剔除分红送股造成的价格跳空，否则均线和回归都会被除权日带偏；
3. **区间参数**（L205–L206）：`start_date` / `end_date` 去掉横线（akshare 要 `YYYYMMDD`）。

**mock 路径也按区间过滤**（L189–L192）：改区间后样本条数会变，自测能看出「参数确实生效了」。

### 4.6 清洗 `preprocess()`（L216–L237）

| 步骤 | 行号 | 做什么 |
|---|---|---|
| 改列名 | L218–L227 | 6 个中文列 → `date/open/high/low/close/volume` |
| 缺列检查 | L228–L231 | 少一列就 `ValueError`（列名对不上时早报错） |
| 只保留 6 列 | L232 | 丢掉 akshare 多给的列 |
| 日期转换 | L233 | `pd.to_datetime` |
| 去空 + 排序 | L234 | `dropna` + 按日期升序 + 重置索引 |
| 样本量检查 | L235–L236 | 少于 `MIN_ROWS=25` 行 → 「无法计算 MA20」 |

### 4.7 指标 `calc_indicators()`（L240–L265）

| 指标 | 公式 | 行号 |
|---|---|---|
| `ma5/10/20` | `close.rolling(window).mean()` | L243–L244 |
| `gain` / `loss` | `diff()` 后分别截正、截负，再做 14 日滚动均值 | L246–L248 |
| `rsi` | `100 - 100 / (1 + gain/loss)` | L250–L251 |
| `pct_change` | `close.pct_change() * 100` | L252 |

**RSI 这一行的坑**（L250）：`loss` 为 0 时 `gain / loss` 会除零。教材写的是 `rs = gain / loss if loss.sum() != 0 else 1`（L121）——对 pandas 的 `Series` 用 `if` 会直接报「truth value ambiguous」，而且 `loss.sum()` 判的是「整列有没有亏损」，不是「这一行」。本章改成 `loss.replace(0, nan)`，让除零变成 `NaN`、RSI 也变成 `NaN`，再由 L258–L261 的 `pd.isna` 统一渲染成「不可用」。

返回的 `indicators` 有 **8 个字段**（L255–L264）：最新价、涨跌幅、MA5/10/20、RSI14、近 5 日累计涨跌幅、样本行数——报告的第一节直接 `json.dumps` 它。

### 4.8 画图 `build_chart()`（L268–L303）

| 图层 | 行号 | 内容 |
|---|---|---|
| K 线 | L275–L279 | `Candlestick`（开高低收） |
| 三条均线 | L280–L284 | MA5 蓝 / MA10 橙 / MA20 绿 |
| 成交量 | L285–L294 | 柱状图，`/10000` 显示为「万手」，挂右轴 |
| 布局 | L295–L302 | 关闭 rangeslider、双 y 轴（价格 0.25–1 / 成交量 0–0.2）、横向图例、白底 |

**没有 plotly 就返回 `None`**（L271–L273）：图画不出来不影响文字报告和预测，这是本章的「图可选」设计。

### 4.9 回归 `fit_trend()`（L309–L354）

这是「预测」的全部实现，也是本章最需要讲清口径的地方（详见 [第 5 节](#5-数据与预测口径)）：

```python
y = data["close"].to_numpy(dtype=float)      # 收盘价
x = numpy.arange(len(y)).reshape(-1, 1)      # 交易日序号 0..n-1
model = LinearRegression().fit(x, y)         # 一元线性回归
future_x = [len(y), len(y)+1, len(y)+2]      # 外推 3 个交易日
```

| 输出字段 | 行号 | 含义 |
|---|---|---|
| `direction` | L336–L341 | 日均斜率 / 均价 > 1% → 看涨；< -1% → 看跌；否则震荡 |
| `daily_slope` / `daily_slope_pct` | L347–L348 | 每日涨跌金额 / 百分比 |
| `r2` | L349 | 拟合优度（0–1） |
| `confidence` | L343–L350 | `R² × 样本充分度`，夹到 0–1 |
| `future_prices` | L351 | 未来 3 个交易日的参考价 |
| `sample_rows` / `window_days` | L352–L353 | 样本行数 / 外推天数 |

**两个必须知道的点**：

- **`x` 是「交易日序号」不是真实日期**（L312 注释写明）：跳过周末和节假日，所以「3 个交易日后」不等于「3 个自然日后」；
- **置信度不是「准确率」**（L342–L344）：它是 `R² × min(1, n/250 + 0.5)`，一个「样本越足、拟合越像直线就越接近 1」的教学指标，**没有概率含义**。

### 4.10 文字生成（L357–L428）

| 函数 | 行号 | 做什么 |
|---|---|---|
| `build_prediction_text()` | L357–L366 | 把预测 dict 写成一段中文（含「教学演示，不是投资建议」） |
| `call_llm()` | L372–L386 | 调网关；无 key / 异常 → **返回空串** |
| `make_analysis_text()` | L389–L409 | 规则先给结论；有模型才润色，并附「（规则版：…）」 |
| `make_advice_text()` | L412–L428 | 保守模板 + 风险提示；有模型才润色，并附「（模板版：…）」 |

`call_llm()` 的三层降级值得单独看：

```python
if not LLM_API_KEY: return ""                 # ① 无 key
try: from langchain_openai import ChatOpenAI  # ② 包没装
except ImportError: return ""
try: ... return 文本
except Exception: return ""                   # ③ 网络/鉴权/超时全归零
```

**任何失败都退化成空串**，调用方（`make_analysis_text` / `make_advice_text`）拿到空串就用规则文本。这跟教材「`return f"API调用失败：{str(e)}"` 然后把这段错误文本写进报告」是相反的：**错误信息不进入报告**。

### 4.11 八个节点（L434–L544）

所有节点共享同一个「错误透传」套路（L434–L438）：

```python
def _halted(state):
    if state.get("error"):
        return {"error": state["error"]}   # 上游出错 → 原样透传，不再计算
    return None
```

于是每个节点开头都是：

```python
halted = _halted(state)
if halted:
    return halted
```

| 节点 | 行号 | 返回（增量） |
|---|---|---|
| `get_data_node` | L441–L449 | `stock_code` / `start_date` / `end_date` / `stock_data` |
| `preprocess_node` | L452–L460 | `processed_data` |
| `calc_indicators_node` | L463–L472 | `processed_data`（带指标列）+ `technical_indicators` |
| `generate_chart_node` | L475–L481 | `trend_chart` |
| `analyze_node` | L484–L496 | `analysis_report` |
| `predict_node` | L499–L508 | `trend_prediction` |
| `advice_node` | L511–L523 | `investment_advice` |
| `integrate_node` | L526–L544 | `final_report` |

**每个节点只写自己负责的字段**，一个 `{**state, ...}` 都没有（教材 15 处整包合并）。`integrate_node` 拼出的报告固定四节 + 风险提示（L533–L543），首行是 `# <代码> 股票分析预测报告`——自测就是取这行做断言。

### 4.12 建图、自测、界面、入口（L550–L716）

#### 4.12.1 惰性建图（L550–L584）

```python
def build_agent():                     # 调用时才 import langgraph
    from langgraph.graph import END, START, StateGraph
    ...
    return graph.compile()

_AGENT = None

def get_agent():                       # 进程内单例
    global _AGENT
    if _AGENT is None:
        _AGENT = build_agent()
    return _AGENT
```

**`import` 阶段不建图、不建客户端**：`langgraph` 的 import 也在函数内（L552）。教材是模块级 `agent = build_agent()`（L345），import 就编译。

#### 4.12.2 自测（L601–L644）

| 行号 | 内容 |
|---|---|
| L601–L603 | `SELFTEST_CASES`：一条用例（600519 + 固定区间） |
| L606–L612 | `_first_line()`：取报告里第一条非空、非标题、非分隔线的内容 |
| L615–L644 | `run_selftest(mock)`：跑用例、打印「行数 → 指标 → 预测」+ 报告首行 |

自测**把异常当真错误处理**（L623–L626 捕获后 `failures += 1`），任何失败最终 `return 1`——这是给 CI 用的，不能静默。

#### 4.12.3 界面（L647–L680）

| 元素 | 行号 | 作用 |
|---|---|---|
| 延迟 import gradio | L649–L654 | 缺依赖打印安装命令 + `return 0` |
| `analyze_ui()` | L656–L664 | 返回 `(报告 Markdown, plotly 图)`；参数错误直接回显中文 |
| 三个输入框 | L669–L672 | 代码 / 开始日期 / 结束日期 |
| 报告 + 图 | L674–L676 | `gr.Markdown` + `gr.Plot` |
| 启动 | L679 | `127.0.0.1` + `--port` + `share=False` |

#### 4.12.4 入口（L692–L712）

| 行号 | 动作 |
|---|---|
| L694–L698 | 三个参数：`--selftest` / `--mock` / `--port`（默认 7860） |
| L700–L701 | `--mock` 打印离线提示 |
| L702–L708 | 非 mock 先查依赖，缺了打印提示 + 安装命令，`return 0` |
| L710–L712 | `--selftest` → 终端跑用例；否则 → 起界面 |

---

## 5. 数据与预测口径

这一节把「数字是怎么来的」摊开，避免把教学演示当成真的分析。

### 5.1 样本与窗口

| 项 | 值 | 说明 |
|---|---|---|
| 默认代码 | `600519` | 贵州茅台（教材示例常用样本） |
| 默认区间 | `2025-11-01` ~ `2025-12-31` | 固定，保证自测可复现 |
| mock 样本 | **30 行**（2025-11-03 ~ 2025-12-12） | 手工构造 |
| 真实行情 | 实测 **43 行** | akshare 前复权日线 |
| 样本下限 | `MIN_ROWS = 25` | 少于 25 行算不出 MA20 |
| 样本上限 | `MAX_ROWS = 250` | 超过截断 |
| 均线窗口 | `5 / 10 / 20` | 短期 / 中期 / 月线 |
| RSI 周期 | `14` | 常见默认值 |
| 外推天数 | `3` 个交易日 | `FUTURE_DAYS` |

### 5.2 指标口径

| 指标 | 公式 | 注意 |
|---|---|---|
| MA_n | 最近 n 个交易日收盘价均值 | 前 n-1 行为 `NaN`，报告里显示为 `null` |
| RSI14 | `100 - 100/(1 + gain_ma14 / loss_ma14)` | `loss=0` 时 RSI 为 `NaN`（显示「不可用」），不是 0/100 |
| 涨跌幅 | `close.pct_change() * 100` | 第一行为 `NaN`，摘要里按 0 处理 |
| 近 5 日累计涨跌幅 | 最近 5 个交易日 `pct_change` 求和 | 粗略指标，不做复利 |

### 5.3 回归口径

```text
模型：close = a + b · t          t = 0, 1, ..., n-1（交易日序号）
外推：t = n, n+1, n+2            → 未来 3 个交易日参考价
方向：b / mean(close) >  1%      → 看涨
      b / mean(close) < -1%      → 看跌
      其它                        → 震荡
置信度：R² × min(1, n/250 + 0.5)，夹到 [0, 1]
```

**这套口径的边界**（[第 9 节](#9-已知限制与未验证项)会再强调）：

- 一元线性回归假设「价格随时间线性变化」，真实市场不是这样；
- `R²` 高只说明「这段历史像一条直线」，不说明未来会沿这条线走；
- 置信度是**教学用的加权值**，不是概率；
- 没有成交量、波动率、基本面、行业对比、消息面。

### 5.4 报告结构

`integrate_node`（L533–L543）固定输出四节：

```text
# <代码> 股票分析预测报告

**区间**：<start> ~ <end>（离线样本数据 / akshare 实时行情）

## 一、核心指标        ← JSON 块（8 项）
## 二、技术面分析      ← make_analysis_text
## 三、走势预测        ← build_prediction_text
## 四、投资建议        ← make_advice_text（含风险提示）

---
⚠️ 风险提示：…不构成任何投资决策依据…
```

---

## 6. 实测输出

四条路径全部来自本机真跑（`$env:PYTHONIOENCODING="utf-8"` + `.venv\Scripts\python.exe`）。

### 6.1 `--mock --selftest`（可逐字复现）

```powershell
.venv\Scripts\python.exe "11股票分析与趋势预测\stock-agent.py" --mock --selftest
```

```text
ℹ️  离线 mock 模式：使用内置样本行情，不调 akshare、不调大模型。
股票分析｜模式：离线 mock
[600519] 取到 30 行数据 → 指标 MA5=1611.66 MA20=1578.07 RSI14=78.35 → 预测 震荡（置信度 0.565）
    报告首行：600519 股票分析预测报告
✅ 自测完成：1 条用例全部通过。
```

退出码 `0`，**5 行**。这条命令不需要网络、不需要 key、不需要界面依赖，是验收主入口。

### 6.2 真行情 `--selftest`

```powershell
.venv\Scripts\python.exe "11股票分析与趋势预测\stock-agent.py" --selftest
```

```text
股票分析｜模式：akshare 实时行情
[600519] 取到 43 行数据 → 指标 MA5=1371.42 MA20=1371.05 RSI14=44.2 → 预测 震荡（置信度 0.211）
    报告首行：600519 股票分析预测报告
✅ 自测完成：1 条用例全部通过。
```

退出码 `0`，**4 行**（比 mock 少一行「离线提示」）。

> ⚠️ **这组数字会变**：实测于 **2026-11-29**，区间固定 `2025-11-01 ~ 2025-12-31`。换一天跑、换一个区间，行数（43）、MA5（1371.42）、MA20（1371.05）、RSI14（44.2）、置信度（0.211）都会变——**真实行情每天不同**。只有 `--mock` 那组是稳定的。

### 6.3 环境自检 `env-check.py`

```powershell
.venv\Scripts\python.exe "11股票分析与趋势预测\env-check.py"
```

```text
========================================================
第 11 章 股票分析｜环境自检
========================================================
Python：3.12.3（D:\langgraph-tutorial\.venv\Scripts\python.exe）

✅ langgraph          1.2.22       工作流编排
✅ langchain-openai   1.8.0        统一 OpenAI 兼容网关
✅ akshare            1.20.70      A 股日线行情（可缺，缺了只能 --mock）
✅ plotly             7.2.0        K 线图（可缺，缺了只出文字报告）
✅ scikit-learn       1.9.1        线性回归预测（可缺，缺了无法预测）
✅ pandas             2.3.3        数据清洗
✅ numpy              2.5.5        数值计算
✅ gradio             5.50.0       网页界面（可缺，缺了只能 --selftest）
✅ python-dotenv      1.2.4        读取根目录 .env
✅ requests           2.34.2       akshare 底层 HTTP
--------------------------------------------------------
✅ 环境自检通过：核心依赖齐全。
```

退出码 `0`。缺核心依赖时**表格照打**、最后打印缺哪些 + 安装命令，返回 `1`（L56–L60）。

### 6.4 无 key 自动降级

把 `stock-agent.py` 单独拷到**上四级都没有 `.env`** 的临时目录，跑 `--selftest`：

```text
股票分析｜模式：akshare 实时行情
[600519] 取到 43 行数据 → 指标 MA5=1371.42 MA20=1371.05 RSI14=44.2 → 预测 震荡（置信度 0.211）
    报告首行：600519 股票分析预测报告
✅ 自测完成：1 条用例全部通过。
```

退出码 `0`。**输出与有 key 时完全一样**——因为模型只润色「技术面」和「投资建议」两段文字，而自测只打印「指标 + 预测 + 报告首行」。没有 key 时这两段退回规则模板，报告结构不变。

### 6.5 缺依赖降级

拦截 `akshare` / `plotly` / `sklearn` 三个 import 后跑默认命令（非 `--mock`）：

```text
⚠️  缺少依赖 akshare, plotly, sklearn，无法获取真实行情。akshare：pip install akshare；plotly：pip install plotly；sklearn：pip install scikit-learn
    也可以直接用离线样本跑：python stock-agent.py --mock --selftest
```

退出码 `0`。

### 6.6 界面真启（Gradio 5.50.0）

```powershell
.venv\Scripts\python.exe "11股票分析与趋势预测\stock-agent.py" --mock --port 7864
```

实测：`http://127.0.0.1:7864` 返回 **HTTP 200**，页面约 **11.9 KB**（实测 11,943 字节，随启动会话略有浮动），含 `gradio` 与标题「股票趋势」；结束进程后 `Get-NetTCPConnection -LocalPort 7864` 记录数 **0**。

![界面截图（教材原作者提供）](screenshot.png)

> 图 ｜ [`screenshot.png`](screenshot.png)（1,920×3,743）：**教材作者**的界面截图，不是本章运行截图（本章只做了 HTTP 200 与页面关键字校验，没有截图）。

---

## 7. 与教材第 12 章的差异

教材原稿是 `LangGraph-Dev-AI-Agent-Code/第12章/stock_agent.py`（**391 行**）+ `env_check.py`（**27 行**）。本章重写为 716 行 + 68 行，逐条说清改了什么、为什么。

### 7.1 模型调用：`requests.post` 直连 DashScope → `ChatOpenAI` 网关

| 项 | 教材 | 本章 |
|---|---|---|
| 客户端 | `requests.post(API_URL, ...)`（L51）+ 手拼 header | `ChatOpenAI`（L381） |
| 密钥 | `DASHSCOPE_API_KEY`（L25 / L30 / L34） | `LLM_API_KEY` 优先、回退 `deepseek_API_KEY`（L75） |
| 地址 | 写死 DashScope 端点（L26） | `LLM_BASE_URL`，默认团队网关（L76） |
| 失败 | `return f"API调用失败：{str(e)}"`（L56），**错误文本进报告** | `return ""`（L385），调用方退回规则模板 |
| 无 key | `return "错误：未配置DASHSCOPE_API_KEY"`（L31），同样进报告 | 静默返回空串（L374–L375） |

**为什么**：全仓库统一走 OpenAI 兼容网关（01–10 章都是）。更重要的是「错误信息不进入报告」——一份给用户看的分析报告里出现 `API调用失败：401 Unauthorized` 既没用又难看。

### 7.2 整包 `{**state}` 回写 → 只返回增量

| 项 | 教材 | 本章 |
|---|---|---|
| 节点返回 | `return {**state, "processed_data": df}`，**15 处**（L88 / L90 / L94 / L105 / L109 等） | `return {"processed_data": ...}`（L447 / L458 / L470 / L481 / L494 / L506 / L521 / L544） |

**为什么**：整包回写等于每个节点把上一版完整复制一遍，字段多时容易出现「某节点忘了带字段」的隐蔽 bug，也和 LangGraph 的增量合并语义相反。**08 / 09 / 10 章都为这条改过一次**。

### 7.3 模块级建图 → 惰性单例

| 项 | 教材 | 本章 |
|---|---|---|
| 建图 | `agent = build_agent()`（L345），import 即编译 | `get_agent()`（L579–L584）第一次用时才建 |

**为什么**：import 有副作用的模块不能安全被引用（测试、打包、`--help` 都会触发编译）。本章连 `langgraph` 的 import 都放进了 `build_agent()`（L552）。

### 7.4 偷偷装包 / 自动开浏览器 → 全部去掉

| 项 | 教材 | 本章 |
|---|---|---|
| 装包 | `os.system("pip install plotly -q")`（L390） | 删除；缺依赖打印中文提示 + `return 0`（L702–L708） |
| 浏览器 | `launch(..., inbrowser=True)`（L391） | 去掉；`launch(server_name, server_port, share=False)`（L679） |
| 端口 | 写死 7860 | `--port` 可配（L697） |

**为什么**：脚本不该在运行时改用户环境（`pip install` 可能升/降级别的包，还可能卡在网络上）；`inbrowser=True` 在无头环境会报错；写死端口多实例会撞车。

### 7.5 没有代码校验 → 两道校验

| 项 | 教材 | 本章 |
|---|---|---|
| 股票代码 | `if not (code.endswith(".SH") or code.endswith(".SZ")): code = f"{code}.SH"`（L74–L75）——**任何字符串都放行** | `validate_stock_code()`：去掉后缀后必须 6 位数字（L162–L168） |
| 日期 | 写死「最近 30 天」（L80–L81） | `validate_date_range()`：格式 / 顺序 / 跨度 ≤ 400 天（L171–L182） |

**为什么**：教材的写法让 `abc`、`12345678` 甚至注入字符串都能走到取数；本章把它挡在 `get_data` 第一行。

### 7.6 `except Exception` 写进报告 → 写 `error` 字段 + 非零退出

| 项 | 教材 | 本章 |
|---|---|---|
| 取数失败 | `except Exception as e: return {**state, "analysis_report": f"数据获取失败：{e}"}`（L90）——**后面节点拿 `None` 一路蒙混** | `return {"error": ...}`（L449），后续节点 `_halted()` 透传（L434–L438） |
| 自测失败 | 无自测 | `failures` 计数 → `return 1`（L640–L644） |

**为什么**：把错误塞进 `analysis_report` 会让下游以为「有分析结果」，最终报告里混一句「数据获取失败」其余全是 `None` 拼出来的空壳。本章任何节点出错只写 `error`，报告根本不出。

> 说明：教材第 12 章**没有裸 `except`**（2 处都是 `except Exception as e:`，L55 / L89），问题在「一律 Exception + 写进报告」，不是「裸」。

### 7.7 RSI 的 Series 判空 → 向量化

| 项 | 教材 | 本章 |
|---|---|---|
| 写法 | `rs = gain / loss if loss.sum() != 0 else 1`（L121） | `rs = gain / loss.replace(0, nan)`（L250） |

**为什么**：对 pandas `Series` 用 `if` 会抛「truth value is ambiguous」；而且 `loss.sum()` 判的是整列，不是单行。本章让除零自然产生 `NaN`，再由 `pd.isna` 渲染成「不可用」。

### 7.8 akshare 接口改名

| 项 | 教材 | 本章 |
|---|---|---|
| 接口 | `ak.stock_zh_a_hist(...)`（L77） | 优先 `stock_zh_a_hist_em`，回退旧名（L198） |

**为什么**：akshare 1.20.46 起改名，旧名直接 `AttributeError`。双名兼容能同时跑在新旧版本上；两个都没有时给出「请升级 akshare」的中文提示（L200）。

### 7.9 没有离线形态 → 内置样本 + `--mock`

| 项 | 教材 | 本章 |
|---|---|---|
| 离线 | 无 | `MOCK_OHLC_ROWS`（L87–L119，30 行）+ `--mock` |
| 可复现 | 同一天两次跑可能不同；非交易日可能空 | 固定样本 + 固定区间 → 输出逐字可复现 |

**为什么**：没有固定样本就没法做「输出逐字一致」的验收，也没法在无网机器上跑。

### 7.10 `env_check.py`：一路 import → 统一查 10 个包

| 项 | 教材 | 本章 |
|---|---|---|
| 结构 | 7 个顶层 `import`（L7–L13），缺一个就崩 | `importlib.metadata.version()` 逐个查，**缺了也把表打完**（L48–L53） |
| 覆盖 | 7 个包 | 10 个包（多查 scikit-learn / numpy / langchain-openai） |
| 退出码 | 无约定 | 核心依赖缺 → `1`；齐全 → `0`（L56–L64） |

**为什么**：环境自检的意义就是「在缺东西时告诉你缺什么」，一路 import 崩在第一个包上等于没自检。

### 7.11 其他改动

| 项 | 教材 | 本章 |
|---|---|---|
| 预测类型 | `trend_prediction: str`（一段文字） | `dict`（方向 / 斜率 / R² / 置信度 / 未来价），文字由 `build_prediction_text` 生成 |
| 日期区间 | 写死最近 30 天 | `--selftest` 用固定区间；界面可传起止日期 |
| `--selftest` / `--mock` | 无（只有界面） | 两种无界面形态（L692–L712） |
| 报告首行 | 无固定格式 | `# <代码> 股票分析预测报告`（自测断言用） |

---

## 8. 密钥与安全提醒

- 教材 `第12章/.env` 里有**真实密钥**（`DASHSCOPE_API_KEY`），本章目录**不收录** `.env`（章级 `.gitignore` 也排掉了它）。
- 本章实测输出均已脱敏：只有模式行、代码、行数、指标、预测方向，**不含 key、不含请求 URL、不含远端异常原文**。
- `call_llm()` 把任何异常都变成空串（L385），**错误信息不进入报告**，也不写日志。
- 界面无鉴权，默认只监听 `127.0.0.1` 且 `share=False`（L679）。**不要改成 `0.0.0.0`** 对外暴露。
- 提交前自查：

  ```bash
  git status --short
  git diff --cached | grep -nE 'sk-[A-Za-z0-9_-]{16,}|ark-[a-f0-9]{8}-|LTAI|lsv2_|tvly_|gho_'
  ```

- 如果不小心把 `.env` 提交过：**立刻到服务商后台吊销并轮换**。

---

## 9. 已知限制与未验证项

### 9.1 行情依赖 akshare 实时源

`fetch_stock_data()` 走 akshare 的东财接口（`stock_zh_a_hist_em`），**非交易日 / 停牌可能返回空数据**，真实数字每天都会变。本章的实测值（43 行、MA5=1371.42 等）只代表**采集当天**，换一天跑必然不同。

### 9.2 预测是教学演示，不是投资建议

`fit_trend()` 做的是「收盘价 vs 交易日序号」的一元线性回归：

- 样本 25–250 行，外推 **3 个交易日**；
- 置信度 = `R² × 样本充分度`，**没有概率含义**；
- 没有基本面、行业对比、消息面、资金面。

**它不能用于任何真实投资决策**，报告末尾也固定带风险提示（L541–L542）。

### 9.3 内置样本是手工构造的

`MOCK_OHLC_ROWS`（L87–L119）是**手工编的 30 行数据**，围绕 1500 元缓慢上行 + 回撤，**不是任何真实股票的历史**。它只用于「让 `--mock` 的输出逐字可复现」。

### 9.4 两张 PNG 是教材原作者素材

`architecture.png` 与 `screenshot.png` 都从教材 `第12章/` 原样复制（原名 `架构图.png` / `股票趋势预测智能分析系统.png`），是**教材作者**的素材，**不是本章运行截图**。本章只做了 HTTP 200 与页面关键字校验，没有自己截图（当前模型也不支持图像输入，无法目视核对内容）。

### 9.5 真实行情依赖网络

本轮实测 akshare 联网可用（600519 在 `2025-11-01 ~ 2025-12-31` 返回 43 行）。若换到无网/被墙的环境，取数会抛中文错误（`akshare 取数失败（网络或接口变动）`），此时只能 `--mock`。

### 9.6 模型只做文字润色

`call_llm()` 只被 `make_analysis_text` / `make_advice_text` 调用，**不参与任何计算、不参与任何分支**。界面单轮（每次提交新状态）、无鉴权、默认仅监听 `127.0.0.1`。

---

## 10. 常见问题

| 问题 | 排查方向 |
|---|---|
| 跑起来报 `未安装 akshare` | 没装依赖：`pip install akshare`；或先 `--mock` 跑通 |
| 报「区间没有行情数据」 | 非交易日 / 停牌 / 代码无效；换区间或换代码，或 `--mock` |
| 报「有效行情只有 N 行，少于 25 行」 | 区间太短：MA20 需要至少 25 个交易日 |
| 报「当前 akshare 版本没有 stock_zh_a_hist_em」 | akshare 太老：`pip install -U akshare` |
| 真实行情每次数字都不同 | **正常**：真实日线每天变，只有 `--mock` 可复现（见 [9.1](#91-行情依赖-akshare-实时源)） |
| 报告里 MA5 是 `null` | 样本不足 5 行；或区间里有效交易日太少 |
| 没有 K 线图 | 没装 plotly（只出文字报告），或页面组件没渲染 |
| 文字风格变了 | 配了 `LLM_API_KEY` 会走模型润色；不配就是规则模板 |
| 界面起不来 | 缺 gradio 会打印 `pip install "gradio>=5.0,<6.0"` 并 `exit 0`；可先 `--selftest` |
| 端口被占 | 加 `--port 7861` |
| 中文/emoji 乱码 | 先 `$env:PYTHONIOENCODING="utf-8"`（或 `chcp 65001`） |

---

## 11. 自查清单

读完 / 跑完这一章，应该能回答：

- [ ] 这一章和 04 章的「多智能体数据分析」差在哪？（数据源、计算内容、模型角色）
- [ ] 八个节点分别做什么？为什么没有条件边？
- [ ] `MOCK_OHLC_ROWS` 为什么必须存在？它解决了哪三个问题？
- [ ] 为什么 `plotly.graph_objects` 和 `sklearn.linear_model` 要用 `importlib` 拿？
- [ ] akshare 的接口为什么改名了？本章怎么兼容新旧版本？
- [ ] RSI 那行为什么要 `loss.replace(0, nan)`？教材的写法错在哪？
- [ ] 回归的 `x` 为什么是「交易日序号」而不是真实日期？
- [ ] 置信度是怎么算的？它为什么不是「准确率」？
- [ ] 节点失败时为什么只写 `error` 字段，而不是写进 `analysis_report`？
- [ ] 为什么模块级建图是问题？`get_agent()` 怎么解决？
- [ ] 模型在本章做了什么、没做什么？没有 key 时会发生什么？
- [ ] 要把这一章变成「多股票对比 + 回测」的系统，至少还缺哪几块？

---

> 相关文档：仓库根目录 [`README.md`](../README.md) ｜ 多智能体数据分析 [`04智能体工作流/智能体工作流代码详解.md`](../04智能体工作流/智能体工作流代码详解.md) ｜ 工具与外部世界 [`05数据库与多工具协作/README.md`](../05数据库与多工具协作/README.md) ｜ 界面与追踪 [`08界面部署与链路追踪/README.md`](../08界面部署与链路追踪/README.md) ｜ 上一章（退款分支与审核）[`10电商退款流程与人工审核/README.md`](../10电商退款流程与人工审核/README.md)
>
> 本章两张图片（`architecture.png` / `screenshot.png`）均为教材原作者素材，见 [2.2](#22-架构图教材原作者素材) 与 [6.6](#66-界面真启gradio-5500)；图结构本身另有 mermaid 源码（[2.3](#23-图结构与-add_node-完全一致) / [2.4](#24-数据流与降级路径)）。
