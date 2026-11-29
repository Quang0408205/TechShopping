import pytest

from app.main import PreferencesBody


@pytest.mark.parametrize("body", [
    {"categoryIds": [9], "customRequirements": None},
    {"categoryIds": [9]},
])
def test_missing_or_null_custom_requirements_become_empty_text(body):
    preferences = PreferencesBody.model_validate(body).to_preferences()

    assert preferences.category_ids == (9,)
    assert preferences.custom_requirements == ""
