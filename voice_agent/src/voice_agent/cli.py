import argparse
import asyncio
import json

from voice_agent.backend.app import app, lifespan, settings


async def main(text):
    from .contracts import Input

    async with lifespan(app):
        session = app.state.store.session()
        result = await app.state.engine.execute(
            session["id"], Input(text=text), settings()
        )
        if result.get("turn"):
            cfg = settings()
            if cfg.event_transport == "inprocess":
                await app.state.event_runtime.tick()
                result["agent"] = app.state.agent.inspect_request(result["request_id"])
            else:
                result["coordination"] = {
                    "mode": "redis",
                    "publication": "pending outbox delivery",
                    "health": await app.state.event_runtime.status(),
                }
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("text")
    asyncio.run(main(parser.parse_args().text))
