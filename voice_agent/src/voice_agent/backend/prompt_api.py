from fastapi import APIRouter, Request
from voice_agent.contracts import (
    LiveFinalUnderstanding,
    PauseUnderstanding,
    SemanticUnderstandingState,
    VoiceProposal,
)
from voice_agent.prompts.registry import PromptDraft, PromptPreview, PromptVersion

router = APIRouter(prefix="/api/v1/prompts", tags=["prompts"])


@router.get("")
async def prompts(request: Request):
    return request.app.state.prompts.describe()


@router.get("/{id}")
async def prompt(id: str, request: Request, version: int | None = None):
    return request.app.state.prompts.snapshot(id, version)


@router.post("/{id}/versions")
async def draft(id: str, value: PromptDraft, request: Request):
    return request.app.state.prompts.draft(id, value.template, value.change_description)


@router.post("/{id}/activate")
async def activate(id: str, value: PromptVersion, request: Request):
    return request.app.state.prompts.activate(id, value.version)


@router.post("/{id}/preview")
async def preview(id: str, value: PromptPreview, request: Request):
    return request.app.state.prompts.compose(id, value.variables, version=value.version)


@router.post("/{id}/test")
async def test(id: str, value: PromptPreview, request: Request):
    from voice_agent.backend.app import settings

    registry = request.app.state.prompts
    composed = registry.compose(id, value.variables, version=value.version)
    user = str(value.variables.get("input", "Test the supplied prompt in isolation."))
    result = await request.app.state.gateway.text(
        composed["messages"] + [{"role": "user", "content": user}],
        value.deployment_id,
        settings(),
    )
    validation = None
    if composed["model_role"] == "understanding":
        try:
            validation = {
                "valid": True,
                "parsed": (
                    VoiceProposal
                    if id == "module1_voice_proposal"
                    else PauseUnderstanding
                    if id == "module1_pause_confirmation"
                    else LiveFinalUnderstanding
                    if id == "module1_live_final"
                    else SemanticUnderstandingState
                )
                .model_validate_json(result["content"])
                .model_dump(),
            }
        except ValueError:
            validation = {
                "valid": False,
                "error": "Output failed semantic schema; raw private content is not exposed.",
            }
        if not validation["valid"]:
            result = {**result, "content": None}
    return {**composed, "result": result, "validation": validation, "isolated": True}
