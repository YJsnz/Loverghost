from __future__ import annotations

from pathlib import Path
from fastapi import FastAPI, Header, Path as PathParameter, Query, Request, Response
from fastapi.responses import JSONResponse

from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.clock import Clock
from app.growth.schemas import PublicSourceList, PublicSourceRecord, PublicSourceReadRequest
from app.growth.schemas import (
    LearningAttemptRequest,
    LearningSelection,
    LearningTaskCreateRequest,
    LearningTaskList,
    LearningTaskRecord,
    GrowthCapabilities,
    SkillCreateRequest,
    SkillEvaluation,
    SkillList,
    SkillPreviewRequest,
    SkillPreviewResponse,
    SkillPracticeRequest,
    SkillPracticeResponse,
    SkillRecord,
    SkillRollbackRequest,
    ToolRunList,
    ToolRunRecord,
)
from app.growth.learning import (
    LearningTaskNotFound,
    create_learning_task,
    list_learning_tasks,
    record_learning_attempt,
    select_learning_task,
    start_learning_task,
    transition_learning_task,
)
from app.growth.idempotency import GrowthConflict
from app.growth.skills import (
    SkillNotFound,
    activate_skill,
    approve_skill,
    create_skill,
    deny_skill_execution,
    evaluate_skill,
    list_skills,
    preview_skill,
    practice_skill,
    rollback_skill,
)
from app.growth.sources import (
    SourceNotFound,
    SourceRequestConflict,
    delete_public_source,
    list_public_sources,
    read_and_record_source,
)
from app.growth.web_read import PublicReadError
from app.storage.db import open_database
from app.storage.deletion_journal import journal_path as database_journal_path


