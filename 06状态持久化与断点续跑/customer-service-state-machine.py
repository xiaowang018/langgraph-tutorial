"""
customer-service-state-machine.py — 客服对话状态机（第 06 章 · 案例一）

改造自 LangGraph-Dev-AI-Agent-Code/第7章/Intelligent_customer_service_dialog_state_machine.py。

这张图只有三步：START → extract_intent → generate_answer → END。
它是本章的热身案例：先看清一张最小状态机的骨架（状态 → 节点 → 边 → END），
后面两个案例再给同样的骨架接上 checkpointer（断点续跑）和自定义存储后端。

运行：
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\customer-service-state-machine.py"
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\customer-service-state-machine.py" --mock

环境变量（项目根目录 .env；load_dotenv 会从脚本所在目录逐级向上查找，所以放在仓库根目录即可）：
    LLM_API_KEY 或 deepseek_API_KEY   大模型密钥（任一即可，前者优先）
    LLM_BASE_URL                      OpenAI 兼容地址，默认 https://tokenrhythm.studio/v1
    LLM_MODEL                         模型名，默认 deepseek-v4.1-flash-1017

交互约定：输入「退出 / quit / q / exit」结束；管道喂输入时读到 EOF 也会正常退出。
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock 等命令行开关
import os  # 读取环境变量
import sys  # 退出码
from typing import Optional, TypedDict  # TypedDict: 给状态字典声明字段类型；Optional: 允许 None

from dotenv import load_dotenv  # 把 .env 里的键值加载进 os.environ
from langchain_core.output_parsers import StrOutputParser  # 把 AIMessage 解析成纯字符串
from langchain_core.prompts import PromptTemplate  # 单条字符串模板（含 {占位符}）
from langchain_openai import ChatOpenAI  # OpenAI 兼容协议客户端，指向网关
from langgraph.graph import END, StateGraph  # StateGraph: 状态图构建器；END: 内置终止节点常量

# ============================================================
# 2. 加载环境变量与默认配置
# ============================================================
load_dotenv()  # 必须在读取密钥之前调用；默认从本文件目录逐级向上找 .env

# 网关默认值写死在代码里，.env 不配也能跑（密钥除外）
DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"  # 团队统一网关
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"  # 团队统一模型名


def resolve_llm_settings() -> dict:
    """按约定优先级解析大模型配置：LLM_API_KEY > deepseek_API_KEY。"""
    api_key = os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")  # 两个键名都认，前者优先
    return {
        "api_key": api_key,  # 可能为 None，由调用方决定是否降级为离线模式
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),  # 没配就用默认网关
        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),  # 没配就用默认模型名
    }


# ============================================================
# 3. 定义状态结构（状态机的数据载体）
# ============================================================
class CustomerServiceState(TypedDict):
    """一张图共享一份状态；每个节点只返回自己改动的 key，LangGraph 负责合并。"""

    user_input: str  # 用户原始输入（invoke 时必须提供）
    intent: Optional[str]  # 识别出的意图（extract_intent 写入）
    answer: Optional[str]  # 生成的客服回答（generate_answer 写入）
    step: str  # 当前走到哪一步：input_received → intent_extracted → answer_generated


# ============================================================
# 4. 运行时配置（真调网关 or 离线 mock）
# ============================================================
class RuntimeConfig:
    """把「真调大模型」和「离线 mock」两套实现收进一个对象，节点函数按它分流。"""

    def __init__(self, mock: bool, settings: dict):
        self.mock = mock  # True: 完全离线，不构造 ChatOpenAI
        self.model = settings["model"]  # 展示用
        self.llm = None  # 真调模式下是 ChatOpenAI 实例
        if not mock:  # 只有真调模式才创建客户端；没有密钥时构造会直接抛异常
            self.llm = ChatOpenAI(
                model=settings["model"],  # 模型名
                api_key=settings["api_key"],  # 密钥（从 .env 读，不硬编码）
                base_url=settings["base_url"],  # OpenAI 兼容地址
                temperature=0.2,  # 客服场景要稳定，温度调低
            )


# 全局运行时配置；在 main() 里初始化，节点函数执行时读取
RUNTIME: Optional[RuntimeConfig] = None


# ============================================================
# 5. 提示词模板（多行字符串内部只有业务文案，不放注释）
# ============================================================
# 意图识别模板：要求只输出白名单里的一个词，方便后面做严格校验
INTENT_PROMPT = PromptTemplate(
    template="""请严格识别用户输入的意图，仅返回以下类别中的一个（不要返回额外文字）：
