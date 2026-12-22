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
- Current-version header “当前版本 · 版本 03” and supporting text “与版本 02 比较”.
- Two liquid-glass action buttons “比较最近两个版本” and “导出版本修订稿”.
- Summary row with text “新增条款、修改条款、删除条款” and compact colored indicators, without fabricated numerical metrics.
- Section “修改条款” with a comparison card labeled “正文第 2 段 · 修改”. Show “原版本 付款期限由甲方决定。” and “新版本 验收通过后十日内支付。” in separate stacked quote blocks.
- Section “新增条款” with “正文第 6 段 · 新增” and “甲方应在 2026 年 3 月 8 日前支付尾款。”
- Section “删除条款” with “正文第 5 段 · 删除” and “乙方承担无限责任。”
- Keep old and new text visually distinct through labels, border color, and spacing. Avoid dense spreadsheet styling.

**SCREEN 7 — 协作审批:**
- App bar title “合同 TASK-1” with the “协作” workspace tab selected.
- Section “协作审批” with a status row “审批中”, then three compact actions “提交审批”, “批准”, and “退回修改”.
- Section “合同成员” with member rows “one · owner” and “two · reviewer”. Show a restrained “添加成员” action and a person-remove icon only on the non-owner member row.
- Section “条款指派” with a finding row “付款条件完全取决于甲方验收”, assignee “two”, and status “复核中”.
- Section “团队备注” with a parent comment “请确认付款日是否和验收挂钩。” and an indented child marked “线程回复” containing “已补充付款节点说明。” Include a “回复” action.
- Section “协作审计” with readable rows “添加成员”, “更新条款指派”, “新增团队备注”, and timestamps.
- Use the liquid-glass treatment only for primary actions. Keep destructive member removal visually restrained.

**SCREEN 8 — 履约日历:**
- App bar title “合同 TASK-1” with the “履约” workspace tab selected.
- Notice card “履约日期以人工确认结果为准，未确认的事项不会进入提醒。”
- Obligation card titled “付款期限”, domain “回款”, date “2026-03-08”, and state “已逾期”. Include a secondary button “调整日期”.
- Additional unconfirmed card titled “验收完成时间”, domain “验收”, state “日期待确认”, and action “确认日期”.
- Monthly calendar heading “2026 年 12 月”, weekday row, and a clean calendar grid. Mark confirmed dates with teal and overdue dates with coral. Use a legend “已确认事项” and “已逾期事项”.
- Keep calendar secondary to the obligation list, with enough spacing for one-hand use.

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
