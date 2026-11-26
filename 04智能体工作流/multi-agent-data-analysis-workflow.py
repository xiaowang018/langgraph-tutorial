# -*- coding: utf-8 -*-  # 声明源文件编码：全部中文注释/文案统一用 UTF-8，避免 Windows 下乱码

# ============================================================
# 1. 导入依赖
# ============================================================
import os  # 读取环境变量（os.getenv），用于拿 API Key 和判断是否离线
import json  # 解析 LLM 返回的 JSON 字符串（json.loads）
import re  # 正则：从时间范围文本里提取日期
import traceback  # 打印完整异常堆栈（原代码在函数内部 import，这里统一放到顶部）

import pandas as pd  # 数据分析库：用 DataFrame 承载日期序列 + 指标值
import numpy as np  # 科学计算库：构造模拟数据、加趋势、算随机数
import matplotlib.pyplot as plt  # 绘图库：画折线图/柱状图并保存 PNG
from dotenv import load_dotenv  # 从 .env 加载环境变量
from langchain_openai import ChatOpenAI  # OpenAI 兼容接口的聊天模型封装（这里指向 DeepSeek 网关）
from langgraph.graph import StateGraph, END  # StateGraph：状态图构建器；END：结束节点哨兵
from typing import TypedDict  # 声明工作流状态字典的类型结构

# ============================================================
# 2. 环境变量与离线模式判定
# ============================================================
load_dotenv()  # 读取项目根目录 .env，把里面的键值写进进程环境变量（不覆盖已存在的同名变量）

DEEPSEEK_API_KEY = os.getenv("deepseek_API_KEY")  # 取出 DeepSeek Key（原变量名沿用了 DashScope 的旧名）

# 先判定离线模式，再决定要不要初始化 LLM：
# 这是本次修复的关键点之一——原代码把 ChatOpenAI(...) 写在模块顶层，
# api_key 为 None 时会在 import 阶段直接抛 OpenAIError，导致"离线模式"永远不起作用。
OFFLINE_MODE = not bool(DEEPSEEK_API_KEY)  # 没有 Key 就认为处于离线模式
if OFFLINE_MODE:  # 离线时给出明确提示，避免用户以为流程卡住
    print("⚠️ 警告: 未找到deepseek_API_KEY，将使用离线模式运行")  # 提示当前处于降级状态

# ============================================================
# 3. LLM 初始化（仅在线模式）
# ============================================================
llm = None  # 先置空；在线模式下再赋值为 ChatOpenAI 实例（离线模式保持 None）
if not OFFLINE_MODE:  # 只有拿到 Key 才构造客户端，避免 import 阶段抛 OpenAIError
    llm = ChatOpenAI(  # 创建聊天模型客户端；整个工作流只建一个实例，所有节点复用
        model="deepseek-v4.1-flash-1017",  # 模型名称
        api_key=DEEPSEEK_API_KEY,  # 从 .env 读取，避免把密钥硬编码进代码
        base_url="https://tokenrhythm.studio/v1",  # OpenAI 兼容的中转地址（DeepSeek 网关）
        temperature=0  # 温度为 0：需求解析要稳定可复现，不需要多样性
    )

# ============================================================
# 4. 数据采集工具：fetch_data（含时间范围解析）
# ============================================================
DEFAULT_START_DATE = "2025-01-01"  # 默认起始日期：时间范围解析不出来时用它兜底
DEFAULT_END_DATE = "2025-01-10"  # 默认结束日期：与起始日期一起构成 10 天窗口

# 日期正则：捕获"年-月-日"三段，分隔符支持 - / . 以及中文"年月日"
_DATE_PATTERN = re.compile(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})")


def _normalize_date(year: str, month: str, day: str) -> str:  # 把正则捕获的三段拼成 YYYY-MM-DD
    """把 (年, 月, 日) 归一化成 YYYY-MM-DD 字符串"""  # 例："2025/1/1" → "2025-01-01"
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"  # 补零：1 → 01


def _parse_time_range(time_range: str) -> tuple[str, str]:  # 输入任意时间文本，返回 (起始日期, 结束日期)
    """从 time_range 文本中解析起止日期，解析失败返回默认 10 天窗口"""  # 解决原版本只认一种格式的问题
    matches = _DATE_PATTERN.findall(time_range or "")  # findall 返回 [(年, 月, 日), ...]；None 当空串处理
    if len(matches) >= 2:  # 文本里出现两个及以上日期：第一个当起点、最后一个当终点
        start_date = _normalize_date(*matches[0])  # "*" 把三元组拆成 3 个参数
        end_date = _normalize_date(*matches[-1])  # 取最后一个日期作为结束
    elif len(matches) == 1:  # 只写了一个日期：起点=终点，即单日统计
        start_date = end_date = _normalize_date(*matches[0])  # 链式赋值：两个变量同一个值
    else:  # 没有任何日期（如"最近一周""上个月"这类相对表达）：退回默认区间
        start_date, end_date = DEFAULT_START_DATE, DEFAULT_END_DATE  # 默认 10 天窗口
    if pd.Timestamp(start_date) > pd.Timestamp(end_date):  # 模型可能把起止写反；顺带校验日期是否合法
        start_date, end_date = end_date, start_date  # 交换，保证 date_range 不会因起止倒置而报错
    return start_date, end_date  # 返回归一化后的起止日期


