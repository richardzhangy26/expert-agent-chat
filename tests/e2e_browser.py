"""浏览器联调（本机模拟服务）。所有非 127.0.0.1 请求要么由模拟接口应答，要么直接中止。

用法：python3 tests/e2e_browser.py [场景名 ...]   不带参数运行全部场景。
"""
import io
import itertools
import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mock_server  # noqa: E402

SHOTS = Path("/tmp/workbench-next-shots")
DESKTOP = {"width": 1320, "height": 900}
WIDE = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}
PREVIEW_HTML = """<!doctype html><meta charset="utf-8"><body><h2>模拟成品网页</h2><p id="p"></p><script>
try { parent.document.title; p.textContent = 'LEAK'; } catch (e) { p.textContent = '沙箱隔离'; }
</script>"""

expect.set_options(timeout=8000)


class App:
    def __init__(self, browser, server, viewport=DESKTOP, countdown=None, long_wait=None):
        self.base = f"http://127.0.0.1:{server.server_port}"
        self.countdown = countdown
        self.long_wait = long_wait
        self.aborted = []
        self.errors = []
        self.context = browser.new_context(viewport=viewport)
        self.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=self.base)
        self.context.route("**/*", self.route)
        self.page = self.context.new_page()
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))

    def patched(self, name):
        text = (mock_server.ROOT / "assets/js" / name).read_text(encoding="utf-8")
        if name == "config.js":
            text = re.sub(r"delaysMs: \[[^\]]*\],\s*minGapMs: \d+,\s*stableMs: \d+",
                          "delaysMs: [200, 300, 400, 500, 600], minGapMs: 200, stableMs: 300", text)
            if self.long_wait:
                text = text.replace("LONG_WAIT_HINT_MS = 30000", f"LONG_WAIT_HINT_MS = {self.long_wait}")
        elif self.countdown:
            text = text.replace("countdownMs: 120000", f"countdownMs: {self.countdown}")
            text = text.replace("urgentMs: 45000", "urgentMs: 2000")
        return text

    def route(self, route):
        url = route.request.url
        if url.startswith(self.base):
            name = url.split("?")[0].rsplit("/", 1)[-1]
            if "/assets/js/" in url and name in ("config.js", "forms.js"):
                return route.fulfill(body=self.patched(name), content_type="text/javascript; charset=utf-8")
            return route.continue_()
        if url.startswith("https://cloudapi.polymas.com/"):
            return self.forward(route)
        if url.startswith(("https://apps.polymas.com/site/s/", "https://prod-polymas-oss.polymas.com/")):
            return route.fulfill(body=PREVIEW_HTML, content_type="text/html; charset=utf-8")
        self.aborted.append(url)
        return route.abort()

    def forward(self, route):
        """课程素材页写死了线上地址，这里转给本机模拟接口。"""
        req = route.request
        local = self.base + "/api/" + req.url.split("polymas.com/", 1)[1]
        data = req.post_data_buffer if req.method == "POST" else None
        cors = {"Access-Control-Allow-Origin": self.base, "Access-Control-Allow-Credentials": "true"}
        request = urllib.request.Request(local, data=data, method=req.method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as res:
                route.fulfill(status=res.status, body=res.read(),
                              headers={**cors, "Content-Type": res.headers.get("Content-Type", "application/json")})
        except urllib.error.HTTPError as err:
            route.fulfill(status=err.code, body=err.read(), headers={**cors, "Content-Type": "application/json"})

    # ---------- 操作 ----------

    def open(self, page_name="index.html"):
        self.page.goto(f"{self.base}/{page_name}?apiBase=/api&assistantNid={mock_server.HOST_NID}")
        if page_name == "index.html":
            expect(self.page.locator("#viewWorkbench")).to_be_visible()
        return self

    def send(self, text):
        self.page.fill("#composerInput", text)
        self.page.press("#composerInput", "Enter")

    def shot(self, name):
        SHOTS.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(SHOTS / f"{name}.png"))

    def card_shot(self, locator, name):
        SHOTS.mkdir(parents=True, exist_ok=True)
        locator.screenshot(path=str(SHOTS / f"{name}.png"))

    @property
    def forms(self):
        return self.page.locator(".form-card")

    @property
    def feed(self):
        return self.page.locator("#messageList")

    @property
    def notice(self):
        return self.page.locator("#streamNoticeText")

    def close(self):
        self.context.close()


def calls(suffix):
    return [r for r in list(mock_server.STATE["log"]) if r["path"].endswith(suffix)]


def pick(form, label):
    form.locator(".form-choice", has_text=label).first.click()


def no_overflow(app):
    return app.page.evaluate("""() => {
      const feed = document.getElementById('messageFeed');
      const wide = [...document.querySelectorAll('.form-card, .artifact-card, .tool-block, .msg-bubble')]
        .filter(n => n.getBoundingClientRect().right > window.innerWidth + 1).map(n => n.className);
      return document.documentElement.scrollWidth <= window.innerWidth && feed.scrollWidth <= feed.clientWidth + 1 && !wide.length;
    }""")


# ---------- 场景 ----------

def form_flow(app, tag):
    app.open()
    page = app.page
    app.send("请用表单流程帮我做一个互动网页")
    first = app.forms.nth(0)
    expect(first.locator(".form-title")).to_contain_text("互动网页配置")
    expect(app.notice).to_contain_text("等待你选择")
    expect(app.feed).not_to_contain_text("未返回文本")
    page.fill("#composerInput", "等待时不能发送")
    expect(page.locator("#btnSend")).to_be_disabled()
    page.fill("#composerInput", "")
    expect(first.locator(".form-progress")).to_have_text("第 1 / 3 题")
    expect(first.locator(".form-badge")).to_contain_text("剩余")
    expect(first.locator(".form-tag")).to_have_count(2)  # 三题共两处建议选项（含隐藏题）
    assert not calls("timereset"), "尚未操作就暂停了倒计时"
    app.shot(f"{tag}-1-form")

    first.get_by_role("button", name="下一题").click()
    expect(first.locator(".form-error")).to_have_text("请选择一项")
    expect(first.locator(".form-badge")).to_have_text("已暂停计时")
    pick(first, "方案B")
    first.get_by_role("button", name="下一题").click()
    pick(first, "知识卡片")
    pick(first, "随堂小测验")
    other = first.locator(".form-question-set:visible .form-other")
    other.fill("弹幕互动")
    expect(first.locator(".form-question-set:visible .form-other-row input[type=checkbox]")).to_be_checked()
    app.card_shot(first, f"{tag}-2-checkbox")
    first.get_by_role("button", name="下一题").click()
    first.get_by_role("button", name="采用建议").filter(visible=True).click()
    app.shot(f"{tag}-3-text")
    submit = first.get_by_role("button", name="提交")
    submit.evaluate("b => { b.click(); b.click(); b.form.requestSubmit(); }")
    second = app.forms.nth(1)
    expect(second.locator(".form-title")).to_have_text("发布方式确认")
    confirms = calls("chat/confirm")
    assert len(confirms) == 1, f"重复提交：{len(confirms)}"
    body = confirms[0]["body"]
    assert [f["answer"] for f in body["fields"]][0].startswith("方案B")
    assert body["fields"][1]["answer"] == "知识卡片, 随堂小测验, 弹幕互动", body["fields"][1]
    assert body["fields"][2]["answer"] == "面向本科生，课堂演示 15 分钟"
    assert body["autoFill"] is False and body["formId"].startswith("F1-") and body["createdAt"]
    expect(first.locator(".form-badge")).to_have_text("已提交")
    expect(first.locator(".form-summary")).to_contain_text("弹幕互动")
    expect(app.notice).to_contain_text("等待你选择")
    app.shot(f"{tag}-4-second-form")

    # 第二张表单全程用键盘
    radios = second.locator("input[type=radio]")
    radios.nth(0).focus()
    page.keyboard.press("ArrowDown")
    expect(radios.nth(1)).to_be_checked()
    page.keyboard.press("Enter")
    expect(app.feed).to_contain_text("网页生成完成")
    expect(second.locator(".form-summary")).to_contain_text("不需要")
    assert len(calls("chat/confirm")) == 2
    assert len(calls("timereset")) == 2, "每张表单应只暂停一次"
    assert all(c["body"]["reset"] is False for c in calls("timereset"))

    tool_block = app.feed.locator(".tool-block").last
    assert not tool_block.evaluate("node => node.open"), "工具过程默认应折叠"
    tool_block.locator("summary").first.click()
    expect(app.feed.locator(".tool-name", has_text="处理当前任务")).to_have_count(1)
    expect(app.feed.locator(".tool-name", has_text="询问用户")).to_have_count(0)
    assert "SECRET" not in page.content(), "工具参数泄露到页面"
    expect(app.feed.locator(".reply-refs")).to_contain_text("应急预案教材")
    expect(app.feed.locator(".msg-sender").last).to_have_text("HTML网页生成专家")
    expect(app.notice).to_be_hidden()

    card = app.feed.locator(".artifact-card")
    expect(card).to_have_count(1)
    expect(card.locator(".artifact-title")).to_have_text("防汛演练互动页")
    link = card.get_by_role("link", name="打开网页")
    assert link.get_attribute("target") == "_blank" and link.get_attribute("rel") == "noopener noreferrer"
    expect(card.locator("iframe")).to_have_count(0)
    card.get_by_role("button", name="复制链接").click()
    assert page.evaluate("navigator.clipboard.readText()") == mock_server.ARTIFACT
    card.locator("summary").click()
    expect(card.locator("iframe")).to_have_attribute("sandbox", "allow-scripts")
    expect(card.frame_locator("iframe").locator("#p")).to_have_text("沙箱隔离")
    card.scroll_into_view_if_needed()
    time.sleep(0.3)
    app.shot(f"{tag}-5-artifact")
    app.feed.locator(".reason-block summary").first.click()
    page.locator("#messageFeed").evaluate("n => n.scrollTo(0, 0)")
    time.sleep(0.2)
    app.shot(f"{tag}-6-top")
    assert no_overflow(app), "出现横向溢出"


def confirm_fail(app, tag):
    app.open()
    app.send("确认失败场景")
    form = app.forms.nth(0)
    pick(form, "学生")
    form.get_by_role("button", name="提交").click()
    expect(form.locator(".form-error")).to_have_text("提交失败：表单处理失败")
    expect(form.locator("input[type=radio]").nth(1)).to_be_checked()
    expect(app.notice).to_contain_text("等待你选择")
    app.shot(f"{tag}-confirm-failed")
    form.get_by_role("button", name="重试提交").click()
    expect(app.feed).to_contain_text("你选的是：学生。")
    assert len(calls("chat/confirm")) == 2


