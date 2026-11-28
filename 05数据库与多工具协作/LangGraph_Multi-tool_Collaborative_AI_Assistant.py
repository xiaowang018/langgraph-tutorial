# -*- coding: utf-8 -*-
# ==============================================================================
# LangGraph_Multi-tool_Collaborative_AI_Assistant.py —— 教材第 6 章原版（逐行中文注释版）
# 定位：多工具协同助手，但**全程不调用大模型**——意图解析靠正则，工具是真实 HTTP 接口。
# 外部依赖：仅 AMAP_API_KEY（高德地图）；天气走高德、行情走新浪财经、计算器本地 eval。
# 保真说明：代码与教材完全一致，本次只新增中文注释，未改动任何一行。
# ==============================================================================
"""
Created on Tue Dec 23 15:40:21 2025

@author: liguo
"""
# python-dotenv：从 .env 读环境变量
from dotenv import load_dotenv
# 标准库 os：os.getenv 取高德密钥
import os
# 标准库 re：本脚本用正则拆意图（城市名 / 股票代码 / 算式），不靠模型
import re
# requests：直接调高德天气和新浪财经两个真实接口
import requests
# lru_cache：给天气工具加内存缓存，同城短时间重复问不再打接口
from functools import lru_cache
# tenacity：失败重试装饰器，指数退避，第三方接口偶发超时的兜底
from tenacity import retry, stop_after_attempt, wait_exponential
# @tool：把普通函数包装成 LangChain 工具对象（带 name / description / func）
from langchain_core.tools import tool
# 消息类型：HumanMessage 用户输入；AIMessage 助手消息（可挂 tool_calls）；ToolMessage 工具返回
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, BaseMessage
# 类型标注：Annotated 给消息列表挂 reducer，TypedDict 定义图状态
from typing import Optional, List, Annotated, TypedDict, Dict, Any
# operator.add：列表累加器，节点返回新消息时会被“追加”而不是“覆盖”
import operator

# ---------------------- LangGraph 1.0.5 正确导入 ----------------------
# LangGraph 的图对象与结束哨兵；行尾注释的 1.0.5 是教材写作时的版本
from langgraph.graph import StateGraph, END

# 图状态定义：只有一个 messages 键，靠 Annotated + operator.add 做增量合并
# 1.0.5 版本状态定义（TypedDict）
class MessagesState(TypedDict):
    # Annotated[List[BaseMessage], operator.add]：每次节点返回的列表都会拼到已有列表后面
    messages: Annotated[List[BaseMessage], operator.add]

# ---------------------- 1. 环境变量加载与配置 ----------------------
# 加载 .env（从脚本所在目录逐级向上查找）
load_dotenv()
# 高德地图密钥——本脚本唯一需要的外部密钥，它不调用任何大模型
AMAP_API_KEY = os.getenv("AMAP_API_KEY")

# 校验高德地图密钥
# 缺密钥直接抛错，避免跑到工具节点才失败
if not AMAP_API_KEY:
    # 报错里点明变量名，方便对照 .env.example 配置
    raise ValueError("❌ 请在.env文件中配置AMAP_API_KEY（高德地图API密钥）")

# ---------------------- 通用工具函数 ----------------------
# 安全转浮点：行情接口常给空串、'0' 或 '--'，直接 float() 会抛异常
def safe_float(val):
    """安全转换为浮点数（全局函数，解决港股解析报错）"""
    # try 包住转换，异常统一返回 0.0
    try:
        # 先筛掉空值和 '0'，再 float；三目运算符压成一行
        return float(val) if val and val != "" and val != "0" else 0.0
    # 转换失败（None / '--' 之类）返回 0.0
    except (ValueError, TypeError):
        # 兜底返回，保证调用方永远拿到数字
        return 0.0