def fetch_data(metric: str, time_range: str) -> pd.DataFrame:  # 输入指标名 + 时间范围，返回模拟数据表
    """模拟根据指标和时间范围获取数据"""  # 真实项目里这里应换成数据库/API 查询
    print(f"[数据采集工具] 正在获取 {time_range} 的 {metric} 数据...")  # 打印采集过程，便于观察执行顺序

    try:  # 解析日期或生成数据出错时统一兜底，避免整个工作流中断
        start_date, end_date = _parse_time_range(time_range)  # 从文本里抽取起止日期（本次修复：支持多种写法）

        dates = pd.date_range(start=start_date, end=end_date, freq="D")  # 生成按天连续的时间索引

        # 生成模拟数据
        np.random.seed(42)  # 固定随机种子：同一指标每次跑出的数据一致，便于对比结果
        if "销售" in metric or "销售额" in metric:  # 销售类指标：基准 300、波动 ±100
            base_value = 300  # 基准值
            variation = 100  # 波动幅度
        elif "用户" in metric or "日活" in metric:  # 用户类指标：基准 200、波动 ±50
            base_value = 200  # 基准值
            variation = 50  # 波动幅度
        elif "订单" in metric or "订单量" in metric:  # 订单类指标：基准 150、波动 ±80
            base_value = 150  # 基准值
            variation = 80  # 波动幅度
        else:  # 未识别的指标：用一组中性默认参数
            base_value = 250  # 基准值
            variation = 100  # 波动幅度

        data = pd.DataFrame({  # 组装两列：日期 + 指标值
            "date": dates,  # 日期列
            # 指标列：在 [base-variation, base+variation) 之间逐日取随机整数
            metric: [np.random.randint(base_value - variation, base_value + variation) for _ in dates]
        })

        # 添加一些趋势
        trend = np.linspace(0, 0.3, len(dates))  # 生成 0→0.3 的线性递增系数（模拟业务增长）
        data[metric] = data[metric] * (1 + trend)  # 逐日按系数放大，让曲线整体呈上升趋势
        data[metric] = data[metric].astype(int)  # 转回整数，便于展示和统计

        return data  # 返回模拟好的数据表
    except Exception as e:  # 任何解析/生成异常都在这里兜底
        print(f"[数据采集错误] {e}")  # 打印错误原因
        # 返回默认数据
        dates = pd.date_range(start=DEFAULT_START_DATE, end=DEFAULT_END_DATE, freq="D")  # 重建默认 10 天日期
        np.random.seed(42)  # 重新固定种子，保证兜底数据也可复现
        return pd.DataFrame({  # 返回兜底数据表（指标值 100~499）
            "date": dates,  # 日期列
            metric: np.random.randint(100, 500, len(dates))  # 指标列：随机整数
        })