def drop_after_confirm(app, tag):
    app.open()
    app.send("提交后掉线场景")
    form = app.forms.nth(0)
    pick(form, "学生")
    form.get_by_role("button", name="提交").click()
    expect(app.feed).to_contain_text("后半段：处理完成。")
    assert len(calls("chat/confirm")) == 1, "掉线后不应再次提交表单"
    assert len(calls("chat/resume")) == 1
    assert app.feed.inner_text().count("前半段") == 1
    expect(form.locator(".form-badge")).to_have_text("已提交")
    expect(app.notice).to_be_hidden()


def real_drop(app, tag):
    """模拟服务不写结束块时，浏览器应当读到错误（而非正常 EOF）。"""
    app.open()
    result = app.page.evaluate("""async () => {
      const api = await import('./assets/js/expert-api.js');
      const run = async (prompt) => (await api.streamExpertChat('/api', {
        userNid: 'userMock01', assistantNid: 'demoHost01', prompt, sessionId: 'probe00001' })).terminalEvent;
      return [await run('中途断线场景'), await run('单题表单场景')];
    }""")
    assert result == ["DROPPED", "EOF"], result


def midstream_disconnect(app, tag):
    app.open()
    app.page.evaluate("""() => {
      window.__notices = [];
      new MutationObserver(() => window.__notices.push(document.getElementById('streamNoticeText').textContent))
        .observe(document.getElementById('streamNoticeText'), { childList: true, characterData: true, subtree: true });
    }""")
    app.send("中途断线场景")
    process = app.feed.locator(".tool-block").first
    assert not process.evaluate("node => node.open"), "执行过程默认应折叠"
    process.locator("summary").first.click()
    summary = app.feed.locator(".reason-block summary").first
    summary.click()
    app.page.evaluate("window.__reason = document.querySelector('.reason-block')")
    expect(app.feed).to_contain_text("最终结果：网页已生成。", timeout=15000)
    expect(app.notice).to_be_hidden()
    text = app.feed.inner_text()
    assert text.count("阶段一结论") == 1 and text.count("最终结果") == 1, text
    assert process.evaluate("node => node.open"), "续接不应关闭用户展开的过程"
    expect(process.locator(':scope > summary')).to_have_text('查看处理记录')
    expect(process.locator('.tool-name')).to_have_text([
        '核对任务要求', '处理当前任务', '整理交付文件', '处理当前任务',
    ])
    expect(process.locator('.tool-item.is-running')).to_have_count(0)
    assert app.page.evaluate("window.__reason.isConnected && window.__reason.open"), "展开的思考区块被重建"
    expect(app.feed.locator(".reason-block").first).to_contain_text("用户要做一个互动网页")
    expect(app.feed.locator(".gap-note")).to_have_count(0)
    assert any("连接中断，正在恢复" in n for n in app.page.evaluate("window.__notices"))
    resumes = calls("chat/resume")
    assert len(resumes) == 2 and all(r["lastEventId"] is None for r in resumes), resumes
    app.shot(f"{tag}-resumed")


def resume_exhausted(app, tag):
    app.open()
    app.send("续接用尽场景")
    note = app.feed.locator(".msg-note")
    expect(note).to_contain_text("暂时没能恢复", timeout=15000)
    assert len(calls("chat/resume")) == 5, len(calls("chat/resume"))
    expect(app.page.locator("#btnStop")).to_have_text("停止任务")
    app.page.fill("#composerInput", "任务进行中不能再发")
    expect(app.page.locator("#btnSend")).to_be_disabled()
    app.page.press("#composerInput", "Enter")
    assert len(calls("chat/stream")) == 1
    app.page.fill("#composerInput", "")
    app.shot(f"{tag}-detached")
    mock_server.STATE["flags"]["resume_ok"] = True
    note.get_by_role("button", name="继续接收").click()
    expect(app.feed).to_contain_text("续接成功，任务完成。")
    expect(app.feed.locator(".msg-note")).to_be_hidden()
    expect(app.page.locator("#btnStop")).to_be_hidden()


def reload_restores(app, tag):
    app.open()
    app.send("慢任务场景")
    expect(app.feed.locator(".tool-block")).to_have_count(1)
    assert not app.feed.locator(".tool-block").first.evaluate("node => node.open")
    app.page.reload()
    expect(app.page.locator("#viewWorkbench")).to_be_visible()
    expect(app.feed.locator(".msg-row.is-user")).to_contain_text("慢任务场景")
    expect(app.feed.locator(".tool-block")).to_have_count(1)
    assert not app.feed.locator(".tool-block").first.evaluate("node => node.open")
    expect(app.page.locator("#btnSend")).to_be_disabled()
    mock_server.STATE["flags"]["release"] = True
    expect(app.feed).to_contain_text("慢任务完成。")
    expect(app.page.locator("#btnStop")).to_be_hidden()
    count = len(calls("chat/resume"))
    app.page.reload()
    expect(app.page.locator("#viewWorkbench")).to_be_visible()
    time.sleep(1)
    assert len(calls("chat/resume")) == count, "已完成的轮次不应再续接"


def manual_stop(app, tag):
    app.open()
    app.send("长任务场景")
    expect(app.page.locator("#btnStop")).to_have_text("停止生成")
    expect(app.feed.locator(".tool-block")).to_have_count(1)
    assert not app.feed.locator(".tool-block").first.evaluate("node => node.open")
    app.page.locator("#btnStop").click()
    expect(app.feed.locator(".msg-note")).to_contain_text("已手动停止")
    expect(app.page.locator("#btnStop")).to_be_hidden()
    abandoned = calls("chat/abandoned")
    assert [a["body"] for a in abandoned] == [{"traceId": calls("chat/stream")[0]["body"]["traceId"]}]
    time.sleep(1.2)
    app.page.reload()
    expect(app.page.locator("#viewWorkbench")).to_be_visible()
    time.sleep(1)
    assert not calls("chat/resume"), "手动停止后不应自动续接"


def stop_failed(app, tag):
    app.open()
    app.send("停止失败场景")
    expect(app.feed.locator(".tool-block")).to_have_count(1)
    assert not app.feed.locator(".tool-block").first.evaluate("node => node.open")
    app.page.locator("#btnStop").click()
    expect(app.feed.locator(".msg-note")).to_contain_text("后台可能仍在执行")
    expect(app.page.locator(".toast.is-error")).to_contain_text("后台可能仍在执行")
    app.page.fill("#composerInput", "x")
    expect(app.page.locator("#btnSend")).to_be_disabled()
    app.shot(f"{tag}-stop-failed")
    time.sleep(0.8)
    assert not calls("chat/resume")
    app.page.locator("#btnNewSession").click()
    expect(app.feed.locator(".msg-row")).to_have_count(0)
    expect(app.page.locator("#btnSend")).to_be_enabled()


def stop_while_awaiting(app, tag):
    app.open()
    app.send("单题表单场景")
    form = app.forms.nth(0)
    expect(app.page.locator("#btnStop")).to_have_text("停止等待")
    app.page.locator("#btnStop").click()
    expect(form.locator(".form-result-note")).to_contain_text("你结束了本轮")
    expect(app.notice).to_be_hidden()
    assert len(calls("chat/abandoned")) == 1 and not calls("chat/confirm") and not calls("chat/resume")


def new_session_while_awaiting(app, tag):
    app.open()
    app.send("单题表单场景")
    expect(app.forms).to_have_count(1)
    app.page.locator("#btnNewSession").click()
    expect(app.feed.locator(".msg-row")).to_have_count(0)
    expect(app.page.locator("#btnStop")).to_be_hidden()
    app.send("直接问一句")
    expect(app.feed).to_contain_text("的回答。")
    streams = calls("chat/stream")
    first, second = (s["body"]["metaData"]["sessionId"] for s in streams)
    assert first and second and first != second
    assert all(s["body"]["metaData"]["clearSession"] is False for s in streams)
    assert len(calls("chat/abandoned")) == 1


def expiry_resumes(app, tag):
    app.open()
    app.send("超时续接场景")
    form = app.forms.nth(0)
    expect(form.locator(".form-badge")).to_contain_text("剩余")
    expect(form.locator(".form-badge")).to_have_text("已超时", timeout=12000)
    expect(form.locator(".form-result-note")).to_have_text("已超时，平台已按建议选项继续。")
    expect(form.locator("input")).to_have_count(0)
    expect(app.feed).to_contain_text("已按建议选项“老师”继续处理。")
    expect(app.forms).to_have_count(1)
    assert app.feed.inner_text().count("开始之前先确认一个信息") == 1
    assert not calls("chat/confirm") and len(calls("chat/resume")) == 1
    app.shot(f"{tag}-expired")


def expiry_without_resume(app, tag):
    app.open()
    app.send("超时无续接场景")
    note = app.feed.locator(".msg-note")
    expect(note).to_contain_text("表单已超时", timeout=15000)
    assert not calls("chat/confirm")
    assert len(calls("chat/resume")) == 5, "202 之后应按退避继续尝试"
    app.page.fill("#composerInput", "任务状态不明时不能发送")
    expect(app.page.locator("#btnSend")).to_be_disabled()
    note.get_by_role("button", name="刷新本会话历史").click()
    expect(app.page.locator(".toast").last).to_contain_text("还没有本轮的完成记录")
    expect(note).to_contain_text("表单已超时")
    mock_server.STATE["flags"]["history_ready"] = True
    note.get_by_role("button", name="刷新本会话历史").click()
    expect(app.feed).to_contain_text("历史记录：平台已按建议选项继续完成。")
    expect(app.page.locator("#btnSend")).to_be_enabled()
    expect(app.page.locator("#btnStop")).to_be_hidden()


def expiry_late_resume(app, tag):
    app.open()
    app.send("超时晚续接场景")
    expect(app.feed).to_contain_text("晚到的续接内容。", timeout=15000)
    assert len(calls("chat/resume")) == 2 and not calls("chat/confirm")
    expect(app.forms.nth(0).locator(".form-badge")).to_have_text("已超时")
    expect(app.page.locator("#btnStop")).to_be_hidden()
    expect(app.feed.locator(".msg-note")).to_be_hidden()


def replayed_form_open_stream(app, tag):
    app.open()
    app.send("重播保持场景")
    form = app.forms.nth(0)
    expect(form.locator(".form-badge")).to_contain_text("剩余")
    expect(form.locator(".form-badge")).to_have_attribute("aria-live", "off")
    expect(app.notice).to_contain_text("等待你选择")
    expect(app.page.locator("#btnStop")).to_have_text("停止等待")
    pick(form, "学生")
    form.get_by_role("button", name="提交").click()
    expect(app.feed).to_contain_text("你选的是：学生。")
    assert len(calls("chat/confirm")) == 1


