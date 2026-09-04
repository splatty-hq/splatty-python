from splatty import DEFAULT_URL, Configuration


def test_defaults():
    config = Configuration()
    assert config.url == DEFAULT_URL
    assert config.dsn is None
    assert config.environment == "development"
    assert config.enabled is True
    assert config.logs is True
    assert config.capture_unhandled is False
    assert config.send_default_pii is False
    assert config.context_lines == 5
    assert config.open_timeout == 5.0
    assert config.read_timeout == 10.0


def test_reads_environment_variables(monkeypatch):
    monkeypatch.setenv("SPLATTY_URL", "http://env.example")
    monkeypatch.setenv("SPLATTY_DSN", "env-dsn")
    monkeypatch.setenv("SPLATTY_ENVIRONMENT", "staging")
    monkeypatch.setenv("SPLATTY_RELEASE", "1.2.3")
    config = Configuration()
    assert config.url == "http://env.example"
    assert config.dsn == "env-dsn"
    assert config.environment == "staging"
    assert config.release == "1.2.3"


def test_explicit_options_override_environment(monkeypatch):
    monkeypatch.setenv("SPLATTY_DSN", "env-dsn")
    config = Configuration(dsn="explicit")
    assert config.dsn == "explicit"


def test_validate_disables_without_dsn(caplog):
    config = Configuration(url="http://example.com")
    with caplog.at_level("WARNING", logger="splatty"):
        config.validate()
    assert not config.is_enabled()
    assert "config.dsn is required" in caplog.text


def test_validate_disables_on_url_without_host(caplog):
    config = Configuration(url="not-a-url", dsn="abc")
    with caplog.at_level("WARNING", logger="splatty"):
        config.validate()
    assert not config.is_enabled()
    assert "scheme + host" in caplog.text


def test_validate_never_raises_on_malformed_url(caplog):
    config = Configuration(url="http://[::1", dsn="abc")
    with caplog.at_level("WARNING", logger="splatty"):
        config.validate()
    assert not config.is_enabled()


def test_validate_keeps_valid_config_enabled():
    config = Configuration(url="http://example.com:3000", dsn="abc")
    config.validate()
    assert config.is_enabled()


def test_enabled_false_wins():
    config = Configuration(url="http://example.com", dsn="abc", enabled=False)
    config.validate()
    assert not config.is_enabled()


def test_envelope_url_strips_trailing_slashes():
    config = Configuration(url="http://example.com///", dsn="abc")
    assert config.envelope_url() == "http://example.com/api/envelope"


def test_dsn_key():
    assert Configuration(dsn="abc").dsn_key() == "abc"
    assert Configuration().dsn_key() == ""
