from routecraft_ingestion.graph_builder import build_graph, project_lon_lat


def test_graph_builder_preserves_oneway_direction_and_legacy_cost_model(tmp_path):
    pbf_like_xml = tmp_path / "roads.osm"
    pbf_like_xml.write_text(
        '''<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="RouteCraft tests">
          <node id="1" lat="13.0000" lon="80.0000" />
          <node id="2" lat="13.0010" lon="80.0010" />
          <node id="3" lat="13.0020" lon="80.0020" />
          <node id="4" lat="13.0030" lon="80.0030" />
          <way id="100">
            <nd ref="1"/><nd ref="2"/><nd ref="3"/>
            <tag k="highway" v="residential"/>
            <tag k="maxspeed" v="20"/>
            <tag k="toll" v="yes"/>
          </way>
          <way id="200">
            <nd ref="3"/><nd ref="4"/>
            <tag k="highway" v="primary"/>
            <tag k="oneway" v="-1"/>
          </way>
        </osm>''',
        encoding="utf-8",
    )

    graph = build_graph([str(pbf_like_xml)])
    node_index = {node.osm_id: index for index, node in enumerate(graph.nodes)}
    directed_pairs = {(edge.from_index, edge.to_index) for edge in graph.edges}

    assert len(graph.nodes) == 4
    assert (node_index[1], node_index[2]) in directed_pairs
    assert (node_index[2], node_index[1]) in directed_pairs
    assert (node_index[3], node_index[4]) not in directed_pairs
    assert (node_index[4], node_index[3]) in directed_pairs
    assert all(edge.estimated_cost > edge.distance_km * 12 for edge in graph.edges[:4])


def test_projection_returns_finite_metric_coordinates():
    x, y = project_lon_lat(80.0, 13.0)
    assert x > 0
    assert y > 0
