"""
supervisor-multi-domain-agent.py — 多领域智能体主管：分类 → 分发 → 汇总（第 07 章 · 案例一）

改造自 LangGraph-Dev-AI-Agent-Code/第8章/Multi-domain_intelligent_agent_supervisor.py。

图结构（主管三步串行）：
    START → classifier → dispatcher → summarizer → END

这是「主管模式（Supervisor）」的最小骨架：
    classifier  主管判断用户问题属于 finance / tech / health / unknown
    dispatcher  把问题交给对应的专业智能体
    summarizer  把专业智能体的答复整理成面向用户的最终回复

本章重点不在某个节点多聪明，而在于「一个主管 + 多个专职成员」的分工边界：
主管只做分诊和汇总，专业判断交给对应 agent，未知类型必须走兜底而不是硬猜。

运行：
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\supervisor-multi-domain-agent.py"
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\supervisor-multi-domain-agent.py" --mock

环境变量（项目根目录 .env；load_dotenv 会从脚本目录向上查找）：
    LLM_API_KEY 或 deepseek_API_KEY   大模型密钥（任一即可，前者优先）
    LLM_BASE_URL                      OpenAI 兼容地址，默认 https://tokenrhythm.studio/v1
    LLM_MODEL                         模型名，默认 deepseek-v4.1-flash-1017
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock
import os  # 读取环境变量
import sys  # 退出码
from typing import Annotated, Literal, NotRequired, TypedDict  # 状态字段类型

import operator  # 给 messages 通道做 add 归约，把每次新增的消息追加进列表
from dotenv import load_dotenv  # 加载 .env
from langchain_core.messages import AIMessage, BaseMessage  # 消息类型
from langchain_core.prompts import ChatPromptTemplate  # 主管用的两条提示词模板
from langchain_openai import ChatOpenAI  # OpenAI 兼容客户端
from langgraph.graph import END, StateGraph  # 状态图构建器 + 终止常量

# ============================================================
# 2. 环境变量与默认配置
# ============================================================
load_dotenv()  # 从脚本目录向上找仓库根 .env

DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"  # 团队统一网关
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"  # 团队统一模型名

MOCK_MODE = False  # 是否离线；main() 里根据参数和密钥情况设置
_LLM = None  # 惰性单例：第一次真正要调模型时才创建


def resolve_llm_settings() -> dict:
    """按约定优先级解析大模型配置：LLM_API_KEY > deepseek_API_KEY。"""
    return {
        "api_key": os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY"),  # 可能为 None
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),  # 没配就用默认网关
        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),  # 没配就用默认模型名
    }


def get_llm() -> ChatOpenAI:
    """惰性创建并复用 ChatOpenAI 实例，避免每个节点都新建客户端。"""
    global _LLM  # 单例存在模块变量里
    if _LLM is None:  # 第一次调用才创建
        settings = resolve_llm_settings()
        _LLM = ChatOpenAI(
            model=settings["model"],  # 模型名
            api_key=settings["api_key"],  # 密钥（绝不硬编码）
            base_url=settings["base_url"],  # OpenAI 兼容地址
            temperature=0.2,  # 分诊要稳，汇总可以稍微自然一点
        )
    return _LLM


# ============================================================
# 3. 状态结构
# ============================================================
# 只有 messages 和 user_query 是调用方必须提供的；
# 其余字段由节点逐步写入，用 NotRequired 声明「可以没有」，不在 TypedDict 里写默认值。
class SupervisorState(TypedDict):
    messages: Annotated[list[BaseMessage], operator.add]  # 对话轨迹：节点只返回新增消息
    user_query: str  # 输入：用户原始问题
    task_type: NotRequired[Literal["finance", "tech", "health", "unknown"]]  # 主管分诊结果
    agent_response: NotRequired[str]  # 专业智能体的答复
    final_response: NotRequired[str]  # 主管汇总后的最终回复


# ============================================================
# 4. 专业智能体（各自只负责一个领域）
# ============================================================
class SpecialistAgent:
    """专业智能体基类：有模型时按角色回答，离线时用固定话术兜底。"""

    def __init__(self, domain: str, role_prompt: str, fallback: str):
        self.domain = domain  # 领域名，仅用于展示
        self.role_prompt = role_prompt  # 在线模式下的角色设定
        self.fallback = fallback  # 离线模式的固定建议

    def handle(self, query: str) -> str:
        """处理一个用户问题：在线走网关，离线走模板。"""
        if MOCK_MODE:  # 离线：不构造模型，直接返回本领域的示例建议
            return self.fallback.format(query=query)
        prompt = (  # 纯字符串拼提示词，避免模板里出现花括号转义问题
            f"{self.role_prompt}\n"
            f"用户问题：{query}\n"
            "请用中文给出专业、具体、可执行的建议，控制在 120 字以内。"
        )
        message = get_llm().invoke(prompt)  # 一次同步调用
        content = message.content  # AIMessage.content 通常是 str
        return content.strip() if isinstance(content, str) else str(content)


# 三个专职智能体：角色边界写清楚，主管只负责分诊和汇总
FINANCE_AGENT = SpecialistAgent(
    "finance",
    "你是一名严谨的个人财务顾问，擅长收入规划、税务与投资风险匹配。",
    "财务分析结果：{query} - 建议咨询专业财务顾问，合理规划收支",
)
TECH_AGENT = SpecialistAgent(
    "tech",
    "你是一名资深软件工程师，擅长性能优化、架构选型与工程稳定性。",
    "技术分析结果：{query} - 建议使用最新技术栈，确保系统稳定性和安全性",
)
HEALTH_AGENT = SpecialistAgent(
    "health",
    "你是一名健康管理师，擅长作息、饮食与运动方面的日常建议。",
    "健康分析结果：{query} - 建议保持规律作息，均衡饮食，适度运动",
)

# 任务类型 → 智能体实例；unknown 故意不注册，走分发节点的兜底分支
AGENTS = {
    "finance": FINANCE_AGENT,
    "tech": TECH_AGENT,
    "health": HEALTH_AGENT,
}


# ============================================================
# 5. 主管：分诊、分发、汇总
# ============================================================
# 分诊提示词：要求模型只输出一个英文类别；即使不听话，下面还会做归一化
CLASSIFY_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", "你是智能体主管，需要根据用户查询判断任务类型。任务类型只能是：finance（财务）、tech（技术）、health（健康）、unknown（未知）。只返回任务类型名称，不要返回其他内容。"),
        ("user", "{query}"),
    ]
)

# 汇总提示词：把专业答复整理成面向用户的最终回复
SUMMARY_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", "你是智能体主管，需要将专业智能体的回复整理成友好、简洁的最终回复。"),
        ("user", "用户问题：{query}\n智能体回复：{agent_response}"),
    ]
)

# 离线分诊用的关键词表：顺序从具体到宽泛，避免「投资健康」这类问题被抢走
MOCK_KEYWORDS = {
    "finance": ("投资", "年终奖", "理财", "基金", "股票", "财务", "收益", "税务"),
    "tech": ("python", "代码", "性能", "系统", "技术", "开发", "架构", "程序"),
    "health": ("健康", "熬夜", "饮食", "运动", "睡眠", "身体", "作息"),
}


def classify_by_rules(query: str) -> str:
    """离线分诊：按关键词命中情况返回类别，都没命中就是 unknown。"""
    text = query.lower()  # 英文关键词不区分大小写
    for task_type, keywords in MOCK_KEYWORDS.items():  # 按定义顺序匹配
        if any(keyword in text for keyword in keywords):
            return task_type
    return "unknown"  # 兜底类别，绝不硬猜


def classify_task(query: str) -> str:
    """主管第一步：判断任务类型。模型输出可能是脏的，必须归一化到白名单。"""
    if MOCK_MODE:  # 离线：关键词规则
        return classify_by_rules(query)
    chain = CLASSIFY_PROMPT | get_llm()  # 模板 → 模型
    raw = chain.invoke({"query": query}).content  # 取 AIMessage 的文本
    text = (raw if isinstance(raw, str) else str(raw)).strip().lower()  # 统一成小写字符串
    for task_type in AGENTS:  # 只用子串判断，容忍「任务类型：finance」这类多余文字
        if task_type in text:
            return task_type
    for chinese_name, task_type in (  # 模型偶尔直接回中文类别，再兜一层
        ("财务", "finance"),
        ("技术", "tech"),
        ("健康", "health"),
    ):
        if chinese_name in text:
            return task_type
    return "unknown"  # 认不出来就交给兜底分支，不猜


def summarize_result(query: str, agent_response: str) -> str:
    """主管第三步：把专业答复整理成最终回复。"""
    if MOCK_MODE:  # 离线：模板拼接，保证输出可复现
        return f"已为你整理好建议：{agent_response}"
    chain = SUMMARY_PROMPT | get_llm()  # 模板 → 模型
    content = chain.invoke({"query": query, "agent_response": agent_response}).content
    return content.strip() if isinstance(content, str) else str(content)


# ============================================================
# 6. 图节点（每个节点只返回「新增」的消息，不拼旧消息）
# ============================================================
def task_classifier_node(state: SupervisorState) -> dict:
    """节点 1：分诊，把问题归类到四个类别之一。"""
    task_type = classify_task(state["user_query"])  # 主管判断任务类型
    return {
        "task_type": task_type,  # 写回分诊结果
        "messages": [AIMessage(content=f"任务分类结果：{task_type}")],  # 只追加这一条
    }


def task_dispatcher_node(state: SupervisorState) -> dict:
    """节点 2：分发，把问题交给对应专业智能体；unknown 直接兜底。"""
    task_type = state["task_type"]  # 上一步的分诊结果
    if task_type == "unknown":  # 未知类型不发散，明确告知用户
        agent_response = "无法识别的任务类型，请提供更具体的问题"
    else:
        agent_response = AGENTS[task_type].handle(state["user_query"])  # 交给专职智能体
    return {
        "agent_response": agent_response,  # 写回专业答复
        "messages": [AIMessage(content=f"智能体回复：{agent_response}")],  # 只追加这一条
    }


def result_summarizer_node(state: SupervisorState) -> dict:
    """节点 3：汇总，把专业答复整理成最终回复。"""
    final_response = summarize_result(state["user_query"], state["agent_response"])
    return {
        "final_response": final_response,  # 写回最终回复
        "messages": [AIMessage(content=f"最终回复：{final_response}")],  # 只追加这一条
    }


# ============================================================
# 7. 构建主管工作流
# ============================================================
def build_supervisor_graph():
    """分类 → 分发 → 汇总，三步固定串行。"""
    graph_builder = StateGraph(SupervisorState)  # 绑定状态
    graph_builder.add_node("classifier", task_classifier_node)  # 节点 1：分诊
    graph_builder.add_node("dispatcher", task_dispatcher_node)  # 节点 2：分发
    graph_builder.add_node("summarizer", result_summarizer_node)  # 节点 3：汇总
    graph_builder.set_entry_point("classifier")  # 入口
    graph_builder.add_edge("classifier", "dispatcher")  # 固定边
    graph_builder.add_edge("dispatcher", "summarizer")  # 固定边
    graph_builder.add_edge("summarizer", END)  # 结束
    return graph_builder.compile()  # 编译并返回


# ============================================================
# 8. 测试用例
# ============================================================
# 教材三个用例 + 一个未知类型的边界用例
TEST_QUERIES = [
    ("测试1：财务问题", "我该如何规划我的年终奖投资？"),
    ("测试2：技术问题", "Python项目如何进行性能优化？"),
    ("测试3：健康问题", "长期熬夜对身体有什么危害？"),
    ("测试4：边界-未知类型", "今天有什么好看的电影推荐吗？"),
]


def run_tests() -> int:
    """依次跑所有用例，打印分诊结果、最终回复和消息条数。"""
    graph = build_supervisor_graph()  # 编译一次，复用
    for label, query in TEST_QUERIES:  # 逐个用例
        print(f"\n=== {label} ===")
        result = graph.invoke({"user_query": query, "messages": []})  # 每次都是全新状态
        print(f"用户问题：{query}")
        print(f"任务类型：{result['task_type']}")
        print(f"最终回复：{result['final_response']}")
        # 三个节点各追加 1 条消息，所以这里应恒为 3；如果变多，说明归约器被重复拼接了
        print(f"messages 条数：{len(result['messages'])}（三个节点应各 1 条）")
    return 0


# ============================================================
# 9. 入口
# ============================================================
def main() -> int:
    global MOCK_MODE  # 节点函数读取这个开关
    parser = argparse.ArgumentParser(description="LangGraph 多领域智能体主管（第 07 章案例一）")
    parser.add_argument("--mock", action="store_true", help="离线模式：规则分诊 + 固定话术，不调用大模型")
    args = parser.parse_args()

    settings = resolve_llm_settings()  # 读 .env
    MOCK_MODE = args.mock  # 用户显式要求离线
    if not MOCK_MODE and not settings["api_key"]:  # 没密钥就自动降级，绝不崩在启动阶段
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        print("    在项目根目录 .env 里配置密钥后即可调用真实模型。")
        MOCK_MODE = True

    mode_text = "离线 mock（规则分诊 + 固定话术）" if MOCK_MODE else f"在线大模型 {settings['model']}"
    print("=" * 60)
    print(f"多领域智能体主管｜模式：{mode_text}")
    print("=" * 60)
    return run_tests()  # 跑全部用例


if __name__ == "__main__":
    sys.exit(main())  # 返回退出码
