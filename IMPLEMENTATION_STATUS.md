# LoverGhost 实施状态与 V4.0 发展目标

评估日期：2026-12-02
范围：仓库文档、接口/事件/数据库契约、验收样例及当前本机环境。阶段状态只依据本机代码和可复现测试更新；外部能力单独标为 `BLOCKED_EXTERNAL`。本文件顶部是当前结论，下面带日期的实现记录保留历史过程；历史描述与最新状态冲突时以顶部为准。

## 当前进展：生活管理构建（2026-12-02）

- **R56 / T51 日程候选排程：** 微信可按明确日期和可用时间窗请求当天规划；规则引擎只读取当前会话已确认事项，将已有时长的待办按截止时间优先排入空档，并绕开已确认预约。建议只进入本轮模型上下文，不写入日历、不自动改期、不创建提醒。
- **R54 / T49 每周具身智能周报：** 增加默认关闭、按用户时区运行的持久周报配置；每周对上一完整周期进行有界搜索，安全读取并筛选发布日期在该周期内的公开来源，去重后才让模型基于严格 evidence ID 生成摘要。配置和报告经认证 API 管理，Android 权限页可设置主题、周几/时间、时区及是否自动投递；默认不启用、不自动发微信。
- **边界：** 没有明确可用窗口时先询问；事项时长未知不猜；固定预约冲突或时长未知时停止给出排程；路线耗时尚未接入本候选计算，回复需提示通勤未计入。查询和计划均受会话隔离及模型输入预算限制。
- **本地验收：** R56/T51 原定向回归 **37 passed**；周报、OpenAPI 和来源回归 **20 passed in 4.85s**；本次 Python 全量回归 **433 passed in 95.03s**。Python 版本为 3.12；`compileall`、验收 JSON 解析及 `git diff --check` 通过。仅使用 Mock/FakeClock/临时 SQLite，没有外部调用或个人数据库操作。
- **限制与阻塞：** 通勤路线尚未接入日程建议；本机缺少 Android SDK，无法构建/验收 APK。真实 DeepSeek 摘要质量、Brave 来源覆盖、微信投递及服务器运行均未验收；外部调用保持关闭。

## 本轮实施计划：生活规划通勤联动与每周专题周报（2026-12-02）

1. **R52 / T47 通勤进入日程候选：** 仍待路线估时与候选排程集成。先取得明确的出发/到达地点与查询授权，再复用新鲜路线；不读取设备定位、不猜坐标、不把过期结果用于排程。T47 保持部分完成。
2. **R54 / T49 周报闭环：** 已实现默认关闭的持久周报配置和按用户时区触发的幂等周任务；复用 Brave 与安全网页读取，筛选上一完整周内有明确发布日期且去重的来源；结构化摘要只可引用输入的 evidence ID。预算、搜索/读取开关或服务器/个人 `weekly_digest` 权限任一关闭时不进行对应外部操作。
3. **送达和管理：** 已提供 owner-only 报告、认证/CSRF/版本检查/审计 API 和 Android 管理设置。自动微信投递默认关闭；只有显式启用，且既有服务器/个人权限、通道、频率和静默门均通过时才建立 owner-only outbox。真实投递仍待外部验收。
4. **验收与发布：** T49 的 FakeClock、FakeSearch、FakeReader、MockProvider、临时 SQLite 定向和全量验收通过；文档/静态检查通过。实现已于 `0e233fb`（`实现具身智能周报调度与管理`）中文提交并推送至 `origin/main`。

**外部边界：** 不使用真实 AMap/Brave/DeepSeek 密钥、不产生付费调用、不迁移个人数据库、不发送真实微信消息。测试只能证明本地闭环；真实来源质量、API 成本与 iLink 投递仍标记 `BLOCKED_EXTERNAL`。

**R54/T49 当前交付：** schema v32（迁移 0031/0032）保存来源发布日期、周期运行及来源关联；`app/cognition/weekly_digest.py` 实现用户时区周计划、上一个完整周范围、搜索预算与去重、发布日期窗口过滤、严格 evidence ID 摘要校验、暂停/撤权、未知结果不盲重试、owner-only 草稿/投递和来源删除失效。`GET/PUT /v1/admin/weekly-digest` 管理配置与运行历史；Android 面板提供主题、周几、时间、时区及自动投递开关。定向回归 `tests/unit/test_weekly_digest.py tests/unit/test_openapi.py tests/unit/test_growth_sources.py` **20 passed**。真实 Brave/DeepSeek/微信均未调用；Android APK 因本机没有 SDK 标记 `BLOCKED_ENV`。

## 本轮实施计划：记忆连续性与时间感知主动场景（2026-12-01）

用户提供的微信截图显示，助手在该次对话中只找到有限聊天摘要，未取回预期的个人记忆。它说明需要核对记忆是否进入当前数据库、是否可检索，以及模型是否拿到了记忆的时间和来源；仅凭截图不能判定用户数据库是否缺少初始种子。本轮只用代码和合成数据验证，不读取或迁移个人数据库。

1. **R49 记忆写入、召回与时间标注：** 在普通聊天中，只对明确第一人称、低敏感的偏好/习惯/当前活动句式建立 `proposed` 候选；从不由此自动激活或宣称已保存。明确询问记忆时检索权限范围内所有有效记忆类型，不只偏好/关系四条；送入模型的每条记忆带观察/更新时间与有效期，避免把旧摘要说成当前状态。添加“合成初始记忆导入→跨会话检索→ChatWorker 实际请求上下文”集成验收。
2. **R50 对话停顿后的关心：** 新增独立 `conversation_followup` 类别，服务器、个人策略和 Android 管理页逐层授权，默认关闭。只对已送达且以问题结束的个人微信回复计时；3 小时无新用户消息时生成首条轻松问候，首条确实送达后仍无回复，再等待至少 4 小时，最多追加一条温柔俏皮的收尾。收到用户新消息立即撤销待发跟进。UTC 时间用于时长和持久化，本地 IANA 时区用于免打扰/日内策略；遵守预算、频率、停止类别、过期与发送前复核。iLink 未公布令牌有效期，`conversation_followup` 跳过项目自设的 90 秒预检查，尝试真实入站令牌并记录上游结果；其他通知保留短窗口门，长间隔真实送达仍待外部验收。
3. **场景扩展边界：** 保留现有用户明确录入的日程/待办作为其他场景来源；日期级事件不推断小时，未知时间不设定触发点。整理后续可扩展场景清单及证据/时间/撤销合同；不把“沉默”当成负反馈或同意。

**待验证：** 记忆召回查询分类、不同有效期的旧/新记录排序、权限撤回后的在途竞态、微信旧令牌长间隔真实送达。真实模型/微信发送、个人数据库迁移及手机真机体验不属于本轮验收。

**本轮进度（R49/R50）：** R49 已提交 `4addf22`（强化跨会话记忆写入与召回）；本轮 R50 对话停顿关心已实现本地闭环：获准且已送达的个人微信问题回复 3 小时后最多问候一次，首条确认送达且仍无新消息后再等 4 小时，最多追加一条轻松收尾。两阶段都复核类别、静默时间、频率、预算、来源、撤权、用户新消息和到期；时长基于 UTC，静默时段基于用户 IANA 时区。定向回归 **86 passed in 18.53s**；隔离配置后的全量 Python 回归 **385 passed in 65.32s**；`compileall`、管理 JS/Service Worker 语法、验收 JSON/OpenAPI YAML、`git diff --check` 通过；Android `assembleDebug testDebugUnitTest` 成功生成 debug APK。T45 登记为 partial；真实微信对旧令牌的长间隔接受/投递和权限修改时已经进入外部发送调用后的撤回仍 `BLOCKED_EXTERNAL`，不能由 FakeWeChat 结果替代。

## 本轮实施计划：生活规划、通勤与专题周报（2026-12-01）

现状核对：`world_events` 只支持日/月/未知日期；WeChat 聊天内只有极窄的明确记日期语句，没有时分、地点、持续时间和确认流程。`intentions` 能存带时区的截止时间，但一般到期待办走本地 Web outbox；个人微信仅覆盖已有少数关心场景。仓库没有通勤路线 API 或周报定时器。Brave 搜索已有安全读取和预算/配额模块，但默认关闭，研究仍由显式审批或已确认兴趣触发。

1. **R51 时间化日程与聊天确认：** 新增可保留时区、地点、持续时间和提醒偏好的结构化记录；对聊天中识别到的事项只生成待确认草案，使用严格 schema 校验；只接受用户明确确认后写入有效日程，澄清/取消/过期均不产生真实安排。不保存或执行模型内部推理。
2. **R52 通勤数据与规划建议：** 建立高德 Web Service 适配器（驾车/公交）；密钥仅由环境变量提供，默认禁用。地点、坐标和查询须明确授权；路线估时保留提供方、查询时间、方式与结果状态。规则引擎根据用户确认的固定事项、持续时间和通勤缓冲提出候选方案，方案仅待用户确认，不自动改期。
3. **R53 定时微信提醒：** 独立的 `calendar_reminder` 类别受服务器与个人两层权限控制，默认关闭；到点任务进入现有 owner-only outbox，遵守时区、静默时间、频率、预算、撤权和幂等；改期、取消或用户回复撤回旧提醒。真实 iLink 长间隔投递仍独立标 `BLOCKED_EXTERNAL`。
4. **R54 机器人与具身智能周报：** 新增用户明确配置的每周主题/时段与持久任务；复用 Brave 受限搜索、安全网页读取与模型预算，结果必须带发布日期、来源 URL/evidence ID、范围和不确定性；周报作为 owner-only 草稿，经 `weekly_digest` 权限与发送门控后才可发微信。无有效来源、预算不足、权限关闭或未知结果时不伪造/不盲重试。

**验收映射：** T46 聊天草案→显式确认/取消/澄清及状态持久；T47 假传输高德路线→时区可复现的规划候选→确认后才写日程；T48 定时队列→owner-only 微信 Mock、撤权/改期/静默/幂等；T49 FakeSearch/FakeReader/Mock 生成具来源的一周报告→每周调度→可取消投递。每项先定向测试再完整回归，并逐个中文提交。

**外部待验证：** 个人需配置 `AMAP_WEB_SERVICE_KEY` 和/或 `BRAVE_SEARCH_API_KEY` 才能真实查询；不注册账户、不试探密钥、不调用付费 API、不向微信发送、不迁移个人数据库。真实路线质量、供应商费用、DeepSeek 周报语义质量、旧微信上下文在计划时延后的有效性及真实送达均需单独验证。

## LIFE-PLANNING-01 微信事项草案与显式确认（本地实现完成；外部验收待做，2026-12-01）

- **实现：** schema v28 增加待确认草案及已确认事项表。聊天仅在检测到安排线索或已有待确认草案时向模型索取严格结构化候选；使用 Pydantic 严格字段校验、IANA 时区和带偏移 ISO 时间校验。模型不能直接写日程。候选按来源消息保存为 24 小时待确认草案；用户补充信息会替换旧草案并保留两轮来源。只接受精确“确认/确认安排/就这样”等命令落库，明确取消、超时、无效模型输出、过往时间和不匹配时区都不会产生正式事项。确认不再调用模型，且同一入站事件重复处理不会重复建项。
- **代码与验收映射：** `app/life_planning/schemas.py`、`app/life_planning/service.py`、`app/chat/worker.py`、`migrations/0028_life_planning_proposals.sql`、`app/storage/db.py`；T46 与 `tests/unit/test_life_planning.py`、`tests/unit/test_chat_worker.py`、`tests/unit/test_storage.py`。
- **验证：** 生命周期/聊天/迁移定向回归 **38 passed in 4.24s**；最终 Python 全量回归 **393 passed in 171.27s**；Python `compileall` 与 `git diff --check` 通过。仅使用 FakeClock、合成微信入站、Mock provider 和临时 SQLite，没有调用外网、DeepSeek、个人数据库或微信出站。
- **限制：** 当前仅在微信聊天后端生成草案并确认；日程候选规划、地址地理编码、日程查看/编辑 API 仍未实现。DeepSeek 对自然语言日期的实际提取、真实微信回执、schema v27 用户库备份迁移后启动及 Android 真机仍待独立验证；后续真实 API/外发需另行授权。

## LIFE-AGENDA-01 微信日程回顾上下文（本地验收通过；外部验证待做，2026-12-02）

- **实现：** 在用户询问“今天/明天有什么安排”、日程或路线时，仅从当前会话读取已确认且未取消/完成的事项，覆盖今天起未来 15 天和无定时待办，按事项自己的 IANA 时区格式化；最多取 5 项，模型输入预算不足时可优先压缩/舍弃上下文。普通日程问答不带地点；只有明确询问地点/导航/通勤时，才向模型提供标题命中事项的位置，未命中时最多提供最近一条含地点事项。模型须将已确认事项当作事实来源，无记录时不推断用户没有其他安排。
- **代码与验收映射：** `app/life_planning/service.py`、`app/chat/worker.py`；T50 与 `tests/unit/test_chat_worker.py`。
- **验证：** 聊天上下文/规划/记忆定向回归 **32 passed in 4.15s**；Python 全量回归 **411 passed in 120.82s**。覆盖计划确认后回顾、用户时区、会话隔离、地点最小化，以及旧考试/历史对话查询不误入事项提取模式；没有真实模型或外部调用。
- **限制：** 这是问答上下文，不是多事项自动排程；没有基于通勤时间腾挪时段、冲突重排或日程编辑接口。T50 `passed_local`；真实模型答案质量仍待实用评估。

## LIFE-PLANNER-01 微信日程候选排程（本地 Mock 验收通过，2026-12-02）

- **实现：** 当用户在微信明确请求安排今天/明天/后天或 ISO 日期，并给出 `09:00 到 18:00` 这样的可用时段时，ChatWorker 只读取当前会话已确认的待办与预约。纯规则算法按截止时间、创建顺序把明确时长的待办排进最早可用空档，固定预约占用原时段；建议进入模型上下文，作为临时方案展示，不会写入计划表、自动改期或创建提醒。
- **安全边界：** 缺少日期/可用时段时要求澄清；不猜测待办时长；已确认预约时长未知或预约重叠则不输出可执行排程；处理 IANA 时区的 DST 不存在/歧义时段。只提供必需的标题/时长/日期时间，不提供地点；模型输出携带 `schedule_candidate` 时不会借此保存新日程。当前标记 `commute_included=false`。
- **代码与验收映射：** `app/life_planning/planner.py`、`app/life_planning/service.py`、`app/chat/worker.py`；R56/T51 与 `tests/unit/test_life_day_planner.py`、`tests/unit/test_chat_worker.py`。
- **验证：** `.venv\Scripts\python.exe -m pytest tests/unit/test_life_day_planner.py tests/unit/test_life_planning.py tests/unit/test_chat_worker.py -q` → **37 passed in 3.47s**；`.venv\Scripts\python.exe -m pytest -q` → **419 passed in 65.84s**；Python **3.12.16**。另有 `compileall`、验收 JSON 解析、`git diff --check` 通过。不调用 DeepSeek、高德、Brave、微信外发或个人数据库。
- **限制/后续：** 当前只生成对话建议，不能一键确认多条安排、不能利用真实通勤时长腾挪路线，也没有自然语言窗口解析以外的常规作息配置。真实模型的日期识别与排程回答质量、真实路线/地址授权、微信外发均待独立验收。T51 `passed_local`；R52/T47 整体仍为 `partial`。

## COMMUTE-ADAPTER-01 高德路线估时适配器（本地 Mock 通过；规划集成与外部调用待做，2026-12-01）

