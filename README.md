# 契盾 LexGuard

本地开发原型，面向中国大陆软件外包合同乙方。支持 DOCX 正文和基础表格、合同原文定位、四领域审查、逐项决策与普通 Word 对照稿。先用合成数据走通流程。

## Windows 启动

在项目根目录用 PowerShell 运行。推荐 Python 3.12、uv 和 PostgreSQL 16。本机 PostgreSQL 工具目录为 `D:\Program Files\PostgreSQL\bin`，其他环境请调整 `backend/tools/bootstrap.py` 中的 PG 路径或选用 Compose。

~~~powershell
.\start.ps1
~~~

首次启动自动创建虚拟环境、独立数据库、开发证书和随机密钥。API 在 https://127.0.0.1:8443 启动，数据库仅监听 127.0.0.1 的 54379 端口。浏览器访问根地址会自动进入 `/docs`。服务在前台运行，另开终端运行演示。停止本地服务用 `.\stop.ps1`。

## Docker Compose 启动

先开启 Docker Desktop。启动脚本使用 Python 和 cryptography 生成本地凭据，容器内运行 API 和独立 PostgreSQL。数据库使用命名卷，与 Windows 数据库分开。两种方式任选其一。并行运行时建议把 Compose 端口设为 8444。

~~~powershell
$env:LEXGUARD_PORT='8444'
.\start.ps1 -Compose
docker compose ps
~~~

若已生成 .env 和 .local 中的证书，可直接运行 `docker compose up --build -d --wait`。使用 `docker compose down` 停止容器并保留卷。默认端口也是 8443。

## 实际演示

~~~powershell
.\.venv\Scripts\python backend/tools/demo.py
~~~

演示按根目录 .env 的第一个账户登录，仅上传两份合成合同，自动模拟人工确认，重复确认和导出后删除本次创建的任务。默认写入 [docs/samples](docs/samples)，可用 `--port 8444 --output .local/compose-demo` 测试另一实例。演示确认仅用于验证接口，尚未经法律专业人员评判。

[Android 页面交互稿](docs/android-flow.html) 可以直接打开，模拟断线、核对原文、采纳、编辑、跳过及导出。此稿只使用页面内示例数据。实际接口见 [OpenAPI 定义](docs/openapi.json) 和运行中的 /docs，调用示例见 [demo.py](backend/tools/demo.py)。开发证书由 .local/cert.pem 提供，客户端需指定此证书进行 TLS 验证。当前没有向系统安装根证书，浏览器访问 `https://127.0.0.1:8443` 时需要在“高级”页面手动继续本机访问。

## 接入模型

服务默认读取根目录 .env，修改后重启。不要提交或分享该文件及 .local。保持数据库密码和 LEXGUARD_KEY 稳定，丢失密钥将无法解密存量记录。

| 配置项 | 用途 |
| --- | --- |
| LEXGUARD_TOKENS | 逗号分隔的 用户名:令牌，令牌至少 32 个 ASCII 字符。实际请求使用 Authorization 头的 Bearer 令牌部分 |
| LEXGUARD_BASE_URL | 兼容 Chat Completions 的服务根路径，按供应商填写是否包含 /v1。代码追加 /chat/completions |
| LEXGUARD_MODEL | 供应商支持的模型 ID，模型需支持 JSON 对象输出 |
| LEXGUARD_API_KEY | 供应商密钥，留空时演示只需规则模式 |
| LEXGUARD_TIMEOUT | 每次模型请求的网络超时秒数，默认 30 |
| LEXGUARD_RETENTION_DAYS | 任务保留天数，默认 30 |

`GET /health` 的 model_configured 仅说明三个模型字段都已填写。未配置模型时默认 rules，填写模型名后默认 dual。显式指定模型模式遇到失败会报告异常并保留待核实项。仅在确认服务商、数据处理范围和费用后使用外部模型。full 为一次性全文脱敏基线，最多 24000 字符，仅建议用于合成评测。single 使用单路分窗，dual 并行分析验收与回款、责任与知识产权，两个模式均结合规则和本地法源核验。

