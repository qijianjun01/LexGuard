export const esc = v => String(v ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));

const symbols = {
  spark: 'M10 3c1.2 6.5 2.5 8 8 9-5.5 1-6.8 2.5-8 9-1.2-6.5-2.5-8-8-9 5.5-1 6.8-2.5 8-9ZM19 2v6m-3-3h6m-2 11v4m-2-2h4',
  scale: 'M12 3v17M6 21h12M3 7l9-2 9 2M5 7l-4 8a5 5 0 0 0 8 0L5 7m14 0-4 8a5 5 0 0 0 8 0L19 7M1 15h8m6 0h8',
  flag: 'M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0',
  filter: 'M3 6h4m4 0h10M3 18h10m4 0h4M9 4a2 2 0 1 0 0 4 2 2 0 1 0 0-4M15 16a2 2 0 1 0 0 4 2 2 0 1 0 0-4',
  skip: 'M5 5l10 7-10 7zM19 5v14',
  pin: 'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  checkDoc: 'M5 2h9l5 5v15H5ZM14 2v6h5M8 14l3 3 5-6',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5m0-9v.6',
  plus: 'M5 12h14M12 5v14', x: 'M6 6l12 12M6 18 18 6',
  arrow: 'M4 12h16m-7-7 7 7-7 7', back: 'M20 12H4m7-7-7 7 7 7',
  check: 'M4 12l5 5L20 6', chevron: 'M6 9l6 6 6-6',
  doc: 'M5 2h9l5 5v15H5ZM14 2v6h5M8 12h8M8 16h6',
  shield: 'M12 2 3 5v6c0 5.2 4 9 9 11 5-2 9-5.8 9-11V5ZM8 12l3 3 5-6',
  users: 'M3 21v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M16 3.5a4 4 0 0 1 0 7.3M18 14a5 5 0 0 1 4 5v2',
  mail: 'M2 5h20v14H2ZM2 6l10 7L22 6',
  eye: 'M2 12Q12 -3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  refresh: 'M20 10A8 8 0 0 0 6 6L3 9m0-6v6h6m-5 5a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  download: 'M12 3v13m-5-5 5 5 5-5M3 16v5h18v-5',
  upload: 'M12 16V3m-5 5 5-5 5 5M3 16v5h18v-5',
  send: 'M3 3l19 9-19 9 3-9ZM6 12h15', more: 'M5 12h.5M12 12h.5M19 12h.5',
  alert: 'M12 3 2 20h20ZM12 9v4m0 3v.4', search: 'M17 17l5 5M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  logout: 'M10 4H4v16h6M9 12h12m-4-4 4 4-4 4',
  edit: 'M4 16 17 3l4 4L8 20l-5 1ZM14 6l4 4', copy: 'M9 9h12v12H9ZM15 5V3H3v12h2',
  list: 'M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1',
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7',
};

export function icon(name) {
  return `<svg class="icon" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="${name==='more'?3.4:1.75}" stroke-linecap="round" stroke-linejoin="round"><path d="${symbols[name] || symbols.doc}"/></svg>`;
}

export function brand() {
  return `<span class="brand">${icon('shield')}契盾 <span>LexGuard</span></span>`;
}

let activeDialog;
export function closeModal() {
  activeDialog?.close();
  activeDialog?.remove();
  activeDialog = null;
}

export function modal(title, html) {
  closeModal();
  const el = document.createElement('dialog');
  activeDialog = el;
  el.setAttribute('aria-labelledby', 'modal-title');
  el.innerHTML = `<div class="dialog-head"><h2 id="modal-title">${esc(title)}</h2>
    <button type="button" class="btn ghost square" aria-label="关闭">${icon('x')}</button></div>
    <div class="dialog-content">${html}</div>`;
  el.querySelector('button').onclick = closeModal;
  el.addEventListener('close', () => {
    if (activeDialog === el) activeDialog = null;
    el.remove();
  }, {once:true});
  document.body.append(el);
  el.showModal();
  return el;
}

// Compatibility projections for the isolated collaboration module only.
const unresolvedFlag = (_, finding) => finding.is_unresolved;
export function documentNotes(task) {
  return task.unresolved_items.filter(item => !item.finding_id)
    .map(item => `${item.anchor} · ${item.unresolved_label} · ${item.message}`);
}
export {unresolvedFlag as pending, documentNotes as issues};

