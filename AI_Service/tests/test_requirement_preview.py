from app import main


def test_requirement_preview_endpoint_trims_text_and_returns_parser_summary(monkeypatch):
    seen = []
    preview = {"recognized": ["CPU: i7"], "unrecognized": [], "complete": True}
    monkeypatch.setattr(main.recommender, "analyze_requirements",
                        lambda text: seen.append(text) or preview)

    response = main.preview_requirements(main.RequirementsPreviewRequest(customRequirements=" CPU i7 "))

    assert seen == ["CPU i7"]
    assert response == preview
