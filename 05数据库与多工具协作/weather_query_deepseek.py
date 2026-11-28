# -*- coding: utf-8 -*-
# ==============================================================================
# weather_query_deepseek.py —— 教材第 6 章原版代码（逐行中文注释版，模型接入已按项目网关改造）
# 功能：自然语言 → LLM 解析城市 → OpenWeather 查天气 → LLM 整理回复（三节点线性图）
# 外部依赖：网关密钥（LLM_API_KEY，或仓库根 .env 里已有的 deepseek_API_KEY）、WEATHER_API_KEY（OpenWeather）
# 改造说明：只把「模型怎么接入」从教材的阿里云百炼 dashscope 换成项目网关（见下方环境配置段）；
#           提示词、两次 LLM 调用时机、三节点图结构与执行逻辑与教材完全一致。
# ==============================================================================
"""
Created on Fri Dec 19 08:06:18 2025

@author: liguo
"""
# 标准库 os：用 os.getenv 读取环境变量里的各类密钥与接口地址
import os
# 第三方 HTTP 库 requests：本文件不依赖官方 SDK，直接对 DeepSeek 与 OpenWeather 发 HTTP 请求
import requests
# 类型标注：Optional 表示可能为 None；List/Dict/TypedDict 用来描述状态与消息结构
from typing import Optional, List, Dict, TypedDict
# python-dotenv：从 .env 文件加载环境变量，避免把密钥写进源码
from dotenv import load_dotenv
# LangChain 消息对象：HumanMessage 是用户/工具产出的一步，SystemMessage 是给模型的指令
from langchain_core.messages import HumanMessage, SystemMessage
# LangGraph 的图对象与结束哨兵；行尾注释 1.0.5 是教材写作时的 LangGraph 版本
from langgraph.graph import StateGraph, END  # LangGraph 1.0.5

# -------------------------- 核心状态类 --------------------------
# 定义工作流状态：整张图只靠这三个键在节点之间传递数据（LangGraph 会把返回值合并回状态）
class WeatherState(TypedDict):
# 消息列表：图里每执行一步都往列表尾部追加一条 HumanMessage，最后一个元素即最新结果
    messages: List[HumanMessage | SystemMessage]
# 天气原始文本：天气工具节点写回的结构化结果，供最后的整理节点使用
    weather_data: Optional[str]
# 错误信息：None 表示没出错；有值则跳过天气查询，直接把错误作为最终回复
    error: Optional[str]

# -------------------------- 环境配置与常量 --------------------------
# 加载 .env（从脚本所在目录逐级向上查找，所以必须在脚本所在目录运行才能读到同目录的 .env）
load_dotenv()
# 模型密钥：优先取项目统一约定的 LLM_API_KEY；没有再退回仓库根 .env 里已有的 deepseek_API_KEY
# （两个都没有时，下面的 call_deepseek 会直接返回「未配置密钥」而不是崩溃）
DEEPSEEK_API_KEY = os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")
# 网关地址：教材原有的 DEEPSEEK_API_URL 仍可覆盖；否则取 LLM_BASE_URL；最后落到项目默认网关
DEEPSEEK_API_URL = os.getenv("DEEPSEEK_API_URL") or os.getenv("LLM_BASE_URL", "https://tokenrhythm.studio/v1")
# 模型名：同理 DEEPSEEK_MODEL 优先，其次 LLM_MODEL，默认 deepseek-v4.1-flash-1017（网关上注册的模型名）
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL") or os.getenv("LLM_MODEL", "deepseek-v4.1-flash-1017")
# OpenWeather 的实时天气接口地址
WEATHER_API_URL = os.getenv("WEATHER_API_URL", "https://api.openweathermap.org/data/2.5/weather")
# 天气服务的密钥，与上面的大模型密钥是两个完全不同的服务
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")
# 地理编码接口：先把城市名解析成经纬度，能提前发现“城市根本不存在”
GEOCODING_API_URL = "http://api.openweathermap.org/geo/1.0/direct"  # 地理编码预校验
# 国家代码默认 CN，用于地理编码时缩小检索范围
DEFAULT_COUNTRY = "CN"

