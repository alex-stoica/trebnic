import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from flet_android_background.android import configure_android_project
from flet_cli.commands.build import Command


REQUIRED_EXTENSIONS = {
    "flet_android_background", "flet_android_notifications", "flet_circular_slider",
    "flet_movable", "flet_stt", "flet_secure_storage",
}


class AndroidBuild(Command):
    def package_python_app(self):
        info = {
            "version": self.options.build_version or self.get_pyproject("project.version"),
            "build": self.options.build_number or self.get_pyproject("tool.flet.build_number"),
        }
        asset = self.package_app_path / "_build_info.json"
        content = json.dumps(info)
        if not asset.exists() or asset.read_text(encoding="utf-8") != content:
            asset.write_text(content, encoding="utf-8")
        patterns = self.get_pyproject("tool.flet.app.exclude") or []
        excluded = list(getattr(self.options, "exclude", None) or [])
        for pattern in patterns:
            if "*" in pattern:
                excluded.extend(sorted(p.relative_to(self.package_app_path).as_posix()
                                       for p in self.package_app_path.glob(pattern)))
            else:
                excluded.append(pattern)
        self.options.exclude = list(dict.fromkeys(excluded))
        return super().package_python_app()

    def missing_registrations(self):
        registration = self.flutter_dir / "lib" / "flet_generated.dart"
        dart = registration.read_text(encoding="utf-8") if registration.is_file() else ""
        pubspec = self.load_yaml(self.pubspec_path) if Path(self.pubspec_path).is_file() else {}
        dependencies = pubspec.get("dependencies", {})
        return sorted(
            name for name in REQUIRED_EXTENSIONS | self.flutter_dependencies.keys()
            if name not in self.flutter_dependencies
            or dependencies.get(name) != self.flutter_dependencies[name]
            or f"package:{name}/{name}.dart" not in dart
            or f"{name}.Extension()" not in dart
        )

    def create_flutter_project(self, second_pass=False):
        if second_pass:
            missing = REQUIRED_EXTENSIONS - self.flutter_dependencies.keys()
            if missing:
                raise RuntimeError(f"Missing Android extension packages: {', '.join(sorted(missing))}")
            if self.missing_registrations():
                (self.build_dir / ".hash" / "template-2").unlink(missing_ok=True)
        elif any(not (self.flutter_packages_dir / name / "pubspec.yaml").is_file() for name in REQUIRED_EXTENSIONS):
            (self.build_dir / ".hash" / "package").unlink(missing_ok=True)
        return super().create_flutter_project(second_pass)

    def run_flutter(self):
        missing = self.missing_registrations()
        if missing:
            raise RuntimeError(f"Unregistered Android extensions: {', '.join(missing)}")
        subprocess.run([
            sys.executable, "-m", "flet_android_notifications.patcher",
            "--project-root", str(self.flutter_dir),
        ], check=True)
        configure_android_project(self.flutter_dir, service_type="dataSync")
        super().run_flutter()


def main():
    os.chdir(Path(__file__).resolve().parent)
    if os.name == "nt":
        # Kotlin DSL cannot resolve its libraries through a Windows cache junction.
        gradle_home = Path(os.environ.get("GRADLE_USER_HOME") or Path.home() / ".gradle")
        os.environ["GRADLE_USER_HOME"] = str(gradle_home.resolve())
    wheels = (Path.cwd() / "android" / "wheels").as_uri()
    os.environ["PIP_FIND_LINKS"] = " ".join(filter(None, (wheels, os.getenv("PIP_FIND_LINKS"))))
    parser = argparse.ArgumentParser()
    command = AndroidBuild(parser)
    options = parser.parse_args(["apk", "--yes", "--log-format", "plain", *sys.argv[1:]])
    command.handle(options)


if __name__ == "__main__":
    main()
