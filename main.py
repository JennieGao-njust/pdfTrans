#!/usr/bin/env python3
"""
PDF RAG 切片服务启动入口

Usage:
    python main.py                    # 启动服务
    python main.py --port 8080        # 指定端口
    python main.py --mock             # 使用Mock模式（测试用）
"""

import argparse
import os
import sys

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser(description="PDF RAG 切片服务")
    parser.add_argument(
        "--host",
        type=str,
        default="0.0.0.0",
        help="服务监听地址 (default: 0.0.0.0)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="服务监听端口 (default: 8000)"
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="开启热重载"
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="使用Mock模式（无需MinerU和GPU）"
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="日志级别 (default: INFO)"
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="工作进程数 (default: 1)"
    )

    args = parser.parse_args()

    # 设置环境变量
    os.environ["LOG_LEVEL"] = args.log_level
    if args.mock:
        os.environ["USE_MOCK"] = "true"

    # 导入并启动服务
    from pdfslice.api import run_server

    print(f"""
╔═══════════════════════════════════════════════════════════╗
║           PDF RAG 切片服务 v1.0.0                          ║
╠═══════════════════════════════════════════════════════════╣
║  Host: {args.host:<50} ║
║  Port: {args.port:<50} ║
║  Mock: {str(args.mock):<50} ║
║  Log Level: {args.log_level:<46} ║
╚═══════════════════════════════════════════════════════════╝

API 文档: http://{args.host}:{args.port}/docs
""")

    run_server(
        host=args.host,
        port=args.port,
        reload=args.reload
    )


if __name__ == "__main__":
    main()
