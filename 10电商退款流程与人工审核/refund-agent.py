"""演示 LangGraph 的退款分支、模拟工具和人工审核。"""

from __future__ import annotations

import argparse  # 解析运行模式与审核选项。
import json  # 严格解析模型输出并格式化界面信息。
import os  # 从环境变量读取网关配置。
import re  # 从用户原文提取业务字段。
from decimal import Decimal  # 用精确小数比较退款金额。
from functools import partial  # 将模型客户端绑定到解析节点。
from typing import Any, Literal, NotRequired, TypedDict  # 声明状态和节点数据契约。

from dotenv import load_dotenv  # 只在启动入口加载环境配置。
from langchain_openai import ChatOpenAI  # 统一调用 OpenAI 兼容网关。
from langgraph.graph import END, START, StateGraph  # 导入状态图与首尾哨兵。
from openai import APIError  # 捕获网关调用的已知异常。


# 三条规则共用同一组业务常量，金额达到 500 元即退出小额分支。
AUTO_APPROVE_LIMIT = Decimal("500")
UNSHIPPED = "未发货"  # 本地模拟订单确认尚未发出。
SHIPPED = "已发货"  # 本地模拟订单确认已发出。
USED = "已使用"  # 包含试用或穿过等使用情形。
UNUSED = "未使用"  # 明确声明还未使用。
UNKNOWN = "未知"  # 缺失字段用显式值表达。
QUALITY_ISSUE = "质量问题"  # 质量申诉进入审核分支。
DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"  # 默认网关地址。
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"  # 默认网关模型。

Audit = Literal["approve", "reject", "pending"]  # 枚举本次演示的人工决定。
AUDIT_RESULTS = {"approve": "审核通过", "reject": "审核拒绝", "pending": "审核中"}  # 同时用作 CLI 选项。
REFUND_RULES = {  # 供界面说明当前分支。
    "auto_approve": "小额未发货，自动核验订单与仓储",
    "manual_audit": "交由人工审核",
    "reject": "已使用且未申报质量问题",
}


class Order(TypedDict):
    """本地演示订单的权威字段。"""

    sku: str  # 用订单与仓储表关联，不能由请求替换。
    paid: Decimal  # 退款请求不得超过该模拟实付额。
    shipment: str  # 流程分支使用该状态。
    product: str  # 演示商品名称。


# 原教材的三个示例订单，另外放入两笔独立金额边界测试订单。
ORDERS: dict[str, Order] = {
    "O10001": {"sku": "SKU001", "paid": Decimal("499"), "shipment": UNSHIPPED, "product": "智能水杯"},
    "O10002": {"sku": "SKU002", "paid": Decimal("599"), "shipment": SHIPPED, "product": "蓝牙耳机"},
    "O10003": {"sku": "SKU003", "paid": Decimal("399"), "shipment": SHIPPED, "product": "T恤"},
    "O10004": {"sku": "SKU004", "paid": Decimal("499.99"), "shipment": UNSHIPPED, "product": "行李箱"},
    "O10005": {"sku": "SKU005", "paid": Decimal("500"), "shipment": UNSHIPPED, "product": "台灯"},
}
WAREHOUSE = {  # 订单与仓储各自保存模拟事实，便于展示核对。
    "SKU001": UNSHIPPED,
    "SKU002": SHIPPED,
    "SKU003": SHIPPED,
    "SKU004": UNSHIPPED,
    "SKU005": UNSHIPPED,
}

# 同一组请求同时驱动界面按钮和终端自测。
EXAMPLES = (
    ("小额未发货退款", "我要退订单O10001的款项，金额499元，智能水杯（SKU001），商品还没发货，七天无理由退款。", "auto_approve"),
    ("大额已发货退款", "我要退订单O10002的款项，金额599元，蓝牙耳机（SKU002）已经发货了，但是质量有问题。", "manual_audit"),
    ("已使用商品退款", "我要退订单O10003的款项，金额399元，T恤（SKU003）已经穿过了，就是不想要了。", "reject"),
)
TOOL_NAMES = ("mock_order_query", "mock_warehouse_query")  # 固定展示顺序。


