"""旅游规划入口，支持 Gradio、终端自测和离线模式。"""

import argparse  # 读取命令行参数。
import os  # 配置 Gradio 临时目录。
import re  # 验证恢复偏好用的随机标识。
import sqlite3  # 区分数据库故障与编程错误。
from datetime import date  # 为自测提供固定时间基准。
from pathlib import Path  # 定位章内临时自测目录。
from tempfile import TemporaryDirectory  # 自测数据在退出时自动清理。

from dotenv import load_dotenv  # 默认发现项目根目录配置。

from graph import TravelPlanState, build_graph, extract_preferences  # 运行图和识别本轮偏好。
from llm import PlannerLLM, init_llm  # 按配置选择运行模式。
from memory import ARTIFACTS_DIR, DEFAULT_PREFERENCES, ConversationBufferMemory, HumanMessage, UserPreferenceStore
from tools import TravelTools  # 注入地图和预算工具。


SELFTEST_TODAY = date(2026, 1, 15)  # 固定示例基准，跨日复现自测输出。
SELFTEST_CASES = (
    ("北京 3 天历史景点，顺便看看天气", "北京", 3, ("get_city_adcode", "get_real_time_weather", "get_city_attractions")),
    ("上海 2 天美食，预算 5000", "上海", 2, ("get_city_adcode", "get_city_attractions", "get_travel_budget")),
    ("帮我规划杭州行程，带老人", "杭州", 3, ()),
)


class TravelPlanner:
    """为每个请求组合短期会话、长期偏好与图状态。"""

    def __init__(self, llm: PlannerLLM, tools: TravelTools, store: UserPreferenceStore | None):
        self.graph = build_graph(llm, tools.executor())  # 构建并复用已编译的图。
        self.store = store  # 可用时持久化本轮显式偏好。

    def plan(self, prompt: str, memory: ConversationBufferMemory, *, today: date | None = None) -> TravelPlanState:
        """读取旧偏好，使用本轮偏好覆盖，再执行并记录成功结果。"""
        preferences = DEFAULT_PREFERENCES.copy()  # 每轮从干净默认值开始。
        notice = ""  # 数据库故障时的可见提示。
        if self.store is not None:
            try:
                preferences = self.store.get_preferences(memory.session_id)
            except sqlite3.Error:
                notice = "读取长期偏好失败，本轮使用可用的本地设置。"
        current = extract_preferences(prompt)  # 只保存明确出现的偏好字段。
        preferences.update(current)  # 当前请求优先于旧偏好。
        history = memory.load_memory_variables()["chat_history"]  # 获取独立列表快照。
        state = self.graph.invoke({
            "messages": [*history, HumanMessage(content=prompt)],
            "user_id": memory.session_id,
            "today": today or date.today(),
            "preferences": preferences,
        })
        if self.store is not None and current:  # 只在本轮解析到偏好时写库。
            try:
                self.store.save_preferences(memory.session_id, current)
            except sqlite3.Error:
                notice = "写入长期偏好失败，本轮行程仍已生成。"
        memory.add_turn(prompt, state["current_plan"])  # 每轮只追加一次完整问答。
        if notice:
            state["error"] = " ".join(filter(None, (state["error"], notice)))
        return state

    def clear(self, memory: ConversationBufferMemory) -> str:
        """清空当前偏好身份对应的 SQLite 记录及本会话消息。"""
        if self.store is not None:
            try:
                self.store.clear_preferences(memory.session_id)
            except sqlite3.Error:
                return "清空长期偏好失败，请稍后重试。"
        memory.clear()  # 同时清除本页面的上下文。
        return "已清空当前会话与偏好。"


def run_selftest(llm: PlannerLLM, tools: TravelTools) -> int:
    """运行三条互相隔离的案例并打印可复核的关键字段。"""
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)  # 将临时自测库限制在章内。
    with TemporaryDirectory(prefix="selftest-", dir=ARTIFACTS_DIR) as directory:
        planner = TravelPlanner(llm, tools, UserPreferenceStore(Path(directory) / "user_preferences.db"))
        for prompt, expected_city, expected_days, expected_tools in SELFTEST_CASES:
            state = planner.plan(prompt, ConversationBufferMemory(), today=SELFTEST_TODAY)
            city, days, results = state["city"], state["days"], state["tool_results"]
            if (city, days, tuple(results)) != (expected_city, expected_days, expected_tools) or not state["current_plan"]:
                print("❌ 自测失败：识别结果、工具路径或行程内容不符合预期。")
                return 1
            calls = "、".join(f"{name}({result.source})" for name, result in results.items()) or "无（直接生成）"
            first = state["current_plan"].splitlines()[0]  # 只展示首行，在线正文允许变化。
            print(f"{city} | {state['check_in']} 至 {state['check_out']}（{days}天） → {calls} → {first}")
            notices = dict.fromkeys(filter(None, [state["error"], *(result.notice for result in results.values())]))
            print(f"  行程来源：{state['plan_source']}" + (f" | {' '.join(notices)}" if notices else ""))
    print("✅ 自测完成：3 条用例全部通过。")
    return 0


