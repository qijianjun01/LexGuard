import {
  State as task, publish, allowedRoute, readWorkspace, workspaceWrite,
  esc, modal, closeModal, icon, watchProgress
} from './shared.js';

const levels = {high:'高风险', medium:'中风险', low:'低风险'};
const categories = {commercial:'商业风险', legal:'法律风险', optimization:'优化建议'};
const domains = {acceptance:'验收', payment:'回款', liability:'违约责任', ip:'知识产权',
  rent:'租金', deposit:'押金', lease_liability:'违约责任', housing:'房屋交付', privacy:'隐私', lease_term:'租期与退租'};
const roles = {owner:'所有者', reviewer:'复核人'};
const profiles = {developer:'软件开发方', tenant:'承租人', landlord:'出租人'};
const steps = {queued:'等待处理', scanning:'扫描合同条款', analyzing:'分析条款风险', verifying:'核验原文与依据'};

const reasons = {missing_law:'缺法源', missing_attachment:'缺附件', user_skipped:'人工跳过', issue:'问题项'};
const stages = {home:'合同首页', import:'导入合同', audit:'自动审查', review:'同屏复核',
  unresolved:'未决事项', confirm:'确认结果', export:'导出对照稿'};
const panes = {source:'合同原文', risks:'风险复核', preview:'确认预览'};

function progressTrail() {
  const current = Object.keys(stages).indexOf(task.route);
  return Object.entries(stages).map(([key, label], i) =>
    `<span class="${i < current ? 'prior' : ''}" ${key === task.route ? 'aria-current="step"' : ''}>
      <b>${i + 1}</b>${label}</span>`).join('');
}

function statusBadge(f) {
  const d = task.decisions[f.id];
  if (f.is_unresolved) return `<span class="tag note">${esc(f.unresolved_label)}</span>`;
  if (!d) return '';
  return `<span class="tag saved">${icon('check')}${d.action === 'edit' ? '已编辑' : '已采纳'}</span>`;
}

function citation(c) {
  if (!c) return '<p class="warning">缺少可核验的法源，暂不能采纳。</p>';
  const link = /^https:\/\/[^\s]+$/i.test(c.url)
    ? `<a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">查看法源原文 ↗</a>` : '';
  return `<details class="law">
    <summary>${icon('scale')}<span>${esc(c.law)} · ${esc(c.article)}</span>${icon('chevron')}</summary>
    <blockquote>${esc(c.quote)}</blockquote><p>版本 ${esc(c.version)} · ${esc(c.effective)} 生效${c.expires ? ' · '+esc(c.expires)+' 失效' : ''}</p>
    <p>${esc(c.applicability)}</p>${link}</details>`;
}

function clauseText(text, evidence) {
  const i = evidence ? text.indexOf(evidence) : -1;
  if (i < 0) return esc(text);
  return esc(text.slice(0,i)) + '<mark>' + esc(evidence) + '</mark>' + esc(text.slice(i+evidence.length));
}

function source(current) {
  const links = new Map();
  for (const f of task.findings) {
    for (const id of [f.clause_id, ...f.related_clause_ids]) {
      if (!links.has(id)) links.set(id, []);
      links.get(id).push(f);
    }
  }
  const gaps = task.unresolved_items.filter(item => !item.finding_id);
  return `<section class="source-column" data-pane="source" aria-label="合同原文">
    <header class="pane-head">
      <h2>${icon('doc')}合同原文</h2>
      ${gaps.length ? `<button class="gap-count" data-gaps title="查看缺失附件与解析提示">${icon('alert')}${gaps.length} 项提示</button>` : ''}
      <label class="picker">${icon('list')}条款定位${icon('chevron')}
        <select data-clause-jump aria-label="条款快速跳转">
          ${task.clauses.map(c => `<option value="${esc(c.id)}" ${task.selected_clause_id === c.id ? 'selected' : ''}>
            ${esc(c.anchor)} · ${esc(c.text.slice(0,32))}</option>`).join('')}
        </select>
      </label>
    </header>
    <div class="paper" data-pane-scroll tabindex="0" aria-label="合同正文">
      ${gaps.map(g => `<button class="gap" data-gap="${esc(g.unresolved_reason)}" data-anchor="${esc(g.clause_id)}">
        ${icon('alert')}<span>${esc(g.unresolved_label)} · ${esc(g.message)}</span></button>`).join('')}
      ${task.clauses.map((c,i) => {
        const matches = links.get(c.id) || [];
        const f = matches.find(x => x === current) || matches[0];
        const active = c.id === task.selected_clause_id;
        const related = current?.related_clause_ids.includes(c.id);
        const linked = f && f.clause_id !== c.id;
        const body = clauseText(c.text, !linked && f?.evidence);
        return `<div class="clause ${active?'focus-clause':''} ${related?'related':''}" data-source-id="${esc(c.id)}">
          <div class="anchor">${esc(c.anchor)}${linked || related ? ' · 关联条款' : ''}
            ${f ? `<span class="source-dot ${esc(f.severity)}">${levels[f.severity]}</span>${statusBadge(f)}` : ''}
          </div>
          ${f ? `<button data-clause="${esc(f.id)}" title="查看对应风险">${body}</button>` :
            `<p class="${!i && c.text.length <= 35 ? 'first-line' : ''}">${body}</p>`}
          ${matches.length > 1 ? `<div class="also">${matches.map(x =>
            `<button data-clause="${esc(x.id)}">${esc(x.title)}</button>`).join('')}</div>` : ''}
        </div>`;
      }).join('')}
    </div>
  </section>`;
}