# ============================================================
# 5. 数据可视化工具：plot_data
# ============================================================
def plot_data(data: pd.DataFrame, metric: str) -> str:  # 输入数据表 + 指标名，返回生成的图片路径
    """生成数据可视化图表（返回图片路径）"""  # 画"趋势折线 + 柱状图"两个子图并落盘成 PNG
    try:  # 绘图/保存异常统一兜底，避免因字体或磁盘问题中断工作流
        plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei']  # 指定中文字体，防止标题/坐标轴中文变方块
        plt.rcParams['axes.unicode_minus'] = False  # 关闭 Unicode 负号，避免负号显示为方框

        # 注意：原代码这里先 plt.figure(figsize=(12, 5)) 再 plt.subplots(...)，
        # 前一个画布是空的且永远不会被关闭（内存泄漏 + 多一张白图）。修复：直接建需要的画布。
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))  # 1 行 2 列布局；ax1 折线图、ax2 柱状图

        # 子图1: 折线图
        ax1.plot(data["date"], data[metric], marker="o", color="#1f77b4", linewidth=2, markersize=6)  # x=日期、y=指标值，圆点标记
        ax1.set_title(f"{metric} 趋势图", fontsize=14, fontweight='bold', pad=15)  # 标题：指标名 + 趋势图
        ax1.set_xlabel("日期", fontsize=12)  # x 轴标签
        ax1.set_ylabel(metric, fontsize=12)  # y 轴标签用指标名
        ax1.grid(True, alpha=0.3)  # 打开网格，透明度 0.3 让底纹更淡
        ax1.tick_params(axis='x', rotation=45)  # x 轴日期标签旋转 45°，避免重叠

        # 添加数据标签
        for i, (idx, row) in enumerate(data.iterrows()):  # 逐行遍历 DataFrame：i=序号、idx=索引、row=该行数据
            if i % 2 == 0:  # 每隔一个点显示标签，避免标签过密
                ax1.text(row["date"], row[metric] + 5, str(row[metric]),  # 在点的正上方 5 个单位处写数值
                         fontsize=8, ha='center', va='bottom')  # 字号 8、水平居中、垂直对齐到底部

        # 子图2: 柱状图
        ax2.bar(range(len(data)), data[metric], color='#2ca02c', alpha=0.7)  # x=第几天（0,1,2...）、y=指标值
        ax2.set_title(f"{metric} 柱状图", fontsize=14, fontweight='bold', pad=15)  # 标题：指标名 + 柱状图
        ax2.set_xlabel("天数", fontsize=12)  # x 轴标签
        ax2.set_ylabel(metric, fontsize=12)  # y 轴标签用指标名
        ax2.set_xticks(range(len(data)))  # 刻度位置与柱子一一对应
        ax2.set_xticklabels([d.strftime("%m-%d") for d in data["date"]], rotation=45)  # 刻度文案换成"月-日"
        ax2.grid(True, alpha=0.3, axis='y')  # 只开 y 方向网格，方便读高度

        plt.tight_layout()  # 自动调整子图间距，避免标签被裁掉

        # 使用安全的文件名
        # 只保留字母/数字/下划线/连字符，防止指标名里的特殊字符导致文件名非法
        safe_metric = "".join(c for c in metric if c.isalnum() or c in ('_', '-')).rstrip()  # 过滤特殊字符
        safe_metric = safe_metric or "metric"  # 兜底：指标名全是中文/符号时 safe_metric 可能为空串
        img_path = f"{safe_metric}_trend_analysis.png"  # 输出文件名：<指标>_trend_analysis.png
        plt.savefig(img_path, dpi=120, bbox_inches='tight')  # 以 120 DPI 保存，并裁掉多余白边
        plt.close(fig)  # 只关闭本次创建的画布并释放内存（原代码 plt.close() 依赖"当前 figure"语义，不够明确）

        print(f"[可视化完成] 图表已保存: {img_path}")  # 打印保存位置
        return img_path  # 返回路径，供后续报告引用
    except Exception as e:  # 绘图失败也保证返回值不为 None
        print(f"[可视化错误] {e}")  # 打印失败原因
        plt.close("all")  # 失败时把所有画布关掉，避免残留 figure 占用内存
        return "analysis_chart.png"  # 返回一个兜底路径（报告里会引用到）


# ============================================================
# 6. 工作流状态定义
# ============================================================
class AnalysisState(TypedDict):  # 所有节点共享的状态结构（TypedDict 仅做类型提示，运行时不校验）
    """数据分析系统的全局状态"""  # 状态在节点间按 key 传递
    user_query: str  # 用户原始自然语言需求（入口写入，全程不变）
    structured_goal: dict  # 需求解析结果：{metric, time_range, analysis_type}
    raw_data: pd.DataFrame  # 采集到的原始数据表（date + 指标值两列）
    analysis_result: dict  # 统计分析结果字典
    visualization_path: str  # 生成的图表文件路径
    final_report: str  # 最终生成的中文报告文本


