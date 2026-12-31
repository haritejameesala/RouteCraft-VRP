from pathlib import Path

from app.core.config import Settings
from app.storage import ArtifactStorage


def test_local_artifact_storage_returns_existing_path(tmp_path: Path):
    source = tmp_path / "graph.npz"
    source.write_bytes(b"graph-data")
    storage = ArtifactStorage(Settings(graph_storage_dir=tmp_path))
    stored = storage.persist(source, "graphs/test.npz")
    assert stored == str(source.resolve())
    assert storage.materialize(stored, tmp_path / "copy.npz") == source.resolve()
