// 识别回答中的应用和 OSS 网页，应用仍只接受指定的发布路径。
const CANDIDATE_RE = /https:\/\/(?:apps|prod-polymas-oss)\.polymas\.com\/[A-Za-z0-9/_-]+\.html(?![A-Za-z0-9_%/-]|\.[A-Za-z0-9])/g;

function validate(candidate) {
  try {
    const url = new URL(candidate);
    const ok =
      url.protocol === 'https:' &&
      !url.port &&
      !url.username &&
      !url.password &&
      ((url.hostname === 'apps.polymas.com' && /^\/site\/s\/[A-Za-z0-9]+\/index\.html$/.test(url.pathname)) ||
       (url.hostname === 'prod-polymas-oss.polymas.com' && /^\/(?:[\w-]+\/)*[\w-]+\.html$/.test(url.pathname)));
    return ok ? url : null;
  } catch {
    return null;
  }
}

function uniqueBookTitle(before) {
  const titles = new Set();
  for (const [, title] of before.matchAll(/《([^《》\n]+)》/g)) {
    if (title.trim()) titles.add(title.trim());
    if (titles.size > 1) return '';
  }
  return [...titles][0] || '';
}

export function findArtifacts(text) {
  const source = String(text || '');
  const found = new Map();
  for (const match of source.matchAll(CANDIDATE_RE)) {
    const url = validate(match[0]);
    if (!url) continue;
    const href = url.origin + url.pathname;
    if (!found.has(href)) {
      const id = url.pathname.match(/([^/]+)(?:\/index)?\.html$/)[1];
      found.set(href, { url: href, id });
    }
    const artifact = found.get(href);
    const before = source.slice(0, match.index);
    const label = before.match(/\[([^\]\n]{1,60})\]\($/)?.[1]?.trim();
    if (!label || label.includes('://')) continue;
    // 重复链接中有意义的文字优先，文件名只参考首次出现时的前文。
    if (/\.html?$/i.test(label)) artifact.quoted ??= uniqueBookTitle(before);
    else artifact.title ??= label;
  }
  // 平台常把链接文字改成文件名；只有一个成品时，用回复里写明的标题代替
  const stated = found.size === 1 ? source.match(/标题\**\s*[:：]\s*\**\s*《?([^\n《》*]{1,60})/)?.[1]?.trim() : '';
  return [...found.values()].map((a) => ({
    url: a.url,
    title: a.title || stated || a.quoted || `互动网页 ${a.id}`,
  }));
}