def create_gradio_interface(gr, planner: TravelPlanner):
    """用页面级 State 隔离短期记忆，恢复码用于读取同一长期偏好。"""
    with gr.Blocks(title="旅行规划智能体", analytics_enabled=False) as demo:
        gr.Markdown("# 旅行规划智能体")  # 使用简短页面标题。
        memory_state = gr.State(value=None)  # 每个会话第一次提交时初始化自己的对象。
        with gr.Row():
            prompt = gr.Textbox(label="旅行需求", placeholder="例如：上海 2 天美食，预算 5000", lines=3)
            resume_code = gr.Textbox(label="偏好恢复码（可选）", info="自行保存，用于恢复长期偏好。持码者可读取或清除此偏好。")
        with gr.Row():
            submit = gr.Button("生成旅行计划", variant="primary")  # 提交当前需求。
            clear = gr.Button("清空会话与偏好")  # 清空当前页面关联的偏好。
        output = gr.Textbox(label="旅行计划", lines=18, interactive=False)  # 素材与结果用纯文本显示。

        def submit_handler(text, code, memory):
            """仅在新会话或显式切换恢复码时创建新短期历史。"""
            text, code = (text or "").strip(), (code or "").strip().lower()
            if not text or len(text) > 2000:
                return "请输入 1–2000 字的旅行需求。", memory, code
            if code and not re.fullmatch(r"[0-9a-f]{32}", code):
                return "恢复码格式无效，请使用之前保存的恢复码或留空。", memory, code
            if memory is None or (code and code != memory.session_id):
                memory = ConversationBufferMemory(code or None)  # 无码时各页面会话生成不同身份。
            state = planner.plan(text, memory)
            results = state["tool_results"].values()
            notices = list(dict.fromkeys(filter(None, [state["error"], *(result.notice for result in results)])))
            details = [f"[{result.source}] {result.text}" for name, result in state["tool_results"].items() if name != "get_city_adcode"]
            report = "\n\n".join([*notices, state["current_plan"], *details])
            return report, memory, memory.session_id

        def clear_handler(memory):
            """清空当前这页已关联的身份。"""
            if memory is None:
                return "当前会话暂无可清空的偏好。", None
            return planner.clear(memory), memory

        # 使用相同的串行队列，防止同一页面的清空与生成互相覆盖。
        submit.click(submit_handler, [prompt, resume_code, memory_state], [output, memory_state, resume_code], concurrency_id="travel")
        clear.click(clear_handler, [memory_state], [output, memory_state], concurrency_id="travel")
    return demo


def main(argv: list[str] | None = None) -> int:
    """解析参数，按需启动模型、工具和 Gradio。"""
    parser = argparse.ArgumentParser(description="模块化旅游规划智能体")
    parser.add_argument("--mock", action="store_true", help="离线模板和模拟工具")
    parser.add_argument("--selftest", action="store_true", help="运行三条终端用例")
    parser.add_argument("--port", type=int, default=7860, help="Gradio 监听端口，默认 7860")
    args = parser.parse_args(argv)  # 保持入口可测试。
    if not 1 <= args.port <= 65535:
        parser.error("端口必须在 1–65535 之间。")
    if not args.mock:
        load_dotenv()  # 仓库默认从项目祖先目录加载环境变量。
    llm = init_llm(args.mock)  # 无模型密钥时自动切换为离线。
    tools = TravelTools(mock=llm.client is None)  # 完全离线时不触发高德 HTTP。
    print(f"旅行规划智能体｜模型：{llm.mode}｜地图：{'高德（失败时模拟）' if tools.api_key else '模拟'}")
    if args.selftest:
        return run_selftest(llm, tools)
    # 在首次导入 Gradio 前指定章内临时目录，并关闭分析统计。
    os.environ.setdefault("GRADIO_TEMP_DIR", str(ARTIFACTS_DIR / "gradio"))
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"
    try:
        import gradio as gr  # 终端自测无需导入界面依赖。
    except ImportError:
        print('未安装 Gradio，请执行：pip install "gradio>=5.0,<6.0"，或使用 --selftest。')
        return 0
    try:
        store = UserPreferenceStore()  # 交互模式使用章内正式偏好库。
    except (OSError, sqlite3.Error):
        print("⚠️ 无法初始化 SQLite，本次只保留页面会话记忆。")
        store = None
    planner = TravelPlanner(llm, tools, store)
    demo = create_gradio_interface(gr, planner)
    demo.launch(server_name="127.0.0.1", server_port=args.port, share=False)  # 默认仅供本机访问。
    return 0


if __name__ == "__main__":
    raise SystemExit(main())  # 让终端获得正确的退出状态。
