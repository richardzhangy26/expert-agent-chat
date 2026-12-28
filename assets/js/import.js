import { pageUrl, parseAssistantInput, sanitizeApiBase } from './config.js';
import { addExperts, fetchAssistantConfig, fetchCurrentUser, fetchOwnAgents } from './expert-api.js';
import { GUIDE_EXPERTS, expertStatus, ownsAssistant } from './guide-experts.js';
import { recallAssistant, rememberAssistant } from './session.js';

const el = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const api = sanitizeApiBase(params.get('apiBase'));
const nids = experts => experts.map(item => item.nid).join();
let checked = null; // 最近一次检查结果，写入前会重新核对
let busy = false;

function notice(text, error = false) {
  el('status').classList.toggle('error', error);
  el('status').textContent = text;
}
function update() {
  el('host').readOnly = busy;
  for (const id of ['check', 'recheck', 'override']) el(id).disabled = busy;
  el('import').disabled = busy || (!checked?.owned && !el('override').checked);
}
function warn(text, canOverride = false) {
  el('guard').hidden = false;
  el('guardText').textContent = text;
  el('overrideLine').hidden = !canOverride;
}
const switchAccount = ({ realName }) =>
  `这个助教不在当前账号（${realName}）名下，请先登录这个 V5 小管家所在的账号（顾问没有 V5 权限时用省区账号），再回来绑定专家。`;

function render(result) {
  checked = result;
  el('override').checked = false;
  el('result').hidden = !result;
  el('guard').hidden = true;
  el('import').hidden = !result?.missing.length;
  el('enter').hidden = !result?.complete;
  if (!result) return;
  const { user, owned, assistant, experts, missing } = result;
  el('identity').textContent = user.realName;
  el('assistant').textContent = `${assistant.name}（${assistant.nid}）`;
  el('account').textContent = [user.realName, user.schoolName].filter(Boolean).join(' · ');
  el('expertChecks').replaceChildren(...experts.map(({ name, status }) => {
    const item = document.createElement('li');
    const label = document.createElement('span');
    const badge = document.createElement('small');
    item.className = status === '已启用' ? 'enabled' : 'missing';
    label.textContent = name;
    badge.textContent = status;
    item.append(label, badge);
    return item;
  }));
  const adjust = experts.filter(item => item.status !== '已启用' && !missing.includes(item));
  el('adjust').hidden = !adjust.length;
  el('adjust').textContent = adjust.map(item => `「${item.name}」`).join('') +
    '已添加，但没有启用或没有开放给教师。这里不会自动修改，请到 PDS 的「专家配置」中调整。';
  el('import').textContent = `一键导入 ${missing.length} 位专家`;
  el('enter').href = pageUrl('index.html', assistant.nid);
  if (missing.length && !owned) {
    warn(owned === false ? switchAccount(user)
      : `没能确认这个助教是否在当前账号（${user.realName}）名下。请重新检查；仍不行时，请先登录这个 V5 小管家所在的账号，再回来绑定专家。`, true);
  }
}

/** 读取账号、助教配置，并核对助教是否在当前账号名下；清单读取失败时 owned 为 null。 */
async function inspect(nid) {
  const user = await fetchCurrentUser(api);
  const [config, owned] = await Promise.all([
    fetchAssistantConfig(api, nid),
    fetchOwnAgents(api, user.userNid).then(list => ownsAssistant(list, nid)).catch(() => null),
  ]);
  const experts = GUIDE_EXPERTS.map(([expertNid, name]) => ({ nid: expertNid, name, status: expertStatus(config, expertNid) }));
  return {
    user, owned, experts,
    assistant: config.assistant,
    missing: experts.filter(item => item.status === '未检测到'),
    complete: experts.every(item => item.status === '已启用'),
  };
}

