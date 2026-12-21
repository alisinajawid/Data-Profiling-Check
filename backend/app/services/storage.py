"""Private storage for dataset versions (A1).

Each version of a dataset is one Parquet file: <root>/<dataset id>/v<number>.parquet
(versions made by cleaning steps add a random tag, v<number>-<tag>.parquet, so two
requests racing to create the same version can never overwrite each other's file).
Parquet keeps the column names and the text values exactly as parsed, and is far
smaller and faster to reload than CSV. The folder is readable by this user only,
and whole datasets are deleted when they expire or the user deletes them.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pandas as pd


class DatasetStorage:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    @staticmethod
    def key(dataset_id: uuid.UUID, number: int, tag: str | None = None) -> str:
        suffix = f"-{tag}" if tag else ""
        return f"{dataset_id}/v{number}{suffix}.parquet"

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:  # keys are ours, but never trust paths
            raise ValueError("invalid storage key")
        return path

    def save(self, key: str, frame: pd.DataFrame) -> None:
        path = self._path(key)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        partial = path.with_suffix(".partial")
        frame.to_parquet(partial, index=False)
        partial.replace(path)  # appears complete or not at all

    def load(self, key: str) -> pd.DataFrame:
        frame = pd.read_parquet(self._path(key))
        return frame.astype(object).where(frame.notna(), None)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def delete_dataset(self, dataset_id: uuid.UUID) -> None:
        shutil.rmtree(self.root / str(dataset_id), ignore_errors=True)