# ============================================================
# 7. 需求解析智能体：demand_parser_agent
# ============================================================
def demand_parser_agent(state: AnalysisState) -> AnalysisState:  # 节点1：调用 LLM 把一句话需求解析成 JSON
    """将用户自然语言需求解析为结构化目标"""  # 输出写回 state["structured_goal"]
    print("\n[需求解析智能体] 正在解析用户需求...")  # 打印阶段标题
    print(f"📝 用户查询: {state['user_query']}")  # 回显用户输入，方便对照

    # 下面 prompt 的分段含义：
    #   第 1 段：给角色（需求分析助手）和任务（提取信息并返回 JSON）
    #   第 2 段：插入用户查询原文
    #   第 3-5 段：要求提取的三个字段：metric / time_range / analysis_type
    #   第 6-8 段：给出候选项，缩小模型输出空间，提高解析稳定性
    #   第 9 段：用 {{ }} 转义出示例 JSON 的字面大括号（f-string 里要写双大括号）
    #   第 10 段：强约束"只返回 JSON"，方便下面直接 json.loads
    prompt = f"""你是一个专业的需求分析助手。请从用户的查询中提取以下信息，并返回JSON格式：

用户查询: "{state['user_query']}"

请提取:
1. metric: 分析指标名称
2. time_range: 时间范围，格式为"YYYY-MM-DD-YYYY-MM-DD"
3. analysis_type: 分析类型

可能的指标: 销售额, 日活用户数, 订单量, 访问量, 转化率
可能的时间格式: 从用户查询中提取日期
可能的分析类型: 趋势分析, 均值计算, 峰值统计, 波动分析

返回格式示例:
{{
"metric": "销售额",
"time_range": "2025-01-01-2025-01-10",
"analysis_type": "趋势分析"
}}

只返回JSON，不要其他文本。"""

    try:  # 网络/解析/模型异常统一兜底，保证离线也能继续跑
        if llm is None:  # 离线模式：模型客户端没创建，直接抛异常进入下面的兜底分支
            raise RuntimeError("离线模式：未初始化 LLM，跳过模型调用")  # 主动抛错，复用统一的兜底逻辑

        response = llm.invoke(prompt)  # 同步调用模型，得到 AIMessage
        content = response.content.strip()  # 取出文本内容并去掉首尾空白/换行

        # 清理响应内容
        if content.startswith("```json"):  # 模型偶尔会把 JSON 包进 ```json 代码围栏
            content = content[7:-3].strip()  # 去掉开头 "```json"（7 字符）和结尾 "```"（3 字符），再清空白
        elif content.startswith("```"):  # 只包了 ``` 的情况
            content = content[3:-3].strip()  # 去掉首尾各 3 个反引号，再清空白

        # 模型有时会在 JSON 前后加一句"好的，结果如下："之类的说明文字，截取首尾大括号之间的内容
        if not content.startswith("{"):  # 如果第一个字符不是 "{"，说明前面有多余文字
            brace_start = content.find("{")  # 找第一个左大括号
            brace_end = content.rfind("}")  # 找最后一个右大括号
            if brace_start != -1 and brace_end > brace_start:  # 两个括号都存在且顺序正确
                content = content[brace_start:brace_end + 1]  # 截取出中间的 JSON 片段

        structured_goal = json.loads(content)  # 把 JSON 文本解析成 Python 字典
        if not isinstance(structured_goal, dict):  # 模型可能返回数组/字符串等非对象结构
            raise ValueError(f"模型返回的不是 JSON 对象: {type(structured_goal).__name__}")  # 抛错走兜底
    except Exception as e:  # Key 缺失/网络错误/JSON 解析失败等都在这里兜底
        print(f"[需求解析错误] 使用离线模式: {e}")  # 打印降级原因
        structured_goal = {  # 解析失败时用内置默认目标，保证后续节点仍有输入
            "metric": "销售额",  # 默认指标
            "time_range": "2025-01-01-2025-01-10",  # 默认时间范围
            "analysis_type": "趋势分析"  # 默认分析类型
        }

    state["structured_goal"] = structured_goal  # 把结构化目标写回状态，供下一个节点消费
    print(f"✅ 需求解析结果: {structured_goal}")  # 打印解析结果
    return state  # 节点约定：返回（更新后的）状态字典


# ============================================================
# 8. 数据采集智能体：data_collector_agent
# ============================================================
def data_collector_agent(state: AnalysisState) -> AnalysisState:  # 节点2：取数 + 画图
    """根据结构化目标调用工具采集数据"""  # 结果写回 state["raw_data"] 和 state["visualization_path"]
    print("\n[数据采集智能体] 正在采集数据...")  # 打印阶段标题

    goal = state.get("structured_goal") or {}  # 取结构化目标；None/空值统一成 {}，避免下面 None.get 报错
    if not isinstance(goal, dict):  # 极端情况下模型/上游给了非字典
        goal = {}  # 同样按空字典处理

    # 确保有必要的字段（缺字段时逐个兜底，尽量保留模型已给出的部分）
    if not goal or "metric" not in goal or "time_range" not in goal or "analysis_type" not in goal:  # 目标不完整
        print("[警告] 结构化目标不完整，使用默认值")  # 提示走了兜底
        goal = {  # 逐个字段用 get 兜底
            "metric": goal.get("metric") or "销售额",  # 指标缺失/为空时默认"销售额"
            "time_range": goal.get("time_range") or "2025-01-01-2025-01-10",  # 时间范围缺失时默认 10 天
            "analysis_type": goal.get("analysis_type") or "趋势分析"  # 分析类型缺失时默认趋势分析
        }
        state["structured_goal"] = goal  # 补齐后的目标写回状态，后续节点直接用

    # 调用数据采集工具
    try:  # 取数/画图异常兜底，保证图能继续走到分析/报告节点
        raw_data = fetch_data(metric=goal["metric"], time_range=goal["time_range"])  # 调工具拿数据表

        # 调用可视化工具生成图表
        viz_path = plot_data(data=raw_data, metric=goal["metric"])  # 调工具画图并拿到 PNG 路径

        # 更新状态
        state["raw_data"] = raw_data  # 数据表写入状态
        state["visualization_path"] = viz_path  # 图表路径写入状态

        print("✅ 数据采集完成")  # 打印成功标记
        print(f"   数据量: {len(raw_data)} 条记录")  # 打印记录条数
        # 打印时间范围：iloc[0]=第一行、iloc[-1]=最后一行，再格式化成 YYYY-MM-DD
        print(
            f"   时间范围: {raw_data['date'].iloc[0].strftime('%Y-%m-%d')} 到 {raw_data['date'].iloc[-1].strftime('%Y-%m-%d')}")
        print(f"   指标范围: {raw_data[goal['metric']].min()} 到 {raw_data[goal['metric']].max()}")  # 打印指标最小/最大值

    except Exception as e:  # 采集失败时只打印，不抛异常
        print(f"[数据采集错误] {e}")  # 打印错误摘要
        traceback.print_exc()  # 输出详细堆栈（traceback 已在文件顶部导入）

    return state  # 返回状态（即使失败也继续往下走）


