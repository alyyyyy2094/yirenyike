"""Redis 队列消费者 — 从 registry 获取任务处理器

健壮性约定：
- 坏消息/未知任务类型不退出消费循环；有 output_key 时写失败结果，避免前端永远 pending。
- 单任务异常只影响该任务：记录 traceback、写失败结果，然后继续下一条。
- 不自动重试建图/解析任务，避免重复落库、重复模型计费和半成品；重试由用户重新提交。
- 消费循环退出（取消/进程结束）时关闭 Redis 客户端。
"""
import asyncio
import json
import logging

import redis.asyncio as aioredis

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(name)s: %(message)s')

from app.config import settings
from app.tasks.registry import registry
from app.account_scope import current_student

logger = logging.getLogger(__name__)

RESULT_KEY_PREFIXES = ("kg:result:", "exam:result:", "video:result:")
RESULT_PREFIX_BY_TYPE = {
    "kg_build": "kg:result:",
    "paper_parse": "exam:result:",
    "video_note": "video:result:",
}


def _result_key(task_data: dict, task_type: str | None = None) -> str | None:
    """只写已知结果前缀，避免坏消息借 output_key 覆盖任意 Redis 键。"""
    key = task_data.get("output_key")
    if isinstance(key, str) and key.startswith(RESULT_KEY_PREFIXES):
        return key
    prefix = RESULT_PREFIX_BY_TYPE.get(task_type or "")
    task_id = task_data.get("task_id")
    if prefix and isinstance(task_id, str) and task_id:
        return f"{prefix}{task_id}"
    return None


async def _write_failure(r, task_data: dict, task_type: str | None, message: str) -> None:
    key = _result_key(task_data, task_type)
    if not key:
        return
    try:
        await r.set(key, json.dumps({"status": "failed", "error": message}, ensure_ascii=False), ex=86400)
    except Exception:
        logger.exception("[Worker] 写失败结果失败 key=%s", key)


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
                _, task_bytes = await r.brpop("chuma:tasks")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("[Worker] 读取队列失败，1 秒后重试")
                await asyncio.sleep(1)
                continue

            try:
                task_data = json.loads(task_bytes)
            except (TypeError, ValueError, UnicodeDecodeError):
                logger.exception("[Worker] 丢弃无法解析的任务消息")
                continue

            if not isinstance(task_data, dict):
                logger.error("[Worker] 丢弃非对象任务消息 type=%s", type(task_data).__name__)
                continue

            task_type = task_data.get("type")
            task_id = task_data.get("task_id")
            if not isinstance(task_type, str) or not task_type:
                logger.error("[Worker] 丢弃缺少 type 的任务 task_id=%s", task_id)
                await _write_failure(r, task_data, None, "任务缺少类型，未执行")
                continue

            entry = registry.get(task_type)
            if entry is None:
                logger.error("[Worker] 未知任务类型 type=%s task_id=%s", task_type, task_id)
                await _write_failure(r, task_data, task_type, "未知任务类型，未执行")
                continue

            uid = task_data.get('student_id')
            if type(uid) is not int or not 0 < uid < 2**63:
                # 升级前无归属的遗留任务不得按全库权限继续执行。
                await _write_failure(r, task_data, task_type, "旧任务缺少账号归属，请重新提交")
                continue

            token = current_student.set(uid)
            try:
                await entry.handler(task_data)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception(
                    "[Worker] 任务执行失败 type=%s task_id=%s", task_type, task_id,
                )
                await _write_failure(
                    r, task_data, task_type,
                    f"任务执行失败：{type(exc).__name__}",
                )
            finally:
                current_student.reset(token)
    finally:
        await r.aclose()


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
