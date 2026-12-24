/**
 * 输入框的 @ / 选单。查找与匹配是纯函数；createComposerMenu 负责显示和键盘操作，
 * 选中后把触发文字的位置交给 onPick，由调用方决定怎么改输入框。
 */
import { makeEl, renderAvatarInto } from './reply-view.js';

// @ 前面是字母数字时多半是邮箱；/ 只认开头或空白之后，避免误伤网址和“和/或”。
const TRIGGERS = [
  ['expert', /(?:^|[^A-Za-z0-9._%+-])([@＠][^\s@＠]{0,30})$/],
  ['skill', /(?:^|\s)([/／][^\s/／]{0,30})$/],
];

/** 光标前正在输入的 @ 或 /，没有则返回 null。 */
export function findTrigger(text, caret) {
  const before = text.slice(0, caret);
  for (const [type, pattern] of TRIGGERS) {
    const hit = before.match(pattern)?.[1];
    if (hit) return { type, query: hit.slice(1), start: caret - hit.length, end: caret };
  }
  return null;
}

/** 名称命中排在说明命中之前。 */
export function matchItems(items, query) {
  const q = query.toLowerCase();
  const has = (value) => String(value || '').toLowerCase().includes(q);
  const byName = items.filter((item) => has(item.name) || has(item.alias));
  return q ? [...byName, ...items.filter((item) => !byName.includes(item) && has(item.description))] : items;
}

export function createComposerMenu({ box, input, itemsFor, onPick }) {
  const list = makeEl('div', 'composer-menu is-hidden');
  list.id = 'composerMenu';
  list.setAttribute('role', 'listbox');
  box.appendChild(list);
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-controls', list.id);

  let trigger = null;
  let shown = [];
  let active = 0;

  function close() {
    trigger = null;
    list.classList.add('is-hidden');
    input.removeAttribute('aria-activedescendant');
  }

  function highlight(index) {
    active = (index + shown.length) % shown.length;
    [...list.children].forEach((el, i) => el.setAttribute('aria-selected', String(i === active)));
    list.children[active].scrollIntoView({ block: 'nearest' });
    input.setAttribute('aria-activedescendant', list.children[active].id);
  }

  function pick(index) {
    const picked = trigger;
    const item = shown[index];
    close();
    onPick(picked, item);
  }

  function optionEl(item, index) {
    const el = makeEl('div', 'composer-menu-item');
    el.id = `composerMenuItem${index}`;
    el.setAttribute('role', 'option');
    const avatar = makeEl('div', 'avatar-frame avatar-sm');
    renderAvatarInto(avatar, item.avatar, item.name);
    const body = makeEl('div', 'composer-menu-body');
    body.append(makeEl('strong', null, item.name), makeEl('span', null, item.description || ''));
    el.append(avatar, body);
    el.addEventListener('click', () => pick(index));
    return el;
  }

  function refresh() {
    const next = input.readOnly || input.selectionStart !== input.selectionEnd
      ? null : findTrigger(input.value, input.selectionStart);
    shown = next ? matchItems(itemsFor(next.type), next.query) : [];
    if (!shown.length) return close();
    trigger = next;
    list.setAttribute('aria-label', next.type === 'expert' ? '选择专家' : '选择技能');
    list.replaceChildren(...shown.map(optionEl));
    list.classList.remove('is-hidden');
    highlight(0);
  }

  list.addEventListener('mousedown', (e) => e.preventDefault()); // 点选单时不让输入框失焦
  input.addEventListener('input', refresh);
  input.addEventListener('click', refresh);
  input.addEventListener('blur', close);
  input.addEventListener('keydown', (e) => {
    if (!trigger || e.isComposing || e.keyCode === 229) return;
    if (e.key === 'ArrowDown') highlight(active + 1);
    else if (e.key === 'ArrowUp') highlight(active - 1);
    else if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') pick(active);
    else if (e.key === 'Escape') close();
    else {
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') close();
      return;
    }
    e.preventDefault();
    e.stopImmediatePropagation(); // 选单打开时，Enter 不发送，Esc 不关侧栏
  });

  return { close };
}
