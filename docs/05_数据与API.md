# 05 数据库与服务 API

## 1. 数据存储
`spec/schema.sql` 为初始 SQLite DDL，使用 WAL、foreign_keys=ON（每连接）、busy_timeout=5000。事务短、单写者协调；SQL 参数绑定。SQLite 日期 TEXT UTC ISO8601 固定精度，ID 使用 UUID，费用用整数微元 CNY（1 CNY=1,000,000），避免浮点累计。JSON 字段由 Pydantic 校验，schema_version 随迁移升级。FTS 由应用更新，与记录同一事务；删除时显式清除索引。生产启用迁移版本表，升级前备份，禁止破坏性自动降级。

## 2. 表职责
| 表 | 职责 |
|---|---|
| events/messages | 原始入站、聊天、去重、处理租约 |
| memories/memory_fts/dependencies | 记忆及来源、检索、派生追踪 |
| state_snapshots/world_events/life_status_history/life_records | 认知状态、生活事件、状态变化与用户日常记录；状态历史从 schema v15 安装观察点开始，旧状态不回填伪历史；日常记录 schema v16 开始写入，schema v17 增加默认关闭的聊天用途授权 |
| intentions/actions/outbox | 持久意图、策略依据、出站发送状态 |
| cognitive_decisions | 认知行为选择及来源思绪/学习任务/意图 ID；schema v19 纳入生活跟进来源，删除源意图时级联清理该决策 |
| public_sources/tool_runs/growth_requests | 只读公开资料摘录、真实结果证据、读取幂等与中断状态 |
| learning_task_attempts/growth_mutation_requests | 有证据的学习尝试、成长写请求幂等 |
| approvals/tool_runs | 操作授权和真实执行结果 |
| model_calls/budget_periods | 费用预留、使用、账单对账 |
| skills/learning_tasks/experiences/feedback | 发展与学习、评估 |
| settings/audit_log/deletion_log | 配置、操作审计、删除抑制 |

## 3. API 约定
`spec/openapi.yaml` 作为 API 契约；本地路由与关键 Schema 通过自动契约检查。除 `/healthz`、`/readyz` 外，管理 API 均需管理员会话；健康端点仅返回状态，不返回密钥、用户内容或内部版本。浏览器使用 HttpOnly Secure SameSite cookie + CSRF token，禁止把 bearer token 存 localStorage。API 客户端支持 bearer。分页 limit 1..100 默认 30，cursor 不透明，按 created_at/id 排序。响应错误统一 `{"error":{"code":"...","message":"...","correlation_id":"..."}}`。变更请求要求 Idempotency-Key（聊天、创建意图、审批/执行）；更新使用 revision 或 If-Match，过期返回 409。删除采用 preview→confirm；预览有范围哈希及短有效期。不可逆操作不得 GET。

## 4. 状态展示
聊天通过 POST 写入并返回 202 event_id，GET messages 轮询或 SSE（后续）返回持久消息；不得把未送达消息当已送达。管理员可查看 actions 决策标签/证据、outbox 状态、学习状态、预算 usage/reserved/uncertain。管理变更需审计，原始敏感内容默认折叠。导出文件必须经鉴权并限制大小；备份不经聊天通道发送。

## 5. 数据保留建议（可配置）
原始聊天默认 90 天；活动/审计 90 天；已确认必要记忆保留直到用户删除或明确失效；备份默认 7 份/7 天。日志不保留内容全文。用户可设置更短周期。删除原消息不应使已授权保留的事实变成无来源假事实：保留无正文的来源标识或同时删除派生记录，按用户选择处理。真实密钥不入数据库普通配置表。

## 6. 当前本地记忆接口
`GET /v1/memories` 支持中文关键词、状态过滤与 1..100 条结果；`POST /v1/memories` 只创建待确认候选；`PATCH /v1/memories/{memory_id}` 依据 revision 确认、拒绝或创建更正版本。删除以记忆对象为根使用 `POST /v1/deletions/preview` → `POST /v1/deletions/confirm`；当前会传播到所选来源消息和关联生活事件，范围预览含记忆、来源事件、消息、生活事件数量、十分钟过期时间与 scope hash；确认用 CSRF 和 `Idempotency-Key`。尚未建立的意图、技能、缓存和备份依赖仍不在当前删除范围内，不能将当前功能描述为全库删除。

