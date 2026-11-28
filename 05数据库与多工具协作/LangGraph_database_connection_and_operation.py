# -*- coding: utf-8 -*-
"""
Created on Mon Dec 22 14:40:47 2025

@author: liguo
"""
# -*- coding: utf-8 -*-
import os
import json
from typing import Optional, List, Dict, Any, Union
from dotenv import load_dotenv
from langchain_community.utilities import SQLDatabase
from langchain_core.tools import tool
from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    ToolMessage,
    BaseMessage,
    AIMessage,
)
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel
from langgraph.graph import StateGraph, START, END
import warnings

warnings.filterwarnings('ignore')

# -------------------------- 模型接入：项目统一网关（OpenAI 兼容接口） --------------------------
from langchain_openai import ChatOpenAI

# -------------------------- 1. 加载环境变量和配置 --------------------------
load_dotenv()

# 数据库配置（从.env文件读取，若不存在则使用默认值）
DB_CONFIG = {
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", "1111"),
    "host": os.getenv("DB_HOST", "localhost"),
    "port": os.getenv("DB_PORT", "3306"),
    "name": os.getenv("DB_NAME", "test_db")
}

# 模型配置：统一走项目网关（原书这里读的是通义千问的模型名/密钥变量，已改配到网关变量）
LLM_CONFIG = {
    "model_name": os.getenv("LLM_MODEL", "deepseek-v4.1-flash-1017"),
    "base_url": os.getenv("LLM_BASE_URL", "https://tokenrhythm.studio/v1"),
    "api_key": os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY"),
    "temperature": 0.1,  # 低温度保证结果确定性
    "max_tokens": 2048
}

# 检查必要的环境变量
if not LLM_CONFIG["api_key"]:
    raise ValueError("❌ 请在.env文件中配置LLM_API_KEY（或仓库根.env里的deepseek_API_KEY）")

# -------------------------- 2. 初始化LLM模型（OpenAI 兼容网关） --------------------------
try:
    llm = ChatOpenAI(
        api_key=LLM_CONFIG["api_key"],
        model=LLM_CONFIG["model_name"],
        base_url=LLM_CONFIG["base_url"],
        temperature=LLM_CONFIG["temperature"],
        max_tokens=LLM_CONFIG["max_tokens"],
        streaming=False
    )
    print(f"✅ 模型初始化成功（网关：{LLM_CONFIG['base_url']}，模型：{LLM_CONFIG['model_name']}）")
except Exception as e:
    raise RuntimeError(f"❌ 模型初始化失败：{str(e)}\n"
                       "请检查：1. LLM_API_KEY / deepseek_API_KEY 是否正确 2. 网络是否通畅 3. langchain-openai 是否安装")

# -------------------------- 3. 数据库连接初始化 --------------------------
def create_db_connection() -> SQLDatabase:
    """创建数据库连接"""
    db_uri = (
        f"mysql+pymysql://{DB_CONFIG['user']}:{DB_CONFIG['password']}@{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['name']}"

    )
    connection_url=f"mysql+pymysql://{DB_CONFIG['user']}:{DB_CONFIG['password']}@{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['name']}"
    print(connection_url)
    try:
        db = SQLDatabase.from_uri(
            db_uri,
            sample_rows_in_table_info=2,
            include_tables=["users"],  # 只关注users表
            ignore_tables=None
        )
        # 测试连接
        db.run("SELECT 1")
        print(f"✅ 数据库连接成功：{DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['name']}")
        return db
    except Exception as e:
        raise ConnectionError(f"❌ 数据库连接失败：{str(e)}\n"
                             "请检查：1. 数据库服务是否启动 2. 连接参数是否正确 3. pymysql是否安装")

# 初始化数据库
try:
    db = create_db_connection()
except ConnectionError as e:
    print(f"❌ 数据库初始化失败：{e}")
    exit(1)

# -------------------------- 4. 手动构建SQL工具（修复安全校验逻辑） --------------------------
@tool
def list_tables() -> str:
    """列出数据库中所有可用的表名，用于确认表是否存在"""
    try:
        tables = db.get_usable_table_names()
        return f"数据库中的表：{tables}"
    except Exception as e:
        return f"❌ 列出表失败：{str(e)}"

