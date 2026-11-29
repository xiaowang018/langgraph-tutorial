# LangGraph 教程（01 · 02 · 03 · 04 · 05 · 06 · 07 · 08 · 09 · 10 · 11）

跟着 [LangGraph](https://github.com/langchain-ai/langgraph) 一步一步写出来的实战代码：从「最小聊天机器人」起步，逐步加上工具调用与多轮记忆、带私有知识库的 RAG 检索问答，用多智能体的数据分析流水线把「状态 + 节点 + 边」组合成能落地的业务工作流，再让节点去调用真实世界——天气 API、股票行情、计算器与 MySQL，把状态存下来、让多个角色分工协作，最后把图做成能上线的应用（Gradio 界面 + LangSmith 追踪），并落到三个真实业务场景：旅行规划、退款处理、股票分析。

## 学习路线

```mermaid
flowchart TD
    subgraph BASE[对话与记忆：先把图跑起来]
        C1[01 基础聊天机器人<br/>START → chatbot → END]
        C2[02 带记忆的机器人<br/>chat ⇄ tools + MemorySaver]
    end
    subgraph KNOW[知识与编排：让图能查、能分支]
        C3[03 RAG 检索<br/>judge_retrieve → retrieve / generate_answer]
        C4[04 智能体工作流<br/>线性 / 条件路由 + 重试 / 多智能体]
    end
    subgraph TOOL[工具与外部世界：让节点真正做事]
        C5[05 数据库与多工具协作<br/>天气查询 / 多工具协同 / NL2SQL]
    end
    subgraph ORCH[状态与协作：让状态活下来、让角色分工]
        C6[06 状态持久化与断点续跑<br/>checkpointer + 断点续跑 + 自定义后端]
        C7[07 多智能体协作与主管模式<br/>主管 → 专职 agent → 合并]
    end
    subgraph SHIP[上线与可观测：把图做成应用]
        C8[08 界面部署与链路追踪<br/>Gradio 界面 + LangSmith 追踪]
    end
    subgraph APP[应用与流程：把图做成真实业务]
        C9[09 旅游规划智能体与长期记忆<br/>模块化五文件 + SQLite 偏好]
        C10[10 电商退款流程与人工审核<br/>规则路由 + 审核三态]
    end
    subgraph DATA[数据与预测：真实行情与指标]
        C11[11 股票分析与趋势预测<br/>akshare 行情 + 线性回归]
    end
    C1 --> C2 --> C3 --> C4 --> C5 --> C6 --> C7 --> C8 --> C9 --> C10 --> C11
    classDef base fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    classDef know fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef tool fill:#fff3e0,stroke:#ef6c00,color:#e65100
    classDef orch fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
    classDef ship fill:#eceff1,stroke:#455a64,color:#263238
    classDef app fill:#e0f2f1,stroke:#00695c,color:#004d40
    classDef data fill:#fce4ec,stroke:#ad1457,color:#880e4f
    class C1,C2 base
    class C3,C4 know
    class C5 tool
    class C6,C7 orch
    class C8 ship
    class C9,C10 app
    class C11 data
```

> 图例：蓝＝对话与记忆；绿＝检索与编排；橙＝工具与外部数据；紫＝状态与协作；灰＝上线与可观测；青＝应用与流程；粉＝数据与预测。每章 README 里还有该章脚本的真实图结构（节点名与源码一致）。

## 当前进度

| 目录 | 主题 | 状态 |
|---|---|---|
| [`01基础聊天机器人/`](01基础聊天机器人/) | 最小可运行的聊天机器人（单向图） | ✅ 含章 README |
| [`02带记忆的机器人/`](02带记忆的机器人/) | 工具调用 + 多轮记忆（ReAct 循环 + checkpointer） | ✅ |
| [`03RAG检索/`](03RAG检索/) | RAG 检索增强问答：PDF 知识库 → FAISS 向量检索 → 条件分支图 | ✅ |
| [`04智能体工作流/`](04智能体工作流/) | 工作流三形态：线性 / 条件路由 + 重试 / 多智能体数据分析流水线 | ✅ |
| [`05数据库与多工具协作/`](05数据库与多工具协作/) | 工具调用与数据库问答：天气查询 / 多工具协同 / NL2SQL | ✅ |
| [`06状态持久化与断点续跑/`](06状态持久化与断点续跑/) | 检查点机制、异常恢复与断点续跑、自定义 `BaseCheckpointSaver`（本地文件 + OSS） | ✅ |
| [`07多智能体协作与主管模式/`](07多智能体协作与主管模式/) | 主管分类 → 分发 → 汇总、专职 agent、工具调用与输出解析 | ✅ |
| [`08界面部署与链路追踪/`](08界面部署与链路追踪/) | Gradio 界面、LangSmith 追踪、意图路由的客服应用 | ✅ |
| [`09旅游规划智能体与长期记忆/`](09旅游规划智能体与长期记忆/) | 模块化五文件、SQLite 长期偏好、高德工具链（无 key 降级） | ✅ |
| [`10电商退款流程与人工审核/`](10电商退款流程与人工审核/) | 规则路由（模型不参与决策）、`--audit` 三态模拟审核、边界停止路径 | ✅ |
| [`11股票分析与趋势预测/`](11股票分析与趋势预测/) | akshare 真实行情、MA/RSI 指标、一元线性回归预测（教学演示） | ✅ |

## 目录结构

```
.
├── 01基础聊天机器人/
│   ├── basic-chatbot.py              # 最小聊天机器人
│   └── README.md                     # 代码详解：单向图、逐段讲解、实测输出、失忆演示
├── 02带记忆的机器人/
│   ├── Memory-Tool-Chatbots.py       # 带记忆 + 工具调用的机器人
│   ├── README.md                     # 代码详解、图结构、案例演示
│   ├── graph-structure.png           # 图结构
│   └── graph-compare.png             # 01 / 02 图结构对比
├── 03RAG检索/
│   ├── RAG.py                        # RAG 主脚本（环境自检 / 索引缓存 / --mock 离线演示）
│   ├── RAG.py代码详解.md             # 逐段讲解：整体架构、六步流程、设计决策、FAQ
│   ├── 环境修复说明.md               # 依赖、.env、模型回退、PDF / 索引等环境说明
│   ├── rag_graph.png                 # 运行流程图（离线建库 + 在线问答 + 共享状态）
│   ├── test.pdf                      # 示例知识库文档
│   └── .gitignore                    # 排除 .env / 向量索引 / 缓存
├── 04智能体工作流/
│   ├── linear-workflow.py            # 线性工作流：清洗 → LLM 摘要 → 格式化
│   ├── non-linear-workflow.py        # 条件路由 + 重试循环：智能客服分流
│   ├── multi-agent-data-analysis-workflow.py   # 多智能体：需求解析 → 造数画图 → 分析 → 报告
│   ├── README.md                     # 章级导读：三脚本定位、图结构、运行与实测输出
│   └── 智能体工作流代码详解.md       # 逐段讲解：三张图、状态/节点/路由、修复清单、FAQ
├── 05数据库与多工具协作/
│   ├── weather_query_deepseek.py     # 天气问答：3 节点 + 2 次模型调用（OpenWeather + 网关）
│   ├── LangGraph_Multi-tool_Collaborative_AI_Assistant.py   # 多工具协同：规则解析 + 条件边 → 高德 / 新浪 / 计算器
│   ├── LangGraph_database_connection_and_operation.py   # NL2SQL：3 节点 + 三个 @tool + 两段式 SQL
│   └── README.md                     # 章级导读：四张流程图、行号锚点、网关改造白名单
├── 06状态持久化与断点续跑/
│   ├── customer-service-state-machine.py   # 客服状态机：意图识别 → 生成回答（最小状态机骨架）
│   ├── data-analysis-with-recovery.py      # 数据分析：MemorySaver + 本地快照，--fail-once 演示断点续跑
│   ├── custom-checkpointer-local-oss.py    # 自定义检查点器：BaseCheckpointSaver（本地文件 + 阿里云 OSS）
│   ├── README.md                           # 章级导读：三案例、检查点协议、v=4 结构、实测输出
│   └── .gitignore                          # 排除 .artifacts/ 与 __pycache__/
├── 07多智能体协作与主管模式/
│   ├── supervisor-multi-domain-agent.py    # 主管模式：分类 → 分发 → 汇总
│   ├── finance-agent-with-tool-dispatch.py # 单 agent：意图识别 + 个税 / 投资工具调度
│   ├── ecommerce-multi-agent-collaboration.py   # 三 agent 串行协作：订单 → 产品 → 退款 → 合并
│   ├── tool-call-and-output-parsing.py     # 工具调用协议：BaseTool 契约 + JSON 输出解析
│   ├── README.md                           # 章级导读：四案例、八个教材坑的修法、实测输出
│   └── .gitignore                          # 排除 .artifacts/ 与 __pycache__/
├── 08界面部署与链路追踪/
│   ├── customer-support-bot.py             # 客服应用：意图路由 + Gradio 界面 + LangSmith 追踪
│   ├── langsmith-trace.png                 # 教材作者的 LangSmith 追踪截图（1920×1080）
│   ├── README.md                           # 章级导读：三种 CLI 形态、界面与追踪、与教材差异
│   └── .gitignore                          # 排除 .artifacts/ 与 __pycache__/
├── 09旅游规划智能体与长期记忆/
│   ├── llm.py                             # 模型接入：ChatOpenAI 网关 + 无 key 降级
│   ├── memory.py                          # 短期缓冲 + SQLite 长期偏好（落 .artifacts/）
│   ├── tools.py                           # 高德四工具 + 白名单调度协议（无 key 全走模拟）
│   ├── graph.py                           # 状态 + 三节点：分诊 → 工具 → 生成计划
│   ├── main.py                            # 入口：Gradio / --selftest / --mock 三种形态
│   ├── README.md                          # 章级导读：五模块、恢复码权限、教材差异、实测输出
│   └── .gitignore                         # 排除 .artifacts/、__pycache__/、.env、user_preferences.db
├── 10电商退款流程与人工审核/
│   ├── refund-agent.py                    # 退款智能体：规则解析 + 四档路由 + 只读工具复核 + 审核三态
│   ├── README.md                          # 章级导读：四档分支、10 条边界用例、与教材 11 条差异
│   └── .gitignore                         # 排除 .artifacts/、__pycache__/、.env
├── 11股票分析与趋势预测/
│   ├── stock-agent.py                     # 股票智能体：akshare 取数 → 指标 → 回归 → 报告 → 界面
│   ├── env-check.py                       # 环境自检：10 个依赖逐个报版本
│   ├── architecture.png                   # 教材作者的架构图（不是本章运行截图）
│   ├── screenshot.png                     # 教材作者的界面截图（不是本章运行截图）
│   ├── README.md                          # 章级导读：八节点、预测口径、6 条已知限制
│   └── .gitignore                         # 排除 .artifacts/、__pycache__/、*.py[cod]、.env
├── requirements.txt
├── .env.example
└── .gitignore
```

## 环境要求

- Python 3.10+（推荐 3.11 / 3.12）
- **01 / 02**：一个支持 OpenAI 兼容协议的模型服务（DeepSeek 官方、中转网关、本地 vLLM / Ollama 均可）
- **03**：
  - 大模型：任意 OpenAI 兼容网关（默认 `deepseek-v4.1-flash-1017`）
  - 向量模型：火山方舟 Ark 的豆包向量（默认 `doubao-embedding-text-240715`，未开通时会自动回退到可用的豆包向量模型）
  - 两者都通过 `.env` 配置；**没有 Key 也可以加 `--mock` 离线跑通整条流程**
- **04**：与 01 / 02 相同的大模型网关（`.env` 里的 `deepseek_API_KEY`）；多智能体脚本额外用到 `pandas` / `numpy` / `matplotlib`（均在 `requirements.txt` 中）。
  `linear-workflow.py`、`non-linear-workflow.py` 必须配置 Key 才能启动（会真实调用模型）；`multi-agent-data-analysis-workflow.py` 没有 Key 时会自动降级为离线模式，仍能生成默认目标 + 完整报告。
- **05**：模型统一走网关（`LLM_API_KEY`，未配置时回退 `deepseek_API_KEY`）；天气问答另需 `WEATHER_API_KEY`（OpenWeather），多工具协同需 `AMAP_API_KEY`（高德），NL2SQL 需本地 MySQL 的 `test_db.users` 表。`pymysql` 不在 `requirements.txt` 里，NL2SQL 要单独 `pip install pymysql`。
  三份脚本里天气问答已真跑；NL2SQL 用桩库验证、未接真实 MySQL；多工具协同仅静态校验。
- **06**：模型网关与 01 / 02 相同（`LLM_API_KEY` 优先、回退 `deepseek_API_KEY`），不需要额外依赖。`custom-checkpointer-local-oss.py --oss` 追加演示阿里云 OSS 时另需 `pip install oss2` 与 `OSS_ACCESS_KEY` / `OSS_SECRET_KEY` / `OSS_BUCKET` / `OSS_ENDPOINT` 四项配置——本机未装 `oss2`，**真实 OSS 上传未验证**。
- **07**：模型网关与 01 / 02 相同，无额外依赖，四个脚本都支持 `--mock` 离线；`tool-call-and-output-parsing.py` 用 pydantic v2 声明工具入参（随 `langchain-core` 安装）。
- **08**：模型网关与 01 / 02 相同。界面依赖 `gradio`（`requirements.txt` 声明 `gradio>=5.0,<6.0`，本机实测 **5.50.0**，界面已真启验证：`http://127.0.0.1:7860` 与 `--port 7861` 均返回 HTTP 200）；未装 gradio 时脚本仍会打印安装提示并以退出码 0 降级。LangSmith 追踪可选，配 `LANGSMITH_API_KEY` 才启用，没有就跳过并照常对话。
- **09**：模型网关与 01 / 02 相同；`AMAP_API_KEY`（高德 Web 服务）**可选**——没有时四个工具里三个直接返回模拟数据、不发 HTTP。SQLite 用标准库，无额外依赖。**真实高德接口未打通**：本机没有可用 key，只验证了「失败降级 + 无 key 短路」两条路径。
- **10**：模型网关与 01 / 02 相同，无额外依赖；四个脚本都支持 `--mock`，`--audit approve|reject|pending` 模拟人工审核三态。订单与仓储都是脚本内模拟数据。
- **11**：需要 `akshare` / `plotly` / `scikit-learn`（另用 `pandas` / `numpy`），本仓库 `.venv` 已装 **akshare 1.20.70 / plotly 7.2.0 / scikit-learn 1.9.1**；模型可选，只用于文字润色。**真实行情依赖网络**，非交易日 / 停牌可能返回空，此时用 `--mock` 走内置样本。

## 快速开始

```bash
git clone <this-repo>
cd <this-repo>

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt

# 复制环境变量模板，填入自己的密钥
copy .env.example .env        # Windows
cp .env.example .env          # macOS / Linux

python 01基础聊天机器人/basic-chatbot.py
python 02带记忆的机器人/Memory-Tool-Chatbots.py
```

两个脚本都进入命令行对话循环：`01` 输入 `quit` / `exit` / `q` 退出，`02` 输入 `exit` / `quit` / `退出` 退出。

### 03 RAG 检索

```bash
# 环境自检：解释器 / 依赖 / Key / 大模型 / 向量模型 / PDF / 索引
python 03RAG检索/RAG.py --doctor

# 首次运行：构建向量索引 + 跑内置测试案例（之后自动复用索引）
python 03RAG检索/RAG.py

# 直接提问（可传多个问题）
python 03RAG检索/RAG.py "这份文档主要讲了什么？"

# 换了 PDF / 换了向量模型后强制重建索引
python 03RAG检索/RAG.py --rebuild

# 离线模拟模式：不调用任何 API，用假模型 + 假向量演示整条 RAG 流程
python 03RAG检索/RAG.py --mock
```

03 章 `.env` 里至少要有这些配置（模板见 `.env.example`）：

```dotenv
# 大模型（OpenAI 兼容网关）
LLM_BASE_URL=https://tokenrhythm.studio/v1
LLM_MODEL=deepseek-v4.1-flash-1017
deepseek_API_KEY=你的大模型 Key

# 向量模型（火山方舟 Ark）
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
ARK_API_KEY=你的方舟 Key
EMBEDDING_MODEL=doubao-embedding-text-240715
EMBEDDING_FALLBACKS=doubao-embedding-large-text-250515,doubao-embedding-vision-251215
```

PDF 放在 `03RAG检索/test.pdf`（与 `RAG.py` 同级），换成自己的文档时覆盖同名文件后加 `--rebuild` 即可。

### 04 智能体工作流

```bash
# 线性工作流：文本清洗 → LLM 摘要 → 格式美化（1 次模型调用）
python 04智能体工作流/linear-workflow.py

# 条件路由 + 重试循环：内置 5 个客服用例，先分类再分流，校验不过会重试
python 04智能体工作流/non-linear-workflow.py

# 多智能体数据分析：一句需求 → 模拟数据 + PNG 图表 + 中文报告（未配 Key 自动离线）
python 04智能体工作流/multi-agent-data-analysis-workflow.py
```

> Windows 中文控制台建议先执行 `$env:PYTHONIOENCODING="utf-8"`，避免脚本里的 ✅ 📊 🚀 等 emoji 触发 `UnicodeEncodeError`。
> PNG 图表生成在**当前工作目录**（在项目根目录运行就落在根目录）；三份脚本都从根目录 `.env` 读取 `deepseek_API_KEY`。
> 每个节点的作用、三张图的走法、以及 `multi-agent-data-analysis-workflow.py` 相对原 `3.py` 的修复清单，见 [`04智能体工作流/智能体工作流代码详解.md`](04智能体工作流/智能体工作流代码详解.md)。

### 05 数据库与多工具协作

```bash
# 天气问答：解析城市 → 查 OpenWeather → 模型组织回复（需网关 key + WEATHER_API_KEY）
python 05数据库与多工具协作/weather_query_deepseek.py

# 多工具协同：正则解析 + 条件边 → 高德天气 / 新浪行情 / 计算器（需 AMAP_API_KEY）
python 05数据库与多工具协作/LangGraph_Multi-tool_Collaborative_AI_Assistant.py

# NL2SQL：模型出工具调用 → 查 users 表 → 转自然语言（需本地 MySQL test_db.users + pymysql）
python 05数据库与多工具协作/LangGraph_database_connection_and_operation.py
```

> 三份脚本都是交互式，输入 `exit` 退出；NL2SQL 启动时会先跑两条测试查询。
> 05 章对教材原版做过网关改造（`ChatQwen` / 双导入已移除、`print(api_key)` 已删、一处教材 bug 已修），逐条差异与行号锚点见 [`05数据库与多工具协作/README.md`](05数据库与多工具协作/README.md)。

### 06 状态持久化与断点续跑

```bash
# 客服状态机：意图识别 → 生成回答（--mock 离线：关键词规则 + 固定话术）
python 06状态持久化与断点续跑/customer-service-state-machine.py --mock

# 数据分析：默认走成功路径；--fail-once 让第一次必定抛异常，演示「失败 → 断点续跑」
python 06状态持久化与断点续跑/data-analysis-with-recovery.py --mock
python 06状态持久化与断点续跑/data-analysis-with-recovery.py --mock --fail-once

# 按概率模拟偶发故障（0~1，默认 0）
python 06状态持久化与断点续跑/data-analysis-with-recovery.py --mock --fail-rate 0.5

# 自定义检查点器：本地 JSON 文件；--oss 追加一遍阿里云 OSS（需 pip install oss2 + 四项 OSS_* 配置）
python 06状态持久化与断点续跑/custom-checkpointer-local-oss.py --mock
python 06状态持久化与断点续跑/custom-checkpointer-local-oss.py --mock --oss
```

> 三份脚本都支持 `--mock` 离线；去掉 `--mock` 走网关真模型，没有 Key 时会自动降级并打印中文提示。
> 运行产物统一落在章节目录的 `.artifacts/`（`analysis_checkpoints/` 与 `checkpoints/`），已被章级 `.gitignore` 排除。
> 检查点协议（`put` / `put_writes` / `get_tuple` / `list`、`v=4`、`metadata.step`）与逐条实测输出见 [`06状态持久化与断点续跑/README.md`](06状态持久化与断点续跑/README.md)。

### 07 多智能体协作与主管模式

```bash
# 主管模式：分类 → 分发 → 汇总（4 个用例，含「未知类型」边界）
python 07多智能体协作与主管模式/supervisor-multi-domain-agent.py

# 单 agent + 工具调度：个税计算 / 投资分析
python 07多智能体协作与主管模式/finance-agent-with-tool-dispatch.py

# 三 agent 串行协作：订单 → 产品 → 退款 → 主管合并
python 07多智能体协作与主管模式/ecommerce-multi-agent-collaboration.py

# 工具调用协议：模型输出 JSON → 查工具注册表 → BaseTool.invoke → 输出解析
python 07多智能体协作与主管模式/tool-call-and-output-parsing.py
```

> 四个脚本都支持 `--mock`（规则判意图 / 模板回复），没有 Key 时自动降级。
> 每条用例都会打印 `messages 条数`：等于节点数（3 / 1 / 4 / 3）才说明归约器没有被重复拼接。
> 四个案例的逐段解析与八个教材坑的修法见 [`07多智能体协作与主管模式/README.md`](07多智能体协作与主管模式/README.md)。

### 08 界面部署与链路追踪

```bash
# 默认：启动 Gradio 聊天界面，地址 http://127.0.0.1:7860（--port 换端口）
python 08界面部署与链路追踪/customer-support-bot.py

# 无界面自测：跑 5 条用例（faq / technical / complaint / other / 转人工），打印「意图 → 回复首行」
python 08界面部署与链路追踪/customer-support-bot.py --selftest

# 全离线自测：规则判意图 + 模板回复，不需要 Key、不需要界面依赖（验收 / CI 用这条）
python 08界面部署与链路追踪/customer-support-bot.py --mock --selftest
```

> **界面已实测可启动**：本仓库 `.venv` 装的是 `gradio 5.50.0`，默认启 `http://127.0.0.1:7860` 与 `--port 7861` 均返回 HTTP 200（`--selftest` 无界面路径不受影响）。未装 gradio 的环境仍会优雅降级：打印 `pip install "gradio>=5.0,<6.0"` 提示与 `--selftest` 替代路径，**退出码 0**（降级分支用 import 拦截复现验证过）。
> LangSmith 追踪是可选的：配 `LANGSMITH_API_KEY` 才启用，没有就打印「本次不启用」并照常对话；追踪截图是教材作者在 LangSmith 网站上的页面（`08界面部署与链路追踪/langsmith-trace.png`），不是本机运行截图。
> 三种 CLI 形态与逐条实测见 [`08界面部署与链路追踪/README.md`](08界面部署与链路追踪/README.md)。

### 09 旅游规划智能体与长期记忆

```bash
# 默认：启动 Gradio 界面（127.0.0.1:7860，--port 换端口）
python 09旅游规划智能体与长期记忆/main.py

# 无界面自测：3 条用例，打印「城市 | 日期区间（天数）→ 工具调用 → 计划首行」
python 09旅游规划智能体与长期记忆/main.py --selftest

# 全离线：规则 + 模拟数据 + 本地模板，不构造 ChatOpenAI
python 09旅游规划智能体与长期记忆/main.py --mock --selftest
```

> 高德 key（`AMAP_API_KEY`）可选：**没有时四个工具里三个直接返回模拟数据**、不发 HTTP；本机没有可用 key，真实高德接口未打通（失败降级与无 key 短路两条路径已实测）。
> 偏好库落在章内 `.artifacts/user_preferences.db`；恢复码是 32 位十六进制，**持码者可读取或清除该偏好**，它不是密码。
> 五个模块的分工、恢复码权限边界与实测输出见 [`09旅游规划智能体与长期记忆/README.md`](09旅游规划智能体与长期记忆/README.md)。

### 10 电商退款流程与人工审核

```bash
# 默认：启动 Gradio 界面（127.0.0.1:7860）
python 10电商退款流程与人工审核/refund-agent.py

# 无界面自测：三条用例（自动通过 / 人工审核 / 拒绝）
python 10电商退款流程与人工审核/refund-agent.py --selftest

# 全离线 + 指定审核结论（approve / reject / pending）
python 10电商退款流程与人工审核/refund-agent.py --mock --selftest
python 10电商退款流程与人工审核/refund-agent.py --mock --selftest --audit pending
```

> 订单与仓储都是脚本内模拟数据；`--audit` 只是**参数模拟**审核结论，不是工单系统；`notify_user` 只置一个布尔值，不发短信邮件。
> **模型只补「理由原文」，不参与路由**——四档分支全部由本地规则判定，这是刻意的安全取舍。
> 四档分支与 10 条边界用例（499.99 / 500 / 超实付 / 三位小数 / 一单多号等）见 [`10电商退款流程与人工审核/README.md`](10电商退款流程与人工审核/README.md)。

### 11 股票分析与趋势预测

```bash
# 默认：启动 Gradio 界面（127.0.0.1:7860，内嵌 plotly K 线）
python 11股票分析与趋势预测/stock-agent.py

# 无界面自测：用 akshare 真实行情跑整条链路
python 11股票分析与趋势预测/stock-agent.py --selftest

# 全离线：内置 30 行样本，不调 akshare、不调模型（输出可逐字复现）
python 11股票分析与趋势预测/stock-agent.py --mock --selftest

# 环境自检：10 个依赖逐个报版本
python 11股票分析与趋势预测/env-check.py
```

> **真实行情依赖网络**：akshare 取的是东财接口，非交易日 / 停牌可能返回空；换日期后 MA / RSI / 置信度都会变，**只有 `--mock` 那组数字稳定**。网络不可用时脚本会报中文错误，请改用 `--mock`。
> **预测是教学演示**：一元线性回归（收盘价 vs 交易日序号），样本 25–250 行、外推 3 个交易日、置信度 = R² × 样本充分度，**不是投资建议**。
> 两张 PNG（`architecture.png` / `screenshot.png`）是**教材原作者素材，不是本章运行截图**；八节点链路与预测口径见 [`11股票分析与趋势预测/README.md`](11股票分析与趋势预测/README.md)。

## 各脚本的差别

- **01 基础聊天机器人**：`START → chatbot → END` 的单向图，每次问答都是独立的，不记历史、不能调工具。
- **02 带记忆的机器人**：`chat ⇄ tools` 的循环图，`tools_condition` 决定要不要调工具，`MemorySaver` 按 `thread_id` 保存历史，所以它能记住你上一轮说的名字，也能查当前时间。
- **03 RAG 检索**：`judge_retrieve →（条件边）retrieve / generate_answer → END` 的状态图。先让大模型判断问题是否需要查私有文档：需要就检索 PDF 文本块、把上下文交给大模型回答，不需要就直接用通用知识回答；带索引缓存、环境自检、失败重试和离线模拟。

### 04 智能体工作流的三个脚本

- **`linear-workflow.py`（线性）**：`process_doc → generate_summary → format_summary → END`，节点间只有固定边，是最小可运行的线性流水线，适合「输入 → 多步顺序加工 → 输出」。
- **`non-linear-workflow.py`（条件路由 + 循环）**：`classify_query` 后按意图走 `handle_order` / `handle_product` / `handle_complaint_record → handle_complaint_forward`，统一汇合到 `validate_response`，再按 `is_complete` 决定结束或回到原处理节点重试；用重试上限、投诉直通、异常放行三重保险避免死循环。
- **`multi-agent-data-analysis-workflow.py`（多智能体）**：`demand_parser → data_collector → data_analyst → report_generator → END`，四个「智能体」各司其职：解析需求、造数画图、按类型统计、拼六段式中文报告，节点之间只靠共享 `AnalysisState` 通信。

更详细的内容：

- 02 章的图结构、逐行代码解析与完整对话案例见 [`02带记忆的机器人/README.md`](02带记忆的机器人/README.md)
- 03 章的代码结构与设计决策见 [`03RAG检索/RAG.py代码详解.md`](03RAG检索/RAG.py代码详解.md)
- 03 章的运行流程图见 [`03RAG检索/rag_graph.png`](03RAG检索/rag_graph.png)
- 03 章的依赖 / `.env` / 模型回退说明见 [`03RAG检索/环境修复说明.md`](03RAG检索/环境修复说明.md)
- 04 章三份脚本的图结构、逐段解析、修复清单与实测输出见 [`04智能体工作流/智能体工作流代码详解.md`](04智能体工作流/智能体工作流代码详解.md)
- 05 章三个脚本的四张流程图、行号锚点与教材改造白名单见 [`05数据库与多工具协作/README.md`](05数据库与多工具协作/README.md)
- 06 章三个案例的逐段解析、检查点落盘结构（`v=4` / `metadata.step` / `parent_config`）与断点续跑实测见 [`06状态持久化与断点续跑/README.md`](06状态持久化与断点续跑/README.md)
- 07 章主管模式与四个案例的精讲、八个教材坑的逐条修法见 [`07多智能体协作与主管模式/README.md`](07多智能体协作与主管模式/README.md)
- 08 章三种 CLI 形态、Gradio 界面与 LangSmith 追踪的实现说明见 [`08界面部署与链路追踪/README.md`](08界面部署与链路追踪/README.md)
- 09 章五模块拆分、SQLite 长期偏好、恢复码权限与高德降级见 [`09旅游规划智能体与长期记忆/README.md`](09旅游规划智能体与长期记忆/README.md)
- 10 章规则路由、四档分支、10 条边界用例与「模型不参与决策」的取舍见 [`10电商退款流程与人工审核/README.md`](10电商退款流程与人工审核/README.md)
- 11 章八节点链路、MA/RSI 口径、一元线性回归与已知限制见 [`11股票分析与趋势预测/README.md`](11股票分析与趋势预测/README.md)

## ⚠️ 关于密钥安全

- 仓库中**不包含**任何真实密钥，所有密钥通过 `.env` 注入，`.env` 已被 `.gitignore` 排除。
- 03 章额外做了两层保护：`03RAG检索/.gitignore` 排除 `.env`、`faiss_rag_index*/`（自动生成的向量索引）和 `__pycache__/`；文档里的 Key 只保留脱敏后的片段（如 `sk_tr_****`）。
- 提交前请用 `git status` / `git add -n .` 确认待提交内容里没有 `.env` 或任何 `sk-` 开头的字符串；也可以扫一遍暂存内容：

  ```bash
  git diff --cached | grep -nE 'sk-[A-Za-z0-9_-]{16,}|ark-[a-f0-9]{8}-|tvly-|lsv2_|gho_'
  ```

- 如果曾把含密钥的 `.env` 提交过，请立即到服务商后台**吊销并轮换**密钥——从 Git 历史里删掉文件并不能阻止已泄露的密钥被使用。
