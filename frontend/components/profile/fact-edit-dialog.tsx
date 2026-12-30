"use client";

import { useId, useState } from "react";

import { useCreateFact, useUpdateFact } from "@/hooks/profile";
import { isApiError } from "@/lib/api/errors";
import {
  emptyFormValues,
  FACT_TYPE_LABELS,
  fromFormValues,
  isFactType,
  toFormValues,
  type FactFormValues,
} from "@/lib/facts";
import { FACT_TYPES, type Fact, type FactType } from "@/lib/types";
import { hasErrors, type FieldErrors } from "@/lib/validation";

import { MutationError } from "../common/query-state";
import { Button } from "../ui/button";
import { Dialog } from "../ui/dialog";
import { Field } from "../ui/field";
import { Select } from "../ui/select";
import { FactForm } from "./fact-form";

/** Server validation errors arrive as {field: [...]} or {payload: {field: [...]}}; map both to form fields. */
function serverFieldErrors(error: unknown): FieldErrors {
  if (!isApiError(error)) return {};
  const out: FieldErrors = {};
  for (const [key, messages] of Object.entries(error.fieldErrors)) {
    const name = key.replace(/^payload\.?/, "") || "_form";
    out[name.split(".")[0] ?? name] = messages.join(" ");
  }
  return out;
}

export function FactEditDialog({
  open,
  onClose,
  fact,
  initialType = "skill",
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  onSaved?: () => void;
  /** Edit this fact; omit to add a new one. */
  fact?: Fact | null;
  initialType?: FactType;
}) {
  const formId = useId();
  const [type, setType] = useState<FactType>(fact?.fact_type ?? initialType);
  const [values, setValues] = useState<FactFormValues>(() =>
    fact ? toFormValues(fact.fact_type, fact.payload) : emptyFormValues(initialType),
  );
  const [errors, setErrors] = useState<FieldErrors>({});
  const create = useCreateFact();
  const update = useUpdateFact();
  const mutation = fact ? update : create;

  function save() {
    const result = fromFormValues(type, values);
    setErrors(result.errors);
    if (hasErrors(result.errors)) return;
    const options = {
      onSuccess: () => {
        onSaved?.();
        onClose();
      },
      onError: (error: unknown) => setErrors(serverFieldErrors(error)),
    };
    if (fact) update.mutate({ id: fact.id, payload: result.payload }, options);
    else create.mutate({ factType: type, payload: result.payload }, options);
  }

  const label = FACT_TYPE_LABELS[type].singular.toLowerCase();
  return (
    <Dialog
      open={open}
      onClose={onClose}
      busy={mutation.isPending}
      size="lg"
      title={fact ? `Edit ${label}` : "Add a profile item"}
      description={
        fact
          ? "Saving marks this item as verified, so CareerPilot may use it."
          : "Items you add yourself are verified immediately."
      }
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button type="submit" form={formId} loading={mutation.isPending}>
            {fact ? "Save and verify" : "Add item"}
          </Button>
        </>
      }
    >
      <form
        id={formId}
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
        className="grid gap-4"
      >
        <MutationError error={mutation.error} title="Could not save" />
        {errors._form ? <p className="text-sm font-medium text-danger">{errors._form}</p> : null}
        {!fact ? (
          <Field label="Type">
            {(control) => (
              <Select
                {...control}
                value={type}
                onChange={(e) => {
                  const next = e.target.value;
                  if (!isFactType(next)) return;
                  setType(next);
                  setValues(emptyFormValues(next));
                  setErrors({});
                }}
              >
                {FACT_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {FACT_TYPE_LABELS[t].singular}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        ) : null}
        <FactForm type={type} values={values} onChange={setValues} errors={errors} />
      </form>
    </Dialog>
  );
}
