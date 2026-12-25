import {api, setSession, restoreSession, esc, icon, brand, modal, closeModal, State, publish, resetWorkspace} from './shared.js';
import {showLogin, showTeam} from './account.js';
import {showImport} from './import.js';
import {openReview} from './review.js';

const app = document.querySelector('#app');
const notice = document.querySelector('#notice');
let toastTimer;
function toast(text) {
  clearTimeout(toastTimer);
  notice.textContent = text;
  notice.hidden = false;
  toastTimer = setTimeout(() => { notice.hidden = true; }, 4800);
}

const statusNames = {queued:'排队中', processing:'审查中', review:'复核阶段', confirmed:'已确认', failed:'审查失败'};
const perspectives = {developer:'软件开发方', landlord:'出租人', tenant:'承租人'};
const todoNames = {
  review:'继续复核', assignment:'指派给我',
};

function date(value) {
  return new Date(value).toLocaleDateString('zh-CN', {year:'numeric',month:'2-digit',day:'2-digit'});
}

function row(item, todo, title) {
  const titleText = title || `${item.contract_type === 'lease' ? '房屋租赁合同' : '软件开发合同'} · ${item.id.slice(0,8)}`;
  const state = todo ? todoNames[item.kind] || '待我处理' : statusNames[item.status];
  const risks = item.risks;
  const ready = ['review','confirmed'].includes(item.status);
  let detail = '';
  if (todo) detail = item.kind === 'assignment' ? esc(item.title) : '—';
  else if (!ready) detail = '—';
  else if (item.risk_incomplete) detail = '需人工核对';
  else if (!risks?.total) detail = '本次未检出';
  else detail = `<span class="risk-count">${risks.total} 项</span>${risks.high ? `<span class="high-count">高风险 ${risks.high}</span>` : ''}`;
  return `<div class="contract-row">
    <button class="contract-link" data-open="${esc(item.id)}" data-finding="${esc(item.finding_id)}">
      <span class="title-cell"><span class="doc-icon">${icon('doc')}</span>
        <span><strong>${esc(titleText)}</strong><small>${perspectives[item.perspective] || (item.contract_type === 'lease' ? '房屋租赁' : '软件开发')} · ${esc(item.id.slice(0,8))}</small></span>
      </span>
      <span><span class="badge ${todo ? 'review' : esc(item.status)}">${esc(state)}</span></span>
      <span class="detail-cell">${detail}</span>
      <span class="row-date">${date(item.created_at)}</span>
      <span class="enter">${icon('arrow')}</span>
    </button>
    ${!todo && item.can_delete ? `<button type="button" class="btn ghost square remove" data-remove="${esc(item.id)}" aria-label="删除 ${esc(titleText)}">${icon('trash')}</button>` : ''}
  </div>`;
}

function emptyHome(todo, filtered) {
  const title = filtered ? '未找到匹配的合同' : todo ? '当前没有待办' : '导入第一份合同';
  const copy = filtered ? '试试其他合同名，或清除筛选条件。' : todo ? '如需查看已提交或已确认的合同，请打开全部合同。' : '上传 DOCX，逐条核对原文与修改建议，确认后下载 Word 对照稿。';
  return `<div class="empty-home">
    <svg width="154" height="128" viewBox="0 0 154 128" fill="none" aria-hidden="true">
      <ellipse cx="76" cy="116" rx="64" ry="7" fill="#e9f2ee"/>
      <g transform="rotate(-11 75 70)"><rect x="27" y="15" width="74" height="93" rx="5" fill="#c7e5dc" stroke="#90b9ad"/></g>
      <path d="M52 7h49l19 20v80q0 6-6 6H52q-6 0-6-6V13q0-6 6-6Z" fill="#fcfffe" stroke="#80aea3" stroke-width="1.5"/>
      <path d="M101 7v20h19" fill="#d7ede6" stroke="#80aea3"/>
      <path d="M60 31h26" stroke="#046e5e" stroke-width="4"/><path d="M60 45h45M60 70h43M60 82h28M60 95h18" stroke="#a6c7bf" stroke-width="2.4"/>
      <path d="M57 57h49" stroke="#ffe1a1" stroke-width="10"/><path d="M60 57h42" stroke="#836836" stroke-width="2"/>
      <circle cx="117" cy="91" r="21" fill="#006b5d"/><path d="m107 91 7 7 13-15" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
    <h2>${title}</h2><p>${copy}</p>
    ${todo || filtered ? '<button class="btn" data-clear>查看全部合同</button>' : '<button class="btn primary" data-import>选择 DOCX 文件</button>'}
  </div>`;
}

