"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";

import * as applications from "@/lib/api/applications";
import { isApiError } from "@/lib/api/errors";
import { applicationListQuery, applicationPollInterval, type ApplicationFilters } from "@/lib/applications";
import { queryKeys } from "@/lib/query-keys";
import type { AnswerInput, ApplicationDetail, NewQuestionInput, ReportableStatus } from "@/lib/types";

export function useApplications(filters: ApplicationFilters) {
  const query = applicationListQuery(filters);
  return useQuery({
    queryKey: queryKeys.applicationList(query),
    queryFn: () => applications.listApplications(query),
    placeholderData: keepPreviousData,
  });
}

export function useApplicationMetrics() {
  return useQuery({
    queryKey: queryKeys.applicationMetrics,
    queryFn: applications.getApplicationMetrics,
  });
}

/** Polls every 2 s while the server reports "preparing". */
export function useApplication(id: string) {
  return useQuery({
    queryKey: queryKeys.application(id),
    queryFn: () => applications.getApplication(id),
    refetchInterval: (query) => applicationPollInterval(query.state.data?.status),
  });
}

function refreshSummaries(qc: QueryClient) {
  void qc.invalidateQueries({ queryKey: queryKeys.applicationLists });
  void qc.invalidateQueries({ queryKey: queryKeys.applicationMetrics });
  void qc.invalidateQueries({ queryKey: queryKeys.dashboard });
}

async function storeDetail(qc: QueryClient, detail: ApplicationDetail) {
  // An older poll still in flight must not overwrite the newer response.
  await qc.cancelQueries({ queryKey: queryKeys.application(detail.id) });
  qc.setQueryData(queryKeys.application(detail.id), detail);
  refreshSummaries(qc);
}

export type ApplicationCommand =
  | { type: "prepare" }
  | { type: "notes"; body: { user_notes?: string; next_followup_at?: string | null } }
  | { type: "answers"; answers: AnswerInput[] }
  | { type: "addQuestion"; question: NewQuestionInput }
  | { type: "deleteQuestion"; questionId: string }
  | { type: "editCoverLetter"; text: string }
  | { type: "regenerate"; options: applications.CoverLetterOptions }
  | { type: "approve"; checksum: string }
  | { type: "revoke" }
  | { type: "relink"; jobId: string }
  | { type: "reject"; reason?: string }
  | { type: "withdraw"; reason?: string }
  | { type: "markSubmitted"; reference?: string; alreadySubmitted?: boolean }
  | { type: "confirmSeparate" }
  | { type: "status"; status: ReportableStatus; note?: string };

function run(id: string, command: ApplicationCommand): Promise<ApplicationDetail> {
  switch (command.type) {
    case "prepare":
      return applications.prepareApplication(id);
    case "notes":
      return applications.updateApplication(id, command.body);
    case "answers":
      return applications.saveAnswers(id, command.answers);
    case "addQuestion":
      return applications.addQuestion(id, command.question);
    case "deleteQuestion":
      return applications.deleteQuestion(id, command.questionId);
    case "editCoverLetter":
      return applications.editCoverLetter(id, command.text);
    case "regenerate":
      return applications.regenerateCoverLetter(id, command.options);
    case "approve":
      return applications.approveApplication(id, command.checksum);
    case "revoke":
      return applications.revokeApproval(id);
    case "relink":
      return applications.relinkApplication(id, command.jobId);
    case "reject":
      return applications.rejectApplication(id, command.reason);
    case "withdraw":
      return applications.withdrawApplication(id, command.reason);
    case "markSubmitted":
      return applications.markSubmitted(id, command.reference, command.alreadySubmitted);
    case "confirmSeparate":
      return applications.confirmSeparate(id);
    case "status":
      return applications.updateStatus(id, command.status, command.note);
  }
}

/**
 * One mutation per panel, so each has its own pending and error state. Nothing is optimistic:
 * the screen changes only from the server's response, or a refetch after a 409/422.
 */
export function useApplicationCommand(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (command: ApplicationCommand) => run(id, command),
    onSuccess: (detail) => storeDetail(qc, detail),
    onError: (error) => {
      if (isApiError(error) && (error.status === 409 || error.status === 422)) {
        void qc.invalidateQueries({ queryKey: queryKeys.application(id) });
      }
    },
  });
}

export function useCreateApplication() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => applications.createApplication(jobId),
    onSuccess: (detail) => storeDetail(qc, detail),
  });
}

export function useDeleteApplication() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => applications.deleteApplication(id),
    onSuccess: () => refreshSummaries(qc),
  });
}