function canDecide(task, collab, f) {
  if (task.status !== 'review' || !task.mapping_available) return false;
  return collab.my_role === 'owner' || (collab.my_role === 'reviewer' &&
    collab.assignments.some(row => row.version === task.version && row.finding_id === f.id && row.assignee === collab.my_id));
}

function decisionPanel(f, editing) {
  const d = task.decisions[f.id];
  const text = d?.action === 'edit' ? d.text : f.suggestion;
  const writable = canDecide(task, task.collaboration, f);
  const original = task.clauses.find(c => c.id === f.clause_id);
  const located = original && f.evidence?.trim() && original.text.includes(f.evidence);
  const verified = f.verified && f.citation && located;
  const related = task.clauses.filter(c => f.related_clause_ids.includes(c.id));
  return `<p class="reason">${esc(f.reason)}</p>
    ${!verified ? `<p class="warning">${esc(f.issues?.join('、') || (!located ? '未能定位原文' : '依据待核实'))}。可跳过或标记问题项。</p>` : ''}
    ${related.length ? `<div class="also">关联原文 ${related.map(c =>
      `<button data-related="${esc(c.id)}">${esc(c.anchor)}</button>`).join('')}</div>` : ''}
    <div class="diff">
      <section class="diff-remove">
        <h3><b>−</b>合同原文${original ? `<button data-related="${esc(original.id)}">${icon('pin')}${esc(f.anchor)}</button>` : ''}</h3>
        <p>${original ? clauseText(original.text, f.evidence) : '未定位到对应原文'}</p>
      </section>
      <section class="diff-add">
        <h3><b>＋</b>${editing ? '编辑修订文本' : d?.action === 'edit' ? '已编辑文本' : '修订建议'}
          ${writable && verified ? `<button data-edit>${icon('edit')}${editing?'取消编辑':'编辑'}</button>` : ''}</h3>
        ${editing ? `<textarea data-text aria-label="修订文本" maxlength="4000" rows="4">${esc(text)}</textarea>
          <small>保存时重新核对依据，未通过的修改列入未决事项。</small>` : `<p>${esc(text || '暂无建议')}</p>`}
      </section>
    </div>
    ${d?.issue ? `<p class="warning">${esc(d.issue)}，原文将保留。</p>` : ''}
    <div class="evidence">${citation(f.citation)}
      ${f.message ? `<details class="message"><summary>${icon('mail')}<span>沟通话术</span>${icon('chevron')}</summary>
        <p>${esc(f.message)}</p><button class="btn ghost" data-copy>${icon('copy')}复制话术</button></details>` : ''}</div>
    ${writable ? `<div class="decision-controls">
      ${verified ? '<label class="verify"><input type="checkbox" data-checked>我已核对引文、版本及法律适用性</label>' : ''}
      <div class="decision-buttons">
        ${verified ? `<button class="btn primary" data-save disabled>${icon('check')}${editing?'保存修改':d?.action==='edit'?'采纳原建议':'采纳建议'}</button>` : ''}
        <button class="btn" data-skip>${icon('skip')}跳过</button>
        <button class="btn" data-issue>${icon('flag')}标记问题项</button>
      </div></div>` :
      `<p class="locked">${task.status === 'confirmed'?'已确认，本版决定已锁定。':!task.mapping_available?'原文映射缺失，暂停复核。':'仅能复核指派给你的条款。'}</p>`}`;
}

function reasonCount(key) {
  return task.unresolved_items.filter(item => item.unresolved_reason === key).length;
}