# ============================================================
# 9. 数据分析智能体：data_analyst_agent
# ============================================================
def data_analyst_agent(state: AnalysisState) -> AnalysisState:  # 节点3：按分析类型做统计
    """对原始数据执行指定类型的分析"""  # 结果写回 state["analysis_result"]
    print("\n[数据分析智能体] 正在执行数据分析...")  # 打印阶段标题

    goal = state.get("structured_goal") or {}  # 取结构化目标（用 metric 和 analysis_type）
    data = state.get("raw_data")  # 取采集到的数据表；用 get 避免键缺失时 KeyError

    if data is None or len(data) == 0:  # 没数据就提前返回，避免后续统计报错
        print("[警告] 无可用数据，跳过分析")  # 提示跳过
        state["analysis_result"] = {"error": "无可用数据"}  # 写一个错误标记
        return state  # 直接结束本节点

    metric = goal.get("metric", "销售额")  # 要分析的指标列名（缺省用默认指标）
    analysis_type = goal.get("analysis_type", "趋势分析")  # 分析类型（决定走哪个分支）

    # 执行对应类型的分析
    analysis_result = {}  # 先放一个空字典，下面按分支填充

    if analysis_type == "趋势分析":  # 分支1：趋势分析（首尾对比 + 最大/最小/均值）
        start_val = float(data[metric].iloc[0])  # 起始值：第一个数据点
        end_val = float(data[metric].iloc[-1])  # 结束值：最后一个数据点
        change = end_val - start_val  # 变化量 = 结束 - 起始
        change_rate = (change / start_val * 100) if start_val != 0 else 0  # 变化率（%），起始为 0 时避免除零

        analysis_result = {  # 组装趋势分析结果
            "分析类型": "趋势分析",  # 结果类型
            # 嵌套条件表达式：>0 上升、<0 下降、等于 0 平稳
            "趋势方向": "上升" if change > 0 else "下降" if change < 0 else "平稳",
            "起始值": round(start_val, 2),  # 起始值保留 2 位小数
            "结束值": round(end_val, 2),  # 结束值保留 2 位小数
            "变化量": round(change, 2),  # 变化量保留 2 位小数
            "变化率": f"{change_rate:.2f}%",  # 变化率格式化成字符串
            "最大值": round(float(data[metric].max()), 2),  # 指标最大值
            "最小值": round(float(data[metric].min()), 2),  # 指标最小值
            "平均值": round(float(data[metric].mean()), 2),  # 指标平均值
            # idxmax 返回最大值所在的行索引，data.loc[该索引, "date"] 取对应日期
            "最大值日期": data.loc[data[metric].idxmax(), "date"].strftime("%Y-%m-%d"),
            # idxmin 同理，取最小值对应日期
            "最小值日期": data.loc[data[metric].idxmin(), "date"].strftime("%Y-%m-%d"),
            "数据点数": len(data)  # 数据点个数
        }
    elif analysis_type == "均值计算":  # 分支2：均值/离散程度统计
        analysis_result = {  # 组装均值计算结果
            "分析类型": "均值计算",  # 结果类型
            "平均值": round(float(data[metric].mean()), 2),  # 算术平均
            "中位数": round(float(data[metric].median()), 2),  # 中位数
            # 众数可能为空（没有重复值时无定义），为空则记 0，否则取第一个众数
            "众数": float(data[metric].mode()[0]) if not data[metric].mode().empty else 0,
            "标准差": round(float(data[metric].std()), 2),  # 标准差
            "方差": round(float(data[metric].var()), 2),  # 方差
            "最小值": round(float(data[metric].min()), 2),  # 最小值
            "最大值": round(float(data[metric].max()), 2),  # 最大值
            "极差": round(float(data[metric].max() - data[metric].min()), 2),  # 极差 = 最大 - 最小
            "数据点数": len(data)  # 数据点个数
        }
    elif analysis_type == "峰值统计":  # 分支3：峰值/谷值统计
        max_idx = data[metric].idxmax()  # 峰值所在行索引
        min_idx = data[metric].idxmin()  # 谷值所在行索引

        analysis_result = {  # 组装峰值统计结果
            "分析类型": "峰值统计",  # 结果类型
            "峰值": round(float(data[metric].max()), 2),  # 最大值
            "峰值日期": data.loc[max_idx, "date"].strftime("%Y-%m-%d"),  # 峰值出现日期
            "谷值": round(float(data[metric].min()), 2),  # 最小值
            "谷值日期": data.loc[min_idx, "date"].strftime("%Y-%m-%d"),  # 谷值出现日期
            "峰值与均值差": round(float(data[metric].max() - data[metric].mean()), 2),  # 峰值比均值高多少
            "谷值与均值差": round(float(data[metric].mean() - data[metric].min()), 2),  # 均值比谷值高多少
            # 波动率 = 标准差 / 均值；均值为 0 时记 "0%" 避免除零
            "波动率": f"{(data[metric].std() / data[metric].mean() * 100):.2f}%" if data[metric].mean() != 0 else "0%",
            "数据点数": len(data)  # 数据点个数
        }
    else:  # 其他/未知类型：做一份综合统计
        # 默认综合统计
        analysis_result = {  # 组装综合统计结果（嵌套字典）
            "分析类型": "综合统计分析",  # 结果类型
            "统计摘要": {  # 子字典：描述性统计
                "平均值": round(float(data[metric].mean()), 2),  # 算术平均
                "中位数": round(float(data[metric].median()), 2),  # 中位数
                "标准差": round(float(data[metric].std()), 2),  # 标准差
                "最小值": round(float(data[metric].min()), 2),  # 最小值
                "25%分位数": round(float(data[metric].quantile(0.25)), 2),  # 下四分位
                "50%分位数": round(float(data[metric].quantile(0.5)), 2),  # 中位数分位点
                "75%分位数": round(float(data[metric].quantile(0.75)), 2),  # 上四分位
                "最大值": round(float(data[metric].max()), 2)  # 最大值
            },
            "趋势指标": {  # 子字典：首尾变化情况
                "起始值": round(float(data[metric].iloc[0]), 2),  # 第一个数据点
                "结束值": round(float(data[metric].iloc[-1]), 2),  # 最后一个数据点
                "总变化": round(float(data[metric].iloc[-1] - data[metric].iloc[0]), 2),  # 结束 - 起始
                # 总变化率（%）：起始值为 0 时记 "0%"，否则算百分比并格式化；注意这里的表达式跨了两行
                "总变化率": f"{((data[metric].iloc[-1] - data[metric].iloc[0]) / data[metric].iloc[0] * 100):.2f}%" if
                data[metric].iloc[0] != 0 else "0%"
            }
        }

    state["analysis_result"] = analysis_result  # 分析结果写回状态
    print("✅ 数据分析完成")  # 打印成功标记
    for key, value in analysis_result.items():  # 遍历结果逐项打印
        if isinstance(value, dict):  # 嵌套字典（如综合统计）就再展开一层
            print(f"   {key}:")  # 打印子标题
            for k, v in value.items():  # 遍历子字典
                print(f"     {k}: {v}")  # 打印子项
        else:  # 普通值直接打印
            print(f"   {key}: {value}")  # 打印单项结果

    return state  # 返回状态


