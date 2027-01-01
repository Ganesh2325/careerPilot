// Shared API types. Shapes mirror backend serializers (backend/apps/*/api.py) and docs/api-reference.md.

export type Uuid = string;
export type IsoDateTime = string;

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: unknown;
  };
}

// ----------------------------------------------------------------------------- auth / account

export interface User {
  id: Uuid;
  email: string;
  full_name: string;
  email_verified: boolean;
  date_joined: IsoDateTime;
}

export interface TokenResponse {
  access: string;
  user: User;
}

export interface MessageResponse {
  detail: string;
}

export const CONSENT_PURPOSES = ["terms_and_privacy", "resume_processing", "ai_processing"] as const;
export type ConsentPurpose = (typeof CONSENT_PURPOSES)[number];

export interface RegisterBody {
  email: string;
  password: string;
  full_name: string;
  consents: ConsentPurpose[];
}

export interface ConsentRecord {
  id: Uuid;
  purpose: ConsentPurpose;
  notice_version: string;
  granted_at: IsoDateTime;
  withdrawn_at: IsoDateTime | null;
}

export type ExportStatus = "pending" | "completed" | "failed";

export interface DataExport {
  id: Uuid;
  status: ExportStatus;
  created_at: IsoDateTime;
  completed_at: IsoDateTime | null;
  error_code: string;
}

export interface AuditLogEntry {
  id: Uuid;
  action: string;
  target_type: string;
  target_id: string;
  metadata: Record<string, unknown>;
  created_at: IsoDateTime;
}

// ----------------------------------------------------------------------------- profile

export const EXPERIENCE_LEVELS = ["fresher", "early_career", "mid_level", "senior"] as const;
export type ExperienceLevel = (typeof EXPERIENCE_LEVELS)[number];

export interface CandidateProfile {
  headline: string;
  location: string;
  phone: string;
  experience_level: ExperienceLevel | "";
  experience_level_source: "derived" | "user" | "";
  experience_level_reason: string;
  resume_page_limit: number | null;
  onboarding_step: number;
  onboarding_completed: boolean;
  current_version: number;
  updated_at: IsoDateTime;
}

export interface CandidateProfileUpdate {
  headline?: string;
  location?: string;
  phone?: string;
  experience_level?: ExperienceLevel | "";
  resume_page_limit?: number | null;
}

export const FACT_TYPES = [
  "contact_name",
  "contact_email",
  "contact_phone",
  "link",
  "summary",
  "skill",
  "experience",
  "project",
  "education",
  "certification",
  "achievement",
] as const;
export type FactType = (typeof FACT_TYPES)[number];

export const FACT_STATUSES = ["unverified", "verified", "rejected"] as const;
export type FactStatus = (typeof FACT_STATUSES)[number];

export type PartialDate = string; // "YYYY" or "YYYY-MM"

export interface ValuePayload {
  value: string;
}
export interface LinkPayload {
  kind: "linkedin" | "github" | "portfolio" | "other";
  url: string;
}
export interface TextPayload {
  text: string;
}
export interface SkillPayload {
  name: string;
  category?: string;
}
export interface ExperiencePayload {
  title?: string | null;
  organization?: string | null;
  location?: string | null;
  start?: PartialDate | null;
  end?: PartialDate | null;
  is_current?: boolean;
  is_internship?: boolean;
  bullets?: string[];
}
export interface ProjectPayload {
  name: string;
  technologies?: string[];
  bullets?: string[];
  url?: string | null;
  start?: PartialDate | null;
  end?: PartialDate | null;
}
export interface EducationPayload {
  institution?: string | null;
  degree?: string | null;
  start?: PartialDate | null;
  end?: PartialDate | null;
  grade?: string | null;
  details?: string[];
}
export interface CertificationPayload {
  name: string;
  issuer?: string | null;
  date?: PartialDate | null;
}

export interface FactPayloadMap {
  contact_name: ValuePayload;
  contact_email: ValuePayload;
  contact_phone: ValuePayload;
  link: LinkPayload;
  summary: TextPayload;
  skill: SkillPayload;
  experience: ExperiencePayload;
  project: ProjectPayload;
  education: EducationPayload;
  certification: CertificationPayload;
  achievement: TextPayload;
}

export interface SourceSpan {
  section: string;
  start_line: number;
  end_line: number;
}

export interface FactIssue {
  code: string;
  message: string;
  severity: string;
}

