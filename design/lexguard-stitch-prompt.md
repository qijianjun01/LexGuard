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
