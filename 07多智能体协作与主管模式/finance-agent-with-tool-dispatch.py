"""
finance-agent-with-tool-dispatch.py — 专职财务 Agent：意图识别 + 工具调度（第 07 章 · 案例二）

改造自 LangGraph-Dev-AI-Agent-Code/第8章/Financial_analysis_Agent_node.py。

图结构（单节点最小 agent）：
    START → finance_agent → END

这个案例想讲的是「一个 agent 怎么把自然语言变成工具调用」：
    1. 先判断用户意图：算个税（tax_calculation）还是做投资分析（investment_analysis）
    2. 再从原句里抽出工具需要的参数（收入金额、投资金额、风险等级）
    3. 最后调用本地纯函数工具，把结构化结果转成中文回答

工具本身不调用模型（calculate_tax / analyze_investment），模型只负责「理解意图」；
这样工具永远是确定性的、可测试的，换模型不影响算出来的数字。

运行：
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\finance-agent-with-tool-dispatch.py"
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\finance-agent-with-tool-dispatch.py" --mock

环境变量（项目根目录 .env）：
    LLM_API_KEY 或 deepseek_API_KEY、LLM_BASE_URL、LLM_MODEL
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock
import os  # 环境变量
import re  # 从自然语言里抽数字
import sys  # 退出码
from typing import Annotated, NotRequired, TypedDict  # 状态字段类型

import operator  # messages 通道的 add 归约
from dotenv import load_dotenv  # 加载 .env
from langchain_core.messages import AIMessage, BaseMessage  # 消息类型
from langchain_openai import ChatOpenAI  # OpenAI 兼容客户端
from langgraph.graph import END, StateGraph  # 状态图构建器 + 终止常量

# ============================================================
# 2. 环境变量与惰性模型
# ============================================================
load_dotenv()  # 从脚本目录向上找仓库根 .env

DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"  # 团队网关
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"  # 团队模型名

MOCK_MODE = False  # 离线开关，main() 里设置
_LLM = None  # 惰性单例：避免每次调度都新建客户端（教材每条路径都 new 一个 Tongyi）


def resolve_llm_settings() -> dict:
    """LLM_API_KEY 优先，回退 deepseek_API_KEY。"""
    return {
        "api_key": os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY"),
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),
        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),
    }


def get_llm() -> ChatOpenAI:
    """第一次真正需要理解意图时才创建模型客户端，之后复用。"""
    global _LLM
    if _LLM is None:
        settings = resolve_llm_settings()
        _LLM = ChatOpenAI(
            model=settings["model"],
            api_key=settings["api_key"],
            base_url=settings["base_url"],
            temperature=0.1,  # 只做意图判断，温度压到最低
        )
    return _LLM


# ============================================================
# 3. 本地工具（纯函数，不依赖模型）
# ============================================================
def calculate_tax(income: float) -> str:
    """简化版个税计算：按三档累进税率演示，不是真实税法口径。"""
    if income <= 5000:  # 起征点以内
        tax = 0.0
    elif income <= 8000:  # 第一档 3%
        tax = (income - 5000) * 0.03
    elif income <= 17000:  # 第二档：3000 * 3% + 超出 8000 的部分 * 10%
        tax = 3000 * 0.03 + (income - 8000) * 0.1
    else:  # 第三档：前两档封顶 + 超出 17000 的部分 * 20%
        tax = 3000 * 0.03 + 9000 * 0.1 + (income - 17000) * 0.2
    return f"收入{income:.0f}元，应缴个税{tax:.2f}元，税后收入{income - tax:.2f}元"


def analyze_investment(amount: float, risk: str) -> str:
    """按风险等级给一档示例配置建议。"""
    risk_map = {
        "低风险": "建议配置货币基金、国债，年化收益约2-3%",
        "中风险": "建议配置指数基金、债券基金，年化收益约5-8%",
        "高风险": "建议配置股票、股票基金，年化收益约8-15%（波动较大）",
    }
    return f"投资金额{amount:.0f}元，{risk_map.get(risk, '风险等级无效')}"


# ============================================================
# 4. 参数抽取（从自然语言里拿工具入参）
# ============================================================
def extract_amount(text: str) -> float:
    """抽出第一个金额，支持千分位和「万」单位；抽不到返回 0.0。"""
    match = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(万)?", text)  # 数字 + 可选的「万」
    if not match:
        return 0.0
    amount = float(match.group(1).replace(",", ""))  # 去掉千分位逗号
    if match.group(2):  # 带「万」就乘 10000
        amount *= 10000
    return amount


def extract_risk(text: str) -> str:
    """抽出风险等级；没有就返回空串。"""
    for level in ("低风险", "中风险", "高风险"):
        if level in text:
            return level
    return ""


# ============================================================
# 5. 意图识别 + 工具调度
# ============================================================
# 意图提示词：只允许三个值，方便后面做白名单归一化
INTENT_PROMPT_TEMPLATE = """请判断用户输入的需求类型，只能返回以下选项之一：
tax_calculation（个税计算）
investment_analysis（投资分析）
unknown（未知）

