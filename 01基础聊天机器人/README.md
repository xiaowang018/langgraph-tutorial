# 01 基础聊天机器人 —— `basic-chatbot.py` 代码详解

> 本目录只有一份脚本：**`basic-chatbot.py`**（64 行）。
> 它是整个教程的起点：用 LangGraph 搭出**最小可运行**的聊天机器人 —— 一个状态、一个节点、一条边，没有分支、没有循环、没有记忆、没有工具。
>
> 一句话概括：**手写 `State` 保存消息，把 `ChatOpenAI` 包进唯一的 `chatbot` 节点，`START → chatbot → END` 一条直线跑完，命令行里循环问答。**

---

## 目录

- [1. 本章目标：先跑通最小闭环](#1-本章目标先跑通最小闭环)
- [2. 运行方式](#2-运行方式)
- [3. 图结构：一条直线的单向图](#3-图结构一条直线的单向图)
- [4. 代码逐段精讲](#4-代码逐段精讲)
- [5. 一次问答的运行轨迹](#5-一次问答的运行轨迹)
- [6. 实测输出与「失忆」演示](#6-实测输出与失忆演示)
- [7. 关键 API 速查表](#7-关键-api-速查表)
- [8. 常见坑与排错](#8-常见坑与排错)
- [9. 从 01 到 02：还差什么](#9-从-01-到-02还差什么)
- [10. 自检清单](#10-自检清单)

---

## 1. 本章目标：先跑通最小闭环

学 LangGraph 最怕一上来就看多节点、条件边、checkpointer 混在一起。`01` 刻意把复杂度压到最低，只保留「状态 + 节点 + 边 + 编译 + 执行」这条主干，让你先看清一个 LangGraph 程序**最少需要哪几块**：

| 要素 | 本脚本的写法 | 说明 |
|---|---|---|
| 状态 | `class State(TypedDict)` + `Annotated[list, add_messages]` | 节点之间传递的数据契约 |
| 节点 | `chatbot(state)` | 唯一真正干活的函数：调一次模型 |
| 边 | `add_edge(START, "chatbot")` | 从入口直连节点；节点没有出边，编译时自动接到 `END` |
| 编译 | `graph_builder.compile()` | 把图变成可 `stream` / `invoke` 的对象 |
| 执行 | `graph.stream(...)` | 每次传一条新消息，跑一遍图 |
| 交互 | `while True` + `input()` | 命令行外壳，与 LangGraph 本身无关 |

把它跑通，你就拥有了后面三章所有脚本共同的地基。

---

## 2. 运行方式

### 2.1 依赖

```bash
# 仓库根目录
pip install -r requirements.txt
```

本脚本真正用到的包只有 4 个：`langchain-openai`、`langgraph`、`langchain-core`（随 `langchain-openai` 一起装）、`python-dotenv`。文件头注释里的 `typing` / `typing_extensions` 是标准库或随依赖装好的。

本机实测版本（2026-11-28，仓库根 `.venv`）：

| 包 | 版本 |
|---|---|
| Python | 3.12.3 |
| `langgraph` | 1.2.22 |
| `langchain-core` | 1.8.1 |
| `langchain-openai` | 1.8.0 |
| `python-dotenv` | 1.2.4 |

### 2.2 环境变量

根目录 `.env`（模板见 `.env.example`）：

```ini
deepseek_API_KEY=sk-xxxxxxxxxxxxxxxx
```

脚本第 28 行 `os.getenv("deepseek_API_KEY")` 读的就是它。**变量名大小写敏感**，写成 `DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY` 都会拿到 `None`，随后在构造 `ChatOpenAI` 时抛 `OpenAIError: Missing credentials`。

### 2.3 启动

```bash
# 在仓库根目录执行最省事：load_dotenv() 会找到根目录的 .env
python "01基础聊天机器人/basic-chatbot.py"
```

- 模型：`deepseek-v4.1-flash-1017`，网关 `https://tokenrhythm.studio/v1`（OpenAI 兼容协议），`temperature=0`。
- 退出：输入 `quit` / `exit` / `q`（**不区分大小写**，第 57 行做了 `.lower()`），或按 `Ctrl+C`。
- Windows 中文控制台若出现乱码或 `UnicodeEncodeError`，先 `$env:PYTHONIOENCODING="utf-8"`（PowerShell）或 `chcp 65001`（cmd）。

---

## 3. 图结构：一条直线的单向图

`basic-chatbot.py` 编译出来的图只有一个节点、一条入口边：

```mermaid
flowchart TD
    START([START]) --> chatbot[chatbot<br/>llm.invoke 回一条 AIMessage]
    chatbot --> END([END])
```

*图 1 ｜ 由 `graph.get_graph().draw_mermaid()` 实际导出后整理（原始输出里 `START` / `END` 显示为 `__start__` / `__end__`，且形如 `__start__([<p>__start__</p>]):::first`）*

抓三个要点：

1. **只有一个节点** `chatbot`，它既是入口也是唯一执行体。
2. **只有一条显式边** `START → chatbot`；脚本里**没有** `add_edge("chatbot", END)`，但编译后的 mermaid 里出现了 `chatbot --> __end__` —— 因为 LangGraph 会给没有出边的节点自动接到 `END`，工作流不会「悬空」。
3. **没有环**：图里不存在回边，所以一次 `stream` 调用必然在 `chatbot` 跑完后结束。这一点决定了 `01` 天生没有记忆（下一节详说）。

| 位置 | 元素 | 是显式写的吗 |
|---|---|---|
| 入口指向 `chatbot` | `add_edge(START, "chatbot")`（第 41 行） | ✅ 显式 |
| `chatbot` 指向 `END` | 没有写 | ❌ 编译期自动补 |

> 对照：`02` 章的图在 `chat` 与 `tools` 之间多了一条条件边和一条回边，形状从「直线」变成「环」。见 [`02 章 README`](../02带记忆的机器人/README.md)。

---

## 4. 代码逐段精讲

### 4.1 文件头与导入（第 1–11 行）

```python
# -*- coding: utf-8 -*-
"""
Created on Wed Nov 26 15:24:06 2025

@author: liguo
"""
from typing import Annotated
from langchain_openai import ChatOpenAI
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, START
from langgraph.graph.message import add_messages
```

- 文件头是 IDE 生成的模板注释（作者、创建时间），保留至今。
- `Annotated` + `add_messages` 是本脚本的**状态核心**：前者给字段挂 reducer，后者定义「消息怎么合并」。
- `TypedDict` 来自 `typing_extensions` 而不是 `typing`，是为了兼容旧版 Python 的写法；Python 3.12 下从 `typing` 导入也行。
- `START` 是内置入口哨兵（值为 `"__start__"`）。注意**没有导入 `END`** —— 脚本从头到尾没用到它，终点靠「节点无出边」自动接上。

### 4.2 加载环境变量（第 13–18 行）

```python
import os
from dotenv import load_dotenv

# 加载 .env 文件中的环境变量
load_dotenv()
```

- `load_dotenv()` 从**当前工作目录开始向上查找** `.env`，并写入 `os.environ`；已存在的环境变量**不会**被覆盖（默认 `override=False`）。
- 因此「在仓库根目录运行」最稳妥；在别的目录跑，可能找不到 `.env`，直到第 28 行拿到 `None` 才报错。

### 4.3 定义状态（第 20–21 行）

```python
class State(TypedDict):
    messages: Annotated[list, add_messages]
```

- `TypedDict` 只是**类型提示**，运行时不校验；真正起作用的是 `Annotated[list, add_messages]`。
- `add_messages` 是 reducer：节点返回 `{"messages": [...]}` 时，LangGraph 不会用新列表**覆盖**旧值，而是**追加**；若新消息带相同 `id`，则替换那条旧消息。
- 类型写的是裸 `list`，比 `02` 章 `MessagesState` 里的 `list[AnyMessage]` 宽松；实际元素是 LangChain 的 `HumanMessage` / `AIMessage` 等。

> 把 `add_messages` 去掉会怎样？同一段代码里目前只有一条消息，看不出来；一旦图里有两个节点先后写 `messages`，后写的会把前面的整段历史**覆盖**掉。这是初学者最常见的隐形 bug。

### 4.4 建图对象与模型（第 23–31 行）

```python
graph_builder = StateGraph(State)

# 从环境变量读取 API Key
llm = ChatOpenAI(
    model="deepseek-v4.1-flash-1017",
    api_key=os.getenv("deepseek_API_KEY"),  # 从 .env 读取
    base_url="https://tokenrhythm.studio/v1",
    temperature=0
)
```

- `StateGraph(State)` 接收**状态类本身**（不是实例），后续所有节点共享这份 schema。
- `ChatOpenAI` 走 OpenAI 兼容的 `/v1/chat/completions`，所以 `base_url` 指向任何兼容网关都能用。
- `temperature=0` 是刻意选的：`01` 是教学演示，需要**同样的输入尽量得到同样的输出**，方便对照文档。`02` 章改成 0.7 是为了演示拟人化语气，对比着看能体会参数的影响。
- 密钥只从环境变量注入，不硬编码 —— 仓库的密钥安全约定。

### 4.5 唯一的节点（第 34–35 行）

```python
def chatbot(state: State):
    return {"messages": [llm.invoke(state["messages"])]}
```

三句话读懂：

1. **入参是完整状态**，这里只关心 `state["messages"]`。
2. `llm.invoke(...)` 是**同步阻塞**调用，把整段消息列表发给模型，拿回一条 `AIMessage`。
3. **返回值是状态增量**：`{"messages": [...]}` 会被 `add_messages` 合并回全局状态。返回值包在列表里是因为 reducer 接受「单条消息或消息列表」两种形式。

有意思的是：这一行同时承担了「调模型」和「写状态」两件事。节点越薄，越容易看清 LangGraph 只负责**调度**，模型调用是你自己写的普通 Python。

### 4.6 连边并编译（第 37–43 行）

```python
# 添加节点和边
graph_builder.add_node("chatbot", chatbot)
graph_builder.add_edge(START, "chatbot")
graph = graph_builder.compile()
```

| 代码 | 作用 |
|---|---|
| `add_node("chatbot", chatbot)` | 注册节点；第一个参数是**图里的名字**（用于连边、调试、mermaid 显示），第二个是执行函数 |
| `add_edge(START, "chatbot")` | 声明入口：一次执行从 `chatbot` 开始。等价写法是 `set_entry_point("chatbot")` |
| `compile()` | 校验并生成可执行图。此时会检查入口是否存在、边指向的节点是否已注册等结构问题 |

编译期其实就能发现一类错误：如果把 `add_edge(START, "chatbo")` 拼错，`compile()` 会直接报「节点不存在」，而不是等到运行。

### 4.7 执行一次问答（第 46–52 行）

```python
def stream_graph_updates(user_input: str):
    for event in graph.stream({"messages": [{"role": "user", "content": user_input}]}):
        for value in event.values():
            print("Assistant:", value["messages"][-1].content)
```

- `graph.stream(...)` 默认是 **`stream_mode="updates"`**：每跑完一个节点 yielded 一个字典，形如 `{"节点名": 该节点返回的状态增量}`。
- 外层 `for event in ...` 取「每个节点的产出」，内层 `event.values()` 取「该节点的增量字典」；`value["messages"][-1]` 是本节点刚写进去的最后一条消息。
- **每次调用都是全新的一次执行**：初始状态只有这一条 `{"role": "user", ...}`，上一轮的对话不会自动带进来 —— 因为 `compile()` 时没有挂 checkpointer。
- 用字典 `{"role": "user", "content": ...}` 而不是 `HumanMessage(...)` 也行，`add_messages` 会把它转成 `HumanMessage`。

> 为什么用 `stream` 而不是 `invoke`？`01` 只有一个节点，两者输出等价；用 `stream` 是为了让你提前熟悉事件流，`02` / `03` 里多节点时就能看到「每个节点各 yielded 一次」的差别。

### 4.8 命令行主循环（第 54–63 行）

```python
while True:
    try:
        user_input = input("User: ")
        if user_input.lower() in ["quit", "exit", "q"]:
            print("Goodbye!")
            break
        stream_graph_updates(user_input)
    except KeyboardInterrupt:
        print("\nGoodbye!")
        break
```

- 这一段是**纯 Python 外壳**，与 LangGraph 无关：读一行、判断退出词、跑图。
- 退出词三个：`quit` / `exit` / `q`，先 `.lower()` 所以 `QUIT` 也认。
- **空行不会被跳过**（对比 `02` 章的 `if not user_input: continue`）：直接回车会把空字符串发给模型，模型通常回一句「有什么可以帮你」，属于可接受的浪费。
- 只捕获 `KeyboardInterrupt`：模型报错（鉴权失败、网络超时）会直接抛异常、**整个程序退出**。`02` 章加了 `except Exception` 让它不中断，是更实用的写法。
- **没有 `if __name__ == "__main__":` 保护**，`while True` 写在模块顶层。所以 `import basic-chatbot` 会真的开始等输入；想复用里面的 `chatbot` 函数，得自己补上这个判断。

---

## 5. 一次问答的运行轨迹

以输入「你好」为例，一次 `stream_graph_updates("你好")` 内部发生的事：

| 步 | 发生在哪 | 具体动作 |
|---|---|---|
| 1 | 调用方 | 构造初始状态 `{"messages": [{"role": "user", "content": "你好"}]}` |
| 2 | `add_messages` | 把字典转成 `HumanMessage("你好")` 写入状态 |
| 3 | 调度器 | 沿 `START → chatbot` 进入唯一节点，这是一个 super-step |
| 4 | `chatbot` 节点 | `llm.invoke([HumanMessage("你好")])` → 得到 `AIMessage("你好！有什么可以帮你……")` |
| 5 | `add_messages` | 追加 `AIMessage`，状态里现在有 2 条消息 |
| 6 | 调度器 | `chatbot` 无出边 → 走到 `END`，`stream` 结束 |
| 7 | 第 52 行 | 打印 `value["messages"][-1].content`，即模型回复 |

整条链路里，**LangGraph 只做了调度**（决定谁先跑、跑完去哪），消息怎么合并由 `add_messages` 负责，回什么话由模型负责。

---

## 6. 实测输出与「失忆」演示

### 6.1 正常问答

```text
User: 你好，请用一句话介绍你自己
Assistant: 你好，我是由深度求索公司创造的AI助手DeepSeek，乐于为你提供信息和帮助。
User: quit
Goodbye!
```

*来源：本机实测，2026-11-28，Python 3.12.3 + langgraph 1.2.22；输入经管道喂入，原始终端里提示符与回复连在同一行，此处只做了换行整理，回答文字未改动。*

### 6.2 「失忆」演示（本章最重要的现象）

连续问两轮：

```text
User: 我叫小旺
Assistant: 你好，小旺！很高兴认识你。有什么我可以帮你的吗？
User: 我叫什么名字
Assistant: 我不知道你的名字，因为你还没有告诉我。你可以告诉我你想让我怎么称呼你。
User: quit
Goodbye!
```

*来源：同上，同一天、同一环境实测。*

第一轮它明明听到了「我叫小旺」，第二轮却说不认识你。原因不是模型笨，而是**第二轮发出的消息列表里只有第二轮那一句**：

```text
第 1 轮发给模型： [Human("我叫小旺")]
第 2 轮发给模型： [Human("我叫什么名字")]      ← 第一轮的历史已经不在了
```

两轮之间没有任何东西把状态存下来。这正是 `02` 章要解决的问题：挂一个 `MemorySaver`、固定 `thread_id`，第二轮就会自动变成：

```text
[Human("我叫小旺"), AI("你好，小旺！..."), Human("我叫什么名字")]
```

### 6.3 三个值得注意的细节

**① 没有记忆 ≠ 模型没有上下文窗口。** 模型每次都是无状态调用，上下文窗口能装多少历史，取决于你**这次传给它多少条消息**。`01` 每次只传 1 条。

**② 每次 `stream` 都是独立事务。** 状态随 `stream` 返回而丢弃，不落盘、不驻留。想留住，就得用 checkpointer（见 `02`）。

**③ `temperature=0` 让输出稳定但并非逐字复现。** 同一问题多次运行，措辞仍可能微调；文档里的实测输出只保证「当时那次运行的原文」，不代表永久结果。

---

## 7. 关键 API 速查表

| API | 所属 | 说明 |
|---|---|---|
| `StateGraph(schema)` | `langgraph.graph` | 状态图构造器，传入 `TypedDict` 类 |
| `add_node(name, fn)` | `StateGraph` | 注册节点；`fn(state) -> dict` 返回状态增量 |
| `add_edge(src, dst)` | `StateGraph` | 固定边；`dst` 可以是节点名或 `END` |
| `add_edge(START, name)` | `StateGraph` | 声明入口，等价 `set_entry_point(name)` |
| `compile()` | `StateGraph` | 编译成可执行图，并做结构校验 |
| `graph.stream(input)` | 编译后的图 | 逐节点产出状态更新（默认 `stream_mode="updates"`） |
| `graph.invoke(input)` | 编译后的图 | 阻塞执行到结束，返回最终状态 |
| `START` | `langgraph.graph` | 入口哨兵，值 `"__start__"` |
| `END` | `langgraph.graph` | 结束哨兵，值 `"__end__"`；本脚本未显式使用 |
| `add_messages` | `langgraph.graph.message` | 消息列表 reducer：追加，同 `id` 则替换 |
| `ChatOpenAI(...)` | `langchain_openai` | OpenAI 兼容协议的聊天模型封装 |

**看图结构（不改代码，一行命令）**：

```powershell
# 在仓库根目录执行：只跑到 compile()，不会进入对话循环
.\.venv\Scripts\python.exe -c "src=open('01基础聊天机器人/basic-chatbot.py',encoding='utf-8').read().split('def stream_graph_updates')[0]; ns={}; exec(compile(src,'x','exec'),ns); print(ns['graph'].get_graph().draw_mermaid())"
```

输出（实测）：

```text
graph TD;
	__start__([<p>__start__</p>]):::first
	chatbot(chatbot)
	__end__([<p>__end__</p>]):::last
	__start__ --> chatbot;
	chatbot --> __end__;
```

> 直接把整个文件 `import` 进去是不行的：模块顶层就是 `while True`，会卡在等输入。所以上面用 `split` 截掉后半段再 `exec`。

---

## 8. 常见坑与排错

| 现象 | 原因 | 处理 |
|---|---|---|
| `OpenAIError: Missing credentials` / `api_key must be set` | 根目录没有 `.env`、变量名写错、或在别的目录运行导致找不到 `.env` | 在仓库根目录运行；确认变量名是 `deepseek_API_KEY` |
| 每次都像第一次聊天 | `compile()` 没挂 checkpointer，属**设计如此** | 要记忆请参考 [`02 章`](../02带记忆的机器人/README.md) |
| `UnicodeEncodeError: 'gbk' codec can't encode character` | Windows 控制台默认 GBK，模型输出了 emoji | `$env:PYTHONIOENCODING="utf-8"` 或 `chcp 65001`；本脚本没有 `except Exception`，会直接崩 |
| 认证失败 / 网络超时直接把程序带崩 | 主循环只捕获 `KeyboardInterrupt` | 临时加 `except Exception as e: print(e)`，或参考 `02` 章的写法 |
| 管道 / 重定向输入时报 `EOFError` | `input()` 读到文件尾，但没有触发退出词 | 输入流末尾补一行 `quit` |
| 直接回车后模型回了句废话 | 空行没有被跳过 | 输入前先判断 `if not user_input: continue` |
| 想把节点函数拿来复用，一 import 就卡住 | `while True` 在模块顶层，没有 `__main__` 保护 | 把主循环放进 `if __name__ == "__main__":` |
| 换了模型或网关后报 404 / model not found | `model` 与 `base_url` 要配套 | 同时改第 27、29 行，并确网关支持该模型名 |
| 回答总是一样、缺少变化 | `temperature=0` | 想要发散就调高，但测试结论会变得不可复现 |

---

## 9. 从 01 到 02：还差什么

`01` 是一张「白纸」，`02` 在同一张纸上加了三样东西。对照着改，能清楚看到 LangGraph 的扩展点：

| 能力 | 01 现状 | 02 的做法 |
|---|---|---|
| 多轮记忆 | 每次只传 1 条消息 | `MessagesState` + `MemorySaver` + 固定 `thread_id` |
| 调用工具 | 无 | `llm.bind_tools([...])` + `ToolNode` + `tools_condition` |
| 图形态 | 直线 `START → chatbot → END` | 环 `chat ⇄ tools` + 回边 |
| 出错处理 | 只捕获 `KeyboardInterrupt` | 额外 `except Exception`，对话不中断 |
| 空输入 | 直接发给模型 | `continue` 跳过 |

改动量最小的三个练习（都不需要理解 checkpointer）：

1. **加系统提示词**：在 `chatbot` 里把 `SystemMessage("你是……")` 拼到 `state["messages"]` 前面，稳定人设。
2. **改成 `invoke`**：把 `stream` 换成 `result = graph.invoke(...)`，打印 `result["messages"][-1].content`。只有一个节点时结果完全一样，但你能对比两种执行方式。
3. **逐 token 流式**：`graph.stream(..., stream_mode="messages")`，边生成边打印，体验更好。

---

## 10. 自检清单

读完/跑完这份脚本，应能回答：

- [ ] `State` 里的 `Annotated[list, add_messages]` 去掉 `add_messages` 会出什么问题？
- [ ] 脚本里没写 `add_edge("chatbot", END)`，为什么图仍然能结束？
- [ ] `graph.stream(...)` 默认返回的事件长什么样？为什么这里只打印了一次？
- [ ] 为什么第二轮问「我叫什么」模型答不出来？消息列表里到底有什么？
- [ ] 为什么 `01` 用 `temperature=0`，而 `02` 用 `0.7`？
- [ ] `compile()` 除了「生成可执行对象」，还做了什么校验？
- [ ] 为什么不能直接 `import basic-chatbot` 复用 `chatbot` 函数？

---

> 相关文档：仓库根目录 [`README.md`](../README.md) ｜ 下一章 [`02 带记忆的机器人`](../02带记忆的机器人/README.md) ｜ 本章脚本 [`basic-chatbot.py`](basic-chatbot.py)
