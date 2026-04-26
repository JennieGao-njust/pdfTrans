#!/usr/bin/env python3
"""
PDF RAG 切片服务 - 示例客户端

演示如何调用API接口
"""

import httpx
import asyncio
import json
import time
from pathlib import Path


BASE_URL = "http://localhost:8000"


async def import_documents(client: httpx.AsyncClient, pdf_path: str, doc_id: str):
    """导入文档进行异步处理"""

    request_data = {
        "task_id": f"task_{doc_id}",
        "documents": [
            {
                "doc_id": doc_id,
                "file_path": pdf_path,
                "metadata": {
                    "title": "测试文档",
                    "category": "测试"
                }
            }
        ],
        "config": {
            "chunk_strategy": "semantic_first",
            "max_tokens": {
                "title": 100,
                "text": 350,
                "table": 800,
                "fallback": 512
            },
            "enable_vlm": True,
            "enable_llm_summary": True,
            "output_format": "full"
        }
    }

    print(f"📤 发送导入请求: {doc_id}")

    response = await client.post(
        f"{BASE_URL}/api/v1/import",
        json=request_data
    )

    result = response.json()
    print(f"✅ 任务已创建: {result['task_id']}")
    return result["task_id"]


async def poll_result(client: httpx.AsyncClient, task_id: str, timeout: int = 300):
    """轮询获取结果"""

    print(f"⏳ 等待处理完成: {task_id}")

    start_time = time.time()

    while time.time() - start_time < timeout:
        response = await client.get(f"{BASE_URL}/api/v1/results/{task_id}")
        result = response.json()

        status = result.get("status")
        print(f"  状态: {status}")

        if status == "completed":
            print(f"✅ 处理完成!")
            return result.get("result")

        elif status == "failed":
            print(f"❌ 处理失败: {result.get('error')}")
            return None

        await asyncio.sleep(2)

    print(f"⏰ 超时!")
    return None


async def process_sync(client: httpx.AsyncClient, pdf_path: str, doc_id: str):
    """同步处理文档"""

    request_data = {
        "task_id": f"sync_{doc_id}",
        "documents": [
            {
                "doc_id": doc_id,
                "file_path": pdf_path,
                "metadata": {
                    "title": "测试文档"
                }
            }
        ],
        "config": {
            "chunk_strategy": "semantic_first",
            "output_format": "rag_units_only"
        }
    }

    print(f"📤 同步处理请求: {doc_id}")

    response = await client.post(
        f"{BASE_URL}/api/v1/process",
        json=request_data,
        timeout=60.0
    )

    result = response.json()
    print(f"✅ 处理完成: {result.get('task_id')}")
    return result


async def main():
    """主函数"""

    print("""
╔═══════════════════════════════════════════════════════════╗
║           PDF RAG 切片服务 - 客户端示例                    ║
╚═══════════════════════════════════════════════════════════╝
""")

    async with httpx.AsyncClient() as client:

        # 1. 健康检查
        print("🔍 健康检查...")
        try:
            response = await client.get(f"{BASE_URL}/health")
            if response.status_code == 200:
                print("✅ 服务正常运行")
            else:
                print("❌ 服务异常")
                return
        except Exception as e:
            print(f"❌ 无法连接服务: {e}")
            return

        # 2. 获取配置
        print("\n📋 获取服务配置...")
        response = await client.get(f"{BASE_URL}/api/v1/config")
        config = response.json()
        print(f"配置: {json.dumps(config, indent=2, ensure_ascii=False)}")

        # 3. 测试PDF路径
        # 优先使用测试目录中的 PDF 文件
        test_pdf = None
        test_pdf_paths = [
            "/home/gjn/project/pdfTrans/test/2207.pdf",
            "/home/gjn/project/pdfTrans/test/sample.pdf",
            "/tmp/test.pdf",
        ]
        for path in test_pdf_paths:
            if Path(path).exists():
                test_pdf = path
                break

        if test_pdf:
            print(f"\n📄 使用测试PDF: {test_pdf}")

            # 方式1: 异步处理
            print("\n--- 异步处理模式 ---")
            task_id = await import_documents(client, test_pdf, "async_doc_001")
            result = await poll_result(client, task_id)

            if result:
                # 保存结果
                output_file = Path("/tmp/pdfslice/output") / f"{task_id}.json"
                output_file.parent.mkdir(parents=True, exist_ok=True)
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)
                print(f"💾 结果已保存: {output_file}")

            # 方式2: 同步处理
            print("\n--- 同步处理模式 ---")
            result = await process_sync(client, test_pdf, "sync_doc_001")

            if result:
                # 打印摘要
                for doc_result in result.get("results", []):
                    rag_units = doc_result.get("rag_units", [])
                    print(f"  📊 生成 {len(rag_units)} 个检索单元")

                    # 打印前3个单元
                    for i, unit in enumerate(rag_units[:3]):
                        print(f"\n  单元 {i+1}:")
                        print(f"    ID: {unit.get('unit_id')}")
                        print(f"    类型: {unit.get('block_types')}")
                        print(f"    文本预览: {unit.get('source_text', '')[:100]}...")

        else:
            print(f"⚠️ 测试PDF不存在: {test_pdf}")
            print("请提供一个有效的PDF文件路径进行测试")


if __name__ == "__main__":
    asyncio.run(main())