function riskPane(visible, filter, editing) {
  const pendingView = task.route === 'unresolved';
  const notes = pendingView ? task.unresolved_items.filter(item =>
    !item.finding_id && (filter === 'all' || item.unresolved_reason === filter)) : [];
  return `<section class="risk-column" data-pane="risks" aria-label="风险复核">
    <header class="pane-head">
      <div class="risk-tabs">
        <button data-mode="review" ${pendingView?'data-pending':''} aria-pressed="${!pendingView}">风险清单 <b>${task.findings.length}</b></button>
        <button data-mode="unresolved" ${pendingView?'':'data-pending'} aria-pressed="${pendingView}">未决事项 <b>${task.unresolved_count}</b></button>
      </div>
      ${!pendingView ? `<label class="picker">${icon('filter')}${({all:'全部风险',todo:'未处理',...levels})[filter]}${icon('chevron')}
        <select data-filter aria-label="筛选审查项">
          ${Object.entries({all:'全部风险',todo:'未处理',...levels}).map(([k,v]) =>
            `<option value="${k}" ${filter===k?'selected':''}>${v}</option>`).join('')}
        </select></label>` : ''}
    </header>
    ${pendingView ? `<div class="reason-filters">
      <button data-all-reasons aria-pressed="${filter==='all'}">全部</button>
      ${Object.entries(reasons).map(([key, label]) =>
        `<button data-reason-filter="${key}" aria-pressed="${filter===key}">${label} ${reasonCount(key)}</button>`).join('')}
    </div>` : ''}
    <div class="risk-list" data-pane-scroll tabindex="0" aria-label="审查项">
      ${notes.map(item => `<button data-document-note="${esc(item.clause_id)}" class="gap">
        ${icon('alert')}<span><strong>${esc(item.unresolved_label)} · ${esc(item.anchor)}</strong>${esc(item.message)}</span></button>`).join('')}
      ${visible.map(f => {
        const active = f.id === task.selected_finding_id;
        return `<article class="risk-card ${active ? 'current' : ''}">
          <button data-risk="${esc(f.id)}" aria-pressed="${active}" aria-expanded="${active}">
            <span class="risk-kicker">
              <span class="tag ${esc(f.severity)}">${levels[f.severity] || '待复核'}</span>
              <span>${domains[f.domain] || '其他'} · ${categories[f.risk_type] || '待核实'}</span>
              ${statusBadge(f)}
              <span class="ref">${esc(f.anchor)}</span>
            </span>
            <strong>${esc(f.title)}</strong>
          </button>
          ${active ? `<div class="decision-panel">${decisionPanel(f, editing)}</div>` : ''}
        </article>`;
      }).join('')}
      ${!visible.length && !notes.length ? `<div class="empty-list">${icon('checkDoc')}
        <p>${pendingView ? '当前范围没有未决事项' : '当前范围没有审查项'}</p>
        ${!pendingView && !task.findings.length ? '<p>请继续人工核对合同原文和审查提示。</p>' :
          `<button class="btn" data-clear-filter>${pendingView?'返回风险清单':'查看全部风险'}</button>`}</div>` : ''}
    </div>
  </section>`;
}

function revisions() {
  return task.findings.filter(f => !f.is_unresolved && task.decisions[f.id]);
}

function revisionText(f) {
  const d = task.decisions[f.id];
  return d.action === 'edit' ? d.text : f.suggestion;
}

function summaryCard(done, collapsed) {
  const n = task.findings.length;
  const cited = task.findings.filter(f => f.citation).length;
  const mode = {rules:'本地规则', dual:'双路模型辅助', single:'单路模型辅助', full:'全文模型审查'}[task.mode];
  return `<details data-summary ${collapsed?'':'open'}>
    <summary>${icon('spark')} AI 审查摘要 ${icon('chevron')}</summary>
    <div class="summary-body">
      <div class="counts">${Object.entries(levels).map(([key, label]) =>
        `<span class="${key}"><b>${task.findings.filter(f => f.severity === key).length}</b>${label}</span>`).join('')}</div>
      <dl>
        <div><dt>审查方式</dt><dd>${esc(mode || task.mode)}</dd></div>
        <div><dt>脱敏映射</dt><dd>${task.mapping_available ? '可用' : '需恢复'}</dd></div>
        <div><dt>法源核验</dt><dd>${n ? cited + ' / ' + n + ' 项有可核验引文' : '暂无引文'}</dd></div>
        <div><dt>当前版本</dt><dd>合同 V${task.contract_version} · 决策 V${task.decision_version}</dd></div>
      </dl>
    </div>
  </details>
  <div class="progress-caption">复核进度 <b data-processed>${done} / ${n}</b></div>
  <progress aria-label="复核进度" value="${done}" max="${n || 1}"></progress>`;
}

