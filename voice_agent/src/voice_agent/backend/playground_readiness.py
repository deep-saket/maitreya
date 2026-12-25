"""Read-only voice configuration diagnostics; registry checks never run inference."""

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import Field, ValidationError
from voice_agent.contracts import Contract, ModelCapabilities, Settings
from voice_agent.foundation import GatewayError
from voice_agent.storage import now, redact

router = APIRouter(prefix="/api/v1/playground", tags=["playground"])
DeploymentId = Annotated[str | None, Query(min_length=1, max_length=200)]
RoleId = Literal[
    "audio_understanding",
    "text_understanding",
    "text_response",
    "vad",
    "turn_completion",
]


class DeploymentOption(Contract):
    deployment_id: str
    model_id: str | None = None
    name: str


class RoleReadiness(Contract):
    role: RoleId
    label: str
    capability: str
    inputs: list[str]
    output: str
    status: Literal[
        "ready", "missing", "ambiguous", "invalid_configuration", "gateway_unavailable"
    ]
    reason: str
    configured_deployment_id: str | None = None
    deployment_id: str | None = None
    model_id: str | None = None
    name: str | None = None
    selection: Literal["configured", "unique", "none"] = "none"
    registry_ready: bool = False
    inference_status: Literal["verified", "unverified", "not_checked"] = "not_checked"
    inference_reason: str = "No inference was run by this readiness check."
    options: list[DeploymentOption] = Field(default_factory=list)


class ReadinessRoles(Contract):
    audio_understanding: RoleReadiness
    text_understanding: RoleReadiness
    text_response: RoleReadiness
    vad: RoleReadiness
    turn_completion: RoleReadiness


class GatewayReadiness(Contract):
    status: Literal["connected", "unavailable"]
    reason: str
    registry_count: int = 0


class CoordinationReadiness(Contract):
    mode: Literal["redis", "inprocess"]
    status: Literal["ready", "unavailable"]
    reason: str


class PlaygroundReadiness(Contract):
    checked_at: str
    configuration_version: int
    gateway: GatewayReadiness
    coordination: CoordinationReadiness
    roles: ReadinessRoles
    can_start_voice: bool
    can_start_text: bool
    blocking_reasons: list[str]
    text_blocking_reasons: list[str]
    inference_tested_by_this_check: Literal[False] = False


# Capability and modality requirements match FoundationGateway.select. Verification
# additionally matches the successful operation, not just the deployment identity.
ROLE_REQUIREMENTS = {
    "audio_understanding": (
        "Audio understanding",
        "chat",
        ["text", "audio"],
        "text",
        {"audio understanding"},
    ),
    "text_understanding": (
        "Typed understanding",
        "chat",
        ["text"],
        "text",
        {"text understanding"},
    ),
    "text_response": ("Text response", "chat", ["text"], "text", {"text generation"}),
    "vad": (
        "Speech detection",
        "voice_activity_detection",
        ["audio"],
        "speech_intervals",
        {"clip VAD"},
    ),
    "turn_completion": (
        "Turn detection",
        "turn_completion",
        ["audio"],
        "turn_signal",
        {"turn_completion"},
    ),
}


# Defaults identify registered model names, never deployment IDs. Only a
# single ready, modality-compatible match may be automatically selected.
PREFERRED_MODEL_NAMES = {
    "vad": "silero-vad-v6",
    "turn_completion": "LiveKit Turn Detector v1.1-mini",
}


def has_modalities(model: ModelCapabilities, inputs: list[str], output: str) -> bool:
    advertised_inputs = model.modalities.get("inputs", [])
    advertised_outputs = model.modalities.get("outputs", [])
    return (
        isinstance(advertised_outputs, list)
        and output in advertised_outputs
        and isinstance(advertised_inputs, list)
        and any(
            isinstance(combo, list)
            and all(isinstance(value, str) for value in combo)
            and set(inputs) <= set(combo)
            for combo in advertised_inputs
        )
    )