# ---------------------- 2. 本地工具调度（精简版） ----------------------
# 本地工具调度器：不调模型，用正则把用户问题映射成一次工具调用
class LocalToolDispatcher:
    """本地工具调度器（仅保留实时天气、A股/港股、计算器）"""
    
    # 构造时登记可用工具；工具对象在文件下半部分定义，运行时才求值
    def __init__(self):
        # 工具名 → 工具对象；类写在前面不影响，因为 __init__ 是运行时才执行
        self.tool_map = {
            # 实时天气工具（高德）
            "query_weather_real": query_weather_real,
            # A股/港股实时行情工具（新浪财经）
            "query_stock_real": query_stock_real,
            # 计算器工具（本地 eval）
            "calculator": calculator
        # 登记表结束
        }
    
    # 解析用户问题：命中哪条正则就走哪个工具，都不命中就返回提示语
    def parse_query(self, query: str) -> Dict[str, Any]:
        """精简版查询解析：仅支持实时天气、A股/港股、计算器"""
        # 统一转小写并去空白，让正则不受大小写和前后空格影响
        query = query.strip().lower()
        
        # ========== 1. 仅支持实时天气查询 ==========
        # 天气正则：匹配“X的实时天气”，group(1) 即城市名
        weather_pattern = r"([^，。！？\s]+)的(实时天气)"
        # 在整句里搜索，不要求从头匹配
        weather_match = re.search(weather_pattern, query)
        # 命中天气意图
        if weather_match:
            # 取出城市名
            city = weather_match.group(1)
            # 返回标准的“调用意图”结构（三个键供后面两个节点使用）
            return {
                # 要调的工具名
                "tool_name": "query_weather_real",
                # 工具参数，后面直接当关键字参数展开
                "arguments": {"city": city},
                # need_llm=False 表示“规则就能定，不需要模型”
                "need_llm": False
            # 意图字典结束
            }
        
        # ========== 2. 仅支持A股/港股查询 ==========
        # 股票代码正则：60/00/30 开头 6 位是 A 股，hk + 4~5 位是港股
        stock_pattern = r"(60\d{4}|00\d{4}|30\d{4}|hk\d{4,5})"
        # 在问题里找代码
        stock_match = re.search(stock_pattern, query)
        # 命中股票查询
        if stock_match:
            # 转小写（港股要 hk00700 这种形式）
            stock_code = stock_match.group(1).lower()
            # 调用意图结构
            return {
                # 股票工具
                "tool_name": "query_stock_real",
                # 参数：代码
                "arguments": {"stock_code": stock_code},
                # 同样无需模型
                "need_llm": False
            # 意图字典结束
            }
        
        # ========== 3. 计算器查询 ==========
        # 计算器正则：匹配“计算 ...”后面只允许数字、空格和运算符
        calc_pattern = r"计算\s*([\d\s\+\-\*\/\^\(\)\.]+)"
        # 提取算式
        calc_match = re.search(calc_pattern, query)
        # 命中计算意图
        if calc_match:
            # 去掉算式两端空白
            expression = calc_match.group(1).strip()
            # 调用意图结构
            return {
                # 计算器工具
                "tool_name": "calculator",
                # 参数：算式
                "arguments": {"expression": expression},
                # 无需模型
                "need_llm": False
            # 意图字典结束
            }
        
        # 无法解析
        # 三条都没命中：走提示语分支
        return {
            # 没有工具可调
            "tool_name": None,
            # 参数为空字典
            "arguments": {},
            # need_llm=True 在这里的真实含义是“规则解析失败”，本脚本并没有模型可兜底
            "need_llm": True,
            # 给用户示例格式，引导换一种问法
            "message": "无法解析查询，请使用示例格式：\n1. 北京的实时天气\n2. 招商银行（600036）实时股价\n3. 腾讯控股（hk00700）行情\n4. 计算 (10+20)*3"
        # 意图字典结束
        }
    
    # 执行调度：解析意图 → 取工具 → 调用 → 返回文本
    def dispatch(self, query: str) -> str:
        """调度工具执行"""
        # 先解析意图
        parse_result = self.parse_query(query)
        # need_llm 为 False 说明规则能确定工具
        if not parse_result["need_llm"]:
            # 工具名
            tool_name = parse_result["tool_name"]
            # 工具参数
            args = parse_result["arguments"]
            # try 包住工具调用，避免工具异常打断整体流程
            try:
                # 从登记表里取工具对象
                tool_func = self.tool_map[tool_name]
                # .func 是 @tool 包装前的可执行函数，这里直接调用，不经过 Agent 框架
                result = tool_func.func(**args)
                # 返回工具结果文本
                return result
            # 工具内部异常不影响主流程
            except Exception as e:
                # 异常转成字符串返回
                return f"工具执行失败：{str(e)}"
        # 解析失败分支
        else:
            # 返回提示语
            return parse_result["message"]

