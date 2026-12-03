"""Redis 队列消费者 — 从 registry 获取任务处理器

韧性边界：队列读取、JSON 解析、handler 执行互不拖垮进程；
单个坏任务只记录日志并尽力写失败结果，循环继续消费下一条。
"""

import asyncio
import json
import logging

import redis.asyncio as aioredis

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(name)s: %(message)s')

from app.config import settings
from app.tasks.registry import registry
from app.account_scope import current_student


_FAILURE_KEY_PREFIXES = ("kg:result:", "exam:result:", "video:result:")


async def _write_failure(r, task_data: dict, message: str) -> None:
    """只向已知结果键写失败状态；不把任意 task_data 当 Redis key。"""
    output_key = task_data.get("output_key")
    if not isinstance(output_key, str) or not output_key.startswith(_FAILURE_KEY_PREFIXES):
        return
    try:
        await r.set(
            output_key,
            json.dumps({"status": "failed", "error": message}, ensure_ascii=False),
            ex=86400,
        )
    except Exception:
        # Redis 本身不可用时只能留日志；不能让异常冒泡终止 worker 循环。
        logging.getLogger(__name__).exception(
            "写入任务失败状态失败 key=%s task_id=%s",
            output_key, task_data.get("task_id", "unknown"),
        )


async def _run_task(r, task_data: dict) -> None:
    """执行单条任务；任何 handler 异常都收敛为失败结果，不终止消费循环。"""
    task_type = task_data.get("type")
    task_id = task_data.get("task_id", "unknown")
    entry = registry.get(task_type)
    if entry is None:
        logging.getLogger(__name__).warning(
            "未知任务类型 type=%s task_id=%s，已跳过", task_type, task_id
        )
        return

    uid = task_data.get('student_id')
    if type(uid) is not int or not 0 < uid < 2**63:
        # 升级前无归属的遗留任务不得按全库权限继续执行。
        await _write_failure(r, task_data, "旧任务缺少账号归属，请重新提交")
        return

    token = current_student.set(uid)
    try:
        await entry.handler(task_data)
    except Exception as exc:
        logging.getLogger(__name__).error(
            "任务执行失败 type=%s task_id=%s: %s",
            task_type, task_id, exc, exc_info=True,
        )
        # 异常细节只进日志，结果文案不回传内部路径或堆栈。
        await _write_failure(r, task_data, "任务执行失败，请重新提交或联系维护者")
    finally:
        current_student.reset(token)


async def start_worker():
    """启动 Redis 队列消费者

    任务分发逻辑完全由 registry 驱动：
    - 新增任务类型？只需在任务文件上加 @task_handler("type")
    - 无需修改本文件
    """
    registry.discover("app.tasks")

    r = aioredis.from_url(settings.REDIS_URL)
    try:
        while True:
            try:
                popped = await r.brpop("chuma:tasks")
            except Exception as exc:
                logging.getLogger(__name__).error(
                    "读取任务队列失败，1 秒后重试: %s", exc, exc_info=True
                )
                await asyncio.sleep(1)
                continue

            if not popped:
                continue
            _, task_bytes = popped
            try:
                task_data = json.loads(task_bytes)
            except Exception as exc:
                logging.getLogger(__name__).error(
                    "任务消息不是合法 JSON，已跳过: %s", exc, exc_info=True
                )
                continue
            if not isinstance(task_data, dict):
                logging.getLogger(__name__).error(
                    "任务消息不是对象，已跳过: %r", type(task_data)
                )
                continue

            await _run_task(r, task_data)
    finally:
        # 测试替身可能没有 aclose；真实 Redis 客户端必须关闭。
        close = getattr(r, "aclose", None)
        if close is not None:
            await close()


def main() -> None:
    """独立 worker 进程入口：`python -m app.tasks.worker`

    API 进程设 EMBED_WORKER=false 时用它单独消费 chuma:tasks 队列—— 
    OCR/建图等重任务与在线问答分处各自的事件循环，互不阻塞
    （API 进程只服务 HTTP，不再背后台任务）。调度器仍只在 API 进程启动。
    """
    try:
        asyncio.run(start_worker())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
