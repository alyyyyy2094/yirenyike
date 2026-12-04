"""AGE Cypher 参数化执行层（psycopg3 扩展协议）

历史背景：AGE 1.5 的 cypher(graph_name, $$查询体$$, $n) 三个入参中，图名与查询体
只接受 SQL 字面量，第三参 params 只接受协议级绑定参数。psycopg2 只做客户端拼接、
产生不了协议参数，这就是"AGE 参数绑定不可用"、历史查询全面退化为 f-string +
_escape 内联转义的根因（原 STATUS 已知问题 6）。

本模块改用 psycopg3（传参时走扩展协议，绑定值以 $n 形态发往服务端）：
- 查询体只允许 $x 命名占位，外部值（搜索词/节点 id/实体名/笔记文本）一律进 params；
- 图名必须为字面量（AGE 限制），经 GRAPH_NAME_RE 字符集白名单校验——图名由 API
  查询参数透传，历史上无转义直拼进 cypher('...')，是真实存在的注入面；
- 字面量与受信查询体经 psycopg sql.Literal / sql.SQL 安全渲染，不手写拼接。
"""

import json
import re
from typing import Any, Optional

import psycopg
from psycopg import sql

# 图名字面量白名单：注册表命名形如 kg_{净化文件名}_{uuid8}，恒在该字符集内
GRAPH_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def build_dsn() -> str:
    """从 settings 构建 PostgreSQL 连接串（与 AGE 同实例）"""
    from app.config import settings
    return (
        f"host={settings.AGE_HOST} "
        f"port={settings.AGE_PORT} "
        f"dbname={settings.AGE_DB} "
        f"user={settings.AGE_USER} "
        f"password={settings.AGE_PASSWORD}"
    )


def connect_age(dsn: Optional[str] = None, *, autocommit: bool = True):
    """建立 AGE 连接（默认 autocommit；加载 age 扩展与 search_path，均为会话级）。

    建图全量写入传 ``autocommit=False``，由调用方用 ``conn.transaction()``
    包住整张图；初始化语句先提交，保证事务从干净状态开始。
    """
    conn = psycopg.connect(dsn or build_dsn())
    try:
        conn.autocommit = autocommit
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")
        if not autocommit:
            conn.commit()
        return conn
    except Exception:
        conn.close()
        raise


def execute_cypher(cur, graph_name: str, body: str, columns: str,
                   params: Optional[dict[str, Any]] = None) -> None:
    """执行一条 Cypher 查询

    body：代码内字面量，仅允许 $x 命名占位（以 sql.SQL 声明为受信文本）；
    columns：AS (...) 列签名，代码内字面量；
    params：外部值 → $x 的绑定字典，经 json.dumps 走协议参数下发；None 为无参查询。
    """
    if not GRAPH_NAME_RE.match(graph_name or ""):
        raise ValueError(f"非法图谱名: {graph_name!r}")
    if params is not None:
        cur.execute(
            sql.SQL("SELECT * FROM cypher({g}, $$ {b} $$, %s::agtype) AS ({c})")
            .format(g=sql.Literal(graph_name), b=sql.SQL(body), c=sql.SQL(columns)),
            (json.dumps(params, ensure_ascii=False),),
        )
    else:
        cur.execute(
            sql.SQL("SELECT * FROM cypher({g}, $$ {b} $$) AS ({c})")
            .format(g=sql.Literal(graph_name), b=sql.SQL(body), c=sql.SQL(columns)),
        )