let sessionScope;
function login(message = '') {
  sessionScope?.abort();
  resetWorkspace();
  history.replaceState(null, '', '#home');
  setSession(null);
  notice.hidden = true;
  document.title = '契盾 LexGuard · 合同审查';
  showLogin(app, start, message);
}
window.addEventListener('session-expired', () => login('登录已失效，请重新登录后继续复核。'));

function start(session, restored = false) {
  sessionScope?.abort();
  sessionScope = new AbortController();
  setSession(session);
  const {user, legacy} = session;
  let todo = false, offset = 0, query = '', status = '', generation = 0;
  let currentReview, signal, listRequest;
  let signingOut = false;
  app.innerHTML = `<header class="topbar"><div class="top-inner">
    <button class="home-logo" aria-label="返回合同首页">${brand()}</button>
    <nav class="stage-trail" aria-label="审查流程"></nav>
    <div class="top-tools">
      ${legacy ? '' : `<button class="btn ghost" data-team>${icon('users')}团队与邀请<span id="invites" hidden></span></button>`}
      <div class="who"><b>${esc(user.nickname.slice(0,1))}</b><span>${esc(user.nickname)}</span></div>
      <button class="btn ghost square" data-logout aria-label="退出登录" title="退出登录">${icon('logout')}</button>
    </div></div></header>
    <section id="view"></section>`;
  const view = app.querySelector('#view');
  const valid = id => id === generation && view.isConnected && !signal.aborted;
  const canLeave = () => !currentReview || currentReview.canLeave();
  const team = () => showTeam(() => {
    if (view.isConnected && State.route === 'home') loadHome();
  }).catch(e => { if (view.isConnected) toast(e.message); });

  function address(stage, taskId, replace = false) {
    const hash = '#' + stage + (taskId ? '/' + taskId : '');
    const method = replace || location.hash === hash ? 'replaceState' : 'pushState';
    history[method]({userId:user.id, taskId, stage}, '', hash);
  }

  function clear(stage, id = null) {
    generation++;
    currentReview = null;
    signal = resetWorkspace(stage, id);
    notice.hidden = true;
    view.inert = false;
    view.removeAttribute('aria-busy');
    view.replaceChildren();
  }

  function conflict(error) {
    const id = State.task_id;
    const message = error.message + '。将重新读取完整状态，请核对后再操作。';
    if (id) open(id, '', null, true, message);
    else { home(true); window.alert(message); toast(message); }
  }

  function open(id, finding = '', requested = null, replace = false, message = '') {
    if (!view.isConnected || signingOut) return;
    clear(null, id);
    if (message) window.alert(message);
    const seq = generation;
    currentReview = openReview(view, id, finding, {
      toast, home, signal, conflict, valid:() => valid(seq), requested, message,
      importFile:() => home(false, true),
      address:(stage, normalize = false) => {
        address(stage, id, replace || normalize);
        replace = false;
      }
    });
  }

  function navigate(fresh = false) {
    if (signingOut) return;
    if (!canLeave()) {
      address(State.route, State.task_id, true);
      return;
    }
    const match = /^#(import|audit|review|unresolved|confirm|export)\/([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})$/i.exec(location.hash);
    if (history.state?.userId && history.state.userId !== user.id) return home(true);
    if (!match) return home(true, location.hash === '#import');
    const [, stage, id] = match;
    if (currentReview && State.task_id === id && State.version) {
      currentReview.navigate(stage, true);
    } else {
      // F5 and home always resume from the server. Back/forward can revisit a valid view.
      open(id.toLowerCase(), '', fresh ? null : stage, true);
    }
  }
  window.addEventListener('popstate', () => navigate(), {signal:sessionScope.signal});

  app.querySelector('.home-logo').onclick = () => home();
  app.querySelector('[data-team]')?.addEventListener('click', team);
  app.querySelector('[data-logout]').onclick = async e => {
    if (!canLeave()) return;
    const button = e.currentTarget;
    button.disabled = true;
    signingOut = true;
    clear('home');
    view.inert = true;
    try {
      if (!legacy) await api('/auth/logout', {method:'POST', body:{}});
    } catch (error) {
      if (!view.isConnected) return;
      if (error.status !== 401) {
        button.disabled = view.inert = false;
        signingOut = false;
        home(true);
        toast('未能确认会话已撤销，请检查网络后重试退出。');
        return;
      }
    }
    if (view.isConnected) login();
  };

  function home(replace = false, importing = false) {
    // Browser navigation checks the draft before accepting the history entry.
    if (!view.isConnected || signingOut || (!replace && !canLeave())) return;
    const stage = importing ? 'import' : 'home';
    clear(stage);
    address(stage, null, replace);
    document.title = '合同首页 · 契盾 LexGuard';
    view.innerHTML = `<section class="library">
      <div class="library-heading"><div><h1>我的合同</h1><p>查找已导入的合同，或从待办继续上次的复核。</p></div>
      <button type="button" class="btn primary" data-import>${icon('plus')}导入合同</button></div>
      <div class="library-panel">
        <div class="toolbar">
          <nav class="library-tabs" aria-label="合同范围">
            <button data-tab="todo">待我处理 <span></span></button>
            <button data-tab="all">全部合同 <span></span></button>
          </nav>
          <form class="library-filters">
            <label class="search">${icon('search')}<input type="search" placeholder="搜索合同名或文件名" aria-label="搜索合同" maxlength="160" value="${esc(query)}"></label>
            <select aria-label="合同状态"><option value="">全部状态</option>${Object.entries(statusNames).map(([key,name])=>`<option value="${key}">${name}</option>`).join('')}</select>
            <button class="btn" type="submit">查询</button>
          </form>
          <button class="btn ghost square" data-refresh title="刷新列表" aria-label="刷新列表">${icon('refresh')}</button>
        </div>
        <div id="results"></div>
      </div>
    </section>`;
    const form = view.querySelector('form');
    form.querySelector('select').value = status;
    form.onsubmit = e => {
      e.preventDefault();
      query = form.querySelector('input').value.trim();
      status = form.querySelector('select').value;
      offset = 0;
      loadHome();
    };
    form.querySelector('select').onchange = () => form.requestSubmit();
    form.querySelector('input').onsearch = () => {
      if (query && !form.querySelector('input').value) form.requestSubmit();
    };
    view.querySelectorAll('[data-tab]').forEach(btn => btn.onclick = () => {
      todo = btn.dataset.tab === 'todo';
      offset = 0;
      loadHome();
    });
    view.querySelector('[data-refresh]').onclick = loadHome;
    view.querySelector('[data-import]').onclick = () => home(false, true);
    if (importing) {
      showImport(signal, id => open(id, '', null, true), () => home(true), conflict);
    } else loadHome();
  }

  async function loadHome() {
    if (State.route !== 'home' || signingOut) return;
    listRequest?.abort();
    listRequest = new AbortController();
    const options = {signal:AbortSignal.any([signal, listRequest.signal])};
    const seq = ++generation;
    const target = view.querySelector('#results');
    const filtered = !todo && !!(query || status);
    const limit = todo ? 40 : 12;
    view.querySelector('.library-filters').hidden = todo;
    view.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-pressed', String((b.dataset.tab === 'todo') === todo)));
    target.innerHTML = '<p class="loading" role="status">正在读取合同…</p>';
    const params = new URLSearchParams({offset:todo ? 0 : offset,limit:todo ? 40 : limit});
    if (!todo && query) params.set('q',query);
    if (!todo && status) params.set('status',status);
    try {
      const [listing, todos, invites] = await Promise.all([
        api(`/contracts?${params}`, options), api(`/tasks/todos?offset=${todo ? offset : 0}`, options),
        legacy ? null : api('/invitations', options),
      ]);
      if (!valid(seq)) return;
      publish({route:'home', product_stage:listing.product_stage, resume_target:listing.resume_target,
        contracts:listing, tasks:todos}, signal);
      const {contracts, tasks} = State;
      const count = invites?.invitations.length;
      if (!legacy) {
        const el = app.querySelector('#invites');
        el.hidden = !count;
        el.textContent = count || '';
      }
      view.querySelector('[data-tab=todo] span').textContent = (todo ? offset : 0) + tasks.length + (tasks.length === 40 ? '+' : '');
      view.querySelector('[data-tab=all] span').textContent = contracts.total_after_filters;
      const items = todo ? tasks : contracts.items;
      if (!items.length && offset) { offset = 0; return loadHome(); }
      const names = new Map(contracts.items.map(t => [t.id,t.title]));
      const more = todo ? tasks.length === 40 : contracts.next_offset != null;
      target.innerHTML = items.length ? `
        <div class="column-labels"><span>合同名称</span><span>${todo ? '待办' : '状态'}</span><span>${todo ? '指定条款' : '审查结果'}</span><span>导入时间</span><span></span></div>
        ${items.map(t => row(t, todo, names.get(t.id))).join('')}
        ${offset || more ? `<div class="pager"><button class="btn" data-page="-1" ${!offset?'disabled':''}>上一页</button><span>第 ${offset/limit + 1} 页</span><button class="btn" data-page="1" ${more?'':'disabled'}>下一页</button></div>` : ''}
        ` : emptyHome(todo, filtered);
      target.querySelectorAll('[data-open]').forEach(b => b.onclick = () => open(b.dataset.open,b.dataset.finding));
      target.querySelectorAll('[data-page]').forEach(b => b.onclick = () => { offset += limit * Number(b.dataset.page); loadHome(); });
      target.querySelectorAll('[data-remove]').forEach(b => b.onclick = () => {
        const item = items.find(v => v.id === b.dataset.remove);
        const el = modal('删除合同', `<p>将删除「${esc(item.title)}」及其关联数据，此操作无法撤销。</p>
          <p class="error-text" role="alert"></p><div class="dialog-actions"><button class="btn">取消</button><button class="btn danger">确认删除</button></div>`);
        el.querySelector('.dialog-actions button').onclick = closeModal;
        el.querySelector('.danger').onclick = async e => {
          e.currentTarget.disabled = true;
          try {
            const {results} = await api('/contracts/batch',{signal,method:'POST',body:{action:'delete',items:[{task_id:item.id,version:item.version}]}});
            if (!results[0].success) throw new Error(results[0].error);
            if (el.open) closeModal();
            if (valid(seq)) loadHome();
          } catch (error) {
            if (valid(seq) && error.status === 409) return conflict(error);
            if (el.open) el.querySelector('.error-text').textContent = error.message;
          }
        };
      });
      target.querySelector('[data-import]')?.addEventListener('click', () => home(false, true));
      target.querySelector('[data-clear]')?.addEventListener('click', () => {
        todo = false; offset = 0; query = status = ''; home();
      });
    } catch (e) {
      if (!valid(seq)) return;
      target.innerHTML = `<div class="loading" role="alert">${esc(e.message)} <button class="btn">重新加载</button></div>`;
      target.querySelector('button').onclick = loadHome;
    }
  }
  if (restored) navigate(true);
  else home(true);
}
restoreSession().then(session => start(session, true), error => {
  login(error.status === 401 ? '' : '自动恢复登录失败，请检查网络后刷新页面或重新登录。');
});