@tool
def describe_table(table_name: str = "users") -> str:
    """查看指定表的结构（字段名、类型、注释）和样本数据，默认查看users表"""
    if table_name != "users":
        return "❌ 仅支持查看users表的结构"
    try:
        table_info = db.get_table_info([table_name])
        return f"✅ users表结构和样本数据：\n{table_info}"
    except Exception as e:
        return f"❌ 查看表结构失败：{str(e)}"

@tool
def query_sql_db(query: str) -> str:
    """执行MySQL SELECT查询，仅允许查询users表，返回查询结果"""
    try:
        # 关键修复：SQL安全校验逻辑
        query_stripped = query.strip().upper()
        
        # 1. 确保是SELECT查询（严格匹配开头）
        if not query_stripped.startswith("SELECT"):
            return "❌ 错误：仅支持SELECT查询操作"
        
        # 2. 确保查询的是users表（不区分大小写）
        if "FROM" in query_stripped:
            from_index = query_stripped.index("FROM") + 4
            table_part = query_stripped[from_index:].strip().split()[0]
            table_part=table_part.rstrip(';').strip()
            print(table_part)
            if table_part.upper() != "USERS":
                return "❌ 错误：仅允许查询users表"
        
        # 3. 禁止危险操作（精确匹配完整单词，避免误判）
        forbidden_keywords = ["CREATE", "DROP", "ALTER", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REPLACE"]
        # 将查询按空格分割成单词，排除注释部分
        query_words = query_stripped.split()
        # 检查是否包含禁止的关键字（完整单词匹配）
        for word in query_words:
            if word in forbidden_keywords:
                return f"❌ 错误：禁止执行{word}操作"
        
        # 4. 执行查询（移除SQL语句末尾的分号，避免语法错误）
        query_clean = query.rstrip(';').strip()
        print(query_clean)
        print(query_clean)
        result = db.run(query_clean)
        return f"✅ 查询结果：\n{result}" if result else "✅ 查询结果为空"
    except Exception as e:
        return f"❌ SQL执行错误：{str(e)}"

# 组装SQL工具列表
sql_tools = [list_tables, describe_table, query_sql_db]

# 查看可用工具
print("\n📋 可用SQL工具：")
for tool in sql_tools:
    print(f"  - 工具名称：{tool.name}")
    print(f"    描述：{tool.description}")
    print()

# -------------------------- 5. 定义状态（兼容字典和Pydantic模型） --------------------------
class SQLState(BaseModel):
    messages: List[BaseMessage] = []  # 对话历史
    sql_result: Optional[str] = None  # SQL执行结果
    error_message: Optional[str] = None  # 错误信息
    tool_calls: Optional[List[Dict[str, Any]]] = None  # 工具调用信息
    
    @classmethod
    def from_dict(cls, state_dict: Dict[str, Any]) -> "SQLState":
        """从字典创建状态对象（兼容旧版本LangGraph）"""
        return cls(
            messages=state_dict.get("messages", []),
            sql_result=state_dict.get("sql_result"),
            error_message=state_dict.get("error_message"),
            tool_calls=state_dict.get("tool_calls")
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典（兼容旧版本LangGraph）"""
        return {
            "messages": self.messages,
            "sql_result": self.sql_result,
            "error_message": self.error_message,
            "tool_calls": self.tool_calls
        }

# -------------------------- 6. 节点函数（兼容字典和Pydantic模型输入） --------------------------
def sql_planner_node(
    state: Union[SQLState, Dict[str, Any]],
    config: Optional[RunnableConfig] = None
) -> Union[SQLState, Dict[str, Any]]:
    """生成SQL工具调用计划（兼容字典和Pydantic模型输入）"""
    # 将输入状态统一转换为SQLState对象处理
    if isinstance(state, dict):
        state = SQLState.from_dict(state)
    
    try:
        system_prompt = """
        你是专业的MySQL数据库查询助手，仅处理users表查询，严格遵守以下规则：
        1. 仅查询users表，禁止访问其他表或执行DDL/DML操作（如CREATE/UPDATE/DELETE等）
        2. 操作步骤：
           a. 已确认users表存在（无需调用list_tables），直接调用describe_table获取字段信息
           b. 根据字段信息，调用query_sql_db工具执行SELECT查询
        3. SQL编写规范：
           - 只查询用户需要的字段，避免使用SELECT *
           - 参数直接写具体值（如WHERE id=1，无需占位符）
           - 不添加额外排序或计算（除非用户明确要求）
           - 不要在SQL语句末尾加分号
        4. 工具调用格式（必须严格遵循JSON格式，不要添加其他内容）：
           - 调用describe_table：{"name":"describe_table", "parameters":{"table_name":"users"}}
           - 调用query_sql_db：{"name":"query_sql_db", "parameters":{"query":"SELECT 字段名 FROM users WHERE 条件"}}
        5. 特殊情况处理：
           - 若用户需求不明确（如未指定查询条件、字段模糊）→ 直接追问用户补充信息，不调用工具
           - 仅返回工具调用指令或追问内容，不返回自然语言回答或解释
        """
        
        messages = [SystemMessage(content=system_prompt)] + state.messages
        response = llm.invoke(messages, config=config) if config else llm.invoke(messages)
        
        # 提取工具调用（提示词要求模型输出 JSON 文本，这里把两种形态都兜住）
        tool_calls = []
        if isinstance(response, AIMessage) and hasattr(response, 'additional_kwargs'):
            # 情况1：原生工具调用（OpenAI 兼容接口会把 tool_calls 放进 additional_kwargs）
            tool_calls = response.additional_kwargs.get("tool_calls", [])
            # 情况2：模型把 {"name":...,"parameters":...} 当普通文本输出（本脚本的默认路径）
            if not tool_calls and response.content.strip().startswith("{") and response.content.strip().endswith("}"):
                try:
                    tool_calls = [json.loads(response.content.strip())]
                except:
                    pass
        
        # 更新状态
        state.messages.append(response)
        state.tool_calls = tool_calls if tool_calls and len(tool_calls) > 0 else None
        
        # 根据输入类型返回对应格式（兼容旧版本）
        return state.to_dict() if isinstance(state, SQLState) else state
    except Exception as e:
        error_msg = f"计划生成失败：{str(e)}"
        print(f"❌ {error_msg}")
        state.error_message = error_msg
        state.messages.append(SystemMessage(content=error_msg))
        return state.to_dict() if isinstance(state, SQLState) else state

def sql_executor_node(
    state: Union[SQLState, Dict[str, Any]],
    config: Optional[RunnableConfig] = None
) -> Union[SQLState, Dict[str, Any]]:
    """执行工具调用（兼容字典和Pydantic模型输入）"""
    # 将输入状态统一转换为SQLState对象处理
    if isinstance(state, dict):
        state = SQLState.from_dict(state)
    
    try:
        if state.error_message:
            return state.to_dict() if isinstance(state, SQLState) else state
        
        tool_calls = state.tool_calls or []
        if not tool_calls:
            state.messages.append(SystemMessage(content="未获取到有效工具调用指令，直接返回结果"))
            return state.to_dict() if isinstance(state, SQLState) else state
        
        # 执行第一个工具调用（支持多工具调用扩展）
        tool_call = tool_calls[0]
        tool_name = tool_call.get("name", "")
        tool_args = tool_call.get("parameters", {})
        
        # 匹配工具
        selected_tool = next((t for t in sql_tools if t.name == tool_name), None)
        if not selected_tool:
            error_msg = f"未找到工具：{tool_name}（可用工具：{[t.name for t in sql_tools]}）"
            state.error_message = error_msg
            state.messages.append(SystemMessage(content=error_msg))
            return state.to_dict() if isinstance(state, SQLState) else state
        
        # 执行工具
        print(f"🔧 执行工具：{tool_name}，参数：{tool_args}")
        tool_result = selected_tool.func(**tool_args)
        
        # 构建工具响应消息
        tool_message = ToolMessage(
            content=str(tool_result),
            tool_call_id=tool_call.get("id", str(hash(f"{tool_name}_{tool_args}"))),
            name=tool_name
        )
        
        # 更新状态
        state.messages.append(tool_message)
        state.sql_result = str(tool_result)
        
        # 如果是describe_table，自动生成后续的query_sql_db调用
        if tool_name == "describe_table":
            # 提取用户原始查询
            user_query = next((m.content for m in state.messages if isinstance(m, HumanMessage)), "")
            if user_query:
                # 生成查询SQL的提示
                sql_prompt = f"""
                根据以下users表结构信息，为用户查询生成MySQL SELECT语句：
                表结构信息：{tool_result}
                用户查询：{user_query}
                要求：
                1. 只查询用户需要的字段，不要查询多余字段
                2. 语法正确，不要在语句末尾加分号
                3. 只返回SQL语句，不返回任何其他内容
                4. 条件判断要准确（如id=1要精确匹配）
                """
                sql_response = llm.invoke([HumanMessage(content=sql_prompt)], config=config) if config else llm.invoke([HumanMessage(content=sql_prompt)])
                sql_query = sql_response.content.strip()
                
                # 添加query_sql_db工具调用
                state.tool_calls = [{"name": "query_sql_db", "parameters": {"query": sql_query}}]
                # 递归执行query_sql_db工具
                return sql_executor_node(state, config)
        
        return state.to_dict() if isinstance(state, SQLState) else state
    except Exception as e:
        error_msg = f"工具执行失败：{str(e)}"
        print(f"❌ {error_msg}")
        state.error_message = error_msg
        state.messages.append(SystemMessage(content=error_msg))
        return state.to_dict() if isinstance(state, SQLState) else state

def result_formatter_node(
    state: Union[SQLState, Dict[str, Any]],
    config: Optional[RunnableConfig] = None
) -> Union[SQLState, Dict[str, Any]]:
    """格式化查询结果为自然语言（兼容字典和Pydantic模型输入）"""
    # 将输入状态统一转换为SQLState对象处理
    if isinstance(state, dict):
        state = SQLState.from_dict(state)
    
    try:
        # 处理错误情况
        if state.error_message:
            formatted_msg = f"查询过程中出现错误：{state.error_message}\n建议检查：1. 数据库连接 2. 查询条件 3. 表结构"
            state.messages.append(HumanMessage(content=formatted_msg))
            return state.to_dict() if isinstance(state, SQLState) else state
        
        # 处理无工具调用且无查询结果的情况（直接返回LLM的追问/解释）
        if not state.sql_result and state.messages:
            # 取最后一条消息作为结果（可能是LLM的追问或解释）
            last_msg = state.messages[-1]
            if isinstance(last_msg, AIMessage) and not any(isinstance(m, ToolMessage) for m in state.messages):
                state.messages.append(HumanMessage(content=last_msg.content))
                return state.to_dict() if isinstance(state, SQLState) else state
        
        # 处理无结果情况
        if not state.sql_result or "查询结果为空" in state.sql_result:
            state.messages.append(HumanMessage(content="未查询到符合条件的用户数据。"))
            return state.to_dict() if isinstance(state, SQLState) else state
        
        # 正常格式化结果
        system_prompt = """
        你是结果格式化助手，将数据库查询结果转换为清晰易读的自然语言，要求：
        1. 去掉"查询结果："、"✅"、"❌"等冗余前缀和符号
        2. 若结果包含多条用户数据，分点列出（用数字或项目符号），每行一个用户
        3. 仅展示用户查询的字段信息，不添加额外内容或解释
        4. 格式简洁美观，避免使用代码块、引号等格式符号
        5. 日期时间字段（如create_time）保留年月日即可，去掉时分秒
        6. 示例：
           用户查询：查询所有用户的姓名和邮箱
           格式化结果：
           1. 姓名：张三，邮箱：zhangsan@example.com
           2. 姓名：李四，邮箱：lisi@example.com
        """
        
        # 获取用户原始查询
        user_query = next((m.content for m in state.messages if isinstance(m, HumanMessage)), "用户查询")
        
        # 构建格式化请求
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"用户查询：{user_query}"),
            HumanMessage(content=f"需要格式化的SQL结果：{state.sql_result}")
        ]
        
        formatted_response = llm.invoke(messages, config=config) if config else llm.invoke(messages)
        state.messages.append(formatted_response)
        
        return state.to_dict() if isinstance(state, SQLState) else state
    except Exception as e:
        error_msg = f"结果格式化失败：{str(e)}"
        print(f"❌ {error_msg}")
        state.error_message = error_msg
        state.messages.append(HumanMessage(content=error_msg))
        return state.to_dict() if isinstance(state, SQLState) else state

# -------------------------- 7. 构建状态图（无任何条件边，最稳定写法） --------------------------
def build_sql_graph() -> StateGraph:
    """构建LangGraph状态图（无条件边，固定流程，兼容所有版本）"""
    try:
        # 旧版本LangGraph可能需要指定状态类型
        try:
            sql_graph_builder = StateGraph(SQLState)
        except:
            # 极早期版本不支持Pydantic状态，直接使用字典
            sql_graph_builder = StateGraph(dict)
        
        # 添加节点
        sql_graph_builder.add_node("sql_planner", sql_planner_node)  # 计划节点
        sql_graph_builder.add_node("sql_executor", sql_executor_node)  # 执行节点
        sql_graph_builder.add_node("result_formatter", result_formatter_node)  # 格式化节点
        
        # 固定流程：START → 计划节点 → 执行节点 → 格式化节点 → END
        sql_graph_builder.add_edge(START, "sql_planner")
        sql_graph_builder.add_edge("sql_planner", "sql_executor")
        sql_graph_builder.add_edge("sql_executor", "result_formatter")
        sql_graph_builder.add_edge("result_formatter", END)
        
        # 编译状态图
        sql_graph = sql_graph_builder.compile()
        print("✅ LangGraph状态图构建成功（兼容字典/模型输入，支持所有版本）")
        return sql_graph
    except Exception as e:
        raise RuntimeError(f"❌ 状态图构建失败：{str(e)}")

# -------------------------- 8. 执行查询函数 --------------------------
def run_sql_query(user_query: str) -> str:
    """执行用户查询并返回自然语言结果"""
    print(f"\n📥 收到用户查询：{user_query}")
    try:
        # 构建状态图
        sql_graph = build_sql_graph()
        
        # 初始化状态（兼容字典格式，避免Pydantic模型问题）
        initial_state = {
            "messages": [HumanMessage(content=user_query)],
            "sql_result": None,
            "error_message": None,
            "tool_calls": None
        }
        
        # 执行状态图（兼容新旧版本的调用方式）
        try:
            # 新版本LangGraph：支持invoke
            result_state = sql_graph.invoke(initial_state)
            print(f"result_state={result_state}")
        except AttributeError:
            # 旧版本LangGraph：使用run
            result_state = sql_graph.run(initial_state)
        except Exception as e:
            # 极端情况：直接调用节点函数执行流程
            result_state = sql_planner_node(initial_state)
            result_state = sql_executor_node(result_state)
            result_state = result_formatter_node(result_state)
        
        # 提取最终结果（兼容字典和模型格式）
        if isinstance(result_state, dict):
            messages = result_state.get("messages", [])
        elif isinstance(result_state, SQLState):
            messages = result_state.messages
        else:
            messages = []
        
        # 返回最后一条人类可读消息
        for msg in reversed(messages):
            if isinstance(msg, (HumanMessage, AIMessage)):
                print(" msg.content= "+ msg.content)
                return msg.content
        
        return "查询完成，但未获取到有效结果"
    except Exception as e:
        error_msg = f"查询执行失败：{str(e)}"
        print(f"❌ {error_msg}")
        return error_msg

# -------------------------- 9. 主函数 --------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("📊 NL2SQL 数据库查询助手（项目网关版）")
    print("📋 功能：MySQL users表查询 | 自动工具调用 | 自然语言结果")
    print("📝 支持查询示例：'查询所有用户的姓名和邮箱'、'查询id为1的用户信息'")
    print("🔧 接入：项目统一网关（OpenAI 兼容）| 状态：字典/模型双兼容")
    print("✅ 修复所有已知错误：语法/参数/版本/类型/安全校验错误")
    print("=" * 60)
    
    # 可选测试查询（帮助用户快速验证功能）
    test_queries = [
        "查询所有用户的姓名和邮箱",
        "查询id为1的用户信息",
    ]
    
    # 执行测试查询
    for i, query in enumerate(test_queries, 1):
        print(f"\n--- 测试查询 {i} ---")
        answer = run_sql_query(query)
        print(f"💡 回答：{answer}")
        print("-" * 40)
    
    # 交互式查询（核心功能）
    print("\n🎉 测试完成！现在可以输入您的查询（输入 'exit' 退出）")
    while True:
        user_input = input("> ")
        if user_input.lower() == "exit":
            print("👋 再见！")
            break
        if not user_input.strip():
            print("❌ 请输入有效的查询内容（例如：查询所有女性用户的姓名和电话）")
            continue
        answer = run_sql_query(user_input)
        print(f"💡 回答：{answer}")