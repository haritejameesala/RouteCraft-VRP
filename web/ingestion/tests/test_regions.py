from routecraft_ingestion.regions import GeofabrikRegionResolver


def _feature(region_id, name, parent, pbf_url, coordinates):
    return {
        "type": "Feature",
        "properties": {"id": region_id, "name": name, "parent": parent, "urls": {"pbf": pbf_url}},
        "geometry": {"type": "Polygon", "coordinates": [coordinates]},
    }


def test_resolver_selects_leaf_extract_covering_requested_points():
    index = {
        "type": "FeatureCollection",
        "features": [
            _feature("country", "Country", "continent", "https://download.geofabrik.de/country.pbf", [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]),
            _feature("west", "West", "country", "https://download.geofabrik.de/west.pbf", [[0, 0], [5, 0], [5, 10], [0, 10], [0, 0]]),
            _feature("east", "East", "country", "https://download.geofabrik.de/east.pbf", [[5, 0], [10, 0], [10, 10], [5, 10], [5, 0]]),
        ],
    }

    selection = GeofabrikRegionResolver().resolve_points(
        [(2.0, 2.0), (8.0, 8.0)], buffer_km=0, index=index
    )

    assert {item.region_id for item in selection.extracts} == {"west", "east"}


def test_resolver_rejects_coordinates_outside_provider_coverage():
    index = {
        "features": [
            _feature("only", "Only region", None, "https://download.geofabrik.de/only.pbf", [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]])
        ]
    }
    try:
        GeofabrikRegionResolver().resolve_points([(20, 20)], buffer_km=0, index=index)
    except ValueError as exc:
        assert "No Geofabrik extract covers" in str(exc)
    else:
        raise AssertionError("Expected an uncovered point to be rejected")
