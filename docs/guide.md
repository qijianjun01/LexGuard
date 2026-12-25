# 契盾 LexGuard 开发与配置指南

[返回项目首页](../README.md) · [评测方法](../backend/eval/README.md) · [生产部署](../deploy/README.md)

服务使用 Python 3.12、FastAPI、LangGraph 和 PostgreSQL 16。以下命令默认在仓库根目录的 PowerShell 中运行。本地开发请使用合成合同。

## 启动服务

### Docker Compose

安装 Python 3.12（带 `py` 启动器）或 uv，启动 Docker Desktop。首次执行会创建 `.env` 和 `.local` 开发证书，随后启动 API 和独立的 PostgreSQL 容器。

```powershell
.\start.ps1 -Compose
docker compose ps
```

默认地址为 `https://127.0.0.1:8443`。端口被占用时，先设置 `$env:LEXGUARD_PORT = "8444"`，再执行启动命令。`docker compose down` 停止服务并保留数据库卷。本地 Compose 注册需配置 SMTP。

### Windows 本机 PostgreSQL

在项目根目录用 PowerShell 运行。推荐 Python 3.12、uv 和 PostgreSQL 16。启动脚本预设的 PostgreSQL 工具目录为 `D:\Program Files\PostgreSQL\bin`，其他环境请调整 [bootstrap.py](../backend/tools/bootstrap.py) 中的 PG 路径或选用 Compose。

~~~powershell
.\start.ps1
~~~

首次启动自动创建虚拟环境、独立数据库、开发证书和随机密钥。API 在 `https://127.0.0.1:8443` 启动，数据库仅监听 127.0.0.1 的 54379 端口。根地址打开网页，接口文档位于 `/docs`。服务在前台运行，另开终端运行演示。停止本地服务用 `.\stop.ps1`。

两种启动方式使用不同的数据库。首次访问本机服务时，浏览器可能提示自签名证书不受信任。先核对地址和证书。脚本通过 `.local/cert.pem` 验证本机 HTTPS。

两份 Compose 配置均将仓库的 `frontend/` 只读挂载到 API 容器的 `/frontend`。部署时保留此目录。前端无构建步骤。

### 用合成样本验证

服务启动后，另开一个 PowerShell 窗口运行[演示脚本](../backend/tools/demo.py)。该脚本使用规则模式，不调用外部模型。若只安装了 Compose 环境，先用 `uv pip install --python .venv/Scripts/python.exe -r backend/requirements.txt` 在本机安装依赖。

```powershell
.\.venv\Scripts\python.exe backend/tools/demo.py --output .local/demo
```

脚本用 `.env` 中的第一个开发令牌创建两份临时任务，模拟决定、重复确认和导出，随后删除任务。指定 `--port 8444` 可测试另一实例。输出保存在 `.local/demo`，省略 `--output` 时会写入仓库的 `docs/samples`。

可对照[标准合同](samples/standard.docx)、[缺附件合同](samples/missing.docx)和[模拟住宅租赁合同](samples/模拟住宅租赁合同.docx)。租赁样本中的日违约金为 1% 且未设上限，提前退租还可能同时损失押金并支付一个月租金。

租赁审查覆盖租金、押金、违约责任、房屋交付与维修、入户隐私、租期与退租。日违约金 0.5% 是本地规则筛查阈值，不能据此判断条款违法或无效。仅有城市地址无法确认《住房租赁条例》第二条的适用范围。租赁押金依据不足、单方涨租缺少对应法源时保留为待核实。

## 接入模型

服务默认读取根目录 `.env`，修改后重启。不要提交或分享该文件及 `.local`。保持数据库密码和 LEXGUARD_KEY 稳定，丢失密钥将无法解密存量记录。

| 配置项 | 用途 |
| --- | --- |
| LEXGUARD_TOKENS | 仅开发兼容和旧演示使用。逗号分隔的 用户名:令牌，令牌至少 32 个 ASCII 字符。生产环境忽略此项 |
| LEXGUARD_BASE_URL | 兼容 Chat Completions 的服务根路径，按供应商填写是否包含 /v1。代码追加 /chat/completions |
| LEXGUARD_MODEL | 供应商支持的模型 ID，模型需支持 JSON 对象输出 |
| LEXGUARD_API_KEY | 供应商密钥，留空时演示只需规则模式 |
| LEXGUARD_TIMEOUT | 每次模型请求的网络超时秒数，默认 30 |
| LEXGUARD_RETENTION_DAYS | 任务保留天数，默认 30 |

