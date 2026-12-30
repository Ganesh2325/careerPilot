"use client";

import { FACT_FIELDS, type FactFormValues } from "@/lib/facts";
import type { FactType } from "@/lib/types";
import type { FieldErrors } from "@/lib/validation";

import { Checkbox } from "../ui/checkbox";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Select } from "../ui/select";
import { Textarea } from "../ui/textarea";

/** Typed form for one fact payload shape, driven by FACT_FIELDS (lib/facts.ts). */
export function FactForm({
  type,
  values,
  onChange,
  errors,
}: {
  type: FactType;
  values: FactFormValues;
  onChange: (values: FactFormValues) => void;
  errors: FieldErrors;
}) {
  const set = (name: string, value: string | boolean) => onChange({ ...values, [name]: value });
  const isCurrent = values.is_current === true;

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {FACT_FIELDS[type].map((field) => {
        const raw = values[field.name];
        const text = typeof raw === "string" ? raw : "";
        const wide =
          field.kind === "textarea" ||
          field.kind === "lines" ||
          field.kind === "url" ||
          field.kind === "tags";
        if (field.kind === "checkbox") {
          return (
            <Checkbox
              key={field.name}
              className="sm:col-span-2"
              label={field.label}
              checked={raw === true}
              onChange={(e) => set(field.name, e.target.checked)}
            />
          );
        }
        const disabled = field.name === "end" && type === "experience" && isCurrent;
        return (
          <Field
            key={field.name}
            label={field.label}
            hint={disabled ? "Not needed while this is your current role." : field.hint}
            error={errors[field.name]}
            required={field.required}
            className={wide ? "sm:col-span-2" : undefined}
          >
            {(control) =>
              field.kind === "select" ? (
                <Select {...control} value={text} onChange={(e) => set(field.name, e.target.value)}>
                  {field.options?.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              ) : field.kind === "textarea" || field.kind === "lines" ? (
                <Textarea
                  {...control}
                  rows={field.kind === "lines" ? 5 : 4}
                  value={text}
                  maxLength={field.kind === "textarea" ? field.maxLength : undefined}
                  onChange={(e) => set(field.name, e.target.value)}
                />
              ) : (
                <Input
                  {...control}
                  type={field.kind === "email" ? "email" : field.kind === "url" ? "url" : "text"}
                  inputMode={
                    field.kind === "partial_date" ? "numeric" : field.kind === "email" ? "email" : undefined
                  }
                  placeholder={
                    field.kind === "partial_date" ? "YYYY-MM" : field.kind === "url" ? "https://" : undefined
                  }
                  maxLength={field.maxLength}
                  disabled={disabled}
                  value={disabled ? "" : text}
                  onChange={(e) => set(field.name, e.target.value)}
                />
              )
            }
          </Field>
        );
      })}
    </div>
  );
}
