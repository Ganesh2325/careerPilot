// Contract-shaped Phase 3 fixtures.
import type {
  AgentTask,
  WorkflowDetail,
  WorkflowEvent,
  WorkflowReport,
  WorkflowStage,
} from "../../lib/types.ts";
import { WORKFLOW_STAGE_KEYS } from "../../lib/types.ts";

export function stages(overrides: Partial<Record<string, WorkflowStage["status"]>> = {}): WorkflowStage[] {
  return WORKFLOW_STAGE_KEYS.map((key) => ({
    key,
    label: key.replace(/_/g, " "),
    status: overrides[key] ?? (key === "later_phases" ? "skipped" : "pending"),
  }));
}

export function task(id: string, overrides: Partial<AgentTask> = {}): AgentTask {
  return {
    id,
    key: id,
    agent_name: "job_search_agent",
    agent_title: "Job Search Agent",
    title: `Task ${id}`,
    stage: "searching_jobs",
    status: "pending",
    depends_on: [],
    attempt: 0,
    max_attempts: 3,
    started_at: null,
    completed_at: null,
    duration_ms: null,
    summary: "",
    output_preview: null,
    error: null,
    llm: null,
    ...overrides,
  };
}

export function workflow(overrides: Partial<WorkflowDetail> = {}): WorkflowDetail {
  const tasks = overrides.tasks ?? [
    task("t1", { stage: "searching_jobs" }),
    task("t2", { stage: "searching_jobs" }),
    task("t3", { stage: "evaluating_matches", depends_on: ["t1", "t2"], agent_name: "matching_agent" }),
  ];
  return {
    id: "w1",
    title: "Backend roles in India",
    status: "running",
    user_message: "Find backend jobs",
    intent: null,
    intent_source: "rules",
    stages: stages({ understanding_request: "completed", loading_profile: "completed" }),
    progress: { completed: 0, total: tasks.length },
    provider: { name: "gemini", model: "gemini-2.5-flash", is_mock: false },
    cost: { input_tokens: 0, output_tokens: 0, estimated_cost_usd: "0" },
    created_at: "2026-03-10T12:00:00Z",
    started_at: "2026-03-10T12:00:01Z",
    completed_at: null,
    tasks,
    report: null,
    error: null,
    conversation_id: "c1",
    ...overrides,
  };
}

export function event(
  sequence: number,
  type: WorkflowEvent["type"],
  payload: Record<string, unknown> = {},
  taskId: string | null = null,
): WorkflowEvent {
  return {
    sequence,
    type,
    task_id: taskId,
    agent_name: null,
    payload,
    created_at: `2026-03-10T12:00:${String(10 + sequence).padStart(2, "0")}Z`,
  };
}

export function report(overrides: Partial<WorkflowReport> = {}): WorkflowReport {
  return {
    headline: "12 relevant backend roles",
    overview: "We searched 2 sources.\n\nThree jobs are strong matches.",
    narrative_source: "deterministic",
    interpretation: {
      roles: ["Backend Developer"],
      locations: ["India"],
      work_modes: ["remote"],
      experience: "0-2 years",
      freshness_days: 7,
      target_count: 30,
      skills: ["Python"],
      notes: null,
    },
    stats: {
      sources_searched: 2,
      sources_failed: 1,
      jobs_fetched: 40,
      new_jobs: 30,
      duplicates_removed: 5,
      filtered_out: 10,
      evaluated: 25,
      shortlisted: 3,
    },
    top_matches: [
      {
        job_id: "j1",
        title: "Backend Engineer",
        company_name: "Acme",
        location_text: "Pune, India",
        work_mode: "hybrid",
        apply_url: "https://jobs.example.com/1",
        posted_at: "2026-03-08T00:00:00Z",
        freshness_status: "new",
        score: 86,
        category: "strong",
        matched_skills: ["Python", "Django"],
        missing_required_skills: ["Kafka"],
        reasons_for: ["Uses Django"],
        reasons_against: ["Asks for Kafka"],
        explanation: "Strong overlap with your verified Django work.",
        explanation_source: "llm",
        confidence: "high",
      },
    ],
    other_evaluated: [
      {
        job_id: "j2",
        title: "SRE",
        company_name: "Beta",
        score: 41,
        category: "partial",
        primary_reason: "Ops heavy",
      },
    ],
    filtered_out: [
      { job_id: "j3", title: "Staff Engineer", company_name: "Gamma", reason: "Needs 10+ years" },
    ],
    skill_gaps: [{ skill: "Kafka", jobs_requiring: 4 }],
    sources: [
      {
        key: "mock",
        name: "Demo source",
        status: "completed",
        fetched: 40,
        new: 30,
        error_code: null,
        error_message: null,
      },
      {
        key: "lever",
        name: "Lever",
        status: "failed",
        fetched: 0,
        new: 0,
        error_code: "timeout",
        error_message: "Timed out",
      },
    ],
    qa: { passed: true, checks: [{ name: "No invented skills", passed: true, detail: "All skills cited" }] },
    recommendations: ["Add Kafka to a project if you have used it."],
    limitations: ["Salary data was missing for most jobs."],
    skipped_outcomes: [{ outcome: "Tailored resumes", available_in_phase: 4 }],
    next_steps: [{ title: "Review shortlisted jobs", href: "/jobs?ordering=-match_score" }],
    cost: { input_tokens: 1200, output_tokens: 300, estimated_cost_usd: "0.0012" },
    generated_at: "2026-03-10T12:05:00Z",
    ...overrides,
  };
}