export interface Fact {
  id: Uuid;
  fact_type: FactType;
  status: FactStatus;
  origin: "resume_extraction" | "user_entry";
  // Payload values come from the server as JSON; narrow with lib/facts.ts helpers before use.
  payload: Record<string, unknown>;
  source_resume_version: Uuid | null;
  source_span: SourceSpan | null;
  issues: FactIssue[];
  verified_at: IsoDateTime | null;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
}

export interface FactReviewResult {
  verified: number;
  rejected: number;
  needs_edit: Record<Uuid, unknown>;
}

export interface ProfileVersion {
  version: number;
  reason: string;
  created_at: IsoDateTime;
  snapshot: unknown;
}

// ----------------------------------------------------------------------------- preferences

export const WORK_MODES = ["remote", "hybrid", "onsite"] as const;
export type WorkMode = (typeof WORK_MODES)[number];

export const EMPLOYMENT_TYPES = [
  "full_time",
  "part_time",
  "internship",
  "contract",
  "apprenticeship",
] as const;
export type EmploymentType = (typeof EMPLOYMENT_TYPES)[number];

export interface SearchProfileInput {
  name: string;
  is_default: boolean;
  is_active: boolean;
  target_titles: string[];
  alternative_titles: string[];
  locations: string[];
  countries: string[];
  work_modes: WorkMode[];
  employment_types: EmploymentType[];
  experience_levels: ExperienceLevel[];
  industries: string[];
  company_categories: string[];
  required_skills: string[];
  optional_skills: string[];
  excluded_technologies: string[];
  salary_currency: string;
  min_salary: number | null;
  preferred_salary: number | null;
  posting_freshness_days: number | null;
  max_applications_per_run: number;
  notice_period_days: number | null;
  work_authorization: string;
  requires_sponsorship: boolean | null;
  schedule_preference: string;
}

export interface SearchProfile extends SearchProfileInput {
  id: Uuid;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
}

export type CompanyKind = "target" | "excluded";

export interface CompanyPreference {
  id: Uuid;
  search_profile: Uuid | null;
  kind: CompanyKind;
  name: string;
  reason: string;
  created_at: IsoDateTime;
}

export interface CompanyPreferenceInput {
  kind: CompanyKind;
  name: string;
  reason?: string;
  search_profile?: Uuid | null;
}

export type AutomationScope =
  | "scheduled_discovery"
  | "document_preparation"
  | "outreach_drafts"
  | "email_alert_ingestion"
  | "browser_autofill"
  | "auto_submit";

export interface AutomationPermission {
  scope: AutomationScope;
  description: string;
  granted: boolean;
  available: boolean;
  granted_at: IsoDateTime | null;
  revoked_at: IsoDateTime | null;
}

// ----------------------------------------------------------------------------- resumes

export type ExtractionStatus = "pending" | "processing" | "completed" | "failed";

export interface ResumeVersionSummary {
  id: Uuid;
  version_number: number;
  kind: "original_upload" | "tailored";
  original_filename: string;
  content_type: string;
  size_bytes: number;
  scan_status: "clean" | "scan_skipped";
  extraction_status: ExtractionStatus;
  extraction_error_code: string;
  extraction_warnings: unknown[];
  page_count: number | null;
  facts_imported: number;
  extracted_at: IsoDateTime | null;
  created_at: IsoDateTime;
}

export interface ResumeVersionDetail extends ResumeVersionSummary {
  resume: Uuid;
  extractor_version: string;
  extracted_text: string;
  extraction_result: unknown;
}

export interface UploadResult extends ResumeVersionSummary {
  resume: Uuid;
  duplicate: boolean;
}

export interface Resume {
  id: Uuid;
  title: string;
  is_master: boolean;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
  latest_version: ResumeVersionSummary | null;
}

export interface ResumeDetail extends Resume {
  versions: ResumeVersionSummary[];
}

// ----------------------------------------------------------------------------- resume tailoring
// Contract: /api/v1/resumes/document/, tailor/, generations/*.

export const PAGE_SIZES = ["A4", "LETTER"] as const;
export type PageSize = (typeof PAGE_SIZES)[number];

/** Where a piece of text came from: copied from a verified fact, or rephrased from one. */
export type ContentSource = "original" | "rephrased";

export const RESUME_SECTION_KEYS = [
  "skills",
  "experience",
  "internships",
  "projects",
  "education",
  "certifications",
  "achievements",
] as const;
export type ResumeSectionKey = (typeof RESUME_SECTION_KEYS)[number];

export interface ResumeContact {
  name: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  links: Array<{ kind: string; url: string }>;
}

export interface ResumeDocumentSummary {
  text: string;
  fact_ids: Uuid[];
  source: ContentSource;
}