async function run(action) {
  if (busy) return;
  busy = true;
  update();
  try {
    await action();
  } catch (err) {
    render(null);
    notice(err.isAuthError ? '' : err.message, true);
    if (err.isAuthError) {
      el('identity').textContent = '未登录';
      warn('尚未登录 Polymas，或登录已过期。请先登录 V5 小管家所在的账号，再回来重新检查。');
    }
  } finally {
    busy = false;
    update();
  }
}

async function start() {
  el('guard').hidden = true;
  notice('正在读取登录账号…');
  const user = await fetchCurrentUser(api);
  el('identity').textContent = user.realName;
  el('host').value = recallAssistant(user.userNid) || '';
  notice('检查只读取配置，确认导入后才会写入。');
}

async function check() {
  render(null);
  const nid = parseAssistantInput(el('host').value);
  if (!nid) throw new Error('请输入助教 NID 或 PDS 助教详情链接。');
  notice('正在检查…');
  const result = await inspect(nid);
  render(result);
  notice(result.complete ? '三位专家都已启用，不需要导入。'
    : result.missing.length ? `还缺少 ${result.missing.length} 位专家。` : '没有需要导入的专家。');
}

function remember({ user, owned, assistant }) {
  // 代人配置时，不覆盖自己已记住的助教。
  if (owned || !recallAssistant(user.userNid)) rememberAssistant(user.userNid, assistant.nid);
}

async function importExperts() {
  const nid = checked.assistant.nid;
  notice('正在重新核对账号和专家…');
  const before = await inspect(nid);
  if (before.user.userNid !== checked.user.userNid) {
    render(null);
    el('identity').textContent = before.user.realName;
    return notice('登录账号已变化，没有导入任何专家。请重新检查。', true);
  }
  if (before.owned !== checked.owned || nids(before.missing) !== nids(checked.missing)) {
    render(before);
    return notice('助教信息刚有变化，没有导入任何专家。请核对后再操作。', true);
  }

  notice('正在导入，请不要关闭页面…');
  let failure = null;
  try {
    await addExperts(api, nid, before.missing.map(item => item.nid));
  } catch (err) {
    failure = err; // 报错时也可能已经写入，一律以重新读取的配置为准
  }
  const after = await inspect(nid).catch(err => {
    throw err.isAuthError ? err : new Error('已提交导入，但没能读取最新配置。请重新检查，确认结果。');
  });
  if (after.user.userNid !== before.user.userNid) {
    render(null);
    el('identity').textContent = after.user.realName;
    return notice('已提交导入，但登录账号刚有变化。请重新检查，确认结果。', true);
  }
  render(after);
  if (after.complete) {
    remember(after);
    return notice('导入完成，三位专家都已启用。');
  }
  const lines = before.missing.map(({ nid: expertNid, name }) => {
    const { status } = after.experts.find(item => item.nid === expertNid);
    return `${name}：${{ 已启用: '已导入', 未检测到: '没有导入成功' }[status] || status}`;
  });
  if (after.missing.length) {
    const denied = failure && (Number(failure.code) === 403 || failure.message.includes('权限'));
    if (denied) warn(switchAccount(after.user), !after.owned);
    else if (failure) lines.push(`原因：${failure.message}`);
    lines.push('可以再次点击导入，只会添加仍缺少的专家。');
  }
  notice(lines.join('\n'), after.missing.length > 0);
}

el('home').href = pageUrl('index.html');
el('checkForm').onsubmit = event => {
  event.preventDefault();
  run(check);
};
el('recheck').onclick = () => run(el('host').value ? check : start);
el('host').oninput = () => {
  render(null);
  notice('');
};
el('override').onchange = update;
el('enter').onclick = () => remember(checked);
el('import').onclick = () => {
  el('confirmAssistant').textContent = el('assistant').textContent;
  el('confirmExperts').textContent = checked.missing.map(item => item.name).join('\n');
  el('confirm').returnValue = '';
  el('confirm').showModal();
};
el('confirm').onclose = () => {
  if (el('confirm').returnValue === 'ok') run(importExperts);
};

el('host').value = params.get('assistantNid') || '';
run(el('host').value ? check : start);
