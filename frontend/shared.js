export const esc = v => String(v ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));

const symbols = {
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

export function pending(task, f) {
  const d = task.decisions?.[f.id];
  return !f.verified || !f.citation || !!f.issues?.length || d?.action === 'skip' || !!d?.issue;
}

export function issues(task) {
  return [...(task.warnings || []), ...(task.missing_attachments || []).map(v => `缺失附件：${v}`),
          ...(task.metrics?.errors || [])];
}

// Credentials are kept only in this page. A refresh replaces both tokens together.
let session = null;
export function setSession(value) { session = value; }

async function request(path, options, token) {
  const {method = 'GET', body, blob = false} = options;
  const headers = {};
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
      signal:controller.signal, credentials:'omit'});
    if (!r.ok) {
      const message = await r.json().then(x => x.detail).catch(() => '');
      throw Object.assign(new Error(typeof message === 'string' && message || `请求未完成（${r.status}）`), {status:r.status});
    }
    if (r.status === 204) return null;
    return blob ? await r.blob() : await r.json();
  } catch (e) {
    if (e.status) throw e;
    throw Object.assign(new Error('连接中断或服务超时，请先刷新状态再继续。'), {status:0});
  } finally {
    clearTimeout(timeout);
  }
}

export async function api(path, options = {}) {
  const active = session;
  const token = active?.access_token;
  try {
    let value;
    try {
      value = await request(path, options, token);
    } catch (e) {
      if (e.status !== 401 || !active?.refresh_token || session !== active) throw e;
      // A concurrent request can finish rotating the token before this 401 arrives.
      if (token === active.access_token) {
        active.rotating ??= request('/auth/refresh', {
          method:'POST', body:{refresh_token:active.refresh_token}
        }).then(next => Object.assign(active, next)).finally(() => { active.rotating = null; });
        await active.rotating;
      }
      if (session !== active) throw e;
      value = await request(path, options, active.access_token);
    }
    if (session !== active) throw new Error('登录状态已改变');
    return value;
  } catch (e) {
    if (active && session === active && e.status === 401) {
      setSession(null);
      window.dispatchEvent(new Event('session-expired'));
    }
    throw e;
  }
}
