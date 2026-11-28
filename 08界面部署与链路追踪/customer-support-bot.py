"""
customer-support-bot.py — 客户支持聊天机器人：界面部署 + LangSmith 追踪（第 08 章）

改造自 LangGraph-Dev-AI-Agent-Code/第9章/customer_support_bot.py。

图结构（单次流程，无循环）：
    START → identify_intent →（条件边按意图分流）→ answer_faq / handle_technical
                                                        / handle_complaint / transfer_to_human → END

这一章把前面学过的「状态 + 节点 + 条件边」装进一个能真正跑起来交付形态：
    * 界面上：Gradio ChatInterface，浏览器里就能聊
    * 链路上：LangSmith 追踪，能在网页上看到每次调用的节点和模型请求
    * 工程上：三种 CLI 形态，界面、无界面自测、离线演示各走各的

三种运行形态：
    默认                 启动 Gradio，http://127.0.0.1:7860（可用 --port 换端口）
    --selftest           不启界面，把 5 条用例跑过整张图，打印「意图 → 回复首行」
    --mock               离线：规则判定意图 + 模板回复，不调用大模型
    --mock --selftest    CI / 验收入口：无 key、无界面也能跑通

环境变量（项目根目录 .env；load_dotenv 会从脚本目录逐级向上查找）：
    LLM_API_KEY 或 deepseek_API_KEY   大模型密钥（任一即可，前者优先）
    LLM_BASE_URL                      OpenAI 兼容地址，默认 https://tokenrhythm.studio/v1
    LLM_MODEL                         模型名，默认 deepseek-v4.1-flash-1017
    LANGSMITH_API_KEY                 LangSmith 密钥（可选；没有就跳过追踪，不影响对话）
    LANGSMITH_PROJECT                 LangSmith 项目名，默认 customer-support-bot
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock / --selftest / --port
import os  # 读取环境变量
import sys  # 退出码
from contextlib import nullcontext  # 未启用追踪时用空上下文占位
from typing import NotRequired, TypedDict  # 状态字段类型

from dotenv import load_dotenv  # 加载 .env
from langchain_core.tracers.context import tracing_v2_enabled  # LangSmith 追踪上下文
from langchain_openai import ChatOpenAI  # OpenAI 兼容客户端
from langgraph.graph import END, StateGraph  # 状态图构建器 + 终止常量

# ============================================================
# 2. 环境变量与全局开关
# ============================================================
load_dotenv()  # 从脚本目录向上找仓库根 .env

DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"  # 团队统一网关
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"  # 团队统一模型名
DEFAULT_PROJECT = "customer-support-bot"  # LangSmith 项目名：唯一来源，只在这一处定义

MOCK_MODE = False  # 离线开关，main() 里决定
TRACING_ENABLED = False  # 是否真的启用 LangSmith，由 configure_tracing() 决定
_LLM = None  # 惰性单例：--mock 或 --selftest 无 key 时完全不构造
_GRAPH = None  # 惰性图实例：不在 import 阶段建图


def resolve_llm_settings() -> dict:
    """按约定优先级解析大模型配置：LLM_API_KEY > deepseek_API_KEY。"""
    return {
        "api_key": os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY"),  # 可能为 None
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),  # 没配就用默认网关
        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),  # 没配就用默认模型名
    }


def get_llm() -> ChatOpenAI:
    """惰性创建并复用 ChatOpenAI；--mock 下不会走到这里。"""
    global _LLM
    if _LLM is None:  # 第一次真正要调模型时才创建
        settings = resolve_llm_settings()
        _LLM = ChatOpenAI(
            model=settings["model"],  # 模型名
            api_key=settings["api_key"],  # 密钥（绝不硬编码）
            base_url=settings["base_url"],  # OpenAI 兼容地址
            temperature=0.3,  # 客服回复允许一点自然语气
        )
    return _LLM


def configure_tracing() -> bool:
    """只在真的拿到 LangSmith key 时才启用追踪，并统一项目名。"""
    global TRACING_ENABLED
    key = os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY")  # 两种键名都认
    if not key:  # 没有 key：明确告知跳过，而不是把空串塞进环境变量
        print("ℹ️  未配置 LANGSMITH_API_KEY，本次不启用 LangSmith 追踪（不影响对话）。")
        return False
    project = os.getenv("LANGSMITH_PROJECT", DEFAULT_PROJECT)  # 项目名唯一来源
    os.environ["LANGSMITH_TRACING"] = "true"  # 只有真有 key 才打开追踪开关
    os.environ["LANGSMITH_API_KEY"] = key  # 把真实 key 交给 SDK
    os.environ["LANGSMITH_PROJECT"] = project  # 环境变量与下面的 project_name 保持一致
    os.environ.setdefault("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")  # 官方地址
    TRACING_ENABLED = True
    print(f"✅ LangSmith 追踪已启用，项目：{project}")
    return True


def trace_context():
    """返回追踪上下文：启用时包一层，未启用时用 nullcontext 占位。"""
    if TRACING_ENABLED:
        return tracing_v2_enabled(project_name=os.getenv("LANGSMITH_PROJECT", DEFAULT_PROJECT))
    return nullcontext()


# ============================================================
# 3. 状态结构（字段由节点逐步写入，不在 TypedDict 里写默认值）
# ============================================================
class SupportState(TypedDict):
    user_input: str  # 输入：用户这一句话
    chat_history: list  # 输入：界面历史（原始结构，节点里再渲染成文本）
    intent: NotRequired[str]  # 意图识别结果：faq / technical / complaint / other / transfer
    response: NotRequired[str]  # 最终回复


# ============================================================
# 4. 意图识别：白名单 + 清洗 + 明确转人工优先
# ============================================================
# 模型只被要求返回这四类；transfer 是「用户明确要求」的保留类别，不由模型输出
MODEL_INTENTS = ("faq", "technical", "complaint", "other")
VALID_INTENTS = MODEL_INTENTS + ("transfer",)

# 中文关键词 → 类别，用于清洗模型输出（模型偶尔回「技术问题」而不是 technical）
CHINESE_INTENT_HINTS = {
    "技术": "technical",
    "故障": "technical",
    "投诉": "complaint",
    "常见问题": "faq",
    "其他": "other",
}

# 明确要求转人工的说法：优先于模型判断，命中就短路
TRANSFER_KEYWORDS = ("转人工", "人工客服", "找人工", "真人客服", "人工服务")

# 离线规则用的关键词表，顺序即优先级：转人工 → 投诉 → 技术 → 常见问题
MOCK_RULES = (
    ("complaint", ("投诉", "不满", "退款", "差评", "质量差", "太差", "生气", "失望")),
    ("technical", ("故障", "报错", "异常", "安装", "启动", "崩溃", "无法", "打不开", "闪退")),
    ("faq", ("密码", "账户", "账号", "价格", "多少钱", "怎么用", "产品", "购买", "会员")),
)

# 意图提示词：多行字符串内部只有业务文案，不放注释
INTENT_PROMPT = """你是一个客户支持意图识别助手，请分析用户的问题并归类到以下类别之一：
- faq: 常见问题（账户、产品使用、价格等）
- technical: 技术问题（故障、报错、功能异常等）
- complaint: 投诉（服务不满、产品质量、退款等）
- other: 无法分类的其他问题

