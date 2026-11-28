"""
data-analysis-with-recovery.py — 数据分析工作流：异常恢复与断点续跑（第 06 章 · 案例二）

改造自 LangGraph-Dev-AI-Agent-Code/第7章/Data_analysis_workflow_with_exception_recovery.py。

图结构（线性四步）：
    START → read_data → clean_data → generate_report → visualize_data → END

本章要讲的核心是「失败之后怎么办」，所以这里故意让第一个节点可能抛异常：
    --fail-once        第一次运行必定抛异常，用来演示断点续跑（默认走成功路径）
    --fail-rate 0.5    按概率抛异常，模拟线上偶发故障
恢复时换掉失败节点的实现（fixed_read_data）、复用同一个 thread_id，然后 invoke(None, config)
从检查点续跑——这就是 LangGraph 的「代码修复 + 状态恢复」组合拳。

两套持久化并存，各自解决不同问题：
    MemorySaver       框架级检查点，每个 super-step 自动落一份，管「同进程内的断点续跑」
    本地 JSON 快照    教材版的「人肉快照」，管「进程退出后还能把状态捞回来」

产物目录：06状态持久化与断点续跑/.artifacts/analysis_checkpoints/<thread_id>.json

运行：
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\data-analysis-with-recovery.py" --mock
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\data-analysis-with-recovery.py" --mock --fail-once
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\data-analysis-with-recovery.py"

环境变量（项目根目录 .env）：
    LLM_API_KEY 或 deepseek_API_KEY、LLM_BASE_URL、LLM_MODEL
    没有密钥时自动降级为离线报告，不会崩在启动阶段。
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock / --fail-once / --fail-rate
import json  # 本地快照的读写
import os  # 环境变量
import random  # --fail-rate 随机故障
import sys  # 退出码
from pathlib import Path  # 用绝对路径定位产物目录，不受工作目录影响
from typing import Optional, TypedDict  # 状态字段类型

from dotenv import load_dotenv  # 加载 .env
from langchain_core.output_parsers import StrOutputParser  # AIMessage → str
from langchain_core.prompts import PromptTemplate  # 报告提示词模板
from langchain_openai import ChatOpenAI  # OpenAI 兼容客户端
from langgraph.checkpoint.memory import MemorySaver  # 内存版检查点器
from langgraph.graph import END, StateGraph  # 状态图构建器 + 终止常量

# ============================================================
# 2. 环境变量与路径
# ============================================================
load_dotenv()  # 从脚本目录向上找仓库根 .env

DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"  # 团队网关默认地址
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"  # 团队默认模型

# 所有运行产物统一落到章节目录下的 .artifacts（已被章节目录的 .gitignore 排除）
ARTIFACT_DIR = Path(__file__).resolve().parent / ".artifacts"  # 第 06 章产物根目录
SNAPSHOT_DIR = ARTIFACT_DIR / "analysis_checkpoints"  # 本地 JSON 快照目录

THREAD_ID = "analysis_task_001"  # 固定 thread_id：同一任务多次运行共享同一条检查点链


# ============================================================
# 3. 定义状态结构
# ============================================================
class DataAnalysisState(TypedDict):
    """四个节点共享的状态；每个字段都允许为 None，方便从快照恢复时字段齐全。"""

    data: Optional[str]  # 原始数据（read_data）
    cleaned_data: Optional[str]  # 清洗后数据（clean_data）
    report: Optional[str]  # 分析报告（generate_report）
    error: Optional[str]  # 最近一次异常信息；正常时为 None
    progress: str  # 进度：init → data_read → data_cleaned → report_generated → done
    visualize_desc: Optional[str]  # 可视化描述（visualize_data）


# ============================================================
# 4. 运行时配置（在线 / 离线）
# ============================================================
class RuntimeConfig:
    """在线模式持有 ChatOpenAI 实例；离线模式只用模板拼报告。"""

    def __init__(self, mock: bool):
        api_key = os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")  # 密钥优先级
        self.mock = mock  # 是否离线
        self.model = os.getenv("LLM_MODEL", DEFAULT_MODEL)  # 展示用
        self.llm = None  # 在线模式才是 ChatOpenAI
        if not mock:  # 离线时绝不创建客户端，避免没有密钥就抛异常
            self.llm = ChatOpenAI(
                model=self.model,  # 模型名
                api_key=api_key,  # 密钥
                base_url=os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),  # 网关地址
                temperature=0.3,  # 报告生成允许一点发挥
            )


RUNTIME: Optional[RuntimeConfig] = None  # main() 里初始化


# ============================================================
# 5. 可控故障计划（替代教材里写死的 1/2 概率 random）
# ============================================================
class FailurePlan:
    """把「必失败一次」「按概率失败」两种模式收敛成一个判断函数。"""

    def __init__(self, fail_once: bool, fail_rate: float):
        self.remaining_failures = 1 if fail_once else 0  # --fail-once 只预支一次失败
        self.fail_rate = fail_rate  # --fail-rate 的概率，0 表示不随机失败

    def should_fail(self) -> bool:
        """返回 True 表示本次 read_data 应该抛异常。"""
        if self.remaining_failures > 0:  # 优先消耗 --fail-once 的名额
            self.remaining_failures -= 1
            return True
        return self.fail_rate > 0 and random.random() < self.fail_rate  # 随机故障


FAIL_PLAN: Optional[FailurePlan] = None  # main() 里初始化


# ============================================================
# 6. 提示词模板
# ============================================================
# 报告模板：占位符只有 {cleaned_data}，模板内部不写注释
REPORT_PROMPT = PromptTemplate(
    template="""请基于清洗后的用户行为数据生成分析报告：
