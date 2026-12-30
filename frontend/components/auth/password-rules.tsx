import { cn } from "@/lib/cn";
import { passwordRules } from "@/lib/validation";

import { Icon } from "../ui/icons";

/** Live checklist of the backend's password rules. */
export function PasswordRules({ password, id }: { password: string; id: string }) {
  const rules = passwordRules(password);
  return (
    <ul id={id} className="grid gap-1 text-xs" aria-label="Password requirements">
      {rules.map((rule) => (
        <li
          key={rule.id}
          className={cn("flex items-center gap-1.5", rule.met ? "text-success" : "text-muted-foreground")}
        >
          <Icon name={rule.met ? "check" : "info"} className="h-3.5 w-3.5" />
          <span>
            {rule.label}
            <span className="sr-only">{rule.met ? " (met)" : " (not met yet)"}</span>
          </span>
        </li>
      ))}
      <li className="text-muted-foreground">Avoid passwords similar to your name or email.</li>
    </ul>
  );
}