## 7. 当前本地自我状态与生活事件接口
`GET /v1/state` 返回严格校验的自我快照、当前非终态意图和近期已核实活动；活动只包含成功工具、完成时间和 evidence ID，不返回工具结果引用。`GET /v1/world/events` 返回事件日期精度、IANA 时区、证据、修订关系及按事件时区推导的 `overdue` 展示标志；月份精度按月末判断。`POST /v1/world/events` 用 CSRF 与 `Idempotency-Key` 创建管理员明确录入的安排，可明确保存未知日期；`PATCH /v1/world/events/{event_id}` 以 revision + 幂等键更新状态并写审计；`PUT` 同路径则版本化更正标题、日期精度或时区，保留旧版本和更正依据，并在同一事务中取消旧版本尚待处理的生活跟进意图及 outbox。重复请求返回同一更正版本，过期 revision 返回冲突。已经进入 sending 的消息无法承诺撤回。聊天只接受有限的明确“记住/更正”日期句式，时间缺失时不补具体时刻。

## 8. 当前本地意图与反馈接口
`GET /v1/intentions` 读取持久意图；`POST /v1/intentions` 创建 `proposed` 意图并要求 CSRF、幂等键；`PUT /v1/intentions/{id}` 允许编辑 `origin=user` 且状态为 `proposed`/`ready`/`paused` 的待办或目标，更新标题、目标、到期时间、有效期和优先级。该接口必须带当前 revision、CSRF 和幂等键；过期 revision 返回 409，重复请求返回原结果。更改时间或内容时，同一事务内撤销该事项尚未发送的提醒及对应 pending/prepared action；暂停事项保持暂停。自主生成、执行中及终态事项拒绝编辑。`POST /v1/intentions/{id}/transition` 通过 revision 执行 start/pause/resume/complete/cancel。complete 仅记录用户明确完成确认，不声称工具执行。启用服务器总开关与个人 profile 中的类别授权后，FakeClock 可验证的 scheduler 在到期时排入 outbox；个人微信 outbox dispatcher 已接入程序，但真实主动推送仍未验收。普通聊天回复已通过原生 iLink 适配器投递，但默认关闭，仅在 `LIFEAGENT_WECHAT_ENABLED=true` 且本地完成扫码后启动。`POST /v1/feedback` 接受对现有 action 的显式 helpful/irrelevant/disturbing/stop 反馈；stop 会持久禁用该类别，并取消尚未发送的同类 outbox。其他显式反馈按类别/用户时段更新持久 Beta 统计，样本达到 10 才以不超过 0.1 的幅度调整分数，静默不产生样本；通知入队和本地投递各自复核阈值。通知策略确定性门拒绝全局关闭、未授权类别、stop 类别、静默时段、超频、过期及未知/不足预算。默认 profile 和主动微信推送均关闭。

## 9. 按范围生成生活回顾
`POST /v1/life-review` 要求管理员会话和 CSRF token。请求明确给出最多 31 天的日期范围、IANA 时区，以及 `world_events`、`intentions`、`verified_activities`、`status_history`、`user_records` 中至少一个数据源。服务只查询勾选的本地表；日常记录正文只有在显式勾选 `user_records` 时才读取。回顾不读取聊天正文、不调用模型、不写报告或审计副本，响应设置 `Cache-Control: no-store`。`status_history` 只显示 schema v15 安装后记录的初始观察点和后续状态变化；既有行以迁移时刻作为 baseline，更早状态明确未知。未来日期、反向范围、无效时区/数据源及过量匹配记录被拒绝。状态变更事实回链到原日程/意图，并暴露历史记录 ID 供核对。删除关联生活事件时同步清理历史，备份恢复重放删除日志时也会清理，个人数据导出包含仍有效的历史记录。

响应把事实和规则性建议分开。每条事实包含来源类型和对象 ID；已核实后台活动与状态历史携带证据编号，用户日常记录本身作为来源，不伪造额外证据。建议附对应生活事件或意图 ID。生活事件按记录自身的日期精度与事件时区解释；周期概览中的状态是生成时的当前状态，另可选择查看 schema v15 以来记录的状态变化。日常记录按用户录入日期归档，不随回顾时区转换。迁移时刻之前的状态未知，状态记录也不能证明现实活动确已完成；当前还没有完整的每日历史状态快照。规则仅提示同日多项安排、过期未结安排和到期未结待办，不能据此推断心理或健康状况。手机端可点击来源跳转到可见记录；更正/删除通过已有源记录维护接口完成，之后重新生成报告。

个人微信配置由 `python -m app.cli weixin-login` 在交互终端中通过二维码完成，并写入本地忽略目录的凭据文件；适配器长轮询仅接受扫码账号 owner 的私聊，使用稳定的 provider event 摘要去重，回复沿用原消息上下文。原始微信账号 ID 和上下文 token 不写入聊天表或日志。iLink 目前由腾讯 OpenClaw 插件协议实现参考，没有独立 Python SDK 保证；真实兼容性需通过本机收发验收。

