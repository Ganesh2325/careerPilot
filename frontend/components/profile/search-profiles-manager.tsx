"use client";

import { useIsMutating } from "@tanstack/react-query";
import { useId, useState } from "react";

import {
  SAVE_SEARCH_PROFILE_KEY,
  useDeleteSearchProfile,
  useSaveSearchProfile,
  useSearchProfiles,
} from "@/hooks/preferences";
import { humanize } from "@/lib/format";
import { toSearchProfileInput } from "@/lib/search-profile";
import type { SearchProfile } from "@/lib/types";

import { ErrorState, MutationError } from "../common/query-state";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent } from "../ui/card";
import { Dialog } from "../ui/dialog";
import { EmptyState } from "../ui/empty-state";
import { Icon } from "../ui/icons";
import { SkeletonList } from "../ui/skeleton";
import { SearchProfileEditor } from "./search-profile-editor";

function summary(profile: SearchProfile): string {
  const parts = [
    profile.target_titles.slice(0, 3).join(", "),
    profile.locations.slice(0, 3).join(", "),
    profile.work_modes.map((m) => (m === "onsite" ? "On-site" : humanize(m))).join(", "),
  ].filter(Boolean);
  return parts.join(" · ");
}

export function SearchProfilesManager() {
  const formId = useId();
  const profiles = useSearchProfiles();
  const save = useSaveSearchProfile();
  const remove = useDeleteSearchProfile();
  const [editing, setEditing] = useState<SearchProfile | "new" | null>(null);
  const [deleting, setDeleting] = useState<SearchProfile | null>(null);
  const saving = useIsMutating({ mutationKey: SAVE_SEARCH_PROFILE_KEY }) > 0;

  if (profiles.isPending) return <SkeletonList rows={2} label="Loading search profiles" />;
  if (profiles.isError) return <ErrorState error={profiles.error} onRetry={() => profiles.refetch()} />;
  const list = profiles.data.results;

  return (
    <div className="grid gap-3">
      <div className="flex justify-end">
        <Button size="sm" onClick={() => setEditing("new")}>
          <Icon name="plus" /> New search profile
        </Button>
      </div>
      <MutationError error={save.error ?? remove.error} />
      {list.length === 0 ? (
        <EmptyState
          title="No search profiles yet"
          description="A search profile describes one kind of role you want, such as “Java Backend” or “Data Engineer”."
          action={<Button onClick={() => setEditing("new")}>Create a search profile</Button>}
        />
      ) : (
        <ul className="grid gap-2">
          {list.map((profile) => (
            <li key={profile.id}>
              <Card>
                <CardContent className="flex flex-wrap items-center gap-3 pt-5">
                  <div className="grid min-w-0 flex-1 gap-1">
                    <p className="flex flex-wrap items-center gap-2 font-medium">
                      {profile.name}
                      {profile.is_default ? <Badge tone="primary">Default</Badge> : null}
                      {!profile.is_active ? <Badge>Inactive</Badge> : null}
                    </p>
                    <p className="truncate text-sm text-muted-foreground">
                      {summary(profile) || "No targets set yet"}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {!profile.is_default ? (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={save.isPending}
                        onClick={() =>
                          save.mutate({
                            id: profile.id,
                            input: { ...toSearchProfileInput(profile), is_default: true },
                          })
                        }
                      >
                        Make default
                      </Button>
                    ) : null}
                    <Button size="sm" variant="outline" onClick={() => setEditing(profile)}>
                      Edit
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setDeleting(profile)}
                      aria-label={`Delete ${profile.name}`}
                    >
                      <Icon name="trash" />
                    </Button>
                  </div>
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}

      <Dialog
        open={editing !== null}
        onClose={() => setEditing(null)}
        busy={saving}
        size="xl"
        title={editing === "new" ? "New search profile" : `Edit ${editing?.name ?? ""}`}
        footer={
          <>
            <Button variant="outline" onClick={() => setEditing(null)} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" form={formId} loading={saving}>
              Save
            </Button>
          </>
        }
      >
        {editing !== null ? (
          <SearchProfileEditor
            key={editing === "new" ? "new" : editing.id}
            formId={formId}
            hideActions
            profile={editing === "new" ? null : editing}
            onSaved={() => setEditing(null)}
          />
        ) : null}
      </Dialog>

      <Dialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        busy={remove.isPending}
        size="sm"
        title={`Delete “${deleting?.name ?? ""}”?`}
        description="Companies targeted or excluded only for this profile are deleted with it."
        footer={
          <>
            <Button variant="outline" onClick={() => setDeleting(null)} disabled={remove.isPending}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={remove.isPending}
              onClick={() => deleting && remove.mutate(deleting.id, { onSuccess: () => setDeleting(null) })}
            >
              Delete
            </Button>
          </>
        }
      />
    </div>
  );
}
