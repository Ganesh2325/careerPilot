import { EXTRACTION_STATUS_LABELS, extractionTone } from "@/lib/format";
import type { ExtractionStatus } from "@/lib/types";

import { Badge } from "../ui/badge";
import { Spinner } from "../ui/spinner";

export function ExtractionBadge({ status }: { status: ExtractionStatus }) {
  const busy = status === "pending" || status === "processing";
  return (
    <Badge tone={extractionTone(status)}>
      {busy ? <Spinner size="sm" label="" /> : null}
      {EXTRACTION_STATUS_LABELS[status]}
    </Badge>
  );
}
