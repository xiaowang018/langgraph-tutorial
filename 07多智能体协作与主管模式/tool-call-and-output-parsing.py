"""
tool-call-and-output-parsing.py — 工具调用协议与输出解析（第 07 章 · 案例四）

改造自 LangGraph-Dev-AI-Agent-Code/第8章/Intelligent_tool_invocation_and_output_parsing.py。

图结构（工具三步串行）：
    START → tool_call_parser → tool_execution → output_parser → END

这个案例把「让模型决定调哪个工具」拆成三段，每一段都可以单独验证：
    1. tool_call_parser  让模型输出 JSON：{"tool_name": ..., "tool_input": ...}
    2. tool_execution    按名字查工具注册表，真正调用 BaseTool.invoke
    3. output_parser     解析工具返回的 JSON，转成用户能读的一句话

BaseTool 契约（当前 langchain-core 1.8）：
    name         工具名，模型和注册表靠它对齐
    description  给模型看的用途说明
    args_schema  pydantic 模型，声明入参结构（有它才能按字段传参）
    _run(...)    真正的执行逻辑，返回字符串（通常是自己 json.dumps 的结果）

运行：
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\tool-call-and-output-parsing.py"
    .venv\\Scripts\\python.exe "07多智能体协作与主管模式\\tool-call-and-output-parsing.py" --mock

环境变量（项目根目录 .env）：
    LLM_API_KEY 或 deepseek_API_KEY、LLM_BASE_URL、LLM_MODEL
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock
import json  # 工具输出序列化 / 解析
import os  # 环境变量
import re  # 清理代码块标记、抽引号内文本
import sys  # 退出码
from typing import Annotated, Any, NotRequired, TypedDict  # 状态字段类型

import operator  # messages 通道的 add 归约
from dotenv import load_dotenv  # 加载 .env
from langchain_core.exceptions import OutputParserException  # JsonOutputParser 的解析异常
from langchain_core.messages import AIMessage, BaseMessage  # 消息类型
from langchain_core.output_parsers import JsonOutputParser  # 把字符串解析成 dict
from langchain_core.tools import BaseTool  # 工具基类
from langchain_openai import ChatOpenAI  # OpenAI 兼容客户端
from langgraph.graph import END, StateGraph  # 状态图构建器 + 终止常量
from pydantic import BaseModel, Field  # pydantic v2：声明工具入参

# ============================================================
# 2. 环境变量与惰性模型
# ============================================================
load_dotenv()

DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"

MOCK_MODE = False  # 离线开关
_LLM = None  # 惰性单例：解析节点第一次需要时才创建


def resolve_llm_settings() -> dict:
    """LLM_API_KEY 优先，回退 deepseek_API_KEY。"""
    return {
        "api_key": os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY"),
        "base_url": os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),
        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),
    }


def get_llm() -> ChatOpenAI:
    """第一次解析工具调用时才创建客户端，之后复用。"""
    global _LLM
    if _LLM is None:
        settings = resolve_llm_settings()
        _LLM = ChatOpenAI(
            model=settings["model"],
            api_key=settings["api_key"],
            base_url=settings["base_url"],
            temperature=0.0,  # 工具调用要的是格式稳定，不是创意
        )
    return _LLM


# ============================================================
# 3. 工具入参结构（pydantic v2，BaseTool.args_schema 要求）
# ============================================================
class WeatherInput(BaseModel):
    """天气工具入参：一个城市名。"""

    city: str = Field(description="城市名称，例如 上海")


class TranslationInput(BaseModel):
    """翻译工具入参：一个 JSON 字符串（text + target_language）。"""

    input_json: str = Field(description="包含 text 和 target_language 的 JSON 字符串")


# ============================================================
# 4. 两个工具（BaseTool 子类）
# ============================================================
class WeatherTool(BaseTool):
    """天气查询工具（模拟数据，接口形态与真实工具一致）。"""

    name: str = "WeatherTool"  # 工具名，模型输出必须与它一致
    description: str = "查询指定城市的天气信息，输入为城市名称，输出为包含温度、天气状况、风力的JSON数据"
    args_schema: type[BaseModel] = WeatherInput  # 声明入参结构

    def _run(self, city: str) -> str:
        """执行天气查询，返回 JSON 字符串。"""
        mock_weather = {
            "北京": {"temperature": "5℃", "condition": "晴", "wind": "3级"},
            "上海": {"temperature": "8℃", "condition": "多云", "wind": "2级"},
            "广州": {"temperature": "15℃", "condition": "小雨", "wind": "4级"},
            "深圳": {"temperature": "16℃", "condition": "阴", "wind": "3级"},
        }
        weather_data = mock_weather.get(city, {"error": f"未找到{city}的天气信息"})
        return json.dumps(weather_data, ensure_ascii=False)  # 工具统一返回 JSON 文本


class TranslationTool(BaseTool):
    """翻译工具（模拟词表）：入参是一个 JSON 字符串。"""

    name: str = "TranslationTool"
    description: str = "翻译文本，输入为包含text和target_language的JSON字符串，输出为翻译结果"
    args_schema: type[BaseModel] = TranslationInput

    def _run(self, input_json: str) -> str:
        """解析 JSON 入参并翻译，失败也要返回结构化错误。"""
        try:
            input_data = json.loads(input_json)  # 入参本身是一段 JSON 文本
        except json.JSONDecodeError:
            return json.dumps({"error": "输入格式错误，需要JSON字符串"}, ensure_ascii=False)
        text = input_data.get("text", "")  # 待翻译文本
        target_lang = input_data.get("target_language", "en")  # 目标语言代码
        mock_translations = {
            "你好": {"en": "Hello", "fr": "Bonjour", "ja": "こんにちは"},
            "谢谢": {"en": "Thank you", "fr": "Merci", "ja": "ありがとう"},
            "再见": {"en": "Goodbye", "fr": "Au revoir", "ja": "さようなら"},
        }
        result = {
            "original_text": text,
            "target_language": target_lang,
            "translated_text": mock_translations.get(text, {}).get(target_lang, "无法翻译"),
        }
        return json.dumps(result, ensure_ascii=False)


# 工具注册表：名字 → (工具实例, 该工具 args_schema 里唯一的入参字段名)
# 有注册表，执行节点就不用 if/else 猜参数，模型给的名字查不到就是未知工具
TOOLS = {
    "WeatherTool": (WeatherTool(), "city"),
    "TranslationTool": (TranslationTool(), "input_json"),
}


# ============================================================
# 5. 工具调用解析器（模型输出 → tool_name / tool_input）
# ============================================================
def strip_code_fence(text: str) -> str:
    """去掉模型常见的 ```json 代码块包裹，只留下 JSON 正文。

    注意不能写 .strip("```").strip("json")：str.strip 按字符集剥离，
    会把正文里出现的 j / s / o / n 也一起吃掉。
    """
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:  # 只有真的带代码块标记才取块内内容
        return fence.group(1).strip()
    return cleaned


def build_tool_call_prompt(query: str) -> str:
    """拼工具调用提示词；示例 JSON 用 json.dumps 生成，避免手写转义出错。"""
    example_weather = json.dumps(
        {"tool_name": "WeatherTool", "tool_input": "北京"}, ensure_ascii=False
    )
    translation_input = json.dumps(
        {"text": "你好", "target_language": "fr"}, ensure_ascii=False
    )
    example_translate = json.dumps(
        {"tool_name": "TranslationTool", "tool_input": translation_input}, ensure_ascii=False
    )
    return (
        "你必须严格按照以下要求输出，只输出JSON字符串，不要有任何多余内容！\n"
        "你需要分析用户查询，决定调用哪个工具，并提取工具输入参数。\n"
        "输出格式必须是JSON，包含以下字段：\n"
        "tool_name: 工具名称（WeatherTool或TranslationTool）\n"
        "tool_input: 工具输入参数\n"
        "如果用户查询与这两个工具都无关，tool_name 和 tool_input 都输出空字符串。\n\n"
        f"示例1：用户查询「查询北京的天气」，输出：{example_weather}\n"
        f"示例2：用户查询「把你好翻译成法语」，输出：{example_translate}\n\n"
        f"用户查询：{query}\n"
        "输出："
    )


class ToolCallParser:
    """把模型的自由文本输出解析成结构化的工具调用。"""

    def __init__(self):
        self.parser = JsonOutputParser()  # langchain 自带的 JSON 解析器

    def parse_tool_call(self, query: str) -> dict:
        """返回 {tool_name, tool_input}；解析失败时多带一个 error 字段。"""
        if MOCK_MODE:  # 离线：规则解析，不走模型
            return parse_tool_call_by_rules(query)
        message = get_llm().invoke(build_tool_call_prompt(query))  # 一次模型调用
        raw = message.content if isinstance(message.content, str) else str(message.content)
        cleaned = strip_code_fence(raw)  # 先去掉代码块标记
        try:
            parsed = self.parser.parse(cleaned)  # 再交给 JsonOutputParser
        except (OutputParserException, json.JSONDecodeError) as exc:
            return {"tool_name": "", "tool_input": "", "error": f"解析失败：{exc}"}
        tool_name = parsed.get("tool_name") or ""  # 模型可能返回 null，统一成空串
        tool_input = parsed.get("tool_input")  # 模型可能给字符串、对象或 null
        if tool_input is None:  # null → 空串，避免变成字符串 "null"
            tool_input = ""
        elif not isinstance(tool_input, str):  # 对象统一转成 JSON 文本，下游只处理字符串
            tool_input = json.dumps(tool_input, ensure_ascii=False)
        return {"tool_name": str(tool_name).strip(), "tool_input": tool_input}


def parse_tool_call_by_rules(query: str) -> dict:
    """离线规则：识别天气/翻译两类意图并抽取参数。"""
    if "天气" in query:  # 天气：取城市名，默认北京
        city = next((name for name in ("北京", "上海", "广州", "深圳") if name in query), "北京")
        return {"tool_name": "WeatherTool", "tool_input": city}
    if "翻译" in query:  # 翻译：取引号内文本 + 目标语言代码
        match = re.search(r"[「'\"]([^」'\"]+)[」'\"]", query)
        text = match.group(1) if match else "你好"
        lang_map = {"日语": "ja", "日文": "ja", "法语": "fr", "英文": "en", "英语": "en"}
        target = next((code for name, code in lang_map.items() if name in query), "en")
        return {
            "tool_name": "TranslationTool",
            "tool_input": json.dumps({"text": text, "target_language": target}, ensure_ascii=False),
        }
    return {"tool_name": "", "tool_input": ""}  # 两类都不是：交给执行节点兜底


# ============================================================
# 6. 工具输出解析器
# ============================================================
class OutputParser:
    """把工具返回的 JSON 文本解析成统一结构，再转成自然语言。"""

    def parse_tool_output(self, tool_name: str, tool_output: str) -> dict:
        """按工具名走不同的解析分支；JSON 坏了就返回 error。"""
        try:
            parsed_data = json.loads(tool_output)  # 工具输出约定是 JSON 文本
        except json.JSONDecodeError:
            return {"error": "工具输出格式错误", "raw_output": tool_output}
        if tool_name == "WeatherTool":
            return self._parse_weather_output(parsed_data)
        if tool_name == "TranslationTool":
            return self._parse_translation_output(parsed_data)
        if parsed_data.get("error"):  # 未知工具的错误也要能被 format_response 识别
            return {"type": "unknown", "error": parsed_data["error"]}
        return {"raw_data": parsed_data, "type": "unknown"}  # 未知工具保留原始数据

    @staticmethod
    def _parse_weather_output(data: dict) -> dict:
        """天气结果：字段缺省时给「未知」。"""
        return {
            "type": "weather",
            "temperature": data.get("temperature", "未知"),
            "condition": data.get("condition", "未知"),
            "wind": data.get("wind", "未知"),
            "error": data.get("error", ""),
        }

    @staticmethod
    def _parse_translation_output(data: dict) -> dict:
        """翻译结果：字段缺省时给空串。"""
        return {
            "type": "translation",
            "original": data.get("original_text", ""),
            "target_lang": data.get("target_language", ""),
            "translated": data.get("translated_text", ""),
            "error": data.get("error", ""),
        }

    @staticmethod
    def format_response(parsed_output: dict) -> str:
        """把解析结果转成一句话；只有 error 键时也不能 KeyError。"""
        if parsed_output.get("error"):  # 先处理错误分支
            return f"执行失败：{parsed_output['error']}"
        output_type = parsed_output.get("type", "unknown")  # 不能直接 parsed_output["type"]
        if output_type == "weather":
            return (
                f"天气信息：温度{parsed_output.get('temperature')}，"
                f"{parsed_output.get('condition')}，风力{parsed_output.get('wind')}"
            )
        if output_type == "translation":
            return (
                f"翻译结果：{parsed_output.get('original')} → {parsed_output.get('translated')}"
                f"（{parsed_output.get('target_lang')}）"
            )
        return f"执行结果：{parsed_output}"  # 未知类型原样展示


# ============================================================
# 7. 状态与节点
# ============================================================
class ToolCallState(TypedDict):
    messages: Annotated[list[BaseMessage], operator.add]  # 节点只追加新消息
    user_query: str  # 输入：用户问题
    tool_name: NotRequired[str]  # 解析出的工具名
    tool_input: NotRequired[str]  # 解析出的工具入参
    tool_output: NotRequired[str]  # 工具返回的 JSON 文本
    parsed_output: NotRequired[dict[str, Any]]  # 解析后的结构化结果
    final_response: NotRequired[str]  # 面向用户的最终回复


def tool_call_parser_node(state: ToolCallState) -> dict:
    """节点 1：让模型（或离线规则）决定调哪个工具、传什么参数。"""
    parsed = ToolCallParser().parse_tool_call(state["user_query"])
    tool_name = parsed.get("tool_name", "")
    tool_input = parsed.get("tool_input", "")
    content = f"解析结果：调用{tool_name or '无'}，输入：{tool_input or '无'}"
    if parsed.get("error"):  # 解析失败也保留错误信息，方便定位
        content += f"，错误：{parsed['error']}"
    return {
        "tool_name": tool_name,
        "tool_input": tool_input,
        "messages": [AIMessage(content=content)],
    }


def tool_execution_node(state: ToolCallState) -> dict:
    """节点 2：查注册表并调用工具；未知工具返回结构化错误。"""
    tool_name = state["tool_name"]
    tool_input = state["tool_input"]
    # 大小写容错：模型偶尔把 WeatherTool 写成 weathertool
    resolved_name = next((name for name in TOOLS if name.lower() == tool_name.strip().lower()), "")
    if not resolved_name:  # 模型给了不存在的工具名（或空）
        tool_output = json.dumps({"error": f"未知工具：{tool_name or '（空）'}"}, ensure_ascii=False)
    else:
        tool, arg_name = TOOLS[resolved_name]  # 取出工具实例和它唯一的入参字段名
        try:
            tool_output = tool.invoke({arg_name: tool_input})  # BaseTool 契约：按字段传参
        except Exception as exc:  # 工具内部异常也要变成可解析的 JSON
            tool_output = json.dumps({"error": f"工具执行失败：{exc}"}, ensure_ascii=False)
    return {
        "tool_output": tool_output,
        "messages": [AIMessage(content=f"工具输出：{tool_output}")],
    }


def output_parser_node(state: ToolCallState) -> dict:
    """节点 3：解析工具 JSON 输出，生成最终回复。"""
    parser = OutputParser()
    parsed_output = parser.parse_tool_output(state["tool_name"], state["tool_output"])
    final_response = parser.format_response(parsed_output)
    return {
        "parsed_output": parsed_output,
        "final_response": final_response,
        "messages": [AIMessage(content=f"最终回复：{final_response}")],
    }


# ============================================================
# 8. 构建工具调用图
# ============================================================
def build_tool_call_graph():
    """解析 → 执行 → 解析结果，三步固定串行。"""
    graph_builder = StateGraph(ToolCallState)
    graph_builder.add_node("tool_call_parser", tool_call_parser_node)
    graph_builder.add_node("tool_execution", tool_execution_node)
    graph_builder.add_node("output_parser", output_parser_node)
    graph_builder.set_entry_point("tool_call_parser")  # 入口
    graph_builder.add_edge("tool_call_parser", "tool_execution")  # 固定边
    graph_builder.add_edge("tool_execution", "output_parser")  # 固定边
    graph_builder.add_edge("output_parser", END)  # 结束
    return graph_builder.compile()


# ============================================================
# 9. 测试用例
# ============================================================
# 教材两个用例 + 一个「未知工具」边界（故意让模型/规则给不出工具名）
TEST_QUERIES = [
    ("测试1：天气查询", "查询上海的天气"),
    ("测试2：翻译", "把'谢谢'翻译成日语"),
    ("测试3：边界-未知工具", "帮我订一张明天去北京的机票"),
]


def run_tests() -> int:
    """逐个用例跑图，打印工具名/入参/输出/解析结果/最终回复。"""
    graph = build_tool_call_graph()
    for label, query in TEST_QUERIES:
        print(f"\n=== {label} ===")
        result = graph.invoke({"user_query": query, "messages": []})
        print(f"用户问题：{query}")
        print(f"工具名称：{result['tool_name'] or '（空）'}")
        print(f"工具输入：{result['tool_input'] or '（空）'}")
        print(f"工具输出：{result['tool_output']}")
        print(f"解析结果：{result['parsed_output']}")
        print(f"最终回复：{result['final_response']}")
        # 三个节点各追加 1 条消息；变多说明归约器被重复拼接了
        print(f"messages 条数：{len(result['messages'])}（三个节点应各 1 条）")
    run_boundary_selfcheck()  # 再补一条不依赖模型的确定性边界
    return 0


def run_boundary_selfcheck() -> None:
    """协议边界自检：手工塞一个不存在的工具名，稳定命中未知工具分支。"""
    print("\n=== 测试4：协议边界自检（不经过模型）===")
    state = {"user_query": "(手工构造)", "messages": [], "tool_name": "FlightTool", "tool_input": "北京"}
    executed = tool_execution_node(state)  # 执行节点：FlightTool 不在注册表
    parsed = output_parser_node({**state, **executed})  # 解析节点：错误必须被格式化
    print("工具名称：FlightTool（手工构造，不在注册表）")
    print(f"工具输出：{executed['tool_output']}")
    print(f"最终回复：{parsed['final_response']}")


# ============================================================
# 10. 入口
# ============================================================
def main() -> int:
    global MOCK_MODE
    parser = argparse.ArgumentParser(description="LangGraph 工具调用与输出解析（第 07 章案例四）")
    parser.add_argument("--mock", action="store_true", help="离线模式：规则解析工具调用，不调用大模型")
    args = parser.parse_args()

    settings = resolve_llm_settings()
    MOCK_MODE = args.mock
    if not MOCK_MODE and not settings["api_key"]:  # 无密钥自动降级
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        print("    在项目根目录 .env 里配置密钥后即可调用真实模型。")
        MOCK_MODE = True

    mode_text = "离线 mock（规则解析工具调用）" if MOCK_MODE else f"在线大模型 {settings['model']}"
    print("=" * 60)
    print(f"工具调用与输出解析｜模式：{mode_text}")
    print("=" * 60)
    return run_tests()


if __name__ == "__main__":
    sys.exit(main())
