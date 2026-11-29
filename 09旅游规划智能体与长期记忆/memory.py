"""会话缓冲与 SQLite 用户偏好。"""

import json  # 用 JSON 序列化经过筛选的偏好。
import sqlite3  # 用 Python 标准库读写本地数据库。
from contextlib import closing  # SQLite 的事务上下文结束后仍需显式关闭连接。
from pathlib import Path  # 让数据库路径与启动目录无关。
from uuid import uuid4  # 为独立会话生成随机标识。

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage  # 复用 LangChain 消息类。


ARTIFACTS_DIR = Path(__file__).resolve().parent / ".artifacts"  # 统一存放章内运行产物。
DEFAULT_DB_PATH = ARTIFACTS_DIR / "user_preferences.db"  # 默认使用本章新建的偏好库。
DEFAULT_PREFERENCES = {"travel_style": "休闲", "food_preference": "无"}  # 每个新用户的默认值。
PREFERENCE_FIELDS = frozenset((*DEFAULT_PREFERENCES, "budget"))  # 只接受明确支持的字段。


class ChatMessageHistory:
    """用普通列表保存当前会话的 LangChain 消息。"""

    def __init__(self):
        self.messages: list[BaseMessage] = []  # 每个历史对象独占自己的列表。

    def add_messages(self, messages: list[BaseMessage]) -> None:
        """按时间顺序追加消息。"""
        self.messages.extend(messages)

    def clear(self) -> None:
        """原地清空历史列表。"""
        self.messages.clear()


class ConversationBufferMemory:
    """每个 Gradio 页面会话拥有自己的有限消息缓冲。"""

    def __init__(self, session_id: str | None = None, *, max_turns: int = 4):
        self.session_id = session_id or uuid4().hex  # 默认创建独立身份，供偏好库查询使用。
        self.chat_memory = ChatMessageHistory()  # 只存当前会话的 LangChain 消息。
        self.max_turns = max_turns  # 限制内存和模型上下文大小。

    def load_memory_variables(self) -> dict[str, list[BaseMessage]]:
        """返回消息快照供当前图调用读取。"""
        return {"chat_history": list(self.chat_memory.messages)}  # 避免调用者改变列表内容。

    def add_turn(self, request: str, plan: str) -> None:
        """在图返回后按问答顺序记录本轮消息。"""
        self.chat_memory.add_messages([HumanMessage(content=request), AIMessage(content=plan)])
        del self.chat_memory.messages[: -(2 * self.max_turns)]  # 只保留最近几轮完整问答。

    def clear(self) -> None:
        """清空当前会话的短期记忆。"""
        self.chat_memory.clear()


def init_conversation_memory(session_id: str | None = None) -> ConversationBufferMemory:
    """初始化空历史，可以显式复用偏好身份。"""
    return ConversationBufferMemory(session_id)


class UserPreferenceStore:
    """按用户标识读写允许的偏好字段。"""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)  # 自测可注入隔离的数据库路径。
        self.db_path.parent.mkdir(parents=True, exist_ok=True)  # 第一次写入时创建产物目录。
        with closing(self._connect()) as conn, conn:  # 退出时提交事务并显式关闭连接。
            # 每个用户只占一行，偏好内容以 JSON 对象保存。
            conn.execute("""
                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id TEXT PRIMARY KEY,
                    preferences TEXT NOT NULL,
                    last_updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

    def _connect(self) -> sqlite3.Connection:
        """为每次操作建立独立连接，允许 Gradio 工作线程调用。"""
        return sqlite3.connect(self.db_path, timeout=3)  # 等待短暂的写锁。

    def get_preferences(self, user_id: str) -> dict[str, str | int]:
        """读取指定用户的已存偏好并填充缺少的默认值。"""
        with closing(self._connect()) as conn:  # 读完释放文件句柄。
            row = conn.execute("SELECT preferences FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
        if not row:  # 新用户尚无偏好。
            return DEFAULT_PREFERENCES.copy()
        try:  # 处理旧数据损坏或手工编辑造成的非法 JSON。
            preferences = json.loads(row[0])
        except json.JSONDecodeError:
            print("⚠️ SQLite 偏好记录格式无效，已使用默认偏好。")
            return DEFAULT_PREFERENCES.copy()
        if not isinstance(preferences, dict):  # 只接受 JSON 对象。
            print("⚠️ SQLite 偏好记录应为对象，已使用默认偏好。")
            return DEFAULT_PREFERENCES.copy()
        return {**DEFAULT_PREFERENCES, **preferences}  # 新增默认字段对已有数据也生效。

    def save_preferences(self, user_id: str, preferences: dict[str, str | int]) -> None:
        """原子合并本轮明确提及的偏好，减少并发覆盖。"""
        updates = {key: value for key, value in preferences.items() if key in PREFERENCE_FIELDS}
        if not updates:  # 没有明确偏好时不写入。
            return
        payload = json.dumps(updates, ensure_ascii=False)  # 保留中文，便于本地查看样例记录。
        with closing(self._connect()) as conn, conn:
            # UPSERT 在持有写锁的同一条 SQL 内合并字段，避免读后写竞争。
            conn.execute("""
                INSERT INTO user_preferences (user_id, preferences) VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    preferences = CASE WHEN json_valid(user_preferences.preferences)
                        THEN json_patch(user_preferences.preferences, excluded.preferences)
                        ELSE excluded.preferences END,
                    last_updated = CURRENT_TIMESTAMP
            """, (user_id, payload))

    def clear_preferences(self, user_id: str) -> None:
        """只删除当前用户的持久偏好。"""
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM user_preferences WHERE user_id = ?", (user_id,))