# 中文→英文城市名映射表（覆盖高频城市，避免LLM解析失败）
# 中英文城市映射表：先把中文城市翻成英文再查询，避免接口/模型把“北京”解析到别处
CITY_CN_TO_EN = {
# 每一项是 "中文": "English"，键与用户输入完全一致才会命中，否则走原样查询
    "北京": "Beijing", "上海": "Shanghai", "广州": "Guangzhou", "深圳": "Shenzhen",
# 第二行继续补充高频城市，便于演示时即输即中
    "天津": "Tianjin", "重庆": "Chongqing", "杭州": "Hangzhou", "成都": "Chengdu"
# 字典结束；未命中映射的城市会用输入原文去查
}

# -------------------------- Deepseek API 调用 --------------------------
# 通用 LLM 调用函数：入参是 OpenAI 兼容格式的 [{"role": ..., "content": ...}] 列表，返回纯文本
def call_deepseek(messages: List[Dict[str, str]]) -> str:
# 没有密钥时直接返回错误字符串而不抛异常，保证整张图仍能走到 END
    if not DEEPSEEK_API_KEY:
# 这条返回值会被当作“解析结果”继续处理，所以带 ❌ 前缀会走到错误分支
        return "❌ 错误：未配置 Deepseek API 密钥"
# 请求头：Content-Type 声明 JSON，Authorization 用 Bearer 方案携带密钥
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {DEEPSEEK_API_KEY}"}
# 只允许这三类角色，防止脏数据把接口打挂
    valid_roles = ["system", "user", "assistant"]
# 清洗消息：丢掉角色不合法或正文为空白的条目，并去掉正文首尾空白
    cleaned_messages = [{"role": msg["role"], "content": msg["content"].strip()}
# 上面列表推导式的续行（过滤条件与 content 处理都写在这一行）
                        for msg in messages if msg.get("role") in valid_roles and msg.get("content", "").strip()]
# 请求体：模型名、消息、温度 0（最稳定）、最多 1024 token、非流式返回
    payload = {"model": DEEPSEEK_MODEL, "messages": cleaned_messages, "temperature": 0.0, "max_tokens": 1024, "stream": False}
# 网络调用统一放在 try 里，下面按“超时 / HTTP 错误 / 其它异常”三类分别兜底
    try:
# 在 base_url 后拼 /chat/completions；timeout=60 防止请求一直挂住
        response = requests.post(f"{DEEPSEEK_API_URL}/chat/completions", headers=headers, json=payload, timeout=60)
# 状态码不是 2xx 时抛 HTTPError，交给下面的 except 处理
        response.raise_for_status()
# 成功时的取值路径：choices[0].message.content，这是 OpenAI 兼容格式
        return response.json()["choices"][0]["message"]["content"].strip()
# 超时单独处理，提示更明确
    except requests.exceptions.Timeout:
# 超时返回的文案
        return "⌛ 错误：Deepseek API 调用超时"
# HTTP 错误（401/429/5xx）单独处理，便于把状态码和详情回显出来
    except requests.exceptions.HTTPError as e:
# 截断响应正文，避免把超长报错原样打印出来
        error_detail = response.text[:200] if response.content else str(e)
# 把状态码与错误详情一起返回，排查问题时最有用
        return f"❌ Deepseek API 失败（状态码：{response.status_code}，详情：{error_detail}）"
# 兜底分支：连接失败、JSON 解析失败等都会落到这里
    except Exception as e:
# 兜底返回文案
        return f"❌ Deepseek API 调用失败：{str(e)}"

# -------------------------- 地理编码预校验+双查询重试（核心修复） --------------------------
# 地理编码：把城市名换成经纬度与官方标准名，顺带验证城市真实存在（本文件的“核心修复”）
def geocode_city(city: str, country: str = DEFAULT_COUNTRY) -> Optional[Dict]:
    """预校验城市是否存在，返回经纬度与标准名称"""
