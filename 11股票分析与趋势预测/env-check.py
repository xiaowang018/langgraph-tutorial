# -*- coding: utf-8 -*-
"""环境自检：报告第 11 章要用到的每个依赖装没装、版本多少。

教材原版是「一路 import，缺一个就崩」，而且把 `langgraph.__version__` 注释掉换成
`importlib.metadata`——这里统一用 `importlib.metadata.version()`，对没有 `__version__`
属性的包也成立。退出码约定：
    0 —— 核心依赖齐全（akshare / plotly / scikit-learn / pandas / numpy 都在）
    1 —— 有核心依赖缺失，但仍会把整张表打完，方便照着提示补装
"""

from __future__ import annotations

import sys
from importlib import metadata

# (分发名, 用途说明, 是否核心)
DEPENDENCIES = [
    ("langgraph", "工作流编排", True),
    ("langchain-openai", "统一 OpenAI 兼容网关", True),
    ("akshare", "A 股日线行情（可缺，缺了只能 --mock）", True),
    ("plotly", "K 线图（可缺，缺了只出文字报告）", True),
    ("scikit-learn", "线性回归预测（可缺，缺了无法预测）", True),
    ("pandas", "数据清洗", True),
    ("numpy", "数值计算", True),
    ("gradio", "网页界面（可缺，缺了只能 --selftest）", True),
    ("python-dotenv", "读取根目录 .env", False),
    ("requests", "akshare 底层 HTTP", False),
]


def check_one(dist_name: str) -> tuple[bool, str]:
    """查一个分发包：装了就回版本号，没装回「未安装」。"""
    try:
        return True, metadata.version(dist_name)
    except metadata.PackageNotFoundError:
        return False, "未安装"


def main() -> int:
    """打印依赖表，返回退出码。"""
    print("=" * 56)
    print("第 11 章 股票分析｜环境自检")
    print("=" * 56)
    print(f"Python：{sys.version.split()[0]}（{sys.executable}）\n")

    missing_core: list[str] = []
    missing_optional: list[str] = []
    for dist_name, purpose, is_core in DEPENDENCIES:
        installed, version = check_one(dist_name)
        mark = "✅" if installed else "❌"
        print(f"{mark} {dist_name:<18} {version:<12} {purpose}")
        if not installed:
            (missing_core if is_core else missing_optional).append(dist_name)

    print("-" * 56)
    if missing_core:
        print(f"⚠️  缺少核心依赖：{', '.join(missing_core)}")
        print(f"    安装：pip install {' '.join(missing_core)}")
        print("    在补齐之前，离线自测仍可跑：python stock-agent.py --mock --selftest")
        return 1
    if missing_optional:
        print(f"ℹ️  可选依赖缺失（不影响 --mock 自测）：{', '.join(missing_optional)}")
    print("✅ 环境自检通过：核心依赖齐全。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