export interface ResumeBullet {
  id: string;
  text: string;
  fact_id: Uuid;
  source: ContentSource;
  /** The verified wording when `source` is "rephrased". */
  original_text: string | null;
}

/** One entry in a section. In the skills section: one item per category, heading = category, tags = skills. */
export interface ResumeItem {
  id: string;
  fact_id: Uuid | null;
  heading: string;
  subheading: string | null;
  meta: string | null;
  url: string | null;
  bullets: ResumeBullet[];
  tags: string[];
}

export interface ResumeSection {
  key: ResumeSectionKey;
  title: string;
  items: ResumeItem[];
}

export interface ResumeDocument {
  page_size: PageSize;
  contact: ResumeContact;
  summary: ResumeDocumentSummary | null;
  sections: ResumeSection[];
}

export interface ResumeLayout {
  page_count: number;
  page_limit: number;
  font_size_pt: number;
  margin_in: number;
  fits: boolean;
}

export interface MasterDocumentResponse {
  document: ResumeDocument;
  layout: ResumeLayout;
  profile_version: number;
  /** Number of verified facts the document was built from. */
  verified_facts: number;
}

export const CHANGE_TYPES = [
  "section_reordered",
  "item_reordered",
  "item_removed",
  "bullet_removed",
  "bullet_reordered",
  "bullet_rephrased",
  "skills_reordered",
  "summary_rephrased",
] as const;
export type ChangeType = (typeof CHANGE_TYPES)[number];

export interface ResumeChange {
  id: string;
  order: number;
  type: ChangeType;
  section: string | null;
  target_id: string | null;
  before: string | null;
  after: string | null;
  reason: string;
  fact_ids: Uuid[];
  source: NarrativeSource;
  reverted: boolean;
  revertible: boolean;
}

export type KeywordImportance = "required" | "preferred";

export interface KeywordCoverageEntry {
  keyword: string;
  importance: KeywordImportance;
  in_profile: boolean;
  in_original: boolean;
  in_tailored: boolean;
}

/** Fractions from 0 to 1. */
export interface CoveragePair {
  original: number;
  tailored: number;
}

export interface KeywordCoverage {
  keywords: KeywordCoverageEntry[];
  required_coverage: CoveragePair;
  preferred_coverage: CoveragePair;
  /** Job keywords that are not in the verified profile. They are never added to the resume. */
  gaps: string[];
  stuffing: { max_repeats: number; passed: boolean };
}

export const QUALITY_GATE_KEYS = [
  "factual_accuracy",
  "skills_authenticity",
  "experience_consistency",
  "date_consistency",
  "keyword_relevance",
  "grammar",
  "ats_readability",
  "page_count",
  "professional_formatting",
] as const;
export type QualityGateKey = (typeof QUALITY_GATE_KEYS)[number];

export type GateSeverity = "block" | "warn" | "info";

export interface QualityGate {
  key: string;
  label: string;
  passed: boolean;
  severity: GateSeverity;
  findings: string[];
}

export interface QualityReport {
  passed: boolean;
  gates: QualityGate[];
}

export const GENERATION_STATUSES = ["pending", "running", "completed", "failed", "blocked"] as const;
export type GenerationStatus = (typeof GENERATION_STATUSES)[number];

export type TailorDecision = "reuse_original" | "tailored";

export interface GenerationJobRef {
  id: Uuid;
  title: string;
  company_name: string;
}

export interface TailorOptions {
  page_limit: number;
  page_size: PageSize;
}

export interface ResumeGeneration {
  id: Uuid;
  status: GenerationStatus;
  /** Null when the job was deleted after the generation. */
  job: GenerationJobRef | null;
  profile_version: number;
  options: TailorOptions;
  decision: TailorDecision | null;
  decision_reason: string;
  document: ResumeDocument | null;
  original_document: ResumeDocument | null;
  changes: ResumeChange[];
  keyword_coverage: KeywordCoverage | null;
  quality: QualityReport | null;
  layout: ResumeLayout | null;
  original_layout: ResumeLayout | null;
  provider: { name: string; model: string; is_mock: boolean };
  rephrasing_source: "llm" | "none";
  accepted_at: IsoDateTime | null;
  saved_version_id: Uuid | null;
  workflow_id: Uuid | null;
  error: { code: string; message: string } | null;
  created_at: IsoDateTime;
  completed_at: IsoDateTime | null;
}

