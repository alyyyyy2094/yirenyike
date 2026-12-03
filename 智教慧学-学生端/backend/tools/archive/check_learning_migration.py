"""在独立数据库或临时 PostgreSQL schema 验证 032～039，不操作业务表。"""
import argparse
import asyncio
import importlib.util
import os
from pathlib import Path
import sys
from uuid import uuid4
from datetime import datetime, timezone

os.environ["DEBUG"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from app.models import Student, KgGraph, Course, Question, ExerciseRecord
from app.models.learning_run import (LearningAgentCall, LearningAgentDecision, LearningTutoring, LearningDiagnosis, LearningCatalog, LearningResource, LearnerCourseState, LearningRun,
    LearningActivity, LearningExposure, LearningAttempt, LearningCommand, LearningTopic, LearningSectionAsk,
    LearningGoalSession, LearningGoalSessionTurn)

MODELS = (LearningCatalog, LearningResource, LearnerCourseState, LearningRun, LearningActivity,
          LearningExposure, LearningAttempt, LearningCommand)


def check(connection):
    for model in (Student, KgGraph, Course, Question, ExerciseRecord):
        model.__table__.create(connection)
    path = Path(__file__).resolve().parents[2] / "alembic/versions/032_learning_runs.py"
    spec = importlib.util.spec_from_file_location("learning_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()
        for model in MODELS:
            columns = inspect(connection).get_columns(model.__tablename__)
            assert {c["name"]: c["nullable"] for c in columns} == {c.name: c.nullable for c in model.__table__.columns if c.name != 'agent_policy'}
            assert {i["name"] for i in inspect(connection).get_indexes(model.__tablename__) if not i.get("duplicates_constraint")} == {i.name for i in model.__table__.indexes}
        migration.downgrade()
        assert not set(m.__tablename__ for m in MODELS) & set(inspect(connection).get_table_names())
        migration.upgrade()
        connection.execute(Course.__table__.insert().values(course_id=999, course_name="迁移合成课程", is_public=True))
        connection.execute(LearningCatalog.__table__.insert().values(course_id=999,kg_id=123,node_name="合成节点",node_uid="fixture:uid",revision=7))
        next_path = path.with_name("033_learning_topics.py")
        spec = importlib.util.spec_from_file_location("topic_migration", next_path)
        topic_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(topic_migration)
        topic_migration.upgrade()
        row = connection.execute(text("SELECT scope,node_uid,revision FROM learning_topics WHERE course_id=999")).one()
        assert tuple(row) == ("binary_tree.inorder", "fixture:uid", 7)
        columns = inspect(connection).get_columns("learning_topics")
        assert {c["name"]: c["nullable"] for c in columns} == {c.name:c.nullable for c in LearningTopic.__table__.columns}
        topic_migration.downgrade()
        topic_migration.upgrade()
        assert connection.execute(text("SELECT count(*) FROM learning_topics")).scalar() == 1
        spec = importlib.util.spec_from_file_location('diagnosis_migration', path.with_name('034_learning_diagnoses.py'))
        diagnosis_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(diagnosis_migration)
        diagnosis_migration.upgrade()
        columns = inspect(connection).get_columns('learning_diagnoses')
        assert {c['name']:c['nullable'] for c in columns} == {c.name:c.nullable for c in LearningDiagnosis.__table__.columns}
        assert {i['name'] for i in inspect(connection).get_indexes('learning_diagnoses')} == {i.name for i in LearningDiagnosis.__table__.indexes}
        diagnosis_migration.downgrade()
        assert 'learning_diagnoses' not in inspect(connection).get_table_names()
        diagnosis_migration.upgrade()
        spec = importlib.util.spec_from_file_location('tutoring_migration', path.with_name('035_learning_tutorings.py'))
        tutoring_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tutoring_migration)
        tutoring_migration.upgrade()
        columns = inspect(connection).get_columns('learning_tutorings')
        assert {c['name']:c['nullable'] for c in columns} == {c.name:c.nullable for c in LearningTutoring.__table__.columns}
        assert {i['name'] for i in inspect(connection).get_indexes('learning_tutorings')} == {i.name for i in LearningTutoring.__table__.indexes}
        assert {c['name'] for c in inspect(connection).get_check_constraints('learning_tutorings')} == {'ck_tutoring_target'}
        tutoring_migration.downgrade()
        assert 'learning_tutorings' not in inspect(connection).get_table_names()
        tutoring_migration.upgrade()
        spec = importlib.util.spec_from_file_location('decision_migration', path.with_name('036_learning_agent_decisions.py'))
        decision_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(decision_migration)
        connection.execute(Student.__table__.insert().values(stu_id=999, stu_name='迁移合成学生'))
        connection.execute(LearningRun.__table__.insert().values(id='fixture:legacy-run', stu_id=999, course_id=999,
            goal='迁移合成目标', scope='binary_tree.inorder', minutes=20, kg_id=123, node_name='合成节点', node_uid='fixture:uid', planning_requests=3, created_at=datetime.now(timezone.utc).replace(tzinfo=None), updated_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        decision_migration.upgrade()

        spec = importlib.util.spec_from_file_location('policy_migration', path.with_name('037_learning_agent_policy.py'))
        policy_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(policy_migration)
        policy_migration.upgrade()
        assert connection.execute(text("SELECT agent_policy FROM learning_runs WHERE id='fixture:legacy-run'")).scalar() is None
        assert connection.execute(text("SELECT planning_requests FROM learning_runs WHERE id='fixture:legacy-run'")).scalar() == 3
        columns = inspect(connection).get_columns('learning_runs')
        assert {c['name']: c['nullable'] for c in columns} == {c.name: c.nullable for c in LearningRun.__table__.columns}
        policy_migration.downgrade()
        assert 'agent_policy' not in {c['name'] for c in inspect(connection).get_columns('learning_runs')}
        policy_migration.upgrade()
        assert connection.execute(text("SELECT count(*) FROM learning_agent_calls WHERE run_id='fixture:legacy-run' AND status='unknown' AND usage IS NULL")).scalar() == 3
        assert connection.execute(text("SELECT planning_requests FROM learning_runs WHERE id='fixture:legacy-run'")).scalar() == 3
        for model in (LearningAgentCall, LearningAgentDecision):
            columns = inspect(connection).get_columns(model.__tablename__)
            assert {c['name']:c['nullable'] for c in columns} == {c.name:c.nullable for c in model.__table__.columns}
            assert {i['name'] for i in inspect(connection).get_indexes(model.__tablename__) if not i.get('duplicates_constraint')} == {i.name for i in model.__table__.indexes}
        decision_migration.downgrade()
        assert 'learning_agent_calls' not in inspect(connection).get_table_names()
        decision_migration.upgrade()
        spec = importlib.util.spec_from_file_location('section_ask_migration', path.with_name('038_learning_section_asks.py'))
        section_ask_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(section_ask_migration)
        section_ask_migration.upgrade()
        new_columns = {'reply_to_id', 'mode', 'intent'}
        columns = inspect(connection).get_columns('learning_section_asks')
        assert {c['name']: c['nullable'] for c in columns if c['name'] not in new_columns} == {
            c.name: c.nullable for c in LearningSectionAsk.__table__.columns if c.name not in new_columns}
        assert {i['name'] for i in inspect(connection).get_indexes('learning_section_asks') if not i.get('duplicates_constraint')} == {
            'ix_learning_section_asks_stu_id', 'ix_learning_section_asks_section_uid'}
        assert 'ck_section_ask_status' in {c['name'] for c in inspect(connection).get_check_constraints('learning_section_asks')}
        spec = importlib.util.spec_from_file_location('section_tutoring_migration', path.with_name('039_learning_section_tutoring.py'))
        section_tutoring_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(section_tutoring_migration)
        section_tutoring_migration.upgrade()
        columns = inspect(connection).get_columns('learning_section_asks')
        assert {c['name']: c['nullable'] for c in columns} == {c.name: c.nullable for c in LearningSectionAsk.__table__.columns}
        assert {i['name'] for i in inspect(connection).get_indexes('learning_section_asks') if not i.get('duplicates_constraint')} == {
            i.name for i in LearningSectionAsk.__table__.indexes}
        assert {'ck_section_ask_status', 'ck_section_ask_mode', 'ck_section_ask_intent'} <= {
            c['name'] for c in inspect(connection).get_check_constraints('learning_section_asks')}
        section_tutoring_migration.downgrade()
        assert new_columns.isdisjoint({c['name'] for c in inspect(connection).get_columns('learning_section_asks')})
        section_ask_migration.downgrade()
        assert 'learning_section_asks' not in inspect(connection).get_table_names()
        section_ask_migration.upgrade()
        section_tutoring_migration.upgrade()
        spec = importlib.util.spec_from_file_location('goal_session_migration', path.with_name('040_learning_goal_sessions.py'))
        goal_session_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(goal_session_migration)
        goal_session_migration.upgrade()
        for model in (LearningGoalSession, LearningGoalSessionTurn):
            columns = inspect(connection).get_columns(model.__tablename__)
            assert {c['name']: c['nullable'] for c in columns} == {c.name: c.nullable for c in model.__table__.columns}
            assert {i['name'] for i in inspect(connection).get_indexes(model.__tablename__) if not i.get('duplicates_constraint')} == {
                i.name for i in model.__table__.indexes}
        assert {'ck_goal_session_status'} <= {c['name'] for c in inspect(connection).get_check_constraints('learning_goal_sessions')}
        assert {'ck_goal_turn_status'} <= {c['name'] for c in inspect(connection).get_check_constraints('learning_goal_session_turns')}
        goal_session_migration.downgrade()
        assert {'learning_goal_sessions', 'learning_goal_session_turns'}.isdisjoint(inspect(connection).get_table_names())
        goal_session_migration.upgrade()


async def postgres():
    from app.core.database import engine
    name = "verify_learning_" + uuid4().hex
    async with engine.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{name}"'))
        await connection.execute(text(f'SET LOCAL search_path TO "{name}"'))
        await connection.run_sync(check)
        # 名称仅由随机 UUID 组成；所有测试对象都限制在新建 schema。
        await connection.execute(text(f'DROP SCHEMA "{name}" CASCADE'))
    await engine.dispose()
    print("PostgreSQL：032～040升级、表结构、旧锚点/预算保留、降级和重建通过；临时schema已删除")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--postgres", action="store_true")
    args = parser.parse_args()
    if args.postgres:
        asyncio.run(postgres())
    else:
        with create_engine("sqlite:///:memory:").begin() as connection:
            check(connection)
        print("SQLite：032～040升级、表结构、旧锚点/预算保留、降级和重建通过")

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
