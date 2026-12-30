"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { useAgentDefinitions, useAgentSettings, useUpdateAgentSettings } from "@/hooks/agent";
import { useJobSources } from "@/hooks/jobs";
import {
  isAgentToggleable,
  isSourceToggleable,
  NUMERIC_SETTING_LABELS,
  SETTINGS_LIMITS,
  settingsToForm,
  toggleName,
  validateAgentSettings,
  type AgentSettingsForm,
  type NumericSettingKey,
} from "@/lib/agent-settings";
import { CURRENT_PHASE } from "@/lib/agent-format";
import { isApiError } from "@/lib/api/errors";
import type { AgentDefinition, AgentSettings, JobSource } from "@/lib/types";
import type { FieldErrors } from "@/lib/validation";

import { PageHeader } from "../common/page-header";
import { ErrorState, MutationError } from "../common/query-state";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Checkbox } from "../ui/checkbox";
import { Field, Fieldset } from "../ui/field";
import { Icon } from "../ui/icons";
import { Input } from "../ui/input";
import { SkeletonList } from "../ui/skeleton";
import { Switch } from "../ui/switch";
import { UsagePanel } from "./usage-panel";

const HINTS: Record<NumericSettingKey, string> = {
  max_jobs_per_run: "How many jobs the search agents may fetch in one workflow (1–200).",
  min_match_score: "Jobs scoring below this are not shortlisted (0–100).",
  max_shortlist: "The most jobs a report shortlists (1–50).",
  max_tailored_resumes:
    "Resumes tailored for the top shortlisted jobs in one workflow (0–10). 0 turns off resume tailoring.",
  concurrency: "How many agent tasks may run at the same time (1–8).",
  daily_token_budget: "AI tokens allowed per day across all workflows. 0 or more.",
};

const NUMERIC_ORDER: NumericSettingKey[] = [
  "max_jobs_per_run",
  "min_match_score",
  "max_shortlist",
  "max_tailored_resumes",
  "concurrency",
  "daily_token_budget",
];

function agentNote(agent: AgentDefinition): string | undefined {
  if (agent.phase > CURRENT_PHASE) return `Available in Phase ${agent.phase}.`;
  if (!agent.enabled) return "Not available on this server.";
  return agent.description || undefined;
}

function sourceNote(source: JobSource): string | undefined {
  if (!source.available) return "Not available.";
  if (source.is_mock) return "Demo data for trying CareerPilot.";
  return undefined;
}

