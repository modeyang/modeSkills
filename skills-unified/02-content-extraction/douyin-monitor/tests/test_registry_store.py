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