def stop_while_submitting(app, tag):
    app.open()
    app.send("单题表单场景")
    form = app.forms.nth(0)
    pick(form, "学生")
    form.get_by_role("button", name="提交").click()
    app.page.locator("#btnStop").click()
    expect(form.locator(".form-result-note")).to_contain_text("尚未确认")
    expect(form.locator(".form-summary")).to_contain_text("提交结果未确认")
    expect(app.page.locator("#btnStop")).to_be_hidden()


def pause_keeps_form(app, tag):
    app.open()
    app.send("单题表单场景")
    form = app.forms.nth(0)
    pick(form, "学生")
    expect(form.locator(".form-badge")).to_have_text("已暂停计时")
    time.sleep(6)
    expect(form.locator(".form-badge")).to_have_text("已暂停计时")
    form.get_by_role("button", name="提交").click()
    expect(app.feed).to_contain_text("你选的是：学生。")
    assert len(calls("timereset")) == 1 and not calls("chat/resume")


def pause_failed(app, tag):
    app.open()
    app.send("暂停失败场景")
    form = app.forms.nth(0)
    pick(form, "学生")
    expect(form.locator(".form-badge")).to_contain_text("仍在倒数")
    expect(form.locator(".form-timer-note")).to_contain_text("暂停失败，平台仍在倒数")
    app.shot(f"{tag}-pause-failed")
    expect(form.locator(".form-badge")).to_have_text("已超时", timeout=12000)
    assert not calls("chat/confirm")


def heartbeat_only(app, tag):
    app.open()
    app.send("只有心跳场景")
    form = app.forms.nth(0)
    pick(form, "学生")
    form.get_by_role("button", name="提交").click()
    expect(app.notice).to_contain_text("仍在处理", timeout=12000)
    expect(app.page.locator("#btnStop")).to_be_visible()
    app.shot(f"{tag}-long-wait")
    app.page.locator("#btnStop").click()
    expect(app.page.locator("#btnStop")).to_be_hidden()
    assert len(calls("chat/confirm")) == 1


def reload_pending_form(app, tag):
    app.open()
    app.send("刷新待答场景")
    pick(app.forms.nth(0), "学生")
    expect(app.forms.nth(0).locator(".form-badge")).to_have_text("已暂停计时")
    app.page.reload()
    expect(app.page.locator("#viewWorkbench")).to_be_visible()
    form = app.forms.nth(0)
    expect(form.locator(".form-badge")).to_have_text("已暂停计时")
    expect(app.notice).to_contain_text("等待你选择")
    pick(form, "学生")
    form.get_by_role("button", name="提交").click()
    expect(app.feed).to_contain_text("你选的是：学生。")
    assert len(calls("chat/confirm")) == 1 and len(calls("timereset")) == 1


def reload_replayed_form(app, tag):
    app.open()
    app.send("刷新重播场景")
    expect(app.forms).to_have_count(1)
    app.page.reload()
    expect(app.page.locator("#viewWorkbench")).to_be_visible()
    form = app.forms.nth(0)
    expect(form.locator(".form-title")).to_have_text("演示对象确认")
    expect(form.locator(".form-badge")).to_contain_text("剩余")
    expect(app.notice).to_contain_text("等待你选择")
    pick(form, "学生")
    form.get_by_role("button", name="提交").click()
    expect(app.feed).to_contain_text("你选的是：学生。")
    assert len(calls("chat/resume")) == 1 and len(calls("chat/confirm")) == 1
    assert app.feed.inner_text().count("开始之前先确认一个信息") == 1


def hostile_text(app, tag):
    app.open()
    app.send(f"恶意内容场景 {mock_server.EVIL}")
    form = app.forms.nth(0)
    expect(form.locator(".form-title")).to_have_text(f"标题{mock_server.EVIL}")
    expect(form.locator(".form-question")).to_have_text(f"题目{mock_server.EVIL}")
    pick(form, "选项<img")
    form.get_by_role("button", name="提交").click()
    expect(app.feed).to_contain_text(f"你选的是：选项{mock_server.EVIL}")
    expect(form.locator(".form-summary")).to_contain_text(mock_server.EVIL)
    assert app.page.evaluate("window.__xss === undefined"), "脚本注入"
    assert app.page.locator("#messageList img[src='x']").count() == 0


def oss_artifact(app, tag):
    app.open()
    ask(app, "生成 OSS 网页")
    card = app.feed.locator(".artifact-card")
    expect(card).to_have_count(1)
    expect(card.locator(".artifact-title")).to_have_text("批注转交测试")
    assert no_overflow(app)
    app.shot(f"{tag}-card")
    with app.page.expect_popup() as opened:
        card.get_by_role("link", name="打开网页").click()
    expect(opened.value).to_have_url(mock_server.OSS_ARTIFACT)
    opened.value.close()
    card.locator("summary").click()
    expect(card.locator("iframe")).to_have_attribute("src", mock_server.OSS_ARTIFACT)
    expect(card.locator("iframe")).to_have_attribute("sandbox", "allow-scripts")
    expect(card.frame_locator("iframe").locator("#p")).to_have_text("沙箱隔离")
    card.scroll_into_view_if_needed()
    assert no_overflow(app)
    app.shot(f"{tag}-preview")
    card.get_by_role("button", name="复制链接").click()
    assert app.page.evaluate("navigator.clipboard.readText()") == mock_server.OSS_ARTIFACT


def markdown_text(app, tag):
    """编号识别不能改动正文：顿号后面还是数字时，是列举，不是序号。"""
    app.open()
    render = """async (text) => {
      const { renderMarkdownSafe } = await import('./assets/js/markdown.js');
      const box = document.createElement('div');
      renderMarkdownSafe(box, text);
      return [box.querySelectorAll('ol').length, box.textContent];
    }"""
    for text in ("1、2、3 关都要做完才算通过", "3、4 关合并", "2024、2025 两届学生"):
        assert app.page.evaluate(render, text) == [0, text], text
    assert app.page.evaluate(render, "1、先读案情\n2、再做判断") == [1, "先读案情再做判断"]
    assert app.page.evaluate(render, "1. 先读案情\n2. 再做判断") == [1, "先读案情再做判断"]


def switch_experts(app, tag):
    app.open()
    page = app.page
    app.send("长任务场景")
    expect(app.feed.locator(".tool-block")).to_have_count(1)
    assert not app.feed.locator(".tool-block").first.evaluate("node => node.open")
    web = page.locator("#expertList .expert-item", has_text="HTML网页生成专家")
    case = page.locator("#expertList .expert-item", has_text="案例分析专家")
    web.click()
    expect(app.feed.locator(".msg-row")).to_have_count(0)
    expect(page.locator("#btnStop")).to_be_hidden()
    app.send("给网页专家的问题")
    expect(app.feed).to_contain_text("我是HTML网页生成专家。")
    expect(app.feed).not_to_contain_text("长任务场景")
    page.locator("#btnSelectAutoRouter").click()
    expect(app.feed).to_contain_text("长任务场景")
    expect(app.feed).not_to_contain_text("给网页专家的问题")
    expect(page.locator("#btnStop")).to_be_visible()
    bodies = [s["body"]["metaData"] for s in calls("chat/stream")]
    assert bodies[0]["sessionId"] != bodies[1]["sessionId"]
    assert bodies[0]["subAgentNIds"] == [] and bodies[1]["subAgentNIds"] == ["expertWeb01"]

    # 历史查询途中切走，结果只能落在原会话
    web.click()
    expect(page.locator("#btnStop")).to_be_hidden()  # 本轮结束后才允许拉取历史
    mock_server.STATE["flags"]["history_delay"] = 1.2
    page.locator("#btnLoadHistory").click()
    case.click()
    time.sleep(2)
    expect(app.feed.locator(".msg-row")).to_have_count(0)
    web.click()
    expect(app.feed).to_contain_text("历史回答：给网页专家的问题")
    history = calls("chat/history")[-1]["body"]
    assert history["sessionId"] == bodies[1]["sessionId"]


def attachment_flow(app, tag):
    page = app.page
    app.open()
    box = page.locator('#composerInput')
    cards = page.locator('.attachment-card')
    send = page.locator('#btnSend')
    uploads = []

    def upload(route):
        uploads.append(route.request)
        if len(uploads) == 2:
            return route.fulfill(json={'code': 500, 'msg': '模拟失败'})
        return route.fulfill(json={'code': 200, 'data': {
            'fileId': f'file{len(uploads)}', 'ossUrl': f'https://example.org/{len(uploads)}'}})

    page.route('**/basic-resource/file/easy/upload', upload)
    with page.expect_file_chooser() as chooser:
        page.get_by_role('button', name='添加本地文件').click()
    assert chooser.value.is_multiple()
    chooser.value.set_files({'name': '能力训练需求.docx', 'mimeType': 'application/octet-stream', 'buffer': training_docx()})
    expect(cards).to_have_count(1)
    expect(send).to_be_enabled()
    box.evaluate('''el => {
      const dt = new DataTransfer();
      for (const name of ['选题方向.pdf','选题方向.pdf','删除.txt','不支持.exe'])
        dt.items.add(new File(['test'],name,{lastModified: 123}));
      for(const type of ['dragover','drop']) {
        const event = new DragEvent(type,{bubbles:true,cancelable:true,dataTransfer:dt});
        el.dispatchEvent(event);
        if (!event.defaultPrevented) throw Error('unhandled drop');
      }
    }''')
    expect(cards).to_have_count(3)
    page.get_by_role('button', name='移除 删除.txt').click()
    expect(cards).to_have_count(2)
    box.fill('请根据附件设计训练流程，先不搭建。')
    app.shot(tag)
    assert no_overflow(app) and not uploads and not calls('chat/stream')
    box.press('Enter')
    expect(cards.last).to_contain_text('上传失败')
    expect(box).to_have_value('请根据附件设计训练流程，先不搭建。')
    assert not calls('chat/stream')
    send.click()
    expect(app.feed).to_contain_text('附件：选题方向.pdf')
    expect(app.feed).to_contain_text('我是')
    expect(cards).to_have_count(0)
    assert len(uploads) == 3 and all('multipart/form-data; boundary=' in r.headers['content-type'] for r in uploads)
    req, = calls('chat/stream')
    assert req['body']['userInput'] == '请根据附件设计训练流程，先不搭建。'
    assert 'fileInfos' not in req['body']
    files = req['body']['metaData']['fileInfos']
    assert [(f['fileName'], f['fileNid']) for f in files] == [('能力训练需求.docx','file1'),('选题方向.pdf','file3')]
    assert files[1] == {'fileNid':'file3','fileName':'选题方向.pdf','fileUrl':'https://example.org/3'}
    expect(page.locator('#btnStop')).to_be_hidden()
    app.send('普通问题')
    expect(app.feed.locator('.is-user')).to_have_count(2)
    expect(page.locator('#btnStop')).to_be_hidden()
    assert 'fileInfos' not in calls('chat/stream')[-1]['body']
    assert 'fileInfos' not in calls('chat/stream')[-1]['body']['metaData']