const empty = {
  task_id:null, contract_version:null, version:null, decision_version:null,
  product_stage:'home', resume_target:'home', exported:false, is_unresolved:false,
  unresolved_reason:null, unresolved_label:null, unresolved_items:Object.freeze([]),
  unresolved_count:0, collaboration:null, route:'home', selected_finding_id:null, selected_clause_id:null
};
export let State = Object.freeze(empty);
let lifetime = new AbortController();
let intent = null;

// Replace, never merge two task revisions. ES module consumers see the same live binding.
export function publish(snapshot, signal) {
  if (signal.aborted) return;
  State = Object.freeze({...empty, ...snapshot});
  window.dispatchEvent(new CustomEvent('lexguard:state', {detail:State}));
}

export function resetWorkspace(route = 'home', taskId = null) {
  lifetime.abort();
  lifetime = new AbortController();
  intent = null;
  closeModal();
  publish({route, task_id:taskId, product_stage:route, resume_target:route}, lifetime.signal);
  return lifetime.signal;
}

export function allowedRoute(snapshot, requested) {
  const target = snapshot.resume_target;
  if (['review','unresolved','confirm','export'].includes(target) &&
      ['review','unresolved','confirm'].includes(requested)) return requested;
  return target;
}

export async function readWorkspace(id, signal) {
  const path = '/tasks/' + encodeURIComponent(id);
  const [snapshot, rights] = await Promise.all([
    api(path, {signal}), api(path + '/collaboration', {signal})
  ]);
  if (snapshot.task_id !== id || rights.task_id !== id || !snapshot.version ||
      snapshot.version !== rights.version || snapshot.decision_version !== rights.decision_version ||
      !['owner','reviewer'].includes(rights.my_role)) {
    throw new Error('合同版本或权限发生变化，请重新查询。');
  }
  return {...snapshot, collaboration:rights};
}

export async function workspaceWrite(suffix, method, data, signal) {
  const {task_id, contract_version, version, decision_version} = State;
  const body = {...data, task_id, contract_version, version, decision_version};
  const signature = JSON.stringify([suffix, method, body]);
  // Only an uncertain delivery of this exact intent can reuse a key.
  if (intent?.signature !== signature) intent = {signature, key:crypto.randomUUID()};
  body.idempotency_key = intent.key;
  try {
    const value = await api('/tasks/' + encodeURIComponent(task_id) + suffix, {
      method, body, signal, blob:suffix === '/export'
    });
    if (!signal.aborted) intent = null;
    return value;
  } catch (error) {
    if (!signal.aborted && error.status >= 400 && error.status < 500) intent = null;
    throw error;
  }
}

// Only short-lived access tokens enter JS. The browser rotates the HttpOnly cookie.
let session = null;
export function setSession(value) { session = value; }

const tabs = typeof BroadcastChannel === 'function' ? new BroadcastChannel('lexguard-auth') : null;
function expire(active) {
  if (!active || session !== active) return;
  setSession(null);
  window.dispatchEvent(new Event('session-expired'));
}
tabs?.addEventListener('message', ({data}) => {
  if (!session?.session_id || data?.session_id !== session.session_id) return;
  if (data.type === 'logout') expire(session);
  if (data.type === 'refresh') session.access_token = data.access_token;
});

function authLock(action) {
  return navigator.locks ? navigator.locks.request('lexguard-auth', action) : action();
}

async function request(path, options, token) {
  const {method = 'GET', body, blob = false, stream, signal, web, sessionId} = options;
  const headers = {};
  if (web) headers['X-LexGuard-Web'] = '1';
  if (sessionId) headers['X-LexGuard-Session'] = sessionId;
  if (stream) headers.Accept = 'text/event-stream';
  if (token) headers.Authorization = `Bearer ${token}`;
  let data = body;
  if (body !== undefined && !(body instanceof FormData)) {
    data = JSON.stringify(body);
    headers['Content-Type'] = 'application/json';
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), body instanceof FormData || blob ? 120000 : 30000);
  try {
    const r = await fetch(path, {method, headers, body:data, redirect:'error', cache:'no-store',
      signal:signal ? AbortSignal.any([signal,controller.signal]) : controller.signal,
      credentials:web ? 'same-origin' : 'omit'});
    if (!r.ok) {
      const payload = await r.json().catch(() => null);
      const message = typeof payload?.detail === 'string' && payload.detail || `请求未完成（${r.status}）`;
      throw Object.assign(new Error(message), {status:r.status, payload});
    }
    if (stream) return r;
    if (r.status === 204) return null;
    return blob ? await r.blob() : await r.json();
  } catch (e) {
    if (e.status || signal?.aborted) throw e;
    throw Object.assign(new Error('连接中断或服务超时，请先刷新状态再继续。'), {status:0});
  } finally {
    clearTimeout(timeout);
  }
}

