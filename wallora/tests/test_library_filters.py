"""Download-date and size filters: the rules (pure logic) and the data they read."""

from __future__ import annotations

import unittest

from wallora import i18n
from wallora.pickerlogic import GB, MB, SORT_KEYS, facets_active, matches_facets, sort_entries

NOW = 1_700_000_000.0
DAY = 86400


def entry(size: int, days_ago: float | None) -> dict:
    downloaded = 0 if days_ago is None else NOW - days_ago * DAY
    return {"title": "x", "size": size, "downloaded": downloaded}


class FacetRulesTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_language("ru")

    def test_any_matches_everything_including_unknown_values(self):
        self.assertTrue(matches_facets(entry(0, None), "any", "any", NOW))
        self.assertFalse(facets_active("any", "any"))

    def test_date_window_counts_from_download_time(self):
        self.assertTrue(matches_facets(entry(1, 6.9), "week", "any", NOW))
        self.assertFalse(matches_facets(entry(1, 7.1), "week", "any", NOW))
        self.assertTrue(matches_facets(entry(1, 29), "month", "any", NOW))
        self.assertFalse(matches_facets(entry(1, 400), "year", "any", NOW))

    def test_unknown_download_time_does_not_match_a_date_filter(self):
        self.assertFalse(matches_facets(entry(MB, None), "year", "any", NOW))

    def test_size_bands_have_no_gaps_or_overlaps(self):
        self.assertTrue(matches_facets(entry(100 * MB - 1, None), "any", "small", NOW))
        self.assertFalse(matches_facets(entry(100 * MB, None), "any", "small", NOW))
        self.assertTrue(matches_facets(entry(100 * MB, None), "any", "medium", NOW))
        self.assertFalse(matches_facets(entry(GB, None), "any", "medium", NOW))
        self.assertTrue(matches_facets(entry(GB, None), "any", "large", NOW))

    def test_unknown_size_does_not_match_a_size_filter(self):
        self.assertFalse(matches_facets(entry(0, 1), "any", "small", NOW))

    def test_both_filters_must_pass(self):
        self.assertTrue(matches_facets(entry(2 * GB, 2), "week", "large", NOW))
        self.assertFalse(matches_facets(entry(2 * GB, 20), "week", "large", NOW))
        self.assertFalse(matches_facets(entry(MB, 2), "week", "large", NOW))

    def test_labels_follow_the_interface_language(self):
        from wallora.pickerlogic import date_filter_label, size_filter_label
        i18n.set_language("en")
        self.assertEqual(date_filter_label("week"), "last 7 days")
        self.assertEqual(size_filter_label("large"), "over 1 GB")
        i18n.set_language("ru")
        self.assertEqual(date_filter_label("week"), "за 7 дней")


class SortTests(unittest.TestCase):
    def setUp(self):
        self.entries = [
            {"title": "Rain", "size": 50 * MB, "downloaded": NOW - 2 * DAY},
            {"title": "Forest", "size": 2 * GB, "downloaded": NOW - 100 * DAY},
            {"title": "Night city", "size": 300 * MB, "downloaded": NOW - 1 * DAY},
        ]

    def titles(self, key):
        return [e["title"] for e in sort_entries(self.entries, key)]

    def test_newest_and_oldest_use_the_download_time(self):
        self.assertEqual(self.titles("newest"), ["Night city", "Rain", "Forest"])
        self.assertEqual(self.titles("oldest"), ["Forest", "Rain", "Night city"])

    def test_name_is_case_insensitive(self):
        entries = [{"title": "b"}, {"title": "A"}, {"title": "c"}]
        self.assertEqual([e["title"] for e in sort_entries(entries, "name")], ["A", "b", "c"])

    def test_largest_and_smallest_use_the_size(self):
        self.assertEqual(self.titles("largest"), ["Forest", "Night city", "Rain"])
        self.assertEqual(self.titles("smallest"), ["Rain", "Night city", "Forest"])

    def test_unknown_dates_and_sizes_always_go_last(self):
        entries = [{"title": "none", "size": 0, "downloaded": 0}, {"title": "known", "size": MB, "downloaded": NOW}]
        for key in ("newest", "oldest", "largest", "smallest"):
            self.assertEqual([e["title"] for e in sort_entries(entries, key)], ["known", "none"], key)

    def test_default_keeps_the_catalogue_order_and_input_is_not_changed(self):
        before = [dict(e) for e in self.entries]
        self.assertEqual(self.titles("default"), ["Rain", "Forest", "Night city"])
        for key in SORT_KEYS:
            sort_entries(self.entries, key)
        self.assertEqual(self.entries, before)

    def test_sort_labels_are_translated(self):
        from wallora.pickerlogic import sort_label
        i18n.set_language("en")
        try:
            self.assertEqual(sort_label("newest"), "Newest first")
            self.assertEqual(sort_label("name"), "By name")
        finally:
            i18n.set_language("ru")


if __name__ == "__main__":
    unittest.main()