# ---------------------- 3. 核心工具实现（精简+修复） ----------------------
### 3.1 实时天气查询工具（仅保留实时天气）
# @tool：把这个函数变成可被 LangChain 识别的工具对象
@tool
# @retry：失败重试 3 次，指数退避 1~5 秒（高德偶发超时）
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=5))
# @lru_cache：同参数结果缓存；装饰器自下往上套，缓存包在最里层
@lru_cache(maxsize=128)
def query_weather_real(city: str) -> str:
    # 实时天气工具本体：城市名 → 高德 adcode → 调接口 → 拼文本
    """仅查询指定城市的实时天气"""
    # 城市名 → 高德行政区划编码 adcode 映射（高德按编码查更准）
    city_adcode = {
        # 第一批常用城市
        "北京": "110000", "上海": "310000", "广州": "440100", "深圳": "440300",
        # 第二批常用城市
        "杭州": "330100", "成都": "510100", "重庆": "500000", "天津": "120000",
        # 第三批常用城市
        "南京": "320100", "武汉": "420100", "西安": "610100", "郑州": "410100"
    # 映射表结束
    }
    # 命中映射就用 adcode，没命中就把城市名原样传给接口
    city_param = city_adcode.get(city, city)
    
    # 高德实时天气接口地址
    url = "https://restapi.amap.com/v3/weather/weatherInfo"
    # 请求参数
    params = {
        # 密钥从环境变量来，绝不硬编码
        "key": AMAP_API_KEY,
        # 城市参数（adcode 或城市名）
        "city": city_param,
        # extensions=base 只取实时天气，不取预报
        "extensions": "base",  # 仅获取实时天气
        # 返回 JSON
        "output": "json"
    # 参数结束
    }
    
    # try 包住网络请求与解析全过程
    try:
        # GET 请求，10 秒超时
        response = requests.get(url, params=params, timeout=10)
        # 非 2xx 抛异常
        response.raise_for_status()
        # 解析成字典
        data = response.json()
        
        # 高德用 status == '1' 表示成功
        if data.get("status") != "1":
            # 失败时把 info / infocode 一起回显，便于排查
            return f"天气查询失败：{data.get('info', '未知错误')}（错误码：{data.get('infocode')}）"
        
        # lives 是实时天气数组，正常只有一条
        lives = data.get("lives", [])
        # 空数组说明城市名不对
        if not lives:
            # 提示检查城市名
            return f"未查询到{city}的实时天气数据，请检查城市名称是否正确"
        
        # 取第一条
        live = lives[0]
        # 把关键字段拼成多行中文文本（f-string 正文原样未动）
        return (
            # 第一行：城市 + 标签
            f"{city}实时天气：\n"
            # 天气状况
            f"天气状况：{live.get('weather', '未知')}\n"
            # 温度
            f"温度：{live.get('temperature', '未知')}℃\n"
            # 湿度
            f"湿度：{live.get('humidity', '未知')}%\n"
            # 风向
            f"风向：{live.get('winddirection', '未知')}\n"
            # 风力
            f"风力：{live.get('windpower', '未知')}级\n"
            # 数据更新时间
            f"更新时间：{live.get('reporttime', '未知')}"
        # 多行字符串结束
        )
    # 超时分支
    except requests.exceptions.Timeout:
        # 超时提示
        return f"天气查询超时，请检查网络"
    # 其它请求异常（DNS 失败、连接被拒等）
    except requests.exceptions.RequestException as e:
        # 网络错误提示
        return f"天气查询失败：网络错误（{str(e)}）"
    # 兜底异常
    except Exception as e:
        # 兜底提示
        return f"天气查询异常：{str(e)}"

