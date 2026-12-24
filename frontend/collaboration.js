import { esc, modal, closeModal, icon, pending, issues } from './shared.js';

const actionLabels = {
  accept: '采纳建议',
  edit: '采用编辑稿',
  skip: '跳过',
};

function taskFindings(task) {
  return Array.isArray(task?.findings) ? task.findings.filter(Boolean) : [];
}

function decisions(task) {
  return task?.decisions && typeof task.decisions === 'object' ? task.decisions : {};
}

function isOwner(collab) {
  return collab?.my_role === 'owner';
}

function canWrite(task, collab) {
  return sameRevision(task, collab) && task?.status === 'review' &&
    task.mapping_available !== false;
}

function sameRevision(task, collab) {
  return Boolean(task && collab && collab.version === task.version &&
    collab.decision_version === task.decision_version);
}

function allDecided(task) {
  const draft = decisions(task);
  return taskFindings(task).every(finding => Object.hasOwn(draft, finding.id));
}

function assignmentComplete(task, collab) {
  const rows = Array.isArray(collab?.assignments) ? collab.assignments : [];
  return rows.filter(row => row.version === task.version).every(row => row.status === 'approved');
}

function nextFinding(task, collab) {
  const draft = decisions(task);
  const assigned = new Map(
    (Array.isArray(collab?.assignments) ? collab.assignments : [])
      .filter(row => row.version === task.version)
      .map(row => [row.finding_id, row]),
  );
  const reviewer = collab?.my_role === 'reviewer';
  return taskFindings(task).find(finding => {
    const row = assigned.get(finding.id);
    if (reviewer) {
      if (row?.assignee !== collab.my_id) return false;
      return !Object.hasOwn(draft, finding.id) || row.status !== 'approved';
    }
    return !Object.hasOwn(draft, finding.id) || (row && row.status !== 'approved');
  });
}

function statusMarkup(task, collab) {
  const role = collab?.my_role === 'reviewer' ? '复核人' : '合同所有者';
  const state = task?.status === 'confirmed' ? '已确认' : '协作复核中';
  const mapWarning = task?.mapping_available === false ? ' · 需恢复脱敏映射' : '';
  return `<span class="collaboration-status">${esc(`${state} · ${role}${mapWarning}`)}</span>`;
}

function button(label, action, kind = 'ghost', disabled = false) {
  return `<button class="btn ${kind}" data-collaboration-action="${action}"${disabled ? ' disabled' : ''}>${label}</button>`;
}

function previewMarkup(task) {
  const draft = decisions(task);
  const findings = taskFindings(task);
  const unresolved = findings.filter(finding => pending(task, finding));
  const summaryIssues = issues(task);
  const changes = findings.filter(finding => !pending(task, finding)).map(finding => {
    const decision = draft[finding.id];
    if (!decision) return `<li><b>${esc(finding.anchor || finding.title || '未定位条款')}</b><span>尚未处理</span></li>`;
    const text = decision.action === 'edit' ? decision.text : finding.suggestion;
    return `<li><b>${esc(finding.anchor || finding.title || '未定位条款')}</b><span>${esc(actionLabels[decision.action] || '已处理')}</span><p>${esc(text)}</p></li>`;
  }).join('');
  const unresolvedList = unresolved.length
    ? `<ul>${unresolved.map(finding => `<li>${esc(finding.anchor || finding.title || '未定位条款')} · ${esc([draft[finding.id]?.issue,...(finding.issues || [])].filter(Boolean).join('；') || '依据待核实')}</li>`).join('')}</ul>`
    : '';
  const issueList = summaryIssues.length
    ? `<ul>${summaryIssues.map(item => `<li>${esc(item)}</li>`).join('')}</ul>`
    : '';
  return `
    <p>确认后会锁定本版决定。未决事项保留原文，不作为正式修订。</p>
    <details open><summary>拟纳入修订 ${findings.length-unresolved.length} 项</summary><ul class="collaboration-preview-list">${changes}</ul></details>
    <details open><summary>未决事项 ${unresolved.length+summaryIssues.length} 项</summary>${unresolvedList}${issueList}</details>
    ${task.mapping_available === false ? '<div class="warning">脱敏映射缺失，当前不能确认或导出。</div>' : ''}
  `;
}

function confirmTask(task, collab, ops) {
  const canConfirm = isOwner(collab) && canWrite(task, collab) &&
    allDecided(task) && assignmentComplete(task, collab);
  if (!canConfirm) return;
  const dialog = modal('确认复核结果', `
    ${previewMarkup(task)}
    <div class="dialog-actions">${button('确认并锁定', 'confirm-task', 'primary')}${button('返回', 'cancel')}</div>
  `);
  dialog.querySelector('[data-collaboration-action="cancel"]')?.addEventListener('click', closeModal);
  dialog.querySelector('[data-collaboration-action="confirm-task"]')?.addEventListener('click', async () => {
    closeModal();
    await ops.write('/confirm', 'POST', {});
  });
}

function bindActions(container, task, collab, ops) {
  container.querySelectorAll('[data-collaboration-action]').forEach(element => {
    const action = element.dataset.collaborationAction;
    if (action === 'confirm') element.addEventListener('click', () => confirmTask(task, collab, ops));
    if (action === 'export') element.addEventListener('click', () => ops.download());
    if (action === 'continue') element.addEventListener('click', () => {
      const finding = nextFinding(task, collab);
      if (finding) ops.jump(finding.id);
    });
    if (action === 'team') element.addEventListener('click', () => ops.team());
  });
}

export function renderActions(container, task, collab, ops) {
  if (!container) return;
  if (!task) {
    container.replaceChildren();
    return;
  }

  const actions = [];
  const role = collab?.my_role;
  const writable = canWrite(task, collab);
  const incomplete = task.status === 'review' && (role === 'reviewer'
    ? Boolean(nextFinding(task, collab))
    : role === 'owner' && (!allDecided(task) || !assignmentComplete(task, collab)));

  if (task.status === 'confirmed') {
    if (isOwner(collab) && sameRevision(task, collab) && task.mapping_available !== false) {
      actions.push(button(`${icon('download')} 导出对照稿`, 'export', 'primary'));
    }
  } else if (task.status === 'review' && writable) {
    if (isOwner(collab) && !incomplete) {
      actions.push(button(`${icon('check')} 预览并确认`, 'confirm', 'primary'));
    } else if (incomplete) {
      actions.push(button(`${icon('arrow')} 继续复核`, 'continue', 'primary'));
    }
  }

  container.innerHTML = `<div class="collaboration-toolbar">${statusMarkup(task, collab)}<div class="collaboration-actions">${actions.slice(0, 2).join('')}</div></div>`;
  bindActions(container, task, collab, ops);
}
