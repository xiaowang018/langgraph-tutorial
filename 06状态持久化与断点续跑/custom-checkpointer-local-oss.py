"""
custom-checkpointer-local-oss.py — 自定义检查点器：本地文件 + 阿里云 OSS（第 06 章 · 案例三）

改造自 LangGraph-Dev-AI-Agent-Code/第7章/Local_file_storage_Alibaba_Cloud_OSS_cloud_storage.py。

教材版是在 langgraph 1.0.5 上「打补丁」跑通的：为了绕开对不上的方法签名，写了两套
CompatCheckpointTuple / MinimalCompat 假类型、把 put 转手给 put_tuple、再给 put_writes
加一个 version 参数。本教程用的是仓库 .venv 里真实的 langgraph 1.2.22 +
langgraph-checkpoint 4.3.2，接口已经稳定，所以这里按真实签名重写成干净的子类：

    put(config, checkpoint, metadata, new_versions) -> RunnableConfig
    put_writes(config, writes, task_id, task_path="")
    get_tuple(config) -> CheckpointTuple | None
    list(config=None, *, filter=None, before=None, limit=None)
    delete_thread(thread_id)
    以及对应的 aput / aput_writes / aget_tuple / alist / adelete_thread

教材真正想讲的知识点全部保留：
    * v=4 的 Checkpoint 结构（channel_values / channel_versions / versions_seen …）
    * metadata.step（注意：v4 里 metadata 独立于 checkpoint，不再塞进 checkpoint 内部）
    * parent_config（同一个 thread 的检查点链）
    * 按 thread_id 落盘（一个线程一份 JSON 文档，含多个检查点）
    * OSS 版只是把「读写一份 JSON」换成「读写一个对象」，其余逻辑完全复用

图结构：START → generate_outline → generate_content → END

运行：
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\custom-checkpointer-local-oss.py"
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\custom-checkpointer-local-oss.py" --mock
    .venv\\Scripts\\python.exe "06状态持久化与断点续跑\\custom-checkpointer-local-oss.py" --oss

环境变量（项目根目录 .env）：
    LLM_API_KEY 或 deepseek_API_KEY、LLM_BASE_URL、LLM_MODEL   大模型（可缺省，缺省即离线）
    OSS_ACCESS_KEY、OSS_SECRET_KEY、OSS_BUCKET、OSS_ENDPOINT   仅 --oss 时需要

产物目录：06状态持久化与断点续跑/.artifacts/checkpoints/<thread_id>.json
"""

# ============================================================
# 1. 导入依赖
# ============================================================
import argparse  # 解析 --mock / --oss
import base64  # 非 JSON 类型的值用 base64 存进 JSON
import json  # 检查点文档的序列化
import os  # 环境变量
import re  # 把 thread_id 清洗成合法文件名
import sys  # 退出码
import threading  # LangGraph 会在后台线程里写检查点，需要加锁
from pathlib import Path  # 产物目录定位
from typing import Any, Iterator, Optional, Sequence, TypedDict  # 类型标注

from dotenv import load_dotenv  # 加载 .env
from langchain_openai import ChatOpenAI  # 在线模式的大模型客户端
from langgraph.checkpoint.base import (  # 自定义检查点器要继承/使用的基类与工具
    WRITES_IDX_MAP,  # 特殊通道（__interrupt__ 等）的写入序号映射
    BaseCheckpointSaver,  # 检查点器抽象基类
    CheckpointTuple,  # get_tuple / list 的返回结构
    get_checkpoint_id,  # 从 config 里取 checkpoint_id
    writes_sort_key,  # pending_writes 的官方排序键
)
from langgraph.graph import END, StateGraph  # 状态图构建器 + 终止常量

# oss2 是可选依赖：没装时只影响 --oss，不能让 import 阶段就崩掉
try:
    import oss2  # 阿里云 OSS Python SDK
except ImportError:  # 没装就置为 None，真正用的时候再给出清晰提示
    oss2 = None

# ============================================================
# 2. 环境变量与常量
# ============================================================
load_dotenv()  # 从脚本目录向上找仓库根 .env

DEFAULT_BASE_URL = "https://tokenrhythm.studio/v1"  # 团队网关默认地址
DEFAULT_MODEL = "deepseek-v4.1-flash-1017"  # 团队默认模型

