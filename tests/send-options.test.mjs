import test from 'node:test';
import assert from 'node:assert/strict';
import { changeOptions, requestOptions, restoreOptions, usableSkills } from '../assets/js/send-options.js';

const skill = { nid: 's1', name: '文献检索', permission: 'TEACHER' };
const base = {
  options: restoreOptions(null),
  assistant: { modeSwitch: true, skills: [skill] },
  models: [{ value: 'Auto' }, { value: 'm-a' }],
  expertNid: '',
  skill: null,
  terminal: 'TEACHER',
};
const resolve = (patch) => requestOptions({ ...base, ...patch });

test('保存内容缺失或被改坏时退回默认值', () => {
  const defaults = { model: 'Auto', actMode: 'AUTO', fast: false };
  for (const saved of [null, {}, 'x', { model: 3, actMode: 'ASK', fast: 'yes' }]) {
    assert.deepEqual(restoreOptions(saved), defaults);
  }
  assert.deepEqual(restoreOptions({ model: 'm-a', actMode: 'PLAN' }), { model: 'm-a', actMode: 'PLAN', fast: false });
});

test('极速与指定模型互斥', () => {
  const picked = changeOptions(base.options, { model: 'm-a' });
  const fast = changeOptions(picked, { fast: true });
  assert.deepEqual([fast.model, fast.fast], ['Auto', true]);
  const again = changeOptions(fast, { model: 'm-a' });
  assert.deepEqual([again.model, again.fast], ['m-a', false]);
  assert.equal(changeOptions(fast, { actMode: 'PLAN' }).fast, true);
});

test('只传列表里有的模型；列表没读到时用 Auto', () => {
  const options = { model: 'm-a', actMode: 'AUTO', fast: false };
  assert.equal(resolve({ options }).modelName, 'm-a');
  assert.equal(resolve({ options: { ...options, model: 'gone' } }).modelName, 'Auto');
  assert.equal(resolve({ options, models: null }).modelName, 'Auto');
});

test('专家固定用 Auto，不带极速和技能，模式照常', () => {
  const options = { model: 'm-a', actMode: 'PLAN', fast: true };
  assert.deepEqual(resolve({ options, skill, expertNid: 'e1' }),
    { modelName: 'Auto', fast: false, actMode: 'PLAN', skill: null });
});

test('助教关闭模式切换时固定为 AUTO', () => {
  const options = { model: 'Auto', actMode: 'PLAN', fast: false };
  assert.equal(resolve({ options, assistant: { modeSwitch: false, skills: [] } }).actMode, 'AUTO');
});

test('技能按身份过滤，换身份后已选的技能不再带上', () => {
  const skills = [skill, { nid: 's2', permission: 'TEACHER,STUDENT' }, { nid: 's3', permission: '' }];
  assert.deepEqual(usableSkills(skills, 'STUDENT').map((s) => s.nid), ['s2']);
  assert.equal(resolve({ skill }).skill, skill);
  assert.equal(resolve({ skill, terminal: 'STUDENT' }).skill, null);
});