只需要返回类别名称，不要返回其他内容。

用户问题："""


def wants_human(user_input: str) -> bool:
    """用户是否明确要求转人工。"""
    return any(keyword in user_input for keyword in TRANSFER_KEYWORDS)


def normalize_intent(raw: str) -> str:
    """把模型输出清洗成白名单里的一个值；认不出来就归到 other。"""
    text = (raw or "").strip().lower()  # 统一小写，容忍前后空白
    for intent in MODEL_INTENTS:  # 先按英文类别名做子串匹配，容忍「faq：常见问题」
        if intent in text:
            return intent
    for hint, intent in CHINESE_INTENT_HINTS.items():  # 模型直接回中文时再兜一层
        if hint in text:
            return intent
    return "other"  # 白名单之外一律 other，交给转人工分支


def classify_by_rules(user_input: str) -> str:
    """离线意图识别：按关键词命中顺序返回类别。"""
    if wants_human(user_input):  # 明确转人工最优先
        return "transfer"
    for intent, keywords in MOCK_RULES:  # 顺序即优先级
        if any(keyword in user_input for keyword in keywords):
            return intent
    return "other"


# ============================================================
# 5. 聊天历史渲染（Gradio 的 history 是对象，不能直接塞进 prompt）
# ============================================================
def render_history(history: list, max_turns: int = 3) -> str:
    """把 Gradio 的历史记录渲染成「用户：… / 助手：…」纯文本，最多取最近 N 轮。"""
    if not history:  # 第一轮
        return "（无历史对话）"
    lines = []
    for item in history[-max_turns:]:  # 只取最近几轮，避免 prompt 无限膨胀
        if isinstance(item, dict):  # Gradio 新版：{"role": "user"/"assistant", "content": ...}
            role = "用户" if item.get("role") == "user" else "助手"
            content = str(item.get("content", "")).strip()
            if content:
                lines.append(f"{role}：{content}")
        elif isinstance(item, (list, tuple)) and len(item) == 2:  # 旧版：[用户, 助手]
            user_text, assistant_text = item
            if user_text:
                lines.append(f"用户：{user_text}")
            if assistant_text:
                lines.append(f"助手：{assistant_text}")
    return "\n".join(lines) if lines else "（无历史对话）"


# ============================================================
# 6. 模型调用
# ============================================================
def call_llm(prompt: str) -> str:
    """调一次网关模型，返回纯文本；异常时返回可读的错误文案。"""
    try:
        message = get_llm().invoke(prompt)  # 一次同步调用
        content = message.content  # AIMessage.content 通常是 str
        return content.strip() if isinstance(content, str) else str(content)
    except Exception as exc:  # 网络/鉴权异常不要炸掉整张图
        return f"模型调用出错：{exc}"


# ============================================================
# 7. 节点函数（只返回增量 dict，不就地改 state）
# ============================================================
def identify_intent_node(state: SupportState) -> dict:
    """节点 1：识别用户意图。"""
    if wants_human(state["user_input"]):  # 明确转人工：短路，连模型都不用调
        return {"intent": "transfer"}
    if MOCK_MODE:  # 离线：关键词规则
        return {"intent": classify_by_rules(state["user_input"])}
    raw = call_llm(INTENT_PROMPT + state["user_input"])  # 在线：一次模型调用
    return {"intent": normalize_intent(raw)}  # 清洗后写回意图


def _answer_with_role(state: SupportState, role_prompt: str, mock_reply: str) -> dict:
    """四个出口节点共用的回答逻辑：在线套角色提示词，离线用模板。"""
    if MOCK_MODE:  # 离线：固定话术，保证可复现
        return {"response": mock_reply}
    prompt = (  # 显式把历史渲染成文本，而不是把 Gradio 对象直接塞进 prompt
        f"{role_prompt}\n"
        f"最近对话：\n{render_history(state['chat_history'])}\n\n"
        f"用户问题：{state['user_input']}\n\n"
        "请给出你的回答："
    )
    return {"response": call_llm(prompt)}


def answer_faq_node(state: SupportState) -> dict:
    """节点 2：回答常见问题。"""
    role_prompt = (
        "你是一个专业的客户支持助手，请友好、简洁地回答用户的常见问题。"
        "回答要准确、易懂，避免使用专业术语。"
    )
    mock_reply = "（离线演示）修改密码可以在「账户设置 → 安全中心 → 修改密码」完成，需要先验证手机号。"
    return _answer_with_role(state, role_prompt, mock_reply)


def handle_technical_node(state: SupportState) -> dict:
    """节点 3：处理技术问题。"""
    role_prompt = (
        "你是一个技术支持专家，请详细解答用户的技术问题。"
        "步骤要清晰，先给出解决方案概述，再分步骤说明。"
    )
    mock_reply = "（离线演示）软件无法启动时，请先确认安装包完整、以管理员身份运行，并查看日志里的第一条报错。"
    return _answer_with_role(state, role_prompt, mock_reply)


def handle_complaint_node(state: SupportState) -> dict:
    """节点 4：处理投诉。"""
    role_prompt = (
        "你是一个客户投诉处理专员，请先表达歉意，然后记录投诉内容，"
        "并给出具体的解决措施和时间承诺。保持语气诚恳、专业。"
    )
    mock_reply = "（离线演示）非常抱歉给你带来不好的体验，我们已记录你的投诉，会在 24 小时内回电跟进。"
    return _answer_with_role(state, role_prompt, mock_reply)


# 转人工的固定话术：联系方式写死在代码里，方便离线/在线一致
TRANSFER_MESSAGE = (
    "非常抱歉，我暂时无法解答你的问题。\n"
    "正在为你转接人工客服，请稍候...\n\n"
    "人工客服工作时间：9:00-18:00\n"
    "你也可以通过以下方式联系我们：\n"
    "- 客服热线：400-123-4567\n"
    "- 邮箱：support@example.com"
)


def transfer_to_human_node(state: SupportState) -> dict:
    """节点 5：转接人工客服（不调用模型）。"""
    return {"response": TRANSFER_MESSAGE}


# ============================================================
# 8. 条件路由：映射只保留一份
# ============================================================
# 路由表是唯一来源：key 是条件函数返回的路由键，value 是目标节点名；
# 这个字典同时作为 add_conditional_edges 的 path_map 传给 LangGraph，不另写一份。
ROUTING_MAP = {
    "faq": "answer_faq",
    "technical": "handle_technical",
    "complaint": "handle_complaint",
    "other": "transfer_to_human",
    "transfer": "transfer_to_human",
}

DEFAULT_ROUTE = "transfer"  # 意图不认识时返回这个路由键，最终落到 transfer_to_human


def route_by_intent(state: SupportState) -> str:
    """条件边：按意图返回路由键（不是节点名）；未知一律走默认的转人工。"""
    intent = state.get("intent", "")  # 理论上一定有，读不到就当未知
    return intent if intent in ROUTING_MAP else DEFAULT_ROUTE


# ============================================================
# 9. 构建图（惰性，不在 import 时执行）
# ============================================================
def build_support_graph():
    """identify_intent → 条件边 → 四个出口节点 → END。"""
    graph = StateGraph(SupportState)  # 绑定状态
    graph.add_node("identify_intent", identify_intent_node)  # 节点 1：意图识别
    graph.add_node("answer_faq", answer_faq_node)  # 出口 1：常见问题
    graph.add_node("handle_technical", handle_technical_node)  # 出口 2：技术问题
    graph.add_node("handle_complaint", handle_complaint_node)  # 出口 3：投诉
    graph.add_node("transfer_to_human", transfer_to_human_node)  # 出口 4：转人工
    graph.set_entry_point("identify_intent")  # 入口
    graph.add_conditional_edges(  # 条件边：按意图分流
        source="identify_intent",
        path=route_by_intent,
        path_map=ROUTING_MAP,  # 与路由函数共用同一份映射，避免两处不一致
    )
    # 四个出口都直接指向 END：教材强调这是「无循环、单次问答」的流程，
    # 每个意图处理完就结束，不会回到识别节点，因此不存在递归/死循环风险。
    graph.add_edge("answer_faq", END)
    graph.add_edge("handle_technical", END)
    graph.add_edge("handle_complaint", END)
    graph.add_edge("transfer_to_human", END)
    return graph.compile()  # 编译成可执行对象


def get_support_graph():
    """惰性单例：第一次真正要跑图时才构建，import 阶段不建图。"""
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_support_graph()
    return _GRAPH


# ============================================================
# 10. 界面回调
# ============================================================
def chat_interface(message: str, history: list) -> str:
    """Gradio 回调：一句话 → 整张图 → 回复文本。"""
    try:
        initial_state = {"user_input": message, "chat_history": history}
        with trace_context():  # 有 key 才真的追踪，没有就是空上下文
            result = get_support_graph().invoke(initial_state)
        return result.get("response") or "（没有生成回复，请重试）"
    except Exception as exc:  # 界面里任何异常都要变成一句可读提示
        return f"处理出错：{exc}\n请检查模型配置或稍后重试。"


# ============================================================
# 11. 自测（无界面、无 key 也能跑）
# ============================================================
# 5 条用例：四类意图 + 一条明确转人工
SELFTEST_CASES = [
    ("faq", "如何修改我的账户密码？"),
    ("technical", "我的软件安装后无法启动怎么办？"),
    ("complaint", "我对你们的服务非常不满意！"),
    ("other", "帮我写一首关于春天的诗"),
    ("转人工", "我要转人工客服"),
]


def run_selftest() -> int:
    """跑 5 条用例过整张图，打印「意图 → 回复首行」，返回退出码。"""
    graph = get_support_graph()  # 构建一次，5 条复用
    print(f"图节点：{[name for name in graph.get_graph().nodes if name not in ('__start__', '__end__')]}")
    for label, query in SELFTEST_CASES:
        result = graph.invoke(  # 每条用例都是独立状态
            {"user_input": query, "chat_history": []}
        )
        first_line = result["response"].strip().splitlines()[0]  # 回复首行
        print(f"[{label}] 意图={result['intent']} → {first_line}")
    print(f"✅ 自测完成：{len(SELFTEST_CASES)} 条用例全部跑通")
    return 0


# ============================================================
# 12. 启动 Gradio 界面
# ============================================================
def launch_ui(port: int) -> int:
    """启动 Gradio 聊天界面；gradio 没装时给出可执行提示并正常退出。"""
    try:
        import gradio as gr  # 延迟导入：--selftest / --mock 不需要界面依赖
    except ImportError:  # 未安装 gradio：不崩，给出两条可选路径
        print('⚠️  未安装 gradio，无法启动界面。请先执行：pip install "gradio>=5.0,<6.0"')
        print("    也可以用无界面方式验证整张图：python customer-support-bot.py --selftest")
        return 0

    tracing_text = "已启用" if TRACING_ENABLED else "未启用（缺 LANGSMITH_API_KEY）"
    iface = gr.ChatInterface(  # 聊天界面：输入框 + 历史 + 示例问题
        fn=chat_interface,
        title="客户支持聊天机器人（LangGraph + LangSmith 版）",
        description=(
            "基于 LangGraph 条件路由构建的客户支持系统。"
            "意图识别后分流到常见问题、技术、投诉或转人工。"
            f"LangSmith 追踪：{tracing_text}"
        ),
        examples=[
            ["如何修改我的账户密码？"],
            ["我的软件安装后无法启动怎么办？"],
            ["我对你们的服务非常不满意！"],
            ["你们的产品价格是多少？"],
        ],
    )
    print(f"🚀 界面启动中：http://127.0.0.1:{port} （Ctrl+C 退出）")
    iface.launch(  # 阻塞运行，直到用户 Ctrl+C
        server_name="127.0.0.1",  # 只监听本机，避免暴露到局域网
        server_port=port,  # 默认 7860，可 --port 覆盖
        share=False,  # 不生成公网分享链接
        show_error=True,  # 把异常显示在页面里，方便排错
    )
    return 0


# ============================================================
# 13. 入口
# ============================================================
def main() -> int:
    global MOCK_MODE
    parser = argparse.ArgumentParser(description="LangGraph 客户支持机器人（第 08 章）")
    parser.add_argument("--mock", action="store_true", help="离线模式：规则判意图 + 模板回复，不调用大模型")
    parser.add_argument("--selftest", action="store_true", help="无界面自测：跑 5 条用例并打印结果")
    parser.add_argument("--port", type=int, default=7860, help="界面端口，默认 7860")
    args = parser.parse_args()

    settings = resolve_llm_settings()
    MOCK_MODE = args.mock  # 用户显式要求离线
    if not MOCK_MODE and not settings["api_key"]:  # 没密钥自动降级，绝不崩在启动阶段
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        print("    在项目根目录 .env 里配置密钥后即可调用真实模型。")
        MOCK_MODE = True

    mode_text = "离线 mock（规则 + 模板）" if MOCK_MODE else f"在线大模型 {settings['model']}"
    print("=" * 60)
    print(f"客户支持聊天机器人｜模式：{mode_text}")
    configure_tracing()  # 只在有 LangSmith key 时启用追踪
    print("=" * 60)

    if args.selftest:  # 无界面自测：给 CI / 验收用
        return run_selftest()
    return launch_ui(args.port)  # 默认：启动界面


if __name__ == "__main__":
    sys.exit(main())