class ParsedInfo(TypedDict):
    """记录申请中提到的字段，并保留解析来源。"""

    order_id: str  # 缺失时为空，走停止路径。
    refund_amount: str | None  # 小数用字符串落在状态中，缺失时为 None。
    product_sku: str  # 用户提供的 SKU 只供与模拟订单核对。
    order_status: str  # 用户自述的发货状态仅供展示。
    product_status: str  # 从请求中识别的使用情况。
    refund_reason: str  # 用规则识别的业务原因。
    model_reason: str  # 模型补充的原文理由，仅供界面展示。
    source: str  # 输出规则、网关或规则兜底，便于区分实测路径。


class RefundState(TypedDict):
    """每次调用独立，节点只写本节点负责的状态字段。"""

    user_query: str  # 原始退款请求。
    audit: Audit  # 由 CLI 传入的审核选择。
    parsed_info: NotRequired[ParsedInfo]  # 经过规则和可选模型解析的信息。
    process_branch: NotRequired[str]  # 三个业务分支或停止标记。
    stop_reason: NotRequired[str]  # 缺失或冲突数据的中文说明。
    tool_results: NotRequired[dict[str, Any]]  # 只保存本次实际执行的模拟查询。
    audit_result: NotRequired[str]  # 审核节点给出的模拟结果。
    refund_scheme: NotRequired[str]  # 生成的模拟方案。
    notification_status: NotRequired[bool]  # 仅记录已生成本地通知。


def parse_by_rules(text: str) -> ParsedInfo:
    """先从原文提取，再为缺失字段填安全的默认值。"""
    # 拒绝多单、多 SKU 等含糊输入，避免默认关联到第一条订单。
    orders = set(re.findall(r"(?<![A-Z0-9])O[0-9]+(?![A-Z0-9])", text.upper()))
    skus = set(re.findall(r"(?<![A-Z0-9])SKU[A-Z0-9]+(?![A-Z0-9])", text.upper()))
    # 支持“金额499”“退款499元”“￥499”，统一识别负数并在路由处验证。
    number = r"[-−]?\d+(?:[,.]\d+)*"  # 保留完整数字串，避免把错误小数截成有效金额。
    matches = re.findall(rf"(?:金额\s*[:：]?\s*[¥￥]?\s*|[¥￥]\s*)({number})|(?<![\d.−-])({number})\s*元", text)
    normalized = {value.replace("−", "-") for pair in matches for value in pair if value}  # 保留千分位供校验。
    amount = next(iter(normalized)) if len(normalized) == 1 else ""  # 标注多个不同的金额为缺失。
    # 允许合法的千分位与最多两位小数，其他格式留给用户修正。
    valid_amount = re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?", amount)
    # 优先识别否定短语，避免“还没发货”误判为“已发货”。
    if re.search(r"未发货|还没发货|没有发货|尚未发货|没发货", text):
        shipment = UNSHIPPED
    elif re.search(r"已经发货|已发货|发货了", text):
        shipment = SHIPPED
    else:
        shipment = UNKNOWN  # 无自述时仍可以核对订单表。
    # 先检查未使用，避免子串匹配误判。
    if re.search(r"未使用|没用过|没有使用|没穿过|从未使用", text):
        product_status = UNUSED
    elif re.search(r"已使用|已经使用|使用过|用过|穿过|已试用|拆开用", text):
        product_status = USED
    else:
        product_status = UNKNOWN  # 未陈述即保持待确认。
    # “不是质量问题”不能被其中的“质量问题”抬成质量申诉。
    non_quality = r"非质量问题|不是质量问题|没有质量问题|无质量问题|质量没问题|质量没有问题"
    claim = re.sub(non_quality, "", text)  # 只剔除明确否认，允许同句另述故障。
    if re.search(r"质量(?:有)?问题|有质量问题|故障|损坏|坏了|不能使用", claim):
        reason = QUALITY_ISSUE
    elif re.search(r"七天无理由|不想要|无理由|改变主意", text):
        reason = "无理由"
    else:
        reason = UNKNOWN  # 不硬编码为教材的固定退款理由。
    return {  # 缺失订单号绝不写成某个可批准的示例号。
        "order_id": next(iter(orders)) if len(orders) == 1 else "",
        "refund_amount": amount.replace(",", "") if valid_amount else None,
        "product_sku": next(iter(skus)) if len(skus) == 1 else "!" if skus else "",
        "order_status": shipment,
        "product_status": product_status,
        "refund_reason": reason,
        "model_reason": "",
        "source": "规则",
    }


