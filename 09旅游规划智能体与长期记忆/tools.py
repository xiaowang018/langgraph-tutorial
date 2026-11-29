"""旅游工具、固定样例和有白名单的调度协议。"""

import json  # 解析工具调用对象和远端响应。
import os  # 读取可选高德配置。
import re  # 校验高德行政区编码。
from collections.abc import Callable  # 描述注册工具的函数签名。
from dataclasses import dataclass  # 定义调用和返回值。

import requests  # 请求高德开放平台。


# 城市编码和离线行程使用同一份城市目录。
CITY_DEFAULT_PLANS = {
    "北京": ("110100", ("故宫博物院", "景山公园", "南锣鼓巷", "颐和园", "八达岭长城", "前门大街")),
    "上海": ("310100", ("豫园", "外滩", "南京路步行街", "新天地", "上海博物馆", "陆家嘴")),
    "杭州": ("330100", ("西湖", "浙江省博物馆", "河坊街", "灵隐寺", "西溪湿地", "大运河")),
    "广州": ("440100", ("陈家祠", "沙面岛", "北京路步行街", "广州塔", "越秀公园", "上下九步行街")),
    "深圳": ("440300", ("莲花山公园", "深圳博物馆", "南头古城", "深圳湾公园", "华侨城", "人才公园")),
    "成都": ("510100", ("武侯祠", "锦里", "宽窄巷子", "杜甫草堂", "成都博物馆", "人民公园")),
    "南京": ("320100", ("南京博物院", "明孝陵", "夫子庙", "玄武湖", "老门东", "中华门")),
    "武汉": ("420100", ("湖北省博物馆", "黄鹤楼", "江汉路", "东湖", "晴川阁", "汉口江滩")),
    "西安": ("610100", ("西安城墙", "陕西历史博物馆", "回民街", "秦始皇帝陵博物院", "大雁塔", "大唐不夜城")),
}
# 高德失败时只返回预设提示，避免 HTTP 异常展开含密钥的 URL。
AMAP_FALLBACK = "高德查询失败或数据无效，已使用模拟数据。"
AMAP_ROOT = "https://restapi.amap.com"  # 固定服务域名。


@dataclass(frozen=True)  # 结果独立于图状态，可直接用于输出。
class ToolResult:
    """工具返回来源、用户可读正文和可选降级提示。"""

    source: str  # 高德、模拟、估算或错误。
    text: str  # 用户可读正文。
    notice: str = ""  # 不传递远端异常内容。


@dataclass(frozen=True)  # 调度仅接受明确指定的工具及参数。
class ToolInvocation:
    """工具名加关键字参数。"""

    tool: str  # 必须出现在注册表。
    tool_input: dict[str, object]  # 工具参数对象。

    @classmethod
    def from_json(cls, raw: str) -> "ToolInvocation":
        """解析严格 JSON 对象，拒绝多余字段和非对象参数。"""
        payload = json.loads(raw)  # 非法 JSON 会抛出 JSONDecodeError。
        if not isinstance(payload, dict) or set(payload) != {"tool", "tool_input"}:
            raise ValueError("工具调用需要 tool 和 tool_input 两个字段。")
        if not isinstance(payload["tool"], str) or not isinstance(payload["tool_input"], dict):
            raise ValueError("工具名必须是字符串，参数必须是 JSON 对象。")
        return cls(payload["tool"], payload["tool_input"])


@dataclass(frozen=True)  # 注册项明确列出参数契约。
class Tool:
    """参数名和类型必须匹配，bool 不会被视为 int。"""

    name: str  # 输出中展示的工具名。
    func: Callable[..., ToolResult]  # 业务工具返回结构化结果。
    input_types: dict[str, type]  # 所需关键字参数及其类型。

    def run(self, tool_input: dict[str, object]) -> ToolResult:
        """验证参数后调用已注册函数。"""
        if set(tool_input) != set(self.input_types):  # 缺参或额外参数一律拒绝。
            return ToolResult("错误", "工具参数字段不匹配。")
        for name, kind in self.input_types.items():  # 逐项匹配类型。
            if type(tool_input[name]) is not kind:
                return ToolResult("错误", "工具参数类型不匹配。")
        return self.func(**tool_input)  # 只分发到注册表中的函数。


class ToolExecutor:
    """接收 ToolInvocation 或等价 JSON 字符串，返回 ToolResult。"""

    def __init__(self, tools: list[Tool]):
        self.tools = {tool.name: tool for tool in tools}  # 通过白名单查找工具。

    def invoke(self, invocation: ToolInvocation | str) -> ToolResult:
        """错误输入也走统一结果协议。"""
        if isinstance(invocation, str):  # 字符串输入走 JSON 解析边界。
            try:
                invocation = ToolInvocation.from_json(invocation)
            except (json.JSONDecodeError, ValueError):
                return ToolResult("错误", "工具调用 JSON 格式无效。")
        tool = self.tools.get(invocation.tool)  # 查找注册项。
        if tool is None:  # 不回显任意输入。
            return ToolResult("错误", "工具未注册。")
        return tool.run(invocation.tool_input)