export interface ResumeGenerationSummary {
  id: Uuid;
  status: GenerationStatus;
  job: GenerationJobRef | null;
  decision: TailorDecision | null;
  quality_passed: boolean | null;
  page_count: number | null;
  changes_count: number;
  accepted_at: IsoDateTime | null;
  created_at: IsoDateTime;
}

export interface TailorInput {
  job_id: Uuid;
  /** 1-4; the server falls back to the profile's resume_page_limit. */
  page_limit?: number;
  page_size?: PageSize;
  /** Generate again even when a generation with the same options exists. */
  force?: boolean;
}

export interface GenerationListQuery {
  job_id?: Uuid;
  status?: GenerationStatus;
  accepted?: boolean;
  page?: number;
}

export type ExportFormat = "pdf" | "docx";

// ----------------------------------------------------------------------------- dashboard

export interface PipelineMetric {
  value: number | null;
  tracked: boolean;
}

export interface DashboardSummary {
  profile: {
    email_verified: boolean;
    onboarding_step: number;
    onboarding_completed: boolean;
    experience_level: ExperienceLevel | null;
    profile_version: number;
  };
  /** `tailored`: accepted tailored resume versions. */
  resumes: { count: number; latest_extraction_status: ExtractionStatus | null; tailored: number };
  facts: Record<FactStatus, number>;
  search_profiles: number;
  pipeline: Record<string, PipelineMetric>;
  next_actions: Array<{ code: string; title: string; href: string }>;
  recent_activity: Array<{ action: string; label: string; created_at: IsoDateTime }>;
}

// ----------------------------------------------------------------------------- jobs

export type JobWorkMode = "remote" | "hybrid" | "onsite" | "unknown";
export const JOB_STATUSES = ["active", "stale", "closed", "unknown"] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];
export const JOB_USER_STATES = ["discovered", "saved", "rejected"] as const;
export type JobUserState = (typeof JOB_USER_STATES)[number];
export type FreshnessStatus = "new" | "recent" | "older" | "unknown_posting_date";
export type SalaryPeriod = "year" | "month" | "hour";

export interface JobSalary {
  min: number | null;
  max: number | null;
  currency: string | null;
  period: SalaryPeriod | null;
  text: string | null;
}

export interface Job {
  id: Uuid;
  title: string;
  company_name: string;
  location_text: string;
  work_mode: JobWorkMode;
  employment_type: string | null;
  experience: { min_years: number | null; max_years: number | null; text: string | null };
  salary: JobSalary | null;
  skills: string[];
  source: { key: string; name: string; is_mock: boolean };
  sources_count: number;
  apply_url: string | null;
  source_url: string | null;
  posted_at: IsoDateTime | null;
  first_discovered_at: IsoDateTime;
  last_verified_at: IsoDateTime | null;
  freshness: { status: FreshnessStatus; age_days: number | null; is_stale: boolean };
  status: JobStatus;
  user_state: JobUserState;
  excluded_company: boolean;
  has_probable_duplicates: boolean;
  /** Latest match evaluation, or null when the job has not been evaluated. */
  match: JobMatchSummary | null;
  created_at: IsoDateTime;
}

export interface JobSourceReference {
  source_key: string;
  source_name: string;
  external_id: string;
  source_url: string | null;
  fetched_at: IsoDateTime;
}

export interface ProbableDuplicate {
  id: Uuid;
  title: string;
  company_name: string;
  score: number;
  reasons: string[];
}

export interface JobDetail extends Job {
  description_text: string;
  rejection_reason: string | null;
  source_references: JobSourceReference[];
  probable_duplicates: ProbableDuplicate[];
}

export interface ImportUrlResult extends JobDetail {
  duplicate: boolean;
}

export interface ManualJobInput {
  title: string;
  company_name: string;
  location_text?: string;
  work_mode?: JobWorkMode;
  description_text: string;
  apply_url?: string;
  posted_at?: string;
}

export interface JobSource {
  key: string;
  name: string;
  source_type: string;
  permission_status: string;
  access_method: string;
  docs_url: string | null;
  terms_url: string | null;
  terms_reviewed_at: IsoDateTime | null;
  rate_limit_per_minute: number | null;
  requires_board_token: boolean;
  setup_hint: string | null;
  available: boolean;
  is_mock: boolean;
}

export interface BoardSubscription {
  id: Uuid;
  source_key: string;
  board_token: string;
  company_name: string;
  created_at: IsoDateTime;
}

export interface BoardSubscriptionInput {
  source_key: string;
  board_token: string;
  company_name?: string;
}

export interface JobSearchInput {
  search_profile_id?: Uuid;
  keywords?: string[];
  locations?: string[];
  freshness_days?: number;
  sources?: string[];
}

