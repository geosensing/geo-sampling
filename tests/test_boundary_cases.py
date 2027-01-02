"""Offline regression tests for boundaries, sampling, and road reuse."""

from unittest.mock import Mock

import pytest
import shapefile
from shapely.geometry import MultiPolygon

from geo_sampling._types import BoundingBox, RoadSegment
from geo_sampling.data.gadm import GADMProvider
from geo_sampling.extractor import RoadExtractor
from geo_sampling.sampler import RoadSampler


def segments():
    return [
        RoadSegment(i, str(i), "", str(i % 3), 1.0, 103.0, 1.1, 103.1)
        for i in range(30)
    ]


def test_exact_count_with_equal_remainders():
    sampler = RoadSampler(segments())
    with pytest.warns(UserWarning, match="No segments"):
        assert len(sampler.stratified_sample(2, seed=42)) == 2
    assert len(sampler.stratified_sample(20, seed=42)) == 20


@pytest.mark.parametrize("country,code", [("Indonesia", "IDN"), ("Austria", "AUT")])
def test_country_codes(tmp_path, country, code):
    assert (
        RoadExtractor(country, "test", data_dir=str(tmp_path))._get_country_code()
        == code
    )


def test_exact_region_with_an_island_and_a_hole(tmp_path, monkeypatch):
    with shapefile.Writer(str(tmp_path / "gadm41_AUT_1")) as writer:
        writer.field("NAME_1", "C")
        writer.poly(
            [
                [(0, 0), (0, 4), (4, 4), (4, 0), (0, 0)],
                [(1, 1), (2, 1), (2, 2), (1, 2), (1, 1)],
                [(6, 0), (6, 1), (7, 1), (7, 0), (6, 0)],
            ]
        )
        writer.record("West")
        writer.poly([[(9, 0), (9, 1), (10, 1), (10, 0), (9, 0)]])
        writer.record("South West")
    provider = GADMProvider(str(tmp_path))
    monkeypatch.setattr(provider, "download_country_data", lambda _: str(tmp_path))
    names, polygon, _ = provider.load_boundaries("AUT", 1, "west")
    assert names == ["West"]
    assert isinstance(polygon, MultiPolygon)
    assert polygon.area == 16


def test_road_cache_covers_all_types_and_respects_length(tmp_path):
    extractor = RoadExtractor("Austria", "West", data_dir=str(tmp_path))
    extractor.gadm = Mock()
    extractor.gadm.load_boundaries.return_value = (
        ["West"],
        Mock(),
        BoundingBox(0, 0, 1, 1),
    )
    extractor.osm = Mock()
    extractor.osm.extract_road_segments.side_effect = lambda _, types, length: [
        s for s in segments() if not types or s.osm_type in types
    ]
    assert len(extractor.get_roads(["0"], 100)) == 10
    assert len(extractor.get_roads(["1"], 100)) == 10
    extractor.get_roads(["1"], 200)
    assert extractor.osm.extract_road_segments.call_args.args[2] == 200


def test_holes_cannot_be_silently_filled(tmp_path):
    from shapely.geometry import Polygon

    from geo_sampling.data.osm import OSMProvider

    polygon = Polygon(
        [(0, 0), (0, 4), (4, 4), (4, 0)], [[(1, 1), (2, 1), (2, 2), (1, 2)]]
    )
    with pytest.raises(ValueError, match="holes"):
        OSMProvider(str(tmp_path)).generate_extract_url(
            polygon, "West", BoundingBox(0, 0, 4, 4)
        )


@pytest.mark.parametrize("field", ["type", "fclass"])
def test_local_roads_clip_parts_without_connecting_them(tmp_path, monkeypatch, field):
    from shapely.geometry import box

    roads = tmp_path / "roads.shp"
    with shapefile.Writer(str(roads)) as writer:
        writer.field(field, "C")
        writer.line([[(10, 45), (10.002, 45)], [(10.004, 45), (10.006, 45)]])
        writer.record("primary")
    extractor = RoadExtractor("Austria", "West", data_dir=str(tmp_path))
    extractor.gadm = Mock()
    extractor.gadm.load_boundaries.return_value = (
        ["West"],
        box(10.001, 44.9, 10.005, 45.1),
        BoundingBox(44.9, 10.001, 45.1, 10.005),
    )
    monkeypatch.setenv("GEO_SAMPLING_ROADS", str(roads))
    monkeypatch.setattr(
        extractor.osm,
        "download_osm_data",
        Mock(side_effect=AssertionError("unexpected request")),
    )
    result = extractor.get_roads(["primary"])
    assert len(result) == 2
    assert [s.start_long for s in result] == pytest.approx([10.001, 10.004])
    assert [s.end_long for s in result] == pytest.approx([10.002, 10.005])
    with pytest.raises(ValueError, match="positive"):
        extractor.get_roads(segment_length=0)
