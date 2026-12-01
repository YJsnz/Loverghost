# LoverGhost｜发展型自主数字伙伴

目标基线：V4.0 持续认知与自主发展架构 / 工程规范 1.0 · 2026-11-29

LoverGhost 是单用户、中文优先的持续认知与自主发展数字伙伴工程。目标是在服务器上持续运行，以个人微信 AI Bot 作为主交流入口，以手机管理控制台维护生活状态、记忆、日程、目标和自主权限。当前已有腾讯 iLink 原生适配器、个人微信私聊往返/重启恢复记录、Mock/DeepSeek 可选路由、持久记忆与意图、研究工作流、可安装 PWA 静态壳、真实运行指标和首版自主权限控制；**服务器部署、自然对话质量、当前真实模型调用、主动微信送达、真实手机安装和长期自主学习仍未完成验收，产品整体尚未完成**。主动 outbox 和安全门默认关闭；真实模型、微信主动发送及生产环境均须单独验收。LoverGhost 为正式产品名称。V4.0 目标、阶段定义和当前差距见 [V4.0 总体目标](docs/11_V4_持续认知与自主发展目标.md) 与 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)。不包含真实意识或实体机器人。

## 给编码 Agent 的阅读顺序

1. `AGENTS.md`：强制执行规则、交付顺序及停止条件。
2. `docs/01_产品需求.md`：范围、优先级、功能验收。
3. `docs/02_架构与接口.md`：模块边界、事件处理、接口契约。
4. `docs/03_记忆与认知.md`：人格、时间、世界模型、记忆算法。
5. `docs/04_自主行为与成长.md`：意图、主动决策、学习及技能机制。
6. `docs/05_数据与API.md`、`spec/schema.sql`、`spec/event.schema.json`、`spec/openapi.yaml`：数据与接口基线。
7. `docs/06_安全与部署.md`、`config/defaults.yaml`、`config/.env.example`：安全、运维及配置。
8. `docs/07_开发任务与验收.md`、`spec/acceptance_cases.json`：任务、可执行验收样例。
9. `docs/08_提示词与界面.md`：模型提示、通信和管理界面。
10. `docs/09_决策与风险.md`：未决项、验证方案及变更规则。
11. `docs/10_自主认知引擎.md`：持续思绪、动机、研究与主动行为机制。
12. `docs/11_V4_持续认知与自主发展目标.md`：目标架构、手机管理端和 P0–P5 路线图。

## 快速移交

将整个目录解压到新仓库根目录，保留文件路径。将 `AGENTS.md` 放在根目录，向编码 Agent 发送 `START_AGENT.md` 内容。先用 Mock 验证本地处理闭环；Web 只供管理/调试。个人微信通过本地 `weixin-login` 命令扫码绑定，再单独验证收发和重连。不要把真实密钥、私人聊天记录或服务器凭据放进仓库。

## 规范优先级

安全与权限硬约束 > AGENTS.md > 需求与验收 > 接口与数据规范 > 算法建议。发现矛盾写入 ADR 并更新相关测试，不得静默改变契约。SQL、JSON Schema、OpenAPI 为初始契约；实际实现需经过迁移和测试。所有性能、费用和时间均为目标，非实测。

## 本地开发与运行