ARTIFACT_DIR = Path(__file__).resolve().parent / ".artifacts"  # 第 06 章产物根目录
CHECKPOINT_DIR = ARTIFACT_DIR / "checkpoints"  # 本地检查点落盘目录

OSS_PREFIX = "langgraph_checkpoints/"  # OSS 上的对象前缀
OSS_ENV_KEYS = ("OSS_ACCESS_KEY", "OSS_SECRET_KEY", "OSS_BUCKET", "OSS_ENDPOINT")  # 缺一不可

THREAD_ID = "writing_task_001"  # 本次写作任务的线程 ID
DOC_FORMAT = "langgraph-json-checkpoint/v1"  # 落盘文档格式标记，方便以后迁移


# ============================================================
# 3. 状态结构
# ============================================================
class WritingState(TypedDict):
    """写作任务的状态：主题 → 大纲 → 正文 → 进度。"""

    topic: str  # 输入：写作主题
    outline: Optional[str]  # 中间结果：大纲
    content: Optional[str]  # 输出：正文
    progress: str  # 进度标记：topic_set → outline_generated → content_generated


# ============================================================
# 4. 大模型：在线调网关，离线走假数据（教材里的 call_qwen 已更名为 call_llm）
# ============================================================
class RuntimeConfig:
    """在线模式持有 ChatOpenAI；离线模式完全不出网，保证持久化演示可复现。"""

    def __init__(self, mock: bool):
        api_key = os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")  # 密钥优先级
        self.mock = mock  # 是否离线
        self.model = os.getenv("LLM_MODEL", DEFAULT_MODEL)  # 展示用
        self.llm = None  # 在线模式才创建客户端
        if not mock:
            self.llm = ChatOpenAI(
                model=self.model,  # 模型名
                api_key=api_key,  # 密钥
                base_url=os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL),  # 网关地址
                temperature=0.3,  # 写作任务允许一点发挥
            )


RUNTIME: Optional[RuntimeConfig] = None  # main() 里初始化


def _mock_answer(prompt: str) -> str:
    """离线假数据：按节点任务区分——生成大纲的提示词以「为主题」开头，其余都是写正文。"""
    topic = ""  # 从提示词的「」里取出主题，让假数据也跟着状态变化
    if "「" in prompt and "」" in prompt:
        topic = prompt.split("「", 1)[1].split("」", 1)[0]  # 第一个引号内就是主题/大纲
    if "生成详细大纲" in prompt:
        return (
            f"《{topic}》大纲\n"
            "一、为什么需要自定义检查点器：内置 MemorySaver 只活在进程里\n"
            "二、BaseCheckpointSaver 的真实接口：put / put_writes / get_tuple / list\n"
            "三、按 thread_id 落盘：一个线程一份 JSON，多个检查点串成 parent 链\n"
            "四、并发与原子写：后台线程写检查点，必须加锁 + 临时文件替换\n"
            "五、从文件恢复：换个进程也能接着之前的状态继续跑"
        )
    return (
        "本文要点：自定义检查点器的本质，是把 LangGraph 每次 super-step 之后产生的 Checkpoint 元组，"
        "按 thread_id 持久化下来：checkpoint 里保存 channel_values（各通道的最新值）、"
        "channel_versions（版本号）和 versions_seen（每个节点看过的版本），"
        "CheckpointTuple 外层再挂上 metadata（含 step）与 parent_config（指向上一个检查点）。"
        "只要这四样东西能原样读写，图就能跨进程、跨机器恢复执行。"
    )


def call_llm(prompt: str) -> str:
    """LLM 统一入口：离线返回假数据，在线调用网关真模型。"""
    if RUNTIME.mock:  # 离线：可复现的假数据
        return _mock_answer(prompt)
    message = RUNTIME.llm.invoke(prompt)  # 在线：一次同步调用
    content = message.content  # AIMessage.content 通常是 str
    return content.strip() if isinstance(content, str) else str(content)


# ============================================================
# 5. 节点函数
# ============================================================
def generate_outline(state: WritingState) -> dict:
    """节点 1：根据主题生成大纲。"""
    outline = call_llm(f"为主题「{state['topic']}」生成详细大纲")  # 调模型
    return {"outline": outline, "progress": "outline_generated"}  # 返回要更新的字段


