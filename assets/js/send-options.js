/** 发送选项：模型、模式、极速、技能。只做判断，不碰页面。 */
export const AUTO_MODEL = 'Auto';
const DEFAULTS = Object.freeze({ model: AUTO_MODEL, actMode: 'AUTO', fast: false });

/** 还原保存过的选择；字段缺失或无效时用默认值。 */
export function restoreOptions(saved) {
  return {
    model: typeof saved?.model === 'string' && saved.model ? saved.model : DEFAULTS.model,
    actMode: saved?.actMode === 'PLAN' ? 'PLAN' : DEFAULTS.actMode,
    fast: saved?.fast === true,
  };
}

/** 极速与指定模型互斥：开极速就回到 Auto，选了其他模型就关极速。 */
export function changeOptions(options, patch) {
  const next = { ...options, ...patch };
  if (patch.fast) next.model = AUTO_MODEL;
  if (patch.model && patch.model !== AUTO_MODEL) next.fast = false;
  return next;
}

/** 当前身份可用的已启用技能。 */
export function usableSkills(skills, terminal) {
  return (skills || []).filter((s) => s.permission.split(',').includes(terminal));
}

/**
 * 本次请求实际采用的选项。专家用平台上配置的固定模型，请求里的模型不起作用；
 * 平台也不会对错误的模型名报错，所以只传列表里有的。
 */
export function requestOptions({ options, assistant, models, expertNid, skill, terminal }) {
  const canPickModel = !expertNid && Boolean(models);
  const fast = canPickModel && options.fast;
  const known = canPickModel && !fast && models.some((m) => m.value === options.model);
  const usable = !expertNid && skill && usableSkills(assistant.skills, terminal).some((s) => s.nid === skill.nid);
  return {
    modelName: known ? options.model : AUTO_MODEL,
    fast,
    actMode: assistant.modeSwitch ? options.actMode : DEFAULTS.actMode,
    skill: usable ? skill : null,
  };
}
