# 专家智能体工作台

与 Polymas 专家智能体对话的静态网页：选专家、在线作答确认表单、预览专家做好的互动网页，并提供样例卡供参考。

纯 HTML / CSS / JS，没有构建步骤，也没有运行时依赖。

线上入口：<https://apps.polymas.com/sl/sl8d2137c7c670>（需先登录 Polymas；短链会跟随最新发布版）

## 目录

| 路径 | 内容 |
|---|---|
| `index.html`、`assets/js/app.js` | 对话页与主流程 |
| `materials.html`、`assets/js/materials.js` | 课程素材检索页 |
| `assets/js/expert-api.js` | 平台接口，登录态取自同站 Cookie |
| `assets/js/config.js` | 默认助教、终端、断线续接策略 |
| `assets/js/session.js` | 每个分页随机生成会话 ID；发送选项存在本机浏览器 |
| `assets/js/composer-menu.js` | 输入框的 `@`、`/` 选单 |
| `assets/js/send-options.js` | 模型、模式、极速、技能的取舍规则 |
| `assets/js/forms.js` | `ask_user_question` 表单 |
| `assets/data/` | 样例库与封面图 |
| `GLOSSARY.md` | 用词约定 |
| `tests/` | 单元测试、本机模拟服务、浏览器联调 |

## 本机运行

接真实平台，不需要发布：

```bash
pip install browser_cookie3                    # 首次需要
python3 tests/live_server.py                   # 换账号：--profile 1
# 打开 http://127.0.0.1:8766/index.html
```

页面读本地文件，改完刷新即可；接口转发到平台，登录态取自本机 Chrome。对话和上传都是真实操作，会记在登录账号下。

只用模拟数据，不访问平台：

```bash
python3 tests/mock_server.py
# 打开 http://127.0.0.1:8765/index.html?apiBase=/api
```

## 输入框

| 操作 | 作用 |
|---|---|
| `@` | 切到该专家的对话，并带上已输入的文字 |
| `/` | 选一个技能，只用于下一条消息；仅主助教对话可用 |
| 模式 | Auto 直接完成；Plan 先规划、确认后执行 |
| 模型、极速 | 仅主助教对话可选，两者互斥 |

选择按「账号＋助教＋专家」记在本机浏览器。助教在平台关闭了模型或模式切换时，对应选单不显示。

## 网址参数

| 参数 | 作用 |
|---|---|
| `expertNid` | 打开后直接选中该专家 |
| `assistantNid` | 换用其他助教，默认值见 `config.js` |
| `terminal` | `TEACHER`（默认）或 `STUDENT` |

## 测试

```bash
node --test tests/*.test.mjs
python3 tests/test_live_server.py       # 转发服务
python3 tests/e2e_browser.py            # 全部场景，需要 playwright
python3 tests/e2e_browser.py samples    # 只跑指定场景
```

## 维护须知

- **专家不能换模型。** 实测专家只用平台上配置的模型，请求里的 `modelName` 不起作用；要换得到平台改专家配置。
- **错误的模型名不会报错。** 平台会照常回复，所以只能传模型列表里有的 `modelCode`。
- **会话 ID 不能固定，也不要放进网址。** 平台只按会话 ID 区分上下文，不核对账号；两个人用同一个 ID 会读到对方的对话。
- **不要直接改 `assets/data/`。** 它由专家包「HTML教学创意专家」的 `样例库.json` 经 `scripts/sync_samples.py <本目录>` 生成，直接改会在下次同步时被覆盖。
- **发布包只含 `index.html`、`materials.html` 和 `assets/`。** 每次发布都会产生新的直接链接，旧链接停在旧版，对外请用短链。