def attachment_isolation(app, tag):
    page = app.page
    app.open()
    cards = page.locator('.attachment-card')
    held = []
    page.route('**/basic-resource/file/easy/upload', lambda route: held.append(route))
    page.locator('#attachmentInput').set_input_files({'name':'仅本轮.txt','mimeType':'text/plain','buffer':b'test'})
    page.locator('#btnRoleStudent').click()
    expect(cards).to_have_count(0)
    page.locator('#btnRoleTeacher').click()
    expect(cards).to_have_count(1)
    page.locator('#expertList [data-expert-nid="expertCase1"]').click()
    expect(cards).to_have_count(0)
    page.locator('#btnSelectAutoRouter').click()
    expect(cards).to_have_count(1)
    with page.expect_request('**/basic-resource/file/easy/upload'):
        page.locator('#btnSend').click()
    expect(page.locator('#btnStop')).to_have_text('取消上传')
    page.locator('#composerInput').press('Enter')
    page.locator('#btnStop').click()
    expect(cards).to_contain_text('待发送')
    assert len(held) == 1
    held[0].abort()
    page.locator('#btnNewSession').click()
    expect(cards).to_have_count(0)
    assert not calls('chat/abandoned') and not calls('chat/stream')
    page.locator('#expertList [data-expert-nid="expertCase1"]').click()
    page.route('**/basic-resource/file/easy/upload', lambda route: route.fulfill(json={
        'code': 200, 'data': {'fileId':'file4','ossUrl':'https://example.org/4'}}))
    page.locator('#attachmentInput').set_input_files({'name':'案例.txt','mimeType':'text/plain','buffer':b'test'})
    page.locator('#btnSend').click()
    expect(app.feed).to_contain_text('我是')
    req, = calls('chat/stream')
    assert req['body']['metaData']['subAgentNIds'] == ['expertCase1']
    assert req['body']['metaData']['fileInfos'] == [{'fileNid':'file4','fileName':'案例.txt','fileUrl':'https://example.org/4'}]


def training_starters(app, tag):
    from unittest.mock import patch
    light, full = 'TejRMCbYQw', 'CH0Mnvas2S'
    page = app.page
    box = page.locator('#composerInput')
    cards = page.locator('.starter-btn')

    def sidebar_click(selector):
        if page.locator('#btnOpenSidebar').is_visible() and not page.locator('#drawerBackdrop').is_visible():
            page.locator('#btnOpenSidebar').click()
        page.locator(selector).click()

    with patch.dict(mock_server.EXPERTS, {light: '训练专家--轻量化', full: '训练专家'}):
        app.open()
        sidebar_click(f'#expertList [data-expert-nid="{light}"]')
        expect(page.locator('#starterLabel')).to_contain_text('训练任务模板')
        expect(cards).to_have_count(3)
        expect(cards.nth(2)).to_contain_text('口语训练')
        if page.locator('#btnOpenSidebar').is_visible():
            page.wait_for_function("document.getElementById('expertSidebar').getBoundingClientRect().right <= 1")
        app.shot(tag)
        assert no_overflow(app)
        cards.first.click()
        expect(box).to_have_value(re.compile('知识库.*能力训练需求文档.*先不搭建'))
        assert box.evaluate('e => e.value.slice(e.selectionStart, e.selectionEnd)') == '____'
        cards.nth(1).click()
        expect(box).to_have_value(re.compile('确认.*搭建能力训练.*发布到教师课程库'))
        page.keyboard.insert_text('示范大学')
        draft = box.input_value()
        assert '示范大学' in draft
        cards.nth(2).click()
        expect(box).to_have_value(draft)
        box.press('Enter')
        assert box.evaluate('e => e.value.slice(e.selectionStart, e.selectionEnd)') == '____'
        sidebar_click(f'#expertList [data-expert-nid="{full}"]')
        expect(box).to_have_value('')
        expect(cards.nth(2)).to_contain_text('分支')
        cards.nth(2).click()
        expect(box).to_have_value(re.compile('分支.*先不搭建'))
        sidebar_click('#btnRoleStudent')
        expect(page.locator('#starterLabel')).to_contain_text('快捷试探问题')
        expect(box).to_have_value('')
        sidebar_click('#btnRoleTeacher')
        expect(box).to_have_value(re.compile('分支'))
        sidebar_click('#expertList [data-expert-nid="expertCase1"]')
        expect(cards.first).to_contain_text('请简单介绍')
        expect(box).to_have_value('')
        sidebar_click(f'#expertList [data-expert-nid="{light}"]')
        expect(box).to_have_value(draft)
        assert not calls('chat/stream')
        box.fill(draft.replace('____', '酒店管理'))
        page.locator('#btnSend').click()
        expect(app.feed).to_contain_text('我是训练专家--轻量化。')
        assert [r['body']['metaData']['subAgentNIds'] for r in calls('chat/stream')] == [[light]]


def attachment_send_failure(app, tag):
    """平台明确拒绝时退回附件和文字，重发不重复上传；期间新加的文件不被覆盖。"""
    page = app.page
    app.open()
    box = page.locator('#composerInput')
    cards = page.locator('.attachment-card')
    text_file = {'name': '需求.txt', 'mimeType': 'text/plain', 'buffer': b'test'}
    held = []

    def hold(route):
        held.append(route)

    def send_and_hold():
        count = len(held)
        page.locator('#btnSend').click()
        expect(cards).to_have_count(0)
        expect(box).to_have_value('')
        for _ in range(50):
            if len(held) > count:
                return held[-1]
            page.wait_for_timeout(50)
        raise AssertionError('没有发出对话请求')

    page.route('**/chat/stream', hold)
    page.locator('#attachmentInput').set_input_files(text_file)
    box.fill('请看附件')
    send_and_hold().fulfill(status=500, json={'code': 500, 'msg': '模拟拒绝'})
    expect(app.feed).to_contain_text('模拟拒绝')
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text('已上传')
    expect(box).to_have_value('请看附件')

    # 等待期间切到别的专家：附件退回原会话，不出现在当前专家
    route = send_and_hold()
    page.locator('#expertList [data-expert-nid="expertCase1"]').click()
    route.fulfill(status=500, json={'code': 500, 'msg': '模拟拒绝'})
    page.wait_for_timeout(300)
    expect(cards).to_have_count(0)
    expect(box).to_have_value('')
    page.locator('#btnSelectAutoRouter').click()
    expect(cards).to_have_count(1)

    # 等待期间加了新文件：保留新文件
    box.fill('再试一次')
    route = send_and_hold()
    page.locator('#attachmentInput').set_input_files({**text_file, 'name': '新文件.txt'})
    route.fulfill(status=500, json={'code': 500, 'msg': '模拟拒绝'})
    expect(page.locator('#btnStop')).to_be_hidden()
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text('新文件.txt')
    assert len(calls('easy/upload')) == 1

    # 网络中断时平台可能已收到：不退回，保留续接入口
    route = send_and_hold()
    route.abort()
    expect(app.feed).to_contain_text('继续接收')
    expect(cards).to_have_count(0)

    page.unroute('**/chat/stream', hold)
    page.locator('#attachmentInput').set_input_files(text_file)
    box.fill('最后一次')
    page.locator('#btnSend').click()
    expect(app.feed).to_contain_text('我是')
    expect(cards).to_have_count(0)
    req, = calls('chat/stream')
    assert [f['fileName'] for f in req['body']['metaData']['fileInfos']] == ['需求.txt']


def draft_survives_reset(app, tag):
    """切换助教会重新初始化页面，训练草稿不能带到主助教，已发送的也不能再出现。"""
    from unittest.mock import patch
    light = 'TejRMCbYQw'
    page = app.page
    box = page.locator('#composerInput')

    def pick():
        page.locator(f'#expertList [data-expert-nid="{light}"]').click()

    def reconnect():
        page.locator('#btnOpenSwitchAssistant').click()
        page.click('#connectAssistant')
        expect(page.locator('#connectAssistant')).to_have_text('继续进入')
        page.click('#connectAssistant')
        expect(page.locator('#viewLoading')).to_be_hidden()
        expect(page.locator('#viewWorkbench')).to_be_visible()

    with patch.dict(mock_server.EXPERTS, {light: '训练专家--轻量化'}):
        app.open()
        box.fill('共享草稿')
        pick()
        expect(box).to_have_value('')
        page.locator('.starter-btn').nth(1).click()
        draft = box.input_value()
        assert '____' in draft
        reconnect()
        expect(box).to_have_value('共享草稿')
        pick()
        expect(box).to_have_value(draft)
        box.press('Enter')  # 空白项检查仍然有效
        assert box.evaluate('e => e.value.slice(e.selectionStart, e.selectionEnd)') == '____'
        assert not calls('chat/stream')

        # 初始化失败后重试，草稿仍归原专家
        failing = '**/console/v1/get-current-user-detail'
        page.locator('#btnOpenSwitchAssistant').click()
        page.click('#connectAssistant')
        expect(page.locator('#connectAssistant')).to_have_text('继续进入')
        page.route(failing, lambda route: route.fulfill(status=500, json={'code': 500, 'msg': '模拟失败'}))
        page.click('#connectAssistant')
        expect(page.locator('#viewAuth')).to_be_visible()
        page.unroute(failing)
        page.locator('#btnRetryAuth').click()
        expect(page.locator('#viewWorkbench')).to_be_visible()
        expect(box).to_have_value('共享草稿')
        pick()
        expect(box).to_have_value(draft)

        box.fill('已经发送的内容')
        page.locator('#btnSelectAutoRouter').click()
        pick()
        box.press('Enter')
        expect(app.feed).to_contain_text('我是')
        expect(page.locator('#btnStop')).to_be_hidden()
        reconnect()
        pick()
        expect(box).to_have_value('')


