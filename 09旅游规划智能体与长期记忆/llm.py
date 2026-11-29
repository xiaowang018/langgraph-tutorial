"""OpenAI 兼容网关的初始化与调用。"""

import os  # 从环境取得网关配置。
from dataclasses import dataclass  # 封装客户端状态。

from langchain_core.messages import BaseMessage  # 使用 LangChain 的消息协议。
from langchain_openai import ChatOpenAI  # 统一使用 OpenAI 兼容客户端。
from openai import OpenAIError  # 捕获 SDK 的远端调用异常。


# 使用教程仓库的网关和模型默认值。
DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"
# 固定降级提示不包含远端响应、异常原文或请求信息。
GATEWAY_FALLBACK = "模型网关调用失败或返回空内容，已改用本地行程模板。"


@dataclass(frozen=True)  # 初始化完成后共享配置，避免修改客户端模式。
class PlannerLLM:
    """封装客户端与用户可见的运行模式。"""

    client: ChatOpenAI | None  # 离线路径不持有客户端。
    mode: str  # 模式仅用于界面和终端提示。

    def generate(self, messages: list[BaseMessage]) -> tuple[str, str]:
        """返回正文与提示；空正文由图节点替换为本地模板。"""
        if self.client is None:  # 离线请求直接返回。
            return "", ""
        try:  # 只处理外部调用及响应格式相关异常。
            content = self.client.invoke(messages).content  # 获取模型返回的消息内容。
        except (OpenAIError, ValueError, TypeError):
            return "", GATEWAY_FALLBACK  # 不展开可能含敏感数据的异常。
        if isinstance(content, str) and content.strip():  # 保留普通文本响应。
            return content.strip(), ""
        if isinstance(content, list):  # 兼容网关返回的分块文本。
            parts = []  # 跳过无法识别的内容块。
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
            text = "\n".join(parts).strip()  # 仅保留文本内容。
            if text:  # 有可用正文时按在线成功处理。
                return text, ""
        return "", GATEWAY_FALLBACK  # 空内容与非文本内容走同一降级路径。


def init_llm(mock: bool = False) -> PlannerLLM:
    """按显式离线、无密钥降级、在线网关的顺序选择客户端。"""
    if mock:  # 在读取网关配置和构造客户端之前短路。
        return PlannerLLM(None, "离线 mock")
    # 优先选择通用变量，兼容仓库原有的 DeepSeek 变量。
    api_key = os.getenv("LLM_API_KEY", "").strip() or os.getenv("deepseek_API_KEY", "").strip()
    if not api_key:  # 缺配置时图仍可运行。
        print("⚠️ 未配置 LLM_API_KEY / deepseek_API_KEY，已切换为离线 mock。")
        return PlannerLLM(None, "离线 mock")
    # 空字符串按未配置处理，使用统一的网关和模型。
    base_url = os.getenv("LLM_BASE_URL", "").strip() or DEFAULT_BASE_URL
    model = os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODEL
    try:  # 解析客户端配置时也可能失败。
        client = ChatOpenAI(  # 一次初始化供当前进程内的规划请求复用。
            api_key=api_key,  # 密钥仅传给网关客户端。
            base_url=base_url,  # 指向 OpenAI 兼容接口。
            model=model,  # 支持环境变量覆盖默认模型。
            temperature=0.3,  # 降低行程结构变化。
            max_tokens=3000,  # 限制在线回复的开销。
            timeout=25,  # 给网络连接和读响应设超时。
            max_retries=0,  # 远端故障后立即使用本地模板。
        )
    except (OpenAIError, ValueError, TypeError):
        print("⚠️ 模型网关配置无效，已切换为离线 mock。")
        return PlannerLLM(None, "离线 mock")
    return PlannerLLM(client, "在线网关")  # 终端不显示网关异常或凭据。
