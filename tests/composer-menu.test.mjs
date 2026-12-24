import test from 'node:test';
import assert from 'node:assert/strict';
import { findTrigger, matchItems } from '../assets/js/composer-menu.js';

const at = (text) => findTrigger(text, text.length);

test('@ 可以紧跟中文，也接受全角', () => {
  assert.deepEqual(at('请@网页'), { type: 'expert', query: '网页', start: 1, end: 4 });
  assert.equal(at('＠').type, 'expert');
});

test('只看光标前的内容', () => {
  assert.deepEqual(findTrigger('你好 @案例 后文', 6), { type: 'expert', query: '案例', start: 3, end: 6 });
  assert.equal(findTrigger('你好 @案例 后文', 9), null);
});

test('邮箱、网址、和/或 不弹出', () => {
  for (const text of ['a@b', 'https://x', '和/或', '1/2', '@案例 ', '普通文字']) assert.equal(at(text), null, text);
});

test('/ 在开头或空白后有效', () => {
  assert.deepEqual(at('/文献'), { type: 'skill', query: '文献', start: 0, end: 3 });
  assert.equal(at('先看看\n/').type, 'skill');
});

test('名称命中排在说明命中之前，英文名也能搜', () => {
  const items = [
    { name: '甲', description: '会做网页' }, { name: '网页专家', description: '' }, { name: '知网检索', alias: 'cnki-search' },
  ];
  assert.deepEqual(matchItems(items, '网页').map((i) => i.name), ['网页专家', '甲']);
  assert.deepEqual(matchItems(items, 'CNKI').map((i) => i.name), ['知网检索']);
  assert.equal(matchItems(items, '').length, 3);
});