用户输入：{user_input}
需求类型："""

# 离线意图关键词：投资类词优先判断，避免「投资收入」被判成个税
MOCK_INTENT_KEYWORDS = {
    "investment_analysis": ("投资", "理财", "基金", "股票", "风险", "收益"),
    "tax_calculation": ("个税", "所得税", "税", "工资", "月薪", "收入"),
}


def classify_intent_by_rules(text: str) -> str:
    """离线意图识别：先看投资关键词，再看个税关键词，都没有就是 unknown。"""
    for intent, keywords in MOCK_INTENT_KEYWORDS.items():  # 顺序即优先级
        if any(keyword in text for keyword in keywords):
            return intent
    return "unknown"


def classify_intent(text: str) -> str:
    """在线意图识别：调一次模型，再把输出归一化到三个白名单值。"""
    if MOCK_MODE:  # 离线：规则
        return classify_intent_by_rules(text)
    prompt = INTENT_PROMPT_TEMPLATE.format(user_input=text)  # 纯字符串拼提示词
    message = get_llm().invoke(prompt)  # 一次同步调用
    raw = message.content.strip().lower() if isinstance(message.content, str) else ""
    if "tax_calculation" in raw:  # 容忍模型多说几句
        return "tax_calculation"
    if "investment_analysis" in raw:
        return "investment_analysis"
    return "unknown"  # 认不出来不硬猜


def dispatch_tool(user_input: str) -> tuple[str, str]:
    """agent 的核心：先识别意图，再抽参数、调对应工具，返回 (意图, 回答)。"""
    intent = classify_intent(user_input)  # 第一步：意图识别

    if intent == "tax_calculation":  # 第二步之一：个税计算
        income = extract_amount(user_input)  # 抽收入
        if income <= 0:
            return intent, "未识别到收入金额，请提供具体的数字金额"
        return intent, calculate_tax(income)

    if intent == "investment_analysis":  # 第二步之二：投资分析
        amount = extract_amount(user_input)  # 抽金额
        risk = extract_risk(user_input)  # 抽风险等级
        if amount <= 0 or not risk:
            return intent, "未识别到投资金额或风险等级，请补充相关信息"
        return intent, analyze_investment(amount, risk)

    # 第三步：未知意图，明确引导用户
    return intent, "无法识别你的需求，请说明是要计算个税还是分析投资建议"


# ============================================================
# 6. 状态与节点
# ============================================================
class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], operator.add]  # 节点只追加新消息
    input_text: str  # 输入：用户自然语言
    intent: NotRequired[str]  # 意图识别结果（供展示/排错）
    final_answer: NotRequired[str]  # 工具执行后的回答


def finance_agent_node(state: AgentState) -> dict:
    """唯一的节点：识别意图 → 调工具 → 写回结果。"""
    intent, result = dispatch_tool(state["input_text"])  # 调度
    return {
        "intent": intent,  # 写回意图，便于观察决策过程
        "final_answer": result,  # 写回最终回答
        "messages": [AIMessage(content=result)],  # 只追加这一条，不拼旧 messages
    }


# ============================================================
# 7. 构建极简图
# ============================================================
def build_agent_graph():
    """单节点图：入口即 finance_agent，跑完直接 END。"""
    graph_builder = StateGraph(AgentState)
    graph_builder.add_node("finance_agent", finance_agent_node)
    graph_builder.set_entry_point("finance_agent")  # 入口
    graph_builder.add_edge("finance_agent", END)  # 结束
    return graph_builder.compile()


# ============================================================
# 8. 测试用例
# ============================================================
# 教材两个用例 + 一个未知意图边界
TEST_INPUTS = [
    ("测试1：计算个税", "我的月收入是20000元，请问要交多少个人所得税？"),
    ("测试2：投资分析", "我有10万元想投资，风险承受能力是中风险，有什么建议？"),
    ("测试3：边界-未知意图", "今天上海天气怎么样？"),
]


def run_tests() -> int:
    """逐个用例跑图，打印识别到的意图、最终回答和消息条数。"""
    graph = build_agent_graph()
    for label, text in TEST_INPUTS:
        print(f"\n=== {label} ===")
        result = graph.invoke({"input_text": text, "messages": []})
        print(f"用户输入：{text}")
        print(f"识别意图：{result['intent']}")
        print(f"最终回答：{result['final_answer']}")
        # 单节点只追加 1 条消息；若出现 2 条说明又把旧 messages 拼回去了
        print(f"messages 条数：{len(result['messages'])}（单节点应为 1 条）")
    return 0


# ============================================================
# 9. 入口
# ============================================================
def main() -> int:
    global MOCK_MODE
    parser = argparse.ArgumentParser(description="LangGraph 财务 Agent 工具调度（第 07 章案例二）")
    parser.add_argument("--mock", action="store_true", help="离线模式：关键词识别意图，不调用大模型")
    args = parser.parse_args()

    settings = resolve_llm_settings()
    MOCK_MODE = args.mock
    if not MOCK_MODE and not settings["api_key"]:  # 无密钥自动降级
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        print("    在项目根目录 .env 里配置密钥后即可调用真实模型。")
        MOCK_MODE = True

    mode_text = "离线 mock（关键词意图识别）" if MOCK_MODE else f"在线大模型 {settings['model']}"
    print("=" * 60)
    print(f"财务 Agent 工具调度｜模式：{mode_text}")
    print("=" * 60)
    return run_tests()


if __name__ == "__main__":
    sys.exit(main())
