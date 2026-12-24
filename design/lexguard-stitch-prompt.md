# LexGuard Android Stitch 原型 Prompt

## 功能组一

Create a polished Chinese Android contract-review app prototype for LexGuard, a mobile workspace for small software outsourcing teams reviewing Chinese DOCX contracts from the vendor perspective. The product tone is trustworthy, calm, precise, and operational. These screens are arranged horizontally in one Mobile Stitch project and form the main journey from contract import to item-by-item review.

**PLATFORM:** Mobile / Android-first, portrait screens, Material 3 interaction patterns

**DESIGN SYSTEM (REQUIRED):**
- Platform: Mobile, Android portrait
- Theme: Light, calm legal-workspace interface with generous whitespace
- Background: Pale Mint (#EFF6F3) for page surfaces
- Primary Accent: Deep Teal (#006A60) for primary actions, selected tabs, and verified states
- Text Primary: Deep Contract Ink (#102F32)
- Text Secondary: Muted Teal Gray (#536D69)
- High Risk: Coral Red (#B5483C)
- Medium Risk and pending states: Warm Gold (#906300)
- Lines and soft surfaces: Mint Line (#C9DFD8) and Mint Wash (#E7F5F0)
- Buttons: liquid-glass material with translucent gradients, soft blur, white highlight edge, 19dp radius, subtle press scale feedback
- Cards: white surfaces, 16–20dp radius, thin mint border, low elevation, clear vertical spacing
- Typography: Chinese system sans-serif, strong hierarchy, high legibility for long contract excerpts

**SCREEN 1 — 工作台首页:**
- App bar with the shield mark “契”, title “契盾 LexGuard”, and a small connected status indicator “已连接”.
- Hero copy “合同审查工作台” with supporting text “从原文定位风险，保留每个决定”.
- One prominent full-width liquid-glass primary button labeled “导入 DOCX 合同”.
- Supporting permission text “文件通过受控服务解析，最大 20 MB”.
- Section “最近审查” with a refresh icon and two realistic contract cards using the titles “软件开发外包合同” and “项目技术服务合同”, each showing a status chip such as “待复核” or “已确认”.
- Bottom navigation with “工作台”, “合同”, and “我的”, with 工作台 selected.
- Include an empty-state variant with the message “导入第一份合同，开始定位风险和证据”.

**SCREEN 2 — 导入合同:**
- App bar with back arrow and title “导入合同”.
- File card showing “软件开发外包合同.docx” and “1.8 MB”.
- Permission section titled “文件处理权限” with the sentence “这份合同会上传到当前审查服务。请确认你有权处理合同内容。”
- Review mode selector with “双路模型审查” selected and supporting text “脱敏条款片段可能发送给模型”, plus a second option “仅规则审查” with “只使用服务端规则和法源核验”.
- Bottom actions “取消” and a full-width liquid-glass button “上传并审查”.

**SCREEN 3 — 解析状态:**
- App bar title “正在解析合同”.
- Same file identity card for “软件开发外包合同.docx”.
- Vertical progress timeline with completed “文件已接收”, active “正在解析正文和基础表格”, pending “规则扫描”, and pending “待复核”.
- A subtle information card “系统会保留原文定位、脱敏映射和审查状态”.
- A connection error variant with the message “连接中断，请恢复连接后查询任务” and a secondary liquid-glass button “重新查询”.

**SCREEN 4 — 合同风险工作区:**
- App bar with back arrow, title “合同 TASK-1”, overflow icon, and status row “待复核 · 当前版本”.
- Horizontal workspace tabs “风险”, “条款”, “版本”, “协作”, “履约”, “记录”, with 风险 selected.
- Header “风险列表” with filter chips “全部”, “高风险”, “待核实”.
- Risk cards with a colored severity bar, domain chip, risk-type chip, title, location anchor, and decision state. Use these exact examples
  - “高风险 · 回款 · 商业风险” and “付款条件完全取决于甲方验收”, location “正文第 2 段”, state “待复核”.
  - “中风险 · 验收 · 法律风险” and “验收期限和逾期视为通过未明确”, location “正文第 1 段”, state “已采纳”.
  - “低风险 · 知识产权 · 一般优化建议” and “建议明确既有工具的使用范围”, location “正文第 4 段”, state “待核实”.
- Bottom action button “逐条复核” using the liquid-glass treatment.

**SCREEN 5 — 逐条复核:**
- App bar with back arrow, “第 2 条” and “返回风险列表”.
- Header chips “高风险”, “回款”, “商业风险”, followed by the title “付款条件完全取决于甲方验收”.
- Section “关联原文 · 正文第 2 段” with a highlighted quote “付款期限由甲方决定。”
- Section “法源依据” with the visible state “尚无可核验引文，请标记为待核实。”
- Segmented tabs “原文与依据”, “修订建议”, “沟通话术”.
- Suggestion card with the exact text “付款节点应与可核验的验收标准关联，并约定明确的支付期限。” and a button “编辑建议”.
- A checkbox row “我已核对引文、版本及法律适用性”.
- Two actions “跳过此条” and primary liquid-glass “采纳建议”.
- Include an edited state with a multiline text field, “保存编辑”, and a notice that edited text will be rechecked.

## 功能组二

Continue the same LexGuard Chinese Android visual language. These screens are arranged horizontally in the same Mobile Stitch project and stay inside the selected contract context.

**SCREEN 6 — 版本差异:**
- App bar title “合同 TASK-1” with the “版本” workspace tab selected.
- Above “当前版本” and “版本历史”, place the “版本对比” card with two dropdowns “原版本” and “目标版本”. Show 版本 1 → 版本 3 for the sample. Stack the controls on narrow screens. Choosing the same version as the other control swaps the pair. Clear the previous result after a selection change.
- Use liquid-glass buttons “比较所选版本” and “导出版本修订稿”. Both use the same pair and direction.
- In “版本差异” show the sample “修改 0 · 新增 2 · 删除 1 · 未变 5” and a separate line “移动 1 · 重新编号 4”.
- In “风险变化” use two rows with columns “高 / 中 / 低 / 合计”. Sample 原版本 2 / 0 / 0 / 2, 目标版本 1 / 1 / 0 / 2. Show “新增 1 · 已消除 1 · 升高 0 · 降低 1 · 未变 0 · 待核实 0”.
- Stack three changes with titles, levels and locations. “等级降低” for 乙方赔偿责任范围过宽, “已消除（新版未检出）” for 甲方可单方解除合同, and “新增” for 付款时间由甲方决定. State that the user should verify the original clauses.
- For unavailable reports, show “暂无统计” on the missing side and keep the clause comparison available. Label ambiguous findings “待核实”.
- Under “条款变化” show “移动 · 重新编号” and stacked quotes “原版本 · 正文第4段 第三条 乙方承担无限责任。” and “目标版本 · 正文第2段 第一条 乙方承担无限责任。” Continue with added, changed or deleted clauses as applicable.

**SCREEN 7 — 团队协作复核:**
- App bar title “合同 TASK-1” with the “协作” workspace tab selected.
- Section “团队协作复核” with a status row “复核中 · 合同 3 / 决定 8”. For an owner, show “确认全部决定” when all decisions and assignments are complete. For a reviewer, show assigned clauses and “保存复核决定”. The owner can use “要求重办” when a clause needs another pass.
- Section “合同成员” with member rows “one · owner” and “two · reviewer”. Show a restrained “添加成员” action and a person-remove icon only on the non-owner member row.
- Section “条款指派” with a finding row “付款条件完全取决于甲方验收”, assignee “two”, and status “待处理”. Show “开始处理” and “打开复核” for its assignee, and reassignment and “要求重办” for the owner. Saving a decision marks the assignment “已处理”.
- Section “团队备注” with a parent comment “请确认付款日是否和验收挂钩。” and an indented child marked “线程回复” containing “已补充付款节点说明。” Include a “回复” action.
- Section “协作审计” with readable rows “添加成员”, “更新条款指派”, “新增团队备注”, and timestamps.
- Use the liquid-glass treatment only for primary actions. Keep destructive member removal visually restrained.
- Show “需重办” after the owner requests another pass. A team contract can be confirmed after all decisions and assignments are complete. Personal contracts can be confirmed directly by the owner.

**SCREEN 20 — 我的待办:**
- Open from the workbench. Show filters “全部”, “待我处理”, “需重办”.
- Each card shows contract name or short ID, version, item title and status. Tapping opens the relevant review item or collaboration page.
- Show “暂无待办” when empty. Refresh after a decision, reassignment, or rework request. Use in-app tasks only.

**SCREEN 8 — 履约日历:**
- Open from the workbench as “履约事项”. Include 新增 and refresh actions.
- Monthly calendar with previous and next month, 本月, weekday row, date selection and 显示整月.
- Status filters 全部, 待确认, 日期已确认, 已完成, 已逾期, 已忽略. Cards show contract, domain, planned date, status and historical version marker.
- Open a detail dialog showing planned and actual dates and amounts, source, change history and 查看合同. Show edit and completion actions according to permissions and version state.
- The contract 履约 tab shows its own obligations and can add an item. Include ordinary payment and acceptance clauses even without a risk finding. Link a payment deadline to an unambiguous acceptance milestone, calculate from actual completion, and flag working days for manual verification.

**SCREEN 21 — 事项编辑:**
- Show title, type, planned amount and date, or a date rule based on a preceding obligation. Working day rules require verification.
- On creation allow recurrence in days, months or years, with interval and count from 1 to 120. Completing an item requires an actual date and optionally an actual amount.

**SCREEN 22 — 知识库:**
- Open from the workbench. Switch between 条款与模板 and 法律法规.
- Show personal and team scope, kind filters, contract type, favorites and search. Expand a card to read text and view versions. Show DOCX download for templates and permission-based edit and delete actions.

- At import, select a team or 不引用团队标准. In review, show the matched standard version, source anchors and any acceptance deadline notice under 商业参考. Keep legal citations separate.
- Only owners can edit team standards. Scope the available review domains to the chosen contract type.

**SCREEN 23 — 法律法规:**
- Filter by legal domain and include historical versions on request. Expand a result to show quote, version, effective and expiry dates and source link. Include 复制来源链接.

**SCREEN 24 — 保存到知识库:**
- From an eligible confirmed review decision, show a preview with scope, title and redacted text. Ask the user to check customer names and amounts. Confirm saving explicitly. Title limit 160 characters, body limit 12000.

**SCREEN 25 — 合同管理:**
- Open from the workbench. Show a searchable contract library with a server-backed result count and paged contract cards.
- Search by contract display name. Filter by type, review status, risk level, responsible owner/reviewer, personal folder and favorites.
- Each card shows the editable display name, contract type, version, owner, review status and high/medium/low risk counts.
- Allow owners to rename. Allow users to create, rename and remove personal folders. Removing a folder returns its contracts to 全部合同.
- Add a multi-select mode. Show 移入文件夹, 收藏, and 删除 actions. Verify permissions per contract. Confirm delete before sending it. Display per-item successes or failures.
- Keep actions clear on narrow phones. Show loading, empty result and retry states. Do not imply that team membership grants contract management permission.

**SCREEN 26 — 导出中心:**
- Show the current contract name, current version, review state and five export options: DOCX 修订对照稿, 独立风险审查报告, 履约待办清单 (DOCX/XLSX), 版本差异对照稿, and Word 原生修订稿.
- Each export card runs independently and opens the Android system save picker for that file. Do not add multi-select export or a shared export button. The履约待办清单 card asks the user to choose DOCX or XLSX. Show version and permission checks before file generation. Explain that unresolved decisions and unsafe locations are included as pending review records.

**SCREEN 27 — Word 原生修订预览:**
- Show a Word page with visible paragraph title and anchor. Render original deletions as red strikethrough and inserted proposal text as green underline. Use a Song font for contract text and Microsoft YaHei for app controls.
- Show counts whose total balances across writable, pending and skipped items. For every item show its review title, complete original text, complete suggested replacement and whether it will be written. Show the unwritten reason only on pending item cards. Clearly state the reason when a suggestion remains unwritten, such as ambiguous location, existing review marks, skipped decision or unverified source.
- Write only manually confirmed, verified suggestions that have a unique safe location. Keep the source DOCX unchanged. Generate a copy with Word accept/reject changes and an attached pending-item note.
- Include 返回复核 and 生成修订副本 actions, a progress state, and a success state with the Android system save picker.

Use the standalone offline storyboard in [lexguard-contract-exports.html](lexguard-contract-exports.html) and [lexguard-contract-exports.png](lexguard-contract-exports.png) as the visual reference.

## 功能组三

These screens are arranged horizontally in the same Mobile Stitch project and show the final decision and export states.

**SCREEN 9 — 操作记录:**
- App bar title “合同 TASK-1” with the “记录” workspace tab selected.
- Timeline rows “合同导入”, “审查运行”, “人工决定”, “当前状态”, and “DOCX 导出”.
- Each row has a small teal icon, a concise Chinese detail line, and a timestamp. Use “原文已完成受控解析” and “已保存人工决定” as detail copy.
- A lower card titled “团队备注” with the latest parent comment and thread reply.
- A lower card titled “协作审计” with the latest audit events.

**SCREEN 10 — 确认和导出:**
- App bar title “确认复核结果”.
- Summary card “所有审查项已处理” with supporting copy “确认后将锁定人工决定，未核实项目会列入未决事项。”
- Checklist rows for “验收”, “回款”, “违约责任”, and “知识产权”, each showing a completed or pending state without invented totals.
- Primary liquid-glass button “确认全部决定”.
- After confirmation, replace the primary action with “导出 DOCX 对照稿” and show the status “合同已确认，当前页面只读”.
- Export success state with the message “对照稿已生成，请选择保存位置” and a system-save affordance.
- Mapping-recovery error state with “脱敏映射缺失，请先恢复后再导出” and a secondary action “恢复原文映射”.

**INTERACTION NOTES:**
- Tapping “导入 DOCX 合同” opens the import screen, then the parsing state, then the contract risk workspace.
- Tapping a risk card opens the item-by-item review screen.
- The contract workspace tabs switch among 风险, 条款, 版本, 协作, 履约, and 记录 while preserving the selected contract.
- Tapping “采纳建议”, “保存编辑”, or “跳过此条” returns to the risk list and updates the decision state.
- Tapping “导出版本修订稿” or “导出 DOCX 对照稿” leads to a save-document state.
- Keep all buttons and statuses grounded in the visible UI states. Do not add notification permissions, push-notification screens, or invented dashboards.


## 账号优先级与 Android 参考稿

[查看 Android 账号与团队的 16 个页面状态](lexguard-account.html)

**P0** 邮箱注册、邮箱和密码登录、邮箱验证码、邮箱验证码找回密码、安全保持登录、验证身份后修改密码、注销当前设备会话。

**P1** 昵称/头像/邮箱等个人资料、设备查看及远程退出、身份确认及关联数据说明的账号注销。

## 功能组四：账号、登录和团队入口

Create a connected set of portrait Android Material 3 screens for LexGuard account access and account management. Keep the existing pale mint, deep teal, ink text, white bordered cards, and liquid-glass primary buttons. Use realistic Chinese labels and compact, accessible forms. The service endpoint is preconfigured. Never show server address, access token, or model API key on consumer sign-in screens.

**SCREEN 11 — 邮箱登录:**
- Brand header “契盾 LexGuard” and title “欢迎回来”.
- Fields “邮箱地址” and “登录密码”, a password visibility control, checkbox “保持登录”, primary liquid-glass button “安全登录”, text actions “忘记密码？” and “立即注册”.
- Show inline invalid credentials state while preserving the email and clearing the password.

**SCREEN 12 — 邮箱注册:**
- Fields “显示昵称”, “邮箱地址”, “6 位邮箱验证码”, “登录密码” (10–128 characters), “再次输入密码” and a “保持登录” checkbox.
- The verification row has “获取验证码”, then a visible resend countdown and disabled state.
- Primary button “创建账号”. Include expired code, incorrect code, password mismatch, and success states.

**SCREEN 13 — 重置密码:**
- Explain “先验证邮箱，再设置新密码。”
- Fields for email, verification code, new password (10–128 characters), and confirmation.
- Button “重置密码”. On success, return to the login form with a confirmation message.

**SCREEN 14 — 我的账号:**
- Profile summary with a preset avatar, nickname, and verified email.
- Menu rows “个人资料”, “修改密码”, “登录设备”, “我的团队与邀请”. The team page has a distinct “收到的邀请” entry.
- Secondary “退出当前设备” action with a confirmation dialog. Other sessions stay active.

**SCREEN 15 — 个人资料:**
- Profile screen offers preset avatars shield, book, leaf, star, work, and home, nickname editing, verified email display, and “保存个人资料”. Email is read-only in this version.


**SCREEN 16 — 修改密码:**
- Page title “修改密码”, with fields “当前密码”, “新密码（10–128 位）”, and “再次输入新密码”.
- Primary button “验证身份并修改”. On success, other device sessions are revoked and the current device returns to login, where the user enters the new password.

**SCREEN 17 — 登录设备:**
- List device label, recent activity, and clearly mark “当前设备”.
- Other sessions have secondary “远程退出” actions. The current device is marked “当前设备” and cannot be revoked from this list. “退出当前设备” is available in account center.

**SCREEN 18 — 我的团队和收到的邀请:**
- Team screen supports “创建团队”, member rows with role labels, and inviting by email using “发送邀请”.
- Invitation inbox card shows team name and inviter with “拒绝” and “接受邀请”.
- Include the notice “加入团队不会自动开放任何合同。合同所有者需逐份授权访问和角色。”
- Only the owner may manage members, revoke pending invitations or dissolve a team. Invitations expire in 7 days. A new member can register with the invited email before accepting.
- Team membership and contract access must appear as separate concepts.

**SCREEN 19 — 注销账号:**
- Request the current password, then typed confirmation “注销账号”. Explain that owned contracts, files, reviews, obligations, owned teams, sessions and invitations are removed. Collaboration records on other users’ contracts are retained. Use a restrained destructive color and explicit “确认注销”.

**FLOW AND STATES:**
- Registration and login open the workbench. Password reset and password change revoke all sessions and return to login. The bottom navigation item “我的” opens account center.
- Show loading, disabled, validation error, expired verification code, network failure, and success states.
- Keep form labels persistent above fields, support keyboard focus, and make touch targets comfortable. Avoid fabricated account counts or activity statistics.

- For local development only, `.test` email verification can return a development code when backend simulation is enabled, SMTP is unset, and the request is from loopback. The Flutter app displays the returned code with a clear development-only label. Do not hardcode or autofill `name@example.test`, and do not expose this flow in production.
