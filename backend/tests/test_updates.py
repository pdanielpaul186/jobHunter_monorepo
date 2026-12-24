from app.utils.versioning import is_newer, normalize_version, version_tuple


def test_normalize_strips_v_prefix():
    assert normalize_version("v0.1.0.12") == "0.1.0.12"


def test_release_run_number_is_newer_than_package_version():
    assert version_tuple("v0.1.0.2") > version_tuple("0.1.0")
    assert is_newer("v0.1.0.2", "0.1.0") is True
    assert is_newer("v0.1.0.2", "v0.1.0.2") is False
    assert is_newer("v0.1.0.3", "latest") is True


def test_progress_idle_when_no_status_file(tmp_path, monkeypatch):
    from app.api.v1 import updates

    monkeypatch.setattr(updates, "_status_paths", lambda: [tmp_path / "missing.json"])
    payload = updates.read_progress()
    assert payload["state"] == "idle"


def test_completed_update_stamp_hides_release_banner(tmp_path, monkeypatch):
    from app.api.v1 import updates

    installed = tmp_path / "installed.json"
    installed.write_text('{"version":"v0.1.0.5"}', encoding="utf-8")
    monkeypatch.setattr(updates, "_installed_paths", lambda: [installed])
    monkeypatch.setattr(updates, "_status_paths", lambda: [tmp_path / "missing.json"])
    monkeypatch.setattr(updates.settings, "JOBHUNTER_IMAGE_TAG", "local")
    monkeypatch.setattr(updates.settings, "APP_VERSION", "0.1.0")
    assert updates.current_build_id() == "v0.1.0.5"
    assert is_newer("v0.1.0.5", updates.current_build_id()) is False


def test_installed_stamp_wins_over_stale_image_tag(tmp_path, monkeypatch):
    from app.api.v1 import updates

    installed = tmp_path / "installed.json"
    installed.write_text('{"version":"v0.1.0.6"}', encoding="utf-8")
    monkeypatch.setattr(updates, "_installed_paths", lambda: [installed])
    monkeypatch.setattr(updates, "_status_paths", lambda: [tmp_path / "missing.json"])
    monkeypatch.setattr(updates.settings, "JOBHUNTER_IMAGE_TAG", "v0.1.0.5")
    monkeypatch.setattr(updates.settings, "APP_VERSION", "v0.1.0.6")
    assert updates.current_build_id() == "v0.1.0.6"
    assert is_newer("v0.1.0.6", updates.current_build_id()) is False