当记忆删除选择同时删除来源时，预览将列出来源事件、消息、关联生活事件和相关更正版本；确认在同一 SQLite 事务中删除正文、脱敏来源事件并把生活事件改为不含原文/日期/证据的墓碑。只删记忆时，来源对话与独立生活安排保留；删除抑制标记阻止从原对话重新生成该类记忆。每次确认删除另将只含对象 ID 的标记 fsync 到 `<数据库路径>.deletions.jsonl`，来源资料删除也会记录 tool_run ID；该日志可与加密备份中的快照合并，以防较旧备份恢复出已删除内容。备份仅保存在用户指定本地路径；不自动上传或排程。

运维接口包括 `GET /readyz`、`GET /v1/admin/overview`、`GET /v1/admin/audit` 和 `GET /v1/admin/export`。overview 只返回 worker、预算整数、事件/outbox/tool/model 状态计数、迁移版本、恢复隔离标记，以及不含内容的管理快照：本进程运行秒数、当前有效已确认记忆数、未结项意图数、模型路由 ID、微信开关/凭据文件存在标志/实际轮询连接状态、自主和学习开关。该快照不展示路径、密钥或消息，不对模型做健康探测；响应 `Cache-Control: no-store`。audit 不含聊天正文；export 最大 25 MiB，包含个人数据表但排除管理员摘要、会话表与 provider request ID。备份 CLI 使用 AES-256-GCM 与 scrypt 口令派生；恢复只写新路径、先验证 GCM 标签和 SQLite 完整性、重放删除、撤销会话/审批、取消 pending 投递并将 sending 置为 unknown，随后强制进入恢复隔离。完整全库删除仍需逐项审视依赖表和未来新表，不能仅凭已有删除日志宣称无遗漏。

自主权限通过专用 `GET/PUT /v1/admin/autonomy-profile` 管理，不开放通用 settings 编辑。响应拆分用户偏好、当前有效策略和服务器上限；PUT 要求 session、CSRF、revision 与已读取的能力指纹，写入既有 `settings`/`audit_log` 表，不新增数据库迁移。类别、微信主动发送、每日条数和最短间隔都不能越过服务器配置；DeepSeek 路由、费用、频道、安静时段或权限上限变化时，先前策略会变为 `review_required` 并 fail-closed，过期页面也无法保存覆盖。权限收紧时保守撤销所有 pending outbox；进入 `sending` 后的外部结果保留未知，不声称已撤回。

个人模型预算使用 `daily_model_budget_micro` 与 `monthly_model_budget_micro`（人民币微元）；`null` 表示沿用服务器上限。有效额度始终是用户上限与服务器上限的较小值。聊天与自主研究在模型调用预留时都读取当前 profile revision，并在预算账本事务内核对 revision；保存发生并发变化时重新读取策略，不能用旧页面的宽松额度建立新预留。降低预算不会撤销已开始的模型请求；未知费用继续按预算账本规则占额。预算账本数值使用已配置价格上限估算，不能替代 DeepSeek 真实账单。

## 10. 当前本地公开资料、学习与技能接口

`GET /v1/growth/capabilities` 报告配置开关；`GET /v1/sources?query=` 仅在本地已保存摘录中检索。`POST /v1/sources/read` 使用 HTTPS、DNS 公网校验与 IP 固定连接、逐跳重定向复核、响应上限、每日配额、`Idempotency-Key` 和来源哈希；读请求默认关闭。`GET /v1/tool-runs` 不返回原始 URL 参数或正文；删除来源会清理摘录并脱敏工具证据。外部搜索适配器已接入认知研究，但默认关闭，测试只使用合成响应；真实公网搜索/计费尚未验证。

### R42 受控来源发现

`POST /v1/cognition/research` 保持旧请求格式兼容：`source_mode` 缺省时为 `provided_urls`，要求 1–3 个 HTTPS 地址；`source_mode="discover"` 时 `urls` 必须为空。后者只在服务器配置显式启用并提供 `BRAVE_SEARCH_API_KEY` 时接受，且仍要求管理员会话、CSRF、幂等键和既有研究开关。认知页在提交前说明只发送当前问题，不发送聊天记录或个人记忆，并说明预估费用及次数上限。worker 通过固定 HTTPS Brave endpoint 搜索，最多收取 3 个 URL；每个结果经过 HTTPS/主机初检后再走已有 DNS 公网地址和重定向安全读取器。搜索调用单独写入 `model_calls`，账本只存供应商/模型、结果数和估算标志，不写搜索问题。每次 ¥0.10 估价并计入后台日/月预算；次数上限每日 1 次、每月 20 次；失败或未知尝试同样计入次数，未知请求不重试。默认配置关闭；真实密钥、结果、计费、搜索质量及公网读取均未验收。

