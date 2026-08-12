"""
Test transformation logic via transform_log.json: roster deduplication and population reconciliation.
No ETL is re-run; these tests validate the transform log artifacts.
"""


def test_roster_dedupe_matches_expected_counts(transform_log):
    """Roster deduplication matches expected behavior."""
    roster = transform_log["roster_dedupe"]
    assert roster["rows_in"] == 1011, f"Expected 1011 raw roster rows, got {roster['rows_in']}"
    assert roster["exact_duplicate_rows_dropped"] == 1, f"Expected 1 duplicate dropped, got {roster['exact_duplicate_rows_dropped']}"
    assert roster["rows_out"] == 1010, f"Expected 1010 deduplicated rows, got {roster['rows_out']}"


def test_population_reconciliation(transform_log):
    """Population counts and relationships are internally consistent."""
    roster = transform_log["roster_dedupe"]
    matching = transform_log["player_matching"]

    roster_out = roster["rows_out"]  # 1010
    matched = matching["matched_to_roster"]  # 314
    unmatched = matching["unmatched"]  # 142
    stats_total = matching["stats_identities_total"]  # 456

    roster_only = roster_out - matched  # 696

    assert matched + unmatched == stats_total, (
        f"Matched ({matched}) + Unmatched ({unmatched}) != Stats total ({stats_total})"
    )
    assert matched + roster_only == roster_out, (
        f"Matched ({matched}) + Roster-only ({roster_only}) != Roster out ({roster_out})"
    )
    assert roster_out + unmatched == 1152, (
        f"Roster out ({roster_out}) + Unmatched ({unmatched}) != Final players (1152)"
    )
