# 05 数据库与服务 API

## 1. 数据存储
`spec/schema.sql` 为初始 SQLite DDL，使用 WAL、foreign_keys=ON（每连接）、busy_timeout=5000。事务短、单写者协调；SQL 参数绑定。SQLite 日期 TEXT UTC ISO8601 固定精度，ID 使用 UUID，费用用整数微元 CNY（1 CNY=1,000,000），避免浮点累计。JSON 字段由 Pydantic 校验，schema_version 随迁移升级。FTS 由应用更新，与记录同一事务；删除时显式清除索引。生产启用迁移版本表，升级前备份，禁止破坏性自动降级。

## 2. 表职责
| 表 | 职责 |
|---|---|
| events/messages | 原始入站、聊天、去重、处理租约 |
| memories/memory_fts/dependencies | 记忆及来源、检索、派生追踪 |
| state_snapshots/world_events | 认知状态、生活事件与 revision |
| intentions/actions/outbox | 持久意图、策略依据、出站发送状态 |
| approvals/tool_runs | 操作授权和真实执行结果 |
| model_calls/budget_periods | 费用预留、使用、账单对账 |
| skills/learning_tasks/experiences/feedback | 发展与学习、评估 |
| settings/audit_log/deletion_log | 配置、操作审计、删除抑制 |

## 3. API 约定
`spec/openapi.yaml` 作为初始 API 路径契约；实现应补齐完整请求/响应 Pydantic schema 并生成 OpenAPI 对照检查。管理 API 全部鉴权（healthz 只返回状态，不返回密钥与版本细节）；默认 localhost，TLS 反向代理；浏览器使用 HttpOnly Secure SameSite cookie + CSRF token，禁止把 bearer token 存 localStorage。API 客户端支持 bearer。分页 limit 1..100 默认 30，cursor 不透明，按 created_at/id 排序。响应错误统一 `{"error":{"code":"...","message":"...","correlation_id":"..."}}`。变更请求要求 Idempotency-Key（聊天、创建意图、审批/执行）；更新使用 revision 或 If-Match，过期返回 409。删除采用 preview→confirm；预览有范围哈希及短有效期。不可逆操作不得 GET。

## 4. 状态展示
聊天通过 POST 写入并返回 202 event_id，GET messages 轮询或 SSE（后续）返回持久消息；不得把未送达消息当已送达。管理员可查看 actions 决策标签/证据、outbox 状态、学习状态、预算 usage/reserved/uncertain。管理变更需审计，原始敏感内容默认折叠。导出文件必须经鉴权并限制大小；备份不经聊天通道发送。

## 5. 数据保留建议（可配置）
原始聊天默认 90 天；活动/审计 90 天；已确认必要记忆保留直到用户删除或明确失效；备份默认 7 份/7 天。日志不保留内容全文。用户可设置更短周期。删除原消息不应使已授权保留的事实变成无来源假事实：保留无正文的来源标识或同时删除派生记录，按用户选择处理。真实密钥不入数据库普通配置表。

## 6. 当前本地记忆接口
`GET /v1/memories` 支持中文关键词、状态过滤与 1..100 条结果；`POST /v1/memories` 只创建待确认候选；`PATCH /v1/memories/{memory_id}` 依据 revision 确认、拒绝或创建更正版本。删除使用 `POST /v1/deletions/preview` → `POST /v1/deletions/confirm`，范围预览含记忆数、可选来源事件/消息数、十分钟过期时间与 scope hash；确认用 CSRF 和 `Idempotency-Key`。本地实现只支持记忆对象删除，其他未来依赖类型需在相关阶段加入传播清单并测试，不能将当前功能描述为全库删除。
