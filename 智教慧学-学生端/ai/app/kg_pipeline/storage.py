"""Apache AGE 持久化适配器

通过 PostgreSQL 协议操作 AGE 扩展的 Cypher 接口（psycopg3 扩展协议，查询参数化）。
AGE 图数据模型：
  - Vertex label: Entity
    - Properties: id (str), name (str), type (str), description (str)
  - Edge label: RELATION
    - Properties: relationship_name (str), description (str)
"""

import json
import logging
import uuid
from typing import Optional

import networkx as nx
import psycopg

from app.config import settings
from app.kg_pipeline.age_client import connect_age, execute_cypher
from app.kg_pipeline.edge_contract import contract_fields
from app.kg_pipeline.edge_relations import relations_json, relations_of

logger = logging.getLogger(__name__)


class AgeConnectionError(Exception):
    """AGE 数据库连接失败"""
    pass


def _build_dsn() -> str:
    """从 settings 构建 PostgreSQL DSN"""
    return (
        f"host={settings.AGE_HOST} "
        f"port={settings.AGE_PORT} "
        f"dbname={settings.AGE_DB} "
        f"user={settings.AGE_USER} "
        f"password={settings.AGE_PASSWORD}"
    )


def _s(value: Optional[str]) -> str:
    """None 兜底为空串（与历史 _escape(None) 行为一致，LLM 抽取字段可能为 None）"""
    return value if value is not None else ""


