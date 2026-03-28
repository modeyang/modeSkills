import json
from concurrent.futures import ThreadPoolExecutor

from scripts.registry_store import RegistryStore


def test_registry_add_list_enable_disable_remove(tmp_path):
    store = RegistryStore(tmp_path / "bloggers.json")

    added = store.add(
        blogger_id="MS4w.test",
        alias="techalpha",
        source_ref="https://v.douyin.com/test/",
        tags=["ai"],
    )

    assert added.alias == "techalpha"
    assert len(store.list()) == 1

    disabled = store.set_enabled("techalpha", False)
    assert disabled.enabled is False
    assert store.list(enabled_only=True) == []

    enabled = store.set_enabled("techalpha", True)
    assert enabled.enabled is True

    removed = store.remove("techalpha")
    assert removed.blogger_id == "MS4w.test"
    assert store.list() == []


def test_registry_export_and_clear(tmp_path):
    store = RegistryStore(tmp_path / "bloggers.json")
    store.add(
        blogger_id="MS4w.test.one",
        alias="one",
        source_ref="MS4w.test.one",
    )
    store.add(
        blogger_id="MS4w.test.two",
        alias="two",
        source_ref="MS4w.test.two",
    )

    exported = store.export()
    assert len(exported) == 2

    store.clear()
    assert store.list() == []


def test_registry_store_recovers_corrupted_json(tmp_path):
    registry_path = tmp_path / "bloggers.json"
    registry_path.write_text("{bad json", encoding="utf-8")

    store = RegistryStore(registry_path)
    assert store.list() == []
    assert json.loads(registry_path.read_text(encoding="utf-8")) == []
    assert len(list(tmp_path.glob("bloggers.json.corrupt.*"))) == 1


def test_registry_store_keeps_records_with_extra_fields(tmp_path):
    registry_path = tmp_path / "bloggers.json"
    registry_path.write_text(
        json.dumps(
            [
                {
                    "blogger_id": "MS4w.extra",
                    "alias": "extra",
                    "source_ref": "https://v.douyin.com/extra/",
                    "enabled": True,
                    "tags": ["a"],
                    "added_at": "2026-03-28T12:00:00+08:00",
                    "updated_at": "2026-03-28T12:00:00+08:00",
                    "future_field": "keep-compatible",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    store = RegistryStore(registry_path)
    records = store.list()
    assert len(records) == 1
    assert records[0].blogger_id == "MS4w.extra"

    persisted = json.loads(registry_path.read_text(encoding="utf-8"))
    assert len(persisted) == 1
    assert "future_field" not in persisted[0]


def test_registry_store_concurrent_write_stress(tmp_path):
    store = RegistryStore(tmp_path / "bloggers.json")

    def worker(index: int) -> None:
        alias = f"alias-{index}"
        blogger_id = f"MS4w.concurrent.{index}"
        store.add(
            blogger_id=blogger_id,
            alias=alias,
            source_ref=f"https://v.douyin.com/{index}/",
            tags=["stress"],
        )
        if index % 2 == 0:
            store.set_enabled(alias, False)
            store.set_enabled(alias, True)
        assert store.find(alias) is not None

    with ThreadPoolExecutor(max_workers=12) as executor:
        list(executor.map(worker, range(80)))

    records = store.list()
    assert len(records) == 80
    assert len({record.alias for record in records}) == 80


def test_registry_import_batch_replace(tmp_path):
    store = RegistryStore(tmp_path / "bloggers.json")
    store.add(blogger_id="MS4w.old", alias="old", source_ref="MS4w.old")

    result = store.import_batch(
        [
            {
                "blogger_id": "MS4w.new.one",
                "alias": "new-one",
                "source_ref": "https://v.douyin.com/new-one/",
                "tags": ["one"],
                "enabled": True,
            },
            {
                "blogger_id": "MS4w.new.one",
                "alias": "new-dup",
                "source_ref": "https://v.douyin.com/new-dup/",
                "tags": [],
                "enabled": True,
            },
            {
                "blogger_id": "MS4w.new.two",
                "alias": "new-two",
                "source_ref": "https://v.douyin.com/new-two/",
                "tags": [],
                "enabled": False,
            },
        ],
        replace=True,
    )

    assert result["imported"] == 2
    assert result["skipped"] == 1
    records = store.list()
    assert len(records) == 2
    assert {record.alias for record in records} == {"new-one", "new-two"}
    assert store.find("new-two") is not None
    assert store.find("new-two").enabled is False
