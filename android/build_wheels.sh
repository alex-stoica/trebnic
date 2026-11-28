#!/usr/bin/env bash
set -eo pipefail

: "${NDK_HOME:?Set NDK_HOME to Android NDK r27d}"
output="$(cd "$(dirname "$0")" && pwd)/wheels"
work="$(mktemp -d)"
git -C "$work" init -q
git -C "$work" fetch --depth 1 https://github.com/flet-dev/mobile-forge.git 771eb5833d340d13b437b9df1cfcf742fd1c507b
git -C "$work" checkout -q --detach FETCH_HEAD
cd "$work"

export RUSTUP_TOOLCHAIN=1.100.1
rustup target add aarch64-linux-android armv7-linux-androideabi arm-linux-androideabi x86_64-linux-android
export ANDROID_NDK_HOME="$NDK_HOME" PYTHON_BUILD_RELEASE=20261027 UV_PYTHON=3.14.10
export PIP_FIND_LINKS="$work/dist"
mkdir -p downloads
source_archive=downloads/cryptography-50.0.2.tar.gz
curl -fsSL "https://files.pythonhosted.org/packages/source/c/cryptography/cryptography-50.0.2.tar.gz" -o "$source_archive"
echo "7b46165bb56eb4704e2eaaf86f3c940d19154535d9b0ca7d6d590b04060e00d5  $source_archive" | sha256sum -c -
sed -i 's/version: "48.0.0"/version: "50.0.2"/' recipes/cryptography/meta.yaml
source ./setup.sh "$UV_PYTHON" android
forge android cryptography

mkdir -p "$output"
cp dist/cryptography-50.0.2-*-cp314-cp314-android_24_*.whl "$output/"