# ============================================================
# 10. 报告生成智能体：report_generator_agent
# ============================================================
def report_generator_agent(state: AnalysisState) -> AnalysisState:  # 节点4：把结果拼成中文报告
    """整合所有结果生成自然语言报告"""  # 结果写回 state["final_report"]
    print("\n[报告生成智能体] 正在生成最终报告...")  # 打印阶段标题

    try:  # 报告拼接过程异常兜底，保证最终一定有一份输出
        goal = state.get("structured_goal") or {}  # 取结构化目标（报告基本信息）；None 兜底成 {}
        result = state.get("analysis_result") or {}  # 取统计分析结果；None 兜底成 {}
        viz_path = state.get("visualization_path")  # 取图表路径
        raw_data = state.get("raw_data")  # 取原始数据（可能是 None，下面是判空后的安全访问）

        # 初始化 report 变量
        report = ""  # 报告正文累计变量，下面用 += 逐段拼接

        # 报告头（标题 + 需求概述 + 核心分析结论标题）无条件拼接：
        # 原代码只在 OFFLINE_MODE 里拼这段，导致在线模式生成的报告没有标题和"一、需求概述"。
        report = f"""📊 数据分析报告
{'=' * 60}

📋 一、需求概述
   用户需求: {state.get('user_query', '未知')}
   分析指标: {goal.get('metric', '未知')}
   时间范围: {goal.get('time_range', '未知')}
   分析类型: {goal.get('analysis_type', '未知')}

📈 二、核心分析结论"""

        if "趋势方向" in result:  # 趋势分析分支：按固定字段组织结论段
            report += f"""
   整体趋势: {result.get('趋势方向', '未知')}
   起始数值: {result.get('起始值', 0)}
   结束数值: {result.get('结束值', 0)}
   变化幅度: {result.get('变化量', 0)} ({result.get('变化率', '0%')})
   峰值表现: {result.get('最大值日期', '未知')} 达到峰值 {result.get('最大值', 0)}
"""
        else:  # 其他分析类型：把结果字典逐项展开成 "key: value"
            for key, value in result.items():  # 遍历分析结果
                if isinstance(value, dict):  # 嵌套字典再展开一层
                    report += f"\n   {key}:"  # 子标题
                    for k, v in value.items():  # 遍历子项
                        report += f"\n     {k}: {v}"  # 拼接子项
                else:  # 普通值直接拼接
                    report += f"\n   {key}: {value}"  # 拼接单项

        # 三、数据概览：先算好"是否有数据/是否有该指标列"，避免格式化表达式里塞太长的条件
        has_data = raw_data is not None and not raw_data.empty  # 数据表存在且非空
        metric_name = goal.get("metric", "指标")  # 报告里展示的指标名
        has_metric = has_data and metric_name in raw_data.columns  # 指标列是否真的存在
        avg_text = f"{raw_data[metric_name].mean():.2f}" if has_metric else "0.00"  # 平均值文本
        std_text = f"{raw_data[metric_name].std():.2f}" if has_metric else "0.00"  # 标准差文本

        # 下面模板的分段含义：
        #   "三、数据概览"：数据点数量、时间跨度、均值/标准差摘要（数据为空时全部走 else 兜底值）
        #   "四、可视化说明"：图表路径、图表内容说明、报告生成时间
        #   "五、业务建议"：标题，内容在下面按趋势方向追加
        report += f"""

📊 三、数据概览
   数据点数量: {len(raw_data) if has_data else 0}
   时间跨度: {raw_data['date'].iloc[0].strftime('%Y-%m-%d') if has_data else '未知'} 至 {raw_data['date'].iloc[-1].strftime('%Y-%m-%d') if has_data else '未知'}
   数据摘要: 平均值 {avg_text}, 标准差 {std_text}

📸 四、可视化说明
   图表文件: {viz_path if viz_path else 'analysis_chart.png'}
   图表内容: 包含{metric_name}的趋势线和柱状图对比
   分析时间: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}

💡 五、业务建议"""

        if "趋势方向" in result:  # 趋势分析：按上升/下降/平稳给不同建议
            trend = result.get("趋势方向", "平稳")  # 取出趋势方向
            if trend == "上升":  # 上升趋势的建议
                report += "\n   1. 数据呈上升趋势，建议继续保持当前策略"  # 建议1
                report += "\n   2. 关注峰值日期的成功因素，尝试复现"  # 建议2
                report += "\n   3. 考虑扩大优势，加大投入"  # 建议3
            elif trend == "下降":  # 下降趋势的建议
                report += "\n   1. 数据呈下降趋势，需要关注原因"  # 建议1
                report += "\n   2. 建议分析谷值日期的异常因素"  # 建议2
                report += "\n   3. 考虑调整策略，挽回趋势"  # 建议3
            else:  # 平稳趋势的建议
                report += "\n   1. 数据相对平稳，建议探索新的增长点"  # 建议1
                report += "\n   2. 可考虑A/B测试优化策略"  # 建议2
        else:  # 非趋势分析：给通用建议
            report += "\n   1. 基于当前数据分析，建议持续监控关键指标"  # 建议1
            report += "\n   2. 重点关注波动较大的时间段"  # 建议2
            report += "\n   3. 建议定期进行类似分析，追踪变化趋势"  # 建议3

        report += "\n\n🔍 六、后续建议"  # 追加"六、后续建议"标题
        report += "\n   1. 可扩展分析维度，如同比、环比对比"  # 后续建议1
        report += "\n   2. 建议结合其他业务指标进行综合分析"  # 后续建议2
        report += "\n   3. 设置数据监控告警，及时发现异常"  # 后续建议3

        report += f"\n\n{'=' * 60}"  # 结尾再画一条 60 字符分隔线
        report += "\n📄 报告生成完成"  # 结尾落款

        state["final_report"] = report  # 报告写入状态，供入口打印
    except Exception as e:  # 任何拼接异常都降级成一条错误说明，保证有输出
        print(f"[报告生成错误] {e}")  # 打印错误原因
        state["final_report"] = f"报告生成失败: {str(e)}\n\n原始结果: {state.get('analysis_result', {})}"  # 错误报告

    return state  # 返回状态