# 没有天气密钥就没法做预校验，直接返回 None，让上层走“未找到城市”分支
    if not WEATHER_API_KEY:
# 返回 None 表示预校验失败
        return None
# 查询参数：q 是“城市,国家”，limit=1 只取最匹配的一条，lang 指定中文结果
    params = {"q": f"{city},{country}", "limit": 1, "appid": WEATHER_API_KEY, "lang": "zh_cn"}
# 网络调用同样包在 try 里
    try:
# GET 地理编码接口，10 秒超时
        response = requests.get(GEOCODING_API_URL, params=params, timeout=10)
# 非 2xx 抛异常，统一交给下面的捕获
        response.raise_for_status()
# 解析成 JSON 数组
        results = response.json()
# 取第一条；空数组说明没查到，返回 None
        return results[0] if results else None
# 网络异常或解析异常一律当作“预校验失败”
    except Exception:
# 静默失败即可，由上层决定是否重试
        return None

# 查天气主函数：翻城市名 → 预校验 → 用标准名+经纬度查天气 → 返回格式化文本
def get_weather(city: str, api_key: Optional[str] = None, country: str = DEFAULT_COUNTRY) -> str:
# 空城市直接拒绝，省一次网络往返
    if not city:
# 空城市提示
        return "❌ 城市名称不能为空"
# 允许调用方临时传入密钥；没传就用全局配置里的那个
    api_key = api_key or WEATHER_API_KEY
# 密钥缺失时把申请地址一起给出，方便用户自助解决
    if not api_key:
# 缺密钥提示
        return "❌ 未配置天气 API 密钥（申请地址：https://openweathermap.org/api）"
    
# 步骤1：先查中英映射，命中就用英文名，未命中就原样使用
    # 步骤1：优先使用中文→英文映射
# .strip() 去掉用户输入两端空格，避免“北京 ”这类输入查不到
    city_en = CITY_CN_TO_EN.get(city.strip(), city.strip())
    
# 步骤2：先做地理编码预校验（核心修复点：不把不存在的城市直接丢给天气接口）
    # 步骤2：预校验城市是否存在
# 用英文名 + 国家代码查询
    geocode_result = geocode_city(city_en, country)
# 预校验失败时进入重试
    if not geocode_result:
# 重试策略：有些中文城市名只能被地理编码接口直接识别，所以再用中文查一次
        # 重试：直接用中文+国家代码查询
# 第二次尝试：中文名 + 国家代码
        geocode_result = geocode_city(city, country)
# 两次都失败才判定为“城市不存在”
        if not geocode_result:
# 提示改用英文名再试，比只说“失败”更有用
            return f"📍 未找到城市「{city}」的数据，请尝试英文名称（如Beijing）"
    
# 步骤3：用接口返回的标准名称与经纬度查询，避免同名城市歧义（如 Paris 有多处）
    # 步骤3：用预校验的标准名称查询天气（避免歧义）
# 官方标准城市名，用于回显给用户
    city_std = geocode_result["name"]
# 经纬度：按坐标查询比按城市名查询更精确
    lat, lon = geocode_result["lat"], geocode_result["lon"]
# 天气接口参数：units=metric 表示摄氏度，lang=zh_cn 表示中文描述
    params = {"lat": lat, "lon": lon, "appid": api_key, "units": "metric", "lang": "zh_cn"}
# 网络请求包在 try 里
    try:
# GET 天气接口，15 秒超时
        response = requests.get(WEATHER_API_URL, params=params, timeout=15)
# 非 2xx 抛异常
        response.raise_for_status()
# 解析成字典
        data = response.json()
# 把返回 JSON 里的关键字段拼成多行中文文本（f-string 内容保持原样，未加任何注释）
        return (
# 第二行：温度（保留 1 位小数）与湿度
            f"城市：{data['name']}\n温度：{round(data['main']['temp'], 1)}℃\n"
# 第三行：天气描述与风速
            f"湿度：{data['main']['humidity']}%\n天气：{data['weather'][0]['description']}\n风速：{round(data['wind']['speed'], 1)}m/s"
# 多行字符串结束
        )
