"""Minimal smoke tests for CI — import graph and app wiring."""


def test_settings_load():
    from app.config import get_settings

    settings = get_settings()
    assert settings.APP_NAME == "Job Hunter"
    assert settings.JWT_SECRET


def test_fastapi_app_imports():
    from app.config import get_settings
    from app.main import app

    settings = get_settings()
    assert isinstance(app.title, str)
    assert app.title.strip(), "app.title must be a non-empty string"
    assert app.title == settings.APP_NAME

    paths = [getattr(r, "path", "") for r in app.routes]
    assert any("/health" in (p or "") for p in paths)
    assert any("/updates" in (p or "") for p in paths)
    assert any("/today-stats" in (p or "") for p in paths)
    joined = "".join(p or "" for p in paths)
    assert "resume/text" in joined
    assert "resume/preview" in joined