class AgeStorage:
    """Apache AGE 持久化适配器"""

    def __init__(self, dsn: Optional[str] = None, graph_name: Optional[str] = None):
        self._dsn = dsn or _build_dsn()
        if graph_name:
            self._graph_name = graph_name
        else:
            # 不再回退到 .env 中硬编码的 AGE_GRAPH_NAME（chuma_kg 已被删除），
            # 而是从数据库 kg_graphs 表解析真实存在的图谱。
            from app.kg_pipeline.graph_registry import resolve_default_graph
            self._graph_name = resolve_default_graph()
        # 图名经 API 查询参数透传且只能以字面量进 cypher()（AGE 限制），
        # 字符集白名单在入口处拦截注入（合法注册名 kg_{净化名}_{uuid8} 恒命中）
        from app.kg_pipeline.age_client import GRAPH_NAME_RE
        if self._graph_name and not GRAPH_NAME_RE.match(self._graph_name):
            raise ValueError(f"非法图谱名: {self._graph_name!r}")

    def _get_conn(self, *, autocommit: bool = True):
        """创建 AGE 数据库连接（psycopg3，默认 autocommit，已加载 age 扩展）"""
        try:
            return connect_age(self._dsn, autocommit=autocommit)
        except psycopg.OperationalError as e:
            raise AgeConnectionError(f"Cannot connect to AGE: {e}") from e

    def initialize_graph(self) -> None:
        """初始化 AGE 图（幂等）"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM ag_catalog.create_graph(%s)", (self._graph_name,))
        except (psycopg.errors.DuplicateObject, psycopg.errors.InvalidSchemaName):
            logger.info(f"Graph '{self._graph_name}' already exists, skipping")
        except Exception as e:
            raise AgeConnectionError(
                f"Graph initialization failed for '{self._graph_name}': {e}"
            ) from e
        finally:
            conn.close()

    def write_graph(self, graph: nx.DiGraph) -> int:
        """将 NetworkX 图写入 AGE

        Args:
            graph: NetworkX DiGraph

        Returns:
            写入的边数
        """
        # 批量建图必须原子：节点/边全部写成功后再提交，中途失败回滚，
        # 避免半张图被后端误判为 completed。单条 CRUD 仍保持 autocommit。
        conn = self._get_conn(autocommit=False)
        edge_count = 0

        try:
            with conn.cursor() as cur:
                for node_id, attrs in graph.nodes(data=True):
                    name = _s(attrs.get("name", node_id))
                    ntype = _s(attrs.get("type", "Concept"))
                    desc = _s(attrs.get("description", ""))
                    # 稳定 UID（服务端 uuid4 生成，非外部输入）；内存图未携带时就地生成兜底
                    node_uid = _s(attrs.get("uid") or str(uuid.uuid4()))
                    execute_cypher(
                        cur, self._graph_name,
                        "MERGE (n:Entity {id: $id}) "
                        "SET n.name = $name, n.type = $ntype, "
                        "n.description = $desc, n.uid = $uid, "
                        "n.primary_section_uid = $psuid, n.chapter_kind = $ckind, "
                        "n.prereq_status = $prereq_status, n.fact_cards = $fact_cards",
                        "n agtype",
                        {"id": node_id, "name": name, "ntype": ntype,
                         "desc": desc, "uid": node_uid,
                         "psuid": _s(attrs.get("primary_section_uid")),
                         "ckind": _s(attrs.get("chapter_kind")),
                         "prereq_status": _s(attrs.get("prereq_status")),
                         "fact_cards": json.dumps(
                             attrs.get("fact_cards") or [], ensure_ascii=False
                         )},
                    )

                for src, dst, attrs in graph.edges(data=True):
                    rel_name = _s(attrs.get("relationship_name", "related_to"))
                    desc = _s(attrs.get("description", ""))
                    # 同一对端点可能有多关系；relations 为 JSON 字符串，
                    # 读口展开为多条边。主关系字段保持旧消费方兼容。
                    relations = relations_of(attrs)
                    payload = []
                    for relation in relations:
                        payload.append({
                            **relation,
                            **contract_fields(
                                graph_name=self._graph_name,
                                source=src,
                                target=dst,
                                relation=relation["relationship_name"],
                                source_chunk_index=attrs.get("source_chunk_index"),
                                source_chunk_id=relation.get("source_chunk_id") or attrs.get("source_chunk_id"),
                                evidence_text=relation.get("evidence_text") or attrs.get("evidence_text"),
                                evidence_span=relation.get("evidence_span") or attrs.get("evidence_span"),
                                confidence=relation.get("confidence") or attrs.get("confidence"),
                                review_status=relation.get("review_status") or attrs.get("review_status"),
                                layer=relation.get("layer") or attrs.get("layer"),
                                relation_version=relation.get("relation_version") or attrs.get("relation_version"),
                                edge_uid=relation.get("edge_uid") or attrs.get("edge_uid"),
                            ),
                        })
                    primary = payload[0]
                    rel_json = json.dumps(payload, ensure_ascii=False)
                    # 全量建图也必须幂等：同一对端点只保留一条 RELATION，
                    # 全部关系放在 relations JSON 中；重复写入只更新属性，不新增边。
                    # AGE 对“MERGE + SET 带参数”存在静默不写属性的问题，拆成
                    # MERGE 建边 + MATCH/SET 更新两步，已用真实 AGE 临时图验证。
                    execute_cypher(
                        cur, self._graph_name,
                        "MATCH (a:Entity {id: $src}) "
                        "MATCH (b:Entity {id: $dst}) "
                        "MERGE (a)-[r:RELATION]->(b)",
                        "r agtype",
                        {"src": src, "dst": dst},
                    )
                    execute_cypher(
                        cur, self._graph_name,
                        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                        "SET r.relationship_name = $rel, r.description = $desc, "
                        "r.relations = $relations, r.edge_uid = $edge_uid, "
                        "r.source_chunk_id = $chunk_id, r.evidence_text = $evidence_text, "
                        "r.evidence_span = $evidence_span, r.confidence = $confidence, "
                        "r.review_status = $review_status, r.layer = $layer, "
                        "r.relation_version = $relation_version",
                        "r agtype",
                        {"src": src, "dst": dst, "rel": rel_name, "desc": desc,
                         "relations": rel_json,
                         "edge_uid": primary["edge_uid"],
                         "chunk_id": primary["source_chunk_id"],
                         "evidence_text": primary["evidence_text"],
                         "evidence_span": primary["evidence_span"],
                         "confidence": primary["confidence"],
                         "review_status": primary["review_status"],
                         "layer": primary["layer"],
                         "relation_version": primary["relation_version"]},
                    )
                    edge_count += 1

            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                logger.exception("AGE write rollback failed")
            if isinstance(e, AgeConnectionError):
                raise
            logger.error(f"AGE write failed: {e}")
            raise AgeConnectionError(f"AGE write failed: {e}") from e
        finally:
            conn.close()

        return edge_count

    def clear_graph(self) -> None:
        """清除当前图的所有数据"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (n) DETACH DELETE n",
                    "n agtype",
                )
        except psycopg.Error as e:
            logger.error(f"AGE clear failed: {e}")
            raise AgeConnectionError(f"AGE clear failed: {e}") from e
        finally:
            conn.close()

    def drop_graph(self) -> None:
        """删除当前 AGE 图（包括所有节点、边和图结构）"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM ag_catalog.drop_graph(%s, true)",
                    (self._graph_name,),
                )
        except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
            logger.info(f"Graph '{self._graph_name}' does not exist, nothing to drop")
        except psycopg.Error as e:
            logger.error(f"AGE drop failed: {e}")
            raise AgeConnectionError(f"AGE drop failed: {e}") from e
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # 单条 CRUD — 供知识图谱编辑使用
    # ------------------------------------------------------------------

    def create_node(self, name: str, ntype: str = "Concept",
                    description: str = "") -> dict:
        """创建单个节点，返回 {node_id, name, type, description}"""
        import uuid as _uuid
        node_id = str(_uuid.uuid4())
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                execute_cypher(
                    cur, self._graph_name,
                    "CREATE (n:Entity {id: $id, name: $name, type: $ntype, description: $desc}) "
                    "RETURN n.id, n.name, n.type, n.description",
                    "id agtype, name agtype, ntype agtype, \"desc\" agtype",
                    {"id": node_id, "name": name, "ntype": ntype, "desc": description},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError("CREATE node returned no result")
                from app.kg_pipeline.queries import _strip_agtype
                return {
                    "node_id": _strip_agtype(row[0]),
                    "name": _strip_agtype(row[1]),
                    "type": _strip_agtype(row[2]),
                    "description": _strip_agtype(row[3]),
                }
        except psycopg.Error as e:
            logger.error(f"AGE create_node failed: {e}")
            raise AgeConnectionError(f"AGE create_node failed: {e}") from e
        finally:
            conn.close()

    def update_node(self, node_id: str, **fields) -> dict:
        """更新节点属性（name/type/description），返回更新后的完整属性

        仅设置传入的字段，未传入的字段保持不变。
        """
        allowed = {"name", "type", "description"}
        updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not updates:
            # 无需更新，直接返回当前值
            return self._get_node(node_id)

        # 键来自 allowed 白名单，值全部走协议参数
        set_clauses = ", ".join(f"n.{key} = ${key}" for key in updates)
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                execute_cypher(
                    cur, self._graph_name,
                    f"MATCH (n:Entity {{id: $nid}}) SET {set_clauses} "
                    "RETURN n.id, n.name, n.type, n.description",
                    "id agtype, name agtype, ntype agtype, \"desc\" agtype",
                    {"nid": node_id, **updates},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(
                        f"Node '{node_id}' not found for update"
                    )
                from app.kg_pipeline.queries import _strip_agtype
                return {
                    "node_id": _strip_agtype(row[0]),
                    "name": _strip_agtype(row[1]),
                    "type": _strip_agtype(row[2]),
                    "description": _strip_agtype(row[3]),
                }
        except psycopg.Error as e:
            logger.error(f"AGE update_node failed: {e}")
            raise AgeConnectionError(f"AGE update_node failed: {e}") from e
        finally:
            conn.close()

    def _get_node(self, node_id: str) -> dict:
        """获取单个节点属性（内部辅助方法）"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (n:Entity {id: $nid}) "
                    "RETURN n.id, n.name, n.type, n.description",
                    "id agtype, name agtype, ntype agtype, \"desc\" agtype",
                    {"nid": node_id},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(f"Node '{node_id}' not found")
                from app.kg_pipeline.queries import _strip_agtype
                return {
                    "node_id": _strip_agtype(row[0]),
                    "name": _strip_agtype(row[1]),
                    "type": _strip_agtype(row[2]),
                    "description": _strip_agtype(row[3]),
                }
        finally:
            conn.close()

    def delete_node(self, node_id: str) -> tuple[str, int]:
        """删除节点及其所有关联边，返回 (deleted_node_id, deleted_edge_count)"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                # 先统计关联边数
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (n:Entity {id: $nid})-[r]-() RETURN count(r)",
                    "cnt agtype",
                    {"nid": node_id},
                )
                row = cur.fetchone()
                from app.kg_pipeline.queries import _strip_agtype
                edge_count = int(_strip_agtype(row[0])) if row else 0

                # DETACH DELETE 同时删除节点和关联边
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (n:Entity {id: $nid}) DETACH DELETE n",
                    "n agtype",
                    {"nid": node_id},
                )
                return (node_id, edge_count)
        except psycopg.Error as e:
            logger.error(f"AGE delete_node failed: {e}")
            raise AgeConnectionError(f"AGE delete_node failed: {e}") from e
        finally:
            conn.close()

    def create_edge(self, source_id: str, target_id: str,
                    relationship_name: str = "related_to",
                    description: str = "", *,
                    evidence_text: str = "",
                    source_chunk_id: str = "",
                    evidence_span: str = "",
                    confidence: str | None = None,
                    review_status: str | None = None,
                    layer: str | None = None,
                    relation_version: str | None = None,
                    edge_uid: str | None = None) -> dict:
        """创建边，返回 {source_node_id, target_node_id, relationship_name, description}

        如果 source 或 target 节点不存在，抛出 AgeConnectionError。
        如果边已存在，抛出 AgeConnectionError（由调用方转为 409）。
        """
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                # 检查边是否已存在
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "WHERE r.relationship_name = $rel RETURN count(r)",
                    "cnt agtype",
                    {"src": source_id, "dst": target_id, "rel": relationship_name},
                )
                row = cur.fetchone()
                from app.kg_pipeline.queries import _strip_agtype
                existing = int(_strip_agtype(row[0])) if row else 0
                if existing > 0:
                    raise AgeConnectionError(
                        f"Edge from '{source_id}' to '{target_id}' with relation "
                        f"'{relationship_name}' already exists"
                    )

                contract = contract_fields(
                    graph_name=self._graph_name,
                    source=source_id,
                    target=target_id,
                    relation=relationship_name,
                    source_chunk_id=source_chunk_id,
                    evidence_text=evidence_text,
                    evidence_span=evidence_span,
                    confidence=confidence,
                    review_status=review_status,
                    layer=layer,
                    relation_version=relation_version,
                    edge_uid=edge_uid,
                )
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src}) "
                    "MATCH (b:Entity {id: $dst}) "
                    "CREATE (a)-[r:RELATION {relationship_name: $rel, description: $desc, "
                    "relations: $relations, edge_uid: $edge_uid, source_chunk_id: $chunk_id, "
                    "evidence_text: $evidence_text, evidence_span: $evidence_span, "
                    "confidence: $confidence, review_status: $review_status, layer: $layer, "
                    "relation_version: $relation_version}]->(b) "
                    "RETURN a.id, b.id, r.relationship_name, r.description",
                    "src agtype, tgt agtype, rel agtype, rel_desc agtype",
                    {"src": source_id, "dst": target_id,
                     "rel": relationship_name, "desc": description,
                     "relations": json.dumps([{
                         "relationship_name": relationship_name,
                         "description": description,
                         **contract,
                     }], ensure_ascii=False),
                     "edge_uid": contract["edge_uid"],
                     "chunk_id": contract["source_chunk_id"],
                     "evidence_text": contract["evidence_text"],
                     "evidence_span": contract["evidence_span"],
                     "confidence": contract["confidence"],
                     "review_status": contract["review_status"],
                     "layer": contract["layer"],
                     "relation_version": contract["relation_version"]},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(
                        f"CREATE edge failed: source '{source_id}' or target "
                        f"'{target_id}' not found"
                    )
                return {
                    "source_node_id": _strip_agtype(row[0]),
                    "target_node_id": _strip_agtype(row[1]),
                    "relationship_name": _strip_agtype(row[2]),
                    "description": _strip_agtype(row[3]),
                }
        except psycopg.Error as e:
            logger.error(f"AGE create_edge failed: {e}")
            raise AgeConnectionError(f"AGE create_edge failed: {e}") from e
        finally:
            conn.close()

    def update_edge(self, source_id: str, target_id: str, **fields) -> dict:
        """更新边属性（relationship_name/description），返回更新后的完整属性。

        修改主关系名/描述时同步维护 ``relations`` 列表，避免读口展开出旧关系。
        """
        allowed = {"relationship_name", "description", "relations"}
        updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not updates:
            return self._get_edge(source_id, target_id)

        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                from app.kg_pipeline.queries import _strip_agtype

                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "RETURN r.relationship_name, r.description, r.relations",
                    "rel agtype, rel_desc agtype, relations agtype",
                    {"src": source_id, "dst": target_id},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(
                        f"Edge from '{source_id}' to '{target_id}' not found for update"
                    )
                current_rel = _strip_agtype(row[0])
                current_desc = _strip_agtype(row[1])
                current_relations = relations_of({
                    "relationship_name": current_rel,
                    "description": current_desc,
                    "relations": _strip_agtype(row[2]),
                })

                # 未显式传 relations 时，改主关系名/描述只替换对应条目，保留其他关系。
                if "relations" not in updates:
                    new_rel = str(updates.get("relationship_name", current_rel) or current_rel)
                    new_desc = str(updates.get("description", current_desc) or "")
                    rebuilt = []
                    for item in current_relations:
                        if item["relationship_name"] == current_rel:
                            rebuilt.append({
                                **item,
                                "relationship_name": new_rel,
                                "description": new_desc,
                            })
                        else:
                            rebuilt.append(item)
                    updates["relations"] = relations_json({"relations": rebuilt})
                elif not isinstance(updates["relations"], str):
                    updates["relations"] = relations_json({"relations": updates["relations"]})

                set_clauses = ", ".join(f"r.{key} = ${key}" for key in updates)
                execute_cypher(
                    cur, self._graph_name,
                    f"MATCH (a:Entity {{id: $src}})-[r:RELATION]->(b:Entity {{id: $dst}}) "
                    f"SET {set_clauses} "
                    "RETURN a.id, b.id, r.relationship_name, r.description",
                    "src agtype, tgt agtype, rel agtype, rel_desc agtype",
                    {"src": source_id, "dst": target_id, **updates},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(
                        f"Edge from '{source_id}' to '{target_id}' not found for update"
                    )
                return {
                    "source_node_id": _strip_agtype(row[0]),
                    "target_node_id": _strip_agtype(row[1]),
                    "relationship_name": _strip_agtype(row[2]),
                    "description": _strip_agtype(row[3]),
                }
        except psycopg.Error as e:
            logger.error(f"AGE update_edge failed: {e}")
            raise AgeConnectionError(f"AGE update_edge failed: {e}") from e
        finally:
            conn.close()

    def update_edge_contract(
        self, source_id: str, target_id: str, relationship_name: str, **fields
    ) -> dict:
        """更新指定关系的合同字段，并同步 ``relations`` JSON。

        允许字段：evidence_text/source_chunk_id/evidence_span/confidence/
        review_status/layer/relation_version/edge_uid。
        """
        allowed = {
            "evidence_text", "source_chunk_id", "evidence_span", "confidence",
            "review_status", "layer", "relation_version", "edge_uid",
        }
        updates = {key: value for key, value in fields.items() if key in allowed and value is not None}
        if not updates:
            return self._get_edge(source_id, target_id)

        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                from app.kg_pipeline.queries import _strip_agtype

                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "WHERE r.relationship_name = $rel "
                    "RETURN r.relationship_name, r.description, r.relations",
                    "rel agtype, rel_desc agtype, relations agtype",
                    {"src": source_id, "dst": target_id, "rel": relationship_name},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(
                        f"Edge '{source_id}' -[{relationship_name}]-> '{target_id}' not found"
                    )
                primary = _strip_agtype(row[0])
                relations = relations_of({
                    "relationship_name": primary,
                    "description": _strip_agtype(row[1]),
                    "relations": _strip_agtype(row[2]),
                })
                for relation in relations:
                    if relation["relationship_name"] == relationship_name:
                        relation.update(updates)
                        break
                set_clauses = ["r.relations = $relations"]
                params = {
                    "src": source_id, "dst": target_id, "rel": relationship_name,
                    "relations": json.dumps(relations, ensure_ascii=False),
                }
                if relationship_name == primary:
                    for index, (key, value) in enumerate(updates.items()):
                        set_clauses.append(f"r.{key} = $v{index}")
                        params[f"v{index}"] = value
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "WHERE r.relationship_name = $rel "
                    f"SET {', '.join(set_clauses)}",
                    "r agtype",
                    params,
                )
                return {
                    "source_node_id": source_id,
                    "target_node_id": target_id,
                    "relationship_name": relationship_name,
                    **updates,
                }
        except psycopg.Error as e:
            logger.error(f"AGE update_edge_contract failed: {e}")
            raise AgeConnectionError(f"AGE update_edge_contract failed: {e}") from e
        finally:
            conn.close()

    def _get_edge(self, source_id: str, target_id: str) -> dict:
        """获取单条边属性（内部辅助方法）"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "RETURN a.id, b.id, r.relationship_name, r.description",
                    "src agtype, tgt agtype, rel agtype, rel_desc agtype",
                    {"src": source_id, "dst": target_id},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(
                        f"Edge from '{source_id}' to '{target_id}' not found"
                    )
                from app.kg_pipeline.queries import _strip_agtype
                return {
                    "source_node_id": _strip_agtype(row[0]),
                    "target_node_id": _strip_agtype(row[1]),
                    "relationship_name": _strip_agtype(row[2]),
                    "description": _strip_agtype(row[3]),
                }
        finally:
            conn.close()

    def delete_edge_relation(
        self, source_id: str, target_id: str, relationship_name: str
    ) -> int:
        """只删除指定关系名的边，返回删除条数。

        同一对端点可能同时有“包含/依赖”等多条关系；迁移和人工裁决不得用
        ``delete_edge`` 一次删光。当前 AGE 存量图多为一条 AGE 边一个关系，
        本方法按 ``relationship_name`` 精确删除。
        """
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                from app.kg_pipeline.queries import _strip_agtype

                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "WHERE r.relationship_name = $rel RETURN count(r)",
                    "cnt agtype",
                    {"src": source_id, "dst": target_id, "rel": relationship_name},
                )
                row = cur.fetchone()
                count = int(_strip_agtype(row[0])) if row else 0
                if count:
                    execute_cypher(
                        cur, self._graph_name,
                        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                        "WHERE r.relationship_name = $rel DELETE r",
                        "r agtype",
                        {"src": source_id, "dst": target_id, "rel": relationship_name},
                    )
                return count
        except psycopg.Error as e:
            logger.error(f"AGE delete_edge_relation failed: {e}")
            raise AgeConnectionError(f"AGE delete_edge_relation failed: {e}") from e
        finally:
            conn.close()

    def delete_edge(self, source_id: str, target_id: str) -> tuple[str, str]:
        """删除边，返回 (source_id, target_id)"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cur:
                execute_cypher(
                    cur, self._graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "DELETE r RETURN a.id, b.id",
                    "src agtype, tgt agtype",
                    {"src": source_id, "dst": target_id},
                )
                row = cur.fetchone()
                if row is None:
                    raise AgeConnectionError(
                        f"Edge from '{source_id}' to '{target_id}' not found for delete"
                    )
                from app.kg_pipeline.queries import _strip_agtype
                return (_strip_agtype(row[0]), _strip_agtype(row[1]))
        except psycopg.Error as e:
            logger.error(f"AGE delete_edge failed: {e}")
            raise AgeConnectionError(f"AGE delete_edge failed: {e}") from e
        finally:
            conn.close()