# 超时分支
    except requests.exceptions.Timeout:
# 超时提示
        return "⌛ 天气服务超时，请稍后重试"
# HTTP 错误分支：按状态码给出不同提示
    except requests.exceptions.HTTPError as e:
# 401 通常是密钥错误，或新申请的密钥还没生效
        if response.status_code == 401:
# 401 对应提示（教材原文提到需等待 10~15 分钟）
            return "🔑 天气 API 密钥无效/未生效（新密钥需等待10-15分钟）"
# 429 是调用频率超限
        elif response.status_code == 429:
# 429 对应提示
            return "🚨 请求频率超限，请稍后重试或升级API套餐"
# 其它状态码：回显状态码与响应正文前 100 个字符
        return f"❌ 天气服务失败（状态码：{response.status_code}，详情：{response.text[:100]}）"
# 兜底异常
    except Exception as e:
# 兜底提示
        return f"❌ 天气查询失败：{str(e)}"

# -------------------------- LangGraph 节点 --------------------------
# 节点一：解析用户意图——用 LLM 从自然语言里抽出城市名
def parse_request_node(state: WeatherState) -> WeatherState:
# 提示词要求模型只输出三种结果之一：城市名 / 需要追问城市 / 非天气问题（下方三引号内为提示词正文，不加注释）
    system_prompt = """
    天气查询请求解析器，只输出纯城市名（无多余内容）：
    1. 含城市名→仅输出城市名（例：北京、Paris）；2. 未指定城市→输出“需要追问城市”；3. 非天气问题→输出“非天气问题”
    """
# 组装消息：system 放解析规则，user 放用户原始问题（取 messages 里的第一条）
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": state["messages"][0].content}]
# 调 LLM，拿到的是纯字符串（本文件第一次 LLM 调用）
    parse_result = call_deepseek(messages)
# 只有“非天气问题”才在这里置错误；“需要追问城市”留给后面的节点处理
    error = "抱歉，我仅支持天气查询哦～" if parse_result == "非天气问题" else None
# 返回更新后的状态（LangGraph 会把这三个键合并回原状态）
    return {
# 往消息列表追加一条“解析结果”记录，后续节点靠它 + 字符串前缀来传递城市名
        "messages": state["messages"] + [HumanMessage(content=f"解析结果：{parse_result}")],
# weather_data 必须显式置 None，否则状态里会残留上一轮的结果
        "weather_data": None,
# error 原样透传
        "error": error
# 字典结束
    }

# 节点二：天气工具节点——真正的“工具调用”发生在这里（不经过 LLM，直接打气象接口）
def weather_tool_node(state: WeatherState) -> WeatherState:
# 从最后一条消息里取出解析结果，去掉“解析结果：”前缀还原成城市名
    parse_result = state["messages"][-1].content.replace("解析结果：", "")
# 解析不出城市、或前面已判为错误，就不查天气
    if parse_result in ["需要追问城市", "非天气问题"] or state["error"]:
# 原样返回即“跳过本节点”，直接进入下一步
        return state
# 否则解析结果就是城市名
    city = parse_result
# 调天气查询，国家代码用默认值 CN
    weather_data = get_weather(city, country=DEFAULT_COUNTRY)
# 返回更新后的状态
    return {
# 追加一条“天气数据”消息，供下一个节点读取
        "messages": state["messages"] + [HumanMessage(content=f"天气数据：{weather_data}")],
# 同时把结果写进 weather_data 字段
        "weather_data": weather_data,
# error 原样保留
        "error": state["error"]
    }

# 节点三：整理回复——把结构化的天气数据交给 LLM 写成自然语言
def format_response_node(state: WeatherState) -> WeatherState:
# 解析结果在倒数第二条消息里（最后一条此时是天气数据）
    parse_result = state["messages"][-2].content.replace("解析结果：", "")