def resolve_role(
    role: RoleId,
    models: list[ModelCapabilities],
    configured: str | None,
    gateway_available: bool,
) -> RoleReadiness:
    label, capability, inputs, output, verification_kinds = ROLE_REQUIREMENTS[role]
    compatible = [
        model
        for model in models
        if model.deployment_id
        and model.registry_ready
        and capability in model.capabilities
        and has_modalities(model, inputs, output)
    ]
    result = RoleReadiness(
        role=role,
        label=label,
        capability=capability,
        inputs=inputs,
        output=output,
        status="missing",
        reason="",
        configured_deployment_id=configured,
        options=[
            DeploymentOption(
                deployment_id=model.deployment_id,
                model_id=model.model_id,
                name=model.name,
            )
            for model in compatible
            if model.deployment_id
        ],
    )
    if not gateway_available:
        return result.model_copy(
            update={
                "status": "gateway_unavailable",
                "reason": "Foundation gateway is unavailable; deployment inventory cannot be checked.",
            }
        )
    selected = None
    used_default = False
    if configured:
        selected = next(
            (model for model in compatible if model.deployment_id == configured), None
        )
        if selected is None:
            return result.model_copy(
                update={
                    "status": "invalid_configuration",
                    "reason": f"The selected {label.lower()} deployment is missing, not ready or incompatible. Choose a compatible deployment in advanced configuration.",
                }
            )
        result.selection = "configured"
    else:
        preferred = PREFERRED_MODEL_NAMES.get(role)
        matching_defaults = (
            [
                model
                for model in compatible
                if model.name.casefold() == preferred.casefold()
            ]
            if preferred
            else []
        )
        if len(matching_defaults) == 1:
            selected = matching_defaults[0]
            used_default = True
        elif len(compatible) == 1:
            selected = compatible[0]
        elif compatible:
            return result.model_copy(
                update={
                    "status": "ambiguous",
                    "reason": f"More than one compatible {label.lower()} deployment is ready. Choose one in advanced configuration.",
                }
            )
        else:
            return result.model_copy(
                update={
                    "reason": f"No ready deployment advertises the required {label.lower()} capability and input/output modalities.",
                }
            )
        result.selection = "unique"
    result.status = "ready"
    result.reason = (
        f"Default {selected.name} selected from the live registry; worker reachability requires inference."
        if used_default
        else "Compatible deployment selected from the live registry; worker reachability requires inference."
    )
    result.deployment_id = selected.deployment_id
    result.name = selected.name
    result.model_id = selected.model_id
    result.registry_ready = True
    verification = selected.verification or {}
    verification_kind = verification.get("kind")
    verified = (
        isinstance(verification_kind, str)
        and verification_kind in verification_kinds
        and selected.status == "available"
    )
    result.inference_status = "verified" if verified else "unverified"
    result.inference_reason = (
        "This operation previously completed successfully in this backend process; this check did not rerun it."
        if verified
        else "Registry compatibility is confirmed; this operation has not been verified by inference in this backend process."
    )
    return result


async def discover(gateway):
    try:
        async with asyncio.timeout(5):
            records = await gateway.discover()
        models = [ModelCapabilities.model_validate(record) for record in records]
        return models, GatewayReadiness(
            status="connected",
            registry_count=len(models),
            reason="Foundation health and authenticated model inventory checks succeeded. Inference was not run.",
        )
    except GatewayError as error:
        return [], GatewayReadiness(status="unavailable", reason=redact(str(error)))
    except TimeoutError:
        return [], GatewayReadiness(
            status="unavailable",
            reason="Foundation gateway discovery timed out after five seconds.",
        )
    except (ValidationError, KeyError, TypeError):
        return [], GatewayReadiness(
            status="unavailable",
            reason="Foundation gateway returned an invalid deployment inventory.",
        )


async def coordination_status(runtime, settings: Settings):
    if settings.event_transport == "inprocess":
        return CoordinationReadiness(
            mode="inprocess",
            status="ready",
            reason="Explicit in-process coordination is selected; Redis is not required for task dispatch.",
        )
    try:
        async with asyncio.timeout(3):
            result = await runtime.status()
        connected = result.get("connected") is True
    except TimeoutError:
        connected = False
    return CoordinationReadiness(
        mode="redis",
        status="ready" if connected else "unavailable",
        reason="Redis coordination is connected."
        if connected
        else "Redis coordination is unavailable. Start the configured Redis service or explicitly select in-process transport in Settings; task responses otherwise remain pending.",
    )


@router.get("/readiness", response_model=PlaygroundReadiness)
async def readiness(
    request: Request,
    audio_deployment_id: DeploymentId = None,
    text_deployment_id: DeploymentId = None,
    vad_deployment_id: DeploymentId = None,
    turn_deployment_id: DeploymentId = None,
):
    runtime = request.app.state.event_runtime
    settings = runtime.get_settings()
    (models, gateway), coordination = await asyncio.gather(
        discover(request.app.state.gateway), coordination_status(runtime, settings)
    )
    understanding_id = audio_deployment_id or settings.deployment_id
    configured = {
        "audio_understanding": understanding_id,
        "text_understanding": understanding_id,
        "text_response": text_deployment_id or settings.text_deployment_id,
        "vad": vad_deployment_id,
        "turn_completion": turn_deployment_id,
    }
    roles = {
        role: resolve_role(
            role, models, configured[role], gateway.status == "connected"
        )
        for role in ROLE_REQUIREMENTS
    }
    voice_blockers = [
        f"{roles[role].label}: {roles[role].reason}"
        for role in ("audio_understanding", "text_response", "vad", "turn_completion")
        if roles[role].status != "ready"
    ]
    text_blockers = [
        f"{roles[role].label}: {roles[role].reason}"
        for role in ("text_understanding", "text_response")
        if roles[role].status != "ready"
    ]
    if coordination.status != "ready":
        voice_blockers.append(coordination.reason)
        text_blockers.append(coordination.reason)
    return PlaygroundReadiness(
        checked_at=now(),
        configuration_version=settings.version,
        gateway=gateway,
        coordination=coordination,
        roles=ReadinessRoles(**roles),
        can_start_voice=not voice_blockers,
        can_start_text=not text_blockers,
        blocking_reasons=voice_blockers,
        text_blocking_reasons=text_blockers,
    )
