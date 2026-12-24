import { api, esc, modal, closeModal, icon, brand } from './shared.js';

const loopback = ['localhost', '127.0.0.1', '[::1]', '::1'].includes(location.hostname);

function field(label, name, type, placeholder, attrs = '') {
  return `<label class="field account-field"><span>${label}</span><input name="${name}" type="${type}" placeholder="${placeholder}" autocomplete="${name === 'password' ? 'current-password' : name === 'email' ? 'email' : 'off'}" ${attrs}></label>`;
}

function illustration() {
  return `<svg class="login-art" viewBox="0 0 620 520" role="img" aria-label="合同条款审阅与证据批注插画" xmlns="http://www.w3.org/2000/svg">
    <defs><linearGradient id="lg-paper" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#e7f4ef"/></linearGradient><filter id="lg-shadow" x="-30%" y="-30%" width="160%" height="170%"><feDropShadow dx="0" dy="18" stdDeviation="16" flood-color="#062d2b" flood-opacity=".28"/></filter></defs>
    <circle cx="342" cy="260" r="200" fill="#b6ead9" opacity=".08"/><circle cx="342" cy="260" r="164" fill="none" stroke="#b6ead9" stroke-opacity=".18" stroke-width="1.5" stroke-dasharray="3 9"/>
    <g transform="rotate(-8 280 260)" filter="url(#lg-shadow)"><rect x="139" y="69" width="287" height="371" rx="22" fill="url(#lg-paper)"/><rect x="169" y="102" width="115" height="8" rx="4" fill="#b3cbc1"/><rect x="169" y="125" width="204" height="5" rx="2.5" fill="#d5e4de"/><rect x="169" y="148" width="227" height="5" rx="2.5" fill="#d5e4de"/><rect x="169" y="171" width="195" height="5" rx="2.5" fill="#d5e4de"/><rect x="169" y="199" width="226" height="73" rx="12" fill="#e2f4ee"/><rect x="183" y="216" width="180" height="5" rx="2.5" fill="#87b5a5"/><rect x="183" y="234" width="194" height="5" rx="2.5" fill="#87b5a5"/><rect x="183" y="252" width="127" height="5" rx="2.5" fill="#87b5a5"/><path d="M184 235h108" stroke="#d07865" stroke-width="3" stroke-linecap="round"/><rect x="169" y="291" width="223" height="5" rx="2.5" fill="#d5e4de"/><rect x="169" y="310" width="204" height="5" rx="2.5" fill="#d5e4de"/><rect x="169" y="329" width="174" height="5" rx="2.5" fill="#d5e4de"/><rect x="169" y="357" width="227" height="58" rx="12" fill="#f0f5f2"/><circle cx="188" cy="376" r="6" fill="#0a7667"/><rect x="202" y="373" width="149" height="5" rx="2.5" fill="#aac4b9"/><rect x="202" y="389" width="165" height="5" rx="2.5" fill="#d0ded8"/></g>
    <g transform="rotate(5 439 202)" filter="url(#lg-shadow)"><rect x="371" y="160" width="175" height="92" rx="16" fill="#fff"/><rect x="389" y="181" width="8" height="48" rx="4" fill="#ef9b83"/><text x="411" y="188" fill="#31534a" font-size="12" font-family="sans-serif" font-weight="700">原文定位</text><rect x="411" y="199" width="112" height="4" rx="2" fill="#bfd1c9"/><rect x="411" y="211" width="91" height="4" rx="2" fill="#bfd1c9"/><path d="M412 229h82" stroke="#0b7868" stroke-width="2" stroke-linecap="round"/></g>
    <g transform="rotate(-5 452 327)" filter="url(#lg-shadow)"><rect x="386" y="292" width="165" height="76" rx="15" fill="#d9f4eb"/><circle cx="406" cy="314" r="9" fill="#0a7667"/><path d="m402 314 3 3 6-7" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><rect x="423" y="311" width="103" height="5" rx="2.5" fill="#6e9f8e"/><rect x="405" y="336" width="112" height="5" rx="2.5" fill="#a8cbbd"/></g>
    <path d="M85 347c27-23 44-27 65-14m-39 84c21-17 39-20 55-14m354-249c20 5 31 16 38 33" fill="none" stroke="#87cbb5" stroke-opacity=".6" stroke-width="2" stroke-linecap="round"/><circle cx="108" cy="333" r="4" fill="#ade5d1"/><circle cx="519" cy="132" r="5" fill="#ade5d1"/><circle cx="476" cy="412" r="3" fill="#ade5d1"/>
  </svg>`;
}

