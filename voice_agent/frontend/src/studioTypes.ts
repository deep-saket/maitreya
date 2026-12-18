export type PromptVersion = {
  prompt_id: string;
  version: number;
  template: string;
  variables?: string[];
  change_description?: string;
  created_at?: string;
  status?: string;
  model?: string;
  component?: string;
};
export type PromptRecord = {
  prompt_id: string;
  name: string;
  category: string;
  active_version: number;
  versions: PromptVersion[];
};
export type ResponseRecord = {
  response_id: string;
  session_id: string;
  request_id: string;
  turn_id: string;
  response_epoch: number;
  response_type: string;
  response_status: string;
  text_content: string;
  evidence_refs: unknown[];
  source_task_ids: string[];
  delivery_status: string;
  created_at: string;
  completed_at: string | null;
  prompt_version: string | number | null;
  model_identifier: string | null;
  error_metadata: unknown;
};
export function templateVariables(template: string): string[] {
  return [
    ...new Set(
      [...template.matchAll(/{{\s*([A-Za-z_][A-Za-z0-9_]*)\s*}}/g)].map(
        (match) => match[1],
      ),
    ),
  ];
}
export function parseVariables(value: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(value);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Template variables must be a JSON object.");
  }
  return parsed as Record<string, unknown>;
}
export function visibleResponses(
  responses: ResponseRecord[],
  showEngagement: boolean,
) {
  return responses.filter(
    (response) =>
      showEngagement || response.response_type !== "PROVISIONAL_ENGAGEMENT",
  );
}
