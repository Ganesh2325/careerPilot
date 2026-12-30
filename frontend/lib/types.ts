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

// ----------------------------------------------------------------------------- dashboard

export interface PipelineMetric {
  value: number | null;
  tracked: boolean;
  available_in_phase: number;
}

export interface DashboardSummary {
  profile: {
    email_verified: boolean;
    onboarding_step: number;
    onboarding_completed: boolean;
    experience_level: ExperienceLevel | null;
    profile_version: number;
  };
  resumes: { count: number; latest_extraction_status: ExtractionStatus | null };
  facts: Record<FactStatus, number>;
  search_profiles: number;
  pipeline: Record<string, PipelineMetric>;
  next_actions: Array<{ code: string; title: string; href: string }>;
  recent_activity: Array<{ action: string; label: string; created_at: IsoDateTime }>;
}

// ----------------------------------------------------------------------------- jobs (Phase 2)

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