def register_growth_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.get("/v1/growth/capabilities", response_model=GrowthCapabilities, summary="读取成长与公开读取开关")
    def growth_capabilities(request: Request, response: Response) -> GrowthCapabilities | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            settings = request.app.state.settings
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return GrowthCapabilities(
            public_read_enabled=settings.web_read.enabled,
            learning_enabled=settings.learning.enabled,
            generated_code_execution_enabled=False,
            skill_runtime_enabled=False,
        )

    @app.get("/v1/sources", response_model=PublicSourceList, summary="读取已保存的公开资料")
    def get_sources(
        request: Request,
        response: Response,
        limit: int = Query(30, ge=1, le=100),
        query: str | None = Query(None, min_length=1, max_length=200),
    ) -> PublicSourceList | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            result = list_public_sources(connection, limit, query)
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return PublicSourceList(sources=result)

    @app.get("/v1/tool-runs", response_model=ToolRunList, summary="读取受限公开资料工具运行记录")
    def get_tool_runs(
        request: Request,
        response: Response,
        limit: int = Query(50, ge=1, le=100),
    ) -> ToolRunList | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            rows = connection.execute(
                "SELECT t.id,t.tool_name,t.status,t.error_code,s.title AS source_title,t.started_at,t.finished_at "
                "FROM tool_runs AS t LEFT JOIN public_sources AS s ON t.result_ref='public_source:'||s.id "
                "WHERE t.tool_name='public_https_read' ORDER BY t.started_at DESC,t.id DESC LIMIT ?",
                (limit,),
            )
            runs = [dict(row) for row in rows]
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return ToolRunList(runs=[ToolRunRecord(**run) for run in runs])

    @app.post(
        "/v1/sources/read",
        status_code=201,
        response_model=PublicSourceRecord,
        summary="读取一条匿名公开 HTTPS 资料并记录来源证据",
    )
    def read_source(
        payload: PublicSourceReadRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> PublicSourceRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            web_read = request.app.state.settings.web_read
            if not web_read.enabled:
                return error_response(403, "public_read_disabled", "公开资料读取尚未启用")
            result = read_and_record_source(
                connection,
                url=payload.url,
                idempotency_key=idempotency_key,
                now=clock.now(),
                timeout_seconds=web_read.timeout_seconds,
                max_response_bytes=web_read.max_response_bytes,
                max_redirects=web_read.max_redirects,
                max_reads_daily=web_read.max_reads_daily,
                timezone_name=request.app.state.settings.identity.timezone,
            )
        except SourceRequestConflict:
            return error_response(409, "source_request_conflict", "该读取请求已有结果或仍在核对中")
        except PublicReadError as exc:
            if exc.code == "daily_read_limit":
                return error_response(429, exc.code, "今日公开资料读取数量已达上限")
            status_code = 400 if exc.code in {
                "invalid_url", "https_required", "invalid_host_or_port", "invalid_host",
                "non_public_host", "non_public_address", "credential_query_rejected", "invalid_query",
                "ipv6_literal_rejected",
            } else 502
            return error_response(status_code, exc.code, "公开资料读取被拒绝或未能完成")
        except ValueError:
            return error_response(400, "invalid_source_request", "公开资料读取请求无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return PublicSourceRecord(**result)

    @app.delete("/v1/sources/{source_id}", summary="删除已保存的公开资料")
    def remove_source(
        request: Request,
        source_id: str = PathParameter(..., min_length=1, max_length=120),
    ) -> JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            delete_public_source(
                connection,
                source_id=source_id,
                now=clock.now(),
                journal_path=database_journal_path(db_path),
            )
        except SourceNotFound:
            return error_response(404, "source_not_found", "没有找到这条资料")
        finally:
            connection.close()
        return JSONResponse(
            status_code=200, content={"deleted": True}, headers={"Cache-Control": "no-store"}
        )

    @app.get("/v1/learning/tasks", response_model=LearningTaskList, summary="读取学习任务")
    def get_learning_tasks(
        request: Request,
        response: Response,
        limit: int = Query(50, ge=1, le=100),
    ) -> LearningTaskList | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            tasks = list_learning_tasks(connection, limit)
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LearningTaskList(tasks=tasks)

    @app.get("/v1/learning/next", response_model=LearningSelection, summary="选择一个受预算门控的课程")
    def get_next_learning_task(request: Request, response: Response) -> LearningSelection | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            settings = request.app.state.settings
            if not settings.learning.enabled:
                return error_response(403, "learning_disabled", "学习执行尚未启用")
            task, available = select_learning_task(
                connection,
                now=clock.now(),
                timezone_name=settings.identity.timezone,
                max_tasks_daily=settings.learning.max_tasks_daily,
                daily_budget_micro=settings.budget.daily_micro,
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LearningSelection(
            task=task,
            available_budget_micro=available,
        )

    @app.post("/v1/learning/tasks", status_code=201, response_model=LearningTaskRecord, summary="创建课程任务")
    def create_task(
        payload: LearningTaskCreateRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> LearningTaskRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = create_learning_task(
                connection,
                goal=payload.goal,
                goal_value=payload.goal_value,
                knowledge_gap=payload.knowledge_gap,
                loss_previous=payload.loss_previous,
                loss_recent=payload.loss_recent,
                estimated_cost_micro=payload.estimated_cost_micro,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except GrowthConflict:
            return error_response(409, "learning_idempotency_conflict", "幂等键已用于其他任务请求")
        except ValueError:
            return error_response(400, "invalid_learning_task", "学习任务无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LearningTaskRecord(**result)

    @app.post("/v1/learning/tasks/{task_id}/start", response_model=LearningTaskRecord, summary="明确启动课程任务")
    def start_task(
        request: Request,
        response: Response,
        task_id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> LearningTaskRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            settings = request.app.state.settings
            result = start_learning_task(
                connection,
                task_id=task_id,
                idempotency_key=idempotency_key,
                enabled=settings.learning.enabled,
                now=clock.now(),
                timezone_name=settings.identity.timezone,
                max_tasks_daily=settings.learning.max_tasks_daily,
                daily_budget_micro=settings.budget.daily_micro,
            )
        except LearningTaskNotFound:
            return error_response(404, "learning_task_not_found", "没有找到这个课程任务")
        except GrowthConflict:
            return error_response(409, "learning_task_conflict", "课程任务状态、每日上限或预算不允许启动")
        except ValueError:
            return error_response(403, "learning_disabled", "学习执行尚未启用")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LearningTaskRecord(**result)

    @app.post("/v1/learning/tasks/{task_id}/pause", response_model=LearningTaskRecord, summary="暂停课程任务")
    def pause_task(
        request: Request,
        response: Response,
        task_id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> LearningTaskRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            settings = request.app.state.settings
            result = transition_learning_task(
                connection,
                task_id=task_id,
                action="pause",
                idempotency_key=idempotency_key,
                enabled=settings.learning.enabled,
                max_attempts=settings.learning.max_attempts_per_task,
                now=clock.now(),
            )
        except LearningTaskNotFound:
            return error_response(404, "learning_task_not_found", "没有找到这个课程任务")
        except GrowthConflict:
            return error_response(409, "learning_task_conflict", "课程任务当前状态不能暂停")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LearningTaskRecord(**result)

    @app.post("/v1/learning/tasks/{task_id}/resume", response_model=LearningTaskRecord, summary="恢复手动暂停的课程任务")
    def resume_task(
        request: Request,
        response: Response,
        task_id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> LearningTaskRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            settings = request.app.state.settings
            result = transition_learning_task(
                connection,
                task_id=task_id,
                action="resume",
                idempotency_key=idempotency_key,
                enabled=settings.learning.enabled,
                max_attempts=settings.learning.max_attempts_per_task,
                now=clock.now(),
            )
        except LearningTaskNotFound:
            return error_response(404, "learning_task_not_found", "没有找到这个课程任务")
        except GrowthConflict:
            return error_response(409, "learning_task_conflict", "只有手动暂停且未封顶的课程才能恢复")
        except ValueError:
            return error_response(403, "learning_disabled", "学习执行尚未启用")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LearningTaskRecord(**result)

    @app.post("/v1/learning/tasks/{task_id}/attempts", response_model=LearningTaskRecord, summary="记录有工具证据的练习结果")
    def add_learning_attempt(
        payload: LearningAttemptRequest,
        request: Request,
        response: Response,
        task_id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> LearningTaskRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            settings = request.app.state.settings
            if not settings.learning.enabled:
                return error_response(403, "learning_disabled", "学习执行尚未启用")
            result = record_learning_attempt(
                connection,
                task_id=task_id,
                tool_run_id=payload.tool_run_id,
                idempotency_key=idempotency_key,
                max_attempts=settings.learning.max_attempts_per_task,
                now=clock.now(),
            )
        except LearningTaskNotFound:
            return error_response(404, "learning_task_not_found", "没有找到这个课程任务")
        except GrowthConflict:
            return error_response(409, "learning_attempt_conflict", "练习必须引用有效、已完成的工具结果")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LearningTaskRecord(**result)

    @app.get("/v1/skills", response_model=SkillList, summary="读取受控技能注册表")
    def get_skills(
        request: Request,
        response: Response,
        limit: int = Query(50, ge=1, le=100),
    ) -> SkillList | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            skills = list_skills(connection, limit)
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillList(skills=skills)

    @app.post(
        "/v1/skills/{skill_id}/{version}/preview",
        response_model=SkillPreviewResponse,
        summary="对已批准技能进行不保存的受限文本预览",
    )
    def preview_skill_candidate(
        payload: SkillPreviewRequest,
        request: Request,
        response: Response,
        skill_id: str = PathParameter(..., min_length=1, max_length=80),
        version: int = PathParameter(..., ge=1),
    ) -> SkillPreviewResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = preview_skill(
                connection,
                skill_id=skill_id,
                version=version,
                text=payload.text,
                now=clock.now(),
            )
        except SkillNotFound:
            return error_response(404, "skill_not_found", "没有找到该技能版本")
        except GrowthConflict:
            return error_response(409, "skill_preview_conflict", "技能未获批准或批准已失效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillPreviewResponse(**result)

    @app.post("/v1/skills", status_code=201, response_model=SkillRecord, summary="创建受限 DSL 技能候选")
    def create_skill_candidate(
        payload: SkillCreateRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> SkillRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = create_skill(
                connection,
                skill_id=payload.skill_id,
                name=payload.name,
                max_chars=payload.max_chars,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except GrowthConflict:
            return error_response(409, "skill_idempotency_conflict", "幂等键已用于其他技能请求")
        except ValueError:
            return error_response(400, "invalid_skill", "技能候选不符合受限 DSL 规范")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillRecord(**result)

    @app.post(
        "/v1/skills/{skill_id}/{version}/evaluate",
        response_model=SkillEvaluation,
        summary="用固定安全用例评估技能候选",
    )
    def evaluate_skill_candidate(
        request: Request,
        response: Response,
        skill_id: str = PathParameter(..., min_length=1, max_length=80),
        version: int = PathParameter(..., ge=1),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> SkillEvaluation | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = evaluate_skill(
                connection,
                skill_id=skill_id,
                version=version,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except SkillNotFound:
            return error_response(404, "skill_not_found", "没有找到该技能版本")
        except GrowthConflict:
            return error_response(409, "skill_evaluation_conflict", "技能状态或 DSL 参数不允许评估")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillEvaluation(**result)

    @app.post(
        "/v1/skills/{skill_id}/{version}/practice",
        response_model=SkillPracticeResponse,
        summary="用用户给定期望结果练习并评估受限技能",
    )
    def practice_skill_candidate(
        payload: SkillPracticeRequest,
        request: Request,
        response: Response,
        skill_id: str = PathParameter(..., min_length=1, max_length=80),
        version: int = PathParameter(..., ge=1),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> SkillPracticeResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = practice_skill(
                connection,
                skill_id=skill_id,
                version=version,
                input_text=payload.input_text,
                expected_output=payload.expected_output,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except SkillNotFound:
            return error_response(404, "skill_not_found", "没有找到该技能版本")
        except GrowthConflict:
            return error_response(409, "skill_practice_conflict", "技能版本或幂等请求已变化，无法完成练习")
        except ValueError:
            return error_response(400, "invalid_skill_practice", "练习输入超出安全范围")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillPracticeResponse(**result)

    @app.post("/v1/skills/{skill_id}/{version}/approve", response_model=SkillRecord, summary="人工批准通过评估的技能版本")
    def approve_skill_candidate(
        request: Request,
        response: Response,
        skill_id: str = PathParameter(..., min_length=1, max_length=80),
        version: int = PathParameter(..., ge=1),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> SkillRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = approve_skill(
                connection,
                skill_id=skill_id,
                version=version,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except SkillNotFound:
            return error_response(404, "skill_not_found", "没有找到该技能版本")
        except GrowthConflict:
            return error_response(409, "skill_approval_conflict", "技能尚未通过评估或无法批准")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillRecord(**result)

    @app.post("/v1/skills/{skill_id}/{version}/activate", response_model=SkillRecord, summary="激活已批准的技能版本")
    def activate_skill_candidate(
        request: Request,
        response: Response,
        skill_id: str = PathParameter(..., min_length=1, max_length=80),
        version: int = PathParameter(..., ge=1),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> SkillRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = activate_skill(
                connection,
                skill_id=skill_id,
                version=version,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except SkillNotFound:
            return error_response(404, "skill_not_found", "没有找到该技能版本")
        except GrowthConflict:
            return error_response(409, "skill_activation_conflict", "技能缺少有效的哈希绑定人工批准")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillRecord(**result)

    @app.post("/v1/skills/{skill_id}/rollback", response_model=SkillRecord, summary="回滚到指定批准版本")
    def rollback_skill_version(
        payload: SkillRollbackRequest,
        request: Request,
        response: Response,
        skill_id: str = PathParameter(..., min_length=1, max_length=80),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> SkillRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = rollback_skill(
                connection,
                skill_id=skill_id,
                version=payload.version,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except SkillNotFound:
            return error_response(404, "skill_not_found", "没有找到回滚目标版本")
        except GrowthConflict:
            return error_response(409, "skill_rollback_conflict", "回滚目标没有有效的人工批准")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SkillRecord(**result)

    @app.post("/v1/skills/{skill_id}/{version}/execute", summary="请求运行技能")
    def execute_skill(
        request: Request,
        skill_id: str = PathParameter(..., min_length=1, max_length=80),
        version: int = PathParameter(..., ge=1),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            try:
                reason = deny_skill_execution(
                    connection,
                    skill_id=skill_id,
                    version=version,
                    idempotency_key=idempotency_key,
                    now=clock.now(),
                )
            except SkillNotFound:
                return error_response(404, "skill_not_found", "没有找到该技能版本")
            except GrowthConflict:
                return error_response(409, "skill_execution_conflict", "幂等键已用于其他技能请求")
            status_code = 409 if reason == "skill_not_approved" else 403
            return error_response(status_code, reason, "生成技能执行保持关闭")
        finally:
            connection.close()