### 3.2 股票查询工具（修复港股报错+成交额异常）
# @tool 包装
@tool
# 失败重试 3 次、间隔 2~5 秒（新浪财经限流较严）
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=5))
def query_stock_real(stock_code: str) -> str:
    # 股票工具本体：代码 → 市场前缀 → 请求 → 按市场分别解析
    """仅查询A股/港股实时行情（修复safe_float未定义+成交额异常）"""
    # 标准化代码：去空白 + 转小写（HK00700 与 hk00700 等价）
    # 标准化股票代码
    # 统一小写
    stock_code = stock_code.strip().lower()
    
    # 新浪财经对无 UA 的请求直接拒绝，这里伪装浏览器
    # 反爬请求头
    # 请求头
    headers = {
        # User-Agent：这是一段字符串，不是内网地址（按 IP 正则扫会误报）
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        # Referer 指向新浪财经，伪装成站内跳转
        "Referer": "https://finance.sina.com.cn/",
        # 声明可接受的响应类型
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8"
    # 请求头结束
    }
    
    # 按代码前缀判断市场，并拼出新浪的代码格式
    # 构建请求URL
    # 60 开头是沪市 A 股
    if stock_code.startswith("60"):
        # 加 sh 前缀
        sina_code = f"sh{stock_code}"
        # 市场标记，影响后面的解析分支
        market = "A股"
    # 00 / 30 开头是深市 A 股
    elif stock_code.startswith(("00", "30")):
        # 加 sz 前缀
        sina_code = f"sz{stock_code}"
        # 市场标记
        market = "A股"
    # hk 开头是港股
    elif stock_code.startswith("hk"):
        # 港股代码补足 5 位（hk700 → hk00700）
        hk_code = stock_code[2:].zfill(5)
        # 重新拼 hk + 五位
        sina_code = f"hk{hk_code}"
        # 市场标记
        market = "港股"
    # 其它格式直接拒绝
    else:
        # 给出支持的格式示例
        return f"仅支持A股/港股查询！格式示例：\n- A股：600036/000001/300001\n- 港股：hk00700/hk700"
    
    # 新浪行情接口，list= 后面接带市场前缀的代码
    url = f"https://hq.sinajs.cn/list={sina_code}"
    
    # try 包住请求与解析
    try:
        # GET 请求，15 秒超时
        response = requests.get(url, headers=headers, timeout=15)
        # 非 2xx 抛异常
        response.raise_for_status()
        # 新浪返回 GBK 编码；errors=ignore 忽略解码坏字节
        content = response.content.decode("gbk", errors="ignore")
        
        # 既没等号也没引号，说明没拿到数据
        if "=" not in content or '"' not in content:
            # 返回未查到
            return f"未查询到{market} {stock_code} 的实时数据"
        
        # 形如 var hq_str_sh600036="名称,今开,昨收,..."; 取引号内内容再按逗号切分
        stock_info = content.split('"')[1].split(',')
        
        # ========== A股数据解析（修复成交额异常） ==========
        # A 股分支
        if market == "A股":
            # 字段不足说明接口返回异常
            if len(stock_info) < 11:
                # 返回解析失败
                return f"{market}数据解析失败：返回字段不足"
            
            # 索引 0 是股票名称，为空给个占位
            name = stock_info[0] if stock_info[0] else "未知股票"
            
            # 核心字段解析（修正索引+单位换算）
            # 字段索引（新浪 A 股）：2=昨收 4=最高 5=最低 6=当前 9=成交量 10=成交额
            pre_close = safe_float(stock_info[2])    # 昨收价
            current_price = safe_float(stock_info[6]) # 当前价
            high = safe_float(stock_info[4])         # 最高价
            low = safe_float(stock_info[5])          # 最低价
            volume = int(safe_float(stock_info[9]))  # 成交量（手）
            turnover = safe_float(stock_info[10])    # 成交额（元）
            
            # 涨跌计算
            # 计算涨跌
            # 昨收大于 0 才能算涨跌幅
            if pre_close > 0:
                # 涨跌额 = 当前价 - 昨收
                change = current_price - pre_close
                # 涨跌幅（百分比）
                change_rate = (change / pre_close) * 100
            # 昨收为 0（停牌/新股）时做分母保护
            else:
                # 涨跌额置 0
                change = 0.0
                # 涨跌幅置 0
                change_rate = 0.0
            
            # 过滤异常值
            # 当前价为 0 视为无有效行情
            if current_price <= 0:
                # 返回暂无数据
                return f"{market} {name}（{stock_code}）暂无有效行情数据"
            
            # 成交额单位换算（元→万元）
            # 成交额从元换算成万元
            turnover_wan = turnover / 10000
            
            # 组装多行行情文本
            return (
                f"📈 {name}（{stock_code}）{market}实时行情：\n"
                f"当前价格：{current_price:.2f}元\n"
                f"涨跌额：{change:+.2f}元（{change_rate:+.2f}%）\n"
                f"最高：{high:.2f}元 | 最低：{low:.2f}元\n"
                f"成交量：{volume:,}手 | 成交额：{turnover_wan:.2f}万元"
            # 多行字符串结束
            )
        
        # ========== 港股数据解析（修复safe_float未定义） ==========
        # 港股分支
        elif market == "港股":
            # 港股字段比 A 股少，至少 9 个
            if len(stock_info) < 9:
                # 返回解析失败
                return f"{market}数据解析失败：返回字段不足"
            
            # 港股名称在索引 1（与 A 股不同，这是教材踩过的坑）
            name = stock_info[1] if stock_info[1] else "未知股票"
            
            # 核心字段解析
            # 字段索引（港股）：2=昨收 4=最高 5=最低 6=当前 8=成交量（股）
            pre_close = safe_float(stock_info[2])    # 昨收价
            current_price = safe_float(stock_info[6]) # 当前价
            high = safe_float(stock_info[4])         # 最高价
            low = safe_float(stock_info[5])          # 最低价
            volume = int(safe_float(stock_info[8]))  # 成交量（股）
            
            # 涨跌计算（逻辑同 A 股）
            # 计算涨跌
            # 分母保护
            if pre_close > 0:
                # 涨跌额
                change = current_price - pre_close
                # 涨跌幅
                change_rate = (change / pre_close) * 100
            # 昨收 <= 0 时
            else:
                # 涨跌额置 0
                change = 0.0
                # 涨跌幅置 0
                change_rate = 0.0
            
            # 无效行情过滤
            # 过滤异常值
            # 当前价 <= 0 视为无有效行情
            if current_price <= 0:
                # 返回暂无数据
                return f"{market} {name}（{stock_code}）暂无有效行情数据"
            
            # 组装港股行情文本
            return (
                f"📈 {name}（{stock_code}）{market}实时行情：\n"
                f"当前价格：{current_price:.2f}港元\n"
                f"涨跌额：{change:+.2f}港元（{change_rate:+.2f}%）\n"
                f"最高：{high:.2f}港元 | 最低：{low:.2f}港元\n"
                f"成交量：{volume:,}股"
            # 多行字符串结束
            )
    
    # HTTP 错误分支
    except requests.exceptions.HTTPError as e:
        # 403 是新浪的反爬拦截
        if e.response.status_code == 403:
            # 提示稍后重试
            return f"{market}查询失败：新浪财经反爬限制，请稍后重试"
        # 其它状态码
        else:
            # 回显状态码
            return f"{market}查询失败：HTTP错误（{e.response.status_code}）"
    # 超时
    except requests.exceptions.Timeout:
        # 超时提示
        return f"{market}查询超时，请检查网络"
    # 其它请求异常
    except requests.exceptions.RequestException as e:
        # 网络错误提示
        return f"{market}查询失败：网络错误（{str(e)}）"
    # 兜底异常
    except Exception as e:
        # 兜底提示
        return f"{market}查询异常：{str(e)}"

