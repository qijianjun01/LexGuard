import { api, esc, modal, closeModal, icon, State, publish } from './shared.js';

const maxFileSize = 20 * 1024 * 1024;
const detectedTypes = ['software', 'lease'];

/**
 * Open the two step review import. The first upload inspects the document
 * without creating a task. The contract is uploaded as a task only after the
 * user confirms its review type and perspective.
 */
export function showImport(signal, onCreated, onCancel, conflict) {
  let file = null;
  let contractType = '';
  let perspective = '';
  let mode = 'rules';
  let busy = false;
  let requestId = 0;
  let submitted = false;

  const dialog = modal(
    '导入 DOCX 合同',
    `<div class="im-root">
      <p class="muted im-lead">从原文核对风险，审阅后导出 Word 对照稿。</p>
      <div class="im-stepper" aria-label="导入进度">
        <span class="im-step is-current" data-import-step="1"><i>1</i> 选择与识别</span>
        <span class="im-step-divider" aria-hidden="true"></span>
        <span class="im-step" data-import-step="2"><i>2</i> 确认审查范围</span>
      </div>
      <div data-import-view="select">
        <label class="im-drop" data-import-drop>
          <input type="file" accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document" data-import-file>
          <span class="im-drop-icon">${icon('upload')}</span>
          <strong data-import-filename>选择 DOCX 合同</strong>
          <small>可拖入文件，最大 20 MB</small>
        </label>
        <div class="im-options">
          <div class="im-section-label">识别与审查模式</div>
          <label class="im-mode" data-mode-option="rules">
            <input type="radio" name="im-mode" value="rules" checked>
            <span class="im-mode-copy"><strong>规则审查</strong><small>本地规则与法源核验</small></span>
            <span class="im-radio" aria-hidden="true"></span>
          </label>
          <label class="im-mode" data-mode-option="dual">
            <input type="radio" name="im-mode" value="dual">
            <span class="im-mode-copy"><strong>模型辅助</strong><small>双路模型审查，可能产生费用</small></span>
            <span class="im-radio" aria-hidden="true"></span>
          </label>
        </div>
        <label class="im-consent"><input type="checkbox" data-import-consent><span>我已确认有权处理和上传这份合同。</span></label>
        <p class="im-privacy">点击识别后，DOCX 会上传到当前服务端。服务端会先脱敏。规则模式不调用外部模型。模型辅助模式可能产生费用。</p>
        <div class="im-error" role="alert" aria-live="polite" hidden></div>
        <div class="dialog-actions im-actions">
          <button class="btn primary" type="button" data-import-detect disabled>${icon('arrow')} 上传并识别</button>
        </div>
      </div>
      <div data-import-view="confirm" hidden></div>
    </div>`,
  );

  const root = dialog?.querySelector('.im-root');
  if (!root || !dialog.open) return;

  const selectView = root.querySelector('[data-import-view="select"]');
  const confirmView = root.querySelector('[data-import-view="confirm"]');
  const fileInput = root.querySelector('[data-import-file]');
  const drop = root.querySelector('[data-import-drop]');
  const fileName = root.querySelector('[data-import-filename]');
  const consent = root.querySelector('[data-import-consent]');
  const detectButton = root.querySelector('[data-import-detect]');
  const stepOne = root.querySelector('[data-import-step="1"]');
  const stepTwo = root.querySelector('[data-import-step="2"]');

  function setBusy(value) {
    busy = value;
    root.classList.toggle('is-busy', value);
    selectView.querySelectorAll('input').forEach(control => { control.disabled = value; });
    detectButton.disabled = value || !file?.size || !/\.docx$/i.test(file.name) || file.size > maxFileSize || !consent.checked;
    selectView.querySelectorAll('button, input, select').forEach((control) => {
      if (control !== detectButton) control.disabled = value;
    });
    if (confirmView.isConnected) {
      confirmView.querySelectorAll('button, input, select').forEach((control) => {
        control.disabled = value || submitted ||
          (control.hasAttribute('data-import-type') && detectedTypes.includes(State.detection?.contract_type)) ||
          (control.hasAttribute('data-import-perspective') && contractType !== 'lease');
      });
      const create = confirmView.querySelector('[data-import-create]');
      if (create) create.disabled = value || submitted || !selectionReady();
    }
  }

  function showError(message) {
    const errorBox = (confirmView.hidden ? selectView : confirmView).querySelector('.im-error');
    errorBox.hidden = !message;
    errorBox.textContent = message;
  }

  function importState(result, detection = null) {
    publish({
      route:'import', product_stage:result.product_stage, resume_target:result.resume_target, detection,
      ...(result.status && {status:result.status})
    }, signal);
  }

  function selectionReady() {
    if (!detectedTypes.includes(contractType) || !perspective) return false;
    if (contractType === 'software') return perspective === 'developer';
    return perspective === 'tenant' || perspective === 'landlord';
  }

  function setFile(next) {
    if (busy) return;
    file = next instanceof File ? next : null;
    consent.checked = false;
    fileInput.value = '';
    importState({product_stage:'import', resume_target:'import'});
    contractType = '';
    perspective = '';
    drop.classList.toggle('has-file', Boolean(file));
    drop.classList.toggle('is-invalid', Boolean(file) && (!file.size || file.size > maxFileSize));
    fileName.textContent = file && file.size > maxFileSize
      ? `${file.name} · 超过 20 MB`
      : file && !file.size
        ? `${file.name} · 文件为空`
        : file?.name || '选择 DOCX 合同';
    if (file && file.size > maxFileSize) {
      showError('文件超过 20 MB 上限，请选择较小的 DOCX。');
    } else if (file && !file.size) {
      showError('文件为空，请检查文件后重新选择。');
    } else if (file && !/\.docx$/i.test(file.name)) {
      showError('只支持 .docx 文件。旧版 .doc 或其他格式无法导入。');
    } else {
      showError('');
    }
    if (confirmView.isConnected) {
      confirmView.hidden = true;
      selectView.hidden = false;
      stepOne.classList.add('is-current');
      stepTwo.classList.remove('is-current');
    }
    setBusy(false);
  }

  function detectionMessage() {
    const {detection} = State;
    if (detection?.contract_type === 'unsupported') {
      return `<div class="im-state is-blocked">
        <span class="im-state-icon">${icon('alert')}</span>
        <div><strong>暂不支持这类合同的专项审查</strong><p>${esc(detection.label || '当前文件未匹配可用审查范围')}。请核对合同内容，或重新选择 DOCX 文件。</p></div>
      </div>`;
    }
    if (detection?.contract_type === 'unknown') {
      return `<div class="im-state is-pending">
        <span class="im-state-icon">${icon('alert')}</span>
        <div><strong>需要你手动选择合同类型</strong><p>${esc(detection.reason || '系统无法可靠判断合同类型。请结合文件内容确认。')}</p></div>
      </div>`;
    }
    return `<div class="im-state is-ready">
      <span class="im-state-icon">${icon('check')}</span>
      <div><strong>文件识别完成</strong><p>${esc(detection?.reason || '请核对合同类型和你的审查身份。')}</p></div>
    </div>`;
  }

  function renderConfirm() {
    const {detection} = State;
    if (!dialog.open || !detection) return;
    const unsupported = detection.contract_type === 'unsupported';
    const autoType = detectedTypes.includes(detection.contract_type);
    contractType = autoType ? detection.contract_type : '';
    perspective = contractType === 'software' ? 'developer' : '';
    const typeSelect = `<label class="field im-field">
      <span>合同类型 <em>${autoType ? '请核对识别结果' : '请选择'}</em></span>
      <select data-import-type ${autoType || unsupported ? 'disabled' : ''} aria-label="合同类型">
        <option value="">选择合同类型</option>
        <option value="software" ${contractType === 'software' ? 'selected' : ''}>软件开发合同</option>
        <option value="lease" ${contractType === 'lease' ? 'selected' : ''}>房屋租赁合同</option>
      </select>
    </label>`;
    confirmView.innerHTML = `
      ${detectionMessage()}
      ${unsupported ? '' : `<div class="im-select-grid">
        ${typeSelect}
        <label class="field im-field">
          <span>你的审查身份 <em data-import-perspective-hint></em></span>
          <select data-import-perspective aria-label="你的审查身份">
            <option value="">请先选择合同类型</option>
          </select>
        </label>
      </div>
      <div class="im-scope" data-import-scope></div>
      <div class="im-summary"><span>${icon('doc')}</span><div><strong>${esc(file.name)}</strong><small>${formatSize(file.size)} · ${mode === 'dual' ? '模型辅助' : '规则审查'}</small></div></div>`}
      <div class="im-error" role="alert" aria-live="polite" hidden></div>
      <div class="dialog-actions im-actions">
        <button class="btn ghost" type="button" data-import-back>${icon('back')} 返回修改</button>
        ${unsupported
          ? '<button class="btn primary" type="button" data-import-reselect>' + icon('upload') + ' 重新选择文件</button>'
          : '<button class="btn primary" type="button" data-import-create disabled>' + icon('check') + ' 确认并开始审查</button>'}
      </div>`;

    stepOne.classList.remove('is-current');
    stepTwo.classList.add('is-current');
    selectView.hidden = true;
    confirmView.hidden = false;

    const typeControl = confirmView.querySelector('[data-import-type]');
    const roleControl = confirmView.querySelector('[data-import-perspective]');
    const roleHint = confirmView.querySelector('[data-import-perspective-hint]');
    const scope = confirmView.querySelector('[data-import-scope]');

    function updateRoleOptions() {
      if (!typeControl || !roleControl) return;
      contractType = typeControl.value;
      if (contractType === 'software') {
        perspective = 'developer';
        roleHint.textContent = '软件开发方';
        roleControl.innerHTML = '<option value="developer" selected>软件开发方</option>';
        roleControl.disabled = true;
        scope.innerHTML = `<span class="im-scope-mark">${icon('shield')}</span><div><strong>本次审查范围</strong><p>验收、回款、违约责任和知识产权</p></div>`;
      } else if (contractType === 'lease') {
        roleHint.textContent = '请选择';
        roleControl.innerHTML = '<option value="">选择审查身份</option><option value="tenant">承租人</option><option value="landlord">出租人</option>';
        roleControl.disabled = false;
        roleControl.value = perspective === 'tenant' || perspective === 'landlord' ? perspective : '';
        scope.innerHTML = `<span class="im-scope-mark">${icon('shield')}</span><div><strong>本次审查范围</strong><p>租金、押金、违约责任、交付维修和租期</p></div>`;
      } else {
        roleHint.textContent = '请先选择合同类型';
        roleControl.innerHTML = '<option value="">请先选择合同类型</option>';
        roleControl.disabled = true;
        scope.innerHTML = '';
      }
      if (roleControl.value) perspective = roleControl.value;
      else if (contractType !== 'software') perspective = '';
      setBusy(false);
    }

    typeControl?.addEventListener('change', () => {
      perspective = '';
      updateRoleOptions();
    });
    roleControl?.addEventListener('change', () => {
      perspective = roleControl.value;
      setBusy(false);
    });
    confirmView.querySelector('[data-import-back]')?.addEventListener('click', () => {
      if (busy) return;
      confirmView.hidden = true;
      selectView.hidden = false;
      stepTwo.classList.remove('is-current');
      stepOne.classList.add('is-current');
      showError('');
    });
    confirmView.querySelector('[data-import-reselect]')?.addEventListener('click', () => {
      if (busy) return;
      confirmView.hidden = true;
      selectView.hidden = false;
      stepTwo.classList.remove('is-current');
      stepOne.classList.add('is-current');
      setFile(null);
      fileInput.click();
    });
    confirmView.querySelector('[data-import-create]')?.addEventListener('click', createTask);
    updateRoleOptions();
  }

  function formatSize(size) {
    if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`;
    return `${(size / 1024 / 1024).toFixed(1)} MB`;
  }

  async function detect() {
    if (busy || !file || !file.size || file.size > maxFileSize || !consent.checked) return;
    if (!/\.docx$/i.test(file.name)) {
      showError('请选择 .docx 文件。暂不支持旧版 .doc 或其他格式。');
      return;
    }
    const chosenFile = file;
    const operation = ++requestId;
    showError('');
    setBusy(true);
    detectButton.innerHTML = `${icon('refresh')} 正在识别`;
    const body = new FormData();
    body.append('file', chosenFile, chosenFile.name);
    try {
      const result = await api(`/contracts/detect?mode=${encodeURIComponent(mode)}`, {
        method: 'POST',
        body, signal,
      });
      if (!dialog.open || operation !== requestId || file !== chosenFile) return;
      importState(result, result);
      renderConfirm();
    } catch (error) {
      if (!dialog.open || operation !== requestId || file !== chosenFile || signal.aborted) return;
      if (error.status === 409) return conflict(error);
      if (error.payload?.product_stage === 'import') importState(error.payload);
      showError(error?.message || '识别失败，请检查文件后重试。');
    } finally {
      if (dialog.open && operation === requestId) {
        setBusy(false);
        detectButton.innerHTML = `${icon('arrow')} 上传并识别`;
      }
    }
  }

  async function createTask() {
    const {detection} = State;
    if (busy || submitted || !dialog.open || !file || !detection || detection.contract_type === 'unsupported' || !selectionReady()) return;
    const chosenFile = file;
    const operation = ++requestId;
    const button = confirmView.querySelector('[data-import-create]');
    showError('');
    setBusy(true);
    button.innerHTML = `${icon('refresh')} 正在创建审查任务`;
    const body = new FormData();
    body.append('file', chosenFile, chosenFile.name);
    const params = new URLSearchParams({
      mode,
      contract_type: contractType,
      perspective,
    });
    try {
      const task = await api(`/tasks?${params}`, { method: 'POST', body, signal });
      if (!dialog.open || operation !== requestId || file !== chosenFile) return;
      if (!task?.id) throw new Error('服务器没有返回审查任务编号。请返回合同列表检查任务状态。');
      submitted = true;
      requestId += 1;
      if (dialog.open) closeModal();
      onCreated(task.id);
    } catch (error) {
      if (!dialog.open || operation !== requestId || file !== chosenFile || signal.aborted) return;
      if (error.status === 409) return conflict(error);
      if (error.payload?.product_stage === 'import') importState(error.payload, detection);
      const status = Number(error?.status || 0);
      const uncertain = !status || status >= 500;
      submitted = uncertain;
      showError(uncertain
        ? '上传结果尚未确认，任务可能已经创建。请返回合同列表刷新后再决定是否重试，以免重复上传。'
        : error?.message || '无法创建审查任务，请检查合同后重试。');
    } finally {
      if (dialog.open && operation === requestId) {
        setBusy(false);
        const nextButton = confirmView.querySelector('[data-import-create]');
        if (nextButton) nextButton.innerHTML = `${icon('check')} 确认并开始审查`;
      }
    }
  }

  fileInput.addEventListener('change', () => setFile(fileInput.files?.[0] || null));
  drop.addEventListener('dragover', (event) => {
    event.preventDefault();
    if (!busy) drop.classList.add('is-dragging');
  });
  drop.addEventListener('dragleave', (event) => {
    if (!drop.contains(event.relatedTarget)) drop.classList.remove('is-dragging');
  });
  drop.addEventListener('drop', (event) => {
    event.preventDefault();
    drop.classList.remove('is-dragging');
    if (busy) return;
    const dropped = event.dataTransfer?.files?.[0];
    if (dropped) setFile(dropped);
  });
  consent.addEventListener('change', () => {
    setBusy(busy);
  });
  root.querySelectorAll('input[name="im-mode"]').forEach((radio) => {
    radio.addEventListener('change', () => {
      if (!radio.checked || busy) return;
      mode = radio.value;
      importState({product_stage:'import', resume_target:'import'});
      root.querySelectorAll('[data-mode-option]').forEach((option) => {
        option.classList.toggle('is-selected', option.dataset.modeOption === mode);
      });
    });
  });
  detectButton.addEventListener('click', detect);
  dialog.addEventListener('close', () => {
    requestId += 1;
    if (!signal.aborted) onCancel();
  }, { once: true });

  root.querySelector('[data-mode-option="rules"]')?.classList.add('is-selected');
  setBusy(false);
}
