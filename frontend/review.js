import {api, esc, modal, closeModal, icon, pending, issues, watchProgress} from './shared.js';
import {renderActions} from './collaboration.js';

const levels = {high:'高风险', medium:'中风险', low:'低风险'};
const categories = {commercial:'商业风险', legal:'法律风险', optimization:'优化建议'};
const domains = {acceptance:'验收', payment:'回款', liability:'违约责任', ip:'知识产权',
  rent:'租金', deposit:'押金', lease_liability:'违约责任', housing:'房屋交付', privacy:'隐私', lease_term:'租期与退租'};
const roles = {owner:'所有者', reviewer:'复核人'};
const profiles = {developer:'软件开发方', tenant:'承租人', landlord:'出租人'};
const steps = {queued:'等待处理', scanning:'扫描合同条款', analyzing:'分析条款风险', verifying:'核验原文与依据'};

function decisionLabel(task, item) {
  const d = task.decisions[item.id];
  if (d?.action === 'skip') return '已跳过 · 未决';
  if (d?.issue) return '修改待核实';
  if (pending(task, item)) return '待核实';
  return d ? (d.action === 'edit' ? '已编辑' : '已采纳') : '未处理';
}

function citation(c) {
  if (!c) return '<p class="warning">缺少可核验的法源，暂不能采纳。</p>';
  const link = /^https:\/\/[^\s]+$/i.test(c.url)
    ? `<a href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">查看法源原文 ↗</a>` : '';
  return `<details class="law">
    <summary>${esc(c.law)} · ${esc(c.article)}</summary>
    <blockquote>${esc(c.quote)}</blockquote><p>版本 ${esc(c.version)} · ${esc(c.effective)} 生效${c.expires ? ' · '+esc(c.expires)+' 失效' : ''}</p>
    <p>${esc(c.applicability)}</p>${link}</details>`;
}

function clauseText(text, evidence) {
  const i = evidence ? text.indexOf(evidence) : -1;
  if (i < 0) return esc(text);
  return esc(text.slice(0,i)) + '<mark>' + esc(evidence) + '</mark>' + esc(text.slice(i+evidence.length));
}