### 3.3 计算器工具（保持不变）
# @tool 包装（计算器不需要重试和缓存）
@tool
def calculator(expression: str) -> str:
    # 计算器本体：先白名单校验，再受限 eval
    """安全执行数学运算"""
    # 白名单正则：只允许数字、空格、四则运算符、幂和小括号
    safe_pattern = r'^[\d\s\+\-\*\/\^\(\)\.]+$'
    # 不匹配就拒绝，防止注入
    if not re.match(safe_pattern, expression):
        # 非法字符提示
        return "❌ 表达式包含非法字符！仅支持数字、+、-、*、/、^、()、空格"
    
    # 把 ^ 换成 Python 的 ** 幂运算
    expression_clean = expression.replace("^", "**")
    # try 包住求值
    try:
        # eval 关闭内置函数并清空命名空间，只算纯算式
        result = eval(expression_clean, {"__builtins__": None}, {})
        # 结果必须是数字，防止返回奇怪对象
        if not isinstance(result, (int, float)):
            # 非数字提示
            return "❌ 运算结果非数字"
        # 返回结果，保留 4 位小数
        return f"✅ 运算结果：{expression} = {result:.4f}"
    # 除零
    except ZeroDivisionError:
        # 除零提示
        return "❌ 错误：除数不能为0"
    # 语法错误
    except SyntaxError:
        # 语法错误提示
        return "❌ 语法错误！请检查表达式格式"
    # 其它异常
    except Exception as e:
        # 兜底提示
        return f"❌ 运算失败：{str(e)}"

