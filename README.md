# 契盾 LexGuard

本地开发原型，支持中国大陆软件开发合同乙方和住宅租赁合同承租人、出租人。可导入 DOCX 正文和基础表格，定位原文，按合同类型审查，逐项复核并导出 Word 对照稿、原生修订稿、风险报告和履约清单。先用合成数据走通流程。

## Web 合同审查

本地执行 `.\start.ps1` 后访问 [契盾 Web](https://127.0.0.1:8443/)。未配置 SMTP 时，在本机注册页使用 `name@example.test`，点击「获取验证码」即可自动填入调试码。请只用合成样本。网页登录凭据只保留在当前页面内存中，刷新后需重新登录。已保存的复核决定可从合同首页继续。

用 [示例合同](docs/samples/standard.docx) 选择「规则审查」，核对审查身份。点击左侧风险定位原文，在右侧核对依据后采纳、编辑或跳过。全部处理后，由所有者预览并确认，再导出 DOCX 修订对照稿。[缺附件样本](docs/samples/missing.docx) 可验证未决事项。

需要多人复核时，在「团队与邀请」创建团队并邀请成员加入。对方接受后，合同所有者可在合同协作页按同团队成员分配条款复核。复核人保存决定后，所有者完成全部决定即可确认和导出。

两份 Compose 配置均将仓库的 `frontend/` 只读挂载到 API 容器的 `/frontend`。部署时保留此目录。前端无构建步骤。

本地 Web 测试使用独立 PostgreSQL schema、回环 HTTPS 和 Edge。在开发环境安装 `backend/requirements-dev.txt` 后执行以下命令。

~~~powershell
.\start.ps1 -SetupOnly
uv pip install --python .venv\Scripts\python.exe playwright==1.62.0
.\.venv\Scripts\python.exe -m pytest -q backend/tests/test_api.py backend/tests/test_web_flow.py
node --test frontend/tests/*.test.mjs
~~~

可用[模拟住宅租赁合同](docs/samples/模拟住宅租赁合同.docx)选择“仅规则审查”和承租人视角。样本中两项风险分别为日违约金 1% 且无累计上限，以及提前退租支付一个月租金并损失押金。按样本计算，后一项合计可能为 6,400 元。履约日历可分别确认 12 期租金。交接完成后才起算的押金返还日期需要人工确认。

租赁审查覆盖租金、押金、违约责任、房屋交付与维修、入户隐私、租期与退租。日违约金 0.5% 是本地规则筛查阈值，不能据此判断条款违法或无效。仅有城市地址无法确认《住房租赁条例》第二条的适用范围。租赁押金依据不足、单方涨租缺少对应法源时保留为待核实。

## Windows 启动

在项目根目录用 PowerShell 运行。推荐 Python 3.12、uv 和 PostgreSQL 16。本机 PostgreSQL 工具目录为 `D:\Program Files\PostgreSQL\bin`，其他环境请调整 `backend/tools/bootstrap.py` 中的 PG 路径或选用 Compose。

~~~powershell
.\start.ps1
~~~

首次启动自动创建虚拟环境、独立数据库、开发证书和随机密钥。API 在 https://127.0.0.1:8443 启动，数据库仅监听 127.0.0.1 的 54379 端口。根地址打开网页，接口文档位于 `/docs`。服务在前台运行，另开终端运行演示。停止本地服务用 `.\stop.ps1`。

## Android 账号与团队

新版本直接进入邮箱登录页。首次使用可点“注册”，填写昵称、邮箱、6 位验证码和两次相同的密码。密码为 10 至 128 位。注册成功后自动进入工作台。可查看[账号设计稿](design/lexguard-account.html)、[Android 启动说明](mobile/README.md)和[正式部署方案](deploy/README.md)。

在合同详情的“版本”页导入新版本，任选同一合同的两个版本即可比较和导出 DOCX。比较读取已保存的审查报告，不会重新调用模型。“已消除”表示目标版未再检出，仍需核对原文。缺少报告时仅展示可用统计和条款差异。可打开[版本对比设计稿](design/lexguard-version-comparison.html)查看 Android 实测截图，并切换三个演示版本下载对应的 DOCX 样稿。

通过 `GET /tasks/{id}/versions` 获取版本号和版本 ID。向 `GET /tasks/{id}/versions/compare` 和 `POST /tasks/{id}/versions/compare/export` 传入相同的查询参数 `from_version` 与 `to_version`（不同的版本 UUID）。比较结果中 `counts` 统计正文增删改，`movement_counts` 单列移动与重新编号，`risk_comparison` 包含高、中、低风险统计和变化明细。其状态为 `complete`、`partial` 或 `unavailable`，分别表示比较完成、部分待核实或缺少可比较的报告。

Windows 本机启动脚本在没有配置邮件服务时默认启用模拟验证码。仅开发环境的回环请求可以用以 `.test` 结尾的虚构邮箱，例如 `name@example.test`。点击“获取验证码”后由调试版自动填入。验证码 10 分钟有效，60 秒内不能重发，同一验证码输错 5 次即失效。模拟邮箱无法验证真实身份，请只用于合成样本。在根目录 `.env` 中设置 `LEXGUARD_DEV_CODES=0` 可关闭模拟。

真实邮箱注册及重置密码需要配置 `LEXGUARD_SMTP_HOST`、`LEXGUARD_SMTP_PORT`（默认 465，隐式 TLS）、`LEXGUARD_SMTP_USER`、`LEXGUARD_SMTP_PASSWORD` 和 `LEXGUARD_SMTP_FROM`，重启服务后生效。本地 Compose 使用 SMTP，模拟回填仅用于 Windows 回环调试。

在“我的 → 我的团队与邀请”中创建团队或处理邀请。创建者按邮箱发送站内邀请，受邀者注册或登录后可在 7 天内接受或拒绝。合同所有者从具体合同的协作页按同团队成员的邮箱分配复核权限。移出团队后，如需撤销已授予的合同权限，还需从对应合同移除该成员。

工作台右上角的“我的待办”可直接打开待办合同或指派的条款。复核人可认领尚无决定且未指派的条款，保存正式复核决定后自动标为已处理。移除复核人或注销账号时，未完成的指派转回所有者。可打开[团队协作复核交互稿](design/lexguard-collaboration.html)切换角色体验流程。

个人合同无需协作复核。团队合同完成全部复核决定和条款指派后，由合同所有者确认并导出最终稿。版本差异对照稿仍可单独生成。

后端启动时自动执行后续数据库迁移。旧库中的审批对象由迁移 014 清理，原审批人角色转换为复核人，未完成指派转回所有者。已确认稿可继续导出。原有决定按合同版本保留，新版独立编号。

“保持登录”仅加密保存刷新凭据。访问凭据 15 分钟有效，刷新凭据每次轮换，原会话最久 30 天。退出登录仅撤销当前会话，改密、重置密码或注销账号会撤销所有会话。账号注销要求当前密码和手动输入“注销账号”。本人合同、文件、决定、履约事项和创建的团队会删除。保留匿名账号标识及他人合同中的协作记录，离线备份按管理员的保留期限单独处理。

## 合同管理与导出

查看 [Android 三屏设计图](design/lexguard-contract-exports.png) 或打开 [离线交互稿](design/lexguard-contract-exports.html)。后端启动时自动执行迁移 013。新导入合同的名称和来源文件名加密保存。没有原文件名的旧合同按类型和短编号显示，所有者可重命名。

用 Microsoft Word 打开[原生修订示例](docs/samples/原生修订示例.docx)，在“审阅”中选择接受或拒绝正文和表格的两处修改。样稿使用合成文本。

- 合同列表通过 `GET /contracts` 分页。用 `q` 搜索名称或原文件名，可组合类型、风险、负责人、状态、个人文件夹和收藏筛选。负责人包括所有者和仍需处理指派的复核人。工作台最近任务仍使用 `GET /tasks`。
- `PATCH /contracts/{task_id}` 重命名，`POST /contracts/batch` 支持一次处理 1 到 100 份合同，逐项返回结果。批量收藏、取消收藏、移动及移出文件夹只改变个人视图。删除文件夹保留合同。仅所有者可改名或删除合同，删除合同会清理关联数据。
- 合同详情的导出中心提供修订对照稿、Word 原生修订稿、独立风险报告、履约清单和版本差异对照稿。授权成员可用 `POST /tasks/{tid}/report/export` 下载 DOCX 风险报告。未确认的报告会标明待复核，团队标准仅向仍在团队中的成员展示。
- 原生修订限已确认合同的所有者。先调用 `POST /tasks/{tid}/tracked/preview`，核对原文、替换内容和待处理原因。再将同一版本、决策版本和 `preview_id` 提交给 `POST /tasks/{tid}/tracked/export`。导出的副本可在 Word 中接受或拒绝修订，源文件保持不变。未核验、定位不唯一、复杂结构或多条建议冲突时保留原文。已有修订记录的文档请先在 Word 中处理旧修订或使用对照稿。
- `POST /calendar/export` 支持 `docx` 和 `xlsx`。可指定单份合同与版本，或按日期、状态、是否包含无日期事项及历史版本筛选全日历。导出覆盖全部匹配页。Excel 将合同提供的文字按文本写入。导出文件可能包含个人信息，请保存在受控位置。

## 履约日历与知识库

查看 [Android 设计图](design/lexguard-calendar-knowledge.png) 或打开 [离线交互稿](design/lexguard-calendar-knowledge.html)。页面示例使用合成数据。后端启动时自动执行迁移 011 和 012，保留旧的日期确认记录。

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

### 已有调试数据

新账号默认拥有独立的合同空间。需要迁移历史数据时，管理员先核实旧标识与真实邮箱归属，在注册前从 `backend` 目录运行以下命令。替换两个示例参数，不能绑定 `.test` 邮箱。

~~~powershell
..\.venv\Scripts\python.exe -m tools.bind_legacy --owner "旧用户名" --email "owner@example.org"
~~~

随后用户用该邮箱完成验证码注册，沿用原合同归属标识，旧令牌随即失效。昵称相同不会自动取得历史合同。已注册邮箱不能再次预绑定。生产环境禁用静态调试令牌。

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
| LEXGUARD_TOKENS | 仅开发兼容和旧演示使用。逗号分隔的 用户名:令牌，令牌至少 32 个 ASCII 字符。生产环境忽略此项 |
| LEXGUARD_BASE_URL | 兼容 Chat Completions 的服务根路径，按供应商填写是否包含 /v1。代码追加 /chat/completions |
| LEXGUARD_MODEL | 供应商支持的模型 ID，模型需支持 JSON 对象输出 |
| LEXGUARD_API_KEY | 供应商密钥，留空时演示只需规则模式 |
| LEXGUARD_TIMEOUT | 每次模型请求的网络超时秒数，默认 30 |
| LEXGUARD_RETENTION_DAYS | 任务保留天数，默认 30 |

`GET /health` 的 model_configured 仅说明三个模型字段都已填写。未配置模型时默认 rules，填写模型名后默认 dual。显式指定模型模式遇到失败会报告异常并保留待核实项。仅在确认服务商、数据处理范围和费用后使用外部模型。full 为一次性全文脱敏基线，最多 24000 字符，仅建议用于合成评测。single 使用单路分窗，dual 按合同类型并行分析两组问题。软件合同分为验收与回款、责任与知识产权，住宅租赁分为租金押金与违约、房屋隐私与租期。两个模式均结合规则和本地法源核验。

## 移动端接口顺序

导入时先通过 `POST /contracts/detect?mode=rules` 上传 multipart 字段 file，单文件上限 20 MB。此步只解析并推荐类型，不创建任务。选用 dual 时，若本地判断不明确，可从预设词表中选取命中的关键词请求模型辅助。unknown 需手动选定已支持的类型。unsupported 暂停导入，劳动、买卖、借款、服务、保密、合伙、装修等合同暂未开放专项审查。

1. 确认类型和身份后，再用相同文件创建任务。租房用 `POST /tasks?mode=rules&contract_type=lease&perspective=tenant`，房东将 tenant 换为 landlord。软件用 `contract_type=software&perspective=developer`。旧客户端省略两参数时仅自动接受识别明确的软件合同。旧任务仍保留原流程，已按软件合同处理过的租房文件需重新导入。新版本沿用任务的类型和身份。保存任务 ID 与合同 version。断线后先请求 `GET /tasks/{id}` 或 `GET /tasks`，事件流 `GET /tasks/{id}/events` 仅传阶段。
2. 等待 review，检查 warnings、missing_attachments、metrics.errors 以及每项的 verified 和 issues。verified 表示程序核对通过，法律适用性单独确认。模型或法源出错时，在首次人工决策前可向 /retry 提交 version 和 decision_version。失败分支重跑，成功结果保留。
3. 向 `PUT /tasks/{id}/decisions/{finding_id}` 提交 version、最新 decision_version、action 和 applicability_confirmed。action 取 accept、edit 或 skip，edit 另传 text。使用返回的 decision_version 处理下一项。出现 409 时重新查询，避免覆盖其他人的决策。
4. 用 `GET /tasks/todos?offset=0` 获取个人待办，每次最多 40 条。用 `GET /tasks/{id}/collaboration` 查看本人角色、指派和能否确认。指派或重办后读取返回的最新 decision_version。
5. 全部决定和指派完成后向任务子路由 `/confirm` POST `version` 和 `decision_version`。状态 confirmed 后冻结决策。核对返回的 `revision_count`、`unresolved_count`、`unresolved_items` 和 `export_notice`。未决事项保留原文并列入汇总表，用户仍可确认导出。
6. 向 `POST /tasks/{id}/export` 提交确认响应中的 `task_id`、`contract_version`、`version`、`decision_version` 以及客户端生成的 `idempotency_key`（建议 UUID）。重试请沿用原键，合同或决策版本变化后换新键。缺字段返回 422，版本冲突返回 409，须重新读取合同。映射丢失时通过 `/restore` 从受控原件重建。用 `DELETE /tasks/{id}` 清理合同、决策、派生文件和检查点。

## 测试与数据边界

[软件合同风险分级独立评测](docs/risk-validation.html) 可离线查看两批合成合同的成绩、分歧原文、调用用量与验证范围。[住宅租赁评测与复现方法](backend/eval/README.md) 单独统计承租人视角的高风险结果。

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