class TravelTools:
    """提供行政编码、实时天气、景点和预算工具。"""

    def __init__(self, mock: bool):
        self.api_key = "" if mock else os.getenv("AMAP_API_KEY", "").strip()  # 离线不读取高德配置。

    def _query(self, path: str, params: dict[str, str]) -> dict:
        """检查 HTTP 状态、JSON 对象和高德业务状态。"""
        response = requests.get(  # 使用高德约定的查询参数，禁止跟随重定向。
            AMAP_ROOT + path, params={**params, "key": self.api_key}, timeout=(2, 3), allow_redirects=False
        )
        response.raise_for_status()  # HTTP 错误在工具边界转成安全提示。
        data = response.json()  # 非 JSON 响应按数据损坏处理。
        if not isinstance(data, dict) or str(data.get("status")) != "1":
            raise ValueError("高德业务响应无效。")
        return data

    def get_city_adcode(self, city: str) -> ToolResult:
        """编码失败时使用同城样例，绝不借用另一城市的编码。"""
        notice = ""  # 缺配置是正常离线模式。
        if self.api_key:
            try:
                data = self._query("/v3/config/district", {"keywords": city, "subdistrict": "0"})
                district = data["districts"][0]  # 校验返回城市与请求一致。
                code = district["adcode"]
                if district["name"].removesuffix("市") != city or not re.fullmatch(r"[0-9]{6}", code):
                    raise ValueError("行政区响应与城市不匹配。")
                return ToolResult("高德", code)
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError):
                notice = AMAP_FALLBACK
        sample = CITY_DEFAULT_PLANS.get(city)  # 仅使用已知的对应城市样例。
        return ToolResult("模拟", sample[0] if sample else "", notice)

    def get_real_time_weather(self, city: str, adcode: str) -> ToolResult:
        """实时观测不等同于旅行日期的预报。"""
        notice = ""  # 仅在请求失败时附加降级提示。
        if self.api_key and adcode:
            try:
                data = self._query("/v3/weather/weatherInfo", {"city": adcode, "extensions": "base"})
                live = data["lives"][0]  # 使用当前观测时间和温度。
                if str(live["adcode"]) != adcode:  # 拒绝跨城市结果。
                    raise ValueError("天气响应与城市不匹配。")
                return ToolResult("高德", f"{city}实时天气：{live['weather']}，{live['temperature']}℃（{live['reporttime']}）")
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
                notice = AMAP_FALLBACK
        return ToolResult("模拟", f"{city}天气演示：多云，18℃（非实况、非预报）", notice)

    def get_city_attractions(self, city: str, adcode: str, category: str) -> ToolResult:
        """查询高德 POI 或提供经过标注的本地参考。"""
        notice = ""  # 请求失败时使用同城市样例。
        if self.api_key and adcode:
            try:
                keyword = {"美食": "美食街", "历史": "历史景点", "自然": "公园"}.get(category, "风景名胜")
                params = {"keywords": keyword, "region": adcode, "city_limit": "true", "page_size": "5"}
                data = self._query("/v5/place/text", params)
                names = [poi["name"] for poi in data["pois"][:5] if isinstance(poi.get("name"), str) and poi["name"].strip()]
                if not names:  # 空 POI 列表也需降级。
                    raise ValueError("高德未返回景点。")
                return ToolResult("高德", f"{city}{category}地点：{'、'.join(names)}")
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError):
                notice = AMAP_FALLBACK
        sample = CITY_DEFAULT_PLANS.get(city)  # 取同城演示景点。
        names = sample[1][:4] if sample else ("当地博物馆", "城市公园", "本地街区")
        return ToolResult("模拟", f"{city}{category}参考：{'、'.join(names)}", notice)

    def get_travel_budget(self, city: str, days: int, budget: int) -> ToolResult:
        """仅做本地单人估算，不查询实时价格。"""
        if not 1 <= days <= 14 or budget < 0:  # 拒绝非法行程长度或金额。
            return ToolResult("错误", "预算估算要求 1–14 天，金额不能为负。")
        low = days * 150 + max(0, days - 1) * 250  # 餐饮市内交通与住宿下限。
        high = days * 280 + max(0, days - 1) * 550  # 餐饮市内交通与住宿上限。
        target = f"，用户预算上限 {budget} 元" if budget else ""  # 追加本轮的显式预算。
        return ToolResult("估算", f"{city}{days}天约 {low}–{high} 元/人{target}（不含往返大交通，非报价）")

    def executor(self) -> ToolExecutor:
        """列出图允许调用的四个工具及其参数协议。"""
        return ToolExecutor([
            Tool("get_city_adcode", self.get_city_adcode, {"city": str}),
            Tool("get_real_time_weather", self.get_real_time_weather, {"city": str, "adcode": str}),
            Tool("get_city_attractions", self.get_city_attractions, {"city": str, "adcode": str, "category": str}),
            Tool("get_travel_budget", self.get_travel_budget, {"city": str, "days": int, "budget": int}),
        ])