当前本机原型提供单管理员认证、CSRF 防护、Web/Mock 调试聊天、日/月预算账本、中文生活状态与意图管理、资料与成长页面、自主认知页面、运维总览和个人数据导出。管理端现带可安装 PWA 静态壳与离线静态资源缓存；所有认证/API/个人数据仍要求联网并从服务器读取。手机 PWA 的真实设备安装、HTTPS 服务器部署及长期运行仍未验收。个人微信适配器已实现二维码绑定流程、owner 私聊白名单、长轮询、持久事件去重和原消息上下文回复；owner 私聊往返及重启恢复有此前本机验收记录。默认 `LIFEAGENT_WECHAT_ENABLED=false`，不会启动微信轮询或产生外部副作用。公开 HTTPS 读取和认知研究默认关闭；主动 outbox 已实现但实际微信主动送达未验收。公开资料仅按明确地址读取并保存证据；课程需显式登记并引用工具记录；技能仅允许受限 DSL，生产代码执行保持关闭。项目固定使用 CPython 3.12.16，`.venv` 与 uv 管理的 `.python` 运行时都位于项目目录；`.venv/`、`.python/` 不提交到 Git。首次设置需先按 [uv 官方安装说明](https://docs.astral.sh/uv/getting-started/installation/) 安装 uv：

```powershell
$env:UV_PYTHON_INSTALL_DIR = Join-Path (Get-Location) '.python'
uv python install 3.12.16
uv sync --locked --extra test --no-install-project
.\.venv\Scripts\python -m app.cli migrate
.\.venv\Scripts\python -m app.cli init-admin
.\scripts\start-project.ps1
.\.venv\Scripts\python -m pytest
```

启动后在浏览器打开 `http://127.0.0.1:8000`，使用初始化的管理员密码登录；本机页面只用于管理/开发调试，Mock 回复不代表已绑定个人微信。完整产品验收须通过个人微信真实通道 T19。

### 手机工作台浏览器回归

默认 `pytest` 运行 `tests/unit` 中的单元/集成测试。要执行本地移动端浏览器回归，需安装独立的 browser extra 和 Chromium；测试只使用临时 SQLite、Mock 模型与合成数据：

```powershell
uv sync --locked --extra test --extra browser --no-install-project
uv run playwright install chromium
uv run pytest tests/e2e/test_mobile_workbench.py -m browser_e2e
```

当前浏览器回归覆盖 390×844 移动端仿真视口下的生活记录新建/更正、默认聊天授权关闭、修订号更新，日程新建后从总览确认完成，按所选时区生成每日状态历史时间线并跳转来源，以及创建/评估/人工批准受限技能后安全预览文本；这不替代真实手机触控、服务器网络或微信验收。

### Android 管理端 APK（本地联调）

`mobile/android/` 是原生 Material 管理控制中心，不含聊天界面，也不嵌入管理 PWA。日常聊天只通过个人微信；APK 只展示服务运行统计、服务器/个人权限开关，以及可展开的“当前记忆”管理。日程、生活记录、认知、审计等其他管理功能仍保留在电脑端管理页面/API，不显示在这个精简手机应用中。记忆支持查看、确认/拒绝、更正、同义候选人工归并和带范围预览的删除。APK 不保存管理员密码、DeepSeek/iLink 密钥或会话 Cookie，也不申请通讯录、短信或文件权限。服务地址只保存在手机应用偏好中；HTTP 只允许私有局域网地址，首次连接会提示未加密传输风险。公网服务器应配置可信 HTTPS。

调试 APK 由 `scripts/build-android-apk.ps1` 构建，并运行 Android URL 校验单元测试。原生 UI 使用 Material Components for Android 1.14.0。工程固定使用 Gradle 8.13（Wrapper 校验 SHA-256）、Android Gradle Plugin 8.13.2、JDK 17、SDK 36 和 Build Tools 35.0.0。首次构建需由操作者阅读并接受 Android SDK 许可证，再安装组件：

```powershell
$env:JAVA_HOME = (Resolve-Path .local\android-toolchain\jdk-17).Path
$env:ANDROID_HOME = (Resolve-Path .local\android-sdk).Path
& .\.local\android-sdk\cmdline-tools\latest\bin\sdkmanager.bat --licenses
& .\.local\android-sdk\cmdline-tools\latest\bin\sdkmanager.bat 'platforms;android-36' 'build-tools;35.0.0' 'platform-tools'
.\scripts\build-android-apk.ps1
```

不要把接受许可证的行为交给自动构建脚本。输出位于 `mobile\android\app\build\outputs\apk\debug\app-debug.apk`，使用调试签名，仅供本机测试。

本机调试时，在电脑和手机连接同一个可信 Wi-Fi 后运行：

```powershell
.\scripts\start-project.ps1 -Lan
```

把终端显示的电脑私网地址（例如 `http://192.168.1.20:8000`）填入 APK 的“连接设置”。`-Lan` 会监听局域网，但不会自动更改 Windows 防火墙；请只在可信开发网络使用。默认启动仍只监听 `127.0.0.1`。手机管理操作仍受服务端管理员认证和权限边界保护；这不等于授予 APK Android 系统级权限。实际手机登录和权限保存需再做设备联调。

`scripts/start-project.ps1` 会自动切换到仓库根目录、检查项目 Python 3.12 环境、模型路由和 SQLite schema 版本；数据库低于当前代码要求时会拒绝启动，并提示先备份、再迁移。`-CheckOnly` 只读核对配置和数据库版本，不启动服务、不迁移数据库、不调用模型 API。从 `scripts` 子目录运行配置脚本后，也可直接运行 `.\start-project.ps1` 启动。配置和密钥从当前 PowerShell 进程环境读取；旧终端缺少的 `LIFEAGENT_*` / `DEEPSEEK_*` 值会从当前 Windows 用户环境导入进程，不会显示密钥。

### 连接个人微信 AI Bot

在本机交互式终端运行扫码命令，LoverGhost 会把临时二维码写到 `.local/weixin-login.svg`，扫码成功后凭据保存在被 Git 忽略的 `data/weixin-account.json`。Windows 下凭据与同步游标文件的 ACL 限制为当前账户；其他系统使用文件模式 `0600`。该账号只接受扫码 owner 的私聊，群聊和其他发送者会被忽略：

```powershell
.\.venv\Scripts\python.exe -m app.cli weixin-login
$env:LIFEAGENT_WECHAT_ENABLED = 'true'
$env:LIFEAGENT_WECHAT_CREDENTIALS = '.\data\weixin-account.json'
.\scripts\start-project.ps1
```

默认通道回复使用 Mock 模型，返回内容不会冒充真实模型能力；显式配置 DeepSeek 后才会通过 DeepSeek API 处理请求。微信入站回复按 owner 原会话发送。另有一条默认关闭的近期日程关心通路：只在用户明确登记的有效日程到期、且服务端与个人 profile 同时授权时，才尝试生成并向 owner 私聊发送；没有适用日程时保持安静。R47 已有一条标注为合成测试的真实消息获微信 API `sent` 回执；手机端实际收达、账号长期可用和日常自然度仍未验收。未扫码前不要开启 `LIFEAGENT_WECHAT_ENABLED`。腾讯 iLink 独立协议不是腾讯提供的 Python SDK，协议兼容性和实际账号能力须以本机扫码、收发及重连验收为准。

`init-admin` 会通过隐藏交互输入初始化管理员密码（至少 12 个字符），仅保存 scrypt 摘要，不接受命令行密码参数，并且不能覆盖已初始化的管理员。请先执行迁移再初始化。

管理员可在“管理”页面查看真实 worker/readiness、日/月预算、事件与投递队列、工具/模型状态和脱敏审计摘要，并生成包含个人数据表、不含管理员口令摘要、会话令牌或 provider request ID 的 JSON 导出（最大 25 MiB）。手机管理首页显示当前进程时长、有效记忆与意图数量、本月已计量模型费用，以及当前模型配置、微信轮询状态、自主循环与主动外发开关；首页的“今天与近期”从鉴权日程/意图 API 读取安排，按设备时区筛选，显式保留未知日期、日程时区和日期精度，并提供日程、待办、生活记录、回顾和权限表单直达入口。入口行为的端到端手机体验仍未验收。首版“自主行为权限”可设置个人自主总开关、服务器已开放的行为类别、主动消息频率、个人日/月模型费用上限和个人微信主动发送授权；预算限制通过聊天和后台研究的模型费用预留共同执行。权限经认证、CSRF、版本冲突检查和审计后生效，不能扩大服务端硬上限，服务器配置变化会暂停旧授权。静默时间仍由服务器管理。模型费用按本地预算账本计量，不能替代服务商账单。模型状态只显示配置，不发送探测请求；微信凭据只显示文件存在状态，绝不显示内容。切换主动微信授权本身不会证明消息已送达；真实主动送达仍须单独验收。数据库备份使用 SQLite online backup API 获取一致性快照，随后以 AES-256-GCM 加密；密钥从隐藏输入的备份口令经 scrypt 派生，口令至少 12 个字符，不会写入配置或命令行。备份与恢复均在本地执行：

```powershell
.\.venv\Scripts\python.exe -m app.cli backup --db .\data\loverghost.db --output .\data\loverghost-backup.lgb
.\.venv\Scripts\python.exe -m app.cli restore --backup .\data\loverghost-backup.lgb --target .\data\restore-review.db
# 若恢复的备份较旧，可同时提供此备份之后持续保存的删除日志：
.\.venv\Scripts\python.exe -m app.cli restore --backup .\data\loverghost-backup.lgb --target .\data\restore-review.db --deletion-journal .\data\loverghost.db.deletions.jsonl
```

恢复目标必须是新路径。恢复会验证认证标签、SQLite 完整性并重放删除日志，清除旧会话、撤销待决审批、取消待发送队列、把发送中的结果标为未知，然后进入恢复隔离。检查隔离库和审计结果后，管理员在本机显式运行 `.\.venv\Scripts\python.exe -m app.cli restore-ack --db <恢复数据库>` 并输入确认短语；该命令要求交互终端，清除隔离后需重启应用，主动功能仍只按当前配置运行。备份口令需另行妥善保管；遗失无法恢复。本版本不自动安排定时任务或上传备份。

项目命令入口为 `loverghost`，旧 `lifeagent` 命令保留兼容。默认仍使用 Mock。DeepSeek provider 虽已接入，但真实模型调用、真实渠道发送与远程部署均未验收。预算以整数微元在 SQLite 中按用户时区原子预留和结算；Mock 调用记录零费用。聊天中明确使用“记住：我喜欢/目标/计划……”可提出候选，确认后才进入后续上下文；“记住：我的考试日期还没定”会保存为未知日期，不会猜测具体时间。“记忆”页支持搜索、更正与双步预览删除；“生活状态”页展示能力边界、持久意图、已核实活动和生活安排，并支持安排状态维护。来源删除会清理关联消息和生活事件更正链。运行 `.\.venv\Scripts\python.exe -m pytest` 可复现本机测试；完整测试报告与阶段状态见 [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)。真实外部能力仍标记为 `BLOCKED_EXTERNAL`。

### 导入初始记忆

初始记忆 JSON 应留在本机私有目录，不要复制到 Git 仓库。先执行 dry-run 查看数量、类别、冲突 ID 和过期记录；报告不包含记忆正文。确认预览后再增加 `--apply` 执行事务导入。Markdown 文件只供用户审阅，不会拼进系统提示词。导入不会创建聊天事件、日程、提醒、意图、授权或训练数据；历史内容保持 `explicit=false`，已有记录和删除历史优先，冲突事实以 proposed 保存。

```powershell
\.venv\Scripts\python.exe -m app.cli import-memory-seed --file 'D:\下载\user_memory_seed.json'
\.venv\Scripts\python.exe -m app.cli import-memory-seed --file 'D:\下载\user_memory_seed.json' --apply
```

### 可选 DeepSeek 主模型

默认 provider 必须保持 `mock`。若后续决定启用 DeepSeek，需要在本机运行环境显式设置 `LIFEAGENT_PROVIDER=deepseek`、`DEEPSEEK_MODEL_ID=deepseek-flash`、`LIFEAGENT_REASONING_EFFORT=low`、`DEEPSEEK_API_KEY`、两个价格上限和 `LIFEAGENT_MODEL_PRICES_VERIFIED=true`。缺少有效 API key 或任何价格门时，应用拒绝启动；API 地址固定为 `https://api.deepseek.com/chat/completions`，不支持自定义转发主机。

`DEEPSEEK_INPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS` 与 `DEEPSEEK_OUTPUT_PRICE_MICRO_CNY_PER_MILLION_TOKENS` 的单位都是“微元人民币 / 百万 token”。应按官方当前峰值单价将美元换算为人民币并留缓冲，价格变化后重新核对。每次调用按输入上限 6000 token（含 reasoning 预算的输出上限 600 token）预留；API 返回 usage 后按配置的保守价格上限结算，这不是供应商账单逐笔对账。调用前还会用 UTF-8 字节数和每条消息的固定开销做保守输入门控，可能拒绝较长上下文。

模型请求会将本轮正文和选中的记忆/生活状态发送到 DeepSeek API；缓存命中可能降低重复前缀费用，但不能阻止数据传输。Live DeepSeek 请求需要单独配置密钥、价格及预算并经用户授权；仓库测试只注入合成响应，不会调用供应商。

### 本机填写 DeepSeek API Key

本机已将数据库位置、模型 ID `deepseek-flash`、思考强度 `low` 和价格上限写入 Windows 当前用户环境变量；仓库默认仍使用 Mock。运行下面脚本并在隐藏提示中输入 API Key 后，脚本会将 provider 切换为 DeepSeek，当前 PowerShell 进程即可启动应用：

```powershell
.\scripts\configure-deepseek.ps1
.\scripts\start-project.ps1 -CheckOnly
.\scripts\start-project.ps1
```

配置脚本只保存环境变量、不验证密钥、不调用 API。启动脚本会显示实际选中的 provider/model；只有真正提交聊天后才会调用模型。DeepSeek 模型请求会发送本轮聊天和选中的记忆/生活状态到 DeepSeek，并可能产生费用。预算仍受配置的日/月上限门控。输入/输出单价上限为 3,000,000 / 12,000,000 微元人民币每百万 token，按 10 元/美元预留余量；DeepSeek 官方当前峰值未命中输入价为 $0.30、输出价为 $1.20/百万 token，价格可能调整，启用前应复核[官方价格页](https://api-docs.deepseek.com/quick_start/pricing/)。

配置后可先用 `.\scripts\start-project.ps1 -CheckOnly` 核对路由；看到 `deepseek / deepseek-flash` 后再正常启动。若只看到 `mock`，服务尚未启动或配置不在当前 Windows 用户/PowerShell 环境中；不要用旧进程的页面判断新配置。

## M6 本地验收

固定回放使用独立临时 SQLite 与 FakeClock，生成 30 天合成聊天，评估 10 条记忆事实问答和 20 条生活事件日期/精度记录；它不调用模型，也不代表真人理解质量。Mock soak 同样只使用临时 SQLite，报告 RSS、延迟、错误和重复计数。Windows 短测只能验证工具运行；T18 必须在 Linux、内存上限不超过 2 GiB 的环境连续运行 72 小时才可通过。

```powershell
.\.venv\Scripts\python.exe -m app.cli evaluate-trajectory
.\.venv\Scripts\python.exe -m app.cli mock-soak --duration-seconds 5 --interval-seconds 0.5
# T18 完整验收命令：在符合条件的 Linux 主机运行
python -m app.cli mock-soak --duration-hours 72 --interval-seconds 60
```

短测即使返回命令成功，报告也会将尚未满足环境/时长门的 T18 写为 `BLOCKED_EXTERNAL`；只有报告中的 `status=PASS` 才表示 72 小时门通过。


### LoverGhost 人格与动机（本地第一版）

稳定风格为俏皮风趣、认真可靠、热爱生活与探索；严肃或难过的话题优先认真倾听。使用同一会话最多 12 条已完成消息、最多 2400 UTF-8 字节的近期窗口，排除已删除消息；启用真实模型时窗口内容也会发送给供应商。更长的历史仍由记忆检索补充。

自主总开关仍默认关闭。开启后，care 动机从未来两天内的明确日期生活事件生成持久跟进候选；月份和未知日期不猜测。只有同时授权 `world_followup` 和 `intention_reminder` 才自动进入 ready，其余保持 proposed，沿用意图管理页的确认/暂停/取消流程。日期当天当地 09:00 到期，22:00 失效，仍受静默时段、配额、预算和 stop 类别封禁约束。改期、取消、完成或来源消失会撤销旧候选和待发队列。沉默不视为负反馈，不自动完成用户目标。

主动通知默认关闭。近期日程关心已经接入 DeepSeek 限定措辞、schema 校验、来源回核、专用费用账本、owner-only outbox 和 unknown 不重试；模型只能改写一条关心话术，不能创建事实或自行授权。一次隔离闭环测试已获 DeepSeek 结算与微信 API `sent` 回执；真实账单、手机端实际收达、多场景自然度和长期运行仍待验收。若要打开服务端上限，可设置 `LIFEAGENT_AUTONOMY_ENABLED=true`、`LIFEAGENT_AUTONOMY_ALLOWED_CATEGORIES=world_followup,intention_reminder`、`LIFEAGENT_WECHAT_ENABLED=true`、`LIFEAGENT_WECHAT_PROACTIVE_ENABLED=true`，随后还要在管理员“自主行为权限”中启用相同类别、总开关和微信主动发送授权。服务端配置和个人 profile 缺一不可，关闭任一项会阻止发送；模型调用使用后台预算份额，单条措辞预算估算封顶 ¥0.05。只把日程标题、日期和状态发送给 DeepSeek，不发送完整聊天或生活记录正文。需要先备份并将真实数据库迁移到 schema v21；本轮没有迁移本机用户数据库。这个窄闭环不表示持续自主探索、学习或任意工具执行已完成。


### 持续认知与学习候选

新增 `app/cognition/`。现有自主开关开启时，L0/L1 在本地维护 C/S/G/L/R/E，针对明确记忆和生活事件创建可恢复的工作项，每轮最多处理一个。R37（schema v19）把有明确生活事件来源的关心跟进作为独立 `world_followup` 候选，并加入 `learning_practice` 候选。生活跟进要求同时授权 `world_followup` 与 `intention_reminder`；撤权会使待跟进返回 proposed，重新授权后仅对仍有效的已登记日期重新排队。学习候选要求服务器开启 `learning.enabled`、开放此类别、管理员个人 profile 同时启用自主循环与该类别，且学习任务在每日数量/预算内。选中的候选只记录精确意图/任务来源并进入现有本地状态流；课程任务仅标为 active，不调用模型、读取资料、执行工具或外发。每日经历巩固是本地确定性汇总，需在服务器和个人策略中同时允许 `memory_consolidation`；到达 `learning.consolidation_local_time` 后按配置时区汇总前一日通过校验的工具经历与证据 ID，错过多日会按序补齐，源证据撤回会使相关日期及其后的派生汇总失效。默认学习和自主循环均关闭；反思/联想处理限于有效本地记忆的词项关联与资料检查；无候选则安静，沉默不产生催促，过期项不重复重建。该过程不生成隐藏思维链。

升级须先停止旧服务、备份数据库，再用已有迁移命令升级到当前 schema 后启动。当前版本号由 `app.storage.db.SCHEMA_VERSION` 和迁移目录共同维护。源码更新不会替你修改运行中的数据库或开启自主开关。查看本地状态：

```powershell
.\.venv\Scripts\python.exe -m app.cli cognition-status --db .\data\loverghost.db
```

该命令不迁移、不推进任务，不发起模型调用；思绪仅显示任务标签和来源引用。详细分期与尚未完成项见 `docs/10_自主认知引擎.md`。

### 基于已登记日程的主动关心（默认关闭）

schema v21 增加主动消息草稿状态，用于区分排队、生成中、成功、失败与结果未知，避免进程重启后重复付费或重复发送。认知循环仍由本地规则决定是否有到期关心意图；DeepSeek 只将日程标题、日期和状态改写成一条简短、轻松且不施压的问题。模型内容必须通过严格 JSON、唯一问句、主题词锚定和无推测/愧疚话术检查，并再次核对日程版本、撤权状态、预算、静默时间、频率和 owner 目标。敏感日程、无效或已删除来源会停在失败/待审阅状态；DeepSeek 结果未知时不会重试；Mock 文本永不进入真实微信外发。该能力不读取聊天历史，也不从未回复推测情绪。

服务端上限只由 `LIFEAGENT_AUTONOMY_ENABLED`、`LIFEAGENT_AUTONOMY_ALLOWED_CATEGORIES` 和两个微信环境变量打开；管理员个人 profile 还需明确授权 `world_followup`、`intention_reminder` 与微信主动发送。代码与环境默认全部关闭。配置后应先用 `scripts/start-project.ps1 -CheckOnly` 核对设置，再备份并迁移数据库；状态页显示已授权不代表真实微信已送达。一次外发实验需检查 `model_calls.purpose='autonomy_message'` 的账本和微信实际收件结果。


### 认知研究与主动分享（默认关闭）

升级数据库前先备份，再执行 `python -m app.cli migrate`。研究任务需登录后确认研究问题与来源方式：可手动给出 1–3 个 HTTPS 地址，或在明确启用搜索配置后把该问题发送给 Brave Search 发现候选地址。候选链接仍由系统安全读取器校验并取证。启用自主研究需要在 `config/defaults.yaml` 中显式开启 `autonomy.enabled`、`learning.enabled`、`web_read.enabled`，并在允许类别中加入 `cognitive_research`。启用前确认模型密钥、价格和日/月预算；资料摘录会发送给配置的模型并产生费用。数据库升级只可对备份或临时库验证；真实用户库迁移需单独授权。

研究结论只保存短摘要、未解决问题和来源证据，不保存思维链。模型只能引用该次读取的证据。后续研究只可继续读取本次确认地址或获准问题发现的地址列表，最多 3 步。失败或外部结果未知时停止自动重试。要主动分享，需同时允许 `cognitive_share`；若希望通过个人微信发送，还需开启微信通道和 `channels.wechat_proactive_enabled`，并单独授权真实发送。默认不开启。

工作区“自主认知”页展示动机、有效思绪和研究摘要，并可人工确认问题/地址，或在配置搜索密钥后同意把问题发给外部搜索，再取消尚未开始的研究。搜索默认关闭；只传当次研究问题，不传聊天记录或个人记忆。搜索最多 3 个结果，每日 1 次、每月 20 次，每次按 ¥0.10 预留费用并计入后台预算；未知结果不会重试。可运行 `scripts/configure-brave-search.ps1` 在隐藏提示中填写已有的 Brave Search API Key；脚本仅设置当前 Windows 用户环境变量，不验证密钥、不注册账户、不调用搜索 API。该供应商需要的账号/计费条件由用户自行确认。真实搜索、阅读和账单仍需单独验收。对应状态也可由登录保护的 `GET /v1/cognition` 查看。模型调用预算共享已有日/月上限，并额外受后台预算比例限制。自主策略仅使用明确反馈训练，沉默不作为负反馈；策略调整先限定在上下文类别与时段，不能替代安全硬门。
