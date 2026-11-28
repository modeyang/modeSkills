import json

from scripts import cli


PROFILE_URL = (
    "https://www.douyin.com/user/"
    "MS4wLjABAAAA33imF5ErUiLmgLcmlfCf68r9xzob1LeT2dB43MTnn1NzBUmDbOwbuPB7cy6l_k-Z"
    "?from_tab_name=main&modal_id=7710991668547259686&vid=7705827398658313512"
)


def test_blogger_management_workflow_with_profile_url(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "fetch_blogger_profile", lambda self, blogger_id: {"signature": "测试简介"})

    def run(*args):
        assert cli.run_cli(list(args)) == 0
        return json.loads(capsys.readouterr().out)

    added = run("blogger", "add", PROFILE_URL, "--alias", "验收博主", "--sync-days", "0")
    assert added["blogger"]["blogger_id"] == PROFILE_URL.split("/user/")[1].split("?")[0]
    assert run("blogger", "disable", "验收博主")["blogger"]["enabled"] is False
    assert run("blogger", "list", "--enabled-only")["total_bloggers"] == 0
    assert run("blogger", "enable", "验收博主")["blogger"]["enabled"] is True
    assert run("blogger", "refresh-profiles", "--all")["updated"] == 1
    assert run("blogger", "list")["bloggers"][0]["description"] == "测试简介"
    assert run("blogger", "remove", "验收博主")["removed"]["alias"] == "验收博主"
    assert run("blogger", "list")["total_bloggers"] == 0
