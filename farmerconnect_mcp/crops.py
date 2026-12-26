"""Local crop records and the optional English Wikipedia fallback."""
from pathlib import Path
from typing import Annotated, Any, Protocol

import httpx

if __package__:
    from . import transport
else:
    import transport
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter


Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
Section = Annotated[dict[Text, Text | list[Text]], Field(min_length=1)]


class CropRecord(BaseModel):
    model_config = ConfigDict(extra="allow")
    planting: Section
    climate_and_soil: Section
    fertilizer: Section
    pests_and_diseases: Section
    harvesting_and_storage: Section
    yield_info: Section = Field(alias="yield")


class Article(BaseModel):
    crop_name: Text = Field(validation_alias="title")
    summary: Text = Field(validation_alias="extract")
    url: Text = Field(validation_alias="fullurl", pattern=r"^https://en\.wikipedia\.org/wiki/[^\s]+$")


class CropProvider(Protocol):
    async def lookup(self, name: str) -> dict[str, Any] | None: ...


class CropUnavailable(Exception):
    """A provider failed to supply a usable record."""


_catalog = TypeAdapter(dict[str, CropRecord])


class LocalCrops:
    def __init__(self, path: Path):
        self.path = path

    async def lookup(self, name: str) -> dict[str, Any] | None:
        try:
            records = _catalog.validate_json(self.path.read_bytes())
        except (OSError, ValueError) as exc:
            raise CropUnavailable("Unable to read crop information.") from exc
        record = records.get(name.casefold())
        return record.model_dump(by_alias=True) if record else None


class _Query(BaseModel):
    pages: dict[str, dict[str, Any]] = Field(min_length=1, max_length=1)


class _Response(BaseModel):
    query: _Query


class Wikipedia:
    def __init__(self, timeout: float):
        self.timeout = timeout

    async def lookup(self, name: str) -> dict[str, Any] | None:
        try:
            response = await transport.get(
                "https://en.wikipedia.org/w/api.php",
                timeout=self.timeout,
                params={
                    "action": "query", "format": "json", "titles": name,
                    "prop": "extracts|info|pageprops", "ppprop": "disambiguation",
                    "exintro": True, "explaintext": True, "inprop": "url", "redirects": 1,
                },
                headers={"User-Agent": "FarmerConnectMCP (https://github.com/adr1en360/FarmerConnect-MCP)"},
            )
            response.raise_for_status()
            pages = _Response.model_validate(response.json()).query.pages
            page_id, page = next(iter(pages.items()))
            if page_id == "-1" or "missing" in page:
                return None
            props = page.get("pageprops", {})
            if not isinstance(props, dict):
                raise ValueError("Invalid page metadata")
            if "disambiguation" in props:
                raise CropUnavailable("Ambiguous crop name. Supply a more specific name.")
            return {"source": "Wikipedia", **Article.model_validate(page).model_dump()}
        except httpx.HTTPError as exc:
            raise CropUnavailable("Network error while contacting Wikipedia.") from exc
        except ValueError as exc:
            raise CropUnavailable("Invalid Wikipedia crop response.") from exc
