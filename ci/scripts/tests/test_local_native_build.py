# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements. See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership. The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License. You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied. See the License for the
# specific language governing permissions and limitations
# under the License.

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1]


def write_script(path, body, python=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(("#!/usr/bin/env python3\n" if python else
                     "#!/usr/bin/env bash\nset -euo pipefail\n") + body)
    path.chmod(0o755)


def git(directory, *args):
    return subprocess.check_output(
        ["git", "-C", str(directory), *args], text=True, stderr=subprocess.DEVNULL,
    ).strip()


def commit_fixture(directory):
    git(directory, "init")
    git(directory, "add", ".")
    git(directory, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "fixture")
    return git(directory, "rev-parse", "HEAD")


def fingerprint(directory):
    names = git(directory, "ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")
    lines = []
    for name in filter(None, names):
        path = directory / name
        lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {name}\n"
                     if path.is_file() else f"deleted {name}\n")
    return hashlib.sha256("".join(lines).encode()).hexdigest()


class TestLocalNativeBuild(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.java = self.directory / "Java sources"
        self.cpp = self.directory / "C++ sources"
        self.vcpkg = self.directory / "vcpkg"
        self.tools = self.directory / "tools"
        self.build = self.directory / "build output"
        self.dist = self.directory / "dist output"
        self.log = self.directory / "maven.jsonl"
        for path in (self.java / "ci/scripts", self.cpp / "cpp/cmake_modules",
                     self.cpp / "cpp/src/gandiva/precompiled", self.vcpkg, self.tools):
            path.mkdir(parents=True)
        (self.vcpkg / "fixture").write_text("vcpkg\n")
        revision = commit_fixture(self.vcpkg)
        (self.java / ".env").write_text(f'VCPKG="{revision}"\n')
        (self.java / "pom.xml").write_text(
            '<project xmlns="http://maven.apache.org/POM/4.0.0">'
            '<version>19.1.0-local-test-SNAPSHOT</version></project>')
        shutil.copyfile(SCRIPTS / "build_local.sh", self.java / "ci/scripts/build_local.sh")
        (self.cpp / "cpp/cmake_modules/BuildUtils.cmake").write_text("fixture\n")
        (self.cpp / "cpp/src/gandiva/precompiled/arithmetic_ops.cc").write_text("fixture\n")
        self.sentinel = self.cpp / "sentinel"
        self.sentinel.write_text("preserve sources\n")
        self.cpp_revision = commit_fixture(self.cpp)
        write_script(self.tools / "uname", 'case "${1:-}" in -m) echo arm64 ;; *) echo Darwin ;; esac\n')
        write_script(self.tools / "maven", '''import json, os, sys
from pathlib import Path
with open(os.environ["MAVEN_LOG"], "a") as out:
    out.write(json.dumps(sys.argv[1:]) + "\\n")
''', python=True)
        write_script(self.java / "ci/scripts/jni_macos_build.sh",
                     'exec python3 "$(dirname "$0")/native_fixture.py" "$@"\n')
        write_script(self.java / "ci/scripts/native_fixture.py", '''import json, os, sys
from pathlib import Path
dist = Path(sys.argv[4])
sdk = dist / "arrow_parquet/osx-aarch_64"
(sdk / "lib/pkgconfig").mkdir(parents=True, exist_ok=True)
(sdk / "lib/pkgconfig/arrow-parquet.pc").write_text(
    "Name: Arrow Parquet\\nDescription: Fixture\\nVersion: 23.0.1\\n")
native = dist / "gandiva_jni/aarch_64/libgandiva_jni.dylib"
native.parent.mkdir(parents=True, exist_ok=True)
native.write_bytes(b"native fixture")
with open(os.environ["NATIVE_LOG"], "w") as out:
    json.dump({key: os.environ[key] for key in
               ("ARROW_PARQUET", "ARROW_DATASET", "ARROW_ORC", "ARROW_CLEAN_BUILD")}, out)
if os.environ.get("MUTATE_SOURCE"):
    Path(os.environ["MUTATE_SOURCE"]).write_text("changed during build\\n")
''', python=True)
        self.java_revision = commit_fixture(self.java)
        self.env = {
            **os.environ, "PATH": str(self.tools) + os.pathsep + os.environ["PATH"],
            "CI": "false", "GITHUB_ACTIONS": "false", "VCPKG_ROOT_LOCAL": str(self.vcpkg),
            "MAVEN": str(self.tools / "maven"), "MAVEN_LOG": str(self.log),
            "NATIVE_LOG": str(self.directory / "native.json"),
            "MACOSX_DEPLOYMENT_TARGET": "12.0",
        }

    def run_local(self, build=None, dist=None):
        return subprocess.run(
            ["bash", str(self.java / "ci/scripts/build_local.sh"), str(self.cpp),
             str(build or self.build), str(dist or self.dist)],
            env=self.env, capture_output=True, text=True, check=False,
        )

    def assert_rejected(self, result, message):
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertEqual("preserve sources\n", self.sentinel.read_text())
        self.assertFalse(self.log.exists(), "Rejected builds must not install artifacts")

    def test_source_output_overlaps_are_rejected(self):
        for source in (self.java, self.cpp):
            for argument in ("build", "dist"):
                with self.subTest(source=source.name, argument=argument):
                    self.assert_rejected(self.run_local(**{argument: source / "output"}),
                                         "Build directory overlaps sources" if argument == "build"
                                         else "Dist directory overlaps sources")

    def test_outputs_containing_sources_are_rejected(self):
        for argument in ("build", "dist"):
            with self.subTest(argument=argument):
                self.assert_rejected(self.run_local(**{argument: self.directory}),
                                     "Output directory contains sources")

    def test_symlink_into_source_is_rejected(self):
        alias = self.directory / "alias"
        alias.symlink_to(self.cpp, target_is_directory=True)
        self.assert_rejected(self.run_local(build=alias / "output"),
                             "Build directory overlaps sources")

    def test_unowned_outputs_are_preserved(self):
        for argument, output in (("build", self.build), ("dist", self.dist)):
            with self.subTest(argument=argument):
                output.mkdir(exist_ok=True)
                sentinel = output / "sentinel"
                sentinel.write_text("preserve output\n")
                self.assert_rejected(self.run_local(), "unowned")
                self.assertEqual("preserve output\n", sentinel.read_text())
                sentinel.unlink()

    def test_mismatched_owners_are_rejected(self):
        for output in (self.build, self.dist):
            with self.subTest(output=output.name):
                output.mkdir(exist_ok=True)
                marker = output / ".local-build-owner"
                marker.write_text("another checkout\n")
                self.assert_rejected(self.run_local(), "belongs to another checkout")
                self.assertEqual("another checkout\n", marker.read_text())
                marker.unlink()

    def test_source_change_prevents_installation(self):
        self.env["MUTATE_SOURCE"] = str(self.java / "pom.xml")
        self.assert_rejected(self.run_local(), "Sources changed during build")

    def test_cpp_source_change_prevents_installation(self):
        self.env["MUTATE_SOURCE"] = str(self.cpp / "cpp/src/gandiva/precompiled/arithmetic_ops.cc")
        self.assert_rejected(self.run_local(), "Sources changed during build")

    def test_metadata_versions_clean_install_and_cache_preservation(self):
        cpp_hash = fingerprint(self.cpp)
        java_hash = fingerprint(self.java)
        result = self.run_local()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        cache = self.build / "ccache/sentinel"
        cache.parent.mkdir()
        cache.write_bytes(b"preserve cache")
        sidecar = self.dist / "gandiva_jni/aarch_64/gandiva_jni.metadata.json"
        metadata = json.loads(sidecar.read_text())
        expected = {
            "schema": 1, "arrow_version": "19.1.0-local-test-SNAPSHOT",
            "arrow_cpp_version": "23.0.1",
            "arrow_cpp": {"revision": self.cpp_revision, "sha256": cpp_hash},
            "arrow_java": {"revision": self.java_revision, "sha256": java_hash},
            "deployment_target": "12.0",
            "gandiva_library_sha256": hashlib.sha256(b"native fixture").hexdigest(),
        }
        self.assertEqual(expected, metadata)
        for source in ("arrow_cpp", "arrow_java"):
            self.assertRegex(metadata[source]["sha256"], r"^[0-9a-f]{64}$")
        with ZipFile(self.dist / "arrow-parquet-19.1.0-local-test-SNAPSHOT-osx-aarch_64.jar") as jar:
            self.assertEqual(sidecar.read_bytes(), jar.read("META-INF/arrow/native-build.json"))
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(["clean", "install"], calls[0][-2:])
        self.assertIn("-Dversion=19.1.0-local-test-SNAPSHOT", calls[1])
        self.assertEqual({"ARROW_PARQUET": "ON", "ARROW_DATASET": "OFF",
                          "ARROW_ORC": "OFF", "ARROW_CLEAN_BUILD": "OFF"},
                         json.loads((self.directory / "native.json").read_text()))
        self.assertEqual("", git(self.cpp, "status", "--porcelain"))
        result = self.run_local()
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(metadata, json.loads(sidecar.read_text()))
        self.assertEqual(b"preserve cache", cache.read_bytes())


class TestNativeDrivers(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.tools = self.directory / "tools"
        self.tools.mkdir()
        self.env = {**os.environ, "PATH": str(self.tools) + os.pathsep + os.environ["PATH"],
                    "ARROW_USE_CCACHE": "OFF"}

    def test_full_distribution_uses_maven_linux_sdks_and_preserves_mac_sdk(self):
        source = self.directory / "source"
        jni = self.directory / "native outputs"
        home = self.directory / "home"
        source.mkdir()
        home.mkdir()
        version = "19.1.0-distribution-test"
        (source / "pom.xml").write_text(
            '<project xmlns="http://maven.apache.org/POM/4.0.0">'
            f'<version>{version}</version></project>')
        for platform in ("linux-x86_64", "linux-aarch_64", "osx-aarch_64"):
            sdk = jni / "arrow_parquet" / platform
            for name in ("ARROW_CPP_REVISION", "META-INF/LICENSE", "META-INF/NOTICE",
                         "include/arrow/api.h", "include/arrow/c/bridge.h",
                         "include/parquet/arrow/writer.h", "lib/libarrow.a", "lib/libparquet.a"):
                path = sdk / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("a" * 40 + "\n" if name == "ARROW_CPP_REVISION" else "fixture\n")
            pc = sdk / "lib/pkgconfig/arrow-parquet.pc"
            pc.parent.mkdir()
            pc.write_text("prefix=${pcfiledir}/../..\nVersion: 23.0.1\nLibs: -lparquet -larrow\n")
        write_script(self.tools / "gpg", "cat >/dev/null\n")
        write_script(self.tools / "mvn", '''import os, subprocess, sys
from pathlib import Path
if "install" in sys.argv:
    assert "-Darrow.parquet.sdk.skip=false" in sys.argv
    directory = next(arg.split("=", 1)[1] for arg in sys.argv
                     if arg.startswith("-Darrow.parquet.sdk.directory="))
    version = os.environ["SDK_VERSION"]
    output = Path(os.environ["HOME"]) / ".m2/repository/org/apache/arrow/arrow-parquet" / version
    subprocess.run(["bash", os.environ["SDK_PACKAGER"], directory, str(output), version], check=True)
    (output / f"arrow-parquet-{version}.pom").write_text(
        '<project xmlns="http://maven.apache.org/POM/4.0.0"><packaging>pom</packaging></project>')
''', python=True)
        env = {**self.env, "HOME": str(home), "SDK_VERSION": version,
               "SDK_PACKAGER": str(SCRIPTS / "package_linux_parquet_sdk.sh")}
        dist = self.directory / "distribution"
        result = subprocess.run(["bash", str(SCRIPTS / "jni_full_build.sh"),
                                 str(source), str(jni), str(dist)], env=env,
                                capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(
            {f"arrow-parquet-{version}{suffix}.jar" for suffix in
             ("", "-linux-x86_64", "-linux-aarch_64", "-osx-aarch_64")},
            {path.name for path in dist.glob("*.jar")},
        )
        ns = {"m": "http://maven.apache.org/POM/4.0.0"}
        pom = ET.parse(dist / f"arrow-parquet-{version}.pom").getroot()
        self.assertEqual("pom", pom.findtext("m:packaging", namespaces=ns))
        with ZipFile(dist / f"arrow-parquet-{version}-osx-aarch_64.jar") as jar:
            self.assertEqual(b"a" * 40 + b"\n", jar.read("ARROW_CPP_REVISION"))
        self.assertTrue((dist / f"arrow-parquet-{version}.pom.sha256").is_file())

    def test_sdk_packager_preserves_pkgconfig_paths_with_spaces(self):
        source = self.directory / "source"
        install = self.directory / "install with spaces"
        dist = self.directory / "dist with spaces"
        source.mkdir()
        (source / "LICENSE.txt").write_text("license\n")
        (source / "NOTICE.txt").write_text("notice\n")
        commit_fixture(source)
        pc = install / "lib/pkgconfig"
        pc.mkdir(parents=True)
        (install / "include").mkdir()
        for name in ("parquet", "arrow-compute"):
            (install / f"lib/lib{name}.a").write_bytes(b"archive fixture")
            (pc / f"{name}.pc").write_text(
                f'prefix={install}\nName: {name}\nDescription: Fixture\nVersion: 23.0.1\n'
                f'Libs: -L"${{prefix}}/lib" -l{name}\nCflags: -I"${{prefix}}/include"\n')
        write_script(self.tools / "compiler", '''import json, os, sys
from pathlib import Path
args = sys.argv[1:]
assert all(Path(arg[2:]).is_dir() for arg in args if arg.startswith(("-L", "-I")))
assert "-lparquet" in args and "-larrow-compute" in args
Path(os.environ["COMPILER_LOG"]).write_text(json.dumps(args))
output = Path(args[args.index("-o") + 1])
output.write_text("#!/bin/sh\\nexit 0\\n")
output.chmod(0o755)
''', python=True)
        env = {**self.env, "CXX": str(self.tools / "compiler"), "PKG_CONFIG_PATH": "",
               "PKG_CONFIG_LIBDIR": str(pc), "COMPILER_LOG": str(self.directory / "compiler.json")}
        result = subprocess.run(["bash", str(SCRIPTS / "arrow_parquet_package.sh"),
                                 str(source), str(install), str(dist)], env=env,
                                capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        options = json.loads((self.directory / "compiler.json").read_text())
        self.assertEqual(1, sum(arg.startswith("-L") for arg in options))
        self.assertEqual(1, sum(arg.startswith("-I") for arg in options))
        self.assertTrue(all("dist with spaces" in arg for arg in options if arg.startswith(("-L", "-I"))))
        sdk = next(dist.rglob("arrow-parquet.pc")).parent.parent.parent
        relocated = self.directory / "relocated SDK with spaces"
        shutil.copytree(sdk, relocated)
        relocated_env = {**env, "PKG_CONFIG_PATH": "",
                         "PKG_CONFIG_LIBDIR": str(relocated / "lib/pkgconfig")}
        flags = subprocess.check_output(
            ["pkg-config", f"--define-variable=prefix={relocated}",
             "--cflags", "--libs", "arrow-parquet"], env=relocated_env, text=True,
        )
        self.assertEqual(
            {f"-I{relocated}/include", f"-L{relocated}/lib"},
            {arg for arg in shlex.split(flags) if arg.startswith(("-L", "-I"))},
        )

    def test_mac_parquet_off_does_not_package_clean_or_incremental_outputs(self):
        source = self.directory / "source"
        arrow = self.directory / "arrow/cpp"
        source.mkdir()
        arrow.mkdir(parents=True)
        write_script(source / "ci/scripts/jni_build.sh", 'mkdir -p "$4"\n')
        write_script(source / "ci/scripts/arrow_parquet_package.sh", 'echo "unexpected packaging" >&2\nexit 99\n')
        write_script(self.tools / "arch", "echo arm64\n")
        write_script(self.tools / "cmake", "exit 0\n")
        write_script(self.tools / "archery", "exit 0\n")
        for clean in ("ON", "OFF"):
            with self.subTest(clean=clean):
                build = self.directory / "build"
                stale = build / "cpp-install/lib/pkgconfig/parquet.pc"
                stale.parent.mkdir(parents=True, exist_ok=True)
                stale.write_text("stale Parquet metadata\n")
                env = {**self.env, "ARROW_PARQUET": "OFF", "ARROW_CLEAN_BUILD": clean}
                env.pop("VCPKG_ROOT_LOCAL", None)
                result = subprocess.run(["bash", str(SCRIPTS / "jni_macos_build.sh"),
                                         str(source), str(arrow.parent), str(build), str(self.directory / "dist")],
                                        env=env, capture_output=True, text=True, check=False)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertNotIn("unexpected packaging", result.stderr)


if __name__ == "__main__":
    unittest.main()
