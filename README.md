# 专家智能体工作台

与 Polymas 专家智能体对话的静态网页：选专家、在线作答确认表单、预览专家做好的互动网页，并提供样例卡供参考。

纯 HTML / CSS / JS，没有构建步骤，也没有运行时依赖。

线上入口：<https://apps.polymas.com/sl/sl8d2137c7c670>（需先登录 Polymas；短链会跟随最新发布版）

## 观看教学案例

在首次连接页的「效果演示」中播放或下载[《黄金四分钟：你是第一目击者》实操视频](assets/guide/case.mp4)。已进入工作台时，选择「HTML教学创意专家」，点击顶部的「案例演示」。关闭视频会暂停播放并保留对话草稿。要查看原来的六步动图，切换到「配置教程」。

案例由专家查询《急救技能》课程知识库后制作，页面引用的原文都注明资料名和章节。生成过程的等待时间在视频中已压缩。

## 顾问首次使用

1. 打开 [PDS 智能体管理](https://pds.polymas.com/agent)，在「主智能体」下找到自己的 AI 助教或 V5 小管家。
2. 打开「配置 → 专家配置 → 添加专家」。课程 AI 助教可选「教师专属」。
3. 逐一搜索「HTML教学创意专家」「训练专家--轻量版」「训练专家--完整版」，勾选并确定。已添加的专家请核对启用开关和教师权限。
4. 回到主智能体详情页，复制浏览器地址栏的完整链接或其中的 `nid`。在工作台粘贴后点「检查专家配置」，核对名称和状态，再进入工作台。

首页只读取配置，导入在单独的页面确认后才写入。未检测到推荐专家时仍可继续进入。课程素材检索另需启用「课程素材检索专家」，会沿用当前主智能体并再次核对课程权限。

首次打开没有默认助教。选择「记住我的选择」后，同一浏览器、同一 Polymas 账号再次打开普通入口会自动连接。侧栏「切换助教 / 教程」可以重新查看教程、改用其他主智能体或取消记住。携带 `assistantNid` 的地址会优先使用指定助教。给其他顾问分享时请使用不带个人 NID 的站点短链。

首页顶栏的「回到控制台」打开[课程配置台](https://apps.polymas.com/html/s/course-config/index.html)。

### 一键导入三位专家

不想逐一搜索时，用顾问自己的账号登录 Polymas，在首页填写主智能体 NID 并检查。缺少专家时会出现「一键导入」：

1. 点「一键导入」进入导入页，主智能体会自动带过去。也可以用 `import.html?assistantNid=…` 直接打开。
2. 核对助教名称、当前账号和三位专家的状态，点「一键导入」并确认。
3. 页面会重新读取配置。三位都显示「已启用」后，点「进入工作台」。

- 只添加缺少的专家，权限为教师。助教里已有的专家、技能和其他配置不变。
- 助教不在当前账号名下时默认不能导入，请换成 V5 小管家所在的账号。代人配置时，需先勾选「我确认有权管理这个助教」。
- 已添加但没有启用、或没有开放给教师的专家不会自动修改，请到 PDS 调整。
- 导入成功后会按账号记住这个助教。

[下载六步 GIF 教程](assets/guide/tutorial.gif) · PDS 画面已脱敏，示例合并展示三位专家的搜索结果。网页内可暂停、逐步查看、放大或重播。

## 目录

| 路径 | 内容 |
|---|---|
| `index.html`、`assets/js/app.js` | 对话页与主流程 |
| `materials.html`、`assets/js/materials.js` | 课程素材检索页 |
| `import.html`、`assets/js/import.js` | 一键导入三位专家 |
| `assets/js/guide-experts.js` | 三位推荐专家的名单、状态和助教归属判断 |
| `assets/js/expert-api.js` | 平台接口，登录态取自同站 Cookie |
| `assets/js/config.js` | 详情链接解析、终端、断线续接策略 |
| `assets/js/setup.js`、`assets/js/tutorial.js`、`assets/guide/` | 主智能体连接、专家检查、教程与动图 |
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

页面读本地文件，改完刷新即可；接口转发到平台，登录态取自本机 Chrome。对话、上传和导入专家都是真实操作，会记在登录账号下。

只用模拟数据，不访问平台：

```bash
python3 tests/mock_server.py
# 打开 http://127.0.0.1:8765/index.html?apiBase=/api ，填写模拟 NID demoHost01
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
| `assistantNid` | 显式指定主智能体。省略时按登录账号读取选择，无记录则显示教程。`import.html` 也支持 |
| `terminal` | `TEACHER`（默认）或 `STUDENT` |

## 测试

```bash
node --test tests/*.test.mjs
python3 tests/test_live_server.py       # 转发服务
python3 tests/e2e_browser.py            # 全部场景，需要 playwright
python3 tests/e2e_browser.py samples    # 只跑指定场景
```

若更新了教程画面或步骤，使用 `python3 tests/render_guide.py` 从本地模拟页面重新录制 GIF。需要 Playwright Chromium 和 FFmpeg。更新截图前请替换真实姓名、账号、机构、课程信息和主智能体 NID。

## 维护须知

- **专家不能换模型。** 实测专家只用平台上配置的模型，请求里的 `modelName` 不起作用；要换得到平台改专家配置。
- **错误的模型名不会报错。** 平台会照常回复，所以只能传模型列表里有的 `modelCode`。
- **会话 ID 不能固定，也不要放进网址。** 平台只按会话 ID 区分上下文，不核对账号；两个人用同一个 ID 会读到对方的对话。
- **不要直接改 `assets/data/`。** 它由专家包「HTML教学创意专家」的 `样例库.json` 经 `scripts/sync_samples.py <本目录>` 生成，直接改会在下次同步时被覆盖。
- **发布包只含 `index.html`、`materials.html`、`import.html` 和 `assets/`。** 每次发布都会产生新的直接链接，旧链接停在旧版，对外请用短链。