# ---------------------- 4. LangGraph 节点（精简版） ----------------------
# 节点1：本地解析——把用户问题变成一条 AIMessage，需要时挂上 tool_calls
def local_parse_node(state: MessagesState) -> MessagesState:
    """本地解析用户查询"""
    # 取最后一条消息（就是本轮用户输入）
    user_msg = state["messages"][-1]
    # 只处理用户消息
    if not isinstance(user_msg, HumanMessage):
        # 非用户消息直接回一条错误消息
        return {"messages": state["messages"] + [AIMessage(content="无效的消息类型")]}
    
    # 实例化调度器（无状态，每次新建）
    dispatcher = LocalToolDispatcher()
    # 正则解析意图
    parse_result = dispatcher.parse_query(user_msg.content)
    # 默认文案：解析失败时的提示语；成功时这里只是过渡文案
    ai_msg = AIMessage(content=parse_result.get("message", "正在执行工具调用..."))
    
    # 规则能确定工具时，给消息挂上 tool_calls
    if not parse_result["need_llm"]:
        # 格式刻意与模型原生 tool_calls 对齐，后面的节点无需区分来源
        ai_msg.tool_calls = [{
            # 工具名
            "name": parse_result["tool_name"],
            # 工具参数
            "arguments": parse_result["arguments"],
            # 固定的调用 id（本地场景不需要唯一）
            "id": "local_tool_001"
        # tool_calls 列表结束
        }]
    
    # 返回新消息列表；Annotated + operator.add 会把它追加进状态
    return {"messages": state["messages"] + [ai_msg]}

# 节点2：执行工具——把 tool_calls 逐个落成 ToolMessage
def tool_execution_node(state: MessagesState) -> MessagesState:
    """执行工具调用"""
    # 取最后一条消息（上一步的 AIMessage）
    last_message = state["messages"][-1]
    # 复制一份消息列表，避免原地修改状态
    new_messages = state["messages"].copy()
    
    # 只有带 tool_calls 的消息才需要执行工具
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        # 复用调度器里的工具登记表
        dispatcher = LocalToolDispatcher()
        # 逐个执行（本脚本一次只挂一个调用）
        for tool_call in last_message.tool_calls:
            # 工具名
            tool_name = tool_call["name"]
            # 工具参数
            tool_args = tool_call["arguments"]
            # 调用 id 要回填到 ToolMessage，对话链才完整
            tool_id = tool_call["id"]
            # try 包住单个工具调用
            try:
                # 取工具对象
                tool_func = dispatcher.tool_map[tool_name]
                # 调底层函数
                tool_result = tool_func.func(**tool_args)
            # 工具异常不中断流程
            except Exception as e:
                # 异常转文本
                tool_result = f"工具执行失败：{str(e)}"
            # 把结果包成 ToolMessage 并回填 id 与工具名
            new_messages.append(ToolMessage(content=tool_result, tool_call_id=tool_id, name=tool_name))
    
    # 返回更新后的消息列表
    return {"messages": new_messages}

# 节点3：整理回复——把最后一条工具结果作为最终回答
def result_format_node(state: MessagesState) -> MessagesState:
    """整理最终回复"""
    # 从后往前找第一条 ToolMessage
    tool_msg = next((msg for msg in reversed(state["messages"]) if isinstance(msg, ToolMessage)), None)
    # 找到了就用它的内容作为最终回复
    if tool_msg:
        # 包成 AIMessage
        final_msg = AIMessage(content=tool_msg.content)
    # 没有工具结果（走的是解析失败分支）
    else:
        # 兜底：给出示例格式
        final_msg = AIMessage(content="未能获取有效结果，请使用示例格式查询：\n1. 北京的实时天气\n2. 招商银行（600036）实时股价\n3. 腾讯控股（hk00700）行情\n4. 计算 (10+20)*3")
    # 返回更新后的消息列表
    return {"messages": state["messages"] + [final_msg]}

