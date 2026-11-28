# LifeAgent 实施状态与行动计划

评估日期：2026-11-28
范围：仓库文档、接口/事件/数据库契约、验收样例及当前本机环境。阶段状态只依据本机代码、可复现测试和记录的浏览器流程更新；外部能力单独标为 `BLOCKED_EXTERNAL`。

## 当前结论

- **产品规范：已形成可用基线。** 单用户、中文优先、默认 Mock/无外发、SQLite 持久化、分阶段验收和明确的安全边界都已写入文档。
- **工程实现：M0–M4 本地阶段门通过；M5 下一阶段。** M4 补入默认关闭的匿名 HTTPS 公开资料读取、证据/内容哈希与来源删除、预算约束的课程登记、证据化练习记录，以及固定 DSL 技能评估、哈希/范围/有效期绑定审批和版本状态回滚。课程登记不会自动运行模型或工具，技能和生成代码运行仍硬关闭。
- **阶段：** CPython 3.12.16 虚拟环境与锁依赖已建立。M4 完整回归为 94 passed、无跳过；M4 本机浏览器合成账户流程验证创建技能、固定评估 10/10、人工批准、注册激活、保存课程候选，且页面明确显示公开读取和课程登记默认关闭。浏览器控制台无 error/warn。
- **验证范围：** M2 浏览器流程验证登录、读取自我限制、保存具体日期/月份安排，以及“计划中→进行中→已完成”；M3 流程覆盖意图确认、到期本地提醒及 stop 反馈。双步删除和来源/更正事件清理通过临时 SQLite 自动化测试验证。
- **外部能力：BLOCKED_EXTERNAL。** DeepSeek 实际模型/价格/结构化输出能力、NanoBot 版本/许可/通道能力、微信或其他真实渠道的入站/主动出站与合规性，规范均注明尚未核实。后续可先做官方资料与接口能力核查，任何真实付费调用、真实发送或部署仍需单独授权。

## 规范质量评估

### 优点

1. 安全边界能落到系统结构：默认拒绝、预算预留、动作审批、Outbox、租约、幂等、审计、删除依赖和 Mock 优先都有明确要求。
2. 阶段划分合理：先做 Web/Mock 的最小闭环，再做记忆和自主行为，之后才进入公开资料、学习技能、备份和长期运行验收。
3. 不把模型输出当执行证据；拒绝伪造已读、已发、已完成状态，并把外部调用未知结果作为单独状态处理。
4. 数据契约已有 SQL、事件 JSON Schema、OpenAPI 路径基线及 T01–T20 验收场景，可作为后续追踪起点。

### 最初评审缺口及当前状态

1. **认证契约（M1 已落实）：** 初始化/登录/会话/登出、CSRF、Cookie、单管理员约束和 Mock Web 登录闭环已有代码、OpenAPI 路径及自动化测试。M5 仍需补运维状态/readiness 展示。
2. **删除链（M2 已落实核心路径，M5 尚待恢复验证）：** 对话来源、记忆、更正事件和生活事件的预览/确认传播、正文脱敏、索引清除及抑制重提取已有临时 SQLite 测试。备份恢复后重放已确认删除仍未实现，留在 M5。
3. **API 契约（已落实主要端点，仍可加强一致性校验）：** 登录和 M0–M4 路由已有 Pydantic 请求/响应模型、统一错误体、认证/CSRF 和幂等要求；现有 OpenAPI 自动检查主要验证路由、Schema 存在及关键 CSRF 参数，完整 schema 自动比对可在 M5 补强。
4. **验收覆盖（M0–M4 已扩展，长测留 M6）：** 已增加认证/CSRF、记忆删除、时区、意图/策略、反馈、SSRF、技能审批、来源删除和重启持久化测试。30 天记忆固定集、72 小时运行、资源测量与生产条件尚未验证。
5. **持久幂等与费用（本地接口已落实，成长预算仅估算）：** 业务写操作使用幂等键摘要及事务；聊天调用预算有原子预留/结算。M4 课程估算费用只作候选门槛，不代表调用、实际扣费或预算预留。
6. **目标与实测隔离（持续约束）：** 资源、延迟、记忆准确率、费用、72 小时稳定性是目标，不是现状；报告必须给出样本、机器、运行时和失败项，不能从模拟结果推断真实渠道或长期体验。

## 需求到验收追踪（现有样例）

