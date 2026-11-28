"""
ecommerce-multi-agent-collaboration.py — 电商客服多智能体串行协作（第 07 章 · 案例三）

改造自 LangGraph-Dev-AI-Agent-Code/第8章/Multi-agent_collaboration_in_e-commerce_customer_service.py。

图结构（三个 agent 串行 + 主管合并）：
    START → order_agent → product_agent → refund_agent → merge_results → END

为什么是串行而不是并行？因为后一个 agent 依赖前一个的结果：
    退款怎么处理，取决于订单状态（已发货要退货后退款，待发货可直接退款）；
    产品信息则用来在回复里补充型号/质保，让用户不用再问一轮。

三个 agent 都是无状态的纯函数：输入用户问题（或上一环的订单数据），输出结构化结果；
只有最后的主管合并会用模型把三份结果写成一段自然语言。这样每个 agent 都能单独测。

运行：
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\ecommerce-multi-agent-collaboration.py"
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\ecommerce-multi-agent-collaboration.py" --mock

环境变量（项目根目录 .env）：
    LLM_API_KEY 或 deepseek_API_KEY、LLM_BASE_URL、LLM_MODEL
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock
import os  # 环境变量
import re  # 从问题里抽 6 位订单号
import sys  # 退出码
from typing import Annotated, NotRequired, TypedDict  # 状态字段类型

import operator  # messages / collaboration_results 的 add 归约
from dotenv import load_dotenv  # 加载 .env
from langchain_core.messages import AIMessage, BaseMessage  # 消息类型
from langchain_openai import ChatOpenAI  # OpenAI 兼容客户端
from langgraph.graph import END, START, StateGraph  # 状态图构建器 + 起止常量

# ============================================================
# 2. 环境变量与惰性模型
# ============================================================
load_dotenv()

DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"

MOCK_MODE = False  # 离线开关
_LLM = None  # 惰性单例，只有合并结果需要模型


def resolve_llm_settings() -> dict:
    """LLM_API_KEY 优先，回退 deepseek_API_KEY。"""
    return {
        "api_key": os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY"),
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),
        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),
    }


def get_llm() -> ChatOpenAI:
    """第一次合并时才创建客户端，之后复用。"""
    global _LLM
    if _LLM is None:
        settings = resolve_llm_settings()
        _LLM = ChatOpenAI(
            model=settings["model"],
            api_key=settings["api_key"],
            base_url=settings["base_url"],
            temperature=0.3,  # 合并回复需要一点自然语气
        )
    return _LLM


# ============================================================
# 3. 模拟数据库（真实项目换成 DAO / 远程接口）
# ============================================================
MOCK_ORDERS = {
    "123456": {"order_id": "123456", "status": "已发货", "product": "智能手机", "price": 2999},
    "789012": {"order_id": "789012", "status": "待发货", "product": "平板电脑", "price": 1999},
}

MOCK_PRODUCTS = {
    "智能手机": {"型号": "X100", "质保": "1年", "售后": "全国联保"},
    "平板电脑": {"型号": "Pad Pro", "质保": "2年", "售后": "官方门店保修"},
}


# ============================================================
# 4. 三个无状态 agent（纯函数，可单独测试）
# ============================================================
def query_order(query: str) -> dict:
    """订单 agent：从问题里抽 6 位订单号，查订单信息。"""
    order_ids = re.findall(r"\d{6}", query)  # 匹配任意位置的 6 位连续数字
    if not order_ids:  # 没给订单号
        return {"error": "未找到订单号"}
    return MOCK_ORDERS.get(order_ids[0], {"error": "订单不存在"})


def query_product(query: str) -> dict:
    """产品 agent：识别问题里提到的产品名，返回型号/质保/售后。"""
    product_name = next((name for name in MOCK_PRODUCTS if name in query), None)
    if product_name is None:  # 没提产品名
        return {"error": "未识别到产品名称"}
    return MOCK_PRODUCTS[product_name]


def process_refund(order_info: dict) -> dict:
    """退款 agent：只根据订单状态给结论，不调用模型。"""
    if "error" in order_info:  # 订单查不到就不谈退款
        return {"status": "无法退款", "reason": order_info["error"]}
    if order_info.get("status") == "已发货":  # 已发货要先退货
        return {"status": "需退货后退款", "time": "7-15个工作日", "condition": "商品完好"}
    if order_info.get("status") == "待发货":  # 待发货可以直接退
        return {"status": "可直接退款", "time": "1-3个工作日", "condition": "无"}
    return {"status": "无法退款", "reason": "订单状态异常"}  # 兜底


def merge_results(state: dict) -> str:
    """主管：把订单/产品/退款三份结构化结果写成一段用户能直接读的回复。"""
    order_info = state["order_info"]
    product_info = state["product_info"]
    refund_info = state["refund_info"]

    if MOCK_MODE:  # 离线：模板拼接，保证输出可复现
        if "error" in order_info:
            return f"抱歉，{order_info['error']}，请核对订单号后再试。"
        return (
            f"你的订单 {order_info.get('order_id')}（{order_info.get('product')}）当前状态为"
            f"{order_info.get('status')}。退款结论：{refund_info.get('status')}"
            f"（预计 {refund_info.get('time', '—')}，条件：{refund_info.get('condition', '—')}）。"
            f"产品信息：{product_info.get('型号', '—')}，质保 {product_info.get('质保', '—')}，"
            f"售后 {product_info.get('售后', '—')}。"
        )

    prompt = (  # 纯字符串拼提示词，避免花括号转义
        "请整合以下信息，给用户一个完整、友好的回复。\n"
        f"用户问题：{state['user_query']}\n"
        f"订单信息：{order_info}\n"
        f"产品信息：{product_info}\n"
        f"退款信息：{refund_info}\n"
        "要求：回复简洁明了，直接回答用户的退款问题，不要多余的客套话。"
    )
    message = get_llm().invoke(prompt)
    content = message.content
    return content.strip() if isinstance(content, str) else str(content)


# ============================================================
# 5. 状态结构
# ============================================================
class CollaborationState(TypedDict):
    messages: Annotated[list[BaseMessage], operator.add]  # 节点只追加新消息
    user_query: str  # 输入：用户问题
    order_info: NotRequired[dict]  # 订单 agent 结果
    product_info: NotRequired[dict]  # 产品 agent 结果
    refund_info: NotRequired[dict]  # 退款 agent 结果
    collaboration_results: Annotated[list[str], operator.add]  # 每个 agent 的摘要，追加
    final_answer: NotRequired[str]  # 主管合并后的最终回复


# ============================================================
# 6. 图节点（每个节点只返回新增内容）
# ============================================================
def order_agent_node(state: CollaborationState) -> dict:
    """节点 1：订单查询。"""
    data = query_order(state["user_query"])  # 查订单
    content = f"订单查询结果：{data}"  # 给协作记录用的一行摘要
    return {
        "order_info": data,
        "collaboration_results": [content],  # 归约器负责追加，这里只给新增项
        "messages": [AIMessage(content=content)],
    }


def product_agent_node(state: CollaborationState) -> dict:
    """节点 2：产品咨询。"""
    data = query_product(state["user_query"])
    content = f"产品信息查询结果：{data}"
    return {
        "product_info": data,
        "collaboration_results": [content],
        "messages": [AIMessage(content=content)],
    }


def refund_agent_node(state: CollaborationState) -> dict:
    """节点 3：退款处理（依赖节点 1 的订单信息）。"""
    data = process_refund(state["order_info"])
    content = f"退款处理结果：{data}"
    return {
        "refund_info": data,
        "collaboration_results": [content],
        "messages": [AIMessage(content=content)],
    }


def merge_results_node(state: CollaborationState) -> dict:
    """节点 4：主管合并，输出最终回复。"""
    final_answer = merge_results(state)
    return {
        "final_answer": final_answer,
        "messages": [AIMessage(content=f"最终回复：{final_answer}")],
    }


# ============================================================
# 7. 构建协作图
# ============================================================
def build_collaboration_graph():
    """订单 → 产品 → 退款 → 合并，四步固定串行。"""
    graph_builder = StateGraph(CollaborationState)
    graph_builder.add_node("order_agent", order_agent_node)
    graph_builder.add_node("product_agent", product_agent_node)
    graph_builder.add_node("refund_agent", refund_agent_node)
    graph_builder.add_node("merge_results", merge_results_node)
    graph_builder.add_edge(START, "order_agent")  # 显式起点
    graph_builder.add_edge("order_agent", "product_agent")  # 串行
    graph_builder.add_edge("product_agent", "refund_agent")  # 串行
    graph_builder.add_edge("refund_agent", "merge_results")  # 串行
    graph_builder.add_edge("merge_results", END)  # 结束
    return graph_builder.compile()


# ============================================================
# 8. 测试用例
# ============================================================
# 教材主用例 + 一个「订单号查不到」的边界用例
TEST_QUERIES = [
    ("测试1：教材主用例", "我的订单123456是智能手机，现在想退款，请问该怎么处理？"),
    ("测试2：边界-订单不存在", "我的订单999999想退款，请问怎么处理？"),
]


def run_tests() -> int:
    """逐个用例跑图，打印三个 agent 的摘要、最终回复和消息条数。"""
    graph = build_collaboration_graph()
    for label, user_query in TEST_QUERIES:
        print(f"\n=== {label} ===")
        result = graph.invoke(
            {
                "user_query": user_query,
                "messages": [],
                "collaboration_results": [],
            }
        )
        print(f"用户问题：{user_query}")
        print("各智能体执行结果：")
        for index, content in enumerate(result["collaboration_results"], 1):
            print(f"  {index}. {content}")
        print(f"最终整合回复：{result['final_answer']}")
        # 四个节点各追加 1 条消息；变多说明归约器被重复拼接了
        print(f"messages 条数：{len(result['messages'])}（四个节点应各 1 条）")
    return 0


# ============================================================
# 9. 入口
# ============================================================
def main() -> int:
    global MOCK_MODE
    parser = argparse.ArgumentParser(description="LangGraph 电商客服多智能体协作（第 07 章案例三）")
    parser.add_argument("--mock", action="store_true", help="离线模式：合并回复用模板，不调用大模型")
    args = parser.parse_args()

    settings = resolve_llm_settings()
    MOCK_MODE = args.mock
    if not MOCK_MODE and not settings["api_key"]:  # 无密钥自动降级
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        print("    在项目根目录 .env 里配置密钥后即可调用真实模型。")
        MOCK_MODE = True

    mode_text = "离线 mock（模板合并）" if MOCK_MODE else f"在线大模型 {settings['model']}"
    print("=" * 60)
    print(f"电商客服多智能体协作｜模式：{mode_text}")
    print("=" * 60)
    return run_tests()


if __name__ == "__main__":
    sys.exit(main())