`GET /health` 的 model_configured 仅说明三个模型字段都已填写。未配置模型时默认 rules，填写模型名后默认 dual。显式指定模型模式遇到失败会报告异常并保留待核实项。仅在确认服务商、数据处理范围和费用后使用外部模型。full 为一次性全文脱敏基线，最多 24000 字符，仅建议用于合成评测。single 使用单路分窗，dual 按合同类型并行分析两组问题。软件合同分为验收与回款、责任与知识产权，住宅租赁分为租金押金与违约、房屋隐私与租期。两个模式均结合规则和本地法源核验。

## 审查接口

启动服务后查看 [FastAPI 接口文档](https://127.0.0.1:8443/docs)。以下示例使用默认端口。

导入时先通过 `POST /contracts/detect?mode=rules` 上传 multipart 字段 file，单文件上限 20 MB。此步只解析并推荐类型，不创建任务。选用 dual 时，若本地判断不明确，可从预设词表中选取命中的关键词请求模型辅助。unknown 需手动选定已支持的类型。unsupported 暂停导入，劳动、买卖、借款、服务、保密、合伙、装修等合同暂未开放专项审查。

写入决定、重试、确认和导出时，建议统一提交 `task_id`、`contract_version`、`version`、`decision_version` 和 `idempotency_key`。导出必须包含这五个字段。同一操作重试沿用原键，新操作使用新键。遇到 `409` 先重新读取完整快照并核对原因。

1. 确认类型和身份后，再用相同文件创建任务。租房用 `POST /tasks?mode=rules&contract_type=lease&perspective=tenant`，房东将 tenant 换为 landlord。软件用 `contract_type=software&perspective=developer`。旧任务仍保留原流程，已按软件合同处理过的租房文件需重新导入。新版本沿用任务的类型和身份。保存任务 ID 与合同 version。断线后先请求 `GET /tasks/{id}` 或 `GET /tasks`，事件流 `GET /tasks/{id}/events` 只传进度和版本元数据。
2. 收到 SSE 终态后重新查询任务详情。`failed` 时查看 `failure_reason`，可重试或重新导入。`review` 时核对 `warnings`、`missing_attachments`、`metrics.errors` 和各项依据。`verified` 表示程序已核验，法律适用性须另行确认。部分审查失败可在首次人工决定之前调用 `POST /tasks/{id}/retry`。
3. 向 `PUT /tasks/{id}/decisions/{finding_id}` 提交 `action`。可选 `accept`、`edit`、`skip` 或 `issue`。编辑时另传 `text`，经人工确认适用性后设置 `applicability_confirmed`。下一次操作使用响应中的最新 `decision_version`。
4. 用 `GET /tasks/todos?offset=0` 获取个人待办，每次最多 40 条。用 `GET /tasks/{id}/collaboration` 查看本人角色、指派和能否确认。指派或重办后读取返回的最新 decision_version。
5. 全部决定和指派完成后，调用 `POST /tasks/{id}/confirm`。确认后冻结决定。核对 `revision_count`、`unresolved_count`、`unresolved_items` 和 `export_notice`。未决事项保留原文并列入汇总表，仍可导出。
6. 用确认响应中的版本和新的幂等键调用 `POST /tasks/{id}/export` 下载 DOCX。脱敏映射缺失会阻止导出，可通过 `/restore` 从受控原件重建。`DELETE /tasks/{id}` 会清理合同、决定、派生文件和检查点。

## 账号与协作

Windows 本机启动脚本在没有配置邮件服务时默认启用模拟验证码。仅开发环境的回环请求可以用以 `.test` 结尾的虚构邮箱，例如 `name@example.test`。点击“获取验证码”后由调试版自动填入。验证码 10 分钟有效，60 秒内不能重发，同一验证码输错 5 次即失效。模拟邮箱无法验证真实身份，请只用于合成样本。在根目录 `.env` 中设置 `LEXGUARD_DEV_CODES=0` 可关闭模拟。

真实邮箱注册及重置密码需要配置 `LEXGUARD_SMTP_HOST`、`LEXGUARD_SMTP_PORT`（默认 465，隐式 TLS）、`LEXGUARD_SMTP_USER`、`LEXGUARD_SMTP_PASSWORD` 和 `LEXGUARD_SMTP_FROM`，重启服务后生效。本地 Compose 使用 SMTP，模拟回填仅用于 Windows 回环调试。

浏览器通过 HttpOnly Cookie 轮换刷新凭据，会话有效时刷新页面可自动续期。访问凭据有效期为 15 分钟，会话最长 30 天。退出登录只撤销当前会话。修改或重置密码、注销账号会撤销所有会话。

账号注销要求输入当前密码和“注销账号”。本人合同、文件、决定、履约事项及创建的团队会删除。系统保留匿名账号标识及他人合同中的协作记录，离线备份按管理员设置单独处理。

团队创建者按邮箱发送站内邀请，受邀者注册或登录后可在 7 天内接受或拒绝。合同所有者可以指派同团队成员复核条款。移出团队后，如需撤销合同权限，还要从对应合同移除该成员。移除复核人或注销账号时，未完成的指派转回所有者。

个人合同无需协作复核。团队合同完成全部复核决定和条款指派后，由合同所有者确认并导出最终稿。版本差异对照稿仍可单独生成。

后端启动时自动执行后续数据库迁移。旧库中的审批对象由迁移 014 清理，原审批人角色转换为复核人，未完成指派转回所有者。已确认稿可继续导出。原有决定按合同版本保留，新版独立编号。

### 已有调试数据

新账号默认拥有独立的合同空间。需要迁移历史数据时，管理员先核实旧标识与真实邮箱归属，在注册前从 `backend` 目录运行以下命令。替换两个示例参数，不能绑定 `.test` 邮箱。

~~~powershell
..\.venv\Scripts\python.exe -m tools.bind_legacy --owner "旧用户名" --email "owner@example.org"
~~~

随后用户用该邮箱完成验证码注册，沿用原合同归属标识，旧令牌随即失效。昵称相同不会自动取得历史合同。已注册邮箱不能再次预绑定。生产环境禁用静态调试令牌。

## 版本比较与导出

可以比较同一合同的任意两个版本。比较读取已保存的审查报告，不会重新调用模型。“已消除”表示目标版本未再检出，仍需核对原文。缺少报告时仅展示可用统计和条款差异。

通过 `GET /tasks/{id}/versions` 获取版本号和版本 ID。向 `GET /tasks/{id}/versions/compare` 和 `POST /tasks/{id}/versions/compare/export` 传入相同的查询参数 `from_version` 与 `to_version`（不同的版本 UUID）。比较结果中 `counts` 统计正文增删改，`movement_counts` 单列移动与重新编号，`risk_comparison` 包含高、中、低风险统计和变化明细。其状态为 `complete`、`partial` 或 `unavailable`，分别表示比较完成、部分待核实或缺少可比较的报告。

用 Microsoft Word 打开[原生修订示例](samples/原生修订示例.docx)，在“审阅”中选择接受或拒绝正文和表格的两处修改。样稿使用合成文本。

- 合同列表通过 `GET /contracts` 分页。用 `q` 搜索名称或原文件名，可组合类型、风险、负责人、状态、个人文件夹和收藏筛选。负责人包括所有者和仍需处理指派的复核人。工作台最近任务仍使用 `GET /tasks`。
- `PATCH /contracts/{task_id}` 重命名，`POST /contracts/batch` 支持一次处理 1 到 100 份合同，逐项返回结果。批量收藏、取消收藏、移动及移出文件夹只改变个人视图。删除文件夹保留合同。仅所有者可改名或删除合同，删除合同会清理关联数据。
- 合同详情的导出中心提供修订对照稿、Word 原生修订稿、独立风险报告、履约清单和版本差异对照稿。授权成员可用 `POST /tasks/{tid}/report/export` 下载 DOCX 风险报告。未确认的报告会标明待复核，团队标准仅向仍在团队中的成员展示。
- 原生修订限已确认合同的所有者。先调用 `POST /tasks/{tid}/tracked/preview`，核对原文、替换内容和待处理原因。再将同一版本、决策版本和 `preview_id` 提交给 `POST /tasks/{tid}/tracked/export`。导出的副本可在 Word 中接受或拒绝修订，源文件保持不变。未核验、定位不唯一、复杂结构或多条建议冲突时保留原文。已有修订记录的文档请先在 Word 中处理旧修订或使用对照稿。
- `POST /calendar/export` 支持 `docx` 和 `xlsx`。可指定单份合同与版本，或按日期、状态、是否包含无日期事项及历史版本筛选全日历。导出覆盖全部匹配页。Excel 将合同提供的文字按文本写入。导出文件可能包含个人信息，请保存在受控位置。

## 履约日历与知识库

- 工作台「履约」按月查询所有有权访问的在审或已确认合同，包含个人独立事项。用 `GET /calendar/obligations` 的 `start`、`end` 和 `offset` 翻页，默认包含没有确定日期的事项。合同所有者可编辑，其他合同成员可查看。新增时可传 `Idempotency-Key`，24 小时内重试应使用同一标识及相同内容。修改需提交 `revision`。
- 日历从正文提取常见付款、验收、分期及周期约定，保留租约日程。一个合同版本内只有一项验收且付款规则明确时可自动关联，也可手动指定前置事项。按实际完成日期推算自然日和月份，月底按目标月最后一天截断。工作日涉及节假日和调休，需人工核实并填写日期。换版后旧事项可查，复制到新版后要重新确认。
- `/knowledge` 支持个人和团队的条款、纯文本合同模板、团队标准、收藏和版本记录。团队所有者维护条目，成员可检索、收藏和下载模板 DOCX。按 `contract_type`、`kind` 和 `q` 筛选。复核建议需先确认合同，再预览脱敏结果并人工核对。删除或到期清理原合同会一并清理由该合同保存的条目及其历史。
- 导入时可通过 `POST /tasks?team_id=…` 选择所属团队。服务端保存当次启用的同类型标准，按领域匹配原文和风险，对明确且单位相同的验收期限给出超限提示。团队标准仅用作商业参考，不会发送给模型或授予团队合同访问权。新版本按届时的权限和标准重新匹配。

### 法源检索和更新

`GET /laws` 支持关键词、领域、合同类型及 `history=true` 查询。管理员可在 `backend` 目录用下列命令校验已人工复核的修订。修订文件为 JSON 数组，每项沿用 `lexguard/law_data.json` 的完整字段和已有法条 ID，填写新版本及更晚的生效日期。

~~~powershell
..\.venv\Scripts\python.exe -m tools.publish_laws revisions.json --reviewed-by "复核人姓名"
~~~

默认仅访问预设官方来源并核对条号、引文和元数据。人工确认适用范围后，在同一命令末尾加 `--publish`，写入 `lexguard/law_updates.json`。重启后端或重新构建容器加载更新。到达生效日期后使用新版本，旧引文仍可查阅。若官方地址、法条编号或适用领域变化，需单独审核来源及规则。

## 测试与数据边界

[软件合同风险分级独立评测](risk-validation.html) 可离线查看两批合成合同的成绩、分歧原文、调用用量与验证范围。[住宅租赁评测与复现方法](../backend/eval/README.md) 单独统计承租人视角的高风险结果。

新任务的每条发现保留 `severity`（high / medium / low）和建议性质 `kind=negotiation`，另有 `risk_type`（legal 法律风险、commercial 商业风险、optimization 一般优化建议）。法律风险只提示具体法律适用疑问。引文核验和人工适用性确认仍须分别通过。高风险需要原文明示重大不利安排，中风险对应有限影响或条件不清，低风险为可选改进。规则和模型都可能漏判。可按 `related_clause_ids` 在同一任务的 clauses 里找出合并的重复条款或相关限制条款。旧任务快照可能没有新增字段，原决策和导出版本继续有效。

~~~powershell
.\start.ps1 -SetupOnly
uv pip install --python .venv/Scripts/python.exe -r backend/requirements-dev.txt
uv pip install --python .venv/Scripts/python.exe playwright==1.62.0
.\.venv\Scripts\python -m pytest backend/tests -q -rs
.\.venv\Scripts\python backend/tools/verify_sources.py
~~~

上述安装命令使用 uv。运行浏览器测试还需安装 Microsoft Edge 和 Playwright 1.62.0，并准备好 `.local` 中的本地开发证书。缺少依赖时请检查 pytest 的跳过记录。

测试用独立 PostgreSQL schema，供应商响应使用本地测试替身。最后一条命令访问公开官方页面核对本地引文。数据库迁移位于 backend/lexguard/migrations，服务启动自动运行。评测集与复测命令见 [评测说明](../backend/eval/README.md)。[修复前留出结果](holdout-before-fix.json) 和 [同集回归结果](regression.json) 分开保存，样本标注待人工复核，不能代表生产准确率。

设计参考 Langchain_DG 的原文锚点和事务发布、intelligent-contract-review 的暂停恢复和评测、ContractAuditAgent 的规则筛选、lumos 的法源组织。在本项目独立实现。小型法源库按领域与适用条件选择参考条文，建议均为商业谈判文本。敏感字段、附件识别与编辑后语义检查依赖规则，仍可能遗漏。对外部署前需强化身份认证、密钥管理、脱敏复核、证书与数据备份清理，未经授权的真实合同不要送往模型。
