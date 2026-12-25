import type { Event } from "./store";

export function sessionActivity(events: Event[], session: string): Event[] {
  if (!session) return [];
  return events
    .filter((event) => event.session_id === session)
    .sort((left, right) => left.sequence - right.sequence)
    .slice(-60);
}

const observations: Record<string, [string, string]> = {
  VOICE_SESSION_STARTED: [
    "Voice connection opened",
    "The voice controller started. Microphone permission and model processing are separate checks.",
  ],
  SPEECH_STARTED: [
    "Speech detected",
    "The voice activity detector found speech.",
  ],
  SPEECH_RESUMED: [
    "You resumed speaking",
    "Unfinished understanding or response work is invalidated before continuing.",
  ],
  PAUSE_CANDIDATE: [
    "Pause detected",
    "The agent is checking whether your thought is finished.",
  ],
  TURN_CHECK_REQUESTED: [
    "Checking the end of your turn",
    "Audio was submitted to the configured turn detector.",
  ],
  TURN_MODEL_RESULT: [
    "Turn detector returned",
    "The recorded prediction determines whether listening continues.",
  ],
  TURN_CHECK_UNAVAILABLE: [
    "Turn detector unavailable",
    "The microphone stays open. After a longer pause, the agent checks the current speech without retrying the detector.",
  ],
  TURN_INCOMPLETE: [
    "Still listening",
    "The detector is unsure. The agent waits for a longer pause or for you to keep talking.",
  ],
  SILENCE_CONFIRMATION_REQUESTED: [
    "Checking a longer pause",
    "The agent checks whether the speech is complete before saving anything.",
  ],
  SILENCE_CONFIRMATION_HELD: [
    "Nothing committed after the pause",
    "Continue your thought. Silence on its own cannot create a task.",
  ],
  RESUMED_SPEECH_CONFIRMATION_REQUESTED: [
    "Checking the resumed speech",
    "The combined clip was unfinished. The agent checks whether the newest spoken phrase is a complete request.",
  ],
  VOICE_FINAL_TIMEOUT: [
    "Final understanding timed out",
    "No turn, task or reply was saved. The microphone is ready for a new attempt.",
  ],
  VOICE_CLARIFICATION_NEEDED: [
    "Clarification needed",
    "The assistant asked what the current reference means. No turn or task was saved.",
  ],
  SEMANTIC_UNDERSTANDING_HELD: [
    "Thought still unfinished",
    "Acoustic detection proposed a boundary, but no turn or task was saved. Continue speaking when ready.",
  ],
  LISTENING_REARMED: [
    "Ready for a new turn",
    "The previous overlong turn was discarded. The microphone stayed open.",
  ],
  END_OF_TURN_DETECTED: [
    "Finished turn detected",
    "The next step understands the audio; this event alone does not save a semantic turn.",
  ],
  TURN_COMMITTED: [
    "Understanding accepted",
    "Validated understanding was saved with a durable event for task routing.",
  ],
  REVISION_INVALIDATED: [
    "Previous interpretation cancelled",
    "A newer speech revision prevents unfinished older work from being committed.",
  ],
  TURN_ABORTED: [
    "Unfinished turn discarded",
    "This audio turn was aborted and was not committed.",
  ],
  VOICE_PROCESSING_FAILED: [
    "Voice processing failed",
    "Inspect the recorded error. A successful answer is not implied.",
  ],
  PROVISIONAL_UNDERSTANDING_UPDATED: [
    "Provisional understanding updated",
    "This interpretation is unfinished and cannot create a durable task.",
  ],
  VOICE_HANDOFF_STARTED: [
    "Read-only work delegated",
    "The local catalogue lookup started while the turn was still open.",
  ],
  VOICE_HANDOFF_READY: [
    "Preliminary result ready",
    "The result is held for a matching committed turn and has not been sent.",
  ],
  VOICE_HANDOFF_SUPERSEDED: [
    "Earlier handoff superseded",
    "A changed draft or route prevents reuse of the earlier result.",
  ],
  VOICE_HANDOFF_FAILED: [
    "Preliminary lookup failed",
    "This does not commit a turn or stop normal final processing.",
  ],
  VOICE_DRAFT_PROPOSAL: [
    "Draft task proposal",
    "The model suggested a change. The coordinator applied it only to the unfinished draft. Nothing was executed or sent.",
  ],
  VOICE_RESPONSE_CONTEXT: [
    "Preparing this chunk’s response context",
    "The response layer snapshotted the current draft, conversation and actual task/result state. This is separate from hearing.",
  ],
  VOICE_EARLY_SPEECH_PROPOSED: [
    "Early speech proposed",
    "The response model proposed a short line. Validation and quiet-gap selection still decide whether it can be spoken.",
  ],
  VOICE_EARLY_SPEECH_DECISION: [
    "Early speech checked",
    "Inspect the decision and reason to see whether this chunk’s line was accepted, rejected or cancelled.",
  ],
  VOICE_EARLY_SPEECH_SELECTED: [
    "Early speech selected",
    "A current line was selected during a quiet gap. TTS output and browser playback are reported separately.",
  ],
  VOICE_EARLY_SPEECH_DISCARDED: [
    "Early speech discarded",
    "Inspect the recorded reason. Discarded content must not be treated as spoken or as a completed task.",
  ],
  PROVISIONAL_UNDERSTANDING_FAILED: [
    "Provisional snapshot failed",
    "The snapshot was not committed. Final-turn processing remains separate.",
  ],
  SIMULATED_BARGE_IN: [
    "Simulated interruption observed",
    "This developer test does not play assistant audio.",
  ],
};