# ============================================================
# 11. 构建工作流图
# ============================================================
def build_analysis_graph():  # 工厂函数：建图并返回编译后的可执行对象（类型为 CompiledStateGraph）
    """构建数据分析多智能体协作图"""  # 图结构为纯线性四节点
    # 1. 初始化状态图
    graph_builder = StateGraph(AnalysisState)  # 绑定状态类型 AnalysisState

    # 2. 添加智能体节点
    graph_builder.add_node("demand_parser", demand_parser_agent)  # 节点1：需求解析
    graph_builder.add_node("data_collector", data_collector_agent)  # 节点2：数据采集 + 可视化
    graph_builder.add_node("data_analyst", data_analyst_agent)  # 节点3：统计分析
    graph_builder.add_node("report_generator", report_generator_agent)  # 节点4：报告生成

    # 3. 定义节点流转规则
    graph_builder.set_entry_point("demand_parser")  # 入口：需求解析
    graph_builder.add_edge("demand_parser", "data_collector")  # 解析 → 采集（固定边）
    graph_builder.add_edge("data_collector", "data_analyst")  # 采集 → 分析（固定边）
    graph_builder.add_edge("data_analyst", "report_generator")  # 分析 → 报告（固定边）
    graph_builder.add_edge("report_generator", END)  # 报告 → 结束

    # 4. 编译图
    return graph_builder.compile()  # 编译成可 invoke 的 CompiledStateGraph


