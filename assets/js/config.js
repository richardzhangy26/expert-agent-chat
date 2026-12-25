export const LIGHT_TRAINING = 'TejRMCbYQw';
export const FULL_TRAINING = 'CH0Mnvas2S';

export const DEFAULT_CONFIG = {
  assistantNid: '',
  expertNid: '',
  terminal: 'TEACHER',
  bizCode: 'hike_teach_center',
};

export const DEFAULT_API_BASE = 'https://cloudapi.polymas.com';

/*
 * 断线续接：只有“连续且没收到任何事件”的尝试才计入 delaysMs 的次数；
 * 收到过事件（含心跳）就清零并续接。自动续接总时长超过 maxTotalMs 后改为手动。
 */
export const RESUME_POLICY = Object.freeze({
  delaysMs: [2000, 4000, 8000, 16000, 30000],
  minGapMs: 2000,
  stableMs: 5000,
  maxTotalMs: 60 * 60 * 1000,
});

// 这么久没有实质内容时提示“仍在处理”，只提示，不判定失败。
export const LONG_WAIT_HINT_MS = 30000;

// 主助教的两种类别：V5 小管家、课程 AI 助教。
export const ASSISTANT_TYPES = ['AI_TEACHING_ASSISTANT', 'AI_COURSE_REPRESENTATIVE'];

const SAFE_ID_RE = /^[A-Za-z0-9_-]{4,64}$/;

export function isValidId(value) {
  return typeof value === 'string' && SAFE_ID_RE.test(value.trim());
}

export function sanitizeApiBase(rawBase) {
  const val = typeof rawBase === 'string' ? rawBase.trim() : '';
  if (!val) return DEFAULT_API_BASE;
  const isLocalHost =
    window.location.hostname === '127.0.0.1' ||
    window.location.hostname === 'localhost';
  if (isLocalHost && (val.startsWith('./') || val.startsWith('/'))) {
    return val.replace(/\/+$/, '') || DEFAULT_API_BASE;
  }
  return DEFAULT_API_BASE;
}

export function resolveConfigFromLocation(search = window.location.search) {
  const params = new URLSearchParams(search || '');
  const assistantParam = (params.get('assistantNid') || '').trim();
  const expertParam = (params.get('expertNid') || '').trim();
  const terminalParam = (params.get('terminal') || '').trim().toUpperCase();
  const bizParam = (params.get('bizCode') || '').trim();
  const apiBase = sanitizeApiBase(params.get('apiBase'));

  const assistantNid = assistantParam || DEFAULT_CONFIG.assistantNid;
  if (assistantNid && !isValidId(assistantNid)) {
    throw new Error('URL 参数中的 assistantNid 格式无效');
  }

  if (expertParam && !isValidId(expertParam)) {
    throw new Error('URL 参数中的 expertNid 格式无效');
  }

  const terminal =
    terminalParam === 'STUDENT' || terminalParam === 'TEACHER'
      ? terminalParam
      : DEFAULT_CONFIG.terminal;

  const bizCode =
    bizParam && isValidId(bizParam) ? bizParam : DEFAULT_CONFIG.bizCode;

  return {
    assistantNid,
    expertNid: expertParam,
    terminal,
    bizCode,
    apiBase,
  };
}

export function buildQueryUrl({ assistantNid, expertNid, terminal }) {
  const url = new URL(window.location.href);

  if (assistantNid) {
    url.searchParams.set('assistantNid', assistantNid);
  } else {
    url.searchParams.delete('assistantNid');
  }

  if (expertNid) {
    url.searchParams.set('expertNid', expertNid);
  } else {
    url.searchParams.delete('expertNid');
  }

  if (terminal && terminal !== DEFAULT_CONFIG.terminal) {
    url.searchParams.set('terminal', terminal);
  } else {
    url.searchParams.delete('terminal');
  }

  return url.toString();
}

// 只提取平台详情页的主智能体编号，不访问粘贴的地址。
export function parseAssistantInput(input) {
  const raw = input.trim();
  if (isValidId(raw)) return raw;
  let url;
  try { url = new URL(raw.startsWith('pds.polymas.com/') ? 'https://' + raw : raw); } catch { return ''; }
  const params = url.searchParams;
  if (url.origin !== 'https://pds.polymas.com' || !/^\/agent\/detail\/?$/.test(url.pathname) ||
      params.getAll('nid').length !== 1 || params.getAll('type').some(type => !ASSISTANT_TYPES.includes(type))) return '';
  const nid = params.get('nid').trim();
  return isValidId(nid) ? nid : '';
}

export function pageUrl(page, assistantNid) {
  const url = new URL(page, window.location.href);
  const current = new URL(window.location.href);
  for (const key of ['apiBase', 'bizCode', 'terminal', 'siteNid', 'bizType', 'bizId']) {
    if (current.searchParams.has(key)) url.searchParams.set(key, current.searchParams.get(key));
  }
  if (assistantNid) url.searchParams.set('assistantNid', assistantNid);
  return url.href;
}