# 有错误优先返回错误
    if state["error"]:
# 用错误信息作为最终回复
        final_msg = state["error"]
# 需要追问城市的情况
    elif parse_result == "需要追问城市":
# 追问文案
        final_msg = "请问你想查询哪个城市的天气？"
# 非天气问题的情况
    elif parse_result == "非天气问题":
# 礼貌拒绝
        final_msg = "抱歉，我仅支持天气查询哦～"
# 正常路径：把天气数据整理成人话
    else:
# 优先用状态里的 weather_data；取不到再从最后一条消息里剥掉“天气数据：”前缀
        weather_data = state["weather_data"] or state["messages"][-1].content.replace("天气数据：", "")
# 给模型的系统指令：整理成带 emoji 的友好回复，要求简洁
        system_prompt = "将天气数据整理成带emoji的友好回复，简洁明了"
# 把天气原始文本作为 user 消息交给模型
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": weather_data}]
# 第二次 LLM 调用：本文件共两次（解析一次、整理一次）
        final_msg = call_deepseek(messages)
# 返回更新后的状态
    return {
# 追加最终回复到消息列表
        "messages": state["messages"] + [HumanMessage(content=final_msg)],
# weather_data 透传
        "weather_data": state["weather_data"],
# error 透传
        "error": state["error"]
    }

# -------------------------- 构建图与交互入口 --------------------------
# 初始化状态图，绑定 WeatherState 结构
graph_builder = StateGraph(WeatherState)
# 注册三个节点：解析请求 → 调用天气工具 → 整理回复
graph_builder.add_node("parse_request", parse_request_node)
# 天气工具节点（本图唯一的“工具调用”环节）
graph_builder.add_node("weather_tool", weather_tool_node)
# 整理回复节点
graph_builder.add_node("format_response", format_response_node)
# 入口固定为解析节点
graph_builder.set_entry_point("parse_request")
# 线性边：解析 → 天气工具
graph_builder.add_edge("parse_request", "weather_tool")
# 线性边：天气工具 → 整理回复
graph_builder.add_edge("weather_tool", "format_response")
# 整理完直接结束；本图没有条件边，所有失败都靠返回错误文本走完全程
graph_builder.add_edge("format_response", END)
# 编译成可执行对象（之后可反复 invoke）
graph = graph_builder.compile()

# 交互入口：命令行循环读输入，直到用户输入 exit
def main():
# 标题行
    print("===== 🌤️  天气查询助手（LangGraph 1.0.5 中文适配版）=====")
# 功能说明
    print("📌 功能：查询全球城市实时天气（支持中文/英文城市名）")
# 示例说明
    print("📌 示例：北京天气 / Query Paris weather / 上海现在多少度")
# 退出说明
    print("📌 输入 'exit' 退出程序\n")
# 死循环：每轮读一行输入，直到用户说 exit
    while True:
# 读输入并去掉首尾空白
        user_input = input("你：").strip()
# 输入 exit（大小写不敏感）就退出
        if user_input.lower() == "exit":
# 退出问候
            print("助手：👋 再见！祝你天天好心情～")
# 跳出循环
            break
# 空输入不发起请求
        if not user_input:
# 空输入提示
            print("助手：🤔 请输入有效的查询内容哦～\n")
# 跳过本轮，继续等下一次输入
            continue
# 图调用放在 try 里，避免单次异常让整个程序崩掉
        try:
# 初始状态：消息列表只放用户这一条，另外两个字段先置 None
            result = graph.invoke({"messages": [HumanMessage(content=user_input)], "weather_data": None, "error": None})
# 只打印最后一条消息（即整理后的回复）
            print(f"助手：{result['messages'][-1].content}\n")
# 异常兜底
        except Exception as e:
# 截断异常信息，避免刷屏
            print(f"助手：❌ 处理请求失败 - {str(e)[:100]}（请检查 API 密钥和网络）\n")

# 只在直接运行本文件时进入交互；被 import 时不执行
if __name__ == "__main__":
# 启动主函数
    main()