function previewPane(owner, retryable, collapsed) {
  const confirmed = task.status === 'confirmed';
  const updates = revisions();
  const focus = task.findings.find(f => f.id === task.selected_finding_id);
  const done = task.findings.filter(f => task.decisions[f.id]).length;
  const check = confirmed ? (task.exported ? '已导出当前版本' : '复核结果已确认') :
    !task.mapping_available ? '请先恢复原文映射' : task.can_confirm ? '已完成复核，可以确认' :
    done < task.findings.length ? `还有 ${task.findings.length-done} 项待复核` :
    owner ? '请核对指派条款的处理状态' : '等待合同所有者确认';
  return `<section class="preview-column" data-pane="preview" aria-label="确认预览">
    <header class="pane-head"><h2>${icon('checkDoc')}确认预览</h2>
      <span class="export-type">${icon('doc')}DOCX</span></header>
    <div class="preview-body" data-pane-scroll tabindex="0" aria-label="复核汇总">
      ${summaryCard(done, collapsed)}
      ${focus ? `<button data-preview-focus="${esc(focus.id)}" title="定位当前审查项">
        ${icon('pin')}当前 · ${esc(focus.anchor)} · ${domains[focus.domain] || '其他'}
        ${statusBadge(focus) || '<span>未处理</span>'}</button>` : ''}
      ${retryable ? '<button class="btn" data-retry>重试失败项</button>' : ''}
      ${!task.mapping_available ? `<div class="warning">脱敏映射缺失，暂停复核与导出。
        ${owner ? '<button class="btn" data-restore>恢复原文映射</button>' : '请联系合同所有者恢复。'}</div>` : ''}
      <section class="review-block">
        <h3>${confirmed?'已确认修订':'已采纳修订'} <b>${updates.length}</b></h3>
        ${updates.map(f => `<button data-revision="${esc(f.id)}" aria-pressed="${f.id===task.selected_finding_id}">
          <span>${statusBadge(f)} ${esc(f.anchor)} · ${domains[f.domain] || '其他'}</span>
          <span>${esc(revisionText(f))}</span></button>`).join('') ||
          `<p class="no-items">${confirmed ? '本版没有确认修订。' : '采纳或编辑后的修订将在这里显示。'}</p>`}
      </section>
      <section class="review-block">
        <h3>未决事项 <b>${task.unresolved_count}</b></h3>
        ${Object.entries(reasons).map(([key, label]) => {
          const count = reasonCount(key);
          return count ? `<button data-reason-link="${key}">${label}<b>${count}</b>${icon('arrow')}</button>` : '';
        }).join('') || '<p class="no-items">暂无未决事项</p>'}
      </section>
    </div>
    <footer class="preview-actions">
      <strong>${icon(confirmed || task.can_confirm ? 'check' : 'info')}${check}</strong>
      <p>未决事项不阻断导出，将汇总至 DOCX 末尾。</p>
      ${owner ? `<button class="btn primary" data-primary ${!task.mapping_available?'disabled':''}>
        ${confirmed?'导出对照稿':'确认结果'}${icon(confirmed?'download':'arrow')}</button>` :
      '<button class="btn" data-continue>定位指派条款</button>'}
    </footer>
  </section>`;
}

