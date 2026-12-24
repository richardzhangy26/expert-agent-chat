// 高亮区域使用画面百分比，网页播放器和导出的 GIF 共用同一组镜头。
const steps = [
  ['进入智能体管理', '登录 PDS，在左侧选择「智能体管理」，打开「主智能体」。',
    [[1.5, 84, 20.5, 10], [26.5, 6, 10, 12]]],
  ['找到自己的主智能体', '搜索名称，点击自己的 AI 助教或 V5 小管家卡片。',
    [[67, 22, 32, 10], [52, 51, 46, 43]]],
  ['打开专家配置', '点「配置」→「专家配置」→「添加专家」。AI 助教可选「教师专属」。',
    [[25, 4, 8, 10], [1, 84, 20, 10], [86, 21, 12, 10]]],
  ['搜索并添加三位专家', '逐一搜索图中的名称，勾选后点「确定」。已添加的专家请检查启用开关。',
    [[11, 23, 78, 10], [11, 37, 33, 40], [81, 84, 8.5, 10]]],
  ['复制主智能体详情链接', '留在主智能体的详情页，复制地址栏里的完整链接。不要复制专家详情链接。',
    [[4, 38, 92, 21]]],
  ['回到工作台，检查配置', '粘贴链接或 NID，点击「检查专家配置」。核对名称和启用状态后进入工作台。',
    [[17, 26, 66, 16], [17, 63, 66, 16]]],
];

export function createTutorial() {
  const el = id => document.getElementById(id);
  const panel = document.querySelector('.tutorial');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const track = el('stepTrack');
  const camera = el('camera');
  const play = el('playGuide');
  const focus = el('focusBox');
  const pointer = el('pointer');
  const scene = camera.parentElement;
  let focusTarget;
  let index = 0, elapsed = 0, frame, last, playing = false;

  function render() {
    const targets = steps[index][2];
    const duration = Math.max(5400, targets.length * 2350);
    const t = elapsed / duration * targets.length;
    const n = Math.min(Math.floor(t), targets.length - 1);
    const [x, y, w, h] = targets[n];
    if (focusTarget !== targets[n]) {
      focusTarget = targets[n];
      // 手机放大后画面可横向滚动，每个新目标只定位一次，允许手动平移。
      if (panel.classList.contains('enlarged') && camera.offsetWidth > scene.clientWidth) {
        scene.scrollLeft = camera.offsetWidth * (x + w / 2) / 100 - scene.clientWidth / 2;
      }
    }
    const end = ([l, top, width, height]) => [l + width * .76, Math.min(89, top + height * .72)];
    const [ex, ey] = end(targets[n]);
    const [sx, sy] = n ? end(targets[n - 1]) : [52, 60];
    const part = t - n;
    const move = motion.matches ? 1 : 1 - Math.pow(1 - Math.min(1, part * 3.6), 3);
    const zoom = motion.matches || index >= 4 || (index === 3 && n === 2) ? 1
      : 1 + Math.min(.32, 88 / Math.max(w, h) - 1) * Math.min(move, 1, (1 - part) * 6);
    Object.assign(focus.style, { left:x+'%', top:y+'%', width:w+'%', height:h+'%' });
    Object.assign(pointer.style, {
      left: (sx + (ex - sx) * move)+'%', top: (sy + (ey - sy) * move)+'%',
      transform: !motion.matches && part > .3 && part < .38 ? 'scale(.72)' : '',
    });
    // 贴近边缘时给高亮框和光标留出空间。
    const center = (start, size) => start < 6 ? 0 : start + size >= 94 ? 100 : start + size / 2;
    camera.style.transformOrigin = center(x, w)+'% ' + center(y, h)+'%';
    camera.style.transform = 'scale(' + zoom + ')';
    track.children[index].style.setProperty('--progress', elapsed / duration * 100 + '%');
    return elapsed >= duration;
  }

  function select(i) {
    index = (i + steps.length) % steps.length;
    elapsed = 0;
    const [title, hint] = steps[index];
    el('stepNumber').textContent = String(index + 1).padStart(2, '0') + ' / ' + String(steps.length).padStart(2, '0');
    el('stepTitle').textContent = title;
    el('stepHint').textContent = hint;
    el('guideImage').hidden = index >= 4;
    if (index < 4) el('guideImage').src = './assets/guide/' + (index + 1) + '.png';
    el('urlExample').hidden = index !== 4;
    el('formExample').hidden = index !== 5;
    [...track.children].forEach((btn, j) => {
      btn.setAttribute('aria-current', j === index ? 'step' : 'false');
      btn.style.setProperty('--progress', j < index ? '100%' : '0%');
    });
    render();
  }

  function advance(now) {
    elapsed += Math.max(0, Math.min(120, now - last));
    last = now;
    if (render()) select(index + 1);
    frame = requestAnimationFrame(advance);
  }

  function run(active) {
    cancelAnimationFrame(frame);
    playing = active;
    last = performance.now();
    if (playing) frame = requestAnimationFrame(advance);
    play.setAttribute('aria-label', playing ? '暂停' : '播放');
    play.textContent = playing ? 'Ⅱ' : '▶';
  }

  function jump(i) {
    select(i);
    run(false);
  }

  steps.forEach(([title], i) => {
    const btn = document.createElement('button');
    btn.title = (i + 1) + ' · ' + title;
    btn.setAttribute('aria-label', btn.title);
    btn.onclick = () => jump(i);
    track.append(btn);
  });
  el('prevStep').onclick = () => jump(index - 1);
  el('nextStep').onclick = () => jump(index + 1);
  el('replayGuide').onclick = () => { select(0); run(true); };
  play.onclick = () => run(!playing);
  const expand = el('expandGuide');
  function enlarge(active) {
    panel.classList.toggle('enlarged', active);
    focusTarget = null;
    scene.scrollLeft = 0;
    render();
    expand.title = active ? '缩小教程' : '放大教程';
    expand.setAttribute('aria-label', expand.title);
    document.querySelector('.connection').inert = active;
    document.querySelector('.setup-head').inert = active;
  }
  expand.onclick = () => enlarge(!panel.classList.contains('enlarged'));
  return {
    start() { select(0); run(!motion.matches); },
    stop() { run(false); enlarge(false); },
    shrink() {
      if (!panel.classList.contains('enlarged')) return false;
      enlarge(false);
      return true;
    },
    showNid() {
      jump(4);
      panel.scrollIntoView({ block: 'nearest' });
    },
  };
}