function SettingsForm({
  initial,
  agents,
  sources,
}: {
  initial: AgentSettings;
  agents: readonly AgentDefinition[];
  sources: readonly JobSource[];
}) {
  const save = useUpdateAgentSettings();
  const [form, setForm] = useState<AgentSettingsForm>(() => settingsToForm(initial));
  const [errors, setErrors] = useState<FieldErrors>({});
  const [saved, setSaved] = useState(false);
  const serverErrors = isApiError(save.error) ? save.error.fieldErrors : {};
  const errorFor = (key: string) => errors[key] ?? serverErrors[key]?.join(" ");

  function patch(next: Partial<AgentSettingsForm>) {
    setForm((current) => ({ ...current, ...next }));
    setSaved(false);
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = validateAgentSettings(form, {
      agents: agents.map((a) => a.name),
      sources: sources.map((s) => s.key),
    });
    setErrors(result.errors);
    if (!result.value) return;
    save.mutate(result.value, {
      onSuccess: (settings) => {
        setForm(settingsToForm(settings));
        setSaved(true);
      },
    });
  }

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-6">
      <Fieldset
        legend="Agents"
        hint="Turn off an agent to skip its step. Later-phase agents are listed for reference."
        error={errorFor("enabled_agents")}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          {agents.map((agent) => {
            const toggleable = isAgentToggleable(agent);
            return (
              <Checkbox
                key={agent.name}
                label={
                  <span className="inline-flex flex-wrap items-center gap-1.5">
                    {agent.title}
                    {agent.phase > CURRENT_PHASE ? <Badge tone="primary">Phase {agent.phase}</Badge> : null}
                  </span>
                }
                description={agentNote(agent)}
                disabled={!toggleable || save.isPending}
                checked={toggleable && form.enabled_agents.includes(agent.name)}
                onChange={(e) =>
                  patch({ enabled_agents: toggleName(form.enabled_agents, agent.name, e.target.checked) })
                }
              />
            );
          })}
        </div>
      </Fieldset>

      <Fieldset
        legend="Job sources"
        hint="Sources the search agents may use."
        error={errorFor("enabled_sources")}
      >
        {sources.length === 0 ? (
          <p className="text-sm text-muted-foreground">No sources are configured on the server.</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {sources.map((source) => {
              const toggleable = isSourceToggleable(source);
              return (
                <Checkbox
                  key={source.key}
                  label={source.name}
                  description={sourceNote(source)}
                  disabled={!toggleable || save.isPending}
                  checked={toggleable && form.enabled_sources.includes(source.key)}
                  onChange={(e) =>
                    patch({ enabled_sources: toggleName(form.enabled_sources, source.key, e.target.checked) })
                  }
                />
              );
            })}
          </div>
        )}
      </Fieldset>

      <div className="grid gap-4 sm:grid-cols-2">
        {NUMERIC_ORDER.map((key) => (
          <Field
            key={key}
            label={NUMERIC_SETTING_LABELS[key]}
            hint={HINTS[key]}
            error={errorFor(key)}
            required
          >
            {(c) => (
              <Input
                {...c}
                type="number"
                inputMode="numeric"
                min={SETTINGS_LIMITS[key].min}
                max={
                  SETTINGS_LIMITS[key].max === Number.MAX_SAFE_INTEGER ? undefined : SETTINGS_LIMITS[key].max
                }
                step={1}
                value={form[key]}
                disabled={save.isPending}
                onChange={(e) => patch({ [key]: e.target.value })}
              />
            )}
          </Field>
        ))}
      </div>

      <div className="flex items-start justify-between gap-4 rounded-xl border border-border p-4">
        <div className="grid gap-1">
          <p id="llm-explanations-label" className="text-sm font-medium">
            AI explanations
          </p>
          <p id="llm-explanations-desc" className="text-sm text-muted-foreground">
            Let the AI write match explanations and report summaries. When off, rule-based text is used and no
            tokens are spent on explanations.
          </p>
          {errorFor("llm_explanations_enabled") ? (
            <p className="text-xs font-medium text-danger">{errorFor("llm_explanations_enabled")}</p>
          ) : null}
        </div>
        <Switch
          checked={form.llm_explanations_enabled}
          onCheckedChange={(checked) => patch({ llm_explanations_enabled: checked })}
          aria-labelledby="llm-explanations-label"
          aria-describedby="llm-explanations-desc"
          disabled={save.isPending}
        />
      </div>

      <MutationError error={save.error} title="Could not save the settings" />
      {saved ? (
        <Alert tone="success" live="polite">
          Settings saved. They apply to the next workflow.
        </Alert>
      ) : null}
      <div>
        <Button type="submit" loading={save.isPending}>
          Save settings
        </Button>
      </div>
    </form>
  );
}

export function OrchestratorSettings() {
  const settings = useAgentSettings();
  const agents = useAgentDefinitions();
  const sources = useJobSources();
  const loading = settings.isPending || agents.isPending || sources.isPending;
  const error = settings.error ?? agents.error ?? sources.error;

  return (
    <div className="mx-auto grid max-w-4xl gap-6">
      <div className="grid gap-3">
        <Link
          href="/agents"
          className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <Icon name="chevronLeft" /> Agent Activity
        </Link>
        <PageHeader
          title="Orchestrator settings"
          description="Which agents and sources the assistant uses, how much work one request may do, and how much AI it may spend."
        />
      </div>
      <Alert tone="info" title="No API keys here">
        CareerPilot never asks for AI provider keys in the browser. Keys such as GEMINI_API_KEY live only in
        the server environment.
      </Alert>
      <Card>
        <CardHeader>
          <CardTitle>Workflow limits</CardTitle>
          <CardDescription>Changes apply to workflows started after you save.</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <SkeletonList rows={4} label="Loading settings" />
          ) : error || !settings.data || !agents.data || !sources.data ? (
            <ErrorState
              error={error}
              title="Could not load the settings"
              onRetry={() => {
                void settings.refetch();
                void agents.refetch();
                void sources.refetch();
              }}
            />
          ) : (
            <SettingsForm initial={settings.data} agents={agents.data} sources={sources.data} />
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Usage and cost</CardTitle>
          <CardDescription>AI tokens and estimated cost from the server’s usage ledger.</CardDescription>
        </CardHeader>
        <CardContent>
          <UsagePanel days={7} />
        </CardContent>
      </Card>
    </div>
  );
}