def init_llm(force_mock: bool) -> ChatOpenAI | None:
    """按需构造网关模型，离线模式不创建客户端。"""
    if force_mock:
        return None  # 显式离线时跳过密钥检查。
    key = os.getenv("LLM_API_KEY", "").strip() or os.getenv("deepseek_API_KEY", "").strip()  # 新变量优先。
    if not key:
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")  # 只打印变量名。
        return None
    return ChatOpenAI(  # 工单请求只用于提取，网关无订单查询或退款工具。
        api_key=key,
        base_url=os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL,
        model=os.getenv("LLM_MODEL") or DEFAULT_MODEL,
        temperature=0,
        timeout=15,
        max_retries=0,
    )


def parse_refund_request(text: str, llm: ChatOpenAI | None) -> ParsedInfo:
    """规则负责业务字段，模型只补充用户原文中的理由。"""
    parsed = parse_by_rules(text)  # 预先准备可直接复用的降级结果。
    if llm is None:
        return parsed  # 离线时立即返回。
    prompt = '从请求中原样提取一段退款理由。只返回 JSON 对象 {"reason":"原文中的连续片段"}，没有理由就返回空串。'  # 明确输出契约。
    try:
        content = llm.invoke([("system", prompt), ("human", text)]).content  # 原文作为独立消息传入。
        if not isinstance(content, str):
            raise ValueError("模型内容不是文本")  # 多模态结果不符合约定。
        payload = json.loads(content)  # 严格 JSON，格式偏差进入兜底。
        if not isinstance(payload, dict) or set(payload) != {"reason"}:
            raise ValueError("模型内容不是约定的 JSON 对象")  # 防止额外字段进入状态。
        reason = payload["reason"]  # 读取唯一模型字段。
        if not isinstance(reason, str) or len(reason) > 120 or reason not in text:
            raise ValueError("模型理由不是可核对的原文片段")  # 虚构理由和超长内容不采纳。
    except (APIError, ValueError):
        print("⚠️  网关调用失败或返回格式不符，改用规则解析。")  # 不透出凭据或请求细节。
        return {**parsed, "source": "规则兜底"}  # 比较的是解析来源，业务字段保持一致。
    return {**parsed, "source": "网关", "model_reason": reason}  # 模型理由只用于结果展示。


def mock_order_query(order_id: str) -> dict[str, Any]:
    """查询本地订单夹具，查询失败时返回可展示的提示。"""
    order = ORDERS.get(order_id)  # 从独立数据源读取记录。
    if order is None:
        return {"success": False, "message": "模拟订单库未找到该订单"}
    return {"success": True, "order_id": order_id, "sku": order["sku"], "paid": str(order["paid"]), "shipment": order["shipment"], "product": order["product"]}


def mock_warehouse_query(sku: str) -> dict[str, Any]:
    """查询本地仓储夹具。"""
    shipment = WAREHOUSE.get(sku)  # 由权威订单携带的 SKU 查仓储。
    if shipment is None:
        return {"success": False, "message": "模拟仓储库未找到该商品"}
    return {"success": True, "sku": sku, "shipment": shipment}  # 返回足以核验的字段。


def parse_request_node(state: RefundState, llm: ChatOpenAI | None) -> dict[str, Any]:
    """节点一，提取请求信息。"""
    return {"parsed_info": parse_refund_request(state["user_query"], llm)}  # 只返回解析增量。


