import { ASSISTANT_TYPES, LIGHT_TRAINING, FULL_TRAINING } from './config.js';

export const GUIDE_EXPERTS = [
  ['LrHWFazpXv', 'HTML教学创意专家'],
  [LIGHT_TRAINING, '训练专家--轻量版'],
  [FULL_TRAINING, '训练专家--完整版'],
];

export function expertStatus({ experts, disabledNids }, nid) {
  const expert = experts.find(item => item.agentNid === nid);
  if (expert) return expert.teacherEnabled ? '已启用' : '请核对教师权限';
  return disabledNids.includes(nid) ? '未启用' : '未检测到';
}

// 名下清单里也有普通智能体，只认状态正常的小管家和课程助教。
export function ownsAssistant(agents, nid) {
  return agents.some(item => item?.friendNid === nid &&
    item.friendshipStatusDesc === '正常' && ASSISTANT_TYPES.includes(item.appCategory));
}
