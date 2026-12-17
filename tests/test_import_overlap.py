"""Synthetic tests for the standalone import-overlap summary."""

import json

import pytest

from src.pipeline.import_overlap import summarise_import_overlap


def _bytes(rows: list[dict]) -> bytes:
    return json.dumps(rows).encode("utf-8")


def _row(ts: str, **fields: object) -> dict:
    return {
        "ts": ts,
        "master_metadata_album_artist_name": "Synthetic artist",
        "master_metadata_track_name": "Synthetic track",
        "ms_played": 60000,
        **fields,
    }


def test_touching_spans_match_keys_with_multiplicity() -> None:
    shared = _row("2024-01-02T00:00:00Z")
    first = [_row("2024-01-01T00:00:00Z"), shared, shared]
    second = [shared, _row("2024-01-03T00:00:00Z")]

    result = summarise_import_overlap([_bytes(first), _bytes(second)])

    assert result["identical_groups"] == []
    assert result["overlapping_pairs"] == [
        {
            "files": [1, 2],
            "start_utc": "2024-01-02T00:00:00+00:00",
            "end_utc": "2024-01-02T00:00:00+00:00",
            "candidate_rows": 1,
        }
    ]


def test_identical_nonempty_files_form_groups_but_empty_files_do_not() -> None:
    content = _bytes([_row("2024-01-01T00:00:00Z")])
    result = summarise_import_overlap([content, b"[]", content, b"[]", content])

    assert result["identical_groups"] == [[1, 3, 5]]
    assert result["overlapping_pairs"] == []
    assert len(result["files"]) == 5


def test_equivalent_json_is_not_byte_identical() -> None:
    content = _bytes([_row("2024-01-01T00:00:00Z")])
    result = summarise_import_overlap([content, b" \n" + content])

    assert result["identical_groups"] == []
    assert result["overlapping_pairs"][0]["candidate_rows"] == 1


def test_identical_group_still_compares_each_member_to_other_files() -> None:
    content = _bytes([_row("2024-01-01T00:00:00Z")])
    inputs = [content, content, b" " + content]
    original = inputs.copy()
    result = summarise_import_overlap(inputs)

    assert inputs == original
    assert result["identical_groups"] == [[1, 2]]
    assert [pair["files"] for pair in result["overlapping_pairs"]] == [[1, 3], [2, 3]]
    assert [pair["candidate_rows"] for pair in result["overlapping_pairs"]] == [1, 1]


def test_zero_duration_is_assessed_without_pipeline_filtering() -> None:
    row = _row("2024-01-01T00:00:00Z", ms_played=0)
    content = _bytes([row])
    result = summarise_import_overlap([content, b" " + content])

    assert result["files"][0]["unassessed_rows"] == 0
    assert result["overlapping_pairs"][0]["candidate_rows"] == 1


def test_overlaps_are_pairwise_and_utc_offsets_refer_to_same_instant() -> None:
    first = [_row("2024-01-01T00:00:00Z"), _row("2024-01-03T00:00:00Z")]
    second = [
        _row("2024-01-02T01:00:00+01:00"),
        _row("2024-01-04T00:00:00Z"),
    ]
    third = [_row("2024-01-03T00:00:00+00:00")]
    result = summarise_import_overlap([_bytes(first), _bytes(second), _bytes(third)])

    assert result["overlapping_pairs"] == [
        {
            "files": [1, 2],
            "start_utc": "2024-01-02T00:00:00+00:00",
            "end_utc": "2024-01-03T00:00:00+00:00",
            "candidate_rows": 0,
        },
        {
            "files": [1, 3],
            "start_utc": "2024-01-03T00:00:00+00:00",
            "end_utc": "2024-01-03T00:00:00+00:00",
            "candidate_rows": 1,
        },
        {
            "files": [2, 3],
            "start_utc": "2024-01-03T00:00:00+00:00",
            "end_utc": "2024-01-03T00:00:00+00:00",
            "candidate_rows": 0,
        },
    ]


def test_different_offsets_match_same_candidate_and_naive_time_is_utc() -> None:
    first = _row("2024-01-01T12:00:00")
    second = _row("2024-01-01T07:00:00-05:00")
    result = summarise_import_overlap([_bytes([first]), _bytes([second])])

    assert result["overlapping_pairs"][0]["candidate_rows"] == 1
    assert result["overlapping_pairs"][0]["start_utc"] == "2024-01-01T12:00:00+00:00"


def test_mixed_string_formats_parse_independently() -> None:
    first = [_row("2024-01-01T12:00:00Z"), _row("02 January 2024 12:00:00")]
    second = [_row("2024-01-02T12:00:00Z")]
    result = summarise_import_overlap([_bytes(first), _bytes(second)])

    assert result["files"][0]["unparseable_timestamps"] == 0
    assert result["overlapping_pairs"][0]["candidate_rows"] == 1


def test_disjoint_or_undated_spans_do_not_overlap() -> None:
    inputs = [
        _bytes([_row("2024-01-01T00:00:00Z")]),
        _bytes([_row("2024-01-02T00:00:00Z")]),
        _bytes([_row("bad date")]),
    ]
    result = summarise_import_overlap(inputs)

    assert result["overlapping_pairs"] == []
    assert result["files"][2] == {
        "file": 3,
        "unassessed_rows": 1,
        "unparseable_timestamps": 1,
    }