产品咨询、售后问题、投诉建议、其他
用户输入：{user_input}
意图：""",
    input_variables=["user_input"],  # 模板里用到的占位符
)

# 回答生成模板：把意图和原文一起交给模型，并给出分意图的处理要求
ANSWER_PROMPT = PromptTemplate(
    template="""请根据用户意图和输入，生成友好、专业的客服回答：
意图：{intent}
用户输入：{user_input}
回答要求：
1. 语气友好，符合客服沟通规范
2. 回答简洁明了，贴合用户问题
3. 若意图为售后问题，重点说明解决方案；若为产品咨询，清晰解答问题；若为投诉建议，表达歉意并说明处理流程；若为其他，引导用户补充信息。
回答：""",
    input_variables=["intent", "user_input"],  # 模板里用到的两个占位符
)

# 意图白名单：模型输出任何白名单之外的东西，一律兜底成「其他」
VALID_INTENTS = ("产品咨询", "售后问题", "投诉建议", "其他")


# ============================================================
# 6. 离线 mock 用的规则实现（没有密钥时也能把整张图跑完）
# ============================================================
def guess_intent_by_rules(text: str) -> str:
    """离线模式：按关键词猜意图，替代一次大模型调用。顺序从具体到宽泛。"""
    if any(word in text for word in ("退货", "退款", "换货", "售后", "维修", "保修")):
        return "售后问题"
    if any(word in text for word in ("投诉", "建议", "差评", "举报", "不满意")):
        return "投诉建议"
    if any(word in text for word in ("价格", "功能", "参数", "型号", "怎么用", "产品")):
        return "产品咨询"
    return "其他"  # 都没命中就走兜底类别


# 离线模式的固定话术：按意图给一条像样的回答，保证演示输出可读
MOCK_ANSWERS = {
    "产品咨询": "您好，这款产品支持七天无理由退换，详细参数可以在商品详情页查看；如需进一步对比型号，请告诉我您的使用场景。",
    "售后问题": "非常抱歉给您带来不便。请您提供订单号，我们会优先为您安排退货或换新，运费由我们承担。",
    "投诉建议": "非常抱歉让您有不愉快的体验，您的反馈已记录并转交专员跟进，我们会在 24 小时内联系您处理。",
    "其他": "您好，我正在为您确认这个问题，麻烦您补充一下订单号或具体使用场景，方便我们准确为您解答。",
}


# ============================================================
# 7. 节点函数（每个节点：读状态 → 计算 → 返回要更新的字段）
# ============================================================
def extract_intent(state: CustomerServiceState) -> dict:
    """节点 1：识别用户意图（真调模式一次模型调用，离线模式走规则）。"""
    if RUNTIME.mock:  # 离线：关键词规则，不发请求
        raw_intent = guess_intent_by_rules(state["user_input"])
    else:  # 在线：PromptTemplate → ChatOpenAI → StrOutputParser 的 LCEL 管道
        intent_chain = INTENT_PROMPT | RUNTIME.llm | StrOutputParser()
        raw_intent = intent_chain.invoke({"user_input": state["user_input"]})
    # 清洗：去掉首尾空白和常见标点，避免「产品咨询。」这类输出被判成非法
    cleaned = raw_intent.strip().strip("：:。.，,")
    # 白名单兜底：只要不是四个合法类别之一，就归到「其他」，绝不让脏值流进下游
    intent = cleaned if cleaned in VALID_INTENTS else "其他"
    return {"intent": intent, "step": "intent_extracted"}  # 只返回改动的 key


def generate_answer(state: CustomerServiceState) -> dict:
    """节点 2：根据意图生成回答。"""
    if RUNTIME.mock:  # 离线：直接取固定话术
        answer = MOCK_ANSWERS[state["intent"]]
    else:  # 在线：同样是一条 LCEL 管道
        answer_chain = ANSWER_PROMPT | RUNTIME.llm | StrOutputParser()
        answer = answer_chain.invoke(
            {"intent": state["intent"], "user_input": state["user_input"]}
        )
    if not answer.strip():  # 双保险：模型返回空串时给一条兜底话术
        answer = "非常抱歉，暂时无法为您解答，请稍后再试。"
    return {"answer": answer, "step": "answer_generated"}


# ============================================================
# 8. 构建状态机
# ============================================================
def build_customer_service_graph():
    """把两个节点连成 extract_intent → generate_answer → END 的直线图。"""
    graph_builder = StateGraph(CustomerServiceState)  # 绑定状态结构（1.x 直接传位置参数即可）
    graph_builder.add_node("extract_intent", extract_intent)  # 注册节点 1
    graph_builder.add_node("generate_answer", generate_answer)  # 注册节点 2
    graph_builder.set_entry_point("extract_intent")  # 指定入口：invoke 时先跑这个节点
    graph_builder.add_edge("extract_intent", "generate_answer")  # 固定边：意图识别完必须生成回答
    graph_builder.add_edge("generate_answer", END)  # 回答生成完结束
    return graph_builder.compile()  # 编译成可执行对象（会校验入口/边是否完整）


# ============================================================
# 9. 交互循环
# ============================================================
def interactive_chat() -> int:
    """启动命令行客服对话；管道输入读到 EOF 时优雅退出。"""
    graph = build_customer_service_graph()  # 编译一次，循环里复用
    mode_text = "离线 mock（规则识别 + 固定话术）" if RUNTIME.mock else f"在线大模型 {RUNTIME.model}"
    print("=" * 56)
    print("🎉 智能客服助手已启动")
    print(f"   模式：{mode_text}")
    print("   输入「退出 / quit / q / exit」结束对话")
    print("=" * 56)

    while True:  # 一轮对话 = 一次图运行，每次都是独立状态（本章还没接 checkpointer）
        try:
            raw_input = input("\n🙋 您的问题：")
        except EOFError:  # 管道输入读完 / Ctrl+D：不是错误，正常收尾
            print("\n（输入结束，退出对话）")
            break
        except KeyboardInterrupt:  # Ctrl+C 也按正常退出处理
            print("\n（已中断，退出对话）")
            break

        user_input = raw_input.strip()  # 去掉首尾空白
        if user_input.lower() in ("退出", "quit", "q", "exit"):  # 退出指令不区分大小写
            print("\n👋 感谢您的咨询，再见！")
            break
        if not user_input:  # 空输入不调用模型
            print("⚠️  请输入有效问题！")
            continue

        # 初始状态只需要放输入字段，intent / answer 由节点补上
        initial_state = {"user_input": user_input, "step": "input_received"}
        final_state = graph.invoke(initial_state)  # 同步跑完整张图，返回合并后的状态

        print("\n🤖 客服回复：")
        print(f"   识别意图：{final_state['intent']}")
        print(f"   回答内容：{final_state['answer']}")
    return 0  # 正常退出


# ============================================================
# 10. 入口
# ============================================================
def main() -> int:
    global RUNTIME  # 节点函数要从全局读这份配置
    parser = argparse.ArgumentParser(description="LangGraph 客服对话状态机（第 06 章案例一）")
    parser.add_argument("--mock", action="store_true", help="离线模式：不调用大模型，用关键词规则和固定话术")
    args = parser.parse_args()

    settings = resolve_llm_settings()  # 读 .env 里的密钥 / 地址 / 模型
    mock = args.mock  # 用户显式要求离线
    if not mock and not settings["api_key"]:  # 没密钥就自动降级，绝不让脚本崩在启动阶段
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        print("    在项目根目录 .env 里配置密钥后即可调用真实模型。")
        mock = True
    RUNTIME = RuntimeConfig(mock=mock, settings=settings)  # 初始化运行时配置
    return interactive_chat()  # 进入对话循环


if __name__ == "__main__":
    sys.exit(main())  # 把退出码交给操作系统
