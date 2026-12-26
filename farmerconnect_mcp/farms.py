"""Opt-in SQLite profiles for a single trusted local stdio client."""
import asyncio
import math
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from typing import Any, Dict
from uuid import uuid4

from pydantic import StrictFloat, StrictStr


def _private(path: Path, directory: bool) -> None:
    info = path.lstat()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError
    if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise ValueError


class FarmStore:
    def __init__(self, directory: Path):
        if not directory.is_absolute() or directory.resolve() != directory:
            raise ValueError
        directory.mkdir(mode=0o700, exist_ok=True)
        _private(directory, True)
        self.path = directory / "farms.sqlite3"
        if not os.path.lexists(self.path):
            self.path.touch(mode=0o600, exist_ok=False)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if db.execute("SELECT 1 FROM sqlite_master").fetchone():
                    raise ValueError
                db.execute("""CREATE TABLE farms (
                    farm_id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    name_key TEXT UNIQUE NOT NULL, area_ha REAL NOT NULL CHECK(area_ha > 0),
                    crop TEXT NOT NULL
                )""")
                db.execute("PRAGMA user_version = 1")
            elif version != 1:
                raise ValueError
            db.execute("SELECT farm_id,name,name_key,area_ha,crop FROM farms LIMIT 0")

    def connect(self):
        _private(self.path.parent, True)
        _private(self.path, False)
        db = sqlite3.connect(self.path, timeout=2)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def register(self, name: str, area_ha: float, crop: str) -> dict:
        name, crop = name.strip(), crop.strip()
        if not (1 <= len(name) <= 100 and 1 <= len(crop) <= 100
                and name.isprintable() and crop.isprintable()):
            return {"error": "Use a farm name and crop of 1 to 100 printable characters."}
        if not math.isfinite(area_ha) or area_ha <= 0:
            return {"error": "Area must be positive and finite in hectares."}
        farm_id = uuid4().hex
        with closing(self.connect()) as db, db:
            row = db.execute(
                "INSERT INTO farms(farm_id,name,name_key,area_ha,crop) VALUES(?,?,?,?,?) "
                "ON CONFLICT(name_key) DO NOTHING",
                (farm_id, name, name.casefold(), area_ha, crop),
            )
            if not row.rowcount:
                return {"error": "Farm name already registered."}
        return dict(farm_id=farm_id, name=name, area_ha=area_ha, crop=crop)

    def get(self, farm_id: str) -> dict:
        with closing(self.connect()) as db:
            row = db.execute("SELECT farm_id,name,area_ha,crop FROM farms WHERE farm_id=?",
                             (farm_id,)).fetchone()
            return dict(row) if row else {"error": "Farm not found."}

    def profiles(self) -> dict:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT farm_id,name FROM farms ORDER BY name_key")
            return {"farms": [dict(row) for row in rows]}


async def run_local(operation, *args):
    try:
        return await asyncio.to_thread(operation, *args)
    except (sqlite3.Error, OSError, ValueError):
        return {"error": "Local farm storage unavailable."}


def install(mcp, store: FarmStore):
    @mcp.tool()
    async def register_farm(name: StrictStr, area_ha: StrictFloat, crop: StrictStr) -> Dict[str, Any]:
        """Save one new farm locally, with area in hectares. Ask before storing."""
        return await run_local(store.register, name, area_ha, crop)

    @mcp.tool()
    async def get_farm_profile(farm_id: StrictStr) -> Dict[str, Any]:
        """Read one farm by its local ID."""
        return await run_local(store.get, farm_id)

    @mcp.tool()
    async def list_farms() -> Dict[str, Any]:
        """List names and IDs in this local farm directory."""
        return await run_local(store.profiles)
