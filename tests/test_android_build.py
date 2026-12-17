import argparse
import json
from unittest.mock import Mock

import pytest

from build_android import AndroidBuild, Command, REQUIRED_EXTENSIONS


@pytest.fixture
def build(tmp_path):
    command = AndroidBuild(argparse.ArgumentParser())
    command.build_dir = tmp_path
    command.flutter_dir = tmp_path / "flutter"
    command.flutter_packages_dir = tmp_path / "flutter-packages"
    (command.flutter_dir / "lib").mkdir(parents=True)
    command.pubspec_path = str(command.flutter_dir / "pubspec.yaml")
    (tmp_path / ".hash").mkdir()
    for name in REQUIRED_EXTENSIONS:
        package = command.flutter_packages_dir / name
        package.mkdir(parents=True)
        (package / "pubspec.yaml").write_text(f"name: {name}")
        command.flutter_dependencies[name] = {"path": str(package)}
    command.save_yaml(command.pubspec_path, {"dependencies": command.flutter_dependencies})
    generated = command.flutter_dir / "lib/flet_generated.dart"
    generated.write_text("\n".join(f"import 'package:{n}/{n}.dart' as {n};" for n in REQUIRED_EXTENSIONS)
                         + "\nList<FletExtension> extensions = [" +
                         ", ".join(f"{n}.Extension()" for n in REQUIRED_EXTENSIONS) + "];")
    return command


@pytest.mark.parametrize("damage", ["none", "empty_registry", "missing_constructor", "wrong_dependency"])
def test_cached_template_checks_real_output(build, monkeypatch, damage):
    stamp = build.build_dir / ".hash/template-2"
    stamp.write_text("unchanged inputs")
    package_stamp = build.build_dir / ".hash/package"
    package_stamp.touch()
    name = "flet_android_notifications"
    generated = build.flutter_dir / "lib/flet_generated.dart"
    if damage == "empty_registry":
        generated.write_text("List<FletExtension> extensions = [];")
    elif damage == "missing_constructor":
        generated.write_text(generated.read_text().replace(f"{name}.Extension()", ""))
    elif damage == "wrong_dependency":
        dependencies = {**build.flutter_dependencies, name: {"path": "old"}}
        build.save_yaml(build.pubspec_path, {"dependencies": dependencies})
    upstream = Mock(return_value=True)
    monkeypatch.setattr(Command, "create_flutter_project", upstream)
    build.create_flutter_project(second_pass=True)
    upstream.assert_called_once_with(True)
    assert stamp.exists() == (damage == "none")
    assert package_stamp.exists()
    if damage != "none":
        with pytest.raises(RuntimeError, match=name):
            build.run_flutter()


def test_missing_dart_package_invalidates_packaging_and_blocks_release(build, monkeypatch):
    name = "flet_stt"
    (build.flutter_packages_dir / name / "pubspec.yaml").unlink()
    del build.flutter_dependencies[name]
    stamp = build.build_dir / ".hash/package"
    stamp.touch()
    monkeypatch.setattr(Command, "create_flutter_project", Mock())
    build.create_flutter_project()
    assert not stamp.exists()
    with pytest.raises(RuntimeError, match=name):
        build.create_flutter_project(second_pass=True)


@pytest.mark.parametrize("override", [False, True])
def test_bundled_version_matches_android_build_options(build, tmp_path, monkeypatch, override):
    build.package_app_path = tmp_path
    build.options = argparse.Namespace(build_version="2.0" if override else None,
                                       build_number=99 if override else None)
    build.get_pyproject = {"project.version": "1.0", "tool.flet.build_number": 10,
                           "tool.flet.app.exclude": ["*.md", ".env.*", "*.db", "storage"]}.get
    for name in ("notes.md", ".env.local", "tasks.db"):
        (tmp_path / name).touch()
    def inspect_bundle():
        assert set(build.options.exclude) == {"notes.md", ".env.local", "tasks.db", "storage"}
        metadata = json.loads((tmp_path / "_build_info.json").read_text(encoding="utf-8"))
        assert metadata == ({"version": "2.0", "build": 99} if override else {"version": "1.0", "build": 10})
    monkeypatch.setattr(Command, "package_python_app", lambda self: inspect_bundle())
    build.package_python_app()