export type SearchRunStatus = "pending" | "running" | "completed" | "completed_with_errors" | "failed";

export interface SearchRunSource {
  key: string;
  status: "completed" | "failed" | "skipped";
  fetched: number;
  new: number;
  duplicates: number;
  error_code: string | null;
  error_message: string | null;
}

export interface SearchRun {
  id: Uuid;
  status: SearchRunStatus;
  query: Record<string, unknown>;
  sources: SearchRunSource[];
  totals: { fetched: number; new: number; updated: number; duplicates: number };
  started_at: IsoDateTime | null;
  completed_at: IsoDateTime | null;
  created_at: IsoDateTime;
}

// ----------------------------------------------------------------------------- agents
// Contract: /api/v1/agent/* and /api/v1/jobs/{id}/match/.

export const MATCH_CATEGORIES = ["strong", "good", "partial", "poor", "eligibility_unclear"] as const;
export type MatchCategory = (typeof MATCH_CATEGORIES)[number];
export type Confidence = "high" | "medium" | "low";
export type NarrativeSource = "llm" | "deterministic";

export interface JobMatchSummary {
  score: number;
  category: MatchCategory;
  computed_at: IsoDateTime;
}

export interface MatchComponent {
  key: string;
  label: string;
  weight: number;
  score: number;
  evidence: string[];
}

export interface MatchReport {
  job_id: Uuid;
  score: number;
  category: MatchCategory;
  components: MatchComponent[];
  matched_skills: string[];
  missing_required_skills: string[];
  missing_preferred_skills: string[];
  experience: {
    required_min_years: number | null;
    required_max_years: number | null;
    candidate_years: number | null;
    fit: "meets" | "below" | "above" | "unknown";
    detail: string;
  };
  location: { fit: boolean | null; detail: string };
  salary: { fit: boolean | null; detail: string };
  eligibility_concerns: string[];
  reasons_for: string[];
  reasons_against: string[];
  confidence: Confidence;
  explanation: string;
  explanation_source: NarrativeSource;
  cited_fact_ids: Uuid[];
  profile_version: number;
  computed_at: IsoDateTime;
  disclaimer: string;
}

export const WORKFLOW_STATUSES = [
  "planning",
  "running",
  "completed",
  "completed_with_errors",
  "failed",
  "cancelled",
] as const;
export type WorkflowStatus = (typeof WORKFLOW_STATUSES)[number];

export const STAGE_STATUSES = ["pending", "running", "completed", "failed", "skipped"] as const;
export type StageStatus = (typeof STAGE_STATUSES)[number];

/** Stage keys in display order. `later_steps` stands for steps that are not built yet and is skipped. */
export const WORKFLOW_STAGE_KEYS = [
  "understanding_request",
  "loading_profile",
  "searching_jobs",
  "removing_duplicates",
  "evaluating_matches",
  "customizing_resumes",
  "quality_checks",
  "compiling_report",
  "later_steps",
] as const;
export type WorkflowStageKey = (typeof WORKFLOW_STAGE_KEYS)[number];

export interface WorkflowStage {
  key: string;
  label: string;
  status: StageStatus;
}

export const TASK_STATUSES = [
  "pending",
  "running",
  "completed",
  "failed",
  "retry_scheduled",
  "blocked",
  "awaiting_approval",
  "cancelled",
  "skipped",
] as const;
export type TaskStatus = (typeof TASK_STATUSES)[number];

export interface SearchIntent {
  roles: string[];
  alternative_roles: string[];
  locations: string[];
  work_modes: string[];
  experience_levels: string[];
  max_years_experience: number | null;
  freshness_days: number | null;
  target_count: number | null;
  company_include: string[];
  company_exclude: string[];
  skip_applied: boolean;
  required_skills: string[];
  preferred_skills: string[];
  outcomes: string[];
  notes: string | null;
}

export interface TokenCost {
  input_tokens: number;
  output_tokens: number;
  /** Decimal string, e.g. "0.0123". */
  estimated_cost_usd: string;
}

export interface WorkflowSummary {
  id: Uuid;
  title: string;
  status: WorkflowStatus;
  user_message: string;
  intent: SearchIntent | null;
  intent_source: "llm" | "rules" | null;
  stages: WorkflowStage[];
  progress: { completed: number; total: number };
  provider: { name: string; model: string; is_mock: boolean };
  cost: TokenCost;
  created_at: IsoDateTime;
  started_at: IsoDateTime | null;
  completed_at: IsoDateTime | null;
}

export interface TaskError {
  code: string;
  message: string;
  retryable: boolean;
}