def sample_library(app, tag):
    """把正式样例库挂到模拟专家上，检查展示、填入输入框和切换专家。"""
    page = app.page
    library = json.loads((mock_server.ROOT / "assets/data/samples.json").read_text(encoding="utf-8"))
    library["expertNid"] = "expertWeb01"
    app.context.route("**/assets/data/samples.json", lambda r: r.fulfill(json=library))
    app.open()
    cards = page.locator(".sample-card")
    box = page.locator("#composerInput")
    expect(cards).to_have_count(0)
    expect(page.locator("#starterLabel")).to_contain_text("快捷试探问题")
    if page.locator("#btnOpenSidebar").is_visible():
        page.locator("#btnOpenSidebar").click()
    page.locator("#expertList .expert-item", has_text="HTML网页生成专家").click()
    box.fill('保留这份教案草稿')
    page.click('#chatCase')
    expect(page.locator('#caseDialog')).to_be_visible()
    page.click('#caseDialog button')
    expect(box).to_have_value('保留这份教案草稿')
    box.fill('')
    expect(cards).to_have_count(len(library["samples"]))
    expect(page.locator(".starter-btn")).to_have_text([p["label"] for p in library["prompts"]])
    page.wait_for_function("document.getElementById('messageFeed').scrollTop === 0")
    # 只展开第一类；点标题能展开其他类
    groups = page.locator(".sample-group")
    sizes = [len(list(g)) for _, g in itertools.groupby(library["samples"], key=lambda s: s["group"])]
    expect(groups).to_have_count(len(sizes))
    expect(page.locator(".sample-card:visible")).to_have_count(sizes[0])
    app.shot(f"{tag}-folded")
    for i in range(1, len(sizes)):
        groups.nth(i).locator("summary").click()
        expect(page.locator(".sample-card:visible")).to_have_count(sum(sizes[:i + 1]))
    assert no_overflow(app)
    app.shot(f"{tag}-expanded")
    page.locator("#messageFeed").evaluate("n => { n.scrollTop = 0; }")
    page.evaluate("document.querySelectorAll('.sample-thumb').forEach(n => { n.loading = 'eager'; })")
    page.wait_for_function("[...document.querySelectorAll('.sample-thumb')].every(n => n.complete && n.naturalWidth > 0)")
    link = cards.first.locator("a")
    assert link.get_attribute("href") == library["samples"][0]["link"] and link.get_attribute("rel") == "noopener noreferrer"
    app.shot(f"{tag}-top")

    cards.first.locator("button").click()
    expect(box).to_have_value(re.compile("参考样例《" + library["samples"][0]["title"]))
    assert page.evaluate("(() => { const t = document.getElementById('composerInput'); return t.value.slice(t.selectionStart, t.selectionEnd); })()") == "____"
    page.keyboard.type("应急管理概论")
    expect(box).to_have_value(re.compile("课程：应急管理概论\\n"))
    assert not calls("chat/stream"), "模板不应自动发送"
    # 用户写过的内容不被另一个模板覆盖
    page.locator(".starter-btn").first.click()
    expect(box).to_have_value(re.compile("应急管理概论"))
    # 没改过的模板可以直接换
    box.fill("")
    page.locator(".starter-btn").first.click()
    page.locator(".starter-btn").nth(1).click()
    expect(box).to_have_value(library["prompts"][1]["text"])
    page.locator("#messageFeed").hover()
    page.mouse.wheel(0, 60)
    time.sleep(0.3)
    expect(page.locator("#btnScrollBottom")).to_be_hidden()
    app.shot(f"{tag}-filled")
    assert no_overflow(app)

    box.press("Enter")
    expect(cards.first).to_be_hidden()
    expect(app.feed).to_contain_text("我是HTML网页生成专家。")
    assert calls("chat/stream")[0]["body"]["metaData"]["subAgentNIds"] == ["expertWeb01"]
    if page.locator("#btnOpenSidebar").is_visible():
        page.locator("#btnOpenSidebar").click()
    page.locator("#expertList .expert-item", has_text="案例分析专家").click()
    expect(cards).to_have_count(0)
    expect(page.locator(".starter-btn").first).to_contain_text("请简单介绍")


def sample_library_missing(app, tag):
    app.context.route("**/assets/data/samples.json", lambda r: r.fulfill(status=404))
    app.open()
    expect(app.page.locator(".starter-btn")).to_have_count(3)
    expect(app.page.locator("#sampleSection")).to_be_hidden()


def sent():
    body = calls("chat/stream")[-1]["body"]
    return {k: body[k] for k in ("modelName", "actMode", "chatMode", "userInput")} | {
        k: body["metaData"][k] for k in ("subAgentNIds", "abilityConfigs")}


def ask(app, text):
    """发一条并等回复结束，返回请求里的选项。"""
    count = len(calls("chat/stream"))
    app.send(text)
    expect(app.page.locator("#btnStop")).to_be_hidden()
    assert len(calls("chat/stream")) == count + 1
    return sent()


def send_options(app, tag):
    app.open()
    page = app.page
    mode, model, fast = (page.locator(s) for s in ("#modeSelect", "#modelSelect", "#btnFast"))
    expect(model).to_be_visible()
    assert model.locator("option").all_inner_texts() == ["Auto", "模型甲"]
    assert no_overflow(app)
    first = ask(app, "直接问一句")
    assert (first["modelName"], first["actMode"], first["chatMode"]) == ("Auto", "AUTO", "COMMON")

    model.select_option("mock-model-a")
    mode.select_option("PLAN")
    app.shot(f"{tag}-picked")
    picked = ask(app, "换个模型")
    assert (picked["modelName"], picked["actMode"], picked["chatMode"]) == ("mock-model-a", "PLAN", "COMMON")

    fast.click()
    expect(fast).to_have_attribute("aria-pressed", "true")
    expect(model).to_have_value("Auto")
    quick = ask(app, "极速问一句")
    assert (quick["modelName"], quick["chatMode"]) == ("Auto", "FAST")
    model.select_option("mock-model-a")
    expect(fast).to_have_attribute("aria-pressed", "false")

    # 刷新后保留；换了标签页也保留
    page.reload()
    expect(model).to_have_value("mock-model-a")
    expect(mode).to_have_value("PLAN")

    # 模型下架：退回 Auto 并提示，不把旧值发出去
    mock_server.STATE["flags"]["model_removed"] = True
    page.reload()
    expect(page.locator("#toastStack")).to_contain_text("已下架")
    expect(model).to_have_value("Auto")
    assert ask(app, "模型没了")["modelName"] == "Auto"


def expert_fixed_model(app, tag):
    app.open()
    page = app.page
    model = page.locator("#modelSelect")
    expect(model).to_be_visible()
    model.select_option("mock-model-a")
    page.fill("#composerInput", "")
    page.type("#composerInput", "帮我看看@案例")
    menu = page.locator("#composerMenu")
    expect(menu.locator("[role=option]")).to_have_count(1)
    app.shot(f"{tag}-menu")
    assert no_overflow(app)
    page.press("#composerInput", "Enter")
    expect(menu).to_be_hidden()
    assert not calls("chat/stream"), "选专家的 Enter 不应发送"
    expect(page.locator("#topbarTargetName")).to_have_text("案例分析专家")
    expect(page.locator("#composerInput")).to_have_value("帮我看看")
    expect(model).to_be_disabled()
    expect(model.locator("option")).to_have_text("此专家使用固定模型")
    expect(page.locator("#btnFast")).to_be_hidden()
    app.shot(f"{tag}-fixed")
    assert no_overflow(app)
    got = ask(app, "帮我看看")
    assert (got["modelName"], got["subAgentNIds"]) == ("Auto", ["expertCase1"])

    # 专家对话里 / 只是普通文字
    page.type("#composerInput", "/文献")
    expect(menu).to_be_hidden()
    page.fill("#composerInput", "")
    # 回到主助教，选择还在
    if page.locator("#btnOpenSidebar").is_visible():
        page.locator("#btnOpenSidebar").click()
    page.locator("#btnSelectAutoRouter").click()
    expect(model).to_be_enabled()
    expect(model).to_have_value("mock-model-a")


def mention_menu(app, tag):
    app.open()
    page = app.page
    box, menu = page.locator("#composerInput"), page.locator("#composerMenu")
    options = menu.locator("[role=option]")
    box.type("@")
    expect(options).to_have_count(2)  # 课程素材检索专家是独立页面，不列
    expect(options.nth(0)).to_have_attribute("aria-selected", "true")
    box.press("ArrowDown")
    expect(options.nth(1)).to_have_attribute("aria-selected", "true")
    box.press("ArrowDown")
    expect(options.nth(0)).to_have_attribute("aria-selected", "true")
    box.press("Escape")
    expect(menu).to_be_hidden()
    expect(box).to_have_value("@")
    # 没有匹配时不拦 Enter
    box.fill("")
    box.type("@没有这个人")
    expect(menu).to_be_hidden()
    box.fill("")
    box.type("联系 a@b")
    expect(menu).to_be_hidden()
    # 点选也可以，焦点留在输入框
    box.fill("")
    box.type("@")
    options.filter(has_text="HTML网页生成专家").click()
    expect(page.locator("#topbarTargetName")).to_have_text("HTML网页生成专家")
    expect(box).to_be_focused()
    expect(box).to_have_value("")
    box.type("@")
    expect(options).to_have_count(1)  # 当前专家不再列出


def skill_menu(app, tag):
    app.open()
    page = app.page
    box, menu, chip = (page.locator(s) for s in ("#composerInput", "#composerMenu", "#skillChip"))
    options = menu.locator("[role=option]")
    box.type("/")
    expect(options).to_have_count(2)
    app.shot(f"{tag}-menu")
    box.type("paper")
    expect(options).to_have_count(1)
    box.press("Tab")
    expect(chip).to_contain_text("/文献检索")
    expect(box).to_have_value("")
    expect(page.locator("#btnSend")).to_be_disabled()
    app.shot(f"{tag}-chip")
    assert no_overflow(app)
    got = ask(app, "找三篇")
    assert got["userInput"] == "/文献检索 找三篇"
    assert got["abilityConfigs"] == [{"abilityType": "SKILL", "abilityId": "skillPaper1"}]
    assert got["subAgentNIds"] == [mock_server.HOST_NID]
    expect(chip).to_be_hidden()
    assert ask(app, "再问一句")["abilityConfigs"] == []

    # 平台拒绝时退回技能和文字
    page.route("**/chat/stream", lambda r: r.fulfill(status=500, json={"code": 500, "msg": "模拟拒绝"}))
    box.type("/文献")
    box.press("Enter")
    app.send("再找三篇")
    expect(app.feed).to_contain_text("模拟拒绝")
    expect(chip).to_contain_text("/文献检索")
    expect(box).to_have_value("再找三篇")
    page.unroute("**/chat/stream")
    chip.get_by_role("button").click()
    expect(chip).to_be_hidden()

    # 学生端不能用教师技能
    box.fill("")
    box.type("/文献")
    box.press("Enter")
    expect(chip).to_be_visible()
    if page.locator("#btnOpenSidebar").is_visible():
        page.locator("#btnOpenSidebar").click()
    page.locator("#btnRoleStudent").click()
    expect(chip).to_be_hidden()
    if page.locator("#btnCloseSidebar").is_visible():
        page.locator("#btnCloseSidebar").click()
    box.fill("")
    box.type("/")
    expect(options).to_have_count(1)
    expect(options).to_contain_text("学习笔记")