export function openReview(view, id, initialFinding, nav) {
  const path = '/tasks/' + encodeURIComponent(id);
  const trail = document.querySelector('.stage-trail');
  let pane = 'risks', filter = 'all', editing = false, busy = false;
  let draftBase = '', blocked = false, returnRoute = 'review';
  const find = s => view.querySelector(s);
  const dirty = () => editing && find('[data-text]')?.value !== draftBase;
  const canLeave = () => !dirty() || confirm('当前修改未保存，确定放弃吗？');
  const beforeUnload = e => { if (nav.valid() && dirty()) { e.preventDefault(); e.returnValue = ''; } };
  let stream;
  const cancelStream = () => stream?.abort();
  const resumeStream = () => {
    if (nav.valid() && stream?.signal.aborted && !blocked && !busy &&
        ['queued','processing'].includes(task.status)) load();
  };
  const {signal} = nav;
  window.addEventListener('beforeunload', beforeUnload, {signal});
  window.addEventListener('pagehide', cancelStream, {signal});
  window.addEventListener('pageshow', resumeStream, {signal});
  window.addEventListener('resize', alignSelection, {signal});
  signal.addEventListener('abort', () => {
    cancelStream();
    trail.replaceChildren();
    draftBase = '';
    editing = false;
  }, {once:true});

  function lock(value) {
    busy = value;
    view.inert = value;
    view.setAttribute('aria-busy',String(value));
  }

  function visibleFindings(snapshot, route) {
    return snapshot.findings?.filter(f => {
      if (route === 'unresolved') return f.is_unresolved && (filter === 'all' || f.unresolved_reason === filter);
      if (filter === 'todo') return !snapshot.decisions[f.id];
      return filter === 'all' || f.severity === filter;
    }) || [];
  }

  function display(snapshot, requested, replace, options = {}) {
    const route = allowedRoute(snapshot, requested);
    if (route === 'confirm' && ['review','unresolved'].includes(task.route)) returnRoute = task.route;
    closeModal();
    editing = false;
    draftBase = '';
    filter = options.filter || 'all';
    const rows = visibleFindings(snapshot, route);
    const sameVersion = task.version === snapshot.version;
    const preferred = options.id || (sameVersion ? task.selected_finding_id : initialFinding);
    const active = rows.find(f => f.id === preferred) || rows.find(f => !snapshot.decisions[f.id]) || rows[0];
    const selected = options.clause && !options.id ? null : active;
    // An empty filter has no editable card, but the source bookmark survives.
    const bookmark = !options.clause && sameVersion ? task.selected_finding_id : null;
    const previousClause = sameVersion ? task.selected_clause_id : null;
    const keepRelated = selected?.id === task.selected_finding_id && selected?.related_clause_ids.includes(previousClause);
    const clause = options.clause || (keepRelated ? previousClause : selected?.clause_id) || previousClause;
    nav.address(route, replace);
    publish({...snapshot, route, selected_finding_id:selected?.id || bookmark, selected_clause_id:clause}, signal);
    render(rows, selected);
    if (route === 'confirm') preview();
  }

  function navigate(stage, history = false, options = {}) {
    if (!nav.valid()) return;
    if (busy || blocked || (!history && !canLeave())) {
      nav.address(task.route, true);
      return;
    }
    pane = options.pane || 'risks';
    display(task, stage, history, options);
  }

  function jump(fid, keepFilter = false) {
    const inList = visibleFindings(task, task.route).some(f => f.id === fid);
    navigate(keepFilter && inList ? task.route : 'review', false, {id:fid, filter:keepFilter && inList ? filter : 'all'});
  }
  function stop(message) {
    blocked = true;
    editing = false;
    closeModal();
    view.innerHTML = `<div class="task-state" role="alert"><h2>请先同步合同状态</h2><p>${esc(message)}</p>
      <div><button class="btn" data-home>返回合同</button><button class="btn primary" data-reload>重新查询</button></div></div>`;
    bindNav();
  }
  function bindNav() {
    find('[data-home]').onclick = () => nav.home();
    find('[data-reload]').onclick = () => { if (!busy && canLeave()) load({requested:task.route}); };
    find('[data-retry]')?.addEventListener('click', () => write('/retry'));
    find('[data-restore]')?.addEventListener('click', () => write('/restore'));
    find('[data-reimport]')?.addEventListener('click', nav.importFile);
  }
  async function followProgress() {
    stream = new AbortController();
    const {signal} = stream;
    const observedVersion = task.version;
    await watchProgress(path, task, signal, event => {
      if (nav.valid() && !signal.aborted) {
        find('.task-state h2').textContent = steps[event.step] || '正在审查合同';
      }
    });
    if (nav.valid() && !signal.aborted) await load({observedVersion});
  }
  async function load({requested, afterDecision, observedVersion, first = false} = {}) {
    if (!nav.valid()) return;
    cancelStream();
    lock(true);
    editing = false;
    try {
      const latest = await readWorkspace(id, signal);
      if (!nav.valid()) return;
      blocked = false;
      if (task.version && task.version !== latest.version) requested = null;
      const next = afterDecision && requested === 'review' &&
        latest.findings?.find(f => !latest.decisions[f.id] && canDecide(latest,latest.collaboration,f));
      display(latest, requested, !first, {id:next?.id, filter:afterDecision ? filter : 'all'});
      if (first && nav.message) nav.toast(nav.message);
      if (['queued','processing'].includes(task.status)) {
        // A delayed terminal event must not restart a stream for the same saved revision.
        if (task.version !== observedVersion) followProgress();
        else stop('尚未收到最新审查结果。可重新查询或稍后从首页继续。');
      }
    } catch (e) {
      if (nav.valid()) stop(e.message);
    } finally {
      if (nav.valid()) lock(false);
    }
  }

  async function write(suffix, method = 'POST', body = {}) {
    const deciding = suffix.startsWith('/decisions/');
    if (!nav.valid() || busy || blocked || (!deciding && !canLeave())) return;
    lock(true);
    closeModal();
    try {
      const response = await workspaceWrite(suffix, method, body, signal);
      if (!nav.valid()) return;
      if (suffix === '/export') saveReport(response);
      await load({requested:deciding ? task.route : null, afterDecision:deciding});
      if (!nav.valid() || blocked) return;
      if (deciding) nav.toast(response.decision?.issue ? `已记入未决事项 · ${response.decision.issue}` : '复核决定已保存');
      if (suffix === '/confirm') nav.toast('本版已确认。' + response.export_notice);
    } catch (e) {
      if (!nav.valid()) return;
      if (e.status === 409) nav.conflict(e);
      else if ([400,422].includes(e.status)) {
        nav.toast(e.message);
        if (task.route === 'confirm') preview();
      } else stop(e.message);
    } finally {
      if (nav.valid()) lock(false);
    }
  }

  function unresolvedList() {
    return `<ul class="notes">${task.unresolved_items.map(item => `<li>${esc(item.anchor)} · ${esc(item.title)} ·
      ${esc(item.unresolved_label)}<p>${esc(item.message)}</p></li>`).join('')}</ul>`;
  }

  function preview() {
    const snapshot = task;
    const updates = revisions();
    const dialog = modal('确认复核结果', `
      <p>${task.status === 'confirmed' ? '本版已确认。' : '确认后会锁定本版决定。'}未决事项保留原文，不作为正式修订。</p>
      <details open><summary>拟纳入修订 ${updates.length} 项</summary>
        <ul class="collaboration-preview-list">${updates.map(f => {
          const d = task.decisions[f.id];
          return `<li><b>${esc(f.anchor || f.title)}</b><span>${d.action === 'edit' ? '采用编辑稿' : '采纳建议'}</span>
            <p>${esc(revisionText(f))}</p></li>`;
        }).join('')}</ul></details>
      <details open><summary>未决事项 ${task.unresolved_count} 项</summary>${unresolvedList()}</details>
      ${!task.can_confirm && task.status === 'review' ? '<p class="warning">请先完成各项复核并核对原文映射，由合同所有者确认。</p>' : ''}
      <div class="dialog-actions">
        ${task.can_confirm ? '<button class="btn primary" data-collaboration-action="confirm-task">确认并锁定</button>' : ''}
        <button class="btn ghost" data-collaboration-action="cancel">返回</button></div>`);
    dialog.classList.add('result-dialog');
    dialog.querySelector('[data-collaboration-action="cancel"]').onclick = closeModal;
    dialog.querySelector('[data-collaboration-action="confirm-task"]')?.addEventListener('click', () => write('/confirm'));
    dialog.addEventListener('close', () => {
      if (nav.valid() && !busy && snapshot === task) navigate(returnRoute);
    }, {once:true});
  }

  function download() {
    if (!nav.valid() || busy || blocked || task.collaboration.my_role !== 'owner' || task.status !== 'confirmed' || !task.mapping_available) return;
    if (task.route !== 'export') display(task, 'export', false);
    if (!task.unresolved_count) return write('/export');
    const snapshot = task;
    const dialog = modal('导出对照稿 · 含未决事项', `
      <p>以下 ${task.unresolved_count} 项保留原文，并列入未决事项汇总表。</p>
      ${unresolvedList()}
      <div class="dialog-actions"><button class="btn" data-cancel-export>取消</button>
        <button class="btn primary" data-confirm-export>确认导出</button></div>`);
    dialog.classList.add('result-dialog');
    dialog.querySelector('[data-cancel-export]').onclick = closeModal;
    dialog.querySelector('[data-confirm-export]').onclick = () => {
      if (snapshot === task) write('/export');
    };
  }

  function saveReport(blob) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `${task.title || '合同'}-修订对照稿.docx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }

  function render(rows, selected) {
    const owner = task.collaboration.my_role === 'owner';
    const processing = ['queued','processing'].includes(task.status);
    const failed = task.status === 'failed';
    const ready = !processing && !failed;
    const confirmed = task.status === 'confirmed';
    const retryable = owner && (failed || Boolean(task.metrics?.errors?.length)) && !Object.keys(task.decisions || {}).length;
    const previewScroll = find('.preview-body')?.scrollTop || 0;
    const paperScroll = find('.paper')?.scrollTop || 0;
    const collapsed = find('[data-summary]')?.open === false;
    trail.innerHTML = progressTrail();
    view.innerHTML = `<article class="review-page" data-decision-version="${task.decision_version}" data-active-pane="${pane}">
      <header class="task-heading">
        <button class="btn ghost square" data-home aria-label="返回合同列表">${icon('back')}</button>
        <span class="file-glyph">${icon('doc')}</span>
        <div class="task-title">
          <h1 title="${esc(task.title)}">${esc(task.title || '合同审查')}</h1>
          <span class="version-tag">V${task.contract_version}</span>
          <span class="stance">审查立场 <b>${profiles[task.perspective] || '合同审查'}</b> · ${roles[task.collaboration.my_role]}</span>
        </div>
        <button class="btn square ghost" data-reload aria-label="刷新合同状态" title="刷新合同状态">${icon('refresh')}</button>
        ${ready && owner ? `<button class="btn export-main" data-collaboration-action="${confirmed?'export':'confirm'}"
          ${!task.mapping_available?'disabled':''}>${icon('download')}${confirmed?'导出对照稿':'确认与导出'}</button>` : ''}
      </header>
      ${!ready ? `<section class="task-state" role="status">
        ${failed ? icon('alert') : '<span class="spinner"></span>'}
        <h2>${failed ? '审查未完成' : steps[task.step] || '正在审查合同'}</h2>
        <p>${failed ? esc(task.failure_reason || '') + '可重试本次任务，或检查文件后重新导入。' : '完成后将自动打开复核页，也可以稍后从合同首页继续。'}</p>
        ${failed ? `<div>${retryable ? '<button class="btn primary" data-retry>重试审查</button>':''}<button class="btn" data-reimport>重新导入</button></div>` : ''}
      </section>` : `
        <nav class="pane-tabs" aria-label="工作区视图">${Object.entries(panes).map(([key,label]) =>
          `<button data-show-pane="${key}" aria-pressed="${pane===key}">${label}</button>`).join('')}</nav>
        <div class="review-grid">
          ${source(selected)}
          ${riskPane(rows, filter, editing)}
          ${previewPane(owner, retryable, collapsed)}
        </div>`}
    </article>`;
    bindNav();
    if (!ready) return;
    find('.preview-body').scrollTop = previewScroll;
    find('.paper').scrollTop = paperScroll;
    bindPanes(confirmed);
    if (selected) bindDecision(selected);
    alignSelection();
  }

  function reveal(item, scroller, gap) {
    if (!item || !scroller?.clientHeight) return;
    const box = item.getBoundingClientRect();
    const area = scroller.getBoundingClientRect();
    if (box.top < area.top || box.bottom > area.bottom) scroller.scrollTop += box.top - area.top - gap;
  }

  function alignSelection() {
    const paper = find('.paper');
    const clause = find('.focus-clause');
    if (clause && paper.clientHeight) {
      const anchor = clause.offsetHeight > paper.clientHeight ? clause.querySelector('mark') || clause : clause;
      const space = Math.max(0, paper.clientHeight - anchor.offsetHeight);
      paper.scrollTop += anchor.getBoundingClientRect().top - paper.getBoundingClientRect().top - space * .36;
    }
    reveal(find('.risk-card.current'), find('.risk-list'), 10);
    reveal(find('[data-revision][aria-pressed=true]'), find('.preview-body'), 8);
  }

  function showPane(key) {
    pane = key;
    find('.review-page').dataset.activePane = key;
    view.querySelectorAll('[data-show-pane]').forEach(b =>
      b.setAttribute('aria-pressed',String(b.dataset.showPane === key)));
    alignSelection();
  }

  function bindPanes(confirmed) {
    const primary = () => confirmed ? download() : navigate('confirm');
    find('.export-main')?.addEventListener('click', primary);
    find('[data-primary]')?.addEventListener('click', primary);
    find('[data-continue]')?.addEventListener('click', () => {
      const next = task.findings.find(f => canDecide(task,task.collaboration,f) && !task.decisions[f.id]);
      if (next) jump(next.id);
      else nav.toast('没有待处理的指派条款。');
    });
    view.querySelectorAll('[data-show-pane]').forEach(b => b.onclick = () => showPane(b.dataset.showPane));
    view.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => navigate(b.dataset.mode));
    view.querySelectorAll('[data-risk]').forEach(b => b.onclick = () => jump(b.dataset.risk,true));
    view.querySelectorAll('[data-clause]').forEach(b => b.onclick = () => {
      const id = b.dataset.clause;
      const inList = visibleFindings(task, task.route).some(f => f.id === id);
      navigate(inList ? task.route : 'review', false, {
        id, clause:b.closest('[data-source-id]').dataset.sourceId, filter:inList ? filter : 'all'
      });
    });
    find('[data-gaps]')?.addEventListener('click', () => { find('.paper').scrollTop = 0; });
    view.querySelectorAll('[data-revision]').forEach(b => b.onclick = () => jump(b.dataset.revision));
    find('[data-preview-focus]')?.addEventListener('click', () => jump(task.selected_finding_id, true));
    view.querySelectorAll('[data-reason-link]').forEach(b => b.onclick = () =>
      navigate('unresolved', false, {filter:b.dataset.reasonLink}));
    view.querySelectorAll('[data-reason-filter]').forEach(b => b.onclick = () =>
      navigate('unresolved', false, {filter:b.dataset.reasonFilter}));
    view.querySelectorAll('[data-gap]').forEach(b => b.onclick = () =>
      navigate('unresolved', false, {filter:b.dataset.gap, clause:b.dataset.anchor}));
    view.querySelectorAll('[data-document-note]').forEach(b => b.onclick = () => {
      if (b.dataset.documentNote) navigate('unresolved', false, {filter, clause:b.dataset.documentNote, pane:'source'});
      else nav.toast('这是全文检查项，没有对应的单条原文。');
    });
    find('[data-all-reasons]')?.addEventListener('click', () => navigate('unresolved'));
    find('[data-clear-filter]')?.addEventListener('click', () => navigate('review'));
    find('[data-filter]')?.addEventListener('change', e => {
      const choice = e.target.value;
      e.target.value = filter;
      navigate('review', false, {filter:choice});
    });
    find('[data-clause-jump]').onchange = e => {
      const clause = e.target.value;
      const f = task.findings.find(item => item.clause_id === clause || item.related_clause_ids.includes(clause));
      e.target.value = task.selected_clause_id || '';
      if (f) navigate('review', false, {id:f.id, clause, pane:'source'});
      else navigate(task.route, false, {filter, clause, pane:'source'});
    };
    bindRelated();
  }

  function bindRelated() {
    view.querySelectorAll('[data-related]').forEach(b => b.onclick = () => {
      const clause = b.dataset.related;
      // Move just the original-text bookmark without tearing down the live editor.
      publish({...task, selected_clause_id:clause}, signal);
      view.querySelectorAll('[data-source-id]').forEach(c =>
        c.classList.toggle('focus-clause', c.dataset.sourceId === clause));
      find('[data-clause-jump]').value = clause;
      showPane('source');
    });
  }

  function bindDecision(f) {
    const panel = find('.decision-panel');
    const input = find('[data-text]');
    const check = find('[data-checked]');
    const save = find('[data-save]');
    const skip = find('[data-skip]');

    find('[data-copy]')?.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(f.message); nav.toast('沟通话术已复制'); }
      catch { nav.toast('无法使用剪贴板，请选中文字手动复制。'); }
    });
    find('[data-edit]')?.addEventListener('click', () => {
      if (!canLeave()) return;
      editing = !editing;
      panel.innerHTML = decisionPanel(f,editing);
      bindRelated();
      bindDecision(f);
      find('[data-text]')?.focus();
    });
    if (save) {
      const sync = () => { save.disabled = !check.checked || (editing && !input.value.trim()); };
      check.onchange = sync;
      if (input) {
        draftBase = input.value;
        input.oninput = () => { check.checked = false; sync(); };
      }
      save.onclick = () => {
        if (!check.checked || save.disabled) return;
        write('/decisions/'+encodeURIComponent(f.id),'PUT',{
          action:editing?'edit':'accept', text:editing?input.value.trim():'', applicability_confirmed:true
        });
      };
    }
    const mark = action => {
      if (canLeave()) write('/decisions/'+encodeURIComponent(f.id),'PUT',{action});
    };
    if (skip) skip.onclick = () => mark('skip');
    find('[data-issue]')?.addEventListener('click', () => mark('issue'));
  }
  view.innerHTML = '<p class="loading">正在加载合同与复核权限…</p>';
  load({requested:nav.requested, first:true});
  return {canLeave, navigate};
}
