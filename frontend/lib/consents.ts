// Current consent state from the consent history (GET /account/consents/).
import type { ConsentPurpose, ConsentRecord } from "./types.ts";
import { CONSENT_PURPOSES } from "./types.ts";

export const CONSENT_INFO: Record<ConsentPurpose, { title: string; description: string; required: boolean }> =
  {
    terms_and_privacy: {
      title: "Terms of service and privacy notice",
      description:
        "Required to use CareerPilot. It cannot be withdrawn without deleting your account, which you can do below.",
      required: true,
    },
    resume_processing: {
      title: "Store and analyze uploaded resumes",
      description:
        "Lets CareerPilot store your resume files and extract your profile from them. Without it, resume upload is disabled.",
      required: false,
    },
    ai_processing: {
      title: "Send minimized profile data to AI providers",
      description:
        "Lets CareerPilot send the minimum needed profile data to the configured AI provider for features such as matching and tailoring. Off by default.",
      required: false,
    },
  };

export interface ConsentState {
  purpose: ConsentPurpose;
  granted: boolean;
  since: string | null;
}

/** The newest record per purpose decides the state; a withdrawn record means not granted. */
export function currentConsents(records: readonly ConsentRecord[]): ConsentState[] {
  return CONSENT_PURPOSES.map((purpose) => {
    const latest = records
      .filter((r) => r.purpose === purpose)
      .sort((a, b) => (a.granted_at < b.granted_at ? 1 : a.granted_at > b.granted_at ? -1 : 0))[0];
    if (!latest) return { purpose, granted: false, since: null };
    return latest.withdrawn_at
      ? { purpose, granted: false, since: latest.withdrawn_at }
      : { purpose, granted: true, since: latest.granted_at };
  });
}
