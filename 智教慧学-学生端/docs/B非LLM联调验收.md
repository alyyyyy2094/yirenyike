# B 非LLM独立库联调验收

验收日期：2026-10-06。分支 feature/b-learning-state；保持三个既有 B 提交，不切换分支。fetch 后 origin/main 为1e926a2，已包含在本分支中；本地 main 指针较旧，未切换/重写 main。

## 环境与启动

正式代码位于 `D:\智慧教育\zhihuijiaoxue\智教慧学-学生端`。旧 `project` 只复用 Python 与数据库启动脚本。后端由仓库外 `D:\智慧教育\联调工具\local_integration.py serve` 启动，明确设置 DATABASE_URL 为 chuma_b_integration，并禁用 AI 上游。前端8008由正式仓库 frontend 的 Vite 启动，代理8006。

本次确认旧服务未提供响应后启动数据库和新服务；不恢复旧 dump，不调用 setup，不覆盖原库。数据库为现有便携 PostgreSQL；独立库原有 ORM 建表结构及4道原创客观题继续使用。沙箱内 HTTP 套接字被拒绝、ASGI 首项停滞；提升权限后22项单元测试通过，两个端口真实HTTP回归通过。没有安装依赖或执行审计自动修复。

## 可重复运行

脚本不自动判断数据库名。执行者必须核对服务启动配置连接独立库，再传确认参数；脚本会创建两名新验收学生，并保存一名学生的两次作答。不要在原 chuma 或生产库上运行。

PowerShell，从正式 backend 目录执行：

```powershell
& 'D:\智慧教育\project\.venv\Scripts\python.exe' -m unittest discover -s tests -v
& 'D:\智慧教育\project\.venv\Scripts\python.exe' tests/integration_learning_http.py --confirm-isolated-database
& 'D:\智慧教育\project\.venv\Scripts\python.exe' tests/integration_learning_http.py --base-url http://127.0.0.1:8008 --confirm-isolated-database
```

HTTP脚本显式运行，不由 unittest discovery 自动执行；失败抛异常并非零退出，不使用可被 Python -O 禁用的 assert。仅允许8006/8008地址，只选择指定原创栈单选题，不输出JWT。需要环境允许本机套接字访问。

## 本次结果

| 验证项 | 8006后端 | 8008代理 |
| --- | --- | --- |
| 未登录掌握度/错题/Agent请求拒绝 | 通过 | 通过 |
| 新账号无学习记录 | 通过 | 通过 |
| 栈错答：掌握度0、次数1、答对0、weak | 通过 | 通过 |
| 当前错题1道，栈/单选分组 | 通过 | 通过 |
| 名单省略等价null；[]及未知节点为空；栈过滤准确 | 通过 | 通过 |
| 第二账号掌握度与错题仍为空 | 通过 | 通过 |
| 错题limit=0拒绝 | 通过 | 通过 |
| 改对：掌握度0.5、次数2、答对1、learning、当前错题0 | 通过 | 通过 |
| 学习进度及空图谱列表 | 通过 | 通过 |

本次后端验收账号：verify-ad09b6aac1@chuma.local / verify-a260e73b0c@chuma.local。代理验收账号：verify-b01c1a0c23@chuma.local / verify-f02f0a3c70@chuma.local。各组第一名作答、第二名冷启动，密码均为独立库测试密码 Demo2026!。它们的结果不属于 demo@chuma.local。

## 验收边界

同日画像修复后已重启独立库后端并重跑8006/8008回归，新增登录后失效图谱ID返回404检查，两个地址均通过且未请求模型。此次后端账号verify-2409522b4c@chuma.local / verify-1948c8a6a2@chuma.local，代理账号verify-b5f7aeb8d4@chuma.local / verify-cae94e0e8d@chuma.local。图范围解析超时503及画像降级由ASGI替身验证，真实图谱换绑隔离由内存SQL验证，未在真实AGE图上验收。

8008代理通过证明请求可转发到真实后端，不代表页面组件已消费接口。MistakePatterns仍为demo，未修改C前端职责；偏好页状态灯不能作为服务检测证据。浏览器视觉/按钮交互未实测。

未部署AGE/Redis、未创建真实图谱，不伪造UID；真实图谱显示与掌握度上色未验收。独立库此前按ORM create_all建表，此次没有执行Alembic，不宣称迁移通过。未调用模型，Agent真实回答/错题误区分析、quick/deep画像均未验收。卡点与复习队列仍待开发；暂缓的期末急救未开发。