# 构建协作图
analysis_graph = build_analysis_graph()  # 模块级构建一次，主程序直接复用

# ============================================================
# 12. 执行入口
# ============================================================
if __name__ == "__main__":  # 仅直接运行本文件时执行（被 import 时不跑测试）
    # 输入用户需求
    # 下面 3 条是示例需求（覆盖"明确日期+销售额""模糊时间+用户活跃""订单量均值+峰值"三类）
    user_queries = [
        "请分析2025年1月1日到2025年1月10日的日销售额趋势，生成分析报告和趋势图",
        "帮我看看最近一周的用户活跃度数据，做趋势分析",
        "分析上个月的订单量，计算平均值和峰值"
    ]

    user_query = user_queries[0]  # 使用第一个查询

    print("\n" + "🚀" * 20)  # 打印 20 个火箭当分隔线
    print("  多智能体数据分析系统启动")  # 启动横幅
    print("🚀" * 20)  # 结束分隔线
    print(f"模式: {'离线模式' if OFFLINE_MODE else '在线模式（DeepSeek 网关）'}")  # 显示当前模式（修复：原文案写成阿里云百炼）
    print(f"查询: {user_query}")  # 显示本次分析需求
    print("-" * 60)  # 60 个短横线分隔

    # 运行协作流程
    try:  # 整图执行异常兜底，打印堆栈后不抛出
        initial_state = {  # 初始状态：只有用户查询有值，其余留空由节点填充
            "user_query": user_query,  # 用户需求文本
            "structured_goal": None,  # 待需求解析写入
            "raw_data": None,  # 待数据采集写入
            "analysis_result": None,  # 待数据分析写入
            "visualization_path": None,  # 待可视化写入
            "final_report": None  # 待报告生成写入
        }

        result = analysis_graph.invoke(initial_state)  # 同步跑完整张图，拿到最终状态

        # 输出最终结果
        print("\n" + "✅" * 20)  # 成功分隔线
        print("  分析完成")  # 完成横幅
        print("✅" * 20)  # 结束分隔线
        print(result["final_report"])  # 打印最终生成的报告

        if result.get("visualization_path"):  # 有图表路径就提示用户去看图
            print(f"\n📈 可视化图表已保存至: {result['visualization_path']}")  # 图表路径
            print("   请查看当前目录下的PNG文件")  # 提示位置

        # 显示前几行数据
        if result.get("raw_data") is not None and not result["raw_data"].empty:  # 有数据才预览
            print("\n📊 原始数据预览（前5行）：")  # 预览标题
            print(result["raw_data"].head())  # 前 5 行数据表
            print("\n📈 数据统计摘要：")  # 摘要标题
            print(result["raw_data"].describe())  # pandas 描述性统计（count/mean/std/min/分位数/max）

    except Exception as e:  # 捕获任何执行异常
        print(f"\n❌ 执行出错: {e}")  # 打印错误摘要
        traceback.print_exc()  # 输出堆栈便于排查（traceback 已在文件顶部导入）