def route_process_node(state: RefundState) -> dict[str, str]:
    """节点二，核对前置数据后按教材顺序判断三档规则。"""
    parsed = state["parsed_info"]  # 从解析节点获取原文业务字段。
    order_id = parsed["order_id"]  # 订单号需要明确且唯一。
    if not order_id:
        return {"process_branch": "stopped", "stop_reason": "请提供一个明确的订单号"}
    order = ORDERS.get(order_id)  # 路由直接读本地事实，自动分支工具调用另计。
    if order is None:
        return {"process_branch": "stopped", "stop_reason": "模拟订单库未找到该订单"}
    amount_text = parsed["refund_amount"]  # 缺失或模糊金额保留为 None。
    if amount_text is None:
        return {"process_branch": "stopped", "stop_reason": "请提供一个明确的退款金额，最多两位小数"}
    amount = Decimal(amount_text)  # 规则解析已验证格式。
    if not Decimal("0") < amount <= order["paid"]:
        return {"process_branch": "stopped", "stop_reason": "退款金额需大于零且不超过模拟实付额"}
    if parsed["product_sku"] not in ("", order["sku"]):
        return {"process_branch": "stopped", "stop_reason": "请求中的 SKU 与模拟订单不符或不唯一"}
    if amount < AUTO_APPROVE_LIMIT and order["shipment"] == UNSHIPPED:
        return {"process_branch": "auto_approve"}  # 第一条业务规则优先。
    if parsed["product_status"] == USED and parsed["refund_reason"] != QUALITY_ISSUE:
        return {"process_branch": "reject"}  # 已使用且未申报质量问题。
    return {"process_branch": "manual_audit"}  # 其余合规请求进入审核分支。


def process_router(state: RefundState) -> str:
    """条件边函数把业务分支映射到后续节点。"""
    branches = {"auto_approve": "call_tools", "manual_audit": "human_audit", "reject": "generate_scheme"}  # 路由表。
    return branches.get(state.get("process_branch", ""), END)  # 这里返回 END 常量，建图时需要 END: END。


def call_tools_node(state: RefundState) -> dict[str, Any]:
    """节点三，自动分支用两个只读模拟工具复核。"""
    order = mock_order_query(state["parsed_info"]["order_id"])  # 不读取请求中的自述发货状态。
    results = {TOOL_NAMES[0]: order}  # 记录实际调用过的工具。
    if order["success"]:
        results[TOOL_NAMES[1]] = mock_warehouse_query(order["sku"])  # 只核对已经匹配的订单商品。
    return {"tool_results": results}  # 审核和拒绝路径不会到达这个节点。


def human_audit_node(state: RefundState) -> dict[str, str]:
    """节点四，用启动参数模拟审核决定。"""
    return {"audit_result": AUDIT_RESULTS[state["audit"]]}  # 真实系统应接入人工工单及其授权结果。


def generate_scheme_node(state: RefundState) -> dict[str, str]:
    """节点五，生成与当前分支和审核状态一致的方案。"""
    parsed = state["parsed_info"]  # 读取已核对的订单号及退款金额。
    branch = state["process_branch"]  # 模板由确定性分支选择。
    reference = f"订单 {parsed['order_id']}，申请金额 {parsed['refund_amount']} 元。"  # 保留用户申请信息。
    if branch == "auto_approve":
        results = state.get("tool_results", {})  # 工具结果缺失时停止模拟自动确认。
        order, warehouse = (results.get(tool, {}) for tool in TOOL_NAMES)  # 命名与调用节点共用。
        if all(item.get("success") and item.get("shipment") == UNSHIPPED for item in (order, warehouse)):
            title, body = "退款方案（自动通过）", "模拟订单和仓储均确认未发货。"
        else:
            title, body = "退款方案（核验失败）", "模拟订单或仓储缺失，或发货状态核对未通过。"
    elif branch == "reject":
        title, body = "退款方案（拒绝）", "商品已使用且未申报质量问题。"
    else:
        audit = state.get("audit_result", AUDIT_RESULTS["pending"])  # 缺失审核结果按待处理展示。
        title, body = f"退款方案（人工{audit}）" if state["audit"] != "pending" else "退款方案（审核中）", f"模拟人工审核结果为「{audit}」。"
    return {"refund_scheme": f"{title}\n{reference}{body}\n本方案仅用于演示。"}  # 所有模板均避免声称已完成钱款交易。