function source(task, f) {
  const byClause = new Map();
  for (const item of task.findings) {
    if (!byClause.has(item.clause_id)) byClause.set(item.clause_id, item.id);
  }
  const linked = new Set(f?.related_clause_ids || []);
  return `<section class="source-column">
    <div class="panel-label"><h2>${icon('doc')}合同原文</h2><span>${task.clauses.length} 处定位</span></div>
    <div class="paper" aria-label="合同原文">
      ${task.clauses.map(c => {
        const active = c.id === f?.clause_id;
        const riskId = byClause.get(c.id);
        return `<div class="clause ${active?'focus-clause':linked.has(c.id)?'related':''}">
          <div class="anchor">${esc(c.anchor)}${linked.has(c.id) ? ' · 关联条款' : ''}</div>
          ${riskId ? `<button data-clause="${esc(riskId)}" title="查看此处风险">${clauseText(c.text,active ? f.evidence : '')}</button>` : `<p>${esc(c.text)}</p>`}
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

function decisionPanel(task, collab, f, editing) {
  if (!f) return `<div class="no-findings">请人工核对合同条款与审查提示。未检出风险不代表合同安全。</div>`;
  const d = task.decisions[f.id];
  const text = d?.action === 'edit' ? d.text : f.suggestion;
  const writable = canDecide(task, collab, f);
  const located = task.clauses.some(c => c.id === f.clause_id && f.evidence?.trim() && c.text.includes(f.evidence));
  const verified = f.verified && !f.issues?.length && f.citation && located;
  const related = task.clauses.filter(c => f.related_clause_ids?.includes(c.id));
  return `<div class="decision-panel">
    <div class="decision-body">
      <div class="decision-kicker"><span class="risk-label ${esc(f.severity)}">${levels[f.severity] || '需复核'}</span>
        ${categories[f.risk_type] || '风险性质待核实'} · ${domains[f.domain] || '其他'}</div>
      <h2>${esc(f.title)}</h2>
      <p class="reason">${esc(f.reason)}</p>
      ${!verified ? `<p class="warning">${esc(f.issues?.join('、') || (!located ? '未能定位原文' : '依据待核实'))}。仅可跳过并列入未决事项。</p>` : ''}
      ${related.length ? `<div class="related-links">关联原文 ${related.map(c=>`<button data-related="${esc(c.id)}">${esc(c.anchor)}</button>`).join('')}</div>` : ''}
      ${citation(f.citation)}
      <section class="suggestion">
        <div class="suggestion-head"><h3>${editing ? '编辑修订文本' : d?.action === 'edit'?'已保存的修改':'修订建议'}</h3>
          ${writable && verified ? `<button data-edit>${icon('edit')}${editing ? '取消编辑' : '编辑建议'}</button>` : ''}</div>
        ${editing ? `<textarea data-text aria-label="修订文本" maxlength="4000" rows="6">${esc(text)}</textarea><small>保存时重新核对依据，未通过的修改列入未决事项。</small>` : `<p>${esc(text || '暂无建议')}</p>`}
      </section>
      ${d?.issue ? `<p class="warning">${esc(d.issue)}，保留原文并列入未决事项。</p>` : ''}
      ${f.message ? `<details class="message"><summary>沟通话术</summary><p>${esc(f.message)}</p><button class="btn ghost" data-copy>${icon('copy')}复制话术</button></details>` : ''}
    </div>
    <div class="decision-controls">
      ${writable ? `${verified ? `<label class="verify"><input type="checkbox" data-checked>我已核对引文、版本及法律适用性</label>` : ''}
        <div class="decision-buttons">${verified ? `<button class="btn primary" data-save disabled>${icon('check')}${editing ? '保存修改' : d?.action==='edit'?'采纳原建议':'采纳建议'}</button>` : ''}
        <button class="btn" data-skip>跳过此条</button></div>` :
        `<span class="muted">${task.status === 'confirmed'?'已确认，本版决定已锁定。':!task.mapping_available?'原文映射缺失，暂停复核。':'仅能复核指派给你的条款。'}</span>`}
    </div>
  </div>`;
}

export function openReview(view, id, initialFinding, nav) {
  const path = '/tasks/' + encodeURIComponent(id);
  let task, collab, selected = initialFinding, filter = 'all', editing = false, busy = false;
  let draftBase = '', blocked = false;
  const find = s => view.querySelector(s);
  const version = () => ({version:task.version, decision_version:task.decision_version});
  const dirty = () => editing && find('[data-text]')?.value !== draftBase;
  const canLeave = () => !busy && (!dirty() || confirm('当前修改未保存，确定放弃吗？'));
  const beforeUnload = e => { if (nav.valid() && dirty()) { e.preventDefault(); e.returnValue = ''; } };
  let stream;
  const cancelStream = () => stream?.abort();
  const resumeStream = () => {
    if (nav.valid() && stream?.signal.aborted && !blocked && !busy &&
        ['queued','processing'].includes(task?.status)) load();
  };
  window.addEventListener('beforeunload', beforeUnload);
  window.addEventListener('pagehide', cancelStream);
  window.addEventListener('pageshow', resumeStream);
  const cleanup = new MutationObserver(() => {
    if (nav.valid()) return;
    cancelStream();
    window.removeEventListener('beforeunload',beforeUnload);
    window.removeEventListener('pagehide',cancelStream);
    window.removeEventListener('pageshow',resumeStream);
    cleanup.disconnect();
  });
  cleanup.observe(document.querySelector('#app'),{childList:true,subtree:true});

  function lock(value) {
    busy = value;
    view.inert = value;
    view.setAttribute('aria-busy',String(value));
  }
  function jump(fid, keepFilter = false) {
    if (!canLeave()) return;
    selected = fid;
    if (!keepFilter) filter = 'all';
    editing = false;
    render();
  }
  function stop(message) {
    blocked = true;
    view.innerHTML = `<div class="task-state" role="alert"><h2>请先同步合同状态</h2><p>${esc(message)}</p>
      <div><button class="btn" data-home>返回合同</button><button class="btn primary" data-reload>重新查询</button></div></div>`;
    bindNav();
  }
  function bindNav() {
    find('[data-home]').onclick = () => nav.home();
    find('[data-reload]').onclick = () => { if (canLeave()) load(); };
    find('[data-retry]')?.addEventListener('click', () => write('/retry','POST',{}));
    find('[data-restore]')?.addEventListener('click', () => write('/restore','POST',{}));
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
    if (nav.valid() && !signal.aborted) await load(false, observedVersion);
  }
  async function load(afterDecision = false, observedVersion = null) {
    if (!nav.valid()) return;
    cancelStream();
    lock(true);
    editing = false;
    try {
      const [latest, rights] = await Promise.all([api(path),api(path + '/collaboration')]);
      if (!nav.valid()) return;
      if (latest.version !== rights.version || latest.decision_version !== rights.decision_version || !roles[rights.my_role]) {
        stop('合同版本或权限发生变化，请重新查询。');
        return;
      }
      task = latest;
      collab = rights;
      blocked = false;
      if (afterDecision) {
        const next = task.findings.find(f => !task.decisions[f.id] && canDecide(task,collab,f));
        if (next) selected = next.id;
        filter = 'all';
      }
      render();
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

  async function write(suffix, method, body) {
    const deciding = suffix.startsWith('/decisions/');
    if (!nav.valid() || busy || blocked || (!deciding && !canLeave())) return false;
    lock(true);
    closeModal();
    try {
      const response = await api(path + suffix, {method,body:{...body,...version()}});
      if (!nav.valid()) return false;
      await load(deciding);
      if (!nav.valid() || blocked) return false;
      if (deciding) nav.toast(response.decision?.issue ? `已记入未决事项 · ${response.decision.issue}` : '复核决定已保存');
      if (suffix === '/confirm') nav.toast('本版已确认。' + response.export_notice);
      return true;
    } catch (e) {
      if (!nav.valid()) return false;
      if ([400,422].includes(e.status)) nav.toast(e.message);
      else if (e.status === 409) {
        await load();
        if (nav.valid()) nav.toast(e.message + '。已重新查询，请核对后再操作。');
      } else stop(e.message);
      return false;
    } finally {
      if (nav.valid()) lock(false);
    }
  }

  function download() {
    if (!nav.valid() || busy || blocked || collab.my_role !== 'owner' || task.status !== 'confirmed' || !task.mapping_available) return;
    if (!task.unresolved_count) return saveReport();
    const snapshot = task;
    const dialog = modal('导出对照稿 · 含未决事项', `
      <p>以下 ${task.unresolved_count} 项保留原文，并列入未决事项汇总表。</p>
      <ul>${task.unresolved_items.map(item => `<li>${esc(item.anchor)} · ${esc(item.title)} ·
        ${esc(item.unresolved_label)}<p>${esc(item.message)}</p></li>`).join('')}</ul>
      <div class="dialog-actions"><button class="btn" data-cancel-export>取消</button>
        <button class="btn primary" data-confirm-export>确认导出</button></div>`);
    dialog.querySelector('[data-cancel-export]').onclick = closeModal;
    dialog.querySelector('[data-confirm-export]').onclick = () => {
      closeModal();
      if (snapshot === task) saveReport();
    };
  }

  async function saveReport() {
    if (!nav.valid() || busy || blocked || collab.my_role !== 'owner' || task.status !== 'confirmed' || !task.mapping_available) return;
    lock(true);
    try {
      const {task_id, contract_version} = task;
      const body = {...version(), task_id, contract_version,
        idempotency_key:`comparison:${task_id}:${task.version}:${task.decision_version}`};
      const blob = await api(path + '/export', {method:'POST',body,blob:true});
      if (!nav.valid()) return;
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = `${task.title || '合同'}-修订对照稿.docx`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch (e) {
      if (!nav.valid()) return;
      if (e.status === 409) {
        window.alert(e.message + '。将重新读取合同状态，请核对后再导出。');
        await load();
      } else stop(e.message);
    } finally {
      if (nav.valid()) lock(false);
    }
  }

  function render() {
    const owner = collab.my_role === 'owner';
    const processing = ['queued','processing'].includes(task.status);
    const failed = task.status === 'failed';
    const findings = task.findings || [];
    const done = findings.filter(f => task.decisions[f.id]).length;
    const warnings = issues(task);
    const unresolved = findings.filter(f => pending(task,f));
    const totalPending = task.unresolved_count;
    const filterRows = {
      all:findings, todo:findings.filter(f=>!task.decisions[f.id]), pending:unresolved,
      high:findings.filter(f=>f.severity==='high'), medium:findings.filter(f=>f.severity==='medium'), low:findings.filter(f=>f.severity==='low'),
    };
    const visible = filterRows[filter];
    const f = visible.find(item => item.id === selected) || visible.find(item=>!task.decisions[item.id]) || visible[0];
    selected = f?.id;
    const retryable = owner && (failed || Boolean(task.metrics?.errors?.length)) && !Object.keys(task.decisions || {}).length;
    view.innerHTML = `<article class="review-page">
      <header class="task-heading">
        <button class="btn square" data-home aria-label="返回合同列表">${icon('back')}</button>
        <div class="task-title"><h1>${esc(task.title || '合同审查')}</h1>
          <p>${profiles[task.perspective] || '合同审查'} · ${roles[collab.my_role]} · ${task.mode==='rules'?'仅规则预检':'模型审查'}</p>
        </div>
        <button class="btn ghost square" data-reload aria-label="刷新合同状态" title="刷新合同状态">${icon('refresh')}</button>
        <div class="task-actions"></div>
      </header>
      ${processing || failed ? `<section class="task-state" role="status">
          ${failed ? icon('alert') : '<span class="spinner"></span>'}
          <h2>${failed ? '审查未完成' : steps[task.step] || '正在审查合同'}</h2>
          <p>${failed ? '可重试本次任务，或检查文件后重新导入。' : '完成后将自动打开复核页，也可以稍后从合同首页继续。'}</p>
          ${failed ? `<div>${retryable ? '<button class="btn primary" data-retry>重试审查</button>':''}<button class="btn" data-reimport>重新导入</button></div>` : ''}
        </section>` : `
        ${!task.mapping_available ? `<div class="warning">脱敏映射缺失，无法确认或导出。${owner ? '<button class="btn" data-restore>恢复原文映射</button>' : '请联系合同所有者恢复。'}</div>` : ''}
        ${warnings.length ? `<details class="warning" open><summary>审查提示 · ${warnings.length} 项将列入未决事项</summary>
          ${warnings.map(s=>`<div>${esc(s)}</div>`).join('')}${retryable ? '<button class="btn" data-retry>重试失败项</button>':''}</details>` : ''}
        <div class="review-grid">
          <section class="risk-column">
            <div class="panel-label"><h2>风险清单</h2><span>已处理 <b data-processed>${done} / ${findings.length}</b></span></div>
            <progress value="${done}" max="${findings.length || 1}" aria-label="复核进度"></progress>
            <div class="risk-filters">
              <select aria-label="筛选审查项">
                ${Object.entries({all:'全部审查项',todo:'未处理',pending:'未决风险',...levels}).map(([k,v]) => `<option value="${k}" ${filter===k?'selected':''}>${v} (${filterRows[k].length})</option>`).join('')}
              </select><button class="pending-filter" data-pending>未决 ${totalPending}</button>
            </div>
            <div class="risk-list">${visible.map(item=>`<button data-risk="${esc(item.id)}" aria-pressed="${f===item}">
              <span class="risk-top"><span class="risk-label ${esc(item.severity)}">${levels[item.severity] || '风险'}</span><span>${esc(item.anchor)}</span></span>
              <strong>${esc(item.title)}</strong><small>${decisionLabel(task,item)}</small></button>`).join('') ||
              `<p class="no-findings">${findings.length?'没有符合条件的审查项。':'当前模式未检出风险，请人工核对原文。'}</p>`}</div>
          </section>
          ${source(task,f)}
          <section class="decision-column">${decisionPanel(task,collab,f,editing)}</section>
        </div>`}
    </article>`;
    bindNav();
    if (processing || failed) return;
    renderActions(find('.task-actions'),task,collab,{legacy:nav.legacy,team:nav.team,write,download,jump});
    const picker = find('.risk-filters select');
    picker.onchange = () => {
      if (!canLeave()) { picker.value=filter; return; }
      filter = picker.value;
      editing = false;
      render();
    };
    find('[data-pending]').onclick = () => {
      picker.value = filter === 'pending' ? 'all' : 'pending';
      picker.onchange();
      const tip = find('details.warning');
      if (tip) tip.open = true;
    };
    view.querySelectorAll('[data-risk]').forEach(b=> b.onclick = () => jump(b.dataset.risk,true));
    view.querySelectorAll('[data-clause]').forEach(b=> b.onclick = () => jump(b.dataset.clause));
    const center = (el, parent) => {
      if (!el) return;
      const scroller = find(parent);
      scroller.scrollTop += el.getBoundingClientRect().top - scroller.getBoundingClientRect().top - scroller.clientHeight / 3;
    };
    center(find('.focus-clause'),'.paper');
    center(find('[data-risk][aria-pressed=true]'),'.risk-list');
    if (f) bindDecision(f);
  }

  function bindDecision(f) {
    const panel = find('.decision-column');
    const input = find('[data-text]');
    const check = find('[data-checked]');
    const save = find('[data-save]');
    const skip = find('[data-skip]');
    view.querySelectorAll('[data-related]').forEach(btn=> btn.onclick = () => {
      const pos = task.clauses.findIndex(c=>c.id===btn.dataset.related);
      find('.paper').children[pos]?.scrollIntoView({block:'center'});
    });
    find('[data-copy]')?.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(f.message); nav.toast('沟通话术已复制'); }
      catch { nav.toast('无法使用剪贴板，请选中文字手动复制。'); }
    });
    find('[data-edit]')?.addEventListener('click', () => {
      if (!canLeave()) return;
      editing = !editing;
      panel.innerHTML = decisionPanel(task,collab,f,editing);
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
    if (skip) skip.onclick = () => {
      if (canLeave()) write('/decisions/'+encodeURIComponent(f.id),'PUT',{action:'skip'});
    };
  }
  view.innerHTML = '<p class="loading">正在加载合同与复核权限…</p>';
  load();
  return {canLeave, cancelStream, resumeStream};
}
