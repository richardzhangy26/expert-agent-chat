import test from 'node:test';
import assert from 'node:assert/strict';
import { ownsAssistant } from '../assets/js/guide-experts.js';

globalThis.document = { cookie: '' };
const { addExperts, fetchOwnAgents } = await import('../assets/js/expert-api.js');

let requests = [];
function stubFetch(payload) {
  requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, body: JSON.parse(options.body) });
    return new Response(JSON.stringify(payload));
  };
}

test('只有状态正常的小管家或课程助教算在当前账号名下', () => {
  const agent = (extra) => ({ friendNid: 'Host01', appCategory: 'AI_TEACHING_ASSISTANT', friendshipStatusDesc: '正常', ...extra });
  assert.equal(ownsAssistant([null, agent()], 'Host01'), true);
  assert.equal(ownsAssistant([agent({ appCategory: 'AI_COURSE_REPRESENTATIVE' })], 'Host01'), true);
  assert.equal(ownsAssistant([agent()], 'Host02'), false);
  assert.equal(ownsAssistant([agent({ appCategory: null })], 'Host01'), false);
  assert.equal(ownsAssistant([agent({ friendshipStatusDesc: '已解除' })], 'Host01'), false);
  assert.equal(ownsAssistant([], 'Host01'), false);
});

test('导入请求只新增指定专家，removeNids 固定为空', async () => {
  stubFetch({ code: 200, data: { addResults: [], removedNids: [] } });
  await addExperts('/api', 'Host01', ['Expert01', 'Expert02']);
  assert.equal(requests[0].url, '/api/llmOps/agent/v1/config/ability/change');
  assert.deepEqual(requests[0].body, {
    agentNid: 'Host01',
    abilityType: 'EXPERT',
    addItems: [
      { resourceNid: 'Expert01', bindingSource: 'BUILTIN', permission: 'TEACHER' },
      { resourceNid: 'Expert02', bindingSource: 'BUILTIN', permission: 'TEACHER' },
    ],
    removeNids: [],
  });
});

test('名下清单不是数组时报错，不当作空清单', async () => {
  stubFetch({ code: 200, data: null });
  await assert.rejects(fetchOwnAgents('/api', 'User01'), /清单/);
  stubFetch({ code: 200, data: [{ friendNid: 'Host01' }] });
  assert.deepEqual(await fetchOwnAgents('/api', 'User01'), [{ friendNid: 'Host01' }]);
  assert.deepEqual(requests[0].body, { userNid: 'User01', terminalType: 'PC', roleTypeForPC: 'PC_TEACHER' });
});
