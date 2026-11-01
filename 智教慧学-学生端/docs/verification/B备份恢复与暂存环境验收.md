# B 备份恢复与暂存环境验收

日期：2026-10-11。用户授权备份恢复验证与独立暂存库搭建。正式代码基线5696313；B分支不切换，origin/main146f526已fetch，其视频改动本轮未合入。原Windows5432/chuma没有执行任何DDL、DML、stamp、扩展安装或dump恢复。

## 保留的实际材料

| 项目 | 实际位置/标识 |
| --- | --- |
| 新鲜备份 | `D:\智慧教育\联调工具\备份与暂存\20261011-234603-17a8d1c9\chuma-fresh.dump` |
| 格式/大小 | PostgreSQL16自定义归档，51857字节；pg_restore --list通过 |
| SHA256 | `c795a59221de8fec7fa7b603b0a724d078a09bb7647b3e734f38dc717824ff1d` |
| 恢复副本 | Ubuntu独立PG55433 / `chuma_b_restore_44f6c371` |
| 持久暂存库 | Ubuntu独立PG55433 / `chuma_b_stage_44f6c371` |
| 核对清单与报告 | 同目录`manifest.json`、`stage-audit.json`及备份/恢复/迁移/后端日志 |
| 暂存配置 | 同目录`stage.env`，新生成JWT/服务凭据、AI显式禁用、Redis127.0.0.1:16379/1；配置和备份均在仓库外 |

备份含账号及历史业务数据，应只在本机授权目录保留，不发送或纳入Git。上述摘要不包含密码、JWT或模型Key。两个新库名字由本次生成，创建前无同名库；脚本不覆盖既有库。验收后副本、暂存库和备份均保留。

## 备份与恢复验证

原库以REPEATABLE READ/READ ONLY事务导出快照，pg_dump使用该快照、源连接显式5432/chuma且default_transaction_read_only=on；不用旧db_dump.sql，不调用应用setup。源数据保持原样。

完整新备份恢复到独立新库，pg_restore --exit-on-error通过。副本对象由独立环境现有chuma角色所有，未恢复Windows角色/ACL；角色授权重建不属于本轮。这是数据库内容恢复验证，不是集群全局角色/配置备份。

17张用户表逐表比较行数与按行JSON稳定排序得到的内容摘要，全部一致；全部用户序列last_value/is_called一致。再次只读连接原库与副本，对比列类型/可空/默认值、约束、索引和扩展，全部一致；原库与备份记录的内容/序列摘要仍一致。

保留的数据包括students1、kg_graphs2、learning_nodes3、node_answer_events4、node_learning_states2；其余用户表均0行。表数据摘要仅存本机manifest，不在文档展示账号资料或事件正文。原库只有plpgsql，没有已安装AGE扩展，因此这份备份不含可用AGE图的恢复证据；两条kg_graphs登记不能当作真实图节点。

## 暂存库验证

使用已安装的Ubuntu24.04/PG16.15/AGE1.5.0/pgvector0.8.7，未重装环境。独立新库从template0创建，安装AGE并由当前正式仓库Alembic base→024在线迁移，未create_all、stamp或还原旧结构。实际扩展含age/vector/pg_trgm。

核对：唯一版本024、vector(512)、全部已注册ORM和显式导入的操作题模型列/主键一致；完整目录结构/索引报告保留。暂存库未导入旧账号、图谱登记或旧节点事件，保持新业务结构；操作题迁移自带的通用种子保留。新库没有真实数据结构图、教材向量或学生学习记录，不能据此声明学习闭环可用。

以暂存环境变量临时启动当前后端，绑定127.0.0.1:8009：/health返回200；/api/learning/plans/current无Bearer返回403（既有HTTPBearer契约），无效Bearer返回401。首次夹具把匿名误写为401，核对依赖与真实日志后更正为403，业务认证代码未改。所有验收子服务结束后关闭，无真实模型/Redis调用、浏览器验收或学生入账测试。

真实模型Key未复制；暂存AI地址为明确禁用的127.0.0.1:1，不能伪装成模型效果验收。Redis配置指向独立16379的逻辑库1，未接入原缓存；本轮未启动Redis。

## 下次启动方式

数据库数据持久保留，验证结束停止独立55433服务，原5432仍可连接。下次按需启动已有服务（不要重跑setup/备份建库脚本）：

```powershell
wsl -d Ubuntu-24.04 -u root -- pg_ctlcluster 16 main start
& 'D:\智慧教育\project\.venv\Scripts\python.exe' 'D:\智慧教育\联调工具\run-stage-backend.py'
```

启动器核对确切暂存库及独立Redis地址，读取仓库外stage.env；仅启动本机8009，不建表/迁移。需要缓存或图谱构建时另启动已授权的独立Redis16379并核对逻辑库1，AI仍需后续独立配置。WSL退出/重新进入可能由系统服务自动启动集群，应以实际状态为准。

禁止再次执行`backup-and-stage.py`当作日常启动；它是本次编排材料，会建立另一组新库。`verify-stage-ready.py`是本次副本/HTTP复验，会重新生成本地JWT/服务凭据，不作为日常启动器。

## 后续边界

下一项B工作是向暂存环境接入独立同库AGE服务、原创数据结构题与测试账号，验证真实HTTP做题→掌握度→计划/每日/卡点/复习，失败零写入和图/UID隔离；随后配合A/C验收真实模型与页面。导入旧数据前必须逐项核对身份，旧节点账本不自动转换。未切换网站配置、未部署原库、未push/PR/main合并。