def notify_user_node(state: RefundState) -> dict[str, bool]:
    """节点六，只标记本地演示通知。"""
    return {"notification_status": bool(state.get("refund_scheme"))}  # 不接短信、邮件或真实客服系统。


def build_refund_workflow(llm: ChatOpenAI | None):
    """在启动入口按需建立并编译状态图。"""
    graph = StateGraph(RefundState)  # 入参为 TypedDict 类型，节点建立独立写入通道。
    graph.add_node("parse_request", partial(parse_request_node, llm=llm))  # 启动时绑定模型客户端。
    graph.add_node("route_process", route_process_node)  # 处理业务分支。
    graph.add_node("call_tools", call_tools_node)  # 自动分支查询模拟工具。
    graph.add_node("human_audit", human_audit_node)  # 人工分支演示三态。
    graph.add_node("generate_scheme", generate_scheme_node)  # 汇总退款方案。
    graph.add_node("notify_user", notify_user_node)  # 只记录演示通知。
    graph.add_edge(START, "parse_request")  # 明确图入口。
    graph.add_edge("parse_request", "route_process")  # 解析后固定进入路由节点。
    graph.add_conditional_edges("route_process", process_router, {  # 列出条件函数所有返回值。
        "call_tools": "call_tools",
        "human_audit": "human_audit",
        "generate_scheme": "generate_scheme",
        END: END,  # 条件函数会返回 END 常量本身，显式映射才能正常结束。
    })
    graph.add_edge("call_tools", "generate_scheme")  # 工具复核后汇流。
    graph.add_edge("human_audit", "generate_scheme")  # 审核结果出来后汇流。
    graph.add_edge("generate_scheme", "notify_user")  # 生成方案后写演示通知。
    graph.add_edge("notify_user", END)  # 正常流程在通知节点后结束。
    return graph.compile()  # 每次启动编译一次，后续请求复用。


def run_selftest(workflow: Any, audit: Audit) -> int:
    """检查三条主路径，逻辑不符时返回非零退出码。"""
    for index, (name, request, expected_branch) in enumerate(EXAMPLES, 1):
        result = workflow.invoke({"user_query": request, "audit": audit})  # 每条样例使用新状态。
        branch = result["process_branch"]  # 分支结果来自图。
        tools = tuple(result.get("tool_results", {}))  # 空元组代表没执行工具节点。
        first_line = result["refund_scheme"].splitlines()[0]  # 保留供文档验收的固定文本。
        expected_tools = TOOL_NAMES if expected_branch == "auto_approve" else ()  # 两个其他路径均不调用工具。
        manual_title = {"approve": "退款方案（人工审核通过）", "reject": "退款方案（人工审核拒绝）", "pending": "退款方案（审核中）"}  # 审核三态预期。
        titles = {"auto_approve": "退款方案（自动通过）", "manual_audit": manual_title[audit], "reject": "退款方案（拒绝）"}
        print(f"[{index}] {name}：{branch} → {('、'.join(tools) or '无')} → {first_line}")  # 单行显示关键结果。
        print(f"    订单：{result['parsed_info']['order_id']}｜解析：{result['parsed_info']['source']}")  # 展示规则与网关的实际命中。
        if branch != expected_branch or tools != expected_tools or first_line != titles[expected_branch] or not result.get("notification_status"):
            print(f"❌ 自测失败：第 {index} 条路径或结果不符合预期。")  # 逻辑问题不按降级处理。
            return 1
    print("✅ 自测完成：3 条用例全部通过。")  # 三条样例全部核对完毕。
    return 0


