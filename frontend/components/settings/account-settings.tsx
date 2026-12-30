"use client";

import { useState, type FormEvent } from "react";

import { useMe, useResendVerification, useUpdateMe } from "@/hooks/account";
import { logoutAll } from "@/lib/api/auth";
import { errorMessage } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";
import type { User } from "@/lib/types";
import { maxLengthError, requiredError } from "@/lib/validation";

import { ErrorState, MutationError } from "../common/query-state";
import { useAuth } from "../providers/auth-provider";
import { Alert } from "../ui/alert";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui/card";
import { Dialog } from "../ui/dialog";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Skeleton } from "../ui/skeleton";

function NameForm({ user }: { user: User }) {
  const update = useUpdateMe();
  const [name, setName] = useState(user.full_name);
  const [error, setError] = useState<string | undefined>();

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = requiredError(name, "Full name") ?? maxLengthError(name, 150, "Full name");
    setError(found);
    if (!found) update.mutate({ full_name: name.trim() });
  }

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-3 sm:max-w-md">
      <MutationError error={update.error} title="Could not save your name" />
      <Field label="Full name" error={error} required>
        {(c) => <Input {...c} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      {update.isSuccess ? (
        <p role="status" className="text-sm text-success">
          Saved.
        </p>
      ) : null}
      <div>
        <Button type="submit" loading={update.isPending} disabled={name.trim() === user.full_name}>
          Save name
        </Button>
      </div>
    </form>
  );
}

export function AccountSettings() {
  const me = useMe();
  const resend = useResendVerification();
  const { leave } = useAuth();
  const [confirmAll, setConfirmAll] = useState(false);
  const [allError, setAllError] = useState<unknown>(null);
  const [allPending, setAllPending] = useState(false);

  async function signOutEverywhere() {
    setAllPending(true);
    setAllError(null);
    try {
      await leave("/sign-in", logoutAll);
    } catch (error) {
      setAllError(error);
      setAllPending(false);
    }
  }

  if (me.isPending) return <Skeleton className="h-80" />;
  if (me.isError) return <ErrorState error={me.error} onRetry={() => me.refetch()} />;
  const user = me.data;

  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Your name</CardTitle>
        </CardHeader>
        <CardContent>
          <NameForm key={user.full_name} user={user} />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Email</CardTitle>
          <CardDescription>Member since {formatDate(user.date_joined)}.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3">
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">{user.email}</span>
            {user.email_verified ? (
              <Badge tone="success">Verified</Badge>
            ) : (
              <Badge tone="warning">Not verified</Badge>
            )}
          </p>
          {!user.email_verified ? (
            <div className="grid gap-2">
              <p className="text-sm text-muted-foreground">
                Verify your email to run job searches. The link in the email expires after one hour.
              </p>
              <div>
                <Button
                  variant="outline"
                  size="sm"
                  loading={resend.isPending}
                  onClick={() => resend.mutate()}
                >
                  Resend verification email
                </Button>
              </div>
              {resend.isSuccess ? (
                <Alert tone="success" live="polite">
                  {resend.data.detail}
                </Alert>
              ) : null}
              {resend.isError ? (
                <Alert tone="danger" live="assertive">
                  {errorMessage(resend.error)}
                </Alert>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Sessions</CardTitle>
          <CardDescription>Sign out on every device and browser, including this one.</CardDescription>
        </CardHeader>
        <CardContent>
          <Button variant="outline" onClick={() => setConfirmAll(true)}>
            Sign out everywhere
          </Button>
        </CardContent>
      </Card>
      <Dialog
        open={confirmAll}
        onClose={() => setConfirmAll(false)}
        busy={allPending}
        size="sm"
        title="Sign out everywhere?"
        description="Every session ends, including this one. You will need to sign in again."
        footer={
          <>
            <Button variant="outline" onClick={() => setConfirmAll(false)} disabled={allPending}>
              Cancel
            </Button>
            <Button onClick={signOutEverywhere} loading={allPending}>
              Sign out everywhere
            </Button>
          </>
        }
      >
        <MutationError error={allError} title="Could not sign out everywhere" />
      </Dialog>
    </div>
  );
}