export function showLogin(container, onSession, message = '') {
  let mode = 'login';
  const notice = message ? `<div class="login-alert" role="alert">${icon('shield')}<span>${esc(message)}</span></div>` : '';
  container.innerHTML = `<section class="login-page"><div class="login-visual"><div class="login-brand">${brand()}</div><div class="login-copy"><span class="login-kicker">LEXGUARD · 合同审阅工作台</span><h1>让每一处风险，<br>都有原文与依据。</h1><p>从条款定位到人工确认，把合同审阅过程留在清晰的证据链上。</p></div>${illustration()}<div class="login-foot"><span>${icon('shield')} 安全审阅 · 人工确认 · 有据可查</span><span>契盾 LexGuard</span></div></div><div class="login-form-side"><div class="login-form-wrap"><div class="login-mobile-brand">${brand()}</div><div class="login-heading"><div class="login-eyebrow">欢迎使用契盾</div><h2>${mode === 'login' ? '登录工作台' : '创建你的账号'}</h2><p>${mode === 'login' ? '继续处理合同审阅与团队协作。' : '用邮箱创建账号，开始管理合同审阅。'}</p></div>${notice}<div class="login-tabs" role="tablist"><button type="button" class="${mode === 'login' ? 'active' : ''}" data-mode="login">登录</button><button type="button" class="${mode === 'register' ? 'active' : ''}" data-mode="register">注册</button></div><form class="login-form" novalidate><div class="login-fields"></div><div class="login-error" role="alert" aria-live="polite"></div><button class="btn primary login-submit" type="submit"><span>${icon('arrow')}</span><b>${mode === 'login' ? '登录并继续' : '创建账号'}</b></button></form>${loopback ? `<details class="legacy-login"><summary>本地兼容登录</summary><p>仅用于本机旧版演示环境。</p><form class="legacy-form"><label class="field account-field"><span>旧版访问令牌</span><input name="legacyToken" type="password" autocomplete="off" placeholder="粘贴本地访问令牌"></label><button class="btn ghost" type="submit">使用旧版令牌</button><div class="login-error" role="alert" aria-live="polite"></div></form></details>` : ''}<div class="login-privacy">登录即表示你仅上传获得授权的合同，并在受控环境中进行审阅。</div></div></div></section>`;

  const form = container.querySelector('.login-form');
  const fields = container.querySelector('.login-fields');
  const error = container.querySelector('.login-form .login-error');
  let busy = false;
  function renderFields() {
    fields.innerHTML = mode === 'login'
      ? `${field('邮箱地址', 'email', 'email', 'name@company.com', 'required maxlength="254"')}<div class="password-row">${field('登录密码', 'password', 'password', '输入密码', 'required minlength="10" maxlength="128"')}<button class="password-toggle" type="button" aria-label="显示密码">${icon('eye')}</button></div>`
      : `${field('姓名', 'nickname', 'text', '你的称呼', 'required maxlength="32"')} ${field('邮箱地址', 'email', 'email', 'name@company.com', 'required maxlength="254"')}<div class="code-row">${field('邮箱验证码', 'code', 'text', '6 位验证码', 'required inputmode="numeric" pattern="[0-9]{6}" maxlength="6"')}<button class="btn ghost code-send" type="button">获取验证码</button></div><div class="password-row">${field('设置密码', 'password', 'password', '至少 10 位字符', 'required minlength="10" maxlength="128"')}<button class="password-toggle" type="button" aria-label="显示密码">${icon('eye')}</button></div>`;
    fields.querySelector('.password-toggle')?.addEventListener('click', e => {
      const input = fields.querySelector('[name="password"]');
      input.type = input.type === 'password' ? 'text' : 'password';
      e.currentTarget.setAttribute('aria-label', input.type === 'password' ? '显示密码' : '隐藏密码');
    });
    fields.querySelector('.code-send')?.addEventListener('click', sendCode);
  }
  async function sendCode() {
    const emailInput = fields.querySelector('[name="email"]');
    const button = fields.querySelector('.code-send');
    const email = emailInput.value.trim().toLowerCase();
    error.textContent = '';
    if (!emailInput.checkValidity()) { emailInput.reportValidity(); return; }
    button.disabled = true;
    try {
      const result = await api('/auth/code', { method: 'POST', body: { email, purpose: 'register' } });
      if (loopback && email.endsWith('.test') && result?.dev_code) {
        fields.querySelector('[name="code"]').value = result.dev_code;
        error.textContent = '本机调试验证码已填入，有效期 10 分钟。';
        error.classList.add('success');
      } else {
        error.textContent = '验证码已发送，请检查邮箱。';
        error.classList.add('success');
      }
      let seconds = 60;
      button.textContent = `重新获取 ${seconds}s`;
      const timer = setInterval(() => {
        seconds -= 1;
        if (!container.isConnected || seconds <= 0) { clearInterval(timer); if (container.isConnected) { button.disabled = false; button.textContent = '重新获取验证码'; } }
        else button.textContent = `重新获取 ${seconds}s`;
      }, 1000);
    } catch (e) { error.classList.remove('success'); error.textContent = e.message || '验证码发送失败，请稍后重试。'; button.disabled = false; }
  }
  renderFields();
  container.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => {
    mode = button.dataset.mode;
    container.querySelectorAll('[data-mode]').forEach(tab => { const active = tab.dataset.mode === mode; tab.classList.toggle('active', active); tab.setAttribute('aria-selected', String(active)); });
    container.querySelector('.login-heading h2').textContent = mode === 'login' ? '登录工作台' : '创建你的账号';
    container.querySelector('.login-heading p').textContent = mode === 'login' ? '继续处理合同审阅与团队协作。' : '用邮箱创建账号，开始管理合同审阅。';
    container.querySelector('.login-submit b').textContent = mode === 'login' ? '登录并继续' : '创建账号';
    error.textContent = ''; error.classList.remove('success'); renderFields();
  }));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy) return;
    error.textContent = ''; error.classList.remove('success');
    if (!form.reportValidity()) return;
    const values = Object.fromEntries(new FormData(form));
    busy = true;
    const submit = form.querySelector('.login-submit'); submit.disabled = true; submit.classList.add('loading');
    try {
      const session = mode === 'login'
        ? await api('/auth/login', { method: 'POST', body: { email: values.email.trim().toLowerCase(), password: values.password, device: 'LexGuard Web' } })
        : await api('/auth/register', { method: 'POST', body: { email: values.email.trim().toLowerCase(), password: values.password, nickname: values.nickname.trim(), code: values.code, device: 'LexGuard Web' } });
      onSession(session);
    } catch (e) {
      error.textContent = e.status === 401 ? '邮箱或密码不正确，请检查后重试。' : (e.message || '操作失败，请稍后重试。');
      form.querySelector('[name="password"]').focus();
    } finally { busy = false; submit.disabled = false; submit.classList.remove('loading'); }
  });
  container.querySelector('.legacy-form')?.addEventListener('submit', event => {
    event.preventDefault();
    const token = new FormData(event.currentTarget).get('legacyToken')?.toString().trim();
    const message = event.currentTarget.querySelector('.login-error');
    if (!token) { message.textContent = '请先输入访问令牌。'; return; }
    onSession({ access_token: token, user: { nickname: '本地调试' }, legacy: true });
  });
}