export interface TaskLlmUsage {
  provider: string;
  model: string;
  is_mock: boolean;
  input_tokens: number;
  output_tokens: number;
}

export interface AgentTask {
  id: Uuid;
  key: string;
  agent_name: string;
  agent_title: string;
  title: string;
  stage: string;
  status: TaskStatus;
  depends_on: Uuid[];
  attempt: number;
  max_attempts: number;
  started_at: IsoDateTime | null;
  completed_at: IsoDateTime | null;
  duration_ms: number | null;
  summary: string;
  output_preview: Record<string, unknown> | null;
  error: TaskError | null;
  llm: TaskLlmUsage | null;
}

/**
 * Tasks listed outside a workflow (activity feed). The contract's Task has no workflow id;
 * when the server includes one, the UI links to the workflow.
 */
export interface ActivityTask extends AgentTask {
  workflow_id?: Uuid | null;
}

export interface ReportTopMatch {
  job_id: Uuid;
  title: string;
  company_name: string;
  location_text: string;
  work_mode: JobWorkMode;
  apply_url: string | null;
  posted_at: IsoDateTime | null;
  freshness_status: FreshnessStatus;
  score: number;
  category: MatchCategory;
  matched_skills: string[];
  missing_required_skills: string[];
  reasons_for: string[];
  reasons_against: string[];
  explanation: string;
  explanation_source: NarrativeSource;
  confidence: Confidence;
}

export interface ReportSource {
  key: string;
  name: string;
  status: string;
  fetched: number;
  new: number;
  error_code: string | null;
  error_message: string | null;
}

/** A resume the workflow prepared for a shortlisted job. */
export interface ReportDocument {
  job_id: Uuid;
  title: string;
  company_name: string;
  generation_id: Uuid;
  decision: TailorDecision | null;
  quality_passed: boolean | null;
  page_count: number | null;
  changes_count: number;
  gaps: string[];
}

export interface WorkflowReport {
  headline: string;
  overview: string;
  narrative_source: NarrativeSource;
  interpretation: {
    roles: string[];
    locations: string[];
    work_modes: string[];
    experience: string | null;
    freshness_days: number | null;
    target_count: number | null;
    skills: string[];
    notes: string | null;
  };
  stats: {
    sources_searched: number;
    sources_failed: number;
    jobs_fetched: number;
    new_jobs: number;
    duplicates_removed: number;
    filtered_out: number;
    evaluated: number;
    shortlisted: number;
  };
  top_matches: ReportTopMatch[];
  other_evaluated: Array<{
    job_id: Uuid;
    title: string;
    company_name: string;
    score: number;
    category: MatchCategory;
    primary_reason: string;
  }>;
  filtered_out: Array<{ job_id: Uuid; title: string; company_name: string; reason: string }>;
  skill_gaps: Array<{ skill: string; jobs_requiring: number }>;
  sources: ReportSource[];
  qa: { passed: boolean; checks: Array<{ name: string; passed: boolean; detail: string }> };
  recommendations: string[];
  limitations: string[];
  skipped_outcomes: Array<{ outcome: string }>;
  next_steps: Array<{ title: string; href: string }>;
  /** Prepared resumes. Absent in older reports. */
  documents?: ReportDocument[];
  cost: TokenCost;
  generated_at: IsoDateTime;
}

export interface WorkflowDetail extends WorkflowSummary {
  tasks: AgentTask[];
  report: WorkflowReport | null;
  error: { code: string; message: string } | null;
  conversation_id: Uuid | null;
}

export const WORKFLOW_EVENT_TYPES = [
  "workflow.status",
  "task.status",
  "task.progress",
  "workflow.report",
  "message",
] as const;
export type WorkflowEventType = (typeof WORKFLOW_EVENT_TYPES)[number];

export interface WorkflowEvent {
  sequence: number;
  type: WorkflowEventType;
  task_id: Uuid | null;
  agent_name: string | null;
  // Event payloads are JSON objects; lib/workflow-state.ts narrows each field before use.
  payload: Record<string, unknown>;
  created_at: IsoDateTime;
}

export interface WorkflowEventsPage {
  events: WorkflowEvent[];
  next_after: number;
  workflow_status: WorkflowStatus;
}

export type MessageRole = "user" | "assistant" | "system";

export interface ChatMessage {
  id: Uuid;
  role: MessageRole;
  content: string;
  workflow_id: Uuid | null;
  created_at: IsoDateTime;
}

export interface ChatInput {
  message: string;
  conversation_id?: Uuid;
  search_profile_id?: Uuid;
}