def switches_off(app, tag):
    """助教在平台关闭了模型和模式切换。"""
    mock_server.STATE["flags"]["switches_off"] = True
    app.open()
    for selector in ("#modeSelect", "#modelSelect", "#btnFast"):
        expect(app.page.locator(selector)).to_be_hidden()
    got = ask(app, "直接问一句")
    assert (got["modelName"], got["actMode"], got["chatMode"]) == ("Auto", "AUTO", "COMMON")
    assert not calls("model/properties")


def mention_keeps_training_draft(app, tag):
    """训练专家有自己的草稿：带过去的文字接在后面，不覆盖。"""
    app.context.route("**/agentFullConfig**", with_training_expert)
    app.open()
    page = app.page
    box = page.locator("#composerInput")
    box.type("@训练")
    box.press("Enter")
    expect(page.locator("#topbarTargetName")).to_have_text("训练专家")
    box.fill("训练草稿")
    if page.locator("#btnOpenSidebar").is_visible():
        page.locator("#btnOpenSidebar").click()
    page.locator("#btnSelectAutoRouter").click()
    expect(box).to_have_value("")
    box.type("补充一句 @训练")
    box.press("Enter")
    expect(box).to_have_value("训练草稿\n补充一句")


def with_training_expert(route):
    response = route.fetch()
    data = response.json()
    data["data"]["subAgentVOS"].append(
        {"agentNid": "TejRMCbYQw", "name": "训练专家", "enabled": True, "permission": "TEACHER"})
    route.fulfill(response=response, json=data)


def materials_page(app, tag):
    app.open("materials.html")
    page = app.page
    expect(page.locator("#route")).to_contain_text("课程素材检索专家")
    page.fill("#course", "course0001")
    page.locator("#lookup button").click()
    expect(page.locator("#summary")).to_contain_text("应急管理概论")
    page.fill("#ask", "查找应急预案的教材原文")
    page.locator("#send").click()
    expect(page.locator("#review")).to_be_visible()
    expect(page.locator("#answer")).to_contain_text("应急预案应当明确组织体系")
    session = calls("chat/stream")[0]["body"]["metaData"]["sessionId"]
    assert session and calls("chat/history")[-1]["body"]["sessionId"] == session
    app.shot(f"{tag}-materials")


def training_docx():
    def paragraph(text, style="Normal"):
        return (f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
                f'<w:r><w:t>{text}</w:t></w:r></w:p>')

    def row(*values):
        return '<w:tr>' + ''.join(f'<w:tc>{paragraph(v)}</w:tc>' for v in values) + '</w:tr>'

    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + paragraph('预制菜包装设计', 'Title') + paragraph('多角色需求访谈 · 能力训练需求文档', 'Subtitle')
           + paragraph('一、训练目标', 'Heading1') + paragraph('将消费者的口头需求转化为可验证的包装要求。', 'Bullet')
           + paragraph('辨别密封、保护与配送条件分别解决什么问题。', 'Bullet')
           + paragraph('二、评价标准', 'Heading1') + '<w:tbl>' + row('评分项', '评价依据', '分值')
           + row('提问与追问', '能把顾虑追问到具体场景。', '30') + row('角色立场区分', '区分消费者与工艺顾问的立场。', '20')
           + row('需求转化', '能提出可验证的设计要求。', '30') + row('来源与边界', '注明来源与验证条件。', '20')
           + '</w:tbl></w:body></w:document>')
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as doc:
        doc.writestr('word/document.xml', xml)
    return data.getvalue()


def process_preview(app, tag):
    app.open()
    app.send('过程折叠')
    process = app.feed.locator('.tool-block')
    summary = process.locator(':scope > summary')
    steps = ['查找课程资料', '匹配训练模板', '核对训练方案']
    expect(summary).to_have_text('正在核对训练方案')
    expect(app.notice).to_have_text('正在核对训练方案')
    expect(process.locator('.tool-name').first).to_be_hidden()
    expect(app.feed.locator('.md-body')).to_be_visible()
    app.shot(f'{tag}-collapsed')
    summary.press('Enter')
    expect(process.locator('.tool-name')).to_have_text(steps)
    expect(process.locator('.tool-item.is-running')).to_contain_text('核对训练方案')
    assert '执行命令' not in process.text_content() and 'SECRET' not in app.page.content()
    app.shot(f'{tag}-progress')
    mock_server.STATE['flags']['release'] = True
    expect(app.feed.locator('.document-card')).to_be_visible()
    expect(summary).to_have_text('查看处理记录')
    expect(process.locator('.tool-name')).to_have_text(steps + ['生成训练需求文档'])
    expect(process.locator('.tool-item.is-running')).to_have_count(0)
    expect(process.locator('.tool-name').last).to_be_visible()
    assert 'SECRET' not in app.page.content() and no_overflow(app)
    app.shot(f'{tag}-open')
    summary.click()
    expect(app.feed.locator('.document-card')).to_be_visible()
    expect(app.feed.locator('.md-table')).to_be_visible()
    if app.page.locator('#btnOpenSidebar').is_visible():
        app.page.locator('#btnOpenSidebar').click()
    app.page.locator('#btnLoadHistory').click()
    expect(app.feed.locator('.system-divider')).to_contain_text('已同步')
    expect(summary).to_have_text('查看处理记录')
    expect(process.locator('.tool-name').first).to_be_hidden()
    expect(app.feed.locator('.document-card')).to_be_visible()
    summary.click()
    expect(process.locator('.tool-name')).to_have_text(steps + ['生成训练需求文档'])
    assert 'SECRET' not in app.page.content() and no_overflow(app)


def training_preview(app, tag):
    page = app.page
    requests = []

    def serve_word(route):
        requests.append(route.request.url)
        route.fulfill(body=training_docx() if len(requests) == 1 else b'invalid',
                      headers={'Access-Control-Allow-Origin': app.base})

    page.route('https://files.example.com/**', serve_word)
    app.open()
    app.send('帮我整理四关设计和评分标准')
    card = app.feed.locator('.document-card')
    table = app.feed.locator('.md-table')
    expect(table.locator('tbody tr')).to_have_count(4)
    expect(table.locator('thead th')).to_have_text(['关', '学生要做的动作', '过关证据'])
    expect(app.feed.locator('.md-body h3')).to_have_text(['四关设计', '请确认'])
    expect(app.feed.locator('.md-body ol li')).to_have_count(2)
    expect(card.locator('a')).to_have_attribute('href', mock_server.WORD_URL)
    assert not requests
    assert app.feed.evaluate('(el) => el.scrollWidth <= el.clientWidth')
    if page.viewport_size == MOBILE:
        assert app.feed.locator('.table-scroll').evaluate('(el) => el.scrollWidth > el.clientWidth')
        expect(app.feed.locator('.table-hint')).to_be_visible()
    else:
        expect(app.feed.locator('.table-hint')).to_be_hidden()
    card.scroll_into_view_if_needed()
    app.shot(f'{tag}-reply')
    card.locator('button').click()
    dialog = page.locator('dialog.document-preview')
    expect(dialog.locator('h1')).to_have_text('预制菜包装设计')
    expect(dialog.locator('.docx-bullet')).to_have_count(2)
    expect(dialog.locator('tbody tr')).to_have_count(4)
    assert requests == [mock_server.WORD_URL]
    app.shot(f'{tag}-docx')
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    page.reload()
    expect(page.locator('#viewWorkbench')).to_be_visible()
    if page.locator('#btnOpenSidebar').is_visible():
        page.locator('#btnOpenSidebar').click()
    page.locator('#btnLoadHistory').click()
    expect(table.locator('tbody tr')).to_have_count(4)
    card.locator('button').click()
    expect(dialog.locator('.document-status')).to_contain_text('请下载原件查看')
    expect(dialog.locator('a')).to_have_attribute('href', mock_server.WORD_URL)
    dialog.get_by_role('button', name='关闭预览').click()
    expect(dialog).to_have_count(0)


def onboarding(app, tag):
    from unittest.mock import patch
    page = app.page
    url = app.base + "/index.html?apiBase=/api"
    page.goto(url)
    expect(page.locator('#viewSetup')).to_be_visible()
    assert not calls('agentFullConfig')
    assert no_overflow(app)
    expect(page.locator('#casePanel')).to_be_visible()
    assert not page.locator('#caseDialog video').get_attribute('src')
    page.click('.case-cover')
    expect(page.locator('#caseDialog')).to_be_visible()
    expect(page.locator('#caseDialog video')).to_have_attribute('src', re.compile(r'/guide/case\.mp4$'))
    page.keyboard.press("Escape")
    expect(page.locator('#caseDialog')).to_be_hidden()
    page.click('#showSetup')
    advisor = page.locator('#advisorGuide video')
    expect(advisor).to_be_visible()
    expect(advisor).to_have_attribute('src', re.compile(r'/guide/advisor\.mp4$'))
    expect(page.locator('#engineerGuide')).to_be_hidden()
    assert no_overflow(app)
    app.shot(tag + '-advisor')
    page.click('#locateNid')
    page.wait_for_function("document.querySelector('#advisorGuide video').readyState > 0")
    page.click('#showEngineer')
    expect(page.locator('#advisorGuide')).to_be_hidden()
    page.click('#playGuide')
    expect(page.locator('#playGuide')).to_have_attribute('aria-label', '播放')
    page.click('#nextStep')
    expect(page.locator('#stepNumber')).to_contain_text('02')
    page.click('#prevStep')
    page.click('#expandGuide')
    page.click('#nextStep')
    assert page.evaluate('''() => {
        const focus = document.querySelector('#focusBox').getBoundingClientRect();
        return focus.left >= 0 && focus.right <= innerWidth;
    }''')
    page.keyboard.press("Escape")
    expect(page.locator('#viewSetup')).to_be_visible()
    page.click('#locateNid')
    expect(page.locator('#urlExample')).to_be_visible()
    page.click('#replayGuide')
    expect(page.locator('#stepNumber')).to_contain_text('01')
    field = page.locator('#inputAssistantNid')
    field.fill('https://pds.polymas.com/agent/detail?type=EXPERT&nid=Expert01')
    page.click('#connectAssistant')
    expect(page.locator('#switchAssistantError')).to_be_visible()
    assert not calls('agentFullConfig')
    field.fill('https://pds.polymas.com/agent/detail?type=AI_TEACHING_ASSISTANT&nid=MyHost01&tab=config')
    page.click('#connectAssistant')
    expect(page.locator('#expertChecks .missing')).to_have_count(3)
    assert calls('agentFullConfig')[-1]['query']['agentNid'] == ['MyHost01']
    assert no_overflow(app)
    with patch.dict(mock_server.EXPERTS, {'LrHWFazpXv':'HTML教学创意专家', 'TejRMCbYQw':'训练专家--轻量版', 'CH0Mnvas2S':'训练专家--完整版'}):
        page.click('#checkAgain')
        expect(page.locator('#expertChecks .enabled')).to_have_count(3)
        app.shot(tag)
        page.click('#connectAssistant')
        expect(page.locator('#viewWorkbench')).to_be_visible()
        assert 'assistantNid=MyHost01' in page.url
    page.goto(url)
    expect(page.locator('#viewWorkbench')).to_be_visible()
    expect(page.locator('#sidebarAssistantNid')).to_have_text('MyHost01')
    if page.locator('#btnOpenSidebar').is_visible():
        page.click('#btnOpenSidebar')
    page.click('#btnOpenSwitchAssistant')
    field.fill('AnotherHost')
    page.uncheck('#rememberAssistant')
    page.click('#connectAssistant')
    expect(page.locator('#connectAssistant')).to_have_text('继续进入')
    page.click('#connectAssistant')
    expect(page.locator('#sidebarAssistantNid')).to_have_text('AnotherHost')
    page.goto(url)
    expect(page.locator('#viewSetup')).to_be_visible()
    assert not calls('chat/stream')


