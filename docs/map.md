# Code map

Where each feature lives, so agents open the right files instead of searching. Before changing a
contract field or limit, run `scripts/impact.sh <name>` to list every file that mentions it.

| Feature | Contracts | AI service | Backend | Frontend | Tests, fixtures, recordings |
|---|---|---|---|---|---|
| Lecture summary | `contracts/kitzur_contracts/lecture_summary.py`, `lecture_stream.py`, `limits.py` | `ai-service/app/summary_prompts.py`, `offline_summary.py`, `agents/lecture_summary.py`, `agents/lecture_overview.py` | `backend/app/pipelines/lecture_analysis/summary.py`, `save.py`, `backend/app/models/lecture_analysis.py` | `frontend/src/components/lecture/LectureSummaryView.tsx`, `components/lecture/summary/`, `src/app/lecture-summary.css` | `frontend/tests/lectureAnalysisFixtures.ts`, `evals/recordings/radar/`, `backend/app/seed.py` |
| Exam radar | `contracts/kitzur_contracts/lecture_analysis.py` | `ai-service/app/agents/lecture_radar.py`, `lecture_prompts.py` | `backend/app/pipelines/lecture_analysis/radar.py`, `backend/app/radar_weights.py` | `frontend/src/components/lecture/LectureRadarList.tsx`, `components/exams/RadarBoard.tsx` | `evals/recordings/radar/`, `frontend/e2e/course-radar.spec.ts` |
| Lecture tasks | `contracts/kitzur_contracts/lecture_analysis.py` | `ai-service/app/agents/lecture_tasks.py`, `offline_tasks.py` | `backend/app/pipelines/lecture_analysis/tasks.py`, `backend/app/routers/tasks.py` | `frontend/src/components/lecture/LectureTasksList.tsx`, `src/pages/TasksPage.tsx` | `frontend/tests/tasks-tab.test.tsx` |
| Analysis loader | `contracts/kitzur_contracts/lecture_stream.py` | `ai-service/app/lecture_streams.py` | `backend/app/events_lecture.py`, `backend/app/pipelines/lecture_analysis/pipeline.py` | `frontend/src/components/lecture/LectureAnalysisLoader.tsx`, `components/lecture/loader/`, `LiquidVessel.tsx` | `frontend/tests/lecture-loader.test.ts`, `frontend/tests/lecture-loader-ui.test.tsx` |
| Practice cards | `contracts/kitzur_contracts/questions.py`, `card_quality.py` | `ai-service/app/agents/lecture_cards.py` | `backend/app/pipelines/lecture_analysis/cards.py`, `backend/app/pipelines/generate_practice.py` | `frontend/src/components/practice/`, `src/pages/PracticePage.tsx` | `frontend/tests/practiceFixtures.ts` |
| Mock exams | `contracts/kitzur_contracts/mock_exams.py`, `exam_stream.py`, `templates.py` | `ai-service/app/agents/exam_generate.py`, `exam_solve.py`, `exam_prompts.py` | `backend/app/pipelines/mock_exam/`, `backend/app/routers/mock_exams.py` | `frontend/src/components/exams/`, `src/pages/ExamsPage.tsx` | `frontend/tests/mockExamFixtures.ts`, `evals/recordings/mock_exam/` |
| Ask a question | `contracts/kitzur_contracts/search.py` | `ai-service/app/agents/general.py`, `retrieval.py` | `backend/app/pipelines/ask_lecture.py`, `backend/app/search/` | `frontend/src/components/AskWorkspace.tsx`, `src/pages/AskPage.tsx` | `evals/recordings/ask/` |
| Job queue and throttle | `contracts/kitzur_contracts/enums.py` | - | `backend/app/queue/`, `backend/app/worker.py`, `backend/app/routers/jobs.py` | `frontend/src/components/JobProgressCard.tsx` | backend queue tests |
| Backend to AI service calls | `contracts/kitzur_contracts/ai_routes.py` | `ai-service/app/main.py`, `retrieval.py` | `backend/app/ai_client.py`, `ai_lecture.py`, `ai_mode_calls.py`, `ai_wire.py` | - | `ai-service/tests/test_routes_contract.py`, `backend/tests/test_ai_route_bodies.py` |

Shared plumbing: API types come from `scripts/sync_api.sh` (`frontend/openapi.json`,
`frontend/src/api/schema.d.ts`); Hebrew labels live in `frontend/src/i18n/locales/he.ts`; design
tokens in `frontend/src/app/tokens.css`; migrations in `backend/migrations/versions/`. A new AI service
endpoint goes into `ai_routes.py` first. Values copied by hand across services or into the proxy
configs are checked by `scripts/tests/test_hand_copies.py`; app imports outside the runtime
dependencies by `scripts/runtime_deps.py`.