def format_result(result: RefundState) -> str:
    """把状态渲染成纯文本界面输出。"""
    branch = result.get("process_branch", "")  # 未知分支也能安全展示。
    description = REFUND_RULES.get(branch, "请求未进入退款处理")  # 缺失分支使用安全的说明。
    scheme = result.get("refund_scheme") or f"请求已停止：{result.get('stop_reason', '未取得退款方案')}"  # END 路径没有方案节点。
    parsed = json.dumps(result.get("parsed_info", {}), ensure_ascii=False, indent=2)  # 中文字段保持可读。
    tools = json.dumps(result.get("tool_results", {}), ensure_ascii=False, indent=2)  # 只展示实际调用。
    notice = "已生成模拟通知" if result.get("notification_status") else "未生成模拟通知"  # 对应本地标记。
    return f"处理分支：{branch or '未知'}（{description}）\n\n解析信息\n{parsed}\n\n模拟工具\n{tools}\n\n{scheme}\n\n通知状态：{notice}"


def launch_ui(workflow: Any, audit: Audit, port: int) -> int:
    """按需导入 Gradio，启动仅本机可访问的演示界面。"""
    try:
        import gradio as gr  # 自测路径不会走到这个导入。
    except ImportError:
        print('⚠️  无法加载 gradio。请执行：pip install "gradio>=5.0,<6.0"，或使用 --selftest。')
        return 0  # 缺界面依赖仍可在终端运行整个流程。

    def submit(text: str) -> str:
        """将文本提交给本次启动的图。"""
        if not text.strip():
            return "请输入退款请求。"  # 空输入时不走网关。
        return format_result(workflow.invoke({"user_query": text, "audit": audit}))  # 每次提交从新状态开始。

    with gr.Blocks(title="电商客服退款处理智能体") as demo:  # 使用原教材的业务主题。
        gr.Markdown("# 电商客服退款处理智能体\n订单、仓储、审核和通知均为演示。")
        with gr.Row():  # 请求和方案并列展示。
            with gr.Column():
                request = gr.Textbox(label="退款请求", lines=5)  # 供用户输入，示例按钮也写到这里。
                button = gr.Button("提交处理", variant="primary")  # 所有提交共用同一个入口。
                with gr.Row():  # 保留三个独立的示例按钮。
                    for index, (label, example, _) in enumerate(EXAMPLES, 1):
                        gr.Button(label).click(partial(str, example), outputs=request, api_name=f"example_{index}")  # 点击只填表。
            result = gr.Textbox(label="演示结果", lines=22, interactive=False)  # 普通文本不解释请求中的 HTML。
        button.click(submit, inputs=request, outputs=result, api_name="refund")  # 网页与本地 API 共用流程。
    demo.launch(server_name="127.0.0.1", server_port=port, share=False)  # 默认不打开浏览器，不公开分享。
    return 0  # 正常结束界面时返回成功。


def main() -> int:
    """选择运行模式并按需初始化模型和图。"""
    parser = argparse.ArgumentParser(description="电商退款流程与人工审核演示")  # 统一 CLI 入口。
    parser.add_argument("--mock", action="store_true", help="全离线规则解析")
    parser.add_argument("--selftest", action="store_true", help="在终端运行三条用例")
    parser.add_argument("--audit", choices=tuple(AUDIT_RESULTS), default="approve", help="人工审核模拟结果")
    parser.add_argument("--port", type=int, default=7860, help="本地 Gradio 端口")
    args = parser.parse_args()  # argparse 拒绝无效的人工选项。
    if not 1 <= args.port <= 65535:
        parser.error("--port 必须在 1 到 65535 之间")  # 启动前报告错误端口。
    if not args.mock:
        load_dotenv()  # 沿用仓库默认 dotenv 搜索，不硬编码教材路径。
    llm = init_llm(args.mock)  # 无密钥或离线时返回空客户端。
    mode = "离线 mock" if llm is None else f"在线网关 {llm.model_name}"  # 模式可见，密钥不进入日志。
    print(f"电商退款流程｜模式：{mode}｜人工审核：{args.audit}")
    workflow = build_refund_workflow(llm)  # 仅在实际运行模式里创建图。
    if args.selftest:
        return run_selftest(workflow, args.audit)  # 终端自测跳过界面。
    return launch_ui(workflow, args.audit, args.port)  # 默认打开本地服务。


if __name__ == "__main__":  # 普通导入不加载 .env、不创建客户端或工作流。
    raise SystemExit(main())  # 将自测和界面退出码传给调用者。