## 移动端接口顺序

1. `POST /tasks?mode=rules` 使用 multipart 字段 file，文件上限 20 MB。保存返回的任务 ID 与合同 version。每次上传会新建任务。断线后先请求 `GET /tasks/{id}` 或 `GET /tasks`，事件流 `GET /tasks/{id}/events` 仅传阶段。
2. 等待 review，检查 warnings、missing_attachments、metrics.errors 以及每项的 verified 和 issues。verified 表示程序核对通过，法律适用性单独确认。模型或法源出错时，在首次人工决策前可向 /retry 提交 version 和 decision_version。失败分支重跑，成功结果保留。
3. 向 `PUT /tasks/{id}/decisions/{finding_id}` 提交 version、最新 decision_version、action 和 applicability_confirmed。action 取 accept、edit 或 skip，edit 另传 text。使用返回的 decision_version 处理下一项。出现 409 时重新查询，避免覆盖其他人的决策。
4. 全部处理后向任务子路由 /confirm、/export 依次 POST 这两个版本字段。状态 confirmed 后冻结决策。未能核对的内容只进入未决事项。映射丢失时通过 /restore 从受控原件重建。用 `DELETE /tasks/{id}` 清理合同、决策、派生文件和检查点。运行中的任务若正持锁，会返回 409。

## 测试与数据边界

[风险分级独立评测](docs/risk-validation.html) 可离线查看两批合成合同的成绩、分歧原文、调用用量与验证范围。当前只以第二批 22 份报告独立成绩。批次间的样本和版本均有变化。

新任务的每条发现保留 `severity`（high / medium / low）和建议性质 `kind=negotiation`，另有 `risk_type`（legal 法律风险、commercial 商业风险、optimization 一般优化建议）。法律风险只提示具体法律适用疑问。引文核验和人工适用性确认仍须分别通过。高风险需要原文明示重大不利安排，中风险对应有限影响或条件不清，低风险为可选改进。规则和模型都可能漏判。可按 `related_clause_ids` 在同一任务的 clauses 里找出合并的重复条款或相关限制条款。旧任务快照可能没有新增字段，原决策和导出版本继续有效。

~~~powershell
.\start.ps1 -SetupOnly
uv pip install --python .venv/Scripts/python.exe -r backend/requirements-dev.txt
.\.venv\Scripts\python -m pytest backend/tests -q
.\.venv\Scripts\python backend/tools/verify_sources.py
~~~

测试用独立 PostgreSQL schema，供应商响应使用本地测试替身。最后一条命令访问公开官方页面核对本地引文。数据库迁移位于 backend/lexguard/migrations，服务启动自动运行。评测集与复测命令见 [评测说明](backend/eval/README.md)。[修复前留出结果](docs/holdout-before-fix.json) 和 [同集回归结果](docs/regression.json) 分开保存，样本标注待人工复核，不能代表生产准确率。

设计参考 Langchain_DG 的原文锚点和事务发布、intelligent-contract-review 的暂停恢复和评测、ContractAuditAgent 的规则筛选、lumos 的法源组织。在本项目独立实现。小型法源库按领域与适用条件选择参考条文，建议均为商业谈判文本。敏感字段、附件识别与编辑后语义检查依赖规则，仍可能遗漏。对外部署前需强化身份认证、密钥管理、脱敏复核、证书与数据备份清理，未经授权的真实合同不要送往模型。
## Flutter Android 客户端

客户端位于 [mobile](mobile)，支持 Android 系统文件选择器、任务状态、风险筛选、逐条复核和 DOCX 对照稿导出。主要按钮使用液态玻璃材质，首页可在双路模型审查和仅规则审查之间选择。构建与 USB 反向转发说明见 [mobile/README.md](mobile/README.md)。