export async function showTeam(onChanged) {
  const dialog = modal('团队与邀请', `<div class="team-modal-content"><p class="muted team-intro">管理团队成员和站内邀请，成员加入后可以协作复核合同。</p><section class="team-inbox"><div class="team-section-title"><span>${icon('mail')} 待处理邀请</span><span class="team-count" data-invite-count>0</span></div><div data-invitations class="team-list"><div class="team-empty">正在读取邀请…</div></div></section><section class="team-create"><div class="team-section-title">${icon('plus')} 创建团队</div><form data-create-form class="team-inline-form"><label class="field account-field"><span>团队名称</span><input name="name" required maxlength="80" placeholder="例如：产品研发团队"></label><button class="btn primary" type="submit">创建团队</button></form><div data-create-error class="team-feedback" role="alert"></div></section><section class="team-directory"><div class="team-section-title">${icon('users')} 我的团队</div><div data-teams class="team-list"><div class="team-empty">正在读取团队…</div></div></section></div>`);
  const list = dialog.querySelector('[data-teams]');
  const inbox = dialog.querySelector('[data-invitations]');
  const feedback = dialog.querySelector('[data-create-error]');
  const pending = dialog.querySelector('[data-invite-count]');
  const createForm = dialog.querySelector('[data-create-form]');
  const createButton = createForm.querySelector('button');
  createButton.disabled = true;
  createForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (createButton.disabled || !createForm.reportValidity()) return;
    createButton.disabled = true;
    feedback.textContent = '';
    try {
      await api('/teams', {method:'POST', body:{name:createForm.elements.namedItem('name').value.trim()}});
      createForm.reset();
      await refresh();
      onChanged?.();
    } catch (e) { feedback.textContent = errorText(e); }
    finally { createButton.disabled = false; }
  });
  let teams = [];
  const errorText = e => e.status === 401 ? '登录状态已失效，请重新登录。' : (e.message || '请求失败，请重试。');
  async function refresh() {
    try {
      const [teamData, inviteData] = await Promise.all([api('/teams'), api('/invitations')]);
      teams = teamData.teams || [];
      const invitations = inviteData.invitations || [];
      pending.textContent = String(invitations.length);
      inbox.innerHTML = invitations.length ? invitations.map(invite => `<article class="team-invite"><div class="team-item-main"><strong>${esc(invite.team_name || '团队邀请')}</strong><span>${esc(invite.inviter_nickname || invite.inviter_id || '团队所有者')} 邀请你担任复核人</span><small>${invite.expires_at ? `有效至 ${esc(new Date(invite.expires_at).toLocaleDateString('zh-CN'))}` : '站内邀请'}</small></div><div class="team-actions"><button class="btn primary" type="button" data-accept="${esc(invite.id)}">接受</button><button class="btn ghost" type="button" data-reject="${esc(invite.id)}">拒绝</button></div></article>`).join('') : '<div class="team-empty">目前没有待处理邀请。</div>';
      list.innerHTML = teams.length ? teams.map(team => `<article class="team-card"><div class="team-card-head"><div><strong>${esc(team.name)}</strong><span class="team-role">${team.role === 'owner' ? '所有者' : '复核人'}</span></div><small>${(team.members || []).length} 位成员</small></div><div class="team-members">${(team.members || []).map(member => `<div class="team-member"><span class="team-avatar">${esc((member.nickname || member.email || '?').slice(0, 1).toUpperCase())}</span><span><b>${esc(member.nickname || member.email)}</b><small>${esc(member.email || '')}</small></span><em>${member.role === 'owner' ? '所有者' : '复核人'}</em></div>`).join('') || '<div class="team-empty">暂无成员</div>'}</div>${team.role === 'owner' && team.pending_invitations?.length ? `<div class="team-pending"><span>等待接受</span>${team.pending_invitations.map(invite => `<div class="team-pending-row"><span>${esc(invite.email)}</span><em>复核人</em></div>`).join('')}</div>` : ''}${team.role === 'owner' ? `<form class="team-invite-form" data-team="${esc(team.id)}"><div class="team-invite-fields"><label class="field account-field"><span>邀请邮箱</span><input name="email" type="email" required maxlength="254" placeholder="member@company.com"></label><input type="hidden" name="role" value="reviewer"><button class="btn primary" type="submit">发送邀请</button></div><div class="team-feedback" role="alert"></div></form>` : ''}</article>`).join('') : '<div class="team-empty team-empty-box">尚未加入团队。创建团队或接受邀请后，成员和复核人会显示在这里。</div>';
      wireTeamForms(); wireInviteActions();
    } catch (e) { list.innerHTML = `<div class="team-error">${esc(errorText(e))}</div>`; inbox.innerHTML = '<div class="team-empty">邀请列表暂时不可用。</div>'; }
  }
  function wireInviteActions() {
    dialog.querySelectorAll('[data-accept],[data-reject]').forEach(button => button.addEventListener('click', async () => {
      button.disabled = true;
      const accept = button.hasAttribute('data-accept');
      try { await api(`/invitations/${encodeURIComponent(button.dataset[accept ? 'accept' : 'reject'])}/${accept ? 'accept' : 'reject'}`, { method: 'POST', body: {} }); await refresh(); onChanged?.(); }
      catch (e) { button.disabled = false; const parent = button.closest('.team-invite'); parent.insertAdjacentHTML('beforeend', `<div class="team-feedback team-error">${esc(errorText(e))}</div>`); }
    }));
  }
  function wireTeamForms() {
    dialog.querySelectorAll('.team-invite-form').forEach(form => form.addEventListener('submit', async event => {
      event.preventDefault(); if (!form.reportValidity()) return;
      const data = Object.fromEntries(new FormData(form)); const button = form.querySelector('button'); const message = form.querySelector('.team-feedback');
      button.disabled = true; message.textContent = '';
      try { await api(`/teams/${encodeURIComponent(form.dataset.team)}/members`, { method: 'POST', body: { email: data.email.trim().toLowerCase(), role: data.role } }); form.reset(); message.textContent = '站内邀请已发出，对方接受后会加入团队。'; message.classList.add('success'); await refresh(); onChanged?.(); }
      catch (e) { message.textContent = errorText(e); message.classList.remove('success'); }
      finally { button.disabled = false; }
    }));
  }
  await refresh();
  createButton.disabled = false;
  return dialog;
}
