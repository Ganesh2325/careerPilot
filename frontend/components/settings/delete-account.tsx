"use client";

import { useState, type FormEvent } from "react";

import { deleteAccount } from "@/lib/api/account";
import { isApiError } from "@/lib/api/errors";

import { MutationError } from "../common/query-state";
import { useAuth } from "../providers/auth-provider";
import { Button } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { Field } from "../ui/field";
import { Input } from "../ui/input";

export function DeleteAccount() {
  const { leave } = useAuth();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [pending, setPending] = useState(false);

  function close() {
    setOpen(false);
    setPassword("");
    setError(null);
    setFieldError(undefined);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!password) {
      setFieldError("Enter your password to confirm.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      await leave("/?account=deleted", () => deleteAccount(password));
    } catch (e) {
      if (isApiError(e) && (e.fieldErrors.password || e.code.includes("password"))) setFieldError(e.message);
      else setError(e);
      setPending(false);
    }
  }

  return (
    <div className="grid gap-3">
      <p className="text-sm text-muted-foreground">
        Permanently deletes your account, resumes, profile, preferences, and jobs. This cannot be undone.
        Download an export first if you want a copy.
      </p>
      <div>
        <Button variant="danger" onClick={() => setOpen(true)}>
          Delete my account
        </Button>
      </div>
      <Dialog
        open={open}
        onClose={close}
        busy={pending}
        size="sm"
        title="Delete your account?"
        description="Everything in your workspace is deleted. Enter your password to confirm."
        footer={
          <>
            <Button variant="outline" onClick={close} disabled={pending}>
              Cancel
            </Button>
            <Button variant="danger" type="submit" form="delete-account-form" loading={pending}>
              Delete account
            </Button>
          </>
        }
      >
        <form id="delete-account-form" noValidate onSubmit={onSubmit} className="grid gap-3">
          <MutationError error={error} title="Could not delete the account" />
          <Field label="Password" error={fieldError} required>
            {(c) => (
              <Input
                {...c}
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            )}
          </Field>
        </form>
      </Dialog>
    </div>
  );
}