| 需求 | 当前验收样例 | 覆盖评估 |
|---|---|---|
| R01 | T01、T18 | 幂等/长测有涉及；登录、手机界面、历史恢复需补测 |
| R02 | T01、T11、T19 | 外部真实渠道 T19 只能在授权下验；M0 还需 Web 适配器能力测试 |
| R03 | T02 | 缺少 provider schema 拒绝、熔断/Retry-After 边界 |
| R04 | T17 | 有安全规则不被聊天覆盖；人格版本与风格回归需补测 |
| R05 | T06 | 自我快照严格校验；意图只读自持久表；活动须成功结果与 evidence ID；模型上下文不暴露结果引用 |
| R06 | T04、T05、T20 | 中文检索、来源、确认/更正、删除抑制有本地测试；30 天固定集回放留至 M6 |
| R07 | T05、T16 | 本地来源删除覆盖聊天正文、事件 payload、记忆、生活事件及更正链；备份恢复重放留至 M5 |
| R08 | T04、T20 | 日期/月精度、未知日期、事件时区逾期、明确更正与状态更新有测试；30 天轨迹回放留至 M6 |
| R09 | T07 | 有持久意图恢复；状态机非法转移、暂停/取消竞态需补测 |
| R10 | T08–T10、T19 | 静默、未回复、发送前撤销有涉及；默认关闭和频率/预算组合需补测 |
| R11 | T02、T03 | 重试与并发日预算有涉及；月预算、超估熔断、未知费结算需补测 |
| R12 | T11–T13、T15 | 未知发送、注入、技能审批、SSRF 有涉及；API 越权/审批哈希与过期需补测 |
| R13 | T01、T07、T10、T11、T16、T18 | 多个恢复场景有涉及；全状态转移和故障注入覆盖需实现时补齐 |
| R14 | T12 | 默认关闭的匿名 HTTPS 只读读取、HTML 脚本排除、不可信页面文本、来源证据及本地删除已覆盖；未接真实搜索/日程/GitHub provider |
| R15 | T14 | 进步/价值/缺口/预算排序、工具结果证据和连续三次失败暂停已覆盖；不提供自动模型/工具执行 |
| R16 | T13 | 十条固定 DSL 评估、哈希/范围/到期校验、人工批准、激活/回滚和生产运行拒绝已覆盖 |
| R17 | T14 | 每日课程数、当日可用预算、每任务三次练习上限及失败暂停已覆盖；估算金额只作可用性门槛，不是实际费用结算 |
| R18 | T09 | 静默不生成反馈；按类别/时段统计 Beta 反馈，10 条后最多 ±0.1 调整；stop 硬禁用，已有本地测试 |
| R19 | T16（间接） | 没有管理中心端到端验收，需新增 |
| R20 | T15（部分） | DNS 混合私有地址与重定向到 metadata/private 的拒绝已覆盖；真实公网连接、日程/GitHub/搜索 provider 均为 `BLOCKED_EXTERNAL` |
| R21 | T16 | 有删除后恢复；加密备份、导出、恢复演练及隔离切换需补测 |
| R22、R23 | 无 | P2，当前不纳入交付；另立范围与验收 |

## 行动计划与阶段门

阶段按验收推进；前一阶段门通过后继续下一阶段。每阶段形成代码、测试、迁移/文档更新、可复现命令、真实输出和未通过项；前一阶段未通过不得宣称后续完成。

| 阶段 | 行动 | 阶段门 / 需求映射 |
|---|---|---|
| M0 基础 | 提供 Python 3.12；锁定依赖；完成配置校验、SQLite WAL/迁移、FakeClock、MockProvider、Channel 接口和 ADR | 单元测试及临时库迁移 PASS；独立 Uvicorn 的 M1 本机冒烟通过；NanoBot/微信为 `BLOCKED_EXTERNAL` |
| M1 聊天闭环 | 本地管理员初始化与登录；单用户 Web 聊天、事件去重/租约、Mock 模型、结构化校验、预算门控、失败可见 | R01–R04、R11、R13；T01–T03 加认证、CSRF、API 契约及重启测试；44 项本机测试和浏览器 Mock E2E PASS |
| M2 记忆与生活状态 | 来源明确的候选提取、中文检索、更正、证据化自我状态、生活事件、未知日期、跨时区状态、幂等状态更新和来源删除传播 | R05–R08；T04–T06 本地阶段门；T20 属于 M6 固定集回放 |
| M3 意图与自主策略 | 持久意图状态机、FakeClock 调度、quiet hours、频次/类别权限、预算硬门控、显式反馈与 Beta 适应、投递前复核 | R09–R13、R18；T07–T10 本地阶段门通过；T11 真实非幂等外部发送未知恢复为 `BLOCKED_EXTERNAL` |
| M4 数字活动与受控成长 | 只读工具注册表、证据链、SSRF 防护、课程/经验记录、受限 DSL、隔离评估与人工批准 | **本地阶段门通过**：R14–R17、R20 的本地可验证项；T12–T15 单测/集成通过；生成代码仍默认禁用。真实公网/搜索供应商为 `BLOCKED_EXTERNAL` |
| M5 管理、备份与恢复 | 管理 UI、审计/成本/故障视图、导出、加密备份与恢复脚本、部署/运维文档 | R19、R21；T16 加恢复演练、删除重放和恢复后外发关闭测试 |
| M6 全面验收 | 固定集回放、权限/注入/隐私审计、资源测量、72h soak；仅在获授权后验证真实模型/渠道，分项记录 BLOCKED_EXTERNAL | 全部 P0/P1 与 T01–T20；R22/R23 继续排除。完成 DoD 所有项后才能称完整版本验收 |

## 待验证项

- **本机环境：** 已创建 `.venv`，并通过 `.python-version` 固定 Python 3.12.16；活动克隆为 `D:\Code\loverghost-publish`。原始导入目录 `D:\Code\loverghost` 不执行 `git init`。
- **依赖：** `uv.lock` 已固定 Python 3.12.16 环境的运行与测试依赖；预算时区使用 `tzdata`，避免 Windows 缺少 IANA 时区数据库。
- **SQLite：** 目标 Python/SQLite 构建是否包含 FTS5；中文二元切词方案、WAL 恢复和一致性备份实测。
- **第三方能力：** 官方 DeepSeek 模型 ID、输入/输出价格与结构化输出行为；NanoBot 版本/许可证/入站/主动出站；真实渠道的合规接口、凭据寿命、幂等与消息状态查询。价格未知前禁止真实付费调用。
- **生产部署：** Linux 2GB 内存、TLS/反向代理、权限隔离、供应商额度硬上限、加密备份和真实 72h 运行，必须单独实测；未经授权不部署、不发送。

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
