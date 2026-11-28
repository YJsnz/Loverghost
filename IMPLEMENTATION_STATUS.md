# LifeAgent 实施状态与行动计划

评估日期：2026-11-28
范围：仓库文档、接口/事件/数据库契约、验收样例及当前本机环境。阶段状态只依据本机代码、可复现测试和记录的浏览器流程更新；外部能力单独标为 `BLOCKED_EXTERNAL`。

## 当前结论

- **产品规范：已形成可用基线。** 单用户、中文优先、默认 Mock/无外发、SQLite 持久化、分阶段验收和明确的安全边界都已写入文档。
- **工程实现：M0–M3 本地阶段门通过；M4 下一阶段。** M3 包含持久意图状态机、显式确认、FakeClock 本地调度、默认关闭与类别授权、静默/频率/预算/到期策略门、本地 Web 通知、停止反馈硬禁用和 Beta 评分适应。它不执行用户目标，也没有真实外发。
- **阶段：** CPython 3.12.16 虚拟环境与锁依赖已建立。M3 完整回归为 77 passed、无跳过；M3 浏览器合成账户流程验证创建并确认到期意图、收到本地通知、停止同类通知以及反馈持久化。浏览器控制台无错误。
- **验证范围：** M2 浏览器流程验证登录、读取自我限制、保存具体日期/月份安排，以及“计划中→进行中→已完成”；M3 流程覆盖意图确认、到期本地提醒及 stop 反馈。双步删除和来源/更正事件清理通过临时 SQLite 自动化测试验证。
- **外部能力：BLOCKED_EXTERNAL。** DeepSeek 实际模型/价格/结构化输出能力、NanoBot 版本/许可/通道能力、微信或其他真实渠道的入站/主动出站与合规性，规范均注明尚未核实。后续可先做官方资料与接口能力核查，任何真实付费调用、真实发送或部署仍需单独授权。

## 规范质量评估

### 优点

1. 安全边界能落到系统结构：默认拒绝、预算预留、动作审批、Outbox、租约、幂等、审计、删除依赖和 Mock 优先都有明确要求。
2. 阶段划分合理：先做 Web/Mock 的最小闭环，再做记忆和自主行为，之后才进入公开资料、学习技能、备份和长期运行验收。
3. 不把模型输出当执行证据；拒绝伪造已读、已发、已完成状态，并把外部调用未知结果作为单独状态处理。
4. 数据契约已有 SQL、事件 JSON Schema、OpenAPI 路径基线及 T01–T20 验收场景，可作为后续追踪起点。

### 开工前应收敛的缺口

1. **认证契约不完整：** 需求要求登录、单用户鉴权和安全会话，但 OpenAPI 没有初始化管理员、登录、登出/会话刷新接口；CSRF 和 cookie 行为也没有可执行契约。M1 应先明确本地初始化流程、认证状态和恢复方式，并补验收样例。
2. **删除链有数据残留风险：** 入站正文同时可能存在于 `messages.content` 和 `events.payload_json`；`source_event_id` 删除时会置空，通用 `dependencies` 又没有外键约束。删除预览/确认必须定义原消息、事件 payload、派生数据、缓存和备份删除清单，并用重启和备份恢复测试验证无重新提取路径。
3. **API 仍是路径草案：** 多数响应 schema 仅为 `additionalProperties: true`，缺少登录端点和 OpenAPI/实际 Pydantic 模型一致性要求的具体对照规则。保留草案属性可以，但进入 M1 前应固定消息状态、错误体、分页、认证和幂等响应契约。
4. **验收覆盖不足：** 现有 T01–T20 覆盖了预算并发、冲突记忆、主动消息门控、未知出站和技能审批等关键点，但没有单独覆盖登录/CSRF/越权、中文检索质量、记忆更正与删除完整依赖、默认零外部副作用、API 合同一致性、认证恢复、日志脱敏等。补齐后再为每个 R 编号绑定代码路径和测试 ID。
5. **少量字段仍需实现决策：** API `Idempotency-Key` 与持久去重键的映射、消息事件正文保留/删除、记忆删除抑制标记的格式/保留期、预算跨日/月和不确定费用的结算顺序，都要在 M0/M1 记录 ADR 或明确到契约中。
6. **目标与实测需隔离：** 资源、延迟、记忆准确率、费用、72 小时稳定性是目标，不是现状；需报告样本、机器、运行时和失败项，不能从模拟结果推断真实渠道或长期体验。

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
| R14 | T12 | 网页指令隔离有涉及；授权来源、来源证据及只读访问失败需补测 |
| R15 | T14 | 有连续失败暂停；能力评估/课程选择及经验删除需补测 |
| R16 | T13 | 未批准不得执行有覆盖；独立评估门槛/回滚需补测 |
| R17 | T14 | 有学习重试上限；每日任务/调用预算限额需补测 |
| R18 | T09 | 静默不生成反馈；按类别/时段统计 Beta 反馈，10 条后最多 ±0.1 调整；stop 硬禁用，已有本地测试 |
| R19 | T16（间接） | 没有管理中心端到端验收，需新增 |
| R20 | T15（部分） | SSRF 场景有覆盖；日程/GitHub/搜索的真实证据和授权需分开验收 |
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
| M4 数字活动与受控成长 | 只读工具注册表、证据链、SSRF 防护、课程/经验记录、受限 DSL、隔离评估与人工批准 | R14–R17、R20；T12–T15 加工具授权、证据和回滚测试；生成代码仍默认禁用 |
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
- M3 仍有外部限制：没有接入非幂等外部 sender，故 T11 的真实发送后崩溃/未知回执恢复未验证；真实渠道、模型及生产环境继续为 `BLOCKED_EXTERNAL`，不阻止本地 M4 开发。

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