def material_navigation(app, tag):
    page = app.page
    page.goto(app.base + "/materials.html")
    expect(page.locator('#course')).to_be_disabled()
    assert not calls('agentFullConfig')
    page.goto(app.base + '/index.html?apiBase=/api&assistantNid=Partner01')
    page.click('#openMaterials')
    expect(page.locator('#route')).to_contain_text('课程素材检索专家')
    assert calls('agentFullConfig')[-1]['query']['agentNid'] == ['Partner01']
    page.click('nav a')
    expect(page.locator('#sidebarAssistantNid')).to_have_text('Partner01')
    page.goto(app.base + '/index.html?apiBase=/api&assistantNid=NewHost01&expertNid=' + mock_server.FIXED_NID)
    expect(page.locator('#route')).to_contain_text('课程素材检索专家')
    assert calls('agentFullConfig')[-1]['query']['agentNid'] == ['NewHost01']


GUIDE = {"LrHWFazpXv": "HTML教学创意专家", "TejRMCbYQw": "训练专家--轻量版", "CH0Mnvas2S": "训练专家--完整版"}
REMEMBERED = "() => JSON.parse(localStorage.getItem('ewb.assistant.userMock01'))"


def set_host(*experts, nid=mock_server.HOST_NID):
    """设定助教里已有的推荐专家；传 NID 或完整记录。"""
    mock_server.STATE["flags"].setdefault("hosts", {})[nid] = [
        x if isinstance(x, dict) else {"agentNid": x, "enabled": True, "permission": "TEACHER"} for x in experts]


def open_import(app, nid=mock_server.HOST_NID):
    app.page.goto(f"{app.base}/import.html?apiBase=/api" + (f"&assistantNid={nid}" if nid else ""))
    return app.page


def confirm_import(page):
    page.click("#import")
    page.locator("#confirm").get_by_role("button", name="确认导入").click()


def writes():
    """逐条核对写入请求，返回每次要添加的专家。"""
    result = []
    for call in calls("ability/change"):
        body = call["body"]
        nids = [item["resourceNid"] for item in body["addItems"]]
        assert body == {"agentNid": body["agentNid"], "abilityType": "EXPERT", "removeNids": [], "addItems": [
            {"resourceNid": nid, "bindingSource": "BUILTIN", "permission": "TEACHER"} for nid in nids]}, body
        result.append(nids)
    return result


def import_shot(app, name):
    assert app.page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{name} 出现横向溢出"
    app.shot(name)


def import_all(app, tag):
    page = open_import(app)
    expect(page.locator("#assistant")).to_have_text("演示助教（demoHost01）")
    expect(page.locator("#account")).to_have_text("测试教师 · 模拟学校")
    expect(page.locator("#expertChecks small")).to_have_text(["未检测到"] * 3)
    expect(page.locator("#guard")).to_be_hidden()
    expect(page.locator("#enter")).to_be_hidden()
    expect(page.locator("#import")).to_have_text("一键导入 3 位专家")
    import_shot(app, f"{tag}-1-checked")

    dialog = page.locator("#confirm")
    page.click("#import")
    expect(page.locator("#confirmAssistant")).to_have_text("演示助教（demoHost01）")
    expect(page.locator("#confirmExperts")).to_have_text("\n".join(GUIDE.values()))
    expect(dialog).to_contain_text("教师")
    import_shot(app, f"{tag}-2-confirm")
    dialog.get_by_role("button", name="取消").click()
    page.click("#import")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(page.locator("#import")).to_be_enabled()
    assert not writes(), "取消后不应写入"

    page.click("#import")
    dialog.get_by_role("button", name="确认导入").evaluate("b => { b.click(); b.click(); }")
    expect(page.locator("#import")).to_be_disabled()
    page.evaluate("document.getElementById('import').click()")
    expect(page.locator("#status")).to_have_text("导入完成，三位专家都已启用。")
    expect(page.locator("#expertChecks small")).to_have_text(["已启用"] * 3)
    expect(page.locator("#import")).to_be_hidden()
    assert writes() == [list(GUIDE)], writes()
    assert page.evaluate(REMEMBERED) == mock_server.HOST_NID
    import_shot(app, f"{tag}-3-done")
    page.click("#enter")
    expect(page.locator("#viewWorkbench")).to_be_visible()
    assert f"assistantNid={mock_server.HOST_NID}" in page.url
    page.goto(app.base + "/index.html?apiBase=/api")
    expect(page.locator("#sidebarAssistantNid")).to_have_text(mock_server.HOST_NID)


def import_from_home(app, tag):
    """首页检查 → 一键导入 → 回到工作台；三位齐全或只是停用时，首页不出现导入入口。"""
    page = app.page
    set_host("TejRMCbYQw")
    page.goto(app.base + "/index.html?apiBase=/api")
    expect(page.locator("#backConsole")).to_have_attribute("href", "https://apps.polymas.com/sl/sq5DdI4KtY")
    link = page.locator("#importExperts")
    expect(link).to_be_hidden()
    assert no_overflow(app)
    page.fill("#inputAssistantNid", mock_server.HOST_NID)
    page.click("#connectAssistant")
    expect(link).to_have_text("一键导入 2 位专家 →")
    expect(page.locator("#connectAssistant")).to_have_text("继续进入")
    assert no_overflow(app)
    app.shot(tag + "-1-home")
    page.fill("#inputAssistantNid", "OtherHost")
    expect(link).to_be_hidden()
    page.fill("#inputAssistantNid", mock_server.HOST_NID)
    page.click("#connectAssistant")
    assert not calls("ability/change")
    link.click()
    expect(page.locator("#host")).to_have_value(mock_server.HOST_NID)
    confirm_import(page)
    expect(page.locator("#status")).to_contain_text("导入完成")
    assert [x["resourceNid"] for x in calls("ability/change")[0]["body"]["addItems"]] == ["LrHWFazpXv", "CH0Mnvas2S"]
    page.click("#enter")
    expect(page.locator("#sidebarAssistantNid")).to_have_text(mock_server.HOST_NID)
    if page.locator("#btnOpenSidebar").is_visible():
        page.click("#btnOpenSidebar")
    page.click("#btnOpenSwitchAssistant")
    page.click("#connectAssistant")
    expect(page.locator("#connectAssistant")).to_have_text("进入工作台")
    expect(link).to_be_hidden()
    set_host(*list(GUIDE)[:2], {"agentNid": "CH0Mnvas2S", "enabled": False, "permission": "TEACHER"})
    page.click("#checkAgain")
    expect(page.locator("#expertChecks .missing")).to_have_count(1)
    expect(link).to_be_hidden()


def import_partial(app, tag):
    """缺两位、只写成一位：以回读为准，重试只发送仍缺的一位。"""
    set_host("LrHWFazpXv")
    mock_server.STATE["flags"]["change_skipped"] = ["CH0Mnvas2S"]
    page = open_import(app, None)
    page.fill("#host", "https://pds.polymas.com/agent/detail?type=AI_TEACHING_ASSISTANT&nid=demoHost01")
    page.click("#check")
    expect(page.locator("#import")).to_have_text("一键导入 2 位专家")
    confirm_import(page)
    status = page.locator("#status")
    expect(status).to_contain_text("训练专家--轻量版：已导入")
    expect(status).to_contain_text("训练专家--完整版：没有导入成功")
    expect(status).to_have_class("error")
    expect(page.locator("#enter")).to_be_hidden()
    import_shot(app, f"{tag}-failed")
    mock_server.STATE["flags"]["change_error"] = {"code": 500, "msg": "系统繁忙"}
    confirm_import(page)
    expect(status).to_contain_text("原因：系统繁忙")
    mock_server.STATE["flags"].update(change_error=None, change_skipped=[])
    expect(page.locator("#import")).to_have_text("一键导入 1 位专家")
    confirm_import(page)
    expect(status).to_have_text("导入完成，三位专家都已启用。")
    assert writes() == [["TejRMCbYQw", "CH0Mnvas2S"], ["CH0Mnvas2S"], ["CH0Mnvas2S"]], writes()


def import_complete(app, tag):
    set_host(*GUIDE)
    page = open_import(app)
    expect(page.locator("#status")).to_have_text("三位专家都已启用，不需要导入。")
    expect(page.locator("#import")).to_be_hidden()
    page.click("#enter")
    expect(page.locator("#viewWorkbench")).to_be_visible()
    assert page.evaluate(REMEMBERED) == mock_server.HOST_NID
    page.goto(app.base + "/import.html?apiBase=/api")
    expect(page.locator("#host")).to_have_value(mock_server.HOST_NID)  # 预填已记住的助教
    page.fill("#host", "https://example.com/agent/detail?nid=demoHost01")
    page.click("#check")
    expect(page.locator("#status")).to_contain_text("请输入助教 NID")
    assert not writes()


