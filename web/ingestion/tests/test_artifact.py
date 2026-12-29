import json

import numpy as np

from routecraft_ingestion.graph_builder import GraphEdge, GraphNode, RoadGraph
from routecraft_ingestion.pipeline import save_graph_artifact


def test_graph_artifact_is_written_with_metadata(tmp_path):
    graph = RoadGraph(
        nodes=(
            GraphNode(1, 13.0, 80.0, 8_900_000.0, 1_400_000.0),
            GraphNode(2, 13.1, 80.1, 8_911_000.0, 1_411_000.0),
        ),
        edges=(GraphEdge(0, 1, 1.2, 2.4, 14.4),),
        bounds=(80.0, 13.0, 80.1, 13.1),
    )

    result = save_graph_artifact(graph, {"graph_schema_version": 1}, tmp_path / "region.npz")
    archive = np.load(result["artifact_path"])
    metadata = json.loads((tmp_path / "region.npz.json").read_text(encoding="utf-8"))

    assert archive["nodes"].shape == (2,)
    assert archive["edges"].shape == (1,)
    assert metadata["graph_schema_version"] == 1
    assert len(result["sha256"]) == 64
