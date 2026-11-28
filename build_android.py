import argparse
import os
from pathlib import Path
import subprocess
import sys

from flet_android_background.android import configure_android_project
from flet_cli.commands.build import Command


class AndroidBuild(Command):
    def run_flutter(self):
        subprocess.run([
            sys.executable, "-m", "flet_android_notifications.patcher",
            "--project-root", str(self.flutter_dir),
        ], check=True)
        configure_android_project(self.flutter_dir, service_type="dataSync")
        super().run_flutter()


def main():
    os.chdir(Path(__file__).resolve().parent)
    wheels = (Path.cwd() / "android" / "wheels").as_uri()
    os.environ["PIP_FIND_LINKS"] = " ".join(filter(None, (wheels, os.getenv("PIP_FIND_LINKS"))))
    parser = argparse.ArgumentParser()
    command = AndroidBuild(parser)
    options = parser.parse_args(["apk", "--yes", "--log-format", "plain", *sys.argv[1:]])
    command.handle(options)


if __name__ == "__main__":
    main()