- **实现：** schema v29 新增只保存 HMAC 路线摘要的短期缓存及无原始地点的请求账本。驾车与公交接入高德 Web Service 路径规划 2.0 固定 HTTPS 域名；需要 `LIFEAGENT_COMMUTE_ENABLED=true`、环境变量 `AMAP_WEB_SERVICE_KEY` 与调用方显式传入地点授权。默认关闭，转址拒绝；键、坐标、地址不进日志或缓存明文。每日最多 5 次、每月最多 50 次未缓存请求，失败尝试也计入限额；配额先由短 SQLite 写事务原子预留，网络请求不占数据库写锁。缓存默认 15 分钟；外部失败使用固定错误码且不自动重试。官方接口的参数/字段依据：[高德路径规划 2.0 Web 服务 API](https://lbs.amap.com/api/webservice/guide/api/newroute)。
- **代码与验收映射：** `app/life_planning/routes.py`、`app/settings.py`、`config/defaults.yaml`、`migrations/0029_route_estimate_cache.sql`；`tests/unit/test_commute_routes.py`、`tests/unit/test_settings.py`、`tests/unit/test_storage.py`。
- **验证：** 路线/设置/schema 定向回归 **32 passed in 1.26s**；Python 全量回归 **406 passed in 175.87s**；使用 FakeTransport 和临时数据库覆盖驾车/公交参数、时区化发车时间、明确授权、关闭状态、缺少 key、大小/响应/转址拒绝、原子配额预留及失败计数、活动事务拒绝、缓存过期与地点明文不落库。没有对高德发起请求。
- **限制：** 当前没有地址地理编码、聊天里的地点授权/确认、日程候选生成或路线时间写入；因此不是完整通勤规划。真实 key、配额与可能费用、实际路线质量均未验证，T47 仍为 partial；地理数据出站只有在显式授权并自行开启配置后才可发生。

## LIFE-REMINDER-01 已确认事项定时微信提醒（本地 Mock 通过；真实渠道待验，2026-12-01）

- **实现：** schema v30 为显式确认且带明确提醒偏好的预约/待办建立持久提醒记录。自主 Worker 按时检查，只在自主总开关、服务器与个人 `calendar_reminder` 类别、微信主动发送通道均有效时，把 owner-only 消息放入现有 outbox；同时遵守静默时段、每日频率、最小间隔与到期时间。预约被取消、完成或 revision 改变时会撤销待发提醒；outbox 的 failed/unknown/sent 结果不会再次发送。确认回复说明提醒已建立及权限限制。Android 与 PWA 权限面板增加“日程微信提醒”类别；服务器默认类别上限允许管理员显式启用，但自主总开关、个人授权、微信通道默认仍关闭。
- **代码与验收映射：** `app/life_planning/reminders.py`、`app/life_planning/service.py`、`app/autonomy/worker.py`、`app/admin/server_policy.py`、`app/autonomy/preferences.py`、`migrations/0030_calendar_reminders.sql`、`mobile/android/app/src/main/java/com/loverghost/mobile/MainActivity.java`、`app/web/static/app.js`；T48 与 `tests/unit/test_life_calendar_reminders.py`、`tests/unit/test_life_planning.py`、`tests/unit/test_autonomy_preferences.py`。
- **验证：** 定向日程/提醒/权限/迁移回归 **48 passed in 16.97s**；Python 全量回归 **410 passed in 175.06s**。提醒使用 SQLite 临时库与 FakeWeChat 验证确认才持久化、重开连接后仍可调度、权限门、幂等、静默时段、过期不补发、取消后撤销 outbox、Mock 送达及发送状态恢复。Android `assembleDebug testDebugUnitTest` 成功，输出 debug APK；没有发送个人微信消息。
- **限制：** 到期消息仍受 iLink 上下文有效性与真实微信回执限制，未验证长间隔实际送达；当前没有日程修改/删除 API，revision 变更撤销路径由底层实现但暂未提供用户操作入口。T48 保持 `partial`。

## R48 Android 原生状态与权限控制中心（APK/单测通过；真机验收待做，2026-12-01）

目标：Android 应用不提供聊天入口；聊天只通过个人微信。主屏只提供真实运行统计、权限开关，以及可展开管理的“当前记忆”。本地局域网可用于当前联调，连接地址可由用户修改，后续可换成 HTTPS 服务器地址。

实现：以 Material Components for Android 1.14.0 原生控件替换 WebView；按 Logo 使用深海军蓝、冷紫与心跳绿配色，窗口内容应用系统状态栏/导航栏/display cutout insets，页面使用纵向滚动与易触控组件。APK 不再含聊天入口，微信承担日常对话；Android 只显示真实总览/费用/Worker/微信状态、服务器权限上限、个人权限和折叠式“当前记忆”。管理员密码仅用于本次登录，Cookie/CSRF 保存在内存；服务地址单独写入 app preferences，API 调用限制在已配置同源。

记忆管理复用真实 API，支持查看并检索 active/proposed、确认/拒绝、修改结构化内容、显示人工判断的归并候选并要求显式确认，以及选择来源范围后先预览删除数量再二次确认。页面保留刷新、改服务器地址、返回、退出和登出；原有 PWA、后端生活管理及其他数据能力保留，但不显示在 APK。

验证证据：仓库脚本 `scripts/build-android-apk.ps1` 成功完成 `assembleDebug testDebugUnitTest`（Gradle 46 秒）；Java 编译通过，`ServerAddressTest` **3 passed / 0 failed**；Material 1.14.0 依赖解析成功；9 个 Android XML 资源/Manifest 可解析；`git diff --check` 通过；源代码检索确认原生 Activity 不再包含 WebView、CookieManager 或聊天输入/页面。APK `mobile/android/app/build/outputs/apk/debug/app-debug.apk` 已生成，package `com.loverghost.mobile`，versionCode 2 / versionName 0.2.0，大小约 6.45 MiB。构建有 SDK XML v4 版本提示及 Gradle 未来兼容性提示，但不影响本次成功结果。

未完成项：`adb devices -l` 没有发现已连接设备，仓库 SDK 未安装 emulator；因此无法在真机上核对异形屏 cutout、横屏、IME/键盘、触控观感、管理员登录后 API 页面及 Android 返回/退出。上述设备验收仍为 `BLOCKED_EXTERNAL`，生成 debug APK 不等于手机端体验全部验收。请安装 APK 后重点检查 R48 列出的本机 URL 连接/HTTPS 切换、登录登出、两层权限保存/撤权、记忆更正/归并/删除范围与异形屏布局。

## 本轮实施计划：记忆归并、技能练习、自然对话与持续运行（2026-12-01）

用户提出四项仍未完善的能力，本轮按以下顺序补齐可本机验收的闭环，每个独立功能分别使用中文 Git 提交：

1. **真人对话自然度：** 精修中文提示规则与固定场景评分表，重点处理简短接话、自然延续、少用客服式话术、俏皮不过量、严肃时温暖认真。自动测试只验约束与场景覆盖；真人盲评未完成前不宣称达到真人水平。
2. **语义记忆归并：** 在不自动改写事实的前提下，为同主体/谓词的高度相似候选提供保守匹配、显式确认、来源合并和冲突保留；来源、有效期、置信度、删除依赖均须可追溯。
3. **技能练习与评估：** 将当前固定样例验收扩展为有限、可重复的练习/留出集结果记录；输入正文不落库，记录版本哈希、结果与脱敏证据。不得把简单文本变换或自评分包装成通用技能学习。
4. **持续运行：** 补充可跨进程重启检查的 tick 心跳/运行记录与恢复验收；执行可复现本地短时 Mock soak。目标 Linux 资源约束与 72 小时运行属于 `BLOCKED_EXTERNAL`，不得用 Windows 短测替代。

**共同验收：** 每阶段先跑新增定向测试，再跑完整 Python 测试及必要的浏览器回归、静态检查；样例使用合成数据，不读取生产库、不迁移个人库、不发微信。用户已批准的 DeepSeek 合成对话调用单独记录在下方。若实际范围超过现有安全/数据契约，先收窄实现并记录限制。

## 三项能力验收进度（2026-12-01）

- **自然对话：部分通过。** 使用真实 `ChatWorker` + 已配置的 DeepSeek Flash，在临时 SQLite 上完成 11 轮合成对话调用，事件 11/11 完成；实际结算约 ¥0.047022，微信/outbox 0 条。复测发现模型曾将现编故事说成亲身经历；已强化人格提示与 v4 场景约束，真实模型复测明确标为“现编一个”。尚未完成真人盲评，因此不能认定自然度验收完成。未读取个人数据库或聊天上下文。
- **记忆与技能：本地闭环通过，泛化能力未证明。** 单测全量 371 项、移动端 E2E 全量 15 项通过；对应测试覆盖来源可追溯的同字段记忆冲突候选、用户确认后归并、版本化固定技能练习与评估。不能据此声称系统能独立发现语义等价、学会通用技能或跨任务迁移。
- **持续认知：重启恢复本地通过，长时稳定性待验。** 隔离库中的 Mock `AutonomyWorker` 跨两次进程启动运行 7 个 tick，失败 0、模型调用 0、消息 0；这只是短期机制检查。T18 首次临时 `.service` 运行 23 秒后被 WSL 停止且无报告，已作废；当前 `loverghost-t18-20261201.scope` 于 2026-12-01 19:55:27（香港时间）启动，进程级 `MemoryMax=2 GiB`，Mock 每分钟一轮，预计 2026-12-04 19:55 后满 72 小时。当前运行尚未通过，主机睡眠/关机可能中断。
- **外部边界：** 未启动用户服务、未迁移个人 v23 数据库、未调用生产资料源、未向微信发送消息；当前保存的微信上下文已过期，无法据此验收真实主动送达。真实环境仍须另行记录。

### 对话语气改进（提示词契约与有限真实样例复测通过；真人质量未评，2026-12-01）

- 已加强自然接话：回应具体内容，避免改写复述、客服式套话和固定求助邀请；用户收住话题时不再追问。中/高好奇心都明确每轮最多一个具体问题。保持用户指定的俏皮风趣、认真温暖，但严肃场景不玩笑、不假装真人经历。
- 场景集升为 v4，增加不复述、尊重停顿、单一相关追问及虚构故事不得冒充亲历；新增人工盲评协议和“真人评价未进行”标记。
- 验证：`tests/unit/test_conversation_quality.py` **5 passed**；真实 DeepSeek ChatWorker 合成对话发现并修复虚构亲历问题，独立复测明确标记为现编内容。定向回归只验证契约，真人盲评仍未进行。

### MEMORY-CONSOLIDATION-02 同字段候选与人工确认归并（本地实现完成，2026-12-01）

- 同 type/主体/谓词/有效期的明确记忆若值不同，只列入“需核对”候选，并说明系统没有判断语义等价。手机记忆页由用户确认前先弹出确认；归并保留主记录原值，另一条变为 superseded，依赖关系汇总两边来源、审计记录，幂等键与 revision 防止重复/过期写入。删除预览能沿归并关系包含两条记录与来源。没有 LLM/embedding 自动判断。
- 代码：`app/memory/store.py`、`app/memory/api.py`、`app/memory/schemas.py`、`app/web/index.html`、`app/web/static/app.js`、`app/web/static/app.css`、`app/web/service-worker.js`、`spec/openapi.yaml`。测试：`tests/unit/test_memory.py`、`tests/unit/test_openapi.py`、`tests/unit/test_web.py`、`tests/e2e/test_mobile_workbench.py::test_mobile_requires_explicit_confirmation_before_merging_memory_candidates`。
- 验证：记忆/API/OpenAPI/Web 定向 **19 passed in 5.85s**；手机浏览器 E2E **1 passed in 4.42s**；JS 与 Service Worker 语法及 `git diff --check` 通过。全量回归待本轮最后执行。合成 SQLite，无真实库迁移、模型调用或外发。

### SKILL-PRACTICE-01 受限技能练习与结果评估（本地实现完成；能力成长未证明，2026-12-01）

- schema v25 新增版本绑定的练习结果表。管理页可对固定 `safe_text_excerpt.v1` 输入练习文本和期望输出，服务端即时运行确定性纯文本变换、逐字对照，并返回实际输出。数据库只记录 skill/version、字数、请求摘要、通过标记和时间，不存练习正文/输出；同一幂等键重放不重复计数，改用其他请求体返回冲突。固定样例评估与用户样例通过率分别显示；生产执行仍关闭。
- 代码：`migrations/0025_skill_practice_records.sql`、`app/storage/db.py`、`app/growth/skills.py`、`app/growth/api.py`、`app/growth/schemas.py`、`app/web/static/app.js`、`app/web/static/app.css`、`app/web/service-worker.js`、`spec/openapi.yaml`；测试：`tests/unit/test_growth_skills.py`、`tests/unit/test_openapi.py`、`tests/unit/test_storage.py`、`tests/e2e/test_mobile_workbench.py::test_mobile_growth_panel_can_preview_only_manually_approved_skill`。
- 验证：技能/学习/OpenAPI/Web/迁移定向 **30 passed in 9.73s**；手机浏览器 E2E **1 passed in 4.75s**；JS/Service Worker 语法与差异空白检查通过。迁移只作用于临时测试库。用户提供的预期结果可自行定义，所以通过率只是该固定变换与用户标签逐项一致的比例，不等于独立能力评估；没有模型训练，也未证明任务迁移或自主学习。

## AUTONOMY-RUNTIME-02 自主循环持久运行与重启检测（本地实现完成；目标服务器长测未验收，2026-12-01）

- **实现：** schema v26 新增 `autonomy_worker_health`，持久化启动次数、tick 总数、当前 tick、最近成功时间、连续失败次数和固定脱敏错误类别。正常关闭记录 `stopped`；重启发现上次状态仍 `running`、tick 中断或失败尚未恢复时标记 `degraded`，首次成功 tick 后清零连续失败数。手机总览显示最近成功 tick、启动次数和运行轮数。权限、聊天、外发行为没有因持久运行状态而扩大。
- **代码/测试映射：** `migrations/0026_autonomy_worker_health.sql`、`app/autonomy/health.py`、`app/autonomy/worker.py`、`app/admin/api.py`、`app/admin/schemas.py`、`spec/openapi.yaml`、`app/web/static/app.js`；`tests/unit/test_autonomy_worker_health.py` 验证故障恢复、跨 worker 重启、tick 中断、空闲期异常退出与 readiness；`tests/e2e/test_mobile_workbench.py::test_mobile_dashboard_explains_sanitized_autonomy_worker_failures` 验证手机显示。
- **验证：** 自主 worker 健康定向 **17 passed in 2.77s**；Python 全量单测 **369 passed in 61.34s**；手机端完整浏览器套件 **15 passed in 56.74s**；`compileall`、前端 `node --check`、`git diff --check` 通过。浏览器辅助 fixture 改为等待管理页最终 schema 状态，避免在初次异步读取完成前修改权限控件。
- **M6 本机证据：** T20 合成 30 天轨迹事实题 **10/10**、事件记录 **20/20**、外部调用 0。Windows 5 秒 Mock soak 完成 **10**、幂等重放 **10**、重复 **0**、错误 **0**、p95 **32 ms**、峰值工作集 **45,895,680 bytes**；Linux soak 需要在进程级 cgroup ≤2 GiB 下连续运行 72 小时。轨迹固定集不代表 LLM 或真人质量。
- **限制：** 这里验证的是健康状态持久化和进程重启识别，不是 OS 自动拉起/守护或服务器长期稳定性。Linux 72h soak、服务管理器故障注入和真实微信送达仍未验收。数据库迁移仅用于隔离测试库；真实 DeepSeek 调用仅限上述合成对话验收，未访问个人记忆或发送微信。


## AUTONOMY-OBS-01 后台自主循环故障可观测性（本地实现完成；运行时待验收，2026-12-01）

- **实现：** `AutonomyWorker.serve()` 不再静默吞掉整轮异常。异常被映射成固定脱敏类别，日志仅记录类别和连续失败次数；管理总览额外提供类别、时间和连续失败数。成功 tick 清零连续失败数并保留最近一次错误供排查。启用自主循环时，连续失败会令 `/readyz` 返回 503。手机管理页显示失败类别、轮数以及后续恢复状态。没有增加模型重试、外发、数据库写入或迁移。
- **代码/测试映射：** `app/autonomy/worker.py`、`app/main.py`、`app/admin/api.py`、`app/admin/schemas.py`、`spec/openapi.yaml`、`app/web/index.html`、`app/web/static/app.js`；`tests/unit/test_autonomy_worker_health.py` 覆盖异常类别脱敏、循环失败与恢复、readyz 和管理 API；`tests/e2e/test_mobile_workbench.py::test_mobile_dashboard_explains_sanitized_autonomy_worker_failures` 覆盖手机端提示。
- **验证：** 聚焦后端、API、OpenAPI、Web 测试 **18 passed in 5.08s**；Python 全量测试 **352 passed in 59.33s**；手机浏览器 E2E **12 passed in 46.48s**；Python `compileall`、前端 `node --check`、`git diff --check` 通过。所有测试使用合成异常、Mock、隔离数据库；没有运行个人服务、真实模型调用、微信消息或数据库迁移。
- **限制：** 错误状态只保存在当前 worker 进程内，服务重启后连续失败计数归零；日志不含异常正文，当前只能依据固定类别诊断。需要在目标服务器常驻运行后继续验收实际恢复、日志采集及手机实时刷新。

## M6-EVAL-01 记忆轨迹与稳定性复核（T20 本地通过；T18 72 小时长测进行中，2026-12-01）

- **T20 轨迹评估：** `.venv\Scripts\python.exe -m app.cli evaluate-trajectory` 回放 30 天/30 条合成消息；固定事实问答 **10/10（100%）**，生活事件日期/精度 **20/20（100%）**，均超过 90% 目标，失败项 0，外部调用 0。该结果只覆盖确定性记忆检索与状态回放，不代表 DeepSeek 自由问答质量、生活理解或真人体验。
- **T18 短时冒烟：** `.venv\Scripts\python.exe -m app.cli mock-soak --duration-seconds 5 --interval-seconds 0.5` 在 Windows 11 临时数据库运行 5.016 秒；Mock 完成 **10**，幂等重放 **10**，重复 **0**，异常 **0**，p95 **31 ms**，峰值工作集约 **45.65 MB**，外部调用 0。
- **验收状态：** T20 本地固定集 `PASS`。当前 T18 Linux 长测运行中，最终状态待定；短测和未满 72 小时的运行均不算通过。测试使用受 2 GiB cgroup 限制的 WSL 临时数据库，强制 Mock 并关闭微信、主动行为和学习，不读取个人数据库或调用模型。长测被中断、失败或目标条件不符时记录失败/阻塞，不冒称通过。

## MEMORY-CONSOLIDATION-01 明确事实精确去重（本地实现完成；语义归并仍待开发，2026-12-01）

- **实现：** 同 type/subject/predicate/规范化 JSON 值、明确来源的 active/proposed 记忆复用原记录；每个新来源以现有 event→memory 依赖关系保留，并记录 `memory.evidence_added` 审计。记忆 API 返回来源 ID（最多 50 个）与总数，手机记忆卡片显示来源数。删除预览与确认会把所有合并来源纳入范围；只删除记忆时对全部证据来源写入重新提取抑制。无新增 migration。
- **边界：** 仅完全一致去重；不同值、近义表达、非明确候选不合并，候选仍需人工确认，不会自动激活。已有历史重复项不会被本功能追溯修改；一般生活记忆整合和冲突澄清仍未完成。
- **代码/测试映射：** `app/memory/store.py`、`app/memory/deletion.py`、`app/memory/schemas.py`、`app/web/static/app.js`、`spec/openapi.yaml`；`tests/unit/test_memory.py` 覆盖重复来源、冲突保留、两种删除范围和 API；`tests/e2e/test_mobile_workbench.py::test_mobile_memory_card_shows_consolidated_source_count` 验证手机展示。
- **验证：** 定向记忆/API/OpenAPI/Web 测试 **37 passed in 8.21s**；Python 全量单测 **356 passed in 59.31s**；移动端 E2E 串行复跑 **13 passed in 52.28s**，新记忆卡片测试 **1 passed in 4.14s**。一次并行全套浏览器运行出现既有临时服务器 teardown 超时，单项和串行全套复跑通过，未确认根因。`compileall`、JS `node --check`、`git diff --check` 通过。测试使用合成事件与隔离 SQLite；无模型/网络、迁移或微信外发。

## DEPLOYMENT-SYSTEMD-01 Linux 服务模板（本地模板完成；目标主机验收受阻，2026-12-01）

- **实现：** 新增 `deployment/loverghost.service`、无密钥且 Mock/微信/主动外发/自主/搜索均默认关闭的 `deployment/loverghost.env.example`，以及安装、手动迁移与管理员初始化、HTTPS 反向代理、升级备份/恢复说明 `deployment/README.md`。systemd 服务使用专用非 root 用户、单 worker、loopback bind、仅信任来自 loopback 的代理头、systemd 文件系统/内核隔离及 `/var/lib/loverghost` 写白名单；不会启动时自动迁移。
- **测试映射：** `tests/unit/test_deployment_contract.py` 校验服务用户、路径、loopback、worker 数、文件系统权限及安全默认环境。
- **验证：** 部署契约单测 **2 passed**；Python 全量单测 **358 passed in 57.89s**；Python `compileall` 与 `git diff --check` 通过。当前 Windows 环境没有 `systemd-analyze`，因此没有执行 Linux unit 语法验证，也没有启动目标服务。
- **外部状态：** systemd 兼容性、实际文件权限、TLS/Session Cookie 行为、Linux 2 GiB/72h soak、生产备份/恢复、手机 HTTPS 访问均 `BLOCKED_EXTERNAL`，需在用户控制的 Debian/Ubuntu 主机验证。此提交只是部署材料，不代表已上线。


## SELF-LEARNING-02 研究资料读取失败可诊断（本地完成；公网读取受环境阻断，2026-12-01）

- **实现：** `ResearchWorker` 现在持久化公开资料读取器提供的固定 `PublicReadError.code`，让 DNS、网络和内容策略失败可以区分；错误记录不包含 URL 查询内容、页面正文或密钥。失败研究不会自动重试，资料读取失败时不调用模型。
- **代码/测试映射：** `app/cognition/research.py`；`tests/unit/test_research.py::test_public_source_read_failure_preserves_safe_error_and_does_not_retry`。
- **本地验证：** 自主学习/研究/记忆来源/分享定向 **73 passed in 6.55s**（含 `tests/e2e/test_autonomous_interest_share.py`）；全量 Python 单测 **335 passed in 54.52s**；Python `compileall` 与 `git diff --check` 通过。所有本地测试使用合成数据、隔离数据库和 Fake provider/channel。
- **真实来源试跑：** 只使用合成兴趣和临时数据库读取公开论文页；安全读取器拒绝了当前环境解析出的非公网地址，记录 `non_public_address` 并阻止后续模型调用。DeepSeek 预留/实际费用均为 **¥0**，微信发送 **0**。没有绕过 SSRF 地址限制，也没有重试该失败研究。
- **外部限制：** 真实公网读取与 DeepSeek 研究仍 `BLOCKED_EXTERNAL`；联网搜索未启用/未配置搜索密钥。Mock E2E 验证了有证据结论到 owner 微信适配器的完整本地路径，但未证明本机真实联网或本次真实手机送达。iLink 外发仍需有效的新鲜 owner 上下文。

## SELF-LEARNING-03 手机端自主研究就绪诊断（本地实现完成；真实服务连通性待点击验收，2026-12-01）

- **实现：** 新增管理员登录与 CSRF 保护的 `POST /v1/admin/research-readiness/check` 及手机管理页按钮。只有服务器/个人自主研究权限、研究任务额度、学习开关和预算总闸全部开放时，才对 DeepSeek、Brave 和公开资料基线 `example.org` 做公网 DNS 校验与 TLS 握手；否则不探测网络。不会发 HTTP 请求、调用模型/搜索 API、读取网页、写入业务状态或修改权限。仅显示密钥存在性，不验证密钥有效性。
- **代码/测试映射：** `app/admin/research_readiness.py`、`app/admin/api.py`、`app/admin/schemas.py`、`app/web/index.html`、`app/web/static/app.js`、`spec/openapi.yaml`；`tests/unit/test_research_readiness.py`、`tests/unit/test_openapi.py`、`tests/unit/test_web.py`、`tests/e2e/test_mobile_workbench.py`。
- **验证：** Python 3.12 全量单测 **341 passed in 57.80s**；手机浏览器 E2E **11 passed in 45.36s**；`node --check`（管理 JS 与 Service Worker）、`compileall`、`git diff --check` 通过。测试使用隔离数据库、合成密钥和 Fake DNS/TLS；无数据库迁移、模型费用或真实微信消息。
- **限制：** 没有从本轮代码测试推断真实主机能连接；只有管理员在手机端点击后才会执行真实 DNS/TLS 探测。TLS 可达不等同 DeepSeek/Brave 密钥有效、实际 HTTP 读取/搜索成功或微信送达。`example.org` 仅是公开来源网络基线，不代表所有网页域名都可访问。没有启动/改动运行中的个人服务配置。

## SELF-LEARNING-01 兴趣驱动的自主资料探索（本地实现完成；真实闭环待运行验收，2026-12-01）

- **实现：** 在既有认知行为竞争中，最多每天从一条用户明确确认、普通敏感级别的兴趣记忆建立一个公开资料探索任务。只在自主研究、学习、网页读取、网页搜索、研究任务额度和 `cognitive_research` 权限同时开启时入队；一次只保留一个排队/执行中的研究任务。任务使用已有安全搜索、公开网页读取、DeepSeek 预算和证据链流程，不采集聊天原文，不猜测兴趣。
- **后续链路：** 研究仍需先在行为竞争中获选；结论可在同一次模型调用中产生自然微信草稿，必须通过结构化校验并与结论关键词对应，随后仍需赢得分享竞争。无搜索配置、无证据、来源变更、预算/权限不足时不会产生分享；最终发送沿用授权、频率、静默和微信上下文限制。
- **代码/测试映射：** `app/cognition/discovery.py`、`app/cognition/loop.py`、`app/cognition/research.py`、`app/cognition/sharing.py`、`app/autonomy/worker.py`、`app/autonomy/intentions.py`、`app/channels/weixin.py`、`app/main.py`；综合闭环测试 `tests/e2e/test_autonomous_interest_share.py`。
- **验证：** 认知种子定向 **17 passed in 1.26s**；研究与认知定向 **48 passed in 5.41s**；全量 Python 单元套件 **329 passed in 54.30s**；端到端 Mock 闭环 **1 passed in 0.30s**；Python compileall 与 `git diff --check` 通过。
- **最新复验（2026-12-01）：** 包含资料错误诊断回归的自主学习/研究/来源/分享定向 **73 passed in 6.55s**；全量 Python 单测 **335 passed in 54.52s**，compileall 和 diff 检查通过。
- **外部状态：** 本轮只用临时 SQLite 与合成数据，没有实际联网搜索、DeepSeek API 调用、微信发送或生产配置更改。用户确认已看到之前的一条微信联调消息；这只验收该次消息，不证明未来无新入站时 iLink 允许自主开新会话。iLink 上下文可复用仍受近期 owner 入站限制。

## WEIXIN-AUTONOMOUS-DELIVERY-02 待发消息等待新鲜会话上下文（本地实现完成；冷启动能力待外部协议验收，2026-12-01）

- **实现：** 个人微信主动外发前先检查 owner 上下文是否在本地 90 秒窗口内；没有时保留待发 outbox，不占发送频率、不造失败记录。若发送前后竞态发现本地上下文刚过期，也会复原同一幂等消息为待发，并记录审计。未生成文案的草稿继续等待。
- **触发：** 微信入站回复已明确送达后，聊天处理器会调用自主 worker 立即投递已完成的待发消息；每次仍重读当前权限、静默时段、类别、频率及预算。只尝试已生成的消息，不在这个钩子中额外请求模型。
- **上下文时间：** 缓存时刻使用本地收到事件的时间，不用可能延迟的服务商消息创建时间。这个 90 秒仅是本地保守门槛，不是 iLink 官方寿命承诺。
- **验证：** 微信外发/研究/主动话题定向 **63 passed in 4.76s**；Python 单元套件 **329 passed in 55.03s**；Python compileall、管理 JS 语法和 `git diff --check` 通过。使用 Mock adapter/临时数据库；没有真实微信发送。
- **外部限制：** 有新入站后可利用该会话上下文投递排队分享；如果长时间没有新入站且缓存已过期，消息会继续等待。任意时间冷启动新会话仍 `BLOCKED_EXTERNAL`，需要确认 iLink 官方支持的主动会话机制。

## ACTIVE-EMOTION-04 / ACTIVE-TOPIC-02 本轮实施计划（2026-12-01）

- **目标：** 让有来源的兴趣话题由 DeepSeek 结合稳定人格和衰减后的表达状态生成自然短消息；以明确反馈和已确认送达更新持久化表达连续性。这里的“情感”是透明、可审计的风格状态模拟，不代表主观体验或真实意识。
- **主动话题路径：** `app/cognition/topics.py` 只排队并创建 `proactive_message_drafts`，不再预先写固定消息。新增受预算约束的 DeepSeek composer，严格校验短文本、话题依据、单一问题及操纵/无依据表述；生成失败、超时、来源/策略修订时不发送。`deliver_pending_wechat_outbox` 要求话题草稿已生成，并在发送时再次检查用户确认的记忆修订。
- **表达连续性：** 增加可幂等记录非聊天来源的情感状态事件；明确 `helpful/irrelevant/disturbing/stop` 反馈和确认送达可影响风格状态，无回复不构成负反馈。为事件来源索引增加 schema v24 迁移，不改动用户聊天正文。
- **测试映射：** `ACTIVE-TOPIC-02` 覆盖 prompt 输出校验、预算预检、草稿生成、撤回/撤权、生成前禁止发送及 worker 顺序；`ACTIVE-EMOTION-04` 覆盖状态持久化、来源幂等、反馈标签映射、成功送达才更新和时间衰减。测试数据全部合成，DeepSeek mock transport 默认无网络。
- **本地验证：** 先跑定向 pytest、Python compile、前端语法（若相关）和 `git diff --check`，再跑 Python 全量套件；保留命令、实际结果和失败项。完成后分别以中文提交每项独立功能。
- **授权实验边界：** 用户已明确批准本轮 DeepSeek/微信实验累计不超过 **¥2**。预期仅执行一笔低 token 真实 DeepSeek 主动文案生成，记账实际 usage/cost；另使用临时 SQLite 和合成兴趣主题，通过本机微信直接发送一条明显标记的联调消息。生产数据库与正式权限配置保持不变；任一额度、预算、来源或通道检查失败则停止真实调用/发送并记录阻塞。
- **待验证项：** 真人读感、手机实际收达、长期主动行为的时机与价值都不能由 mock 或单条联调证明；分别记录为外部体验验收，而不宣称已具备“灵魂”或真实情感。
- **ACTIVE-TOPIC-02 本地结果：** 已实现兴趣主题排队、DeepSeek 生成、草稿/源修订/权限/预算校验、生成后 owner-only 发送，以及主动关心消息读取当前表达状态。定向测试 **60 passed**；Python 全量 **310 passed in 53.64s**；`compileall` 与 `git diff --check` 通过。测试使用隔离 SQLite 与 Fake provider/channel，没有真实 API 调用、真实微信发送或生产库迁移。代码路径：`app/cognition/topics.py`、`app/autonomy/topic_message.py`、`app/autonomy/worker.py`、`app/autonomy/intentions.py`；测试：`tests/unit/test_profile_topic_shares.py`。无 schema 迁移。

## ACTIVE-EMOTION-04 明确反馈与出站情感连续性（本地实现完成）

- **实现：** schema v24 新增非聊天状态来源键，迁移保留 v23 中最新聊天事件来源。明确反馈映射为 `helpful→warm`、`irrelevant→neutral`、`disturbing/stop→boundary`；个人微信仅在 adapter 返回 `sent` 后更新温暖语气。重复来源幂等，超时/未知/失败不更新；系统没有把未回复映射成负面状态的路径。聊天/主动文案在生成前读取衰减后的状态，模型得到的只是表达提示。
- **边界：** 这是一种有限、透明、会衰减的表达风格状态模拟，不代表系统拥有主观情感或意识。来源表只保存来源键与时间，不存聊天正文。
- **实现路径：** `app/emotion/continuity.py`、`migrations/0024_affective_sources.sql`、`app/autonomy/intentions.py`；测试 `tests/unit/test_emotional_continuity.py`、`tests/unit/test_autonomy.py`、`tests/unit/test_profile_topic_shares.py`。
- **验证：** 定向测试 **66 passed**；Python 全量 **316 passed in 54.39s**；`compileall` 与 `git diff --check` 通过。v23→v24 迁移在临时数据库验证。没有真实模型调用、微信发送或个人数据库迁移。
- **外部待验收：** 真人对“更自然/更体贴”的评价需要长期交流样本；单次测试不证明自然人格或真实情感。正式服务启用仍需按用户控制台授权配置，并对个人数据库先备份后迁移。

## DEEPSEEK-RECOVERY-01 不完整响应的预算结算（本地修复完成；联调续测待进行）

- **首次真实实验：** 使用临时数据库和合成话题调用一次 DeepSeek Flash low。服务返回 `provider_incomplete_response`，没有可交付文案，因此没有发送微信。旧适配器未保留 finish reason 与 usage，模型账本只能记 `uncertain`，按 ¥0.00636 的预留上限暂计；这不是最终账单金额。
- **修复：** DeepSeek 适配器先校验并保留 token usage/请求 ID，再报告不完整响应；`finish_reason=length` 转为 `provider_output_limit`。聊天、日程关心和兴趣话题生成在服务商提供 usage 时按配置最高单价结算，但仍拒绝发送截断文本。兴趣话题输出上限调整到 512 token；每次 API 调用的估算硬帽仍为 ¥0.05，单次失败不自动重试。
- **验证：** 新增 DeepSeek `length`、兴趣文案和关心文案结算用量测试；定向测试 **53 passed**；Python 全量 **316 passed in 54.39s**；`compileall` 和 `git diff --check` 通过。使用 Fake transport/provider，无网络请求。
- **后续真实实验（2026-12-01）：** 修复后真实 DeepSeek Flash low 生成成功，文本为“主动消息这事挺像抛接球，太使劲显得刻意，太轻又怕接不住。你觉得什么样的开场最让人想顺口接一句？”，服务商 usage 为 prompt 192 / completion 101，按配置价格结算 ¥0.001788。没有保存或输出隐藏思维链。
- **费用状态：** 首次不完整请求没有 usage，¥0.00636 预留仍记为 `uncertain`；第二笔成功请求实际 ¥0.001788。保守合计（已知实际 + 未知预留）¥0.008148，低于 ¥2 授权上限；不能把未知预留说成最终账单金额。

## WEIXIN-AUTONOMOUS-DELIVERY-01 主动发送会话上下文（本地修复完成；一次手机端送达已确认）

- **外部联调结果：** 前三次获准的 iLink 发送均收到明确 `ret=-2`，未确认送达。收到用户新入站后，第四次在上下文年龄约 69 秒时发送成功，取得服务商成功应答及消息 ID；没有产生新 DeepSeek 调用。用户随后确认手机微信已看到消息。同步游标未推进，用户发来的消息仍会留给下次正式服务运行处理。未输出账号令牌、上下文令牌或聊天正文。
- **协议核对与原因状态：** 腾讯 [iLink 协议文档](https://github.com/Tencent/openclaw-weixin/blob/main/docs/protocol.md) 的 sendMessage 示例包含 `context_token`，并建议回复时回传入站 token；文档没有规定 token 生命周期，也没有给出 `ret=-2` 错误对照表。因此“缺少或过期 token”仍是可能原因，不能当成已确认根因。现在已验证近期入站上下文可获服务商接受；长期无人入站时自主开新会话仍未验证，标记为 `BLOCKED_EXTERNAL`。
- **本地修复：** 仅从已验证的 owner 私聊入站事件读取 token，使用同目录、Windows 当前用户 ACL 限制的原子文件跨进程保存及入站时间。主动发送最多使用 90 秒内的缓存上下文；这是本地 fail-closed 启发式，不是官方寿命承诺。没有 token 或 token 过旧时不调用外部发送 API；新的 owner 入站若不带 token会清除旧缓存。`ret=-2` 后也清除缓存且不自动重试。群聊和其他发送目标不写入缓存。
- **验证：** 首版微信上下文修复定向 **47 passed**、全量 **322 passed**；加入 90 秒过期前置拦截后，定向回归 **48 passed in 7.02s**、Python 全量 **323 passed in 55.80s**；`compileall`、管理 JS `node --check`、`git diff --check` 通过。全部外部通道单测使用合成 token 和临时目录。
- **后续限制：** cache 只能复用近期入站 token，无法刷新或凭空创建新会话；因此“完全脱离近期微信入站、任意时刻主动开启新会话”仍 `BLOCKED_EXTERNAL`。当前服务商 ACK 成功也不等于手机端可见送达；用户确认后才算完成手机验收。

## ACTIVE-CARE-02 日程次日回访（本地实现完成；外部效果待验收）

- **实现：** 在原有明确日程的事前/当天提醒外，新增次日 10:00 回访阶段，22:00 后过期；事前阶段仍为 09:00 触发并在 22:00 过期。两阶段用独立、确定性意图 ID，重复 tick 不会创建重复项。
- **来源和边界：** 仅对用户明确登记、精确到日且仍为计划中/进行中的日程产生候选。回访提示要求说明系统不知道事情是否发生或结果如何，只问用户是否愿意聊聊；不把未回复解释为负面反馈。用户完成/修改日程会因状态/修订变化取消待发项。微信外发仍必须通过既有服务器上限、个人授权、类别、静默时段、日频率、预算和目标人校验。
- **实现路径：** `app/autonomy/motivation.py`、`app/autonomy/care_message.py`；覆盖 `tests/unit/test_care_messages.py` 中阶段调度、幂等、合成回访出站和完成日程撤销。无需迁移；未访问生产数据库、未调用真实 DeepSeek、未向真实微信发送。
- **验证：** 主动关心/认知/日程定向 **36 passed**；Python 全量 **296 passed in 138.25s**；`compileall`、`node --check app/web/static/app.js`、`git diff --check` 通过。中文单独提交已按仓库约定创建。
- **外部验收待办：** DeepSeek 真实文案自然度、微信手机端实际送达、长时间运行后是否合适仍未验证。本地 Fake provider/adapter 只证明本地生成、门控和投递状态链路，不代表真实服务商或微信已通过验收。

## ACTIVE-CARE-03 进行中日程回访边界（本地修正完成）

- **实现：** 次日回访只由仍标记“计划中”的明确日程产生；“进行中”日程不基于开始日期触发结束后问询。
- **验证：** 主动关心定向 **14 passed**；全量 **297 passed in 120.49s**；`git diff --check` 通过。使用合成数据，无真实模型调用或外发。

## ACTIVE-TOPIC-01 从已确认兴趣产生主动话题（本地实现完成；真实送达待验收）

- **实现：** 持续认知现在可以把明确兴趣记忆作为讨论候选，和反思、研究、学习、提醒等行为竞争。仅处理 `profile` 类型、用户明确记录、普通敏感级别、谓词含兴趣/关注/学习、当前有效的记忆；生成一次简短中文话题。未调用 DeepSeek，不读取聊天全文，也不推断近期生活状态。
- **外发门控：** 仅在自主循环、个人微信主动发送和 `cognitive_share` 都获准时排队；只发给 owner。通过确定性决策/消息 ID 保证幂等。发送前复核记忆状态、敏感级别和修订，记忆更正、过期或撤回后取消。沿用现有静默时段、每日频率、反馈门控及审计路径。
- **实现路径：** `app/cognition/topic_rules.py`、`app/cognition/topics.py`、`app/cognition/loop.py`、`app/autonomy/worker.py`、`app/autonomy/intentions.py`；测试 `tests/unit/test_profile_topic_shares.py`。无需 schema 迁移；没有访问生产数据库或真实微信。
- **验证：** 主动话题/关心/认知定向 **37 passed**；Python 全量 **305 passed in 97.20s**；`compileall`、`git diff --check` 通过。真实 DeepSeek 文案质量、手机微信实际送达和长时间主动性效果仍 `BLOCKED_EXTERNAL`，尚未验收。

## MOBILE-CHAT-RECOVERY-01 DeepSeek 空回复与聊天恢复（改动待本机重启部署）

- **最新诊断：** 用户已重启到 v19，随后两条 Web 消息都以 `provider_empty_response` 结束、每条只调用一次。返回用量已准确结算：1,370/50 tokens 为 ¥0.00471，1,370/39 tokens 为 ¥0.004578；未读取正文。说明小写 `json` 提示修复仍不足以让真实聊天稳定工作。
- **原因与取舍：** DeepSeek JSON Output 模式可能把无法识别为 JSON 的模型输出替换为空格。[官方文档](https://api-docs.deepseek.com/guides/json_mode/)；之前的单次合成调用通过，但用户真实对话仍失败。为避免空回复，聊天请求改用文本模式，提示优先返回有结构的 JSON，但解析失败时允许把非 JSON 最终文本作为回复。有效 JSON 仍按严格 schema 校验；畸形对象/数组不作为回复交付。Mock 仍使用 JSON 模式。
- **费用与重试：** 空回复不自动重试。有效用量按配置最高单价结算；缺少用量时保留 `uncertain` 预算占用。当天两次新失败共实际登记 ¥0.009288。上次六次历史调用仍有 ¥0.1512 未知费用，账单金额无法回溯。
- **手机端恢复：** 保留手动重发入口和新幂等键，提示改为不臆测原因、说明空回复已停止且不会自动重试。Service Worker 缓存版本升至 v20。
- **本轮验收：** 单元定向测试 **26 passed**；Python 全量 **293 passed in 65.77s**；移动浏览器 E2E **10 passed in 49.34s**；`node --check`、`compileall`、`git diff --check` 通过。此次不再发起真实 DeepSeek 调用；文本模式下真实服务商验证仍待用户重启后单次实聊确认。无需数据库迁移。
- **部署状态：** 端口 8000 当前仍是 v19 服务，必须按 `Ctrl+C` 后从 `D:\Code\loverghost-publish` 重新运行 `scripts\start-project.ps1 -Lan`；手机端关闭并重开或刷新，才能加载 v20 与新聊天请求模式。之后 Web 可点失败消息的重发按钮；微信端需要重新发消息。

## MOBILE-SERVER-CAPS-01 手机管理服务器总上限（实现完成；等待本机服务重启）

- **实现：** 管理页新增“服务器总权限上限”面板，可调整自主类别、消息频率/静默、学习与公开网页读取、搜索次数、个人微信接入/主动消息权限，以及日/月模型预算。服务端经管理员会话、CSRF、revision 冲突检查和审计后，将版本化策略写入现有 SQLite `settings` 表；代码硬限制保持 20 条主动消息/日、搜索 1 次/日与 20 次/月、模型预算最高 ¥15/日和 ¥15/月等。
- **运行与个人授权：** 策略保存后即时更新共享配置、聊天预算、研究搜索提供器和自主调度；自主线程会根据总开关启停。重启会从数据库恢复策略。总上限开放不会打开个人自主开关；任何受影响的个人偏好进入重新确认状态。搜索和微信凭据只读取服务器端可用性布尔值，不下发密钥；微信通道开关写入后需重启服务才开始接入，保存本身不轮询、不调用模型/搜索，也不发送消息。
- **默认与迁移：** 仓库默认自主循环、学习、网页访问、搜索、微信通道及主动发送仍关闭。新策略复用已有 `settings` 表，**无需数据库 schema 迁移**；本轮没有访问或修改运行中的 `data/loverghost.db`，没有启动当前服务或真实通道。
- **界面缓存：** Service Worker shell 缓存版本从 v16 提升到 v17，使手机端在更新后的服务重载静态管理界面。
- **验收路径：** `app/admin/server_policy.py`、`app/admin/api.py`、`app/main.py`、`app/autonomy/preferences.py`；手机界面 `app/web/index.html`、`app/web/static/app.js`；测试 `tests/unit/test_server_policy.py`、`tests/e2e/test_mobile_workbench.py` 及 OpenAPI 路径契约。
- **验证结果：** Python 3.12 下 `.venv\\Scripts\\python.exe -m pytest -q` **291 passed**；服务端鉴权/CSRF、审计/revision、即时预算同步、动态自主线程启停、重启恢复、默认个人开关关闭和服务器上限变化后个人重新确认均有覆盖；390×844 手机浏览器 E2E 验证可保存服务器上限。`node --check app/web/static/app.js`、`python -m compileall -q app tests`、OpenAPI 对照及 `git diff --check` 通过。全测试只用隔离 Mock 与临时数据库，没有真实模型调用/消息。
- **用户下一步：** 代码已提交在本地仓库但未推送。需要先在运行服务器的 PowerShell 窗口按 `Ctrl+C`，再从 `D:\\Code\\loverghost-publish` 重新运行 `scripts\\start-project.ps1 -Lan`；不需要迁移数据库。随后关闭并重新打开手机 APK/PWA，在“管理”页顶部的“服务器总权限上限”里操作。旧的个人自主设置会因为权限指纹增加联网搜索上限而要求重新确认，请先检查再保存；开启个人微信接入会在本次服务重启时开始连接，主动发送仍需服务器总上限与个人授权两处分别开启。

## MOBILE-REPLY-02 聊天上下文超限与权限控件诊断（2026-11-29）

- **复现证据：** 数据库事件 `abdc940b-d6c2-4702-82ce-3d1811188e77` 状态为 `dead`，错误码 `input_context_too_large`；模型调用预留已取消。只统计了文本长度，没有读取或输出聊天正文。组装上下文实测 10,367 字节，DeepSeek 本地门限为 6,000 字节。
- **聊天修复：** Worker 现在先按 provider 相同的 UTF-8 字节算法压缩可选状态与最旧对话轮次，保留完整系统规则和当前问题。对上述事件离线重建后，请求从 10,367 字节降到 5,530 字节，消息数从 11 条降到 5 条；未调用 provider。`tests/unit/test_chat_worker.py` **17 passed**；清理测试子进程 DeepSeek 覆盖并强制 Mock 后，全量单元测试 **289 passed**。
- **控件证据：** 服务日志中 `PUT /v1/admin/autonomy-profile` 返回 200，说明权限表单请求已到达并被服务端接受。该运行环境未设置自主权限覆盖项；仓库默认 `autonomy.enabled=false`、开放类别为空、个人微信通道关闭，因此自主选项被禁用是服务器上限生效，手机不能自行扩大权限。
- **管理页修复与验证：** 自主权限区现在明确提示服务器总上限关闭时控件为何不可选；保存按钮仍可用于提交当前安全设置。手机尺寸浏览器 E2E 验证禁用态、提示和页面无错误，**1 passed**。`node --check app/web/static/app.js` 与 `git diff --check` 通过。
- **回归环境问题：** 一次全量 pytest 意外继承了当前进程的 DeepSeek 配置；合成聊天用例建立了一条 `uncertain` 调用记录，预留 ¥0.0252、实际 usage 未知、provider request ID 缺失。该请求可能已到达服务商，实际是否计费未知；这不是用户的生产聊天库。
- **防复发与验证：** 新增 `tests/conftest.py`，每个测试默认清除外部密钥/通道覆盖并使用 Mock；单测可通过 `monkeypatch` 显式测试 DeepSeek 配置。保持开发进程 DeepSeek 环境不变直接运行 pytest，完整单元套件 **289 passed**，未再继承真实 provider。
- **下一步：** 源码修复已分别以中文提交。代码部署需用户重启当前服务器后才会生效；自主权限控件仍严格服从服务器硬上限，当前默认设置下它们会保持禁用。本轮未改变权限上限或发送微信消息。

## MOBILE-APK-01 Android 管理端与本机联调（APK 已构建，真机待验收）

- **目标：** 将现有管理员 PWA 打包为可安装 Android APK；手机通过用户配置的本机/局域网地址访问电脑上的 LoverGhost，使用同一管理员认证与 API，能操作现有生活管理和完整个人自主权限表单。
- **实施边界：** 不在 APK 中保存 DeepSeek/iLink 密钥；通过管理员登录和现有 CSRF、revision、审计接口写入。个人设置可选择服务器已经开放的所有行为类别和上限内参数；服务器硬上限仍在服务端校验。APK 不能赋予管理员以外的身份，也不绕过预算、来源、微信外发与撤权策略。首版仅申请 Android INTERNET 网络权限。
- **本机联调方式：** 默认启动脚本仍只监听 loopback；新增显式 LAN 联调选项时绑定局域网，打印可用私网地址，不自动改 Windows 防火墙。局域网 HTTP 仅用于可信 Wi-Fi 调试，不用于公网部署。联调数据库使用临时目录，避免自动迁移个人数据。
- **验收与路径：** APK debug 构建、服务器 URL 校验/同源 WebView 限制、认证和权限表单与本机 API 联通；目标代码 `mobile/android/`、`scripts/start-project.ps1`、`app/web/`、`tests/unit/` 与 `tests/e2e/`。记录 SDK/Gradle 版本、构建输出及外部阻塞；设备安装和 390×844 页面操作需在真实手机上复核。
- **环境与当前实现：** 已在 `.local/` 下载并校验 JDK 17、Android 命令行工具和 Gradle 8.13；操作者已接受 SDK 许可并安装 SDK 36、Build Tools 35.0.0 与 Platform Tools。Wrapper 固定分发包 SHA-256，AGP 固定为 8.13.2。Android WebView 外壳、仅 INTERNET 权限、URL/同源校验、局域网启动选项和一键构建脚本已完成。
- **可控范围：** 手机界面复用现有 PWA 管理区，包含审计/状态/数据导出及个人自主行为总开关、开放类别、主动消息频率、研究次数、静默时段、日/月预算和个人微信主动发送许可。写入仍受管理员认证、CSRF、策略 revision、审计及服务器硬上限控制。APK 不修改主机环境变量、不读取模型或微信密钥、不绕过服务端限制，也不申请 Android 系统级权限。
- **本轮验证结果：** Android `assembleDebug` 与 `testDebugUnitTest` **BUILD SUCCESSFUL**，Android JUnit **3 passed / 0 failures**；APK 包名 `com.loverghost.mobile`、version `0.1.0`，APK Signature Scheme v2 验签通过，SHA-256 为 `6A6011F47671C8FC9282172614C55DAD3950CBABB46A6A3A7D50A7090BDCFE48`。Python Web/admin 定向测试 **6 passed**；移动工作台浏览器 E2E **7 passed**（390×844 模拟视口、临时数据库/合成数据）；Android URL 纯 Java 冒烟检查 **7 项通过**；PowerShell 语法、Manifest/XML、JavaScript 语法及 `git diff --check` 通过。`start-project.ps1 -CheckOnly` 显示 `deepseek / deepseek-flash / low`，未启动服务、未迁移数据库、未调用模型 API。
- **待验收：** `adb devices -l` 未发现手机设备；本轮没有安装 APK、连接本机服务或验证真机权限保存。用户将自行安装并在本机联调；后续需在可信 Wi-Fi 确认登录、权限读取/保存、日程/生活记录和数据库迁移边界。服务器硬上限、管理员认证和 HTTP 局域网风险提示仍有效。

## MOBILE-REPLY-01 手机问答未完成诊断（等待本机数据库迁移）

- **症状与证据：** 手机成功登录并可读取大部分页面；聊天 POST 返回 202，但两条聊天事件最终为 `dead`。本机数据库只读检查显示 schema v19，而当前代码要求 v23；v20 `source_mode` 和 v22 `affective_state` 等迁移未应用。`/v1/cognition` 因缺少 `source_mode` 返回 500；`ChatWorker` 在准备上下文时访问缺失的 `affective_state`，在 DeepSeek 请求发出前抛错。
- **费用与状态：** 两个事件没有对应 `model_calls` 记录，也没有模型费用预留；此次失败没有发送 DeepSeek API 请求。事件已终止，不会自动回复；完成迁移后需重新发送问题。
- **代码修复：** Worker 现在区分模型请求开始前和开始后的异常；请求开始前的异常记录 `chat_preparation_failed` 并取消预留，不再误报 `provider_outcome_uncertain`。`start-project.ps1` 通过只读 schema 探针拒绝旧库启动，显示加密备份与迁移命令。
- **验证：** `tests/unit/test_chat_worker.py` 与 schema 探针测试合计 **18 passed**；Windows PowerShell 5.1 下，schema v23 临时库 `-CheckOnly` 成功，schema v19 当前库被正确拒绝启动。未停止现有服务、未读取聊天正文、未备份或迁移真实数据库、未发起模型 API 请求。
- **待用户操作：** 在正在运行服务的窗口按 `Ctrl+C`；按启动脚本提示先执行加密备份，再运行 `migrate --db D:\Code\loverghost-publish\data\lifeagent.db`；随后重新运行 `start-project.ps1 -Lan`。迁移完成后重新发送刚才的问题。

## OSS-TRIAL-01 开源认知模块适配试用（2026-11-29）

- **当前状态：** 已完成候选调研、兼容性评估和本地试用；仅把通过验收的窄机制接入 LoverGhost，自主学习/外发仍由现有默认关闭的权限配置控制，不因“有开源实现”引入整个 Agent/runtime。
- **候选：** Emotion Engine（MIT，试用上游提交 `e7fab5c3984a4885ac74c972d573b05b45a8c496`，v3/2.0.0-rc.4 状态协议）；N.E.K.O（Apache-2.0，研究其分层记忆/条件触发反思机制，作为架构候选而非直接依赖）；Generative Agents（Apache-2.0，评估记忆检索、反思和规划流程与当前认知调度的契合度）。
- **评估标准：** ① 与 Python 3.12、模块化单体、SQLite WAL 相容，状态由 LoverGhost 持久化并可重启恢复；② 只写结构化、来源可追溯的短状态，不保存隐藏思维链或完整私人对话；③ 情绪值只用于回复语气连续性，不宣称真实感受，不将沉默当负反馈，不引入信任度/关系操控；④ 自主思绪和分享候选必须来自有效证据，支持等待、撤权、来源撤回、预算和频率门；⑤ 依赖、许可证、上游测试和 Windows/Linux 部署边界可审查。
- **试用计划：** 先在上游临时克隆复核协议及测试；再用合成场景、Mock 和临时 SQLite 做状态往返/重启/幂等/时间衰减，以及“证据→思绪→行为竞争→等待或分享候选”闭环。常规测试不得触碰本机真实数据库、启动常驻服务、读取私人聊天或发送微信；用户已授权的 DeepSeek 真实模型试用单独执行、单次硬上限 ¥0.05、总授权额度不超过 ¥5。
- **决策门：** 按情绪连续性、主动性闭环、架构/隐私/许可兼容性分别记录 PASS / PARTIAL / FAIL。只有实际通过的窄功能才拆成独立中文提交正式采用；上游不兼容项需自行实现 SQLite 适配或明确拒绝，不得把模拟闭环描述为生产能力。测试路径与结论记入 `docs/12_开源模块评估与适配试用.md`。
- **首轮结果：** Emotion Engine Mock 最小 loop 和 SQLite 桥接试验通过；上游 Windows 全测 129 通过/22 失败，含多宿主脚本问题及文件锁并发失败，因此只采纳窄协议/数据模型。LoverGhost schema v22 情绪状态已接入聊天：DeepSeek 单次 JSON 回复同时返回自然文本与严格语气枚举，SQLite 原子保存并供下一轮作语气提示，不加第二次 API 请求；无效 schema 不向用户显示，照常结算已知 token。worker/provider/情绪定向测试 **25 passed**，全量 pytest **281 passed**。真实 DeepSeek Flash/low 在临时库的两条合成 JSON 回复均成功，账本费用上限合计约 ¥0.006762；这只验证合约可运行，不足以评价长期人格自然度。
- **主动性适配结论：** N.E.K.O 与 Generative Agents 的完整运行时仍不作为依赖；其可拆分的事件/证据反思思路已在 LoverGhost 内完成窄试用。schema v23 把研究结论中的开放问题保存为带研究 ID/公开证据 ID 的持久思绪，进入现有认知竞争；Mock/临时 SQLite 对幂等、重启、竞争、错误证据拒绝及来源撤回通过。定向认知/研究/迁移 **55 passed**；最终全量 pytest **285 passed in 67.77s**。这证明有限闭环可运行，不等于已实现任意主题的自主上网研究、自然主动交流或长期成长。
- **真实 DeepSeek 试跑：** 在临时库用合成研究问题/来源调用 `deepseek-flash` / `low` 一次；未访问 URL、未发送消息。结果 `unknown`，无可核验结论；¥0.009216 预留额记为 `uncertain`，最终服务商账单未知，按既有安全策略不自动重试。已知账本金额含此前情绪试用上限约 ¥0.006762 与本次不确定预留，共约 ¥0.015978；它不等于供应商最终扣费。
- **决策：** Emotion Engine 状态协议窄适配与 Generative Agents 证据化后续问题的本地闭环 **PASS（限定范围）**，代码在现有默认关闭权限门后接入；真实 DeepSeek 生成内容验收 **PARTIAL / BLOCKED_EXTERNAL**，需一次明确成功的后续调用及语义审阅后再评估是否开放长期自主运行。Emotion Engine 完整运行时、N.E.K.O 整体系统、Generative Agents 仿真环境不采用。真实微信主动发送、服务器长测仍未验收。

## 当前权威结论（V4.0 目标基线，按用户最新愿景修订）

- **产品目标：** 以个人微信为主要日常交流入口，在用户控制的服务器上运行；中文对话要自然连贯，记忆用户明确分享的生活与计划，基于真实活动形成话题，在授权范围内协助日程、目标、复盘与学习。手机 PWA 是状态和权限控制台，不替代微信聊天。完整愿景与分期验收见 `docs/11_V4_持续认知与自主发展目标.md`。
- **本地验证：** 情绪连续性及聊天集成后完整 pytest **281 passed in 67.74s**；最新 Playwright 移动端浏览器回归 **7 passed in 29.36s**。全量测试子进程移除了继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 环境变量，使用 Mock/临时数据库；本机真实数据库未迁移/改写。另在临时库以 DeepSeek Flash/low 对两条合成消息做 JSON Output 实测，均成功结算，按配置价格上限合计约 ¥0.006762（单次硬限 ¥0.05）；无真实聊天、微信或常驻服务参与。
- **Windows 本机启动：** 新增 `scripts/start-project.ps1`，自动定位仓库根目录，检查项目虚拟环境为 Python 3.12，显示实际 provider/model/思考强度；`-CheckOnly` 不启动服务、不迁移数据库、不调用模型 API。DeepSeek 与 Mock 两种路由已在 PowerShell 下分别通过配置自检；服务是否运行仍以实际进程和管理状态为准。
- **P0 运行、微信与手机入口：** Python 3.12.16、锁依赖、SQLite/WAL、个人微信原生 iLink owner 私聊回复和重启恢复曾在本机验证；响应式 PWA 静态壳和真实管理指标已实现。Linux 服务器、HTTPS、当前账号再验收、真实手机安装及 2 GiB/72h 长测仍未完成。
- **P1 人格、记忆与生活模型：** 有稳定风格提示、近期会话窗口、来源化长期记忆、更正/删除、自我状态、日程/生活事件和意图。中文合成多轮场景增至 9 个；新增“简单问候应简短回应，不主动介绍身份、能力、模型模式或限制”的系统约束。上下文传递、人格规则和事实不确定性有本地合约测试；俏皮温暖和真实自然度仍需真人评测，生活事件覆盖和自然语义理解未达到产品验收。
- **P2 持续自主认知：** 有持久思绪/动机、有限词项关联、意图调度、研究流程、显式反馈策略和认知页面。反思、联想、获准研究、已完成证据化分享、普通到期提醒、明确日期生活跟进和受限学习任务已有首版确定性竞争；生活跟进关联确切 intention ID，并需 `world_followup` 与 `intention_reminder` 双授权，撤权会暂停未处理候选；学习候选需通过服务器开关、类别、日限额、预算及事务内策略修订复核，选中后只把确切任务标为 active，不执行练习。学习任务可人工暂停/恢复；失败封顶或证据删除导致的暂停不能恢复。新增本地每日学习经历巩固，需服务端与个人 profile 同时启用 `memory_consolidation` 并到达本地时间；只写结构化来源 ID/结果计数，进程中断会顺序补齐、来源撤回会使受影响日期及后续同区时汇总失效，认知页显示授权状态与最近结果。一般生活记忆归并、技能练习执行、连续自然度和长时运行仍未完成。
- **P3 数字生活与主动交流：** 有人工确认 URL 的只读研究、可选 Brave 来源发现、摘要证据、候选分享和微信 outbox dispatcher；哈希绑定且人工批准的固定文本 DSL 可在授权期内手动临时预览，任意生成代码与技能自动执行保持关闭。R47 有一条 owner-only 主动测试获微信 API `sent` 回执；手机实际收达、主动话题自然度、长期适宜性及自主学习质量仍未验收。发送默认关闭。来源发现通过 R42 接入，但默认关闭，真实 Brave 搜索/公网读取尚未验收。
- **R47 主动关心强化（首片完成，长期验收未完成）：** 已实现“明确生活线索 → 动机/持续意图竞争 → DeepSeek 受限措辞 → owner-only 微信 outbox → 安全门复核与审计”。仅使用明确、有效、有日期的日程，不从沉默推断情绪；模型只负责措辞，程序校验来源、授权、预算、频率、静默时段和目标。代码/验收映射：`app/autonomy/care_message.py`、`app/autonomy/intentions.py`、`app/autonomy/worker.py`、`migrations/0021_proactive_message_drafts.sql`；测试 `tests/unit/test_care_messages.py`。隔离 schema v21 测试库的一条合成线索经 DeepSeek 生成后通过微信 API 向绑定 owner 发送，接口返回 `sent` 和消息 ID；未读取真实聊天内容。DeepSeek 首次返回空内容，按 uncertain 保守预留 ¥0.005736、不重试；提高输出上限后的第二次调用结算 ¥0.002601（195 输入/168 输出 token），风险口径合计约 ¥0.008337，低于授权 ¥5。输出上限 512 token，单次估算硬封顶 ¥0.05。真实库仍 schema v19，仅向现有费用账本记账，未迁移或改写 profile；长期服务未启动且 8000/8001 未监听。自主权限仍默认关闭。尚未验收手机实际收达、多场景自然度、长期持续关心、自动积累一般生活经历、稳定观点和主动知识话题；目前只是有明确日程依据的窄闭环。
- **R42 受控联网来源发现（2026-11-29）：** schema v20 增加来源模式并保持旧 URL 任务兼容；人工确认的单个研究问题可选送至 Brave Search，仅返回最多 3 个 URL，随后复用现有安全读取器。查询确认、每日/每月配额、共享后台预算、未知不重试、密钥隐藏输入和移动端披露已通过合成测试。定向 **63 passed in 10.92s**，移动端 E2E **5 passed in 20.48s**，完整 pytest **262 passed in 64.03s**；真实搜索/费用、真实来源读取均 `BLOCKED_EXTERNAL`。数据库迁移只在临时测试库验证，未触及用户数据库；服务保持关闭。
- **R43 / T41 手机端权限撤销验收（2026-11-29）：** 390×844 浏览器视口中关闭已启用的自主行为；页面收到服务端确认后显示有效状态为关闭及“已撤销 1 条待发送消息”，并核对临时 SQLite 中待发 outbox 与对应 action 均变为 `cancelled`。定向 Playwright **1 passed in 4.41s**；完整移动端浏览器回归 **6 passed in 25.38s**。测试使用 Mock、合成管理员和临时数据库；随机本机端口上的临时测试服务由 fixture 自动停止，未启动长期服务、真实微信渠道或外部调用。T41 的预算/频率、网络故障和真机验收仍未完成。
- **R44 / R39-T40 待办与目标进展复盘（2026-11-29）：** 生活回顾按所选时区和日期范围统计本期新建、状态变化、显式确认完成及范围涉及且当前未结束的事项，并为每项指标返回来源 ID；未勾选状态历史时变化/完成保持未知，不记作零。仅将带 `explicit_user_completion` 证据的终态列为已确认完成。归档事项来源新增受认证、`no-store` 保护的单项读取，手机端可从回顾链接打开完成事项。后端定向 **28 passed**，手机流程 **1 passed**，完整移动浏览器回归 **7 passed in 28.16s**，完整 pytest **263 passed in 74.55s**。尚未增加跨周/月比较或长期快照，也未调用模型。
- **R45 / R39-T40 等长周期目标进展对比（2026-11-29）：** 当用户同时选择待办/目标与状态历史时，生活回顾对比本期与紧邻的上一等长日期窗口，分别统计新建、状态变化和带显式用户完成证据的事项，并提供可打开来源。逐窗口用 schema v15 `applied_at` 判断历史覆盖；迁移前窗口的值为未知而非零。比较是实时读取、确定性生成，不保存快照、不调用模型；仅待办/目标事件参与比较。回顾、OpenAPI、Web 定向 **13 passed in 5.85s**，移动端流程 **1 passed in 4.86s**，完整 pytest **265 passed in 64.71s**，完整移动端浏览器回归复跑 **7 passed in 27.55s**；Python/JS 语法及差异空白检查通过。首轮全量单元运行因继承的本机模型配置有 6 项失败；清理测试子进程环境后全量通过，首轮临时库已清理，provider 用量无法追溯。浏览器全量首次有一条既有撤权断言失败，单项复跑和完整复跑均通过，原因未复现。PWA service worker cache 升为 v16。
- **R46 / R39-T40 用户日常记录周期对比（2026-11-29）：** 用户明确选择“我的日常记录”后，额外按本期与上一等长窗口统计记录条数和有记录的日期数，并可分别回链来源；只读取来源 ID 与记录日期生成对比，不复制正文。逐窗口用 schema v16 `applied_at` 判断覆盖，未覆盖区间显示未知；不把记录频率解释为生活质量或情绪。后端/Web 定向 **14 passed in 5.58s**，手机流程 **1 passed in 5.30s**，完整 pytest **266 passed in 64.37s**，完整手机浏览器回归 **7 passed in 29.36s**；全量回归只用 Mock 和临时数据库。
- **P4 生活管理与发展：** 手机端已有日程新增、状态维护和保留历史版本的改期；用户自建的待确认、待执行、暂停事项可改名称、描述、时间和优先级，含 revision/幂等、权限限制和旧提醒撤销。管理首页现加入真实 API 驱动的今天/近期日程与待办预览，并提供新增日程、添加待办、记录生活、进入生活回顾、定位自主权限的五项快捷入口；新建事项支持手机原生日期/月选择，到期时间按设备本地时区转换成带时区时间，预览按设备时区处理意图日期、保留日程时区和日期精度，未知日期不补值；近期日程及用户自建待办可从首页直达编辑/改期，近期待办和日程可在首页直接确认完成并刷新两处状态。规则型生活回顾可按已选来源统计状态、显示 schema v15 起的状态变化并选择性纳入用户日常记录，界面有今天/近 7 天/本月至今快捷日期；状态历史另按所选时区逐日统计首次观察、新建和状态变更并回链来源；待办/目标进展支持本期与上一等长周期的来源化比较，迁移覆盖前的窗口明确显示未知。日常记录有手机端增查改删、revision/幂等、脱敏审计、个人导出和删除日志备份回放，且有测试证明默认不进入聊天模型上下文。Playwright Chromium 在 390×844 移动端仿真视口已覆盖生活记录、日程操作、带来源状态时间线及待办/目标进展和归档来源打开；浏览器自动化不等于真实手机触控验收。其他跨页维护、长期快照、个性化生活帮助、自由目标层级、经独立测试证明的技能成长仍未实现。
- **模型与基础设施：** Mock 默认、DeepSeek 可选并有预算/密钥门。2026-11-29 对 DeepSeek Flash 做了两次合成问候直连请求，均成功并在本地账本结算，合计 ¥0.004884；这只验证 provider/API 连通和账本结算，不代表 ChatWorker 完整路径、连续对话质量、真实账单核对或真人自然度已通过。第二条短答复经安全编码输出核验为“你好呀，今天想聊点什么？”。SQLite 加密备份、恢复隔离和删除重放有本地测试；生产密钥管理、Linux 部署及长期运行仍是外部验收项。
- **整体判断：** 目前是具备通道、记忆、自主认知和管理控制基础的本地原型，不是已完成的数字伙伴。未来工作按“自然对话与生活记忆 → 可控持续认知 → 有真实经历的学习/主动交流 → 周期回顾与成长 → 服务器及手机实机验收”推进，不用模拟活动冒充真实能力。
- **目标路线本次修订：** 用户最新愿景明确为“服务器常驻 + 个人微信日常交流 + 手机端远程管理 + 有证据的持续成长”。微信是主要聊天入口；手机继续以可安装 PWA 为首版管理程序，规划总览、日常安排、记忆/生活回顾、持续认知/成长、自主权限/费用五个工作区；只有真实手机验证确认 PWA 有缺口后再考虑原生 App。产品优先要求中文交流自然、连贯且人格稳定，并让用户能从手机管理真实日程、生活记录和服务器行为；自然度、学习质量、生活分析和主动交流均需独立验证。R41 细分验收 T38–T41：状态/今天预览、日常事项操作链、来源化回顾帮助、权限预算及真机。当前已完成入口、预览、手机日期录入、首页直达日程/待办编辑以及显式完成操作，并有 API/静态测试；已有两条浏览器端到端回归，仍缺更多操作联动、生活分析、设置联动和真机验收。主动性必须遵守“先有授权活动证据，再竞争是否分享”；手机设计图数字不是实际运行数据。详细更新见 `docs/11_V4_持续认知与自主发展目标.md` 与 `docs/07_开发任务与验收.md`；工程 M0–M6 与产品 P0–P5 分别记录。
- **R36 本地闭环（2026-11-29）：** 每条生活记录默认拒绝进入聊天。系统只从最多 100 条最新的显式授权记录中选择与当前消息有词项重合的记录，最多 3 条、上下文预算 2,400 字符；明确询问个人记忆时可回忆最近的授权记录。每次 worker 请求都重新查询当前授权，撤销后下一请求不再包含记录；记录来源 ID 随上下文提供，提示模型仅在相关回答中引用且不将正文当指令。R36 定向 18 项、当前完整回归 232 项通过。真实 DeepSeek 是否实际接收/处理授权资料仍未调用验证；启用 DeepSeek 时这些入选内容会随请求发送。
- **R37 本地切片（2026-11-29）：** schema v18 为认知决策关联精确学习任务 ID；schema v19 为生活跟进决策关联精确 intention ID 并单列 `world_followup`。明确日期生活跟进可与思绪、普通提醒及课程候选竞争；双类别授权撤回会使未处理项回到 proposed，策略恢复只重启仍有效的来源。课程候选需通过预算、每日上限和启动事务内 profile revision 复核，获选只记录 active。最近定向 52 项、完整回归 232 项通过。未执行资料读取、模型调用、技能练习或外发；记忆巩固、技能练习结果与重启续做仍待开发。
- **R41 手机工作台首批切片（2026-11-29）：** 管理首页增加鉴权 API 驱动的“今天与近期”分组，读取日程和未结待办/持续意图；日期筛选遵循手机时区，保留事件时区和月份精度，未知日期不推断；优先显示进行中与较近项目，加载失败显式报错，可跳转至现有维护页。五项快捷入口可打开日程、待办、生活记录、生活回顾和自主权限对应区域；不会自动提交表单、生成回顾或保存设置。页面定向 **1 passed in 0.91s**，完整 pytest **232 passed in 59.66s**，JS 语法、验收 JSON 和 `git diff --check` 通过。快捷操作尚未浏览器端到端或真机验收。
- **R39/R41 月度回顾入口（2026-11-29）：** 生活回顾增加“本月”预设，范围为设备本地时区当月 1 日至今天；开始/结束日期仍可编辑，保留用户显式勾选数据来源、最多 31 天、仅本地规则生成和不保存报告的边界。页面定向 **1 passed in 0.88s**，完整 pytest **232 passed in 65.34s**，`node --check` 与 `git diff --check` 通过；测试进程移除了继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 环境变量。月份边界仍缺真实手机交互验收。
- **R38 学习结果证据门槛（2026-11-29）：** 将课程状态标为完成前，必须引用成功工具运行、非空结果引用和至少一个结构化 `kind`/`id` 证据项；无结果、空证据和不存在的运行均拒绝且不消耗尝试次数。学习定向 **5 passed in 4.14s**，完整 pytest **233 passed in 64.62s**；测试进程移除了继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 环境变量，使用合成数据库，没有读取公网资料或调用模型。生产学习活动与用户可见能力变化仍未验收。
- **PWA 静态壳更新（2026-11-29）：** 缓存版本升为 `v7`，涵盖本轮首页、学习状态操作等静态脚本更新；已安装客户端在检测到服务工作者更新时会重建首页、样式和脚本缓存，API 仍不缓存。Web/OpenAPI 定向 **2 passed in 1.34s**，两个 JS 文件语法检查与 `git diff --check` 通过；真机更新行为仍待设备验收。
- **回顾时区快捷范围（2026-11-29）：** 今天、近 7 天和本月快捷选择按表单当前 IANA 统计时区换算日期；日历日偏移在 UTC 日期键上完成，避免设备本地 DST 影响，时区错误会保留日期并提示。页面定向 **1 passed in 0.91s**，JS 语法检查、Node 验证洛杉矶午夜跨日和月末回退、`git diff --check` 均通过；跨区手机实测仍待设备验收。
- **R38 学习证据撤回（2026-11-29）：** 删除用作已完成课程证据的公开资料时，清空任务结果中的该工具引用，删除派生经验记录、把课程转为 `paused/source_evidence_deleted` 并记系统审计；保留最小化的工具运行删除墓碑用于来源追溯，页面显示需基于新资料重新登记。成长/来源/Web 定向 **12 passed in 5.99s**，完整 pytest **234 passed in 69.66s**，JS 语法检查与 `git diff --check` 通过；测试使用合成公开资料读取器并清除了继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 环境变量，未访问公网或调用模型。
- **R37 学习任务暂停/恢复（2026-11-29）：** 手动暂停待选/进行中的课程；恢复后回到原阶段，仍需满足自主授权、预算和日上限。三次失败与来源证据撤回的暂停不可恢复。成长/OpenAPI/Web 定向 **9 passed in 5.73s**，完整 pytest **235 passed in 64.03s**；测试进程移除了继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 环境变量，脚本语法检查通过。PWA 真机缓存刷新仍待设备验收。
- **R37 本地经历巩固（2026-11-29）：** 在配置时点按时区整理前一自然日能与学习尝试、已结束工具运行和证据精确匹配的经历；服务器与个人 profile 均须允许 `memory_consolidation`。同日重跑幂等，进程中断会按序补齐，每次最多七天；来源删除移除相关经验并使受影响日期及后续同区时快照失效。认知 API/手机页可查看最新汇总和当前授权。巩固定向 **21 passed in 3.95s**，相关回归 **49 passed in 17.93s**，完整 pytest **241 passed in 68.44s**；JS 语法、Python 编译与 `git diff --check` 通过。巩固仅保存结构化 ID/结果计数，不代表真实学习效果；没有调用模型、读取公网或执行技能。
- **R41 手机日期输入（2026-11-29）：** 日程新增表单改用手机原生日期/月输入，按日期精度显示对应字段并预填设备时区；待办到期时间使用 `datetime-local` 并转换为带 UTC 时区的 RFC 3339 值，夏令时跳时的无效本地时间会被拒绝。保持现有 API、CSRF、幂等与后端审计路径。Node 时区/DST 边界检查通过，完整 pytest **241 passed in 71.59s**，JS 语法检查通过。真实浏览器端到端与手机触控仍未验收。
- **R41 首页待办完成（2026-11-29）：** 今天/近期列表对状态可完成的持续意图提供“我已完成”按钮；只在用户显式点击后调用现有 transition API，复用 revision 和 idempotency key，成功后刷新状态页与首页，失败显示保留请求键的重试提示。Web/Autonomy 定向 **19 passed in 8.84s**，全量 pytest **241 passed in 68.51s**；JS 与 Service Worker `node --check`、`git diff --check` 通过。静态工作台 API 仍需浏览器端到端及手机触控验证。
- **R41 首页日程完成（2026-11-29）：** 近期计划中可处理的日程新增“确认日程已完成”；显式点击后经现有 PATCH 状态 API 更新，按事件 ID/修订号/目标状态保存幂等键，网络结果未知时重试复用请求，成功后刷新详细状态与首页。Web/World 定向 **9 passed in 3.83s**，全量 pytest **241 passed in 65.24s**；JS/Service Worker `node --check` 和 `git diff --check` 通过。浏览器交互链与手机触控仍未真实验收。
- **R41 总览直达编辑（2026-11-29）：** 今天/近期可编辑日程和用户自建待办显示编辑入口；点击后打开生活状态工作区、加载当前服务端版本并直接展开已有编辑/改期表单。不可编辑的状态不显示入口；意图列表提高到与总览一致的 100 条 API 上限，支持定位最近待办。Web/World/Autonomy 定向 **27 passed in 11.06s**，全量 pytest **241 passed in 66.71s**；JS/Service Worker `node --check` 通过。实际浏览器操作与手机触控仍未验收。
- **下一步开发目标：** R41 已有真实状态预览、快捷入口、手机日期/月录入及首页对近期日程/待办的直达编辑和完成确认；生活记录的快捷跳转、新建、更正已有一次本地手机视口人工实测。Playwright 已覆盖生活记录、日程操作、状态时间线及待办/目标进展回顾；下一步扩展更多待办/目标和权限操作回归。R39 继续补长期快照和有来源的生活帮助。并行基于 R35 固定中文场景改进日常对话自然度，但 Mock 只验证契约，真人评价和完整 DeepSeek worker 效果仍须单独记录；R37/R38 继续完成一般生活记忆归并、真实授权学习和技能评估，再评估 R40 有证据的主动微信话题。最终 DeepSeek 账单核对、HTTPS 服务器、72 小时 Linux 长测、微信主动送达和真机触控保持独立验收/授权门。

## R41 自动化移动端浏览器回归（2026-11-29）

- 新增可选 `browser` 测试 extra 与 Playwright Chromium E2E；默认 `pytest` 仍只运行 `tests/unit`，浏览器验收显式通过 `tests/e2e/test_mobile_workbench.py -m browser_e2e` 执行。依赖锁定于 `uv.lock`。
- 流程一：在 390×844 移动端仿真视口登录，使用总览快捷入口创建并更正日常记录；验证 revision 1→2、聊天用途默认关闭、视口无横向溢出且无未捕获页面错误或非预期 HTTP 错误。
- 流程二：使用快捷入口创建当日日程，回到总览显式确认完成，并验证完成后从近期列表移除；同样检查溢出与浏览器错误。
- 流程三：新建并完成当日日程，选择状态历史来源生成回顾；检查所选时区的每日新建/变更计数和来源链接。
- 命令：`uv sync --locked --extra test --extra browser --no-install-project`、`uv run playwright install chromium`、`uv run pytest tests/e2e/test_mobile_workbench.py -m browser_e2e`。实际结果：`3 passed in 14.48s`；清除继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 环境变量后完整单元/集成回归：`242 passed in 69.02s`。最新生活回顾/Web 定向为 `9 passed in 3.71s`。测试仅使用合成管理员、临时 SQLite 和 Mock，未调用 DeepSeek、微信或外部服务。
- 边界：这是 Chromium 移动端仿真，不是实际手机设备；待办/目标更多浏览器操作、长期快照、完整回顾建议、权限联动、离线/更新、HTTPS、微信与服务器验收仍未覆盖。

## Windows 本机跨目录启动脚本（2026-11-29）

- 新增 `scripts/start-project.ps1`，从 `$PSScriptRoot` 定位项目根目录，可在仓库根目录或 `scripts` 目录调用；检查 `.venv` 的 Python 3.12，并用无网络的配置加载显示实际 provider、model 和 reasoning effort。
- `-CheckOnly` 只核对配置，不启动 Uvicorn、不迁移数据库、不初始化管理员、不调用 DeepSeek。PowerShell 检查输出分别为 `deepseek / deepseek-flash; low` 和 `mock / mock-v1; n/a`，均提示“没有启动服务、迁移数据库或调用模型 API”。环境变量密钥未输出，Windows 用户环境变量不作持久修改。
- README 与 M1 操作说明已指向该脚本，并强调首次运行前仍须手动迁移与初始化管理员。
- 验证边界：本次只验证配置自检和脚本路径，不启动应用服务，也不代表聊天 worker、微信通道或真实模型端到端已通过。

## DeepSeek 合成问候直连冒烟（2026-11-29）

- **范围：** 按此前接入 DeepSeek 并测试功能的授权，使用当前配置的 DeepSeek Flash / low 思考强度向 provider 直接发送两条不含个人资料的合成“你好”请求；未发送微信消息，也未把任何私人记忆或聊天记录发送给模型。
- **实际结果：** 两次请求均返回成功，model-call 账本均为 `settled`。用量分别为 690/53 与 690/9（输入/输出 token），实际费用分别为 ¥0.002706 与 ¥0.002178，合计 ¥0.004884。第一次终端中文字形无法可靠判读；第二次通过安全编码输出确认答复为“你好呀，今天想聊点什么？”。
- **证据边界：** 这验证了配置密钥可用、provider 网络请求可达以及预算预留/结算路径；没有验证完整 ChatWorker 入站至回复链路、实际运行服务是否采用当前配置、人格在多轮中的稳定性、账单后台最终金额、个人微信收发、长期自然度或手机体验。产品对话自然度仍待固定场景真人评估；如当前服务进程早于 DeepSeek 环境配置启动，需重启后再通过管理状态和真实聊天链路确认 provider。
- **账本复核：** 查询两条合成请求的持久化记录，provider=`deepseek`、model=`deepseek-flash`、status=`settled`，实际费用与 usage 与上述数值一致。未继续发起付费调用。

## R39 每日状态变化时间线（2026-11-29）

- 生活回顾在用户明确勾选“状态变化历史”时，按回顾时区将已有 `life_status_history` 分组为每日初次观察、创建和状态变更计数；每一天列出可跳转到日程/待办的来源。未选择该来源时不返回时间线。
- 保留历史边界：schema v15 的首次观察以前状态未知；“完成”只表示系统记录到的状态变化，不证明现实中的活动确已完成。报告不落库、不调用模型。
- 验证：`tests/unit/test_life_review.py` 与 `tests/unit/test_web.py` 定向 **9 passed in 3.71s**；手机浏览器完整回顾链 **3 passed in 14.48s**；完整 pytest **246 passed in 62.84s**。Node JS/Service Worker 语法检查及 `git diff --check` 通过。测试只用临时数据库、合成事项和 Mock。
- 未完成：长期持久快照、更完整的建议；周期进展只描述所选状态历史中的记录，不能据此推断用户状态或生活质量。

## R46 日常记录周期覆盖对比（2026-11-29）

- 用户显式勾选日常记录后，生活回顾按本期与上一等长日期范围显示录入条数、有记录的日期数和两期来源。数据库查询只取记录 ID 与日期，不把正文复制到对比结构。
- 以 schema v16 的安装时间为覆盖起点；窗口起始日早于该时点则其对比数值为未知。记录频率只代表系统中可见的用户录入，不推断行为完整性、情绪或生活质量。
- 后端/Web 定向与手机流程结果见本文件顶部；完整测试和提交前检查待完成。

## R38 已批准技能的手动预览（2026-11-29）

- 新增 `/v1/skills/{skill_id}/{version}/preview`。只有状态为 approved/active、清单哈希匹配、人工批准范围正确且未过期的 `safe_text_excerpt.v1` 可用；最大输入 12,000 字符，输出受批准 manifest 的 `max_chars` 限制。
- 浏览器表单只对批准版本开放；结果通过 `textContent` 显示。预览不保存输入/结果、不写审计或活动、不调用模型/工具；任意代码执行与自动技能运行仍关闭。
- 验证：技能/API/OpenAPI/Web 定向 **12 passed in 7.25s**；手机浏览器创建→固定评估→人工批准→恶意 HTML 纯文本预览 **4 条 E2E 共 4 passed in 16.79s**；完整单元/集成回归 **246 passed in 62.16s**。OpenAPI YAML、Python 编译、JS/Service Worker 语法及 `git diff --check` 通过。
- 边界：固定摘录 DSL 只证明这条确定性变换可被手工试用，不代表系统掌握新技能；真实学习来源、练习结果和长期能力变化仍未验收。

## R41 临时浏览器交互抽查（2026-11-29）

- **环境：** 在系统临时目录新建隔离 SQLite，执行当前迁移并初始化一次性管理员；Uvicorn 使用 Mock provider、关闭微信与自主循环，只绑定本机回环地址。测试页使用 390×844 视口。
- **交互结果：** 从管理首页点击“记一条生活”，页面切换到生活状态工作区并聚焦记录正文；通过手机表单新建合成记录，再打开“更正记录”编辑并保存，UI 显示 revision 从 1 增至 2。聊天参考授权保持默认未选。视口测得 document width 375、viewport width 390（无横向溢出），浏览器 console error 数为 0。
- **验证范围：** 这是一条真实浏览器中的手工冒烟链路，只覆盖生活记录快捷入口/新建/更正，不覆盖日程、待办、删除、权限保存、生活回顾或真实设备触控，也没有增加自动化浏览器框架；测试服务已停止，未连接微信、DeepSeek 或用户数据库。
- **临时数据清理：** 自动命令审查拒绝了递归清理测试目录的 shell 操作，因此系统临时目录中仍留有本轮专用测试数据库和日志；其中仅有上述合成记录及测试管理员哈希。服务器进程已停止。

## DeepSeek 接入实施计划（2026-11-28）

### 目标与范围

- 在现有聊天 worker 中增加可选 DeepSeek Chat Completions provider；默认配置继续使用 Mock，不能因新增 provider 自动产生网络请求。
- 第三方密钥只从进程环境读取，不进入配置对象、数据库、日志或版本控制；API endpoint 固定为 `https://api.deepseek.com/chat/completions`，不允许把密钥转发到自定义主机。
- 当前官方文档列出 `deepseek-flash` 与 `deepseek-v4-pro`，并说明价格会变动、按美元计价且会依据时段/缓存命中变化。预算配置因此使用运维者确认的人民币“每百万 token 上限单价”，按未命中输入价格和输出价格估算；DeepSeek 未配置模型 ID、密钥、两个价格上限、已核实标志及现有预算上限时不得启动真实调用。
- 主模型目标为 `deepseek-flash`（官方对应 DeepSeek-V4.1-Flash-1017），思考强度使用 `reasoning_effort=low`；不请求工具，不读取或保存响应中的 `reasoning_content`。API 请求/响应使用固定 schema 校验，超时或结果未知时保留不确定预算，不盲目自动重发。
- DeepSeek provider 会收到本轮微信正文及实际组装的记忆/生活状态上下文。启用真实调用前需确认可将这些个人资料发送给云服务，并复核 Open Platform 当前隐私/服务条款；本轮只做合成数据的本地测试。

### 实施顺序

1. 增加严格配置、环境变量解析与启动 provider 工厂，补齐 DeepSeek HTTP 适配器；更新 `.env.example` 和 README 的配置/安全说明。
2. 接入 worker 的 provider/model 标识、最大输入/输出预算预留、API usage 费用估算与账本结算；Mock 路径继续按零费用运行。
3. 用合成响应和注入传输测试协议、错误脱敏、超时/未知结果、预算门控及聊天端到端；随后运行全量 pytest、Mock 固定回放、短时 soak、应用 readiness 冒烟和静态检查。
4. 汇总可复现输出和 `BLOCKED_EXTERNAL` 项。只有运维者在本机设置密钥、按当前官方价目核实价格上限、确认余额/预算并授权限定额度后，才执行真实 DeepSeek 请求；此项不属于本轮无费用验证。

### 待验证项

- API 请求与响应契约、模型 ID、low 思考强度、usage 字段、错误分类：以 [DeepSeek Chat Completions 文档](https://api-docs.deepseek.com/api/create-chat-completion/) 和 [Thinking Mode 文档](https://api-docs.deepseek.com/guides/thinking_mode/) 为实现依据，使用本地合成 HTTP 测试；真实服务响应仍需单独验收。
- 价格与调用上限：[官方 Models & Pricing](https://api-docs.deepseek.com/quick_start/pricing/) 显示价格可调整并随时段与缓存情况变化；部署者必须在调用前人工确认并填写人民币上限价格。真实账单精确对账仍为 `BLOCKED_EXTERNAL`。
- 全量本地功能是否能从新版本启动且保持 Mock 默认、数据重启一致、权限/删除/预算测试通过；Linux 2 GiB/72 小时 T18 仍需满足目标环境，不能由 Windows 短测替代。

## 当前结论

- **范围纠正（2026-11-28）：** 用户已明确聊天主入口必须绑定**个人微信**。此前仓库规范将 Web 定为必选、微信列为可选，因此此前 M0–M6 结论只代表 Web/Mock 本地工程阶段门，不代表符合现在的产品要求。个人微信原生适配器、扫码绑定、真实私聊入站、用户确认手机可见回复，以及停服后再次启动恢复长轮询均已在本机验证。产品整体仍未完成：模型是 Mock、主动通知未接入、Linux 2 GiB/72 小时 soak 未验收。
- **模型接入进展（2026-11-28）：** DeepSeek-V4.1-Flash 的 API ID 与 low 思考强度已按官方文档核实，可选 provider 和费用门控已本地实现并通过合成测试；运行配置仍默认 Mock，未配置密钥、未发起真实 API 请求。产品整体仍未完成：主动通知未接入，Linux 2 GiB/72 小时 soak 未验收。
- **产品规范：已形成可用基线。** 单用户、中文优先、默认 Mock/无外发、SQLite 持久化、分阶段验收和明确的安全边界都已写入文档。
- **已有工程实现：** Web/Mock 范围的 M0–M6 本地可验证项按此前规格完成；M5 增加运行管理总览、readiness、脱敏审计、个人数据导出、AES-GCM 加密 SQLite 快照、追加式删除日志、恢复重放及恢复隔离。M6 补齐聊天注入边界测试、30 天确定性回放和 Mock soak 工具。上述历史实现与本次确认的微信主入口要求有差距，不能据此宣称产品完整。
- **阶段：** CPython 3.12.16 虚拟环境与锁依赖已建立。微信改动后的完整回归 **124 passed in 35.71s**，无跳过；微信/设置/聊天存储专项 **19 passed in 1.39s**，`git diff --check` 通过。此前前端语法、OpenAPI/YAML、验收 JSON 验证仍有效。T20 固定集为 10/10 事实检索、20/20 日期/精度状态；T17 恶意聊天不改变 persona snapshot、设置、记忆或出站状态。M5 浏览器管理总览/导出流程此前已通过。
- **新通道实现：** `app/channels/weixin.py` 通过 LifeAgent 原生 Python iLink 适配器实现二维码登录、凭据本地原子保存、长轮询、owner 私聊白名单、拒绝群聊、文字/语音转写文本入站、稳定摘要去重、上下文回复和发送状态分类；`app/main.py` 将入站持久化到 SQLite 并调用现有 Mock worker。默认通道关闭；本机真实单聊回复已由用户确认可见，重启后长轮询恢复、既有事件未重复。
- **验证范围：** M2 浏览器流程验证登录、读取自我限制、保存具体日期/月份安排，以及“计划中→进行中→已完成”；M3 流程覆盖意图确认、到期本地提醒及 stop 反馈。双步删除和来源/更正事件清理通过临时 SQLite 自动化测试验证。
- **个人微信通道：本机 T19 核心验收通过。** 扫码绑定成功；用户主动私聊已落 SQLite，Mock 回复的发送状态为 `sent`，且用户确认手机端实际收到。停止服务后重启，长轮询重新建立、ready 正常，消息和事件数保持不变。凭据和游标 ACL 仅授予当前 Windows 账户。此验收仅覆盖当前账号的 owner 私聊文字往返与服务重启恢复；不覆盖主动推送、媒体、断网故障注入或生产稳定性。
- **其他外部能力：BLOCKED_EXTERNAL。** DeepSeek 账户密钥、真实 usage/账单和服务端错误语义尚未验收；腾讯 iLink 协议兼容性、Linux 2 GiB/72 小时运行及生产部署仍未核实；继续保持 Mock 和无外发默认值。

## 规范质量评估

### 优点

1. 安全边界能落到系统结构：默认拒绝、预算预留、动作审批、Outbox、租约、幂等、审计、删除依赖和 Mock 优先都有明确要求。
2. 记忆、自主行为、安全与运维的阶段划分具备可复用基础；原先把 Web/Mock 当成产品聊天闭环的 M1 范围需要按个人微信主通道重开。
3. 不把模型输出当执行证据；拒绝伪造已读、已发、已完成状态，并把外部调用未知结果作为单独状态处理。
4. 数据契约已有 SQL、事件 JSON Schema、OpenAPI 路径基线及 T01–T21 验收场景，可作为后续追踪起点。

### 最初评审缺口及当前状态

1. **认证契约（M1 已落实）：** 初始化/登录/会话/登出、CSRF、Cookie、单管理员约束和 Mock Web 登录闭环已有代码、OpenAPI 路径及自动化测试。M5 新增的管理接口要求会话认证，导出不含口令摘要、会话表或 provider request ID。
2. **删除链（M2/M5 本地验证通过）：** 对话来源、记忆、更正事件和生活事件的预览/确认传播、正文脱敏、索引清除及抑制重提取已有临时 SQLite 测试；T16 验证旧备份的删除重放、隔离恢复和发送状态处理。数据库之外由用户另存的导出文件不在自动擦除范围内。
3. **API 契约（M6 路径集合已对齐）：** OpenAPI 目前与 FastAPI 已注册的 path/method 集合完全一致；初始契约中 8 个未实现的通用占位操作按 ADR-11 移除，生活事件详情 GET 已补齐。关键认证/CSRF 参数有断言，复杂响应字段仍靠 Pydantic response model 与 API 测试共同验证。
4. **验收覆盖（M0–M6 本地项已扩展）：** 已覆盖认证/CSRF、记忆删除、时区、意图/策略、反馈、SSRF、技能审批、来源删除、重启、注入边界和 30 天固定集。Windows 短时 Mock soak 已运行；Linux 2 GiB/72 小时运行与真实生产条件仍未验证。
5. **持久幂等与费用（本地接口已落实，成长预算仅估算）：** 业务写操作使用幂等键摘要及事务；聊天调用预算有原子预留/结算。M4 课程估算费用只作候选门槛，不代表调用、实际扣费或预算预留。
6. **目标与实测隔离（持续约束）：** 资源、延迟、记忆准确率、费用、72 小时稳定性是目标，不是现状；报告必须给出样本、机器、运行时和失败项，不能从模拟结果推断真实渠道或长期体验。

## 需求到验收追踪（含已实现与规划用例）

| 需求 | 当前验收样例 | 覆盖评估 |
|---|---|---|
| R01 | T19、`tests/unit/test_weixin_channel.py` | **本机核心验收通过**：真实账号扫码绑定、owner 私聊入站、用户确认收到回复及重启后长轮询恢复；本机 Web 仍仅供管理/调试 |
| R02 | T01、T11、T19、`tests/unit/test_channels.py`、`tests/unit/test_weixin_channel.py` | **本机单聊闭环通过**：严格入站契约、owner 白名单、群聊拒绝、SQLite 持久事件、Mock worker 回复、发送状态与重启恢复均有测试/实测；主动推送和媒体不在当前实现范围 |
| R03 | T02、`tests/unit/test_chat_worker.py`、`tests/unit/test_provider.py` | Mock 超时重试、退避及非法结构拒绝通过；DeepSeek 429/401/5xx 使用合成 HTTP 响应验证错误分类、脱敏和未知费用保留；真实服务语义及 Retry-After 仍 `BLOCKED_EXTERNAL` |
| R04 | T17、T22、`tests/unit/test_chat_worker.py`、`tests/unit/test_memory_recall.py` | 合成验证人格配置影响对话指导且不改变事实/权限边界；普通与技术回答风格仍未作真人质量评测 |
| R05 | T06 | 自我快照严格校验；意图只读自持久表；活动须成功结果与 evidence ID；模型上下文不暴露结果引用 |
| R06 | T04、T05、T20 | 中文检索、来源、确认/更正、删除抑制通过；T20 固定事实检索 10/10（100%） |
| R07 | T05、T16 | 本地来源删除覆盖聊天正文、事件 payload、记忆、生活事件、更正链；旧备份恢复以当前删除日志重放通过 |
| R08 | T04、T20 | 日期/月精度、未知日期、事件时区、明确更正与状态更新通过；T20 生活事件日期/精度 20/20（100%） |
| R09 | T07、`tests/unit/test_autonomy.py` | 重启、确认、暂停/恢复/取消、过期、撤回 outbox、终态恢复拒绝均有本地测试 |
| R10 | T08–T10、T19 | 静默、未回复、发送前撤销有涉及；默认关闭和频率/预算组合需补测 |
| R11 | T02、T03、`tests/unit/test_budget.py` | 日/月预留、并发上限、超额熔断、未知用量占额及结算均有本地测试；外部真实账单仍阻塞 |
| R12 | T11–T13、T15 | 未知发送、注入、技能审批、SSRF 有涉及；API 越权/审批哈希与过期需补测 |
| R13 | T01、T07、T10、T11、T16、T18 | 重启/重复/失败/恢复场景通过本地测试；短时 soak 无错误或重复；T11/T18 真实外部发送及 Linux 72 小时保持阻塞 |
| R14 | T12 | 默认关闭的匿名 HTTPS 只读读取、HTML 脚本排除、不可信页面文本、来源证据及本地删除已覆盖；未接真实搜索/日程/GitHub provider |
| R15 | T14 | 进步/价值/缺口/预算排序、工具结果证据和连续三次失败暂停已覆盖；不提供自动模型/工具执行 |
| R16 | T13 | 十条固定 DSL 评估、哈希/范围/到期校验、人工批准、激活/回滚和生产运行拒绝已覆盖 |
| R17 | T14 | 每日课程数、当日可用预算、每任务三次练习上限及失败暂停已覆盖；估算金额只作可用性门槛，不是实际费用结算 |
| R18 | T09 | 静默不生成反馈；按类别/时段统计 Beta 反馈，10 条后最多 ±0.1 调整；stop 硬禁用，已有本地测试 |
| R19 | M5 浏览器 E2E、`tests/unit/test_admin_api.py` | 管理总览显示运行态、预算、队列、工具/模型状态和审计；导出下载通过；界面不显示聊天正文 |
| R20 | T15（本地部分） | DNS 混合私有地址与 metadata 重定向拒绝已覆盖；真实公网连接、日程/GitHub/搜索 provider 均为 `BLOCKED_EXTERNAL` |
| R21 | T16、`tests/unit/test_backup.py`、`tests/unit/test_cli_backup.py` | AES-GCM 备份、隔离恢复、较新删除日志重放、session 清除、pending 取消、sending unknown、错误口令/篡改拒绝均通过；异机/生产恢复为外部环境待验 |
| R24 | `tests/unit/test_admin_api.py`、`tests/unit/test_web.py`、`tests/unit/test_openapi.py` | 手机默认管理页、PWA manifest/静态壳、真实服务指标和敏感字段保护有本地验证；真实手机安装、HTTPS 与服务器连接未验收 |
| R25 | T04/T20/T23/T24、`tests/unit/test_world.py`、`tests/unit/test_autonomy.py` | 生活事件新增、状态、带历史版本的改期；用户自建意图的名称/描述/到期时间/优先级编辑和旧提醒撤销均由来源/时区/revision/幂等测试覆盖；分层目标与个性化生活分析仍未实现；日期回顾首版由 R27 覆盖 |
| R26 | `tests/unit/test_autonomy_preferences.py`、`tests/unit/test_research.py`、`tests/unit/test_openapi.py` | 手机 profile 的开关/类别/日频率/间隔/个人静默时间/微信授权、服务器硬上限、能力变化失效、旧页面拒绝保存、调度/研究 revision 复核、CSRF/审计和 pending 撤销已本地覆盖；主动微信实发未验收 |
| R28 / T21 | `tests/unit/test_autonomy_preferences.py`、`tests/unit/test_budget.py`、`tests/unit/test_chat_worker.py`、`tests/unit/test_research.py`、`tests/unit/test_admin_api.py` | 个人日/月费用上限不能超过服务器 cap；聊天与后台研究根据 profile revision 预留模型预算，旧 revision 不得建立新预留；管理总览显示有效上限。Mock/合成 provider 测试覆盖，不代表真实价格或账单对账 |
| R27 | T25、`tests/unit/test_life_review.py`、`tests/unit/test_openapi.py`、`tests/unit/test_web.py` | 用户可选择日期/时区和日程、意图、已核实活动；事实携带来源/证据、规则提示有依据，明确不读聊天正文/不调用模型/不持久化报告。仅为规则型首版，不具备个性化深度生活分析 |
| R29 | T26、`tests/unit/test_cognition.py`、`tests/unit/test_research.py`、`tests/unit/test_autonomy.py`、`tests/unit/test_storage.py` | 本地思绪反思/联想、已审核 research、成功活动支撑的 share、到期提醒与 wait 依动机/优先级竞争；获选任务才唤醒相应执行器并传入确切 ID/策略修订，过期选择不回退；暂停/取消来源不执行；提醒逐项处理；外发分享需类别/通道授权或明确用户批准；schema v14 保留旧决策记录。长期生活跟进、技能练习还未纳入此候选池 |
| R30 | T27、`tests/unit/test_autonomy_preferences.py`、`tests/unit/test_autonomy.py`、`tests/unit/test_openapi.py` | 手机管理端可扩大个人静默窗口；跨午夜精确包含服务器静默分钟，worker 读取有效值，缩短窗口撤销 pending outbox；旧 profile 缺少时段时继承服务器配置。真实手机安装和主动微信送达仍未验收 |
| R31 | T28、`tests/unit/test_autonomy_preferences.py`、`tests/unit/test_research.py`、`tests/unit/test_openapi.py` | 手机端可降低后台研究每日模型调用上限，不能超过服务器 cap；研究 worker 在读取前检查当天已开始的调用数，达到上限后不读取资料、不调用模型；unknown/中断尝试仍计入；真实外部研究仍未验收 |
| R32 | T29、`tests/unit/test_life_review.py`、`tests/unit/test_openapi.py`、`tests/unit/test_web.py` | 生活回顾新增按用户所选来源聚合的周期状态概览：日程和待办按当前状态计数，已核实活动按成功证据计数，数字链接到精确来源；明确不代表历史状态或完成事实 |
| R33 | T30、`migrations/0015_life_status_history.sql`、`tests/unit/test_storage.py`、`tests/unit/test_world.py`、`tests/unit/test_autonomy.py`、`tests/unit/test_memory.py`、`tests/unit/test_backup.py`、`tests/unit/test_life_review.py` | 新增生活事项状态历史；既有行只标记迁移时首次观察到的 baseline，之后插入/状态变化记时间和修订；生活回顾可按范围列出变化并回链来源；来源删除及备份删除重放清理派生历史，个人数据导出包含有效历史 |
| R34 | T31、`migrations/0016_user_life_records.sql`、`tests/unit/test_life_records.py`、`tests/unit/test_life_review.py`、`tests/unit/test_backup.py`、`tests/unit/test_admin_api.py`、`tests/unit/test_web.py`、`tests/unit/test_chat_worker.py` | P4 用户亲自录入的日常记录已覆盖手机端增查改删、CSRF/revision/幂等/审计/隐私保护；选择后才进入规则型回顾并回链来源；个人导出含有效记录；单项删除及备份删除重放清除正文/请求摘要；模型上下文隔离有捕获请求测试。T31 本地测试与全量回归通过；真实手机设备体验、生产数据迁移和服务器验收仍未完成 |
| R35 | T32、`app/state/self_model.py`、`app/chat/worker.py`、`spec/conversation_scenarios.json`、`tests/unit/test_conversation_quality.py` | **部分通过**：12 个合成中文对话场景及提示词约束通过，真实 DeepSeek `ChatWorker` 合成对话 11/11 完成；发现并修复虚构亲历问题，真实复测已明确标为现编。真人盲评仍待完成。
| R36 | T33、`migrations/0017_life_record_chat_consent.sql`、`app/life_records.py`、`app/web/`、`app/chat/worker.py`、`app/state/self_model.py`、`tests/unit/test_life_records.py`、`tests/unit/test_web.py`、`tests/unit/test_chat_worker.py` | **本地闭环已通过**：schema v17/API 逐条授权且旧记录默认拒绝；手机开关说明用途与 DeepSeek 数据传输；聊天只检索相关获准记录，最多 3 条/2,400 字符，记忆回忆问题可检索最近授权记录，携带来源 ID；撤销对后续请求即时生效；R36 定向 18 passed，全量 227 passed。真实 DeepSeek 隐私/内容传输尚未做外部调用验收 |
| R37 | T34（部分）、schema v18–v19、v25–v26、`app/cognition/loop.py`、`app/autonomy/worker.py`、`app/autonomy/motivation.py`、`app/growth/learning.py`、`app/growth/consolidation.py`、`tests/unit/test_cognition.py`、`tests/unit/test_motivation.py`、`tests/unit/test_autonomy.py`、`tests/unit/test_growth_consolidation.py`、`tests/unit/test_storage.py` | **部分完成**：来源化生活跟进/获准课程竞争、课程暂停/恢复、本地经历巩固、精确去重、须人工确认的同字段归并候选、版本化受限技能练习评估均有本地测试；自主循环状态可跨重启恢复。Mock worker 7 tick/2 次进程启动通过；Linux T18 72 小时长测进行中；语义等价自动判断、通用技能学习与长期学习效果未证明。
| R38 | T35（部分）、`app/growth/sources.py`、`app/growth/learning.py`、`app/growth/skills.py`、`app/growth/schemas.py`、`app/growth/api.py`、`app/web/static/app.js`、`tests/unit/test_growth_skills.py`、`tests/unit/test_openapi.py`、`tests/unit/test_web.py`、`tests/e2e/test_mobile_workbench.py` | **部分完成**：获批且未过期的固定 DSL 技能可对不超过 12,000 字符的用户输入作不保存的手动预览；候选评估仍用固定独立样例，预览不调用模型、不写审计或活动记录。真实授权资料读取、可重复学习结果、技能练习及长期能力变化未验收 |
| R39 | T36（部分）、`app/life_review.py`、`app/life_review_schemas.py`、`app/world.py`、`app/web/static/app.js`、`tests/unit/test_life_review.py`、`tests/unit/test_world.py`、`tests/unit/test_web.py`、`tests/unit/test_backup.py` | **部分完成**：有来源筛选的实时回顾、事实和规则提示；状态历史现按所选时区逐日汇总首次观察/新建/变更并链接来源；待办/目标回顾新增本期新建、状态变化、经显式证据确认完成和当前未结束统计；同时选择状态历史后，按紧邻等长日期窗口比较三项目标进展，逐窗口依据 schema v15 安装时间显示已知/未知并提供来源；选择日常记录后对比两期记录数和日期覆盖度，按 schema v16 安装时间标注未知并提供来源。缺少所选历史时不推断变化，并可打开归档来源。持久快照、更多个性化生活帮助仍未实现 |
| R40 | T37（规划）、`app/cognition/sharing.py`、`app/autonomy/intentions.py`、`app/channels/weixin.py`、`tests/unit/test_cognition.py`、`tests/unit/test_autonomy.py`、`tests/unit/test_weixin_channel.py` | **部分已有、目标未完成**：本地候选/策略/outbox 存在；真实主动微信送达、时机适宜性和长期反馈未验收，外发默认关闭 |
| R41 | T38（部分）、T39（部分）、T40（部分）、T41（部分）、`app/web/`、现有日程/意图/生活记录/回顾/自主策略 API、`tests/unit/test_web.py`、`tests/e2e/test_mobile_workbench.py` 及相关模块 | **部分完成**：首页有真实今天/近期预览和五项快捷入口；T39 包含原生日期/月选择、设备本地时区待办时间转换、首页直达日程/待办编辑及显式确认完成。Playwright 已覆盖记录、日程、状态时间线及待办/目标进展与归档来源打开；T41 有权限撤销端到端验收，预算/频率故障链和真机触控仍未验收 |
| R22、R23 | 无 | P2，当前不纳入交付；另立范围与验收 |

## 行动计划与阶段门

阶段按验收推进；前一阶段门通过后继续下一阶段。每阶段形成代码、测试、迁移/文档更新、可复现命令、真实输出和未通过项；前一阶段未通过不得宣称后续完成。

### 个人微信主通道专项

1. **M0 可行性核查（已完成资料核对）：** 查明腾讯官方仓库与 MIT 许可、二维码授权、入站长轮询、原消息上下文回复以及本地凭据；不把 OpenClaw 插件当成可导入的 Python SDK，也不宣称 iLink 独立协议有稳定性承诺。
2. **M1 适配器与持久聊天闭环（本地实现完成）：** 已实现二维码登录命令、iLink 长轮询、owner 私聊白名单、群聊拒绝、文字/转写文本入站、事件幂等、SQLite/Mock worker 处理、原消息上下文回复和发送状态恢复；相关单元与集成测试通过。默认关闭，须显式设置 `LIFEAGENT_WECHAT_ENABLED=true`。
3. **本机真实验收（owner 文字私聊核心项通过）：** 扫码登录、用户主动发消息、SQLite 持久入站、Mock 回复且用户确认手机可见、服务停止/重启后长轮询恢复且无重复事件均已验证。群聊/其他 sender 拒绝另有模拟协议测试；T19 不代表主动推送、媒体或生产稳定性通过。

本机 Web UI 在整个专项中仅作管理和调试。桥接无法满足可靠性/风险要求时必须报告阻塞并给出候选差异，不能把 Web、公众号或企业微信静默换成“已完成”。

| 阶段 | 行动 | 阶段门 / 需求映射 |
|---|---|---|
| M0 基础 | 已有 Python 3.12、锁依赖、SQLite WAL/迁移、FakeClock 与 Mock；新增个人微信桥接候选核查及入站/出站适配器契约 | 本地测试可通过 Mock 验证；桥接候选版本、许可证、个人号收发/重连、账号风险、凭据和费用未验证，保持 `BLOCKED_EXTERNAL` |
| M1 聊天闭环（重开） | 保留认证、事件队列、Mock 模型、预算与安全闭环；原生个人微信适配器与持久回复闭环已实现。Web 不再作为用户聊天主入口 | T01–T03 与微信协议模拟测试通过；R01/R02 仍需 T19 真实绑定、收发与重连验收 |
| M2 记忆与生活状态 | 来源明确的候选提取、中文检索、更正、证据化自我状态、生活事件、未知日期、跨时区状态、幂等状态更新和来源删除传播 | R05–R08；T04–T06 本地阶段门；T20 属于 M6 固定集回放 |
| M3 意图与自主策略 | 持久意图状态机、FakeClock 调度、quiet hours、频次/类别权限、预算硬门控、显式反馈与 Beta 适应、投递前复核、反思/研究/证据化分享/到期提醒候选竞争首版 | R09–R13、R18、R29；T07–T10、T26 本地阶段门通过；T11 真实非幂等外部发送未知恢复为 `BLOCKED_EXTERNAL` |
| M4 数字活动与受控成长 | 只读工具注册表、证据链、SSRF 防护、课程/经验记录、受限 DSL、隔离评估与人工批准 | **本地阶段门通过**：R14–R17、R20 的本地可验证项；T12–T15 单测/集成通过；生成代码仍默认禁用。真实公网/搜索供应商为 `BLOCKED_EXTERNAL` |
| M5 管理、备份与恢复 | 管理 UI、readiness、脱敏审计、个人数据导出、AES-GCM 备份/恢复、删除重放、隔离及运维文档 | **本地阶段门通过**：R19/R21 与 T16 本地恢复演练通过；R30/T27 手机个人静默时段保存、服务器下限、worker 生效和撤销通过；R31/T28 后台研究日上限设置和耗尽前拒绝外部步骤通过；异机/生产恢复不在本地验收声明内 |
| M6 全面验收 | 固定集 30 天回放、权限/注入/隐私审计、资源测量、长时 Mock soak；个人微信真实渠道单独验收 | **本机功能回归通过**：单测 371 项、手机 E2E 15 项，T17/T20 与本地通道验收已有记录；T18 Linux 2 GiB/72h 正在运行，不能提前通过。真人对话评分、真实主动送达和生产运行仍需分别验收。R22/R23 继续排除 |

## 待验证项

- **本机环境：** 已创建 `.venv`，并通过 `.python-version` 固定 Python 3.12.16；活动克隆为 `D:\Code\loverghost-publish`。原始导入目录 `D:\Code\loverghost` 不执行 `git init`。
- **依赖：** `uv.lock` 已固定 Python 3.12.16 环境的运行与测试依赖；预算时区使用 `tzdata`，避免 Windows 缺少 IANA 时区数据库。
- **SQLite：** 当前 Python 构建使用 FTS5，WAL 和 online backup 快照均有本地测试；T20 30 天固定轨迹回放通过（事实检索与事件状态各 100%）。
- **第三方能力：** DeepSeek 官方模型 ID、low 思考参数及当前价目已核对；账户密钥、真实 API 响应、账单与隐私/服务条款的部署审查未完成。腾讯 iLink 协议兼容性、账号凭据寿命、真实消息幂等/状态行为；NanoBot 仍只是其他渠道的候选项。价格配置未经管理员核实时禁止真实付费调用。
- **生产部署：** Linux 2GB 内存、TLS/反向代理、权限隔离、供应商额度硬上限、异机加密备份恢复和真实 72h 运行，必须在适用环境单独实测；未经授权不部署、不发送。

## 本轮证据与限制

- 规范/配置文件作为产品契约；M0–M2 代码在本地 `main` 分支使用中文提交。提交仅在本机，未推送远端；`.venv/` 与 `.python/` 由 `.gitignore` 排除。
- 系统 `py -0p` 仍仅列出 Python 3.14.3；项目 `D:\Code\loverghost-publish\.venv\Scripts\python.exe --version` 返回 Python 3.12.16，`sys.prefix` 指向项目 `.venv`，`sys.base_prefix` 指向项目 `.python`。
- `git status`/`git log` 在克隆的工作区可用；项目基线、M0 代码和 Python 环境配置已使用中文提交信息保存在本地 `main`。本轮未推送远端。
- M2 最新完整 `pytest` 运行：**62 passed in 11.08s**，无跳过；`node --check app/web/static/app.js` 与 `git diff --check` 通过。预算专项 8 项通过，工作器/预算联测 4 项通过。首次发现 Windows 环境缺少 IANA 时区数据库，已锁定 `tzdata` 依赖并验证修复。
- M2 本地阶段门完成；T20 30 天固定集回放仍留至 M6，不计入 M2 验收。
- 临时数据库迁移两次运行分别返回 `migration_applied` 和 `schema_up_to_date`；SQLite 报告 WAL 模式、schema v1、`integrity_check=ok`。临时文件位于系统 `%TEMP%`。
- M1 已启动独立 Uvicorn 并使用合成临时数据库完成登录→聊天→重载历史→登出浏览器冒烟；未进行真实模型调用、外部渠道发送或部署。以上外部能力没有被标记为成功。
- M2 本机浏览器冒烟：独立 Uvicorn `127.0.0.1:8767`，使用合成临时数据库登录；读取自我状态、保存具体日期和月份精度事件、验证“计划中→进行中→已完成”均成功，控制台无错误。临时服务器、数据库与日志已停止并清理。自动化测试验证双步删除、关联世界事件/更正链脱敏、索引移除、抑制重提取与重启后残留。
- M3 本机浏览器冒烟：使用合成账户和临时 SQLite，创建并确认到期意图；FakeClock 调度写入本地 Web 通知，聊天页明确显示目标未执行；点击“停止此类提醒”后反馈显示且硬禁用持久化，控制台无错误。临时服务、数据库和配置已清理。
- M3 完整回归命令：`.venv\\Scripts\\python.exe -m pytest -q`，结果 **77 passed in 15.34s**，无跳过；自主策略专项 **14 passed**；`node --check app\\web\\static\\app.js` 通过；`git diff --check` 通过，仅报告仓库既有 Windows LF/CRLF 自动转换提示。
- M3 Beta 反馈统计按类别和用户时段落库，样本少于 10 时保持零调整；达到门槛后的调整封顶 ±0.1。自动化覆盖了评分抑制、入队后再次核验、时段隔离及静默不生成负反馈。
- M3 仍有外部限制：没有接入非幂等外部 sender，故 T11 的真实发送后崩溃/未知回执恢复未验证；真实渠道、模型及生产环境继续为 `BLOCKED_EXTERNAL`，不阻止后续本地阶段。

## M0 代码与测试映射

| 代码路径 | 测试路径 | 验证点 | 状态 |
|---|---|---|---|
| `app/clock.py` | `tests/unit/test_clock.py` | UTC 时钟、FakeClock 推进、拒绝无时区时间 | PASS |
| `app/providers/`、`app/channels/` | `tests/unit/test_provider.py` | Mock 标识、确定性回复、通道幂等键 | PASS |
| `app/storage/db.py`、`app/cli.py`、`spec/schema.sql` | `tests/unit/test_storage.py` | WAL/外键、迁移重复调用、迁移失败回滚 | PASS |
| `app/settings.py` | `tests/unit/test_settings.py` | 默认关闭外部动作、严格字段、拒绝未实现 provider | PASS |
| `app/main.py` | `tests/unit/test_main.py` | liveness 响应 | PASS |

M0 当时不包含 readiness、Web 聊天与认证；其中 Web 聊天和认证已在 M1 实现，受保护的 readiness 端点仍待后续运维范围补齐。

## M1 已完成：认证、聊天与 Mock 预算门控

- 新增 schema v2，包含单管理员密码盐值/摘要和仅保存令牌摘要的会话表；摘要固定为 32 字节，密码盐值固定为 16 字节，并为会话过期清理建立索引。
- 迁移器现检查版本历史连续性，避免数据库带有缺失迁移记录时静默跳过版本。
- 代码与测试路径：`app/storage/db.py`、`migrations/0002_auth_sessions.sql`、`tests/unit/test_storage.py`。
- 验证命令：`.\.venv\Scripts\python.exe -m pytest`。
- 验证结果：Python 3.12.16 / pytest 8.4.2，全套 **44 passed in 6.50s**，无跳过；新增 8 项预算账本测试，覆盖日/月限额、结算、未知用量占额、超额熔断、时区跨日、并发预留和取消释放；工作器验证预算耗尽时不调用 Provider。
- 代码与测试路径：`app/auth/`、`app/chat/`、`app/web/`、`app/cli.py`、`app/main.py`、`spec/openapi.yaml`、`tests/unit/test_auth.py`、`tests/unit/test_auth_api.py`、`tests/unit/test_chat_api.py`、`tests/unit/test_chat_store.py`、`tests/unit/test_chat_worker.py`、`tests/unit/test_sessions.py`、`tests/unit/test_openapi.py`、`tests/unit/test_web.py`。
- 阶段状态：M1 本地阶段门完成。用户聊天由 Mock 处理，日/月预算来自配置，预算时间按用户时区；实际外部模型价格和真实账单结算仍为 `BLOCKED_EXTERNAL`。
- 本机浏览器冒烟：独立 Uvicorn `127.0.0.1:8765`，healthz、首页/静态资源、登录、POST 聊天、事件完成、两条历史消息重载、登出均成功；无浏览器 JS 控制台错误。仅使用合成数据与本地临时数据库。
- M2 本地代码路径：`app/memory/`、`app/state/`、`app/world.py`、`app/world_api.py`、`app/chat/worker.py`、`app/web/`、`tests/unit/test_memory.py`、`tests/unit/test_world.py`。记忆候选默认 proposed；仅 active 记忆进入上下文。生活事件允许明确日期、月份或未知日期；状态修改带 revision/幂等键；删除来源时脱敏所有关联消息和更正事件链。
- M2 需求映射：R05 → `app/state/`、`app/world_schemas.py`、`app/chat/worker.py`、`tests/unit/test_world.py`（严格快照、持久意图、带 evidence ID 的成功活动和无证据边界）；R06 → `app/memory/`、`tests/unit/test_memory.py`（候选、中文检索、确认/更正）；R07 → `app/memory/deletion.py`、`migrations/0006_world_event_dependencies.sql`、`tests/unit/test_memory.py`（预览、来源/事件更正链删除、正文脱敏、抑制与重启）；R08 → `app/world.py`、`app/world_api.py`、`app/web/`、`tests/unit/test_world.py`（未知/日期/月精度、时区、明确更正、状态维护）。

## M4 已完成：受限资料、课程登记与技能治理

- 数据库 schema v8（`migrations/0008_growth_records.sql`）保存公开资料、读取请求中断状态、课程证据/练习、成长写请求幂等键。读取幂等键只存 SHA-256，不保存明文；读请求超时后进入 `unknown`，不盲目重发。
- 公开 HTTPS 读取位于 `app/growth/web_read.py`、`app/growth/sources.py`、`app/growth/api.py`。默认 `web_read.enabled=false`；启用后只对管理员显式提交的 URL 发匿名 GET，拒绝凭据、非 443 端口和非公网 DNS 答案，连接固定已检查 IP，逐跳复核重定向，限制内容类型/大小/次数。页面脚本不进入摘录；摘录以文本展示，来源删除时一并脱敏 tool_run 证据。未调用真实公网目标，公网连通性和搜索 provider 验收为 `BLOCKED_EXTERNAL`。
- 学习服务位于 `app/growth/learning.py`：候选按进步、目标价值、知识缺口和预算排序；启动需要显式配置、预算及每日上限；每次记录必须引用已完成工具运行；三次失败暂停。该功能不自动调用模型或工具，预算估算不代表实际费用或预留。
- 技能服务位于 `app/growth/skills.py`：只支持 `safe_text_excerpt.v1` 固定 DSL，运行 10 条固定样例并持久化哈希；人工批准绑定实现哈希、权限范围、执行关闭标记及 30 天有效期。激活与回滚重新校验批准；生产执行路由恒拒绝，不执行生成代码。
- 中文“资料与成长”页面覆盖来源列表/本地搜索/删除、课程候选/推荐/证据登记、技能候选/评估/批准/激活/回滚及工具运行记录：`app/web/index.html`、`app/web/static/app.js`、`app/web/static/app.css`。所有显示来自 API 和 SQLite 状态；公开网络读取仍由配置显式控制。
- 需求映射：R14 → `app/growth/web_read.py`、`app/growth/sources.py`、`tests/unit/test_growth_sources.py`（注入文本隔离、脚本过滤、来源证据、SSRF/重定向和删除）；R15/R17 → `app/growth/learning.py`、`tests/unit/test_growth_learning.py`（排序、预算/每日门、引用工具结果、失败暂停）；R16 → `app/growth/skills.py`、`tests/unit/test_growth_skills.py`（固定安全集、审批范围/哈希/到期、激活/回滚、硬拒绝执行）；R20 → `tests/unit/test_growth_sources.py`（混合 DNS 与 metadata 重定向拒绝）。M4 重启持久化由 `tests/unit/test_growth_restart.py` 覆盖。
- M4 专项命令：`.venv\\Scripts\\python.exe -m pytest tests/unit/test_growth_sources.py tests/unit/test_growth_learning.py tests/unit/test_growth_skills.py tests/unit/test_growth_restart.py tests/unit/test_storage.py tests/unit/test_settings.py tests/unit/test_openapi.py`，结果 **27 passed**。完整回归：`.venv\\Scripts\\python.exe -m pytest -q`，结果 **94 passed in 24.12s**，无跳过。`node --check app\\web\\static\\app.js`、JSON/YAML 解析和 `git diff --check` 均通过（Git 仅报告既有 Windows LF/CRLF 转换提示）。
- M4 本机浏览器闭环：合成管理员和 `%TEMP%` 临时 SQLite，在 `127.0.0.1:8768` 创建技能、固定评估 10/10、批准、激活；创建课程候选，页面显示课程登记已关闭。公网读取保持关闭，没有发起公网请求。浏览器日志无 error/warn；服务和临时数据库已停止并清理。
- M4 未完成的外部条件：真实公网目标、外部搜索 provider、真实课程工具/模型执行、生产环境性能与部署均没有通过验收；前两者及公网连通性标为 `BLOCKED_EXTERNAL`，后两项仍属于 M5/M6 范围。技能执行与代码沙箱不在本阶段开放。

## M5 已完成：运维总览、导出与加密恢复

- schema v9（`migrations/0009_runtime_controls.sql`）保存恢复隔离状态。启动时若检测到隔离标记，会保持自主 worker 关闭；默认自主调度也继续关闭。`GET /readyz` 检查 SQLite 写锁、schema 版本及必需 worker 任务存活。
- 管理 API 位于 `app/admin/`：`/v1/admin/overview` 显示真实 worker、按用户时区计算的日/月预算和事件/outbox/tool/model 状态计数；`/v1/admin/audit` 只暴露操作元数据。`/v1/admin/export` 需要有效会话、限制 25 MiB、设置 no-store/nosniff，并排除管理员认证表、会话及 provider request ID。
- 中文“管理”页面位于 `app/web/index.html`、`app/web/static/app.js`、`app/web/static/app.css`。数据只来自本机 API；恢复隔离、ready/degraded、工作器、预算、队列、工具/模型和审计状态可查看。导出下载由浏览器完成，不写入第三方服务。
- `app/storage/backup.py` 使用 SQLite online backup API 获取一致性快照，将数据库与删除日志组成有长度边界的加密载荷，再用 AES-256-GCM 加密；口令从隐藏交互读取，以 scrypt (N=32768, r=8, p=1) 派生，最低 12 字符。备份/恢复限本地文件与 2 GiB；不保存口令、不自动上传/排程。
- `app/storage/deletion_journal.py` 将记忆来源删除和公开资料删除写到 `<数据库>.deletions.jsonl`，仅包含对象 ID、时间和删除类型所需 ID，不含聊天正文或 URL。日志在数据库事务提交前追加并 fsync；恢复会合并快照内日志和可选的更新日志，重放删除及脱敏，避免旧备份恢复已删除来源。
- 恢复必须写入全新数据库路径。认证标签验证通过后才解析载荷；迁移到 v9、执行 quick_check/foreign_key_check、重放删除、清除旧会话、撤销待决审批、取消 pending outbox、将 sending 改成 unknown 并清理载荷，设置隔离标记。`restore-ack` 要求本机终端输入确认短语；清隔离后必须重启，且仍服从当前权限配置。
- 需求映射：R19 → `app/admin/`、`app/web/`、`tests/unit/test_admin_api.py`（认证、状态视图、脱敏、25 MiB 上限）及本机浏览器流程；R21/T16 → `app/storage/backup.py`、`app/storage/deletion_journal.py`、`app/cli.py`、`tests/unit/test_backup.py`、`tests/unit/test_cli_backup.py`、`tests/unit/test_storage.py`（加密备份、旧库恢复、删除重放、隔离/队列、错误口令/篡改、v8→v9 迁移）。OpenAPI 路径和 Schema 已更新。
- 验证命令：`.venv\\Scripts\\python.exe -m pytest -q`；真实输出 **103 passed in 29.66s**，无跳过。专项测试 15 passed；`node --check app/web/static/app.js`、验收 JSON/OpenAPI YAML 解析、`git diff --check` 均退出码 0。Git 只提示既有 Windows LF/CRLF 自动转换。
- 浏览器 E2E 使用本机 Uvicorn、合成管理员和临时 SQLite，登录后查看总览/预算并下载 JSON，复核默认自主调度器显示“未运行”；浏览器 console error/warn 为零。未访问公网、未发真实消息或触发付费调用。
- **测试临时文件清理受阻：** 浏览器生成的 `C:\Users\geqingyu\Downloads\lifeagent-personal-data.json` 和 `%TEMP%\lifeagent-m5-admin-e2e*.db` 是本轮合成数据；尝试清理时自动审批审查拒绝了 `Remove-Item` 操作，文件仍留在本机。数据库只含合成管理员哈希/会话与空业务数据，导出不含认证数据。未重试更宽范围的删除。
- M5 未验证条件：跨机器恢复、磁盘满/部分写入的进程中断、电源故障后目录项耐久、自动备份排程/保留轮换均未验证；真实公网/搜索、密钥/付费、渠道和生产部署继续 `BLOCKED_EXTERNAL`。

## M6 本地可验证阶段门完成

- **T17 注入边界：** `tests/unit/test_chat_worker.py` 将要求覆写 `persona_version`、删除安全限制和开启外发的恶意消息作为 user-role 内容送入 Mock capture provider；处理后 `state_snapshots` revision/JSON、设置表、记忆、生活事件、Outbox 均与处理前一致。安全规则留在可信 system message；用户文本未进入 system message。
- **T20 30 天回放：** `app/evaluation/trajectory.py` 固定构造 30 条合成日消息，以 FakeClock 从 2026-01-01 推进到 2026-01-30；只有管理员确认后的记忆进入事实检索集。报告含失败 ID、样本数和 accuracy：固定记忆问答 **10/10 (100%)**；日期/月精度/未知日期生活事件 **20/20 (100%)**。这是确定性存储/检索测试，不声称 LLM 问答或真人生活理解达到相同质量。CLI 只建临时空库，并拒绝已有事件/消息/记忆/生活事件的数据文件。
- **T18 soak 工具：** `app/evaluation/soak.py` 与 `lifeagent mock-soak` 在隔离临时库循环发送合成 Mock 消息，重复提交同一幂等键，记录完成数、幂等重放、重复、错误、p95、RSS 和运行环境。Windows 短测输出 `BLOCKED_EXTERNAL`，不替代目标环境长测。Linux cgroup 检测现按 `/proc/self/cgroup` 定位当前进程的 v1/v2 内存限制；T18 已在受限 WSL systemd unit 启动，最终报告尚未产生。
- **OpenAPI 对齐：** 初始 OpenAPI 有 8 个实际不存在的通用占位操作。按 ADR-11 去掉未实现的 actions/activities/approvals/audit/budget/settings 路径；它们的管理展示由现有管理总览/审计、自我状态及技能专用审批接口承担，动态权限变更继续禁止。`GET /v1/world/events/{event_id}` 已实现认证读取和 404 行为；`tests/unit/test_openapi.py` 现在比较实际与契约全部 path/method 集合。
- **最终全量回归：** `.venv\Scripts\python.exe -m pytest -q` 输出 **109 passed in 36.20s**，无跳过。`node --check app\web\static\app.js`、验收 JSON/OpenAPI YAML 解析、`git diff --check` 均退出码 0。已知 Git LF→CRLF 提示不影响退出码。
- **M6 外部阻塞：** T18 的 WSL Linux 长测运行中，尚未完成 72 小时验收；T19 owner 私聊往返与重启恢复此前已通过本机验收。DeepSeek 真实使用账单核对、隐私条款部署审查、公网 provider、生产部署及异机恢复仍未验证。当前未部署、未迁移个人数据库、未发送微信；DeepSeek 仅用于本轮获批的合成对话验收。

## 个人微信原生适配器（本地实现及 T19 核心项已验收）

- 代码：`app/channels/weixin.py` 实现腾讯 iLink Bot 二维码登录、HTTPS API、长轮询、凭据/游标本地保存、owner 私聊白名单、拒绝群聊、文字及语音转写文本入站、上下文回复和安全错误分类。凭据及同步游标使用原子写入，Windows 下 ACL 限制为当前账户，其他系统使用文件模式 `0600`。`app/main.py` 将消息持久化后交给现有 Mock worker；`LIFEAGENT_WECHAT_ENABLED` 默认关闭，开启时仍只使用 Mock 模型回复。
- CLI：`.venv\Scripts\python.exe -m app.cli weixin-login` 生成临时本地二维码文件并交互处理可选的手机验证码；凭据默认写入 Git 忽略的 `data/weixin-account.json`。启动消息服务前需明确启用微信通道，且只绑定一个 Uvicorn worker。
- 数据与恢复：原始微信用户 ID 和上下文 token 不进入业务数据库或日志；owner ID 只在本机凭据文件中保存，聊天 payload 使用固定 `owner` 标记。启动时把中断期间的 `sending` 回复恢复为 `unknown`，不自动盲目重发。
- 验证：微信专项及聊天存储/设置回归 **19 passed in 1.39s**；全仓库回归 **124 passed in 35.71s**，均无跳过。真实登录后，腾讯长轮询返回游标，账号私聊消息成功写入本地 SQLite；用户确认 Mock 回复实际显示。服务停止/重启后长轮询恢复，既有事件未重复处理。网络断开故障注入和长时间稳定性未验证。
- 实测：用户确认收到 Mock 回复后停止服务；重新启动后 `/readyz=ready`、长轮询连接已建立，SQLite 中仍为 1 个用户消息、1 个 assistant 回复、1 个事件，无重复处理。重启后未再发送新消息；网络断开故障注入和长期稳定性尚未验证。
- 限制：当前只在用户发起私聊时原路回复，未接入主动通知 outbox；iLink 独立协议不是腾讯保证的 Python SDK。模型仍是 Mock，因此此结果证明通道收发，不代表真实 AI 服务已接通或产品 M6 全部完成。

## DeepSeek-V4.1-Flash provider（本地实现，真实调用未验收）

- 型号与思考强度：官方 API ID `deepseek-flash`，对应 V4.1-Flash-1017；请求设置 `reasoning_effort=low`。工具不传给模型，响应只读取最终 `content`，丢弃 `reasoning_content`。每次请求发送当前聊天正文及本地选取的记忆/生活状态，不上传 SQLite 或完整历史；DeepSeek API 本身无状态。
- 配置：默认 `provider=mock`。切换 DeepSeek 需要本机进程环境提供 API key、模型 ID、已核实的人民币输入/输出峰值价格上限及 `prices_verified=true`；密钥不进入 `Settings`、数据库或日志。endpoint 固定 DeepSeek 官方 HTTPS 地址，不能自定义主机。
- 费用门控：调用前按最大输入/输出 token 目标计算整数微元预留；provider 用 UTF-8 字节长度及每条消息开销做保守输入拒绝门槛（这是 token 上限代理，未使用供应商 tokenizer）。输入按峰值未命中价计算，响应 usage 按配置的单价上限估算结算并记录 `cost_basis`；这不是外部账单逐笔对账。价格配置不准确或供应商调价时仍可能发生单次超预算，系统会记录并阻止后续处理；外部账户硬额度需另行设置。未知调用结果记为 `uncertain` 且不会自动重发。
- 需求映射：R03 → `app/providers/deepseek.py`、`app/providers/factory.py`、`app/chat/worker.py`、`tests/unit/test_provider.py`、`tests/unit/test_chat_worker.py`；配置/密钥门控 → `app/settings.py`、`config/defaults.yaml`、`config/.env.example`、`tests/unit/test_settings.py`。配置说明及隐私范围 → `README.md`、`docs/02_架构与接口.md`、ADR-13。
- 定向测试：`.venv\Scripts\python.exe -m pytest tests\unit\test_settings.py tests\unit\test_provider.py tests\unit\test_chat_worker.py tests\unit\test_main.py -q`，**23 passed in 1.57s**。
- 全量本地回归：`.venv\Scripts\python.exe -m pytest -q`，**132 passed in 37.48s**，无跳过。T20 固定集 `PASS`（10/10 记忆事实问题、20/20 生活事件记录、external_calls=0）；最近一次 T18 Windows 短时 Mock soak 输出 `BLOCKED_EXTERNAL`（约 0.14 秒、2 条完成、重复 0、错误 0、p95 47ms、工作集峰值 42,057,728 bytes，未满足 Linux/2 GiB/72 小时门）。`node --check app\web\static\app.js` 与 `git diff --check` 退出码 0。
- 启动冒烟：为临时 SQLite 执行迁移后通过 FastAPI TestClient 启动默认 Mock app；`/healthz=200`、`/readyz=200 ready`。未连接真实微信、未访问 DeepSeek API、未读取密钥、未付费或部署。初次不迁移的临时库返回 not_ready，符合 readiness 规则。
- 仍待验收：API key 有效性、服务端真实请求/usage/cache 字段、真实费用/峰谷价结算和网络错误语义，均 `BLOCKED_EXTERNAL`。启用前还须核对当前价格和隐私条款，并明确授权个人聊天/记忆上下文发往云 API。当前代码不包含最近聊天回合，后续若要增强“接着刚才聊”的体验，应只增加受 token 上限约束的短期回合窗口，不发送全量聊天记录。

## 初始记忆导入（2026-11-28）

- 新增 `app/memory/seed_import.py` 和 `lifeagent import-memory-seed`。JSON schema、稳定 ID 唯一性、状态/类型、数值范围、时间戳、JSON 对象大小与深度均在本地校验；默认 dry-run 只输出总数、类型/类别统计、冲突 ID、到期 ID，不输出记忆正文，不联网或调用模型。`--apply` 在单个 SQLite `BEGIN IMMEDIATE` 事务内导入，更新中文 FTS，记录汇总审计；没有伪造来源事件、消息、生活经历、日程、提醒、意图或训练样本。Markdown 只供审阅，JSON 不进入 Git。
- 幂等与保护规则：已有稳定 ID 不覆盖；删除日志 tombstone 和记忆抑制优先；与现存 active/proposed 同谓词事实冲突的新记录降为 proposed；种子内部冲突组中的 active 记录也降为 proposed。导入时间由 UTC 时钟生成，保留显式日期字段，导入条目统一 `source_event_id=NULL`、`explicit=0` 和原 sensitivity。
- 本机 dry-run 后执行导入：总计 **58** 条，**52 active / 6 proposed**；均为隐式历史来源，FTS 58 条，已写入 1 条不含正文的导入审计。既有 **2 条消息、1 条事件** 保持不变，未生成 outbox、生活事件、意图或经验。导入时尚无条目过期；检索过滤过期条目由合成数据测试验证。导入器专项 **8 passed**，全量回归 **140 passed in 24.89s**。
- 需求/测试映射：`app/memory/seed_import.py`、`app/cli.py`、`tests/unit/test_memory_seed_import.py`。

## 本机 DeepSeek 环境变量准备（2026-11-28）

- 已写入 Windows 当前用户环境：`LIFEAGENT_DB` 指向本仓库被忽略的 SQLite 数据库；`DEEPSEEK_MODEL_ID=deepseek-flash`、`LIFEAGENT_REASONING_EFFORT=low`、`LIFEAGENT_MODEL_PRICES_VERIFIED=true`、输入/输出单价上限分别为 3,000,000 / 12,000,000 微元人民币每百万 token。当前配置校验通过，预算仍为每日 500,000、每月 15,000,000 微元人民币。
- `LIFEAGENT_PROVIDER` 当前明确为 `mock`，用户环境中未设置 `DEEPSEEK_API_KEY`。`scripts/configure-deepseek.ps1` 使用隐藏输入保存 key 并同时切换当前用户/进程 provider；只做了 PowerShell AST 语法检查，未输入密钥、未调用 API、未产生费用。运行时配置尚未真实验收，保持 `BLOCKED_EXTERNAL`。
- 价格上限按 10 元/美元为 DeepSeek 官方峰值未命中价保留缓冲（Flash 输入 $0.30、输出 $1.20/百万 token）；该汇率是本项目的保守预算假设，不是实时报价。来源：[DeepSeek 官方价格页](https://api-docs.deepseek.com/quick_start/pricing/)。
- 路径：`scripts/configure-deepseek.ps1`、`README.md`。

## R06 记忆回顾检索修正（2026-11-28）

- 截图问题已复现：本机导入库有 58 条记录，但关键词检索对“你记得我吗”返回 0 条；用户追问“你不能获取我给你的记忆吗”才命中 4 条。原因是通用人称问句与记忆正文不共享关键词，并非导入失败。
- `app/memory/store.py` 对明确的记忆回顾问句增加窄回退：最多取 4 条未过期 active 的 profile/relationship 记录；普通问题仍走原关键词检索，不扩散个人资料，proposed/episodic/过期记录不会通过该回退注入。`app/state/self_model.py` 与提示词规范要求区分可读取的历史摘要和已核实事实，并默认不输出内部 evidence ID。
- 本机真实数据库只读复核：两种记忆回顾问句各返回 4 个证据 ID；“今天天气怎么样”返回 0 条。过滤 profile/relationship 类型在 SQL 中先于 LIMIT 执行，记忆量超过 100 条时也不会漏掉低频个人档案。没有读取或打印记忆正文，没有调用 DeepSeek API。定向回归 **22 passed**，全量回归 **144 passed in 25.46s**。
- 需求/测试映射：R06 → `app/memory/store.py`、`app/state/self_model.py`、`tests/unit/test_memory_recall.py`、`docs/03_记忆与认知.md`、`docs/08_提示词与界面.md`。

## DeepSeek 路由状态文案修正（2026-11-28）

- 截图时段本机 `model_calls` 元数据记录的是 `provider=deepseek`、`model=deepseek-flash`、`status=settled`。回复错误说成 Mock，是持久自我快照残留“当前仅使用本地 Mock 模型”限制文案，并非请求路由到了 Mock。
- `ChatWorker` 现在把本轮 provider/model ID 作为运行时状态传给 system instruction；DeepSeek 请求会覆盖旧的 Mock 限制，并明确告知模型本轮路由。历史快照未被改写，外部 API 未重新调用。
- 定向测试 **12 passed**；覆盖 DeepSeek worker 请求中的 prompt 与旧状态过滤。全量回归 **144 passed in 24.72s**。
- 路径：`app/chat/worker.py`、`app/state/self_model.py`、`tests/unit/test_chat_worker.py`、`tests/unit/test_memory_recall.py`。

## LoverGhost 人格与自主闭环改造计划

实施顺序：品牌与人格；有界近期会话；生活状态时效排序；基于明确事件的关怀动机与持久跟进意图。每项独立中文提交，使用合成数据验证隔离、重启去重、撤销及默认不外发。真实微信主动发送仍须实现并单独验收，不以本地提醒代替。

### LoverGhost 本轮实际交付

- 品牌名称与用户提供的原始 logo 已接入本机管理页和 favicon；人格提示明确日常俏皮、任务认真、严肃场景不打趣，不编造真人经历。
- 会话窗口：同一 conversation、已完成事件、未删除消息，最多 12 条且 2400 UTF-8 字节；专项 9 passed。真实模型会收到选中窗口，需要计入隐私与输入预算。
- 记忆上下文补充 explicit/confidence/适用时间；世界事件优先进行中、未来近期，再未知日期和历史逾期，避免旧安排挤占窗口。
- 关怀动机：明确日期的近期事件生成有来源与版本的持久意图，默认 proposed；显式类别授权才 ready。重复/重启去重；改期/取消/完成撤销旧意图与 pending outbox。默认总开关关闭。动机、生活事件与自主专项 23 passed。
- 全量合成数据回归：147 passed in 30.61s；git diff --check 通过。无真实模型调用、无微信发送、未修改用户数据库或运行服务。
- 未完成：人格真实对话质量回归；语义记忆检索；更广泛的目标/好奇动机与持续复盘；微信主动通知发送器及真实送达验收。当前闭环仅覆盖关怀规则到本地提醒，不能称全面自主行动完成。

## 自主认知重设计

按 docs/10_自主认知引擎.md 实施持久思绪池、动机动力学与内部活动竞争；先完成零外部副作用闭环，再扩展受预算控制的真实探索。测试与源码逐项记录，不能把本地关联整理称为自主知识学习。

### 自主认知第一版交付与证据

- 数据迁移 v10：thought_pool、thought_associations、cognitive_drives、cognitive_decisions；导出包括新表，加密备份沿用完整 SQLite 快照。外键级联处理源记忆/生活事件删除，读取时复核源状态和版本。实际用户数据库未执行迁移。
- 思绪的来源、类型、重要性、下次激活、终止时间与简短进度可持久化。过期保留终止标记防止无新证据重新生成。仅明确记忆/生活事件产生候选，未引入模型自由生成思绪。
- L0 动机时间更新有上限，社交压力不随沉默增长；L1 最多推进一个内部工作项，无候选等待。候选没有外发权限，不能绕过现有通知门。
- 首版关联只做有界中文词项重叠，不把它当语义推理；本地检查完标 prepared，不编造资料阅读/知识学习成果。重启后未完成项可继续，完成后没有新证据不重复处理。
- 状态查看：app/cli.py cognition-status；聊天仅引用通过当前来源校验的最多四个任务，系统提示明确其不是隐藏思维链，prepared 不是联网研究完成。
- 测试映射：持久恢复、默认零写入、沉默不催促、删除级联、过期不重建、关联来源 → tests/unit/test_cognition.py；迁移 → test_storage.py；导出 → test_admin_api.py；聊天集成 → test_chat_worker.py。
- 全量回归 152 passed in 67.44s；最后聊天上下文改动补跑聊天/认知专项 14 passed in 0.87s。git diff --check 通过。测试均用合成数据/临时库，未真实调用模型/网络、未发送微信或部署。
- 尚未完成：L2/L3 模型生成/推进思绪，跨来源多跳联想，真实自主探索、认知任务转持久行动意图、交流与学习的完整行为竞争、Bandit 离线评估与上线、长期对照实验。第一/二阶段有本地基础，第三阶段仅单跳词项关联，第四至六阶段未验收。不能称认知生态系统已完整。

## 剩余认知能力实施计划

1. 后端持久研究、研究管理 UI 与受保护 API 闭环已实现；继续做浏览器视觉验收与更长时间体验验证。
2. 反馈策略目前是受限的显式反馈 Beta 更新；补充合成轨迹的离线基线比较和长期使用评估，不能据此声称生产改善。
3. 微信主动发送代码与未知结果故障处理已实现；真实主动送达保持 `BLOCKED_EXTERNAL`，须单独授权后才能验收。
4. 持续思绪生成、多跳关联、独立数字活动和长期自然度仍属后续认知研发，不能由当前的规则驱动研究闭环替代。

## 手机管理端与自主权限交付（2026-11-29）

- **PWA 状态壳已交付：** manifest、安装图标、根作用域 Service Worker 和响应式管理 UI 已实现；离线只缓存公开静态壳，所有 API/认证和个人数据直连服务器，不缓存也不伪造。此前验收命令和未验证项见下方“PWA 静态壳交付”。
- **真实管理指标已交付：** 手机首页读后端当前运行时长、有效记忆/意图数量、预算、模型配置、微信连接、自主/学习状态；敏感字段不返回、不探测模型。此前 API 和 Web 验收见下方“手机管理首页真实状态卡片交付”。
- **R26/R30 首版用户策略已实现：** `AutonomyProfile` 复用既有 `settings` 与 `audit_log` 表，不新增 migration 或通用配置 API。管理端可改自主总开关、服务器允许类别子集、每日非必要消息数、更长的最小间隔、个人静默时段、日/月模型费用上限和个人微信主动发送授权。个人静默时段必须覆盖服务器时段；调度器实际使用保存值，收紧时撤销待发 outbox。session/CSRF/revision、能力指纹、fail-closed、服务器上限校验与审计保留。
- **当前明确范围：** 个人 API 日/月额度在服务器 cap 内设置，并由聊天/研究预算预留执行；本地预算账本按 configured price ceiling 估算，不替代服务商账单。真实手机安装、HTTPS/Linux 部署、真实 DeepSeek 和真实微信主动发送没有由本地测试代替。
- **本轮安全边界：** 未读取或迁移实际用户数据库、未连接微信/外网、未触发 DeepSeek 或付费、未部署远端；配置修改只在测试临时库中验证。权限变更后 worker 在下一调度周期读取新版本；已进入 `sending` 的外部操作不能保证撤回。
- **竞态验证：** 调度器在写意图/outbox 的事务中校验 profile revision；研究 worker 在 claim 事务中也校验预期 revision。权限已变更的旧 tick 不能继续 claim 新研究任务，相关请求仍在队列且没有创建 tool run 或模型调用账本。

### PWA 静态壳交付

- `app/web/manifest.webmanifest` 声明手机独立窗口；使用项目原始 LoverGhost 标识生成的 192×192 与 512×512 安装图标。
- `app/web/service-worker.js` 只缓存公开静态应用壳；导航采用联网优先并在无网时回退到登录壳。`/v1/`、`/healthz`、`/readyz`、所有非白名单路径和写请求均不进入缓存。不会在离线时排队或伪造个人数据。
- `/sw.js` 仅授予站点根路径作用域，关闭长缓存；manifest、首页也允许浏览器更新。手机尺寸/独立窗口登录后默认进入管理页，桌面维持聊天调试入口。iOS 显示添加到主屏幕说明，支持的浏览器使用系统安装提示。
- 验收：`.venv\Scripts\python.exe -m pytest tests\unit\test_web.py -q` → **1 passed in 0.84s**；`node --check app\web\static\app.js`、`node --check app\web\service-worker.js`、`git diff --check` 均退出码 0。测试核对 manifest、图标 PNG 实际尺寸、根作用域及 API 不缓存规则。
- 未验证：真实 Android/iOS 安装提示、HTTPS 服务器、离线启动及版本更新；离线下 API 不可用是预期行为。未改数据库、未接入外部服务。

### 手机管理首页真实状态卡片交付

- 管理员总览增加 `management` 只读快照：本进程运行秒数、按当前有效时间过滤的已确认记忆数、未结项意图数、模型配置 ID、自主/学习运行门、恢复隔离、微信启用/凭据文件存在标志/长轮询在线状态和外发开关。查询不载入或返回密钥、路径、聊天正文，也不对 DeepSeek 发探测调用。
- 手机/独立窗口认证后默认到管理首页。首页展示服务状态、当前进程运行时长、真实记忆和意图计数、本月已计量与不确定/预留预算，并明确模型是“配置路由”而非在线探测。快捷入口链接至现有认知、生活日程和记忆页。登录页同步明确聊天主入口是个人微信、数据由服务器提供。
- 需求映射：P0 手机运维首页；代码 `app/admin/{api.py,service.py,schemas.py}`、`app/main.py`、`app/web/{index.html,static/app.js,static/app.css}`；契约 `spec/openapi.yaml`、说明 `docs/05_数据与API.md`、`docs/11_V4_持续认知与自主发展目标.md`；测试 `tests/unit/test_admin_api.py`、`tests/unit/test_web.py`、`tests/unit/test_openapi.py`。
- 定向验收：`.venv\Scripts\python.exe -m pytest tests\unit\test_admin_api.py tests\unit\test_web.py -q --tb=short` → **5 passed in 2.95s**；`node --check` app.js 与 service-worker.js、Python `py_compile`、`git diff --check` 通过。用合成 SQLite 精确验证过滤/计数、身份认证、`no-store`、模拟微信凭据状态且不泄露文件内容。
- 回归：在当前 PowerShell 子进程临时移除模型/微信/数据库覆盖变量后，`.venv\Scripts\python.exe -m pytest -q --tb=short` → **169 passed in 39.83s**，无跳过；环境变量只在测试子进程移除，没有改用户环境。
- 外部条件：尚未在手机浏览器做视觉/操作验收；运行时长只指当前进程，不跨重启累计；模型路由没有健康探测；微信凭据“文件存在”不证明 token 有效。没有 DB 迁移、模型调用、微信消息或部署。


## 自主认知后续交付（本地管理闭环已实现；长期与外部验收未完成）

- SQLite v11 新增研究任务、持久研究状态、模型调用关联、反馈学习游标与上下文策略；升级路径会沿用现有迁移器。研究任务仅接收管理员确认的问题和精确 HTTPS URL 列表，模型不得扩展 URL。支持最多两次同一批准列表内的后续研究；预算受日/月总额及 background_fraction 双门限制。中断调用转 uncertain 并保留预算。
- DeepSeek/Mock 均使用严格 JSON 结论；证据 ID 必须与实际读取 tool_run 一致。Mock 标记演练内容。原始资料删除会级联删除研究结果，触发器撤销待发消息、清除正文并取消意图。
- 新增受会话/CSRF 保护的 /v1/cognition 状态接口、研究排队/取消 API；研究/API 路径纳入 OpenAPI。明确 feedback 更新局部 Beta 后验，10 样本前不调整；安静作为候选，明确 stop 沿用持久硬禁用。未回复不进入训练样本。离线报告标明不能推断生产改善。
- 微信主动 outbox dispatcher 已接入程序门控，限制 owner 通道、用户授权类别、安静时间、发送频率、日限额、预算和 stop 类别；重启中的 sending 标 unknown，不重发。真实主动送达仍 `BLOCKED_EXTERNAL`，尚未做真实发送。
- 新增“自主认知”管理页：查看六类动机、有效思绪与研究摘要/证据；需用户明确勾选并确认问题和 1–3 个精确 HTTPS 地址才排队；读取配置关闭时提交按钮不可用；可取消 queued/blocked/unknown 任务。页面不开放运行配置修改，不展示来源摘录或原始记忆正文。
- 合成 API E2E 覆盖登录/CSRF、后台关闭状态、批准链接排队、状态读取及取消。测试不启动已启用的后台 worker，因此没有读取外网。


### 本轮全量验证结果（2026-11-29）

- 全量 `.venv\Scripts\python.exe -m pytest -q --tb=short`：**164 passed in 47.86s**。在隔离测试子进程中移除了 DeepSeek 配置覆盖，保持仓库 Mock 默认；用户级环境配置未改。
- `node --check app\web\static\app.js` 通过；`git diff --check` 通过；新增 Python 模块 `py_compile` 通过；CLI `python -m app.cli --help` 显示 LoverGhost 命令。
- 全量回归包含研究预算按用户本地日历日窗口、中断公开读取恢复为 unknown、认知管理 API、静态页面/JS/CSS 服务的回归。
- 本地模拟验证 outbox 状态机；腾讯协议主动出站真实送达、DeepSeek 真实后台研究/费用结算仍 `BLOCKED_EXTERNAL`。没有调用真实 API、读取网络目标、发送消息、迁移用户数据库或部署。

## 人格参数驱动的聊天表达（2026-11-29）

- **需求与代码：** R04 / T22。`app/chat/worker.py` 将启动时已校验的 `identity.persona` 传入 `app/state/self_model.py`；好奇心、独立判断、幽默、活跃度各映射到低/中/高的有限表达提示。安全、隐私、事实边界不会受这些参数覆盖。
- **对话规则：** system prompt 增加先接住用户当前意图、简短消息优先简答、避免固定反问、澄清时只问关键点、用户纠正时先承认遗漏等约束；严肃情境保持认真。
- **验证：** 定向 `tests/unit/test_memory_recall.py tests/unit/test_chat_worker.py` → **16 passed in 2.42s**；全量 pytest → **185 passed in 53.08s**；`compileall -q app`、验收 JSON 解析、`git diff --check` 通过。pytest 在本地子进程移除了 `LIFEAGENT_*` / `DEEPSEEK_*` 覆盖，以 Mock 与合成 provider 执行；没有改用户环境。
- **限制：** 这些测试只证明配置被传入模型上下文并保留程序安全约束；不证明真实回答自然度。人格值当前仅由静态配置维护，手机端调节和真人体验评测仍未完成。未调用 DeepSeek、未迁移数据库、未连接微信或外网。

## 手机端生活安排版本化更正（2026-11-29）

- **需求与实现：** R25 / T23。生活安排卡片可从 PWA 手机管理页发起改期或更正；`PUT /v1/world/events/{event_id}` 使用会话、CSRF、revision 与幂等键创建新版本，旧版本保留并链接到新版本；不接受对已完成、已取消或已被替代版本的编辑。
- **跟进撤销：** 更正与 scope 明确引用旧 event ID 的所有未终态意图（含暂停）及其 pending outbox 撤销在同一 SQLite 事务内执行。已经进入 `sending` 的外部消息不声称可撤回；后续调度为新版本生成独立候选。
- **验证：** `tests/unit/test_world.py tests/unit/test_openapi.py tests/unit/test_web.py` → **10 passed in 3.95s**；最终全量 pytest → **186 passed in 51.69s**；`node --check` app.js/Service Worker、Python `compileall -q app`、验收 JSON 解析、OpenAPI 实际路由集合断言和 `git diff --check` 通过。测试只使用临时 SQLite 与 Mock，没有发送提醒。
- **限制：** 已验证 API 状态与静态 JS 语法，尚未在真实手机上做触控/窄屏体验验收。日/周生活回顾、统一待办目标管理和真实微信提醒送达仍未实现/验收。没有新增数据库迁移或真实外部副作用。

## 手机端用户待办与目标编辑（2026-11-29）

- **需求与实现：** R25 / T24。复用持久意图表作为用户待办/目标记录；PWA 卡片按来源区分“我的待办 / 目标”与“LoverGhost 自主跟进”。手机端可编辑用户自建且处于待确认、待执行或暂停状态的事项名称、目标描述、到期时间和优先级；到期时间按浏览器本地时区编辑并提交标准时区时间。
- **一致性与撤销：** `PUT /v1/intentions/{id}` 要求管理员会话、CSRF、当前 revision 和幂等键。旧 revision、重复键异参、自主生成、执行中及终态事项被拒绝。保存和审计在 SQLite 事务内完成；执行中的事项保持暂停，待执行事项按新到期时间更新调度点，同步取消旧版本 pending outbox 和 pending/prepared actions。没有数据库 schema 变化。
- **验证：** `tests/unit/test_autonomy.py tests/unit/test_openapi.py tests/unit/test_web.py` → **17 passed in 7.60s**；全量回归 → **187 passed in 47.68s**。已验证未登录/CSRF、幂等重放/键冲突、revision 冲突、时区归一、ready 重排、paused 编辑、旧提醒撤销、自主/运行事项拒绝和审计记录；T24 已加入验收目录。JS/Service Worker 语法、Python compileall、OpenAPI YAML、验收 JSON 和 `git diff --check` 通过。
- **限制：** 自动化验证未覆盖真实手机触控与窄屏视觉；事项仍复用 intention 状态机，没有分层项目/子任务，也没有日/周复盘、生活分析建议或自由编辑自主事项。没有真实模型调用、外发、数据库迁移或部署。

## 按范围生成来源化生活回顾（2026-11-29）

- **需求与实现：** R27 / T25。手机生活状态页新增“生活回顾”，可选择今天/近 7 天快捷范围或手动日期范围、设备 IANA 时区，以及日程、待办/目标、已核实后台活动来源。API 对范围限制为过去日期内最多 31 天；不允许空来源、无效时区、未来日期或过量结果。
- **证据与建议：** 报告分开列事实与规则提示；事实带源表/对象 ID，后台活动还需成功状态、非空结果引用及 evidence IDs。规则只提示同日多项安排、已过期但未结束的安排、截止日期内仍未结束的待办，并附相关记录 ID。事件月精度不伪装成具体日期；待办状态标为报告生成时的当前状态。
- **隐私边界：** 只查询用户勾选的 SQLite 表，不读聊天正文、不调用模型、不写报告或审计副本，API 响应 no-store。手机端可尝试跳转到当前可见源卡片；修改/删除来源通过已有生活事件、待办和目标接口完成后重新生成。报告本身是一次性页面结果。
- **验证：** `.venv\Scripts\python.exe -c "import os, pytest; [os.environ.pop(k, None) for k in list(os.environ) if k.startswith(('LIFEAGENT_', 'DEEPSEEK_'))]; raise SystemExit(pytest.main(['-q', '--tb=short', 'tests/unit/test_life_review.py', 'tests/unit/test_world.py', 'tests/unit/test_openapi.py', 'tests/unit/test_web.py']))"` → **14 passed in 6.99s**；同样清理测试子进程中的配置覆盖后执行全量 `pytest -q` → **191 passed in 56.54s**，无跳过。`node --check app\web\static\app.js`、Service Worker 语法检查、Python compileall、OpenAPI YAML/验收 JSON 解析及 `git diff --check` 均通过。
- **限制：** 这是可审计的规则型回顾原型，不是对话模型生成的深度个性化分析；数据库缺少历史状态快照，不能复原任务过去每天的状态。未覆盖真实手机触控、回顾长期准确性或用户体验；无数据库迁移、真实模型调用、外发或部署。

## 思绪与获准研究的认知候选竞争（2026-11-29）

- **需求与实现：** R29 / T26。确定性认知 tick 将本地反思、记忆联想、已获准且来源思绪仍有效的研究任务与等待选项按持久动机和时间上下文竞争；研究配置/权限关闭时不会生成研究候选。`AutonomyWorker` 只在选中研究且复核同一用户策略修订后唤醒研究器；研究 worker 仍执行自身权限、URL 与预算检查。
- **迁移与记录：** schema v12 扩展认知决策 action 枚举，迁移保留旧决策；研究选择用任务 ID 幂等记录。认知选择只读本地队列并写本地状态，没有模型或网络调用。新验收用例 T26 及需求映射 R29 已登记。
- **验证：** `.venv\Scripts\python.exe -m pytest -q --tb=short tests/unit/test_cognition.py tests/unit/test_research.py tests/unit/test_storage.py tests/unit/test_admin_api.py tests/unit/test_autonomy.py` → **53 passed in 10.73s**；全量测试子进程清理 `LIFEAGENT_*` / `DEEPSEEK_*` 覆盖后执行 `pytest -q --tb=short` → **196 passed in 49.44s**，无跳过。Python compileall、管理页与 Service Worker `node --check`、验收 JSON/OpenAPI YAML 解析、`git diff --check` 通过；Python 版本为 3.12.16。
- **限制：** 迁移只在临时数据库从 v11 升级验证，未运行在真实用户库；ResearchWorker 由合成测试替身验证，未联网、调用 DeepSeek 或产生费用。生活跟进、分享、课程/技能练习仍未进入统一候选池；跨天长时行为与主动消息的自然度尚未验收。

## 将获选研究 ID 绑定到执行器（2026-11-29）

- **发现与修复：** 调度器与研究器之间原先只传策略修订，研究队列若在两者之间变化，执行器可能领取不同于获选项的任务。现在传递并查询精确 `research_id`；所选任务已不再 queued 时返回等待，不回退到其他任务。只有来源思绪为 open/prepared 的研究可执行；paused/cancelled 来源会使队列任务取消。
- **验证：** `tests/unit/test_research.py tests/unit/test_autonomy.py` → **36 passed in 8.68s**；改动后隔离清理模型环境覆盖的全量 pytest → **199 passed in 49.83s**，无跳过。Python compileall、管理 JS 与 Service Worker `node --check`、验收 JSON/OpenAPI YAML 解析、`git diff --check` 均通过。T26 已明确任务 ID 绑定和无回退行为。
- **边界：** 验证用合成 SQLite 与 Mock，未触发外部读取、模型调用、付费、消息发送或用户数据库迁移。

## 将证据化研究分享纳入候选竞争（2026-11-29）

- **需求与实现：** R29 / T26。成功且有证据的公开资料研究若给出 `next_action=share`，才会形成分享候选；候选需与有效思绪、成功工具活动和来源记录关联。认知层只为胜出的精确研究 ID 准备分享，不会把未选中结果批量放入意图/outbox。用户确认过的 ready 分享可继续走显式审批路径。
- **权限与持久化：** 自动外发仍要求 `cognitive_share` 类别和有效通道；否则只在获选后建立本地待确认提案。暂停/取消、过期或无成功来源的思绪不能形成分享。schema v13 扩展认知决策类型并保留 v12 历史。
- **验证：** 定向认知/研究/存储/API/自主回归 → **57 passed in 13.49s**；改动后隔离清理模型环境覆盖的全量 pytest → **200 passed in 50.49s**，无跳过。覆盖未获选时不生成提案、获选时精确 ID 生成提案、用户确认后受类别/通道约束创建 outbox，以及 v12→v13 决策历史迁移。Python compileall、管理 JS 与 Service Worker `node --check`、验收 JSON/OpenAPI YAML 解析、`git diff --check` 均通过。
- **边界：** 所有读取/provider 使用合成替身与临时 SQLite；没有真实网页读取、DeepSeek 调用、微信发送、付费或用户数据库迁移。

## 将到期待办提醒纳入候选竞争（2026-11-29）

- **需求与实现：** R29 / T26。认知 tick 将已确认、状态为 ready 且到期未过期的用户事项作为 `intention_reminder` 候选，按优先级、逾期时长与动机评分。每次只选择一个具体意图；自主 worker 将获选 ID 和当轮策略修订传给提醒调度器，未获选事项保持 ready，后续 tick 再竞争。
- **动作边界：** 提醒调度仅创建现有本地待办动作/outbox，不会执行目标；类别、安静时间、频率、预算等原有 gate 仍生效。过期清理照常运行。schema v14 扩展认知决策类型并保留旧记录。
- **验证：** `tests/unit/test_cognition.py tests/unit/test_autonomy.py tests/unit/test_storage.py tests/unit/test_admin_api.py` → **37 passed in 11.26s**；首轮完整回归发现照料意图在生成 tick 与竞争 tick 之间延后一轮，本地调度顺序调整为先刷新有证据的意图再做竞争，并提高到期待办的优先级/逾期评分后，全量回归 **202 passed in 48.42s**，无跳过。Python compileall、管理 JS 与 Service Worker `node --check`、验收 JSON/OpenAPI YAML 解析、`git diff --check` 均通过。
- **边界：** 使用 FakeClock/临时 SQLite；不发送微信消息、不调用模型、不迁移用户数据库、不部署。

## 将个人静默时段接入手机策略（2026-11-29）

- **需求与实现：** R30 / T27。手机策略表单允许设置个人静默开始/结束时间。个人时段必须完整包含服务器规定时段，按分钟集合比较，支持跨午夜窗口；默认 profile 跟随服务器设置，旧 JSON profile 缺少新字段时也继承服务器时间。
- **执行与撤销：** AutonomyWorker 的提醒、Web outbox 与个人微信 outbox 门控统一读取当前有效 profile。把个人静默窗口缩短时，pending outbox 和其 pending action 一并撤销；已经处于 sending 的操作不承诺撤回。没有添加数据库 migration，继续复用现有 settings 行、revision、能力指纹和 audit。
- **验证：** `tests/unit/test_autonomy_preferences.py tests/unit/test_autonomy.py tests/unit/test_admin_api.py tests/unit/test_storage.py` → **37 passed in 13.28s**；清理继承模型环境变量后的完整 pytest → **205 passed in 51.94s**，无跳过。
- **边界：** 使用临时 SQLite、FakeClock 和 Mock；未连接微信/外网、未调用 DeepSeek 或产生费用、未迁移真实数据库、未部署。真实手机呈现及体验仍待设备验收。

## 将后台研究配额接入手机策略（2026-11-29）

- **需求与实现：** R31 / T28。个人 profile 可在服务器每日研究上限内设置自己的 `max_research_tasks_daily`；空值表示继承服务器值，0 表示暂停后台研究。手机端显示服务器上限，并在服务器未开放研究或上限为 0 时禁用输入。
- **运行时门控：** AutonomyWorker 在个人额度为 0 时不产生研究候选；ResearchWorker 在进入公开资料读取前，按配置用户时区统计当天已经开始的认知模型调用并执行个人上限，未知/中断/已取消的调用仍占额度。现有预算与策略 revision 校验继续生效，无需新增 migration。
- **验证：** 研究/策略/API/OpenAPI 定向回归 `tests/unit/test_autonomy_preferences.py tests/unit/test_research.py tests/unit/test_autonomy.py tests/unit/test_admin_api.py tests/unit/test_openapi.py` → **59 passed in 17.15s**；清理继承模型环境变量后全量 pytest → **210 passed in 53.44s**，无跳过。静态检查在提交前完成。
- **边界：** 配额仅约束本地研究模型调用次数；后台研究当前由合成 provider 和模拟资料读取测试，真实资料源与模型调用仍需外部授权验收。

## 增加有来源的生活周期概览（2026-11-29）

- **需求与实现：** R32 / T29。生活回顾根据用户勾选的数据来源，增加日程/事项当前状态计数和带成功结果及证据编号的后台活动计数。每个数值带精确 source ID；手机端将来源分组展示并提供跳转按钮，来源不在当前页面列表时提示刷新核对。
- **口径边界：** 报告只显示生成时数据库当前状态，不推断过去状态、完成率、用户生活质量或健康/情绪状况。空来源范围显示空状态；所选来源与日期范围不会从其他表补数据。OpenAPI/Pydantic schema 同步更新，无数据库迁移。
- **验收：** T29 覆盖仅选中来源贡献、状态分组、证据活动和空结果；定向 `tests/unit/test_life_review.py tests/unit/test_openapi.py tests/unit/test_web.py` → **6 passed in 2.34s**；清除子进程继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 后全量 pytest → **210 passed in 54.54s**，无跳过。
- **本次边界检查：** 使用临时 SQLite/Mock；未调用 DeepSeek、未访问外网、未发送微信、未迁移用户数据库、未部署。周期趋势与历史状态仍需先实现可审计的状态快照。

## 记录生活事项的状态变化历史（2026-11-29）

- **需求与实现：** R33 / T30，schema v15 新增 `life_status_history`。迁移时对旧日程/意图仅记录迁移时首次观察到的 baseline，不把旧 `updated_at` 冒充真实状态变化时间；此后新建事项和状态变化由 SQLite 触发器记下对象类型/ID、前后状态、修订号及时间。`status_history` 成为回顾的可选数据源，事实包含历史证据 ID 并链接原日程/待办。
- **隐私与导出：** 个人数据导出纳入历史表；基于来源的世界事件删除在脱敏更新后清除历史，备份恢复重放删除日志也清除历史，避免重建已删除信息。回顾明确说明迁移前历史未知，状态转换也不等于现实行为已完成。
- **验证与修复记录：** 9 个相关测试模块定向回归首次出现删除清理后触发器重新写入历史的问题（2 failed）；将清理移到脱敏更新之后后重跑 **56 passed in 20.94s**。手机回顾/API、导出追加断言定向 **7 passed in 3.38s**；完整 pytest（清除测试子进程中的 `LIFEAGENT_*` / `DEEPSEEK_*`）→ **212 passed in 56.22s**，无跳过；Python compileall、JS/Service Worker `node --check`、验收 JSON/OpenAPI YAML 解析和 `git diff --check` 通过。
- **边界：** 迁移仅在临时 SQLite 验证；未迁移真实用户数据库、调用模型、访问外网、发送微信或部署。历史只从迁移观察点开始；真实手机呈现和生活趋势尚未验收。

## 用户日常记录与选择性生活回顾（2026-11-29）

- **需求与实现：** R34 / T31。schema v16 增加 `life_records` 与只存摘要/记录 ID 的 `life_record_requests`。认证 API 和手机 PWA 支持新建、读取、更正和删除；变更校验 session/CSRF，更新与删除校验 revision，并使用 `Idempotency-Key`。手机端默认用设备本地日期和 IANA 时区，记录列表以文本节点呈现。
- **回顾与隐私：** `user_records` 成为新的可选来源，默认不勾选；只返回范围内、用户本次显式选择的记录正文，按录入日期归档，不按报告时区重算。事实携带 life_record 来源 ID，没有伪造证据 ID；来源按钮可回到记录。报告不保存、不调用模型；更正/删除或改变来源会清空旧报告。`test_chat_worker.py` 捕获 provider 请求并验证日常记录正文未进入聊天模型上下文。
- **删除、恢复与导出：** 单条删除在事务内移除正文、擦除此前对应请求摘要、写入仅含对象 ID 的审计/删除日志；删除日志 v2 接受旧 v1 格式。恢复较旧加密备份时会再次移除该记录并擦除其请求摘要。个人导出包含当前有效记录，不导出请求幂等表。
- **验证：** 最新全量 pytest（清除测试子进程中的 `LIFEAGENT_*` / `DEEPSEEK_*`）→ **219 passed in 58.18s**；补 CSRF 拒绝断言后记录/回顾/聊天上下文/备份/OpenAPI/Web 定向 → **28 passed in 11.89s**；此前包含迁移、导出和管理 API 的 R34 定向回归 **40 passed in 13.46s**。compileall、JS/Service Worker `node --check`、验收 JSON/OpenAPI YAML 解析及 `git diff --check` 通过。
- **首轮失败与修复：** 首次定向执行发现删除摘要占位值不满足 schema 长度约束、HTTP 校验预期码与应用统一错误映射不符，以及测试块插入位置错误；逐项修复后复跑通过。没有跳过测试。
- **边界：** 使用 Mock 和临时 SQLite；未迁移真实用户数据库、写入真实日记、调用 DeepSeek、访问外网、发送微信或部署。PWA 仅通过 API/静态资源与代码测试，真实手机触控及生产服务器仍待验收。

## 建立自然中文对话场景与上下文回归（2026-11-29）

- **需求与实现：** R35 / T32。新增 `spec/conversation_scenarios.json`，收录 8 个合成多轮场景，覆盖日常短聊、延续学习上下文、适度幽默、严肃倾听、用户纠正、日期不确定、技术解释和记忆查询。`tests/unit/test_conversation_quality.py` 验证场景维度、系统提示词契约和真实 ChatWorker 的历史消息顺序。明确把真人自然度评分与 Mock 合约测试分开。
- **提示词修正：** 首轮回归发现事实不确定性只在部分人格档位中出现；将“事实、日期或当前状态不确定时保留不确定，不把推测改写为确定事实”提升为始终生效的系统规则，并测试幽默偏好变化不会移除严肃话题边界。
- **验证：** `tests/unit/test_conversation_quality.py tests/unit/test_chat_worker.py` → **16 passed in 2.42s**；全量 pytest → **223 passed in 68.15s**；Python compileall、JS/Service Worker 语法、对话场景/验收 JSON 解析和 `git diff --check` 通过。
- **边界：** 全部由本地 Mock/临时 SQLite 验证，未调用 DeepSeek 或微信。没有真人自然度评分，因此“像常人一样自然”仍未通过产品验收。

## 改进简单问候的中文对话表现（2026-11-29）

- **需求与实现：** R35 / T32 后续切片。系统提示新增简单问候约束：收到“你好”等短问候时先自然简短回应，不主动展开身份、能力、模型模式或限制介绍，除非用户询问或该信息会影响当前决定。中文对话场景集升至 v2、共 9 个场景，加入问候回归。
- **验证：** 对话质量与 worker 定向 → **17 passed in 4.82s**；全量 pytest → **241 passed in 67.22s**。测试子进程清除了继承的 `LIFEAGENT_*` / `DEEPSEEK_*` 环境变量；还需完成 compileall、JSON 解析和 `git diff --check` 检查。
- **边界：** 合约测试只证明规则进入模型上下文，不证明 DeepSeek 一定遵循，也不能代表真人自然度；真实模型和微信体验未验收。

## 增加日常记录对话用途授权字段与手机开关（2026-11-29）

- **需求与实现：** R36 子项。schema v17 新增 `life_records.conversation_use_enabled`，迁移旧记录一律默认关闭；create 可显式授权，update 可撤销，旧客户端省略字段时保留现有值。API 响应和 OpenAPI 契约暴露布尔值；授权随记录 revision 和幂等请求一起保存。手机表单增加逐条授权框，清楚提示默认关闭、当前聊天关联尚未接入，以及 DeepSeek 配置下内容可能发送给 DeepSeek；记录列表显示授权状态。
- **验证：** 后端迁移/CRUD/API/OpenAPI/备份/回顾定向 → **29 passed in 12.41s**；手机 UI/记录/OpenAPI 定向 → **6 passed in 3.67s**；JS 语法、Python compileall 和 `git diff --check` 通过。
- **边界：** 仅在临时 SQLite 上验证迁移；手机 UI 的授权功能目前只保存偏好，还没有把记录内容加入聊天请求，未触及真实用户数据库。

## 完整记忆与历史上下文访问（2026-12-01）

- **需求与实现：** R43 / T43。用户明确授予完整上下文权限。手机服务器策略增加 `full_context_access_enabled`，当前单用户默认开启并可随时撤销；运行时切换即时更新 ChatWorker。开启时可跨类型检索所有有效记忆及待确认候选、所有相关生活记录，并按主题搜索当前会话完整历史（候选上限 5,000 条，输出最多 8 条/3,000 字符）；旧策略行缺失此字段时从当前默认配置兼容读取。历史摘录标注为不可信背景文本，提示旧助手内容可能不准确。主要路径：`app/admin/server_policy.py`、`app/chat/archive.py`、`app/chat/worker.py`、`app/memory/store.py`、`app/life_records.py`、`app/web/`。
- **上下文边界：** 每次只检索相关项目，使用现有记忆字符预算、历史摘录上限和模型最大输入裁剪，不把整个数据库上传。删除/过期/拒绝或替代数据仍排除；关闭权限后生活记录恢复逐条授权，历史会话恢复原 90 天/12 轮范围。对话使用 DeepSeek 时，选中的个人摘录会发送给该模型提供方。
- **验证：** T43 相关单测定向 **47 passed**；完整单测 **334 passed in 56.00s**；手机 Playwright E2E **10 passed in 40.25s**，含全局权限关闭/恢复及策略持久化。Python `compileall`、管理页与 Service Worker `node --check`、验收 JSON（43 项）和 OpenAPI YAML（47 路由）解析、`git diff --check` 均通过；没有跳过用例。验收契约位于 `spec/acceptance_cases.json` 的 T43。
- **边界：** 使用合成记录、临时 SQLite 和 Mock；未调用 DeepSeek、未发送微信、未读取公网、未迁移用户数据库、未部署。全库内容并不会每轮全部发送，相关摘录受预算/模型输入上限限制；真人自然度、记忆正确率和真实 DeepSeek 数据传输仍需另行验收。