`POST /v1/learning/tasks` 建立待选课程；`GET /v1/learning/next` 按进步/价值/缺口/预算排序；R37 的 `learning_practice` 候选可参与本地行为竞争。自动启动必须同时满足服务器 `learning.enabled`/`max_tasks_daily`、autonomy 总开关和个人 profile 类别授权；任务需处于 proposed，且符合可用预算与当日上限。启动事务内会复核个人策略 revision；选中任务只转为 active 并记录精确学习任务 ID，不会自动调用模型或工具。`POST /v1/learning/tasks/{id}/pause` 可暂停待选或进行中的任务；`/resume` 仅恢复用户主动暂停且未达到尝试上限的任务，待选任务回到 proposed，已启动任务回到 active。学习关闭时仍可暂停，不能恢复。三次失败和证据删除导致的暂停不可恢复。生活跟进候选使用 `world_followup` 决策并关联确切 intention ID；有效事件日期与两个类别授权均满足才进入 ready，策略撤权会暂停新选择，后续授权只恢复仍有效来源。`POST /v1/learning/tasks/{id}/attempts` 只能引用已完成工具运行，三次失败暂停；经验默认不用于训练。`POST /v1/skills` 只接受受限摘录 DSL；固定 10 条样例评估后可请求人工批准，批准绑定哈希、范围和到期时间。版本支持状态激活及回滚；任何生产执行请求均被拒绝，技能运行和任意代码执行保持关闭。

`GET /v1/cognition` 附带最近的 `latest_consolidation`（没有记录时为 `null`）和 `capabilities.consolidation_enabled`。自动本地巩固要求个人 profile 与服务端 `autonomy.allowed_categories` 同时允许 `memory_consolidation`；达到 `learning.consolidation_local_time` 后按系统时区整理前一自然日学习经历。worker 中断多日时按顺序补齐，每轮最多七天。每条记录必须关联真实 experience、learning attempt 和已结束 tool run，成功结果还需结果引用及结构化证据 ID。只保存汇总和来源 ID，不保存结果正文；每日最多处理 1000 条，超限时记录明确状态且不保存部分内容。撤回来源会删除相关 experience，并使受影响日期及其后的同区时汇总失效以便重建。

## 11. 用户日常记录（R34 本地流程已实现）

schema v16 新增 `life_records`（日期、记录时区、可选标题、正文和 revision）与 `life_record_requests`（幂等键摘要、请求摘要和记录 ID，不复制正文）；schema v17 增加 `conversation_use_enabled`，既有记录迁移后默认关闭。接口为 `GET/POST /v1/life-records`、`GET/PUT/DELETE /v1/life-records/{record_id}`；写入要求管理员 session、CSRF、`Idempotency-Key`，更新和删除校验 revision。`GET` 使用 no-store；审计只记操作和对象 ID。R36 已将用途授权接入手机和聊天：worker 每次请求只检索最多 3 条相关授权记录（最多 2,400 字符），明确询问个人记忆时可取最近授权记录；每条提供来源 ID，撤销后下一个请求不再检索。使用 DeepSeek 时入选正文会发送给该 provider。

手机 PWA 提供日期、时区、可选标题和正文的新增、查看、更正及删除；表单默认填入设备本地日期和 IANA 时区。服务器权限中的“完整记忆与历史上下文访问”允许模型按当前问题检索全部未删除、未过期的可用记忆、生活记录及当前会话的历史聊天片段；开启时覆盖生活记录逐条聊天授权。每次仍只取相关片段，并受检索字符数和模型输入预算限制，不会整库上传；选中的内容会发送给当前配置的模型提供方。用户可从手机关闭此权限，恢复逐条授权和最近聊天上下文。记录正文也可由用户每次明确勾选“我的日常记录”来源后，进入选定日期范围的生活回顾；回顾结果不另存，也不形成自动记忆。点击来源可返回并更正/删除原记录；更改来源后必须重新生成回顾。

用户删除单条记录会立即移除正文、将此前同记录的请求摘要擦除为固定占位值，并向删除日志及 sidecar 写入记录 ID。删除日志 v2 仍能读取 v1 记录；恢复旧备份时会再次删除正文并擦除记录请求摘要。个人数据导出包含仍存在的记录，不导出幂等请求表。