数据：{cleaned_data}
报告要求：包含趋势分析、关键指标解读，字数200字左右。
报告：""",
    input_variables=["cleaned_data"],
)


# 离线模式用的固定报告：从数据行数出发，给出一段结构完整的中文分析
MOCK_REPORT_TEMPLATE = (
    "本次分析覆盖 {rows} 行用户行为数据。访问量在 1000~1200 之间波动，12-02 达到峰值，"
    "说明当天投放或活动带来了明显增量；转化率稳定在 5.2%~5.5%，客单价在 199~210 元之间小幅上行，"
    "整体呈现「流量增长没有被转化率稀释、付费意愿同步抬升」的健康态势。"
    "建议保持当前投放节奏，重点复盘 12-02 的渠道来源，并持续跟踪转化率与客单价能否同步提升。"
)


# ============================================================
# 7. 本地 JSON 快照（教材版：与框架无关的「人肉持久化」）
# ============================================================
def save_state_to_file(state: dict, thread_id: str) -> Path:
    """把当前状态整体写到 .artifacts/analysis_checkpoints/<thread_id>.json。"""
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)  # 目录不存在就创建（含父目录）
    path = SNAPSHOT_DIR / f"{thread_id}.json"  # 一个 thread 一份快照
    with open(path, "w", encoding="utf-8") as file_handle:  # 覆盖写
        json.dump(state, file_handle, ensure_ascii=False, indent=2)  # 中文不转义，缩进便于阅读
    return path  # 返回路径，方便打印


def load_state_from_file(thread_id: str) -> Optional[dict]:
    """读取本地快照；没有就返回 None，不抛异常。"""
    path = SNAPSHOT_DIR / f"{thread_id}.json"  # 与保存路径保持一致
    if not path.exists():  # 首次运行
        return None
    with open(path, "r", encoding="utf-8") as file_handle:  # 读 UTF-8
        return json.load(file_handle)


# ============================================================
# 8. 节点函数
# ============================================================
# 固定的测试数据：三天的访问量 / 转化率 / 客单价
SAMPLE_DATA = """用户行为数据：
    日期,访问量,转化率,客单价
    2025-12-01,1000,5.2%,199
    2025-12-02,1200,5.5%,210
    2025-12-03,1100,5.3%,205
    """


def read_data(state: DataAnalysisState) -> dict:
    """节点 1：读取数据；按 FailurePlan 决定是否模拟一次读取失败。"""
    if FAIL_PLAN.should_fail():  # 演示故障：故意抛异常，让图停在 read_data
        raise RuntimeError("数据读取失败：文件不存在（本次为演示故障）")
    return {"data": SAMPLE_DATA, "progress": "data_read", "error": None}  # 正常返回


def fixed_read_data(state: DataAnalysisState) -> dict:
    """修复版节点 1：去掉故障注入，保证 100% 成功；断点续跑时用它替换 read_data。"""
    return {"data": SAMPLE_DATA, "progress": "data_read", "error": None}


def clean_data(state: DataAnalysisState) -> dict:
    """节点 2：清洗数据（去空行、去行首尾空白）。"""
    if not state["data"]:  # 前置条件检查：没有原始数据就明确报错
        raise ValueError("无原始数据，清洗失败")
    lines = [line.strip() for line in state["data"].split("\n") if line.strip()]  # 逐行清洗
    cleaned_data = "\n".join(lines)  # 重新拼回多行文本
    return {"cleaned_data": cleaned_data, "progress": "data_cleaned", "error": None}


def generate_report(state: DataAnalysisState) -> dict:
    """节点 3：生成分析报告；在线走大模型，离线走模板。"""
    if RUNTIME.mock:  # 离线：按清洗后的行数套固定报告
        rows = len([line for line in state["cleaned_data"].split("\n") if line.strip()])
        report = MOCK_REPORT_TEMPLATE.format(rows=rows)
    else:  # 在线：PromptTemplate → ChatOpenAI → StrOutputParser
        report_chain = REPORT_PROMPT | RUNTIME.llm | StrOutputParser()
        report = report_chain.invoke({"cleaned_data": state["cleaned_data"]}).strip()
        if report.startswith("报告："):  # 模型偶尔把提示词里的标签也带回来，去掉更干净
            report = report[len("报告："):].strip()
    return {"report": report, "progress": "report_generated", "error": None}


def visualize_data(state: DataAnalysisState) -> dict:
    """节点 4：生成可视化描述（本章只演示流程，不真的画图）。"""
    visualize_desc = "可视化图表：访问量趋势折线图、转化率柱状图、客单价饼图"
    return {"visualize_desc": visualize_desc, "progress": "done", "error": None}


# ============================================================
# 9. 构建状态图
# ============================================================
def build_analysis_graph(checkpointer, read_data_func=read_data):
    """编译图；read_data_func 可替换，用来演示「修 bug 后重新编译」。"""
    graph_builder = StateGraph(DataAnalysisState)  # 绑定状态
    graph_builder.add_node("read_data", read_data_func)  # 节点 1（可注入成功版/故障版）
    graph_builder.add_node("clean_data", clean_data)  # 节点 2
    graph_builder.add_node("generate_report", generate_report)  # 节点 3
    graph_builder.add_node("visualize_data", visualize_data)  # 节点 4
    graph_builder.set_entry_point("read_data")  # 入口
    graph_builder.add_edge("read_data", "clean_data")  # 固定边
    graph_builder.add_edge("clean_data", "generate_report")  # 固定边
    graph_builder.add_edge("generate_report", "visualize_data")  # 固定边
    graph_builder.add_edge("visualize_data", END)  # 结束
    return graph_builder.compile(checkpointer=checkpointer)  # 挂上检查点器


# ============================================================
# 10. 主流程：跑一次 → 失败则恢复
# ============================================================
def run_with_recovery() -> int:
    """完整演示：第一次运行可能失败，然后从检查点续跑；成功则无需恢复。"""
    checkpointer = MemorySaver()  # 同进程内的检查点存储，按 thread_id 区分
    config = {"configurable": {"thread_id": THREAD_ID}}  # 本次任务的配置
    graph = build_analysis_graph(checkpointer, read_data_func=read_data)  # 带故障注入的图

    # 从本地快照恢复初始状态（跨进程持久化的那半边）
    saved_state = load_state_from_file(THREAD_ID)
    if saved_state and saved_state.get("progress") == "failed":
        # 只有「上次没跑完」的快照才值得接着用；已完成的快照只做提示
        print(f"=== 发现上次失败的本地快照：{SNAPSHOT_DIR / (THREAD_ID + '.json')} ===")
        print("    本次从快照字段继续，已完成的部分不重算 ===")
        initial_state = saved_state  # 快照里字段齐全，直接作为输入
    else:
        if saved_state:
            print("=== 发现上次已完成的快照（进度=%s），本次开始新任务 ===" % saved_state.get("progress"))
        else:
            print("=== 未发现本地快照，使用初始状态 ===")
        initial_state = {  # 字段必须与 TypedDict 对齐，避免下游 KeyError
            "progress": "init",
            "error": None,
            "data": None,
            "cleaned_data": None,
            "report": None,
            "visualize_desc": None,
        }

    # ---------- 第一次运行 ----------
    print("\n=== 第一次运行 ===")
    failed = False  # 记录本次是否触发故障
    current_state = dict(initial_state)  # 复制一份，异常时用来写失败快照
    try:
        current_state = graph.invoke(initial_state, config=config)  # 同步跑完四步
        snapshot_path = save_state_to_file(current_state, THREAD_ID)  # 成功后落快照
        print("✅ 第一次运行成功（未触发故障）")
        print(f"   检查点与快照已保存：{snapshot_path}")
    except Exception as exc:  # 节点里抛出的异常会从 invoke 冒出来
        failed = True
        print(f"❌ 第一次运行失败：{type(exc).__name__}: {exc}")
        current_state["error"] = str(exc)  # 把异常信息写进状态
        current_state["progress"] = "failed"  # 标记失败进度
        snapshot_path = save_state_to_file(current_state, THREAD_ID)  # 失败也要落快照
        print(f"   失败快照已保存：{snapshot_path}")
        # 看一眼框架自己留下了什么：MemorySaver 已经把上一个 super-step 存下了
        checkpoint_state = graph.get_state(config)
        print(f"   框架检查点里的值：{checkpoint_state.values}")
        print(f"   下一步待执行的节点：{checkpoint_state.next}")
        print(f"   检查点元数据：{checkpoint_state.metadata}")

    # ---------- 断点续跑 ----------
    print("\n=== 断点续跑 ===")
    if not failed:
        print("本次运行成功，无需恢复。加 --fail-once 可以演示「失败 → 恢复」全过程。")
        final_state = current_state  # 直接用第一次的结果
    else:
        # 关键点 1：换掉失败节点的实现（相当于发布了一次 bugfix）
        recovery_graph = build_analysis_graph(checkpointer, read_data_func=fixed_read_data)
        # 关键点 2：invoke(None, config) —— 不传新输入，从该 thread 的最新检查点继续
        final_state = recovery_graph.invoke(None, config=config)
        if final_state is None:  # 理论上不会发生；兜底防止空结果
            print("⚠️  没有可恢复的检查点，改用本地快照重跑")
            final_state = recovery_graph.invoke(load_state_from_file(THREAD_ID), config=config)
        final_snapshot = save_state_to_file(final_state, THREAD_ID)  # 成功后再落一次快照
        print("✅ 断点续跑成功")
        print(f"   最终快照：{final_snapshot}")

    # ---------- 结果 ----------
    print("\n=== 执行结果 ===")
    print(f"进度：{final_state['progress']}")
    print(f"清洗后数据：{final_state['cleaned_data']}")
    print(f"分析报告：{final_state['report']}")
    print(f"可视化描述：{final_state['visualize_desc']}")

    # 顺带展示检查点链：MemorySaver 每跑一个 super-step 就会留一条
    history = list(graph.get_state_history(config))  # 从新到旧
    print(f"\n检查点数量（MemorySaver）：{len(history)}")
    print(f"最新检查点 step：{graph.get_state(config).metadata.get('step')}")
    return 0  # 正常结束


# ============================================================
# 11. 入口
# ============================================================
def main() -> int:
    global RUNTIME, FAIL_PLAN  # 节点函数读取的两个全局对象
    parser = argparse.ArgumentParser(description="LangGraph 数据分析工作流：异常恢复与断点续跑")
    parser.add_argument("--mock", action="store_true", help="离线模式：不调用大模型，用模板生成报告")
    parser.add_argument("--fail-once", action="store_true", help="第一次运行必定抛异常，用于演示断点续跑")
    parser.add_argument("--fail-rate", type=float, default=0.0, help="read_data 随机失败概率（0~1，默认 0）")
    args = parser.parse_args()

    if not 0.0 <= args.fail_rate <= 1.0:  # 参数校验，避免写出奇怪的演示
        parser.error("--fail-rate 必须在 0~1 之间")

    mock = args.mock  # 用户显式要求离线
    if not mock and not (os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")):
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        mock = True
    RUNTIME = RuntimeConfig(mock=mock)  # 初始化运行时
    FAIL_PLAN = FailurePlan(args.fail_once, args.fail_rate)  # 初始化故障计划

    mode_text = "离线 mock" if mock else f"在线大模型 {RUNTIME.model}"
    fail_text = "--fail-once（第一次必失败）" if args.fail_once else f"--fail-rate {args.fail_rate}"
    print("=" * 56)
    print(f"数据分析工作流｜模式：{mode_text}｜故障：{fail_text}")
    print(f"thread_id：{THREAD_ID}")
    print("=" * 56)
    return run_with_recovery()  # 进入主流程


if __name__ == "__main__":
    sys.exit(main())  # 返回退出码