def import_not_owned(app, tag):
    set_host("LrHWFazpXv", "TejRMCbYQw", nid="Partner01")
    page = open_import(app, "Partner01")
    guard = page.locator("#guard")
    expect(guard).to_contain_text("不在当前账号（测试教师）名下，请先登录这个 V5 小管家所在的账号（顾问没有 V5 权限时用省区账号），再回来绑定专家")
    expect(guard.get_by_role("link")).to_have_attribute("href", "https://pds.polymas.com")
    expect(page.locator("#import")).to_be_disabled()
    import_shot(app, f"{tag}-blocked")
    page.check("#override")
    expect(page.locator("#import")).to_be_enabled()
    page.click("#recheck")
    expect(page.locator("#override")).not_to_be_checked()
    expect(page.locator("#import")).to_be_disabled()
    page.check("#override")

    # 平台返回无权限时，显示同一条换账号提示
    mock_server.STATE["flags"]["change_error"] = {"code": 403, "msg": "无权限"}
    confirm_import(page)
    expect(page.locator("#status")).to_contain_text("训练专家--完整版：没有导入成功")
    expect(guard).to_contain_text("请先登录这个 V5 小管家所在的账号")
    expect(page.locator("#import")).to_be_disabled()
    mock_server.STATE["flags"]["change_error"] = None
    page.evaluate("localStorage.setItem('ewb.assistant.userMock01', '\"demoHost01\"')")
    page.check("#override")
    confirm_import(page)
    expect(page.locator("#status")).to_have_text("导入完成，三位专家都已启用。")
    expect(guard).to_be_hidden()
    assert writes() == [["CH0Mnvas2S"]] * 2, writes()
    assert page.evaluate(REMEMBERED) == "demoHost01", "代人配置不应覆盖自己已记住的助教"


def import_owner_unknown(app, tag):
    mock_server.STATE["flags"]["own_list_failed"] = True
    page = open_import(app)
    expect(page.locator("#guard")).to_contain_text("没能确认这个助教是否在当前账号（测试教师）名下")
    expect(page.locator("#import")).to_be_disabled()
    import_shot(app, tag)
    page.check("#override")
    expect(page.locator("#import")).to_be_enabled()
    mock_server.STATE["flags"]["own_list_failed"] = False
    page.click("#recheck")
    expect(page.locator("#guard")).to_be_hidden()
    expect(page.locator("#import")).to_be_enabled()
    assert not writes()


def import_changed(app, tag):
    """确认前账号或专家有变化：停止，不写入。"""
    page = open_import(app)
    page.click("#import")
    mock_server.STATE["flags"]["user"] = {"userNid": "userMock02", "realName": "另一位教师"}
    page.locator("#confirm").get_by_role("button", name="确认导入").click()
    expect(page.locator("#status")).to_contain_text("登录账号已变化，没有导入任何专家")
    expect(page.locator("#identity")).to_have_text("另一位教师")
    expect(page.locator("#import")).to_be_hidden()
    import_shot(app, f"{tag}-account")
    page.click("#check")
    expect(page.locator("#status")).to_have_text("还缺少 3 位专家。")
    set_host("LrHWFazpXv")
    confirm_import(page)
    expect(page.locator("#status")).to_contain_text("助教信息刚有变化，没有导入任何专家")
    expect(page.locator("#import")).to_have_text("一键导入 2 位专家")
    mock_server.STATE["flags"]["own_list_failed"] = True
    confirm_import(page)
    expect(page.locator("#guard")).to_contain_text("没能确认")
    expect(page.locator("#import")).to_be_disabled()
    assert not writes()


def import_disabled_expert(app, tag):
    set_host({"agentNid": "LrHWFazpXv", "enabled": False, "permission": "TEACHER"},
             {"agentNid": "TejRMCbYQw", "enabled": True, "permission": "STUDENT"})
    page = open_import(app)
    expect(page.locator("#expertChecks small")).to_have_text(["未启用", "请核对教师权限", "未检测到"])
    expect(page.locator("#adjust")).to_contain_text("「HTML教学创意专家」「训练专家--轻量版」已添加")
    import_shot(app, tag)
    confirm_import(page)
    expect(page.locator("#status")).to_have_text("训练专家--完整版：已导入")
    expect(page.locator("#import")).to_be_hidden()
    expect(page.locator("#enter")).to_be_hidden()
    expect(page.locator("#adjust")).to_be_visible()
    assert writes() == [["CH0Mnvas2S"]], writes()
    assert page.evaluate(REMEMBERED) is None


def import_logged_out(app, tag):
    mock_server.STATE["flags"]["logged_out"] = True
    page = open_import(app, None)
    expect(page.locator("#guard")).to_contain_text("请先登录")
    expect(page.locator("#overrideLine")).to_be_hidden()
    open_import(app)
    expect(page.locator("#guard")).to_contain_text("请先登录")
    expect(page.locator("#result")).to_be_hidden()
    import_shot(app, tag)
    mock_server.STATE["flags"]["logged_out"] = False
    page.click("#recheck")
    expect(page.locator("#import")).to_have_text("一键导入 3 位专家")
    page.click("#import")
    mock_server.STATE["flags"]["logged_out"] = True
    page.locator("#confirm").get_by_role("button", name="确认导入").click()
    expect(page.locator("#guard")).to_contain_text("请先登录")
    assert not writes()


SCENARIOS = {
    'setup_desktop': (onboarding, {}),
    'setup_mobile': (onboarding, {'viewport': MOBILE}),
    'material_navigation': (material_navigation, {}),
    'import_home': (import_from_home, {}),
    'import_home_mobile': (import_from_home, {'viewport': MOBILE}),
    'import_home_narrow': (import_from_home, {'viewport': {'width': 320, 'height': 720}}),
    'import_desktop': (import_all, {'viewport': WIDE}),
    'import_mobile': (import_all, {'viewport': MOBILE}),
    'import_partial': (import_partial, {'viewport': WIDE}),
    'import_partial_mobile': (import_partial, {'viewport': MOBILE}),
    'import_complete': (import_complete, {}),
    'import_not_owned': (import_not_owned, {'viewport': WIDE}),
    'import_not_owned_mobile': (import_not_owned, {'viewport': MOBILE}),
    'import_owner_unknown': (import_owner_unknown, {'viewport': MOBILE}),
    'import_changed': (import_changed, {}),
    'import_disabled_expert': (import_disabled_expert, {'viewport': MOBILE}),
    'import_logged_out': (import_logged_out, {'viewport': MOBILE}),
    'files_desktop': (attachment_flow, {}),
    'files_mobile': (attachment_flow, {'viewport': MOBILE}),
    'files_isolation': (attachment_isolation, {}),
    'files_send_failure': (attachment_send_failure, {}),
    'draft_reset': (draft_survives_reset, {}),
    'starters_desktop': (training_starters, {}),
    'starters_mobile': (training_starters, {'viewport': MOBILE}),
    'process_desktop': (process_preview, {}),
    'process_mobile': (process_preview, {'viewport': MOBILE}),
    "training_desktop": (training_preview, {}),
    "training_mobile": (training_preview, {"viewport": MOBILE}),
    "form_desktop": (form_flow, {}),
    "form_mobile": (form_flow, {"viewport": MOBILE}),
    "confirm_fail": (confirm_fail, {}),
    "drop_after_confirm": (drop_after_confirm, {}),
    "real_drop": (real_drop, {}),
    "midstream_disconnect": (midstream_disconnect, {}),
    "resume_exhausted": (resume_exhausted, {"viewport": MOBILE}),
    "reload_restores": (reload_restores, {}),
    "manual_stop": (manual_stop, {}),
    "stop_failed": (stop_failed, {}),
    "stop_while_awaiting": (stop_while_awaiting, {}),
    "new_session_while_awaiting": (new_session_while_awaiting, {}),
    "expiry_resumes": (expiry_resumes, {"countdown": 4000}),
    "expiry_without_resume": (expiry_without_resume, {"countdown": 4000}),
    "expiry_late_resume": (expiry_late_resume, {"countdown": 4000}),
    "replayed_form_open_stream": (replayed_form_open_stream, {}),
    "stop_while_submitting": (stop_while_submitting, {}),
    "pause_keeps_form": (pause_keeps_form, {"countdown": 4000}),
    "pause_failed": (pause_failed, {"countdown": 6000, "viewport": MOBILE}),
    "heartbeat_only": (heartbeat_only, {"long_wait": 1500}),
    "reload_pending_form": (reload_pending_form, {}),
    "reload_replayed_form": (reload_replayed_form, {}),
    "hostile_text": (hostile_text, {}),
    "oss_desktop": (oss_artifact, {}),
    "oss_mobile": (oss_artifact, {"viewport": MOBILE}),
    "markdown_text": (markdown_text, {}),
    "switch_experts": (switch_experts, {}),
    "send_options": (send_options, {}),
    "send_options_mobile": (send_options, {"viewport": MOBILE}),
    "expert_fixed_model": (expert_fixed_model, {}),
    "expert_fixed_model_mobile": (expert_fixed_model, {"viewport": MOBILE}),
    "mention_menu": (mention_menu, {}),
    "mention_training_draft": (mention_keeps_training_draft, {}),
    "skill_menu": (skill_menu, {}),
    "skill_menu_mobile": (skill_menu, {"viewport": MOBILE}),
    "switches_off": (switches_off, {}),
    "materials_page": (materials_page, {}),
    "samples": (sample_library, {}),
    "samples_mobile": (sample_library, {"viewport": MOBILE}),
    "samples_missing": (sample_library_missing, {}),
}


def main(names):
    server = mock_server.serve(0)
    failed = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv('PLAYWRIGHT_CHANNEL'))
        for name in names or SCENARIOS:
            func, options = SCENARIOS[name]
            for key in ("log", "turns", "flags", "abandoned"):
                mock_server.STATE[key].clear()
            app = App(browser, server, **options)
            started = time.time()
            try:
                func(app, name)
                assert not app.errors, f"页面脚本异常：{app.errors}"
                unexpected = [u for u in app.aborted if "favicon" not in u and "example.com" not in u]
                assert not unexpected, f"出现未模拟的外部请求：{unexpected}"
                print(f"PASS {name} ({time.time() - started:.1f}s)", flush=True)
            except Exception as error:  # noqa: BLE001
                failed.append(name)
                app.shot(f"FAIL-{name}")
                line = traceback.extract_tb(error.__traceback__)[1:]
                where = f"line {line[0].lineno}" if line else ""
                print(f"FAIL {name} {where}: {str(error)[:700]}", flush=True)
                if app.errors:
                    print("  页面异常:", app.errors[:3])
            finally:
                app.close()
        browser.close()
    server.shutdown()
    print(f"{len(names or SCENARIOS) - len(failed)}/{len(names or SCENARIOS)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