function rotate(active, token) {
  return authLock(async () => {
    // A sibling tab may have rotated while this page was waiting for the lock.
    if (active !== session || active?.access_token !== token) return;
    const refresh = () => request('/auth/refresh', {
      method:'POST', web:true, sessionId:active?.session_id
    });
    let next;
    try {
      next = await refresh();
    } catch (e) {
      if (e.status !== 401 || navigator.locks) throw e;
      // Without Web Locks, allow a concurrent Set-Cookie response to arrive once.
      await new Promise(resolve => setTimeout(resolve, 250));
      if (active !== session || active?.access_token !== token) return;
      next = await refresh();
    }
    if (active !== session) return;
    if (active) Object.assign(active, next);
    tabs?.postMessage({type:'refresh', session_id:next.session_id, access_token:next.access_token});
    return next;
  });
}

export function restoreSession() {
  return rotate(null);
}

export async function api(path, options = {}) {
  const active = session;
  if (['/auth/login','/auth/register','/auth/logout'].includes(path)) {
    return authLock(async () => {
      if (active !== session) throw new Error('登录状态已改变');
      const value = await request(path, {...options, web:true, sessionId:active?.session_id});
      if (path === '/auth/logout') tabs?.postMessage({type:'logout', session_id:active.session_id});
      return value;
    });
  }
  for (let attempt = 0; ; attempt++) {
    const token = active?.access_token;
    try {
      const value = await request(path, options, token);
      if (session !== active) throw new Error('登录状态已改变');
      return value;
    } catch (e) {
      if (e.status !== 401 || !active || session !== active || options.signal?.aborted) throw e;
      if (!active.session_id) { expire(active); throw e; }
      if (attempt >= 2) throw e;
      if (token === active.access_token) {
        active.rotating ??= rotate(active, token).finally(() => { active.rotating = null; });
        try {
          await active.rotating;
        } catch (error) {
          if (error.status === 401 && token === active.access_token) expire(active);
          throw error;
        }
      }
      if (session !== active || options.signal?.aborted) throw e;
    }
  }
}

async function readProgress(path, task, signal, onProgress) {
  const connection = new AbortController();
  const combined = AbortSignal.any([signal, connection.signal]);
  let idle;
  try {
    const response = await api(path + '/events', {stream:true, signal:combined});
    if (!response.headers.get('content-type')?.startsWith('text/event-stream')) {
      throw new Error('进度响应格式错误');
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = '';
    while (!combined.aborted) {
      // The server sends progress every second. A stalled connection must also recover.
      idle = setTimeout(() => connection.abort(), 15000);
      const {done, value} = await reader.read();
      clearTimeout(idle);
      if (done) throw new Error('进度连接提前结束');
      buffer += value;
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop();
      if (buffer.length > 65536) throw new Error('进度信息超长');
      for (const frame of frames) {
        const lines = frame.split(/\r?\n/);
        const data = lines.filter(s => s.startsWith('data:')).map(s => s.slice(5)).join('\n');
        if (!data) continue;
        const event = JSON.parse(data);
        if (event.task_id !== task.task_id || !event.version ||
            !['progress','completed','failed'].includes(event.event)) {
          throw new Error('进度信息无效');
        }
        if (event.event !== 'progress' || event.version !== task.version) return;
        onProgress(event);
      }
    }
  } finally {
    clearTimeout(idle);
    connection.abort();
  }
}

// Always finish with one persisted snapshot, even if all three connections failed.
export async function watchProgress(path, task, signal, onProgress) {
  for (const delay of [0, 400, 1200]) {
    if (delay) await new Promise(resolve => {
      const timer = setTimeout(resolve, delay);
      signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, {once:true});
    });
    if (signal.aborted) return;
    try {
      await readProgress(path, task, signal, onProgress);
      return;
    } catch (error) {
      if (signal.aborted || [401,403,404].includes(error.status)) break;
    }
  }
}
