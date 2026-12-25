import test from 'node:test';
import assert from 'node:assert/strict';
import { parseAssistantInput, resolveConfigFromLocation } from '../assets/js/config.js';
import { rememberAssistant, recallAssistant } from '../assets/js/session.js';
import { expertStatus } from '../assets/js/guide-experts.js';

test('无参数时不默认连接任何助教，显式链接仍可使用', () => {
  assert.equal(resolveConfigFromLocation('').assistantNid, '');
  assert.equal(resolveConfigFromLocation('?assistantNid=UserBot01').assistantNid, 'UserBot01');
  assert.throws(() => resolveConfigFromLocation('?assistantNid=%23'), /无效/);
});

test('提取手填 NID、小管家及课程助教详情链接', () => {
  assert.equal(parseAssistantInput(' my_Bot-01 '), 'my_Bot-01');
  assert.equal(parseAssistantInput('pds.polymas.com/agent/detail?nid=abc_01'), 'abc_01');
  for (const type of ['AI_TEACHING_ASSISTANT', 'AI_COURSE_REPRESENTATIVE']) {
    assert.equal(parseAssistantInput('https://pds.polymas.com/agent/detail?type=' + type + '&nid=demoHost01&tab=config'), 'demoHost01');
  }
});

test('拒绝专家详情、其他站点和有歧义的链接', () => {
  for (const raw of ['abc', 'invalid value', 'https://example.com/agent/detail?nid=Bot01',
    'https://pds.polymas.com/agent/detail?nid=Bot01&type=EXPERT',
    'https://pds.polymas.com/agent/detail?nid=Bot01&nid=Bot02',
    'https://pds.polymas.com/agent/detail?nid=123%20abc',
    'https://pds.polymas.com/agent?courseId=12345']) {
    assert.equal(parseAssistantInput(raw), '');
  }
});

test('记住与取消记住助教均按登录账号隔离', () => {
  const data = new Map();
  const store = { getItem: k => data.get(k), setItem: (k, v) => data.set(k, v) };
  rememberAssistant('one', 'host1', store);
  assert.equal(recallAssistant('two', store), null);
  rememberAssistant('two', 'host2', store);
  rememberAssistant('one', null, store);
  assert.equal(recallAssistant('one', store), null);
  assert.equal(recallAssistant('two', store), 'host2');
});

test('以准确的专家 NID 和教师权限区分配置状态', () => {
  const config = {experts: [
    {agentNid:'enabled', teacherEnabled:true},
    {agentNid:'student', teacherEnabled:false},
  ], disabledNids:['disabled']};
  assert.equal(expertStatus(config, 'enabled'), '已启用');
  assert.equal(expertStatus(config, 'student'), '请核对教师权限');
  assert.equal(expertStatus(config, 'disabled'), '未启用');
  assert.equal(expertStatus(config, 'unknown'), '未检测到');
});