export interface ChatResponse {
  conversation_id: Uuid;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  /** Null when the assistant needs a clarification before starting a workflow. */
  workflow: WorkflowSummary | null;
}

export interface ConversationSummary {
  id: Uuid;
  title: string;
  last_message_at: IsoDateTime | null;
  created_at: IsoDateTime;
}

export interface ConversationDetail {
  id: Uuid;
  title: string;
  messages: ChatMessage[];
  created_at: IsoDateTime;
}

export type AgentKind = "deterministic" | "llm" | "hybrid";
export type AgentRuntimeStatus = "idle" | "running" | "waiting" | "failed";

export interface AgentActivityEntry {
  name: string;
  title: string;
  kind: AgentKind;
  status: AgentRuntimeStatus;
  current_task: ActivityTask | null;
  last_completed_at: IsoDateTime | null;
  /** 0-1 fraction, or null when there were no runs. */
  success_rate_7d: number | null;
  runs_7d: number;
}

export interface AgentActivity {
  workflows_running: number;
  agents: AgentActivityEntry[];
  recent_tasks: ActivityTask[];
}

export interface AgentDefinition {
  name: string;
  title: string;
  description: string;
  kind: AgentKind;
  permissions: string[];
  timeout_s: number;
  max_attempts: number;
  enabled: boolean;
  /** False for agents that are not built yet. */
  available: boolean;
}

export interface AgentSettings {
  enabled_agents: string[];
  enabled_sources: string[];
  max_jobs_per_run: number;
  min_match_score: number;
  max_shortlist: number;
  /** 0-10; 0 turns resume tailoring off. */
  max_tailored_resumes: number;
  llm_explanations_enabled: boolean;
  daily_token_budget: number;
  concurrency: number;
}

export interface AgentUsage {
  provider: {
    name: string;
    model_fast: string;
    model_standard: string;
    is_mock: boolean;
    configured: boolean;
  };
  totals: TokenCost;
  by_agent: Array<TokenCost & { agent_name: string; calls: number }>;
  by_day: Array<TokenCost & { date: string }>;
  today_tokens: number;
  daily_token_budget: number;
}

export interface WorkflowListQuery {
  page?: number;
  status?: WorkflowStatus;
}

// ----------------------------------------------------------------------------- applications

export const APPLICATION_STATUSES = [
  "shortlisted",
  "preparing",
  "prepared",
  "awaiting_approval",
  "approved",
  "submission_in_progress",
  "submission_unconfirmed",
  "submitted",
  "application_received",
  "assessment",
  "interview_scheduled",
  "interview_completed",
  "offer_received",
  "rejected",
  "withdrawn",
  "failed",
] as const;
export type ApplicationStatus = (typeof APPLICATION_STATUSES)[number];
export type ApplicationReadiness = "not_prepared" | "needs_input" | "blocked" | "ready_for_review";
export type ApplicationAction =
  | "prepare"
  | "edit_answers"
  | "edit_cover_letter"
  | "approve"
  | "revoke_approval"
  | "reject"
  | "withdraw"
  | "mark_submitted"
  | "update_status"
  | "delete"
  | "relink"
  | "confirm_separate"
  | "report_past_submission";

export interface ApplicationSummary {
  id: Uuid;
  reference: string;
  job_id: Uuid | null;
  job_title: string;
  company_name: string;
  location_text: string;
  status: ApplicationStatus;
  application_url: string;
  source: string;
  match_score: number | null;
  readiness: ApplicationReadiness;
  duplicate_warning: string | null;
  next_followup_at: IsoDateTime | null;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
  submitted_at: IsoDateTime | null;
}

export type QuestionFieldType =
  | "text"
  | "email"
  | "phone"
  | "url"
  | "textarea"
  | "select"
  | "checkbox"
  | "radio"
  | "file"
  | "number"
  | "date";

export type AnswerClassification =
  | "verified_profile_value"
  | "user_confirmed_value"
  | "requires_user_input"
  | "sensitive_confirmation_required"
  | "unsupported_field"
  | "optional_unanswered";

export interface ApplicationQuestion {
  id: Uuid;
  key: string;
  label: string;
  field_type: QuestionFieldType;
  required: boolean;
  sensitive: boolean;
  options: string[];
  order: number;
  answer: {
    text: string;
    source: "verified_profile" | "user" | "none";
    classification: AnswerClassification;
    requires_confirmation: boolean;
    confirmed_at: IsoDateTime | null;
    verified_fact_ids: Uuid[];
  };
}

