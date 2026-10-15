"""Redis 队列消费者 — 从 registry 获取任务处理器"""

import asyncio
import json
import logging

import redis.asyncio as aioredis

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(name)s: %(message)s')

from app.config import settings
from app.tasks.registry import registry
from app.account_scope import current_student


async def start_worker():
    """启动 Redis 队列消费者

    任务分发逻辑完全由 registry 驱动：
    - 新增任务类型？只需在任务文件上加 @task_handler("type")
    - 无需修改本文件
    """
    registry.discover("app.tasks")

    r = aioredis.from_url(settings.REDIS_URL)
    while True:
        _, task_bytes = await r.brpop("chuma:tasks")
        task_data = json.loads(task_bytes)
        task_type = task_data.get("type")

        entry = registry.get(task_type)
        if entry is None:
            # TODO: 日志记录未知任务类型
            continue

        uid = task_data.get('student_id')
        if type(uid) is not int or not 0 < uid < 2**63:
            # 升级前无归属的遗留任务不得按全库权限继续执行。
            output_key = task_data.get('output_key')
            if output_key and output_key.startswith(('kg:result:', 'exam:result:', 'video:result:')):
                await r.set(output_key, json.dumps({'status': 'failed', 'error': '旧任务缺少账号归属，请重新提交'}), ex=86400)
            continue

        token = current_student.set(uid)
        try:
            await entry.handler(task_data)
        finally:
            current_student.reset(token)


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
