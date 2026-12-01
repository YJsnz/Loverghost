from __future__ import annotations

from configparser import ConfigParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_systemd_service_is_single_user_loopback_only_and_confined() -> None:
    service = ConfigParser(interpolation=None, strict=False)
    service.read(ROOT / "deployment" / "loverghost.service", encoding="utf-8")

    unit = service["Service"]
    assert unit["user"] == "loverghost"
    assert unit["group"] == "loverghost"
    assert unit["workingdirectory"] == "/opt/loverghost"
    assert unit["environmentfile"] == "/etc/loverghost/env"
    assert "--host 127.0.0.1" in unit["execstart"]
    assert "--workers 1" in unit["execstart"]
    assert "--forwarded-allow-ips=127.0.0.1" in unit["execstart"]
    assert "0.0.0.0" not in unit["execstart"]
    assert unit["protectsystem"] == "strict"
    assert unit["protecthome"] == "true"
    assert unit["nonewprivileges"] == "true"
    assert unit["readwritepaths"] == "/var/lib/loverghost"


def test_production_environment_example_keeps_external_actions_disabled() -> None:
    environment_file = ROOT / "deployment" / "loverghost.env.example"
    values = {
        key: value
        for line in environment_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
        for key, value in [line.split("=", maxsplit=1)]
    }

    assert values["LIFEAGENT_DB"] == "/var/lib/loverghost/loverghost.db"
    assert values["LIFEAGENT_WECHAT_CREDENTIALS"] == "/var/lib/loverghost/weixin-account.json"
    assert values["LIFEAGENT_PROVIDER"] == "mock"
    assert values["LIFEAGENT_AUTONOMY_ENABLED"] == "false"
    assert values["LIFEAGENT_WECHAT_ENABLED"] == "false"
    assert values["LIFEAGENT_WECHAT_PROACTIVE_ENABLED"] == "false"
    assert values["LIFEAGENT_WEB_SEARCH_ENABLED"] == "false"
    assert "DEEPSEEK_API_KEY" not in values
    assert "BRAVE_SEARCH_API_KEY" not in values
