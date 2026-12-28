import { pageUrl, parseAssistantInput } from './config.js';
import { fetchAssistantConfig, fetchCurrentUser } from './expert-api.js';
import { GUIDE_EXPERTS, expertStatus } from './guide-experts.js';
import { recallAssistant } from './session.js';
import { createTutorial } from './tutorial.js';

export function createSetup(enter, back) {
  const el = id => document.getElementById(id);
  const tutorial = createTutorial();
  const dialog = el('caseDialog');
  const video = dialog.querySelector('video');
  const download = dialog.querySelector('a');
  const showCase = el('showCase');
  const showSetup = el('showSetup');
  const advisor = el('advisorGuide').querySelector('video');
  const NID_AT = 19.6; // 顾问版视频里「复制 ID」那一段（秒），重做视频后要跟着改
  let engineer = false;

  function showGuide(configure) {
    showCase.setAttribute('aria-pressed', String(!configure));
    showSetup.setAttribute('aria-pressed', String(configure));
    el('casePanel').hidden = configure;
    el('configPanel').hidden = !configure;
    if (configure) showVersion(engineer);
    else stopGuides();
  }

  function stopGuides() {
    tutorial.stop();
    advisor.pause();
  }

  function showVersion(next) {
    engineer = next;
    stopGuides();
    el('showAdvisor').setAttribute('aria-pressed', String(!engineer));
    el('showEngineer').setAttribute('aria-pressed', String(engineer));
    el('advisorGuide').hidden = engineer;
    el('engineerGuide').hidden = !engineer;
    if (engineer) tutorial.start();
  }

  function seekToNid() {
    if (advisor.readyState) advisor.currentTime = NID_AT;
    else {
      advisor.addEventListener('loadedmetadata', () => { advisor.currentTime = NID_AT; }, { once: true });
      advisor.preload = 'auto';
      advisor.load();
    }
    el('configPanel').scrollIntoView({ block: 'nearest' });
  }

  showCase.onclick = () => showGuide(false);
  el('showAdvisor').onclick = () => showVersion(false);
  el('showEngineer').onclick = () => showVersion(true);
  showSetup.onclick = () => showGuide(true);
  document.querySelectorAll('[data-open-case]').forEach(button => {
    button.onclick = () => {
      dialog.showModal();
      if (!video.src) video.src = download.href;
      video.play().catch(() => { /* 浏览器限制自动播放时，可手动开始 */ });
    };
  });
  dialog.querySelector('button').onclick = () => dialog.close();
  dialog.onclose = () => video.pause();
  video.onerror = () => { dialog.querySelector('[role=alert]').hidden = false; };
  const input = el('inputAssistantNid');
  const remember = el('rememberAssistant');
  const submit = el('connectAssistant');
  const cancel = el('cancelSetup');
  const error = el('switchAssistantError');
  const retry = el('checkAgain');
  let checked, apiBase, revision = 0;

  function display(result) {
    checked = result;
    const config = result?.config;
    const list = el('expertChecks');
    list.replaceChildren();
    let enabled = 0;
    let missing = 0;
    for (const [nid, name] of GUIDE_EXPERTS) {
      const item = document.createElement('li');
      const label = document.createElement('span');
      const badge = document.createElement('small');
      label.textContent = name;
      const status = config ? expertStatus(config, nid) : '';
      badge.textContent = status;
      if (status === '已启用') {
        item.className = 'enabled';
        enabled++;
      } else if (config) item.className = 'missing';
      if (status === '未检测到') missing++;
      item.append(label, badge);
      list.append(item);
    }
    const complete = enabled === GUIDE_EXPERTS.length;
    const importLink = el('importExperts');
    importLink.hidden = !missing;
    if (missing) {
      importLink.href = pageUrl('import.html', config.assistant.nid);
      importLink.textContent = `一键导入 ${missing} 位专家 →`;
    }
    el('checkTitle').textContent = config ? config.assistant.name : '需要添加的专家';
    retry.hidden = !config;
    el('checkInfo').textContent = !config ? '只读取配置，不会修改你的主智能体。'
      : complete ? '三位专家均已启用，可以进入工作台。'
        : missing ? '缺少的专家可以一键导入，也可以先进入工作台。' : '可先进入工作台，补充配置后再重新检查。';
    submit.textContent = !config ? '检查专家配置' : complete ? '进入工作台' : '继续进入';
    error.hidden = true;
  }

  async function check() {
    display(null);
    const nid = parseAssistantInput(input.value);
    const attempt = ++revision;
    try {
      if (!nid) throw new Error('请输入主智能体 NID 或 PDS 主智能体详情链接。');
      input.readOnly = submit.disabled = true;
      submit.textContent = '正在检查…';
      const user = await fetchCurrentUser(apiBase);
      if (attempt !== revision) return;
      const config = await fetchAssistantConfig(apiBase, nid);
      if (attempt !== revision) return;
      display({ config, userNid: user.userNid });
    } catch (err) {
      if (attempt !== revision) return;
      error.hidden = false;
      error.textContent = err.isAuthError ? '请先在本浏览器登录 Polymas（顾问用省区账号），再回来检查。' : err.message;
      submit.textContent = '检查专家配置';
    } finally {
      if (attempt === revision) input.readOnly = submit.disabled = false;
    }
  }

  function close() {
    revision++;
    stopGuides();
  }
  function cancelSetup() {
    if (cancel.hidden) return;
    close();
    back();
  }
  el('switchAssistantForm').onsubmit = event => {
    event.preventDefault();
    if (!checked) return check();
    close();
    enter(checked.config.assistant.nid, checked.userNid, remember.checked);
  };
  el('locateNid').onclick = () => {
    showGuide(true);
    if (engineer) tutorial.showNid();
    else seekToNid();
  };
  input.oninput = () => display(null);
  retry.onclick = check;
  cancel.onclick = cancelSetup;
  return {
    open(base, current, userNid, canReturn) {
      apiBase = base;
      input.value = current || '';
      input.readOnly = submit.disabled = false;
      remember.checked = !current || (userNid && recallAssistant(userNid) === current);
      cancel.hidden = !canReturn;
      display(null);
      showGuide(false);
    },
    escape() { if (!tutorial.shrink()) cancelSetup(); },
  };
}
