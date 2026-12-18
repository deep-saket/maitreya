"""Allowlisted catalogue inspection and immutable version experiments."""

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import Field, JsonValue
from voice_agent.plugins.audio_llm_research_demo.catalogue_importer import (
    VERSION,
    Catalogue,
    CatalogueError,
)
from voice_agent.plugins.audio_llm_research_demo.knowledge_repository import (
    DerivedCatalogueRequest,
)
from voice_agent.plugins.base import PluginContract

catalogue_router = APIRouter(prefix="/api/v1", tags=["Research catalogue"])


class CatalogueImportRequest(PluginContract):
    catalogue: Catalogue
    source_filename: str = Field(
        default="user-import.json", min_length=1, max_length=250
    )


class RollbackRequest(PluginContract):
    catalogue_version: str | None = Field(default=None, pattern=VERSION)


class MatchingRequest(PluginContract):
    text: str = Field(min_length=1, max_length=16000)
    semantic: dict[str, JsonValue] | None = None
    catalogue_version: str | None = Field(default=None, pattern=VERSION)


def plugin(request: Request):
    value = getattr(request.app.state, "demo_plugin", None)
    if value is None:
        raise HTTPException(503, "Research demonstration plugin is not installed")
    return value


def operation(function):
    try:
        return function()
    except CatalogueError as exc:
        message = str(exc)
        raise HTTPException(
            404 if "not found" in message.lower() else 409, message
        ) from exc


@catalogue_router.get("/catalogues")
def catalogue_versions(request: Request):
    value = plugin(request)
    return {
        "enabled": value.enabled,
        "active_version": value.repository.active_version,
        "versions": value.repository.versions(),
    }


@catalogue_router.post("/catalogues/import")
def import_catalogue(value: CatalogueImportRequest, request: Request):
    return operation(
        lambda: plugin(request).repository.import_catalogue(
            value.catalogue.model_dump(mode="json"),
            source_filename=value.source_filename,
            experimental=True,
        )
    )


@catalogue_router.post("/catalogues/derive")
def derive_catalogue(value: DerivedCatalogueRequest, request: Request):
    return operation(lambda: plugin(request).repository.derive(value))


@catalogue_router.post("/catalogues/rollback")
def rollback_catalogue(value: RollbackRequest, request: Request):
    return operation(
        lambda: plugin(request).repository.rollback(value.catalogue_version)
    )


@catalogue_router.get("/catalogues/schema")
def catalogue_schema():
    return Catalogue.model_json_schema()


@catalogue_router.get("/catalogues/{catalogue_version}")
def catalogue_detail(catalogue_version: str, request: Request):
    repository = plugin(request).repository
    return operation(
        lambda: {
            **repository.metadata(catalogue_version),
            "catalogue": repository.catalogue(catalogue_version).model_dump(
                mode="json"
            ),
        }
    )


@catalogue_router.get("/catalogues/{catalogue_version}/original")
def catalogue_original(catalogue_version: str, request: Request):
    data = operation(lambda: plugin(request).repository.original(catalogue_version))
    return Response(
        data,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="catalogue-original.json"'
        },
    )


@catalogue_router.get("/catalogues/{catalogue_version}/diff")
def catalogue_diff(
    catalogue_version: str, request: Request, base_version: str = Query(pattern=VERSION)
):
    return operation(
        lambda: plugin(request).repository.diff(catalogue_version, base_version)
    )


@catalogue_router.post("/catalogues/{catalogue_version}/activate")
def activate_catalogue(catalogue_version: str, request: Request):
    return operation(lambda: plugin(request).repository.activate(catalogue_version))


@catalogue_router.get("/knowledge")
def knowledge(
    request: Request,
    catalogue_version: str | None = None,
    q: str = Query(default="", max_length=4000),
):
    repository = plugin(request).repository

    def read():
        catalogue = repository.catalogue(catalogue_version)
        entries = [
            repository.entry(key, catalogue.catalogue_version)
            for key, value in catalogue.entries.items()
            if q.casefold()
            in " ".join([key, value.question, value.answer, *value.aliases]).casefold()
        ]
        return {"catalogue_version": catalogue.catalogue_version, "entries": entries}

    return operation(read)


@catalogue_router.get("/knowledge/{knowledge_key}")
def knowledge_detail(
    knowledge_key: str, request: Request, catalogue_version: str | None = None
):
    return operation(
        lambda: plugin(request).repository.entry(knowledge_key, catalogue_version)
    )


@catalogue_router.get("/knowledge-sources")
def knowledge_sources(request: Request, catalogue_version: str | None = None):
    repository = plugin(request).repository

    def read():
        catalogue = repository.catalogue(catalogue_version)
        return {
            "catalogue_version": catalogue.catalogue_version,
            "sources": [
                repository.source(source, catalogue.catalogue_version)
                for source in catalogue.sources
            ],
        }

    return operation(read)


@catalogue_router.post("/matching")
def match(value: MatchingRequest, request: Request):
    return operation(
        lambda: plugin(request).match(
            value.text, value.semantic, value.catalogue_version
        )
    )
