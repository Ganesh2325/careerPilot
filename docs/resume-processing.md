# Resume Processing and Tailoring

Status: Phase 4 backend as built. API shapes are in [api-reference.md](api-reference.md#resume-tailoring-phase-4); tables in [database-design.md](database-design.md#phase-4-resume-tailoring); the orchestrator integration in [AGENT_ARCHITECTURE.md section 12](AGENT_ARCHITECTURE.md#12-phase-4-as-built-resume-tailoring).

## 1. Pipeline

```mermaid
flowchart LR
    U[Upload] --> X[Extraction<br/>unverified facts]
    X --> R[User review]
    R --> F[(Verified facts)]
    F --> M[Master document]
    J[Job listing] --> K[Job keywords]
    M --> T[Deterministic tailoring]
    K --> T
    T --> P[Optional AI rephrasing<br/>+ validator]
    P --> G[Nine quality gates]
    G --> L[Layout + PDF / DOCX]
    L --> A[Accept: tailored<br/>ResumeVersion]
```

| Step | Code | Framework |
|---|---|---|
| Extraction | `backend/apps/resumes/extraction/` ([AGENT_ARCHITECTURE.md 5.1](AGENT_ARCHITECTURE.md#51-resume-intelligence-phase-1-deterministic-stage)) | none |
| Master document, keywords, tailoring, rephrase validator, gates | `backend/apps/resumes/tailoring/` | none |
| Layout, PDF, DOCX, plain text | `backend/apps/resumes/rendering/` | none |
| Service, API, Celery task | `backend/apps/resumes/generation.py`, `generation_api.py`, `tasks.py` | Django |
| Orchestrator agent | `backend/apps/agents/agents/tailoring.py` | Django |

The two framework-free packages use only the standard library (plus `pypdf` to read PDFs back in the ATS gate) and are type-checked with `mypy --strict`.

## 2. From upload to verified facts

An upload is validated by content, its text extracted with line numbers, and every extracted item stored as an **unverified** fact with its source span. The user verifies, edits, or rejects each one. Only facts with `status = verified` and no `deleted_at` are read by the tailoring service (`generation.verified_facts`), and the master builder drops anything else it is given as a second line of defense. Extraction never runs on tailored versions (`services.run_extraction` returns early for `kind = tailored`), so a generated PDF cannot feed facts back into the profile.

## 3. The master document

`tailoring/master.py` `build_master(facts, location, page_size)`:

- **Contact:** the first verified `contact_name`, `contact_email`, `contact_phone`, every verified `link`, and the profile's `location`. Nothing else (no headline, no unverified phone).
- **Summary:** the first verified summary.
- **Sections, in order:** Skills, Experience (full-time, newest first), Internships (newest first), Projects (dated ones newest first, otherwise in fact order), Education (newest first), Certifications (newest first), Achievements. Empty sections are left out.
- **Skills:** one item per category with the category label as heading ("Languages", "Frameworks & Libraries", "Databases", "Cloud & DevOps", "AI & ML", "Tools", "Concepts", "Other"). A fact's stored category is used when it is a taxonomy category; otherwise the taxonomy decides (`common/skills.py`). One entry per canonical skill.
- **Items:** experience heading is the title (or the organization), subheading organization and location, meta the date range ("Jan 2024 – Present"). Projects show their technologies as subheading and tags, and their URL. Education shows degree, institution, and grade; details are bullets. Achievements are items without a heading and with one bullet.
- **Ids:** an item's id is its fact id; a bullet's id is `<fact_id>:b<index>` with `index` its position in the verified payload. Every item (except skill categories) and every bullet carries `fact_id`.

## 4. Job keywords

`tailoring/keywords.py` `extract_job_keywords(title, description_text, skills)` reuses the Phase 3 scorer's split (`ai.matching.scoring.split_requirements`): headings such as "Requirements" start required sections, "Nice to have" or "Preferred" start preferred ones, inline "is a plus" marks a sentence as preferred, and skills outside any section count as required. Keywords are canonical taxonomy names, never free text.

For each keyword: `in_profile` (the verified skill universe: skill facts, project technologies, and skills named in any verified text), `in_original` (master document), `in_tailored` (tailored document). `gaps` are the keywords not in the profile. Coverage is the share of required (or preferred) keywords present, 1.0 when there are none. Contact details and URLs are not counted as skill mentions (a GitHub profile link does not claim the skill "GitHub").

## 5. Deterministic tailoring

`tailoring/tailor.py` `plan_tailoring(master, keywords, page_limit, layout_fn)` only reorders or removes. Relevance weights required keywords 2 and preferred 1.

| Operation | Change type | Rule |
|---|---|---|
| Skills inside a category | `skills_reordered` | By relevance, stable. |
| Skill categories | `skills_reordered` (`target_id: "skills"`) | By the summed relevance of their skills. |
| Bullets inside an item | `bullet_reordered` | Experience, internship, project, and education items. Most relevant first, stable. |
| Projects | `item_reordered` | By relevance. Experience, internships, and education are never reordered: they stay reverse-chronological. |
| Projects section | `section_reordered` | Freshers only (`experience_level = fresher`, or no level and no full-time experience): Projects moves above Experience/Internships when the projects match more of the job's keywords. |
| Removal | `item_removed`, `bullet_removed` | Only while the layout does not fit the page limit. Least relevant first; among equals achievements, then certifications, then extra project or education bullets, then extra experience bullets, then whole projects, lowest on the page first. Never removed: experience and education entries, the first bullet of an experience entry, contact details. |

Every change records `before`, `after`, the fact ids involved, and a reason naming the job keywords ("Listed Java first in Languages because the job asks for it."). The stored document is always the replay of the master plus the non-reverted changes (`apply_changes`), so a revert or restore is a recomputation, never a patch.

**Decision.** `reuse_original` when the master already fits the page limit and every reordering is *immaterial*. A reordering is immaterial when it does not raise the relevance of what a reader sees first:

- the number of job keywords among the first three skills shown,
- the relevance of each item's first bullet,
- the relevance of the first project.

Moving a section is always material. A reused generation has no changes and its document equals the master. Otherwise the decision is `tailored` and every reordering (material or not) is applied.

## 6. Optional AI rephrasing

Only for `tailored` generations, and only with a real model (the mock provider never produces rewrites: `rephrasing_source: "none"`). At most one call per generation through `apps/agents/llm.py`, so it is budgeted and recorded in `AgentExecution` and `LLMUsage` (agent `resume_tailoring`).

- **Selection:** up to 8 bullets that mention at least one job keyword, most relevant first.
- **Prompt** (`ai/prompts/resume_rephraser/v1.md`, schema `ResumeRewrites`): the orchestrator's rules, the rephrasing rules, and a structured block with `bullets` (`bullet_id`, `text`) and `keywords` (names). The job description, title, and company are never sent.
- **Validator** (`tailoring/rephrase.py` `validate_rewrite`), deterministic and mandatory. A rewrite is rejected when it adds a number, percentage, currency, or number word not in the original; adds a skill that is not in the original bullet or the item's technologies, or not in the verified skills; adds a capitalized name not in the original or the item's heading and subheading; uses the first person; is longer than 1.4 times the original or 300 characters; adds a leadership or ownership claim the original lacks; or adds a link, email address, or markup.
  The skill rule is stricter than "any verified skill": attaching a real skill to an entry where it was not used is still a false claim.
- Accepted rewrites become `bullet_rephrased` changes (`source: "llm"`, revertible). Rejected ones keep the original and appear as findings in the factual-accuracy gate. If the rewrites would push the document over the page limit, they are all discarded.
- No rephrasing, with the reason in `decision_reason`, when the provider is the mock, `llm_explanations_enabled` is off, the daily token budget cannot cover the system instruction, prompt, and 600 output tokens, or the provider fails.

## 7. Quality gates

`tailoring/gates.py` `run_gates`. Gates re-read the user's current verified facts on every run (generation, revert, restore, accept, and QA review), so un-verifying a fact after generation blocks the accept.

| Key | Label | Severity | Fails when |
|---|---|---|---|
| `factual_accuracy` | Factual accuracy | block | An item or bullet is not linked to a verified fact of this user, a bullet id does not exist in its fact, a bullet's text differs from the verified text and is not a rewrite that passes the validator again, the summary differs, or a contact value is not verified. Rejected AI rewrites are listed here (they do not fail it). |
| `skills_authenticity` | Skills authenticity | block | Any skill mentioned anywhere in the document is not in the verified skill universe, or a skills-section entry is not a verified skill fact. |
| `experience_consistency` | Experience consistency | block | A title, organization, degree, institution, link, or project technology list differs from the verified payload, an entry sits in the wrong section, or a verified experience or education entry is missing. |
| `date_consistency` | Date consistency | block | A date range differs from the verified dates, or Experience, Internships, or Education is not newest first. |
| `keyword_relevance` | Keyword relevance | info, warn, block | Reports required coverage and gaps. A keyword appearing more than 4 times warns; more than 6 times blocks when tailoring made it worse than the master (a master that already repeats a skill from the user's own facts only warns). |
| `grammar` | Grammar | warn | Repeated words, double spaces, a bullet starting in lowercase, unbalanced brackets. |
| `ats_readability` | ATS readability | block | The rendered PDF, read back with `pypdf`, lacks the name, a section heading, or more than 10% of the bullets, or a character had to be replaced with "?". |
| `page_count` | Page count | block | The layout needs more pages than the limit at the smallest allowed font and margins. |
| `professional_formatting` | Professional formatting | warn | No email or name in the header, dates mix month-and-year with year-only, or bullets end inconsistently (some with a period, some without). |

`quality.passed` is false when any block gate fails; the generation is then `blocked` and cannot be accepted (`409 quality_blocked`).

## 8. Rendering

- **Layout** (`rendering/layout.py`): A4 595 × 842 pt or Letter 612 × 792 pt, single column. Name bold 18 pt centered; contact line at body size; section headings bold 11.5 pt uppercase with a rule; item heading bold with the dates right-aligned on the same line; subheading regular; bullets with a hanging indent; skills as "Category: a, b, c". Words are wrapped with Helvetica widths. Page breaks keep a section heading with its first item, an item heading with its first bullet, and each bullet whole.
- **Fit** (`fit`): tries (10.5 pt, 0.7 in), (10.5, 0.6), (10.5, 0.5), (10.25, 0.5), (10, 0.5) and returns the first that fits; otherwise the minimum with `fits: false`. `layout_document` refuses a body font below 10 pt or margins below 0.5 in.
- **PDF** (`rendering/pdf.py`): PDF 1.4 with the standard Type 1 fonts Helvetica and Helvetica-Bold, WinAnsiEncoding, no embedding; every line drawn with `Tj`, so text is selectable and extractable; link annotations for the email and URLs; info dictionary with Title and Producer "CareerPilot"; byte-exact xref table; Flate-compressed content.
- **DOCX** (`rendering/docx.py`): `[Content_Types].xml`, `_rels/.rels`, `word/document.xml`, `word/styles.xml` (Normal, Title, Heading1, Heading2, ListBullet, Hyperlink), `word/numbering.xml` (bullet list), `word/_rels/document.xml.rels` (external hyperlinks), `docProps/core.xml`. One column of paragraphs; no tables, text boxes, images, headers, or footers; page size and margins from the PDF layout; Arial (metric-compatible with Helvetica). The Phase 0 extractor accepts and reads it.
- **Plain text** (`rendering/text.py`): used for keyword checks and stored as the tailored version's `extracted_text`.

## 9. Page-limit policy

1. `page_limit` in the tailor request (1-4), else
2. the profile's `resume_page_limit`, else
3. one page for `fresher`, `early_career`, or an unset experience level, two pages for `mid_level` and `senior`.

Body text never goes below 10 pt and margins never below 0.5 in. When the master does not fit, the least relevant content is removed as in section 5; when it still does not fit, the `page_count` gate blocks and the decision reason says so.

## 10. Accepting and versions

Accept re-runs the gates, renders the PDF, stores it at `users/{uid}/resumes/{uuid}.pdf`, and creates a `ResumeVersion(kind=tailored)` (SHA-256, size, `scan_status=clean`, `extraction_status=completed`, plain-text `extracted_text`, `extraction_result=null`, `facts_imported=0`) under a `Resume(kind=tailored)` titled "{company} – {title}". Later accepts for the same job, for example after reverting a change, add versions to that resume. Tailored resumes cannot become the master and do not take uploads. The uploaded file and its version are never modified.

## 11. Truthfulness guarantees and their tests

| Guarantee | Enforced in | Tests |
|---|---|---|
| Only verified, non-deleted facts reach a document | `generation.verified_facts`, `master.verified_only`, `factual_accuracy` gate | `test_master_uses_only_verified_facts_in_order`, `test_factual_accuracy_fails_on_changed_or_untraceable_text`, `test_accept_saves_a_tailored_version_and_leaves_the_upload_untouched` (unverified upload facts stay out) |
| Missing job skills are gaps, never inserted | Tailoring only reorders or removes; `skills_authenticity` gate | `test_keyword_coverage_reports_gaps_never_inserted`, `test_tailor_reports_missing_skills_as_gaps_and_never_adds_them` (Scenario D, including the PDF and DOCX exports) |
| No new numbers, skills, names, or claims from the model | `validate_rewrite`, re-run by `factual_accuracy` | `test_validator_rejects_unsupported_rewrites`, `test_injected_rewrites_are_rejected_and_originals_kept`, `test_factual_accuracy_fails_on_changed_or_untraceable_text` |
| The model never sees the job description | `rephrase.prompt_data` | `test_prompt_data_holds_only_bullets_and_keywords`, `test_injected_rewrites_are_rejected_and_originals_kept` |
| The mock provider never fakes rewrites | `generation._rephrase` | `test_tailor_reports_missing_skills_as_gaps_and_never_adds_them` (`rephrasing_source: none`) |
| Experience and education keep their order and entries | `tailor._reorder_changes`, `_removal_candidates`, consistency gates | `test_tailoring_reorders_skills_bullets_and_projects_but_never_experience`, `test_removals_only_when_over_the_page_limit`, `test_experience_consistency_fails_on_changed_title_or_missing_entry`, `test_date_consistency_fails_on_changed_dates_or_order` |
| Removals only to fit the page limit | `plan_tailoring` | `test_removals_only_when_over_the_page_limit`, `test_page_limit_one_with_many_projects_removes_and_fits` |
| Reuse the original when it already fits | `plan_tailoring` decision | `test_reuse_original_when_master_already_fits_and_leads_with_keywords`, `test_reuse_original_ignores_immaterial_reordering`, `test_aligned_job_reuses_the_original` (Scenario E) |
| The upload is never modified; no facts imported from generated PDFs | `accept_generation`, `run_extraction` guard | `test_accept_saves_a_tailored_version_and_leaves_the_upload_untouched` |
| Font and margin minimums | `layout_document`, `fit`, `page_count` gate | `test_fit_shrinks_margins_then_font_and_never_below_minimums`, `test_page_count_blocks_when_over_the_limit` |
| Readable by applicant tracking systems | PDF text drawn with `Tj`; `ats_readability` gate | `test_pdf_is_valid_and_text_is_extractable`, `test_docx_round_trips_through_the_phase0_extractor`, `test_ats_readability_fails_on_unsupported_characters` |
| A failing block gate stops acceptance | `accept_generation` | `test_accept_is_blocked_when_a_block_gate_fails` |

## 12. Limitations

- **Fonts:** Helvetica and Helvetica-Bold only, WinAnsi (Windows-1252) characters only. Accented Latin letters work; other scripts (Devanagari, CJK) and emoji are replaced with "?", which fails the ATS gate and blocks acceptance. Embedding a Unicode font needs a TrueType subsetter that is not in the standard library.
- **Layout:** one fixed template (single column, no italics, no colors); widths are computed for Helvetica, and DOCX uses Arial, so Word's line breaks can differ slightly from the PDF's.
- **Keywords** come only from the skill taxonomy in `common/skills.py`; responsibilities and soft skills are not matched.
- **Rephrasing** has been tested only against fake models; no real Gemini call was possible from the build environment. The validator is conservative and can reject harmless rewrites (for example a mid-sentence capitalized word). The summary is never rephrased (`summary_rephrased` is reserved).
- **Grammar** checks are rule-based only.
- **Stuck generations:** a generation left `running` by a crashed worker is not swept; request it again with `force: true`.
