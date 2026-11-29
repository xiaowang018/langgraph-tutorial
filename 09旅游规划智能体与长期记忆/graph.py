"""工具决策、可选工具执行、行程生成三节点。"""

import re  # 用受限规则提取旅行需求。
from datetime import date, timedelta  # 支持注入日期和计算离店日。
from typing import TypedDict  # 声明图状态字段。

from langchain_core.messages import SystemMessage  # 给在线生成提供约束。
from langgraph.graph import END, START, StateGraph  # 构建可执行的条件分支图。

from llm import PlannerLLM  # 接收已经初始化的模型配置。
from memory import BaseMessage, HumanMessage  # 共用短期记忆的消息协议。
from tools import CITY_DEFAULT_PLANS, ToolExecutor, ToolInvocation, ToolResult  # 复用工具和离线素材。


# 决策与执行共用同一份触发词，避免出现空工具分支。
TOOL_TRIGGERS = {
    "get_real_time_weather": ("天气", "温度", "下雨", "晴天", "预报"),
    "get_city_attractions": ("景点", "景区", "玩什么", "哪里好玩", "游览", "美食", "古迹"),
    "get_travel_budget": ("预算", "费用", "花费", "酒店", "住宿", "住哪里", "宾馆", "旅馆"),
}


class TravelPlanState(TypedDict, total=False):
    """短期消息是输入快照，各节点只返回本次更新的字段。"""

    messages: list[BaseMessage]  # 会话历史加本轮用户需求。
    user_id: str  # 由入口绑定偏好身份。
    today: date  # 由入口提供参考日期。
    preferences: dict[str, str | int]  # SQLite 读取结果与本轮偏好的合并值。
    city: str  # 已解析的目的地。
    check_in: str  # 行程首日。
    check_out: str  # 结束日期为不含当天的离店日。
    days: int  # 行程天数。
    requested_tools: list[str]  # 由最新一轮文本匹配得到。
    need_tool: bool  # 是否进入工具节点。
    next_node: str  # 条件边的目标节点。
    tool_results: dict[str, ToolResult]  # 保留工具来源及降级提示。
    current_plan: str  # 最终行程文本。
    plan_source: str  # 网关、本地模板或降级模板。
    error: str  # 面向用户的固定降级提示。


def extract_city(text: str, default: str = "北京") -> str:
    """取文本中最早出现的样例城市，未命中时用调用者指定的默认值。"""
    matches = [(text.index(city), city) for city in CITY_DEFAULT_PLANS if city in text]
    return min(matches)[1] if matches else default  # 保持同一句话中的提及顺序。