def generate_content(state: WritingState) -> dict:
    """节点 2：根据大纲生成正文。"""
    content = call_llm(f"根据大纲「{state['outline']}」生成正文")  # 调模型
    return {"content": content, "progress": "content_generated"}  # 返回要更新的字段


# ============================================================
# 6. 通用 JSON 检查点器：把「存储后端」和「检查点协议」解耦
# ============================================================
def empty_doc(thread_id: str) -> dict:
    """一个 thread 的空白文档：namespaces 里一般只有根命名空间 ""。"""
    return {"thread_id": thread_id, "format": DOC_FORMAT, "namespaces": {}}


def safe_thread_name(thread_id: str) -> str:
    """把 thread_id 清洗成跨平台安全的文件名（替换 Windows / 路径里的非法字符）。"""
    return re.sub(r'[\\/:*?"<>|]', "_", thread_id)


class JsonCheckpointSaver(BaseCheckpointSaver):
    """
    把 BaseCheckpointSaver 的协议实现一遍，只把「一份 JSON 文档怎么读写」交给子类。

    落盘格式（一个 thread 一份文档）：
        {
          "thread_id": "writing_task_001",
          "format": "langgraph-json-checkpoint/v1",
          "namespaces": {
            "": {
              "checkpoints": {
                "<checkpoint_id>": {
                  "checkpoint": { "v": 4, "ts": ..., "id": ..., "channel_values": {...},
                                  "channel_versions": {...}, "versions_seen": {...}, ... },
                  "metadata": { "step": 3, "source": "loop", ... },
                  "parent_checkpoint_id": "<上一个检查点 id 或 null>"
                }
              },
              "writes": { "<checkpoint_id>": [ {task_id, task_path, idx, channel, value} ] }
            }
          }
        }

    子类必须实现四个 I/O 方法：
        _load_doc / _save_doc / _delete_doc / _iter_thread_ids
    """

    def __init__(self):
        super().__init__()  # 基类会准备好默认的 serde（JsonPlusSerializer）
        self._lock = threading.RLock()  # 可重入锁：put/get 可能在同一线程嵌套调用

    # ---------- 子类要实现的存储后端 ----------
    def _load_doc(self, thread_id: str) -> dict:
        """读取一个 thread 的完整文档；不存在时返回空文档。"""
        raise NotImplementedError

    def _save_doc(self, thread_id: str, doc: dict) -> None:
        """整体写回一个 thread 的文档（调用方已加锁）。"""
        raise NotImplementedError

    def _delete_doc(self, thread_id: str) -> None:
        """删除一个 thread 的全部检查点。"""
        raise NotImplementedError

    def _iter_thread_ids(self) -> Iterator[str]:
        """遍历后端里所有 thread_id，供 list(config=None) 使用。"""
        raise NotImplementedError

    # ---------- 值的序列化：可读优先，复杂类型退回 serde ----------
    @classmethod
    def _json_safe(cls, value: Any) -> bool:
        """判断一个值能否无损地写成 JSON（元组、非字符串 key、bytes 等都不算）。"""
        if value is None or isinstance(value, (str, int, float, bool)):
            return True
        if isinstance(value, list):
            return all(cls._json_safe(item) for item in value)
        if isinstance(value, dict):
            return all(
                isinstance(key, str) and cls._json_safe(item)
                for key, item in value.items()
            )
        return False

    def _encode_value(self, value: Any) -> dict:
        """把一个通道值包成 {"serde": 类型, "data": 内容}，可直接写进 JSON。"""
        if self._json_safe(value):  # 绝大多数状态（str/dict/list）都能直接展开，肉眼可读
            return {"serde": "json", "data": value}
        serde_type, payload = self.serde.dumps_typed(value)  # 其余交给框架 serde（msgpack 等）
        return {"serde": serde_type, "data": base64.b64encode(payload).decode("ascii")}

    def _decode_value(self, envelope: dict) -> Any:
        """把 {"serde", "data"} 还原成 Python 值。"""
        serde_type = envelope["serde"]
        if serde_type == "json":  # 读回来就是原始对象
            return envelope["data"]
        payload = base64.b64decode(envelope["data"].encode("ascii"))  # 还原二进制
        return self.serde.loads_typed((serde_type, payload))  # 交给 serde 反序列化

    def _encode_checkpoint(self, checkpoint: dict) -> dict:
        """checkpoint 本体照存，只把 channel_values 里的每个值包一层。"""
        encoded = dict(checkpoint)  # 浅拷贝，避免改动框架传进来的对象
        encoded["channel_values"] = {
            channel: self._encode_value(value)  # 逐个通道编码
            for channel, value in checkpoint.get("channel_values", {}).items()
        }
        return encoded

    def _decode_checkpoint(self, encoded: dict) -> dict:
        """读回时把 channel_values 逐个还原。"""
        checkpoint = dict(encoded)
        checkpoint["channel_values"] = {
            channel: self._decode_value(value)
            for channel, value in encoded.get("channel_values", {}).items()
        }
        return checkpoint

    @staticmethod
    def _namespace_doc(doc: dict, checkpoint_ns: str) -> dict:
        """取（或创建）某个命名空间的容器；普通图只有根命名空间 ""。"""
        namespaces = doc.setdefault("namespaces", {})
        return namespaces.setdefault(checkpoint_ns, {"checkpoints": {}, "writes": {}})

    # ---------- 协议方法 1：put ----------
    def put(
        self,
        config: dict,
        checkpoint: dict,
        metadata: dict,
        new_versions: dict,
    ) -> dict:
        """保存一个检查点；返回带 checkpoint_id 的新 config（框架会拿它当父配置）。"""
        thread_id = config["configurable"]["thread_id"]  # 线程 ID
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")  # 命名空间
        checkpoint_id = checkpoint["id"]  # 本检查点 ID（UUIDv6，天然按时间排序）
        parent_checkpoint_id = get_checkpoint_id(config)  # 当前 config 指向的旧检查点即父节点
        with self._lock:  # 后台线程可能并发写同一个 thread
            doc = self._load_doc(thread_id)  # 读出整份文档
            namespace_doc = self._namespace_doc(doc, checkpoint_ns)  # 定位命名空间
            namespace_doc["checkpoints"][checkpoint_id] = {
                "checkpoint": self._encode_checkpoint(checkpoint),  # v=4 结构 + channel_values
                "metadata": dict(metadata),  # step / source / parents 等
                "parent_checkpoint_id": parent_checkpoint_id,  # 串成链
            }
            self._save_doc(thread_id, doc)  # 原子写回
        return {  # 框架的下一步会用到这个 config
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    # ---------- 协议方法 2：put_writes ----------
    def put_writes(
        self,
        config: dict,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """保存某个 super-step 的中间写入（节点返回值在合并进 channel 之前先落这里）。"""
        thread_id = config["configurable"]["thread_id"]
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = config["configurable"]["checkpoint_id"]  # 这些写入属于哪个检查点
        with self._lock:
            doc = self._load_doc(thread_id)
            namespace_doc = self._namespace_doc(doc, checkpoint_ns)
            bucket = namespace_doc["writes"].setdefault(checkpoint_id, [])  # 该检查点的写入列表
            existing = {(item["task_id"], item["idx"]) for item in bucket}  # 已存在的写入
            for index, (channel, value) in enumerate(writes):
                write_index = WRITES_IDX_MAP.get(channel, index)  # 特殊通道用负数序号
                # 已存在的普通写入不覆盖（与框架自带实现保持一致）
                if write_index >= 0 and (task_id, write_index) in existing:
                    continue
                bucket.append(
                    {
                        "task_id": task_id,  # 产生写入的任务
                        "task_path": task_path,  # 任务在子图里的路径，排序要用
                        "idx": write_index,  # 同任务内的写入序号
                        "channel": channel,  # 写入哪个通道
                        "value": self._encode_value(value),  # 写入值
                    }
                )
            self._save_doc(thread_id, doc)

    # ---------- 协议方法 3：get_tuple ----------
    def get_tuple(self, config: dict) -> Optional[CheckpointTuple]:
        """按 config 读取检查点；不指定 checkpoint_id 时返回该 thread 最新的一份。"""
        thread_id = config["configurable"]["thread_id"]
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        with self._lock:  # 读也要加锁，避免读到写了一半的文档
            doc = self._load_doc(thread_id)
        namespace_doc = doc.get("namespaces", {}).get(checkpoint_ns)
        if not namespace_doc:
            return None  # 该命名空间还没有任何检查点
        checkpoints = namespace_doc.get("checkpoints", {})
        if not checkpoints:
            return None
        checkpoint_id = get_checkpoint_id(config)  # 指定了就精确取
        if checkpoint_id is None:
            checkpoint_id = max(checkpoints)  # 否则取最大的 ID（UUIDv6 字典序即时间序）
        record = checkpoints.get(checkpoint_id)
        if record is None:
            return None  # 指定的检查点不存在
        writes_doc = namespace_doc.get("writes", {}).get(checkpoint_id, [])  # 该检查点的写入
        ordered_writes = sorted(  # 按框架规定的顺序回放
            writes_doc,
            key=lambda item: writes_sort_key(item["task_path"], item["task_id"], item["idx"]),
        )
        parent_checkpoint_id = record.get("parent_checkpoint_id")  # 父检查点
        return CheckpointTuple(
            config={  # 精确指向这个检查点的 config
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                }
            },
            checkpoint=self._decode_checkpoint(record["checkpoint"]),  # v=4 结构
            metadata=record["metadata"],  # step 就在这里
            parent_config=(  # 父配置：同一个 thread 的上一个检查点
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": parent_checkpoint_id,
                    }
                }
                if parent_checkpoint_id
                else None
            ),
            pending_writes=[  # (task_id, channel, value) 三元组
                (item["task_id"], item["channel"], self._decode_value(item["value"]))
                for item in ordered_writes
            ],
        )

    # ---------- 协议方法 4：list ----------
    def list(
        self,
        config: Optional[dict] = None,
        *,
        filter: Optional[dict] = None,
        before: Optional[dict] = None,
        limit: Optional[int] = None,
    ) -> Iterator[CheckpointTuple]:
        """按 thread/命名空间列出检查点，新的在前；支持 metadata 过滤、before 游标和 limit。"""
        thread_ids = (
            [config["configurable"]["thread_id"]]  # 指定了 thread 就只列它
            if config
            else list(self._iter_thread_ids())  # 没指定就遍历后端全部 thread
        )
        namespace_filter = config["configurable"].get("checkpoint_ns") if config else None
        checkpoint_filter = get_checkpoint_id(config) if config else None
        before_checkpoint_id = get_checkpoint_id(before) if before else None
        for thread_id in thread_ids:  # 逐个 thread 处理
            with self._lock:
                doc = self._load_doc(thread_id)
            for namespace, namespace_doc in doc.get("namespaces", {}).items():
                if namespace_filter is not None and namespace != namespace_filter:
                    continue  # 命名空间不匹配
                for checkpoint_id in sorted(namespace_doc.get("checkpoints", {}), reverse=True):
                    if checkpoint_filter and checkpoint_id != checkpoint_filter:
                        continue  # 只要指定的那一个
                    if before_checkpoint_id and checkpoint_id >= before_checkpoint_id:
                        continue  # 只要比 before 更早的
                    record = namespace_doc["checkpoints"][checkpoint_id]
                    if filter and not all(  # metadata 过滤
                        record["metadata"].get(key) == value for key, value in filter.items()
                    ):
                        continue
                    if limit is not None:  # 限额递减
                        if limit <= 0:
                            return
                        limit -= 1
                    yield self.get_tuple(  # 复用 get_tuple 组装完整元组
                        {
                            "configurable": {
                                "thread_id": thread_id,
                                "checkpoint_ns": namespace,
                                "checkpoint_id": checkpoint_id,
                            }
                        }
                    )

    # ---------- 协议方法 5：delete_thread ----------
    def delete_thread(self, thread_id: str) -> None:
        """删掉一个 thread 的全部检查点。"""
        with self._lock:
            self._delete_doc(thread_id)

    # ---------- 异步版本：直接委托同步实现（教材场景不需要真正的异步 I/O） ----------
    async def aget_tuple(self, config: dict) -> Optional[CheckpointTuple]:
        return self.get_tuple(config)  # 委托

    async def alist(
        self,
        config: Optional[dict] = None,
        *,
        filter: Optional[dict] = None,
        before: Optional[dict] = None,
        limit: Optional[int] = None,
    ):
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item  # 异步迭代器

    async def aput(self, config: dict, checkpoint: dict, metadata: dict, new_versions: dict) -> dict:
        return self.put(config, checkpoint, metadata, new_versions)  # 委托

    async def aput_writes(
        self,
        config: dict,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        return self.put_writes(config, writes, task_id, task_path)  # 委托

    async def adelete_thread(self, thread_id: str) -> None:
        return self.delete_thread(thread_id)  # 委托


# ============================================================
# 7. 本地文件后端
# ============================================================
class LocalFileCheckpointer(JsonCheckpointSaver):
    """把每个 thread 的检查点写成本地 JSON 文件：.artifacts/checkpoints/<thread_id>.json。"""

    def __init__(self, base_dir: Optional[str] = None):
        super().__init__()  # 基类初始化 serde 和锁
        self.base_dir = Path(base_dir) if base_dir else CHECKPOINT_DIR  # 允许测试时换目录
        self.base_dir.mkdir(parents=True, exist_ok=True)  # 目录不存在就建好

    def _path(self, thread_id: str) -> Path:
        """一个 thread 对应一个 JSON 文件（文件名做了安全化处理）。"""
        return self.base_dir / f"{safe_thread_name(thread_id)}.json"

    def path_for(self, thread_id: str) -> Path:
        """对外暴露落盘路径，方便演示时打印和人工检查。"""
        return self._path(thread_id)

    def _load_doc(self, thread_id: str) -> dict:
        path = self._path(thread_id)  # 目标文件
        if not path.exists():  # 首次运行：返回空白文档
            return empty_doc(thread_id)
        with open(path, "r", encoding="utf-8") as file_handle:
            return json.load(file_handle)  # 整个文档读进内存

    def _save_doc(self, thread_id: str, doc: dict) -> None:
        """先写临时文件再原子替换，避免进程崩溃时留下半截 JSON。"""
        path = self._path(thread_id)
        temp_path = path.with_suffix(".json.tmp")  # 同目录临时文件
        with open(temp_path, "w", encoding="utf-8", newline="\n") as file_handle:
            json.dump(doc, file_handle, ensure_ascii=False, indent=2)  # 中文不转义，便于阅读
        os.replace(temp_path, path)  # 原子替换（Windows 上也成立）

    def _delete_doc(self, thread_id: str) -> None:
        self._path(thread_id).unlink(missing_ok=True)  # 不存在也不报错

    def _iter_thread_ids(self) -> Iterator[str]:
        for path in sorted(self.base_dir.glob("*.json")):  # 目录下所有检查点文件
            yield path.stem  # 文件名去掉 .json 就是 thread_id


# ============================================================
# 8. 阿里云 OSS 后端（同一套协议，只换读写方式）
# ============================================================
class OSSCheckpointer(JsonCheckpointSaver):
    """把每个 thread 的检查点存成 OSS 对象：<prefix><thread_id>.json。"""

    def __init__(self, prefix: str = OSS_PREFIX):
        super().__init__()  # 基类初始化
        if oss2 is None:  # 依赖缺失：给出可执行的提示，不抛 ImportError 堆栈
            raise RuntimeError("未安装 oss2，请先执行：pip install oss2")
        missing = [key for key in OSS_ENV_KEYS if not os.getenv(key)]  # 检查四项配置
        if missing:  # 配置不全
            raise RuntimeError("OSS 配置不完整，缺少环境变量：" + "、".join(missing))
        auth = oss2.Auth(os.environ["OSS_ACCESS_KEY"], os.environ["OSS_SECRET_KEY"])  # 鉴权
        self.bucket = oss2.Bucket(  # 绑定 Bucket
            auth,
            os.environ["OSS_ENDPOINT"],
            os.environ["OSS_BUCKET"],
        )
        self.prefix = prefix  # 对象前缀，相当于「云上的目录」

    def _key(self, thread_id: str) -> str:
        """thread_id → OSS 对象 key。"""
        return f"{self.prefix}{safe_thread_name(thread_id)}.json"

    def _load_doc(self, thread_id: str) -> dict:
        key = self._key(thread_id)
        if not self.bucket.object_exists(key):  # 首次运行：云端还没有这个对象
            return empty_doc(thread_id)
        body = self.bucket.get_object(key).read().decode("utf-8")  # 读回 UTF-8 文本
        return json.loads(body)

    def _save_doc(self, thread_id: str, doc: dict) -> None:
        body = json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")  # 序列化成字节
        self.bucket.put_object(  # 整对象覆盖上传
            self._key(thread_id),
            body,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )

    def _delete_doc(self, thread_id: str) -> None:
        self.bucket.delete_object(self._key(thread_id))  # 删除对象

    def _iter_thread_ids(self) -> Iterator[str]:
        for obj in oss2.ObjectIterator(self.bucket, prefix=self.prefix):  # 遍历前缀下所有对象
            if obj.key.endswith(".json"):
                yield obj.key[len(self.prefix): -len(".json")]  # 从 key 反推 thread_id


# ============================================================
# 9. 构建状态图
# ============================================================
def build_writing_graph(checkpointer):
    """接收任意 BaseCheckpointSaver 子类，编译出带持久化能力的图。"""
    graph_builder = StateGraph(WritingState)  # 绑定状态
    graph_builder.add_node("generate_outline", generate_outline)  # 节点 1
    graph_builder.add_node("generate_content", generate_content)  # 节点 2
    graph_builder.set_entry_point("generate_outline")  # 入口
    graph_builder.add_edge("generate_outline", "generate_content")  # 固定边
    graph_builder.add_edge("generate_content", END)  # 结束
    return graph_builder.compile(checkpointer=checkpointer)  # 关键：挂上检查点器


# ============================================================
# 10. 演示：跑图 + 检查落盘内容
# ============================================================
def run_writing_task(graph, thread_id: str, topic: str, label: str) -> dict:
    """用同一个 thread_id 跑一次写作任务。"""
    print(f"\n{label}")
    initial_state = {  # 只提供输入字段，其余由节点填写
        "topic": topic,
        "outline": None,
        "content": None,
        "progress": "topic_set",
    }
    final_state = graph.invoke(initial_state, config={"configurable": {"thread_id": thread_id}})
    print(f"   主题：{final_state['topic']}")
    print(f"   大纲：{final_state['outline'].splitlines()[0]} …")  # 只打印首行，避免刷屏
    print(f"   正文：{final_state['content'][:60]} …")  # 截断预览
    print(f"   进度：{final_state['progress']}")
    return final_state


def inspect_local_checkpoint(saver: LocalFileCheckpointer, thread_id: str) -> None:
    """直接读 JSON 文件 + 通过框架接口读，两种视角对照验证落盘正确。"""
    path = saver.path_for(thread_id)  # 落盘路径
    print(f"\n[检查点文件] {path}")
    with open(path, "r", encoding="utf-8") as file_handle:
        doc = json.load(file_handle)
    namespace_doc = doc["namespaces"][""]  # 普通图只有根命名空间
    latest_id = max(namespace_doc["checkpoints"])  # 最新的检查点
    record = namespace_doc["checkpoints"][latest_id]

    print(f"   检查点数量：{len(namespace_doc['checkpoints'])}")
    print(f"   最新检查点 id：{latest_id}")
    print(f"   v（协议版本，应为 4）：{record['checkpoint']['v']}")
    print(f"   metadata.step：{record['metadata'].get('step')}")
    print(f"   parent_checkpoint_id：{record['parent_checkpoint_id']}")
    print(f"   channel_values 里的通道：{sorted(record['checkpoint']['channel_values'])}")

    # 再用框架接口读同一份数据，确认反序列化后能直接当状态用
    config = {"configurable": {"thread_id": thread_id}}
    fetched = saver.get_tuple(config)
    print("   通过 get_tuple 读回状态：")
    for channel, value in fetched.checkpoint["channel_values"].items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        print(f"     {channel} = {text[:60]}")
    print(f"   get_tuple.parent_config：{fetched.parent_config}")


def show_checkpoint_chain(saver: LocalFileCheckpointer, thread_id: str) -> None:
    """列出同一个 thread 最近几个检查点，展示 parent_config 串起来的链。"""
    config = {"configurable": {"thread_id": thread_id}}
    history = list(saver.list(config))  # 新的在前
    print(f"\n[检查点链] 共 {len(history)} 个检查点，最近 3 个：")
    for item in history[:3]:
        checkpoint_id = item.config["configurable"]["checkpoint_id"]
        parent_id = (item.parent_config or {}).get("configurable", {}).get("checkpoint_id")
        values = item.checkpoint["channel_values"]
        print(
            f"   step={item.metadata.get('step')} id={checkpoint_id[:8]}… "
            f"parent={parent_id[:8] + '…' if parent_id else 'None'} "
            f"progress={values.get('progress')}"
        )


# ============================================================
# 11. 入口
# ============================================================
def main() -> int:
    global RUNTIME  # 节点函数要用
    parser = argparse.ArgumentParser(description="LangGraph 自定义检查点器：本地文件 + 阿里云 OSS")
    parser.add_argument("--mock", action="store_true", help="离线模式：不调用大模型，用假数据生成大纲/正文")
    parser.add_argument("--oss", action="store_true", help="额外跑一遍阿里云 OSS 检查点器（需要 OSS_* 配置）")
    args = parser.parse_args()

    mock = args.mock  # 用户显式离线
    if not mock and not (os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")):
        print("⚠️  未找到 LLM_API_KEY / deepseek_API_KEY，自动切换为离线 mock 模式。")
        mock = True
    RUNTIME = RuntimeConfig(mock=mock)  # 初始化运行时

    mode_text = "离线 mock（可复现）" if mock else f"在线大模型 {RUNTIME.model}"
    print("=" * 60)
    print(f"自定义检查点器示例｜模式：{mode_text}")
    print(f"thread_id：{THREAD_ID}")
    print("=" * 60)

    # ---------- [1/4] 本地文件检查点器：第一次运行 ----------
    print("\n[1/4] 本地文件存储：第一次运行")
    local_saver = LocalFileCheckpointer()  # 默认落到 .artifacts/checkpoints
    print(f"   存储目录：{local_saver.base_dir}")
    local_graph = build_writing_graph(local_saver)
    run_writing_task(local_graph, THREAD_ID, "LangGraph 状态持久化入门", "执行状态机：")

    # ---------- [2/4] 检查落盘内容 ----------
    print("\n[2/4] 校验落盘内容（JSON 视角 + 框架视角）")
    inspect_local_checkpoint(local_saver, THREAD_ID)

    # ---------- [3/4] 同一 thread 再跑一次 + 换进程读回 ----------
    print("\n[3/4] 同一个 thread_id 再跑一次，观察检查点链")
    run_writing_task(local_graph, THREAD_ID, "LangGraph 自定义检查点器实战", "第二次执行：")
    show_checkpoint_chain(local_saver, THREAD_ID)

    # 模拟「进程重启」：新建一个检查点器实例，只靠磁盘文件恢复状态
    restarted_saver = LocalFileCheckpointer()
    restarted_graph = build_writing_graph(restarted_saver)
    restored = restarted_graph.get_state({"configurable": {"thread_id": THREAD_ID}})
    print("\n   模拟进程重启：新建检查点器实例，从文件读回最新状态")
    print(f"   恢复后的 topic：{restored.values.get('topic')}")
    print(f"   恢复后的 progress：{restored.values.get('progress')}")
    print(f"   下一步待执行节点：{restored.next}")

    # ---------- [4/4] OSS 检查点器 ----------
    print("\n[4/4] 阿里云 OSS 存储（--oss 才执行）")
    if not args.oss:
        print("   已跳过。加 --oss 并配置 OSS_ACCESS_KEY / OSS_SECRET_KEY / OSS_BUCKET / OSS_ENDPOINT 后重试。")
    else:
        try:
            oss_saver = OSSCheckpointer()  # 缺依赖/缺配置会在这里抛 RuntimeError
            print(f"   使用 OSS 前缀：{oss_saver.prefix}")
            oss_graph = build_writing_graph(oss_saver)
            run_writing_task(oss_graph, THREAD_ID, "LangGraph OSS 持久化实战", "OSS 执行状态机：")
            fetched = oss_saver.get_tuple({"configurable": {"thread_id": THREAD_ID}})
            print(f"   OSS 检查点 v={fetched.checkpoint['v']}，step={fetched.metadata.get('step')}")
        except Exception as exc:  # 依赖缺失、配置不全、网络异常都优雅跳过
            print(f"   ⚠️  跳过 OSS 测试：{type(exc).__name__}: {exc}")

    print("\n" + "=" * 60)
    print("执行完成")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
