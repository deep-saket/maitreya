"""Explicit synthetic DGX integration with the real browser playback component.

Uses only the configured Foundation gateway and exact ready deployments. The
temporary isolated studio and synthetic PCM are removed after the run; the
report contains text/events and measured browser receipts, never audio bytes.
"""

import argparse
import asyncio
import base64
import json
import tempfile
from datetime import datetime
from pathlib import Path

import httpx
from dgx_voice_regression import decode_wav, get, isolated_server, selected
from dotenv import load_dotenv
from smoke_gateway import synthesize
from voice_agent.foundation import FoundationGateway
from voice_latency_report import build_report

CASES = {
    "lora": ("What is low rank adaptation?",),
    "long_lora": (
        "Can you explain low rank adaptation? I would like a simple explanation of how it updates large language models using a small number of trainable parameters.",
    ),
    "research": ("What latency did the original Moshi paper report?",),
    "correction": (
        "Explain low rank adaptation.",
        0.6,
        "Actually, tell me what quantization means.",
    ),
    "unfinished": ("Can you compare Moshi with",),
    "interruption": ("Can you tell me what low rank adaptation is?",),
}


async def run(case_names, output):
    load_dotenv(".env")
    gateway = FoundationGateway()
    models = await gateway.discover()
    roles = {
        key: selected(models, None, name, capability)["deployment_id"]
        for key, name, capability in (
            ("vad_id", "silero", "voice_activity_detection"),
            ("turn_id", "livekit", "turn_completion"),
            ("understanding_id", "gemma-4-e2b", "chat"),
        )
    }
    voice = selected(models, None, "pocket", "streaming_tts")
    fixtures = []
    for name in case_names:
        parts = []
        for part in CASES[name]:
            if isinstance(part, str):
                wav, _ = await synthesize(gateway, voice, part)
                parts.append(decode_wav(wav))
            else:
                parts.append(bytes(round(part * 32000)))
        fixture = {"name": name, "pcm": base64.b64encode(b"".join(parts)).decode()}
        if name == "interruption":
            wav, _ = await synthesize(
                gateway, voice, "Actually, tell me what quantization means."
            )
            fixture["interrupt_pcm"] = base64.b64encode(decode_wav(wav)).decode()
        fixtures.append(fixture)
        print(
            json.dumps(
                {
                    "fixture_prepared": name,
                    "input_seconds": sum(len(part) for part in parts) / 32000,
                }
            ),
            flush=True,
        )
    with tempfile.TemporaryDirectory(prefix="maitreya-early-probe-") as directory:
        server, port = await isolated_server(directory)
        try:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=8
            ) as client:
                for _ in range(80):
                    try:
                        await get(client, "/api/v1/health")
                        break
                    except httpx.ConnectError:
                        await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Isolated studio did not start")
                config = await get(client, "/api/v1/settings")
                response = await client.patch(
                    "/api/v1/settings",
                    json={
                        "version": config["version"],
                        "event_transport": "inprocess",
                        "deployment_id": roles["understanding_id"],
                        "text_deployment_id": roles["understanding_id"],
                    },
                )
                response.raise_for_status()
            inputs = Path(directory) / "inputs.json"
            inputs.write_text(
                json.dumps(
                    {
                        "port": port,
                        "ui_origin": "http://127.0.0.1:8000",
                        "roles": roles,
                        "cases": fixtures,
                    }
                )
            )
            inputs.chmod(0o600)
            browser_output = Path(directory) / "browser.json"
            browser = await asyncio.create_subprocess_exec(
                "node",
                "scripts/probe_early_browser.mjs",
                str(inputs),
                str(browser_output),
            )
            code = await browser.wait()
            if code:
                raise RuntimeError("Browser integration probe failed")
            report = json.loads(browser_output.read_text())
            calls = [case["call"] for case in report["cases"] if "call" in case]
            if any(call.get("has_audio") for call in calls):
                raise RuntimeError("Probe unexpectedly retained microphone PCM")
            report.update(
                checked_at=datetime.now().astimezone().isoformat(),
                roles=roles,
                input_tts_deployment_id=voice["deployment_id"],
                timing_report=build_report(calls),
                missing_call_count=len(report["cases"]) - len(calls),
                input_retention="Synthetic PCM existed only in temporary isolated input files/memory; removed after the run.",
            )
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
            print(
                json.dumps(
                    {
                        "report": str(output),
                        "cases": len(calls),
                        "audio_retained": False,
                    }
                ),
                flush=True,
            )
        finally:
            if server.returncode is None:
                server.terminate()
                await asyncio.wait_for(server.wait(), 10)
            gateway.prompts.store.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=list(CASES))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(run(args.case or list(CASES), args.output))
