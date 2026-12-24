from stedra.workitems.review_scores import parse_review_scores


def test_parses_exact_score_labels_with_optional_markdown_bold() -> None:
    assert parse_review_scores(
        """
        **Code quality score**: 100/100
        Overall risk score: 0
        **Blast radius score**: 45 / 100
        Production disruption risk score: 17/100
        """
    ) == {
        "code_quality": 100,
        "overall_risk": 0,
        "blast_radius": 45,
        "production_disruption": 17,
    }


def test_omits_missing_and_out_of_range_scores() -> None:
    assert parse_review_scores(
        """
        Code quality score: 101/100
        Overall risk score: -1
        Blast radius score: 45/100
        """
    ) == {"blast_radius": 45}


def test_ignores_unanchored_or_duplicate_metrics() -> None:
    assert parse_review_scores(
        """
        This code quality score: 99/100 is explanatory prose.
        Code quality score: 80/100
        Code quality score: 81/100
        Overall risk score: 25/100
        """
    ) == {"overall_risk": 25}
