import test from 'node:test';
import assert from 'node:assert/strict';
import { findArtifacts } from '../assets/js/artifacts.js';

const URL_ = 'https://apps.polymas.com/site/s/g6vk1eC8/index.html';
const OSS = 'https://prod-polymas-oss.polymas.com/polymas-basic-resource/202612/Ab12Cd34Ef/index.html';

test('首次交付和修改后的 OSS 文件名链接都使用前文唯一的书名号标题', () => {
  for (const text of [
    `《批注转交测试》\n\n文件地址：[index.html](${OSS})`,
    `两处修改已生效：《批注转交测试》的提示语改为……修改后地址：[index.html](${OSS})`,
    `《批注转交测试》\n${OSS}\n文件地址：[index.html](${OSS})`,
  ]) assert.deepEqual(findArtifacts(text), [{ url: OSS, title: '批注转交测试' }]);
});

test('书名号标题按链接之前的不同名称计数，优先保留明确标题和链接文字', () => {
  const link = `[index.html](${URL_})`;
  assert.equal(findArtifacts(`《甲》修改《甲》${link}《乙》`)[0].title, '甲');
  assert.equal(findArtifacts(`《甲》《乙》${link}`)[0].title, '互动网页 g6vk1eC8');
  assert.equal(findArtifacts(`${link}《乙》`)[0].title, '互动网页 g6vk1eC8');
  assert.equal(findArtifacts(`《甲》标题：乙\n${link}`)[0].title, '乙');
  assert.equal(findArtifacts(`《甲》${link} [正式名称](${URL_})`)[0].title, '正式名称');
});

test('多个不同标题时，OSS 目录网页和单文件网页分别用目录编号和文件名兜底', () => {
  const file = OSS.replace('/index.html', '.html');
  for (const url of [OSS, file]) {
    assert.equal(findArtifacts(`《甲》《乙》[index.html](${url})`)[0].title, '互动网页 Ab12Cd34Ef');
  }
});

test('链接文字只是文件名时，改用回复中写明的标题', () => {
  const text = `演示网页已完成。\n\n**标题**：《校园暴雨：应急预案管理决策推演》\n\n**演示链接**：[index.html](${URL_})`;
  assert.deepEqual(findArtifacts(text), [{ url: URL_, title: '校园暴雨：应急预案管理决策推演' }]);
});

test('只有文件名且没有标题行时，退回通用名称', () => {
  assert.equal(findArtifacts(`[plan-storm.html](${URL_})`)[0].title, '互动网页 g6vk1eC8');
});

test('有意义的链接文字保持不变', () => {
  assert.equal(findArtifacts(`标题：甲\n[防汛演练互动页](${URL_})`)[0].title, '防汛演练互动页');
});
