import { APPLICATION_STATUS_LABELS, statusTone } from "@/lib/applications";
import type { ApplicationStatus } from "@/lib/types";

import { Badge } from "../ui/badge";

export function StatusBadge({ status }: { status: ApplicationStatus }) {
  return <Badge tone={statusTone(status)}>{APPLICATION_STATUS_LABELS[status]}</Badge>;
}