def test_missing_fields_are_unassessed_but_dated_rows_extend_spans() -> None:
    base = _row("2024-01-02T00:00:00Z")
    rows = [
        base,
        {**base, "ts": "invalid"},
        {**base, "ts": None},
        {**base, "master_metadata_album_artist_name": None},
        {**base, "master_metadata_track_name": ""},
        {**base, "ms_played": None},
        {key: value for key, value in base.items() if key != "ms_played"},
        {**base, "ts": "2024-01-04T00:00:00Z", "ms_played": None},
    ]
    other = [_row("2024-01-04T00:00:00Z")]
    result = summarise_import_overlap([_bytes(rows), _bytes(other)])

    assert result["files"][0] == {
        "file": 1,
        "unassessed_rows": 7,
        "unparseable_timestamps": 2,
    }
    assert result["overlapping_pairs"][0]["start_utc"] == "2024-01-04T00:00:00+00:00"
    assert result["overlapping_pairs"][0]["candidate_rows"] == 0


def test_duration_and_raw_track_names_are_part_of_candidate_key() -> None:
    base = _row("2024-01-01T00:00:00Z")
    first = [base, base]
    second = [
        {**base, "ms_played": 60001},
        {**base, "master_metadata_track_name": "synthetic track"},
    ]
    result = summarise_import_overlap([_bytes(first), _bytes(second)])

    assert result["overlapping_pairs"][0]["candidate_rows"] == 0


def test_no_files_or_one_file_has_no_alert() -> None:
    assert summarise_import_overlap([]) == {
        "files": [],
        "identical_groups": [],
        "overlapping_pairs": [],
    }
    result = summarise_import_overlap([_bytes([_row("2024-01-01T00:00:00Z")])])
    assert result["identical_groups"] == []
    assert result["overlapping_pairs"] == []


@pytest.mark.parametrize("content", [b"", b"{", b"\xff", b"{}", b"null", b"[1]"])
def test_invalid_files_raise_even_when_there_is_only_one(content: bytes) -> None:
    with pytest.raises((ValueError, UnicodeDecodeError)):
        summarise_import_overlap([content])


def test_summary_does_not_expose_keys_digests_or_input_bytes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    first = _bytes([_row("2024-01-01T01:00:00Z")])
    second = b" " + first
    result = summarise_import_overlap([first, second])
    serialized = json.dumps(result)

    assert "Synthetic artist" not in serialized
    assert "Synthetic track" not in serialized
    assert "60000" not in serialized
    assert "Synthetic" not in caplog.text
    assert set(result) == {"files", "identical_groups", "overlapping_pairs"}


def test_invalid_composite_values_are_unassessed_not_errors() -> None:
    base = _row("2024-01-01T00:00:00Z")
    rows = [
        {**base, "ts": ["not", "a", "timestamp"]},
        {**base, "ms_played": [60000]},
        {**base, "master_metadata_track_name": {"name": "Synthetic"}},
    ]
    result = summarise_import_overlap([_bytes(rows)])
    assert result["files"][0]["unassessed_rows"] == 3
    assert result["files"][0]["unparseable_timestamps"] == 1


@pytest.mark.parametrize("timestamp", [0, 1, 1.5, True, False])
def test_non_string_timestamp_is_unassessed_and_does_not_extend_span(
    timestamp: object,
) -> None:
    base = _row("1970-01-01T00:00:00Z")
    malformed = {**base, "ts": timestamp}
    result = summarise_import_overlap([_bytes([malformed]), _bytes([base])])

    assert result["files"][0] == {
        "file": 1,
        "unassessed_rows": 1,
        "unparseable_timestamps": 1,
    }
    assert result["overlapping_pairs"] == []


def test_numeric_timestamp_does_not_extend_an_otherwise_valid_span() -> None:
    valid = _row("2024-01-01T00:00:00Z")
    malformed = {**valid, "ts": 0}
    earlier = _row("1970-01-01T00:00:00Z")
    result = summarise_import_overlap([_bytes([malformed, valid]), _bytes([earlier])])

    assert result["files"][0]["unassessed_rows"] == 1
    assert result["files"][0]["unparseable_timestamps"] == 1
    assert result["overlapping_pairs"] == []


@pytest.mark.parametrize("duration", [True, False])
def test_boolean_duration_is_unassessed_and_does_not_match_integer(
    duration: bool,
) -> None:
    base = _row("2024-01-01T00:00:00Z")
    result = summarise_import_overlap(
        [
            _bytes([{**base, "ms_played": duration}]),
            _bytes([{**base, "ms_played": int(duration)}]),
        ]
    )

    assert result["files"][0]["unassessed_rows"] == 1
    assert result["files"][0]["unparseable_timestamps"] == 0
    assert result["overlapping_pairs"][0]["candidate_rows"] == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("master_metadata_album_artist_name", 1),
        ("master_metadata_track_name", True),
        ("ms_played", "not a duration"),
        ("ms_played", float("nan")),
        ("ms_played", float("inf")),
    ],
)
def test_malformed_key_fields_are_unassessed(field: str, value: object) -> None:
    base = _row("2024-01-01T00:00:00Z")
    result = summarise_import_overlap([_bytes([{**base, field: value}])])

    assert result["files"][0]["unassessed_rows"] == 1
    assert result["files"][0]["unparseable_timestamps"] == 0