# 条件边判断：有 tool_calls 就去执行工具，否则直接整理
def should_call_tool(state: MessagesState) -> str:
    """判断是否调用工具"""
    # 看最后一条消息
    last_message = state["messages"][-1]
    # 三元表达式返回下一跳的键：tool 或 format
    return "tool" if (hasattr(last_message, "tool_calls") and last_message.tool_calls) else "format"

# ---------------------- 5. 构建 LangGraph 图 ----------------------
# 建图：三个节点 + 一条条件边
def build_local_agent_graph():
    # 绑定 MessagesState
    graph_builder = StateGraph(MessagesState)
    # 解析节点
    graph_builder.add_node("local_parse", local_parse_node)
    # 工具执行节点
    graph_builder.add_node("tool_execution", tool_execution_node)
    # 整理回复节点
    graph_builder.add_node("result_format", result_format_node)
    # 入口固定为解析节点
    graph_builder.set_entry_point("local_parse")
    # 条件边：按 should_call_tool 的返回值分流到 tool 或 format
    graph_builder.add_conditional_edges("local_parse", should_call_tool, {"tool": "tool_execution", "format": "result_format"})
    # 工具执行完统一进整理
    graph_builder.add_edge("tool_execution", "result_format")
    # 整理完结束
    graph_builder.add_edge("result_format", END)
    # 编译成可执行对象
    return graph_builder.compile()

# ---------------------- 6. 主程序 ----------------------
# 对外入口：一次问答跑一遍图
def run_local_agent(user_query: str) -> str:
    # 每次调用都重新编译（教材写法，这点开销可忽略）
    agent_graph = build_local_agent_graph()
    # 初始状态：消息列表只放用户这一条
    initial_state = {"messages": [HumanMessage(content=user_query)]}
    # 执行图——注意这是全文唯一的 .invoke，而且调用的是图，不是模型
    result = agent_graph.invoke(initial_state)
    # 从后往前找 AIMessage
    for msg in reversed(result["messages"]):
        # 命中就返回它的内容
        if isinstance(msg, AIMessage):
            # 返回最终文本
            return msg.content
    # 没有任何 AIMessage 时的兜底
    return "❌ 未能生成有效回复"

# ---------------------- 7. 测试入口（精简版） ----------------------
# 只在直接运行本文件时进入交互
if __name__ == "__main__":
    # 分隔线
    print("=" * 80)
    # 标题
    print("📡 实时多工具协同智能助手（最终稳定版）")
    # 分隔线
    print("=" * 80)
    # 示例说明
    print("支持的查询示例：")
    # 示例1：天气
    print("1. 北京的实时天气")
    # 示例2：A 股
    print("2. 招商银行（600036）实时股价 / 600036 行情")
    # 示例3：港股
    print("3. 腾讯控股（hk00700）行情 / hk700 现在多少钱")
    # 示例4：计算器
    print("4. 计算 (15.6 + 3.2) * 2 - 10 / 2")
    # 分隔线
    print("=" * 80)
    # 关键提示：本脚本只需要高德密钥，没有大模型密钥
    print("💡 提示：仅需配置高德地图API密钥")
    # 分隔线
    print("=" * 80)
    
    # 死循环读输入
    while True:
        # 输入提示
        print("\n请输入您的查询（输入 'exit' 退出）：")
        # 读一行并去空白
        user_input = input("> ").strip()
        # 输入 exit（大小写不敏感）就退出
        if user_input.lower() == "exit":
            # 退出语
            print("👋 感谢使用，再见！")
            # 跳出循环
            break
        # 空输入不跑图
        if not user_input:
            # 空输入提示
            print("❌ 请输入有效查询内容")
            # 继续下一轮
            continue
        
        # try 包住整轮问答
        try:
            # 跑图拿回复
            response = run_local_agent(user_input)
            # 打印回复
            print(f"\n🤖 助手回复：\n{response}")
            # 分隔线
            print("-" * 50)
        # 异常兜底
        except Exception as e:
            # 打印异常信息
            print(f"\n❌ 程序运行出错：{str(e)}")
            # 分隔线
            print("-" * 50)