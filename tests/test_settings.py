from behavioral_signal_analysis.config.settings import Settings


def test_settings_use_environment_variables(monkeypatch) -> None:
    monkeypatch.setenv("BSA_CACHE_DB", "tmp/cache.sqlite3")
    monkeypatch.setenv("BSA_STAGING_DIR", "tmp/staging")
    monkeypatch.setenv("BSA_ENV", "test")

    settings = Settings.from_env()

    assert str(settings.cache_db) == "tmp/cache.sqlite3"
    assert str(settings.staging_dir) == "tmp/staging"
    assert settings.environment == "test"