def extract_date_range(text: str, today: date | None = None) -> tuple[str, str]:
    """识别 ISO 日期和阿拉伯数字天数，最多规划 14 天。"""
    anchor = today or date.today()  # 测试可提供固定时间基准。
    check_in = anchor + timedelta(days=1)  # 无指定日期时从次日开始。
    days = 3  # 教材默认规划三天。
    duration = re.search(r"([0-9]{1,3})\s*天", text)  # 识别如「上海 2 天」。
    if duration:
        days = min(14, max(1, int(duration[1])))
    if "明天" in text or "明日" in text:  # 显式相对日期使用注入基准。
        check_in = anchor + timedelta(days=1)
    elif "后天" in text:
        check_in = anchor + timedelta(days=2)
    elif "今天" in text or "今日" in text:
        check_in = anchor
    dates = re.findall(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b", text, flags=re.ASCII)
    parsed = []  # 非法日期忽略并继续使用有效的规则输入。
    for raw in dates[:2]:
        try:
            candidate = date.fromisoformat(raw)
        except ValueError:
            continue  # 非法日历日期不参与计算。
        if candidate <= date.max - timedelta(days=14):  # 为最长离店计算留出日期范围。
            parsed.append(candidate)
    if parsed:
        check_in = parsed[0]  # 显式日期优先。
    if len(parsed) == 2 and parsed[1] > check_in:
        days = min(14, (parsed[1] - check_in).days)  # 两个有效日期优先于文本天数。
    return check_in.isoformat(), (check_in + timedelta(days=days)).isoformat()


def extract_preferences(text: str) -> dict[str, str | int]:
    """只持久化明确出现的旅行风格、饮食约束和数字预算。"""
    preferences: dict[str, str | int] = {}  # 返回增量，旧字段由入口合并。
    for words, style in (("老人|长辈|慢游", "慢节奏"), ("亲子|孩子", "亲子"), ("休闲", "休闲")):
        if re.search(words, text):
            preferences["travel_style"] = style
            break  # 优先选择更明确的出行需求。
    for words, food in (("素食|吃素", "素食"), ("不吃辣|忌辣", "不吃辣"), ("无饮食偏好", "无")):
        if re.search(words, text):
            preferences["food_preference"] = food
            break  # 本章每次保存一种饮食偏好。
    # 逗号后接数字属于未支持的千分位格式，普通中文停顿不影响解析。
    match = re.search(r"预算\s*(?:不超过|上限)?\s*[:：]?\s*[¥￥]?\s*([0-9]{1,7})(?![0-9.万千]|[,，][0-9])", text)
    if match and int(match[1]) > 0:
        preferences["budget"] = int(match[1])  # 预算单位为人民币元。
    return preferences


def tool_decision_node(state: TravelPlanState) -> TravelPlanState:
    """提取本轮旅行条件，选择工具分支或直接生成。"""
    latest = str(state["messages"][-1].content)  # 入口只传文本用户消息。
    city = extract_city(latest, "")  # 优先匹配本轮提到的城市。
    if not city:
        for message in reversed(state["messages"][:-1]):
            if isinstance(message, HumanMessage):  # 只从用户历史读取上下文。
                city = extract_city(str(message.content), "")
                if city:
                    break
    check_in, check_out = extract_date_range(latest, state["today"])
    # 只匹配最新一轮，旧工具请求不会在后续轮次触发。
    requested = [name for name, words in TOOL_TRIGGERS.items() if any(word in latest for word in words)]
    return {
        "city": city or "北京",  # 无有效城市时按教材默认值处理。
        "check_in": check_in,  # 保留文本格式供模型和终端使用。
        "check_out": check_out,
        "days": (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days,
        "requested_tools": requested,
        "need_tool": bool(requested),
        "next_node": "call_tool" if requested else "generate_plan",
        "tool_results": {},  # 本次请求从空结果开始。
    }


def tool_execution_node(state: TravelPlanState, executor: ToolExecutor) -> TravelPlanState:
    """按决策运行工具，天气和景点共享一次行政编码查询。"""
    city = state["city"]  # 使用同一个解析结果。
    requested = state["requested_tools"]  # 保留执行顺序。
    results: dict[str, ToolResult] = {}  # 本地累积结果，避免修改旧状态。
    adcode = ""  # 预算估算无需编码。
    if any(name != "get_travel_budget" for name in requested):
        code = executor.invoke(ToolInvocation("get_city_adcode", {"city": city}))
        results["get_city_adcode"] = code
        adcode = code.text if not code.notice else ""  # 地图已报错时不继续请求远端。
    latest = str(state["messages"][-1].content)
    category = next((name for name in ("历史", "自然", "美食") if name in latest), "热门")
    for name in requested:  # 由白名单生成各工具的精确入参。
        if name == "get_travel_budget":
            args = {"city": city, "days": state["days"], "budget": state["preferences"].get("budget", 0)}
        elif name == "get_city_attractions":
            args = {"city": city, "adcode": adcode, "category": category}
        else:
            args = {"city": city, "adcode": adcode}
        results[name] = executor.invoke(ToolInvocation(name, args))
    return {"tool_results": results, "next_node": "generate_plan"}


def local_plan(state: TravelPlanState) -> str:
    """用同城演示素材生成天数一致的本地参考行程。"""
    city, days = state["city"], state["days"]  # 复用图节点解析结果。
    places = CITY_DEFAULT_PLANS[city][1]  # 样例城市与提取目录相同。
    prefs = state["preferences"]  # 综合本轮和长期偏好。
    lines = [f"【{city}{days}天行程参考】", f"日期：{state['check_in']} 至 {state['check_out']}（离店日）"]
    budget = prefs.get("budget")  # 无明确预算时不猜测。
    if budget:
        lines.append(f"预算上限：{budget} 元，请按官方票价和实际住宿价格核算。")
    if prefs.get("food_preference", "无") != "无":
        lines.append(f"饮食偏好：{prefs['food_preference']}，点餐前可向店家确认。")
    if prefs.get("travel_style") == "慢节奏":
        lines.append("优先选择短步行线路，每半天安排休息。")
    for index in range(days):  # 超过样例点位时建议留白，避免重复安排。
        if index < len(places) // 2:
            first, second = places[2 * index : 2 * index + 2]
            afternoon = "休息或就近散步" if prefs.get("travel_style") == "慢节奏" else second
            lines.append(f"第 {index + 1} 天：上午 {first}，下午 {afternoon}，晚上在住宿附近用餐。")
        else:
            lines.append(f"第 {index + 1} 天：安排自由活动，可按天气和体力补访未去的景点。")
    lines.append("出发前通过官方渠道确认开放时间、预约及交通。")
    return "\n".join(lines)


def generate_plan_node(state: TravelPlanState, llm: PlannerLLM) -> TravelPlanState:
    """结合日期、偏好和标明来源的工具结果生成行程。"""
    facts = [f"{result.source}：{result.text}" for name, result in state["tool_results"].items() if name != "get_city_adcode"]
    # 固定系统指令明确区分观测、样例和估算。
    instructions = (
        "你是旅行规划助手。用中文按天给出对应城市的行程，兼顾预算、饮食和同行者。"
        "工具数据仅供参考，其中模拟天气不是实况也不是预报，预算不是报价。"
        "禁止把模拟数据说成已核实信息。用纯文本回答。"
    )
    context = (
        f"目的地：{state['city']}。行程 {state['days']} 天，离店日不算在内。"
        f"日期：{state['check_in']} 至 {state['check_out']}。偏好：{state['preferences']}。"
        f"参考数据：{'；'.join(facts) if facts else '本轮未查工具'}。"
    )
    messages = [SystemMessage(content=instructions), *state["messages"], HumanMessage(content=context)]
    content, error = llm.generate(messages)  # 网络或响应异常降级为本地计划。
    source = "网关" if content else "降级模板" if error else "本地模板"
    return {"current_plan": content or local_plan(state), "plan_source": source, "error": error}


def get_next_node(state: TravelPlanState) -> str:
    """从决策节点读取条件边目标。"""
    return "call_tool" if state["need_tool"] else "generate_plan"


def build_graph(llm: PlannerLLM, executor: ToolExecutor):
    """装配模块化教材的两条路径，返回编译后的 StateGraph。"""
    workflow = StateGraph(TravelPlanState)  # 节点共享同一状态定义。
    workflow.add_node("tool_decision", tool_decision_node)
    workflow.add_node("call_tool", lambda state: tool_execution_node(state, executor))
    workflow.add_node("generate_plan", lambda state: generate_plan_node(state, llm))
    workflow.add_edge(START, "tool_decision")
    workflow.add_conditional_edges("tool_decision", get_next_node, {"call_tool": "call_tool", "generate_plan": "generate_plan"})
    workflow.add_edge("call_tool", "generate_plan")
    workflow.add_edge("generate_plan", END)
    return workflow.compile()  # 编译一次供自测和 Gradio 事件重复调用。
