"""用本地模拟服务录制教程。需要 Playwright Chromium 和 FFmpeg，不依赖线上账号。"""
import datetime
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import mock_server


def capture(folder, port):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 1100})
        now = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        page.clock.install(time=now)
        page.clock.pause_at(now + datetime.timedelta(seconds=10))
        page.goto(f'http://127.0.0.1:{port}/index.html?apiBase=/api')
        page.wait_for_selector('#viewSetup')
        page.evaluate("document.querySelector('#showSetup').click()")
        page.add_style_tag(content="""
          .setup-grid {display:block;width:900px}
          .tutorial {border:0;border-radius:0}
          #demo {padding:26px 30px 20px}
          #stepTitle {font-size:28px}
          #stepHint {font-size:18px}
          #stepNumber {font-size:18px}
          .lesson-heading {min-height:116px}
          #demo::after {content:'专家智能体工作台　 ·　 V5 助教与小管家配置教程';
            display:block;margin-top:16px;text-align:center;color:#acd2ff;font-size:16px}
        """)
        clip = page.locator('#demo').bounding_box()
        first = page.locator('#stepNumber').inner_text()
        step = first
        for i in range(600):
            current = page.locator('#stepNumber').inner_text()
            if current != step:
                if current == first:
                    break
                step = current
            page.evaluate("async () => { const img = document.querySelector('#guideImage'); if (!img.hidden) await img.decode(); }")
            page.screenshot(path=folder / f'{i:03d}.png', clip=clip, full_page=True)
            page.clock.run_for(100)
        else:
            raise RuntimeError('没有检测到教程循环')
        browser.close()


def main():
    server = mock_server.serve(0)
    try:
        with tempfile.TemporaryDirectory() as temp:
            capture(Path(temp), server.server_port)
            subprocess.run([
                'ffmpeg', '-v', 'error', '-y', '-framerate', '10', '-i', f'{temp}/%03d.png',
                '-filter_complex', 'split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle',
                '-loop', '0', f'{temp}/tutorial.gif',
            ], check=True)
            target = mock_server.ROOT / 'assets/guide/tutorial.gif'
            target.write_bytes(Path(temp, 'tutorial.gif').read_bytes())
            print('已生成', target, target.stat().st_size, 'bytes')
    finally:
        server.shutdown()


if __name__ == '__main__':
    main()
