"""用本地文件联调真实平台，不需要发布。

页面读本地文件，刷新即生效；/api 转发到 cloudapi.polymas.com，登录态取自本机 Chrome。
对话、上传和导入专家都是真实操作，会记在登录账号下。

用法：python3 tests/live_server.py [--profile Default] [--port 8766]
依赖：pip install browser_cookie3（首次运行 macOS 可能询问钥匙串权限）
"""
import argparse
import http.client
import json
import posixpath
import sys
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM = "https://cloudapi.polymas.com"
PAGE_ORIGIN = "https://apps.polymas.com"  # 正式页面的来源，转发时沿用
CHROME = Path.home() / "Library/Application Support/Google/Chrome"
PASS_REQUEST = ("Content-Type", "Content-Length", "Accept", "Accept-Encoding", "Accept-Language",
                "Last-Event-ID", "User-Agent")
DROP_RESPONSE = {"connection", "keep-alive", "transfer-encoding", "content-length", "set-cookie",
                 "server", "date", "cache-control"}
READ_TIMEOUT = 300


def chrome_login(profile):
    """返回 Chrome 会发给平台的 Cookie 请求头；没有登录时返回空字符串。"""
    import browser_cookie3

    folder = {"0": "Default"}.get(profile, f"Profile {profile}" if profile.isdigit() else profile)
    jar = browser_cookie3.chrome(cookie_file=str(CHROME / folder / "Cookies"), domain_name="polymas.com")
    request = urllib.request.Request(UPSTREAM + "/")
    jar.add_cookie_header(request)
    return request.get_header("Cookie") or ""


def auth_headers(cookie):
    token = next((unquote(part.split("=", 1)[1]) for part in cookie.split("; ")
                  if part.startswith("ai-poly=")), "")
    return {"Cookie": cookie, "Authorization": token} if token else {}


def local_config():
    """config.js 的接口地址改成本机转发，各页面都生效；源文件不动。"""
    text = (ROOT / "assets/js/config.js").read_text(encoding="utf-8")
    if f"'{UPSTREAM}'" not in text:
        raise SystemExit("config.js 里找不到平台接口地址，请同步修改 live_server.py 的 UPSTREAM")
    return text.replace(f"'{UPSTREAM}'", "'/api'").encode()


def connect():
    return http.client.HTTPSConnection(urlsplit(UPSTREAM).netloc, timeout=READ_TIMEOUT)


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        path = posixpath.normpath(unquote(urlsplit(self.path).path))
        if not self.allowed(path):
            return
        if path.startswith("/api/"):
            self.forward()
        elif path == "/assets/js/config.js":
            self.reply(200, local_config(), "text/javascript; charset=utf-8")
        elif path in ("/", "/index.html", "/materials.html", "/import.html") or path.startswith("/assets/"):
            super().do_GET()
        else:
            self.send_error(404)

    def do_POST(self):
        path = posixpath.normpath(unquote(urlsplit(self.path).path))
        if self.allowed(path):
            self.forward() if path.startswith("/api/") else self.refuse(404, "只转发 /api")

    def allowed(self, path):
        """转发会带上登录态，因此只接受本页面发起的请求，其他网站和改绑域名一律拒绝。"""
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.refuse(403, "请用 127.0.0.1 打开")
        elif path.startswith("/api/") and self.headers.get("Sec-Fetch-Site") != "same-origin":
            self.refuse(403, "只接受本页面发起的请求")
        else:
            return True
        return False

    def refuse(self, status, message):
        self.close_connection = True  # 请求体没有读，连接不能复用
        self.reply(status, json.dumps({"code": status, "msg": message}, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8")

    def reply(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def request_body(self):
        left = int(self.headers.get("Content-Length") or 0)
        while left and (chunk := self.rfile.read(min(left, 65536))):
            left -= len(chunk)
            yield chunk

    def forward(self):
        path = self.path[len("/api"):]
        if path == "/console/v1/get-current-user-detail":  # 每次打开页面或点“重新检测”时重读登录态
            self.server.refresh_login()
        headers = {name: self.headers[name] for name in PASS_REQUEST if self.headers[name]}
        headers |= {"Origin": PAGE_ORIGIN, "Referer": PAGE_ORIGIN + "/", **self.server.login}
        upstream = connect()
        try:
            try:
                upstream.request(self.command, path, headers=headers,
                                 body=self.request_body() if self.headers["Content-Length"] else None)
                response = upstream.getresponse()
            except (OSError, http.client.HTTPException) as error:
                return self.refuse(502, f"本机转发连不上平台：{error or type(error).__name__}")
            self.relay(response)
        finally:
            upstream.close()

    def relay(self, response):
        """逐块转发；平台中途断开时也断开浏览器连接，页面才能识别为掉线并续接。"""
        length = response.getheader("Content-Length")
        self.send_response(response.status)
        for name, value in response.getheaders():
            if name.lower() not in DROP_RESPONSE and not name.lower().startswith("access-control-"):
                self.send_header(name, value)
        self.send_header(*(("Transfer-Encoding", "chunked") if length is None else ("Content-Length", length)))
        self.end_headers()
        try:
            while chunk := response.read1(65536):
                self.wfile.write(chunk if length is not None else b"%x\r\n%b\r\n" % (len(chunk), chunk))
            if length is None:
                self.wfile.write(b"0\r\n\r\n")
            self.close_connection = self.close_connection or bool(response.length)
        except (OSError, http.client.HTTPException):
            self.close_connection = True

    def log_request(self, code="-", size="-"):
        if self.path.startswith("/api/") or int(code) >= 400:
            self.log_message("%s %s %s", self.command, urlsplit(self.path).path, int(code))


class LiveServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, read_cookie):
        super().__init__(("127.0.0.1", port), Handler)
        self.read_cookie = read_cookie
        self.refresh_login()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), ConnectionError):  # 浏览器关掉连接是正常情况
            super().handle_error(request, client_address)

    def refresh_login(self):
        self.login = auth_headers(self.read_cookie())


def main():
    parser = argparse.ArgumentParser(description="用本地文件联调真实平台")
    parser.add_argument("--profile", default="Default", help="Chrome 用户配置：Default、1、2……")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    local_config()
    server = LiveServer(args.port, lambda: chrome_login(args.profile))
    print(f"打开 http://127.0.0.1:{server.server_port}/index.html\n"
          f"登录态：Chrome {args.profile}，{'已读取' if server.login else '未登录 Polymas，请先在该 Chrome 登录'}\n"
          "对话、上传和导入专家会真实发到平台。按 Ctrl+C 结束。", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