const components: Record<string, [string, string]> = {
  context: [
    "Preparing understanding context",
    "The request context was snapshotted.",
  ],
  infer: ["Understanding your input", "The understanding model call finished."],
  validate: ["Checking understanding", "The semantic schema was checked."],
  commit: ["Saving understanding", "The commitment step finished."],
  failure: [
    "Recording understanding failure",
    "No new understanding was committed.",
  ],
  ingest_understanding_event: [
    "Receiving understanding",
    "The orchestration graph received the understanding event.",
  ],
  validate_revision: [
    "Checking the turn revision",
    "The graph checked the request identity and revision.",
  ],
  update_request_state: [
    "Preparing request state",
    "The request state step finished.",
  ],
  update_provisional_candidates: [
    "Updating capability candidates",
    "These candidates remain provisional and do not create tasks.",
  ],
  finalize_committed_request: [
    "Preparing the committed request",
    "The committed request is available for capability selection.",
  ],
  select_capability: [
    "Choosing how to help",
    "The capability decision is available in this event's state.",
  ],
  build_task_proposal: [
    "Preparing a task proposal",
    "The task proposal still requires validation.",
  ],
  validate_task_proposal: [
    "Checking the task proposal",
    "The proposal validation step finished.",
  ],
  retrieve_existing_task: [
    "Checking for an existing task",
    "The graph checked whether this committed request already has a task.",
  ],
  persist_task: ["Saving task identity", "The task persistence step finished."],
  dispatch_handler: [
    "Running the registered capability",
    "The handler returned an outcome; result validation is separate.",
  ],
  apply_handler_result: [
    "Reading the handler outcome",
    "The recorded task state was read after handler execution.",
  ],
  validate_result: [
    "Checking the result",
    "The result's identity and schema were checked.",
  ],
  persist_task_outcome: [
    "Saving the task outcome",
    "The task result and lifecycle records were persisted.",
  ],
  build_response_state: [
    "Preparing the assistant response",
    "The response step finished. Inspect its delivery status for failure or cancellation.",
  ],
  publish_response_state: [
    "Checking response publication",
    "Response publication is guarded by the current conversation epoch.",
  ],
};

export function activityExplanation(event: Event): {
  title: string;
  detail: string;
} {
  const observation = observations[event.event_type];
  if (observation) return { title: observation[0], detail: observation[1] };
  const component = components[event.component_id];
  if (event.execution_status === "failed") {
    return {
      title: "Processing step failed",
      detail: `${event.component_id}: inspect the recorded error and state.`,
    };
  }
  if (component) {
    return {
      title: component[0],
      detail:
        event.execution_status === "running"
          ? "This processing step started; its outcome is not yet recorded."
          : component[1],
    };
  }
  return {
    title: event.event_type.replaceAll("_", " ").toLowerCase(),
    detail: `Recorded event from ${event.component_id}.`,
  };
}

export function activityElapsed(event: Event, first: Event): string {
  const end =
    event.execution_status === "running"
      ? event.monotonic_start
      : event.monotonic_end;
  const elapsed = (end - first.monotonic_start) * 1000;
  return Number.isFinite(elapsed) && elapsed >= 0
    ? `+${Math.round(elapsed)} ms`
    : "Time unavailable";
}