export interface ApplicationDocument {
  id: Uuid;
  type: "resume" | "cover_letter";
  version: number;
  status: "draft" | "approved";
  checksum: string;
  resume_version_id: Uuid | null;
  generation_id: Uuid | null;
  created_at: IsoDateTime;
  approved_at: IsoDateTime | null;
}

export type CoverLetterTone = "professional" | "enthusiastic" | "direct";
export type CoverLetterLength = "short" | "standard";

export interface CoverLetter {
  id: Uuid;
  version: number;
  text: string;
  tone: CoverLetterTone;
  length: CoverLetterLength;
  source: "template" | "llm" | "user";
  quality_passed: boolean;
  findings: string[];
  created_at: IsoDateTime;
}

export interface ApplicationCheck {
  key: string;
  label: string;
  passed: boolean;
  severity: "block" | "warn";
  findings: string[];
  /** Which part of the application the check belongs to. Absent on older server responses. */
  document?: "resume" | "cover_letter" | "answers" | "job" | "application";
}

export interface ApplicationQuality {
  passed: boolean;
  blocking_findings: string[];
  warnings: string[];
  checks: ApplicationCheck[];
  validated_at: IsoDateTime;
}

export interface ApplicationApproval {
  id: Uuid;
  status: "active" | "revoked" | "expired" | "invalidated" | "used";
  approved_at: IsoDateTime;
  expires_at: IsoDateTime;
  revoked_at: IsoDateTime | null;
  document_versions: string[];
}

export interface ApplicationHistory {
  previous_status: string | null;
  new_status: string;
  change_source: "user" | "agent" | "system";
  reason: string;
  created_at: IsoDateTime;
}

export interface SubmissionAttempt {
  id: Uuid;
  attempt_number: number;
  channel: string;
  status: string;
  attempted_at: IsoDateTime;
  confirmation_reference: string;
  failure_message: string;
  /** Reported by the user after the fact. Absent from older responses. */
  retrospective?: boolean;
}

export type DuplicateLevel = "none" | "possible" | "strong";

export interface DuplicateMatch {
  application_id: Uuid;
  job_title: string;
  company_name: string;
  location_text: string;
  status: string;
  reason: string;
}

export interface ApplicationDuplicate {
  level: DuplicateLevel;
  message: string;
  matches: DuplicateMatch[];
}

export type ListingState = "open" | "stale" | "closed" | "unavailable";

export interface ListingCandidate {
  job_id: Uuid;
  title: string;
  company_name: string;
  location_text: string;
  apply_url: string;
}

export interface ApplicationListing {
  state: ListingState;
  job_id: Uuid | null;
  last_verified_at: IsoDateTime | null;
  posted_at: IsoDateTime | null;
  message: string;
  candidates: ListingCandidate[];
}

export interface ApplicationApprovalState {
  status: "none" | ApplicationApproval["status"];
  approved_at: IsoDateTime | null;
  expires_at: IsoDateTime | null;
  reason: string;
}

export interface ApplicationPreparation {
  stale: boolean;
  attempts: number;
  last_error: string;
}

export interface ApplicationDetail extends ApplicationSummary {
  user_notes: string;
  resume: { version_id: Uuid | null; generation_id: Uuid | null; filename: string | null } | null;
  match: {
    score: number;
    category: string;
    reasons_for: string[];
    reasons_against: string[];
    missing_required_skills: string[];
  } | null;
  questions: ApplicationQuestion[];
  documents: ApplicationDocument[];
  cover_letter: CoverLetter | null;
  quality: ApplicationQuality | null;
  approvals: ApplicationApproval[];
  history: ApplicationHistory[];
  submission_attempts: SubmissionAttempt[];
  missing_fields: string[];
  blockers: string[];
  warnings: string[];
  allowed_actions: ApplicationAction[];
  review_checksum: string;
  listing?: ApplicationListing;
  approval_state?: ApplicationApprovalState;
  preparation?: ApplicationPreparation;
  duplicate?: ApplicationDuplicate;
}

export interface ApplicationMetrics {
  counts: Partial<Record<ApplicationStatus, number>>;
  total: number;
}

export interface NewQuestionInput {
  label: string;
  field_type: QuestionFieldType;
  required: boolean;
  options?: string[];
}

export interface AnswerInput {
  question_id: Uuid;
  text: string;
  confirm: boolean;
}

export type ReportableStatus = Extract<
  ApplicationStatus,
  | "application_received"
  | "assessment"
  | "interview_scheduled"
  | "interview_completed"
  | "offer_received"
  | "rejected"
  | "submitted"
>;
