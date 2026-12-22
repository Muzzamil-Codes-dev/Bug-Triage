import tomllib

from evaluation.dataset import (
    SEVERITIES,
    SPLITS,
    TEAMS_FILE,
    load_reports,
    load_teams,
    simplify_team,
)

REPORTS = load_reports()
BY_ID = {report.id: report for report in REPORTS}


def test_ids_are_unique_and_values_are_known():
    teams = set(load_teams().values())

    assert len(BY_ID) == len(REPORTS) == 30
    for report in REPORTS:
        assert report.split in SPLITS
        assert report.severity in report.severity_ok
        assert set(report.severity_ok) <= set(SEVERITIES)
        assert report.team is None or report.team in teams


def test_duplicate_pairs_share_a_split_and_the_original_comes_first():
    pairs = [report for report in REPORTS if report.duplicate_of]
    order = list(BY_ID)

    assert len(pairs) == 6
    for report in pairs:
        assert BY_ID[report.duplicate_of].split == report.split
        assert order.index(report.duplicate_of) < order.index(report.id)


def test_every_fact_to_find_is_supported_by_the_report():
    # Other spellings are fine, but one of them must be in the report itself.
    for report in REPORTS:
        for spellings in report.must_find:
            text = report.report.lower()
            assert any(s.lower() in text for s in spellings), (report.id, spellings)


def test_no_team_name_belongs_to_two_teams():
    teams = load_teams()
    groups = tomllib.loads(TEAMS_FILE.read_text(encoding="utf-8"))

    for team, names in groups.items():
        assert all(teams[simplify_team(name)] == team for name in names)
    assert teams[simplify_team("Payments Team")] == "payments"
    assert teams[simplify_team("Web / Frontend")] == "storefront"
    assert simplify_team("The Marketing Team") not in teams


def test_loading_one_split():
    assert len(load_reports("dev")) == 18
    assert len(load_reports("test")) == 12
