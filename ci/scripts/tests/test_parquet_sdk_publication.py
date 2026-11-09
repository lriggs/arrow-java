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

import json
import os
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS.parent.parent
PLATFORMS = ("linux-x86_64", "linux-aarch_64")


class TestParquetSdkPublication(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.input = self.directory / "SDK inputs with spaces"
        self.output = self.directory / "SDK output with spaces"
        self.version = "19.1.0-sdk-test-SNAPSHOT"
        self.revision = "a" * 40
        for platform in PLATFORMS:
            files = {
                "ARROW_CPP_REVISION": self.revision + "\n",
                "META-INF/LICENSE": "license\n",
                "META-INF/NOTICE": "notice\n",
                "include/arrow/api.h": "header\n",
                "include/arrow/c/bridge.h": "header\n",
                "include/parquet/arrow/writer.h": "header\n",
                "lib/libarrow.a": "!<arch>\n",
                "lib/libparquet.a": "!<arch>\n",
                "lib/pkgconfig/arrow-parquet.pc": (
                    "prefix=${pcfiledir}/../..\n"
                    "Version: 23.0.1\n"
                    "Libs: -L${libdir} -lparquet -larrow -lm -lpthread\n"
                ),
            }
            for name, value in files.items():
                path = self.input / platform / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(value)

    def package(self, version=None):
        return subprocess.run(
            ["bash", str(SCRIPTS / "package_linux_parquet_sdk.sh"),
             str(self.input), str(self.output), version or self.version],
            capture_output=True, text=True, check=False,
        )

    def metadata(self, platform="linux-aarch_64"):
        return self.input / platform / "lib/pkgconfig/arrow-parquet.pc"

    def assert_rejected(self, message, version=None):
        result = self.package(version)
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertFalse(self.output.exists(), "Validate both SDKs before packaging")

    def test_packages_both_linux_classifiers_without_mac_sdk(self):
        result = self.package()
        self.assertEqual(0, result.returncode, result.stderr)
        expected = {f"arrow-parquet-{self.version}-{platform}.jar" for platform in PLATFORMS}
        self.assertEqual(expected, {path.name for path in self.output.iterdir()})
        for platform in PLATFORMS:
            with ZipFile(self.output / f"arrow-parquet-{self.version}-{platform}.jar") as jar:
                contents = {name: jar.read(name) for name in jar.namelist() if not name.endswith("/") and name != "META-INF/MANIFEST.MF"}
            self.assertEqual(
                {str(path.relative_to(self.input / platform)): path.read_bytes()
                 for path in (self.input / platform).rglob("*") if path.is_file()},
                contents,
            )

    def test_missing_platform_is_rejected(self):
        (self.input / "linux-aarch_64/ARROW_CPP_REVISION").unlink()
        self.assert_rejected("Incomplete linux-aarch_64 SDK")

    def test_missing_header_is_rejected(self):
        (self.input / "linux-x86_64/include/arrow/c/bridge.h").unlink()
        self.assert_rejected("include/arrow/c/bridge.h")

    def test_missing_codec_archive_is_rejected(self):
        self.metadata().write_text(self.metadata().read_text().replace("-lm", "-lzstd -lm"))
        self.assert_rejected("Missing linux-aarch_64 static dependency: -lzstd")

    def test_empty_required_archive_is_rejected(self):
        (self.input / "linux-aarch_64/lib/libarrow.a").write_bytes(b"")
        self.assert_rejected("lib/libarrow.a")

    def test_incomplete_revision_is_rejected(self):
        (self.input / "linux-aarch_64/ARROW_CPP_REVISION").write_text("abc123\n")
        self.assert_rejected("Invalid linux-aarch_64 C++ revision")

    def test_mismatched_revisions_are_rejected(self):
        (self.input / "linux-aarch_64/ARROW_CPP_REVISION").write_text("b" * 40 + "\n")
        self.assert_rejected("different C++ revisions or versions")

    def test_mismatched_cpp_versions_are_rejected(self):
        self.metadata().write_text(self.metadata().read_text().replace("23.0.1", "24.0.0"))
        self.assert_rejected("different C++ revisions or versions")

    def test_missing_cpp_version_is_rejected(self):
        self.metadata().write_text(self.metadata().read_text().replace("Version: 23.0.1\n", ""))
        self.assert_rejected("Invalid linux-aarch_64 C++ version")

    def test_missing_linker_flags_are_rejected(self):
        self.metadata().write_text("prefix=${pcfiledir}/../..\nVersion: 23.0.1\n")
        self.assert_rejected("Missing linux-aarch_64 linker flags")

    def test_non_relocatable_sdk_is_rejected(self):
        self.metadata().write_text(self.metadata().read_text().replace("${pcfiledir}/../..", "/host/lib"))
        self.assert_rejected("Non-relocatable linux-aarch_64 SDK")

    def test_invalid_maven_version_is_rejected(self):
        self.assert_rejected("Invalid Maven version", "../../other")

    def test_commit_suffixed_version_must_match_sdk_revision(self):
        self.assert_rejected("SDK C++ revision does not match the Maven version", "19.1.0-bbbbbbb-dremio")

    def test_matching_commit_suffixed_version_is_accepted(self):
        result = self.package(f"19.1.0-{self.revision[:7]}-dremio")
        self.assertEqual(0, result.returncode, result.stderr)

    def test_linux_driver_exposes_vcpkg_metadata_before_configure(self):
        for triplet in ("amd64-linux-static-release", "arm64-linux-static-release"):
            with self.subTest(triplet=triplet):
                root = self.directory / triplet
                source = root / "arrow-java"
                cpp = root / "arrow/cpp"
                tools = root / "tools"
                vcpkg = root / "vcpkg"
                dependencies = vcpkg / "installed" / triplet / "lib/pkgconfig"
                existing = root / "existing-pkgconfig"
                empty = root / "empty-system-pkgconfig"
                for directory in (source / "ci/scripts", cpp, tools, dependencies, existing, empty):
                    directory.mkdir(parents=True)
                (dependencies / "zlib.pc").write_text(
                    "Name: zlib\nDescription: Static zlib\nVersion: 1.3.1\nLibs: -lz\n"
                )
                scripts = {
                    tools / "vcpkg": "exit 0\n",
                    tools / "pip": "exit 0\n",
                    tools / "archery": "exit 0\n",
                    source / "ci/scripts/jni_build.sh": "exit 0\n",
                    source / "ci/scripts/arrow_parquet_package.sh": (
                        'test -s "${2}/lib/pkgconfig/arrow.pc"\nmkdir -p "$3"\n'
                    ),
                }
                for path, script in scripts.items():
                    path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + script)
                    path.chmod(0o755)
                (cpp / "CMakePresets.json").write_text(json.dumps({
                    "version": 3,
                    "configurePresets": [{"name": "ninja-release-jni-linux", "generator": "Unix Makefiles"}],
                }))
                (cpp / "CMakeLists.txt").write_text(
                    "cmake_minimum_required(VERSION 3.18)\n"
                    "project(DependencyMetadata NONE)\n"
                    "find_package(PkgConfig REQUIRED)\n"
                    "pkg_check_modules(zlib_PC QUIET zlib NO_CMAKE_PATH NO_CMAKE_ENVIRONMENT_PATH)\n"
                    "if(NOT zlib_PC_FOUND)\n"
                    '  message(FATAL_ERROR "zlib metadata is not visible during configuration")\n'
                    "endif()\n"
                    'file(WRITE "${CMAKE_BINARY_DIR}/pkg-config-path.txt" "$ENV{PKG_CONFIG_PATH}")\n'
                    'file(WRITE "${CMAKE_BINARY_DIR}/arrow.pc" "Name: Arrow\\nVersion: 23.0.1\\nRequires.private: zlib\\n")\n'
                    'install(FILES "${CMAKE_BINARY_DIR}/arrow.pc" DESTINATION lib/pkgconfig)\n'
                )
                env = {
                    **os.environ,
                    "PATH": str(tools) + os.pathsep + os.environ["PATH"],
                    "VCPKG_ROOT": str(vcpkg),
                    "VCPKG_DEFAULT_TRIPLET": triplet,
                    "ARROW_USE_CCACHE": "OFF",
                    "PKG_CONFIG_PATH": str(existing),
                    "PKG_CONFIG_LIBDIR": str(empty),
                }
                env.pop("VCPKG_TARGET_TRIPLET", None)
                result = subprocess.run(
                    ["bash", str(SCRIPTS / "jni_manylinux_build.sh"), str(source),
                     str(cpp.parent), str(root / "build"), str(root / "dist")],
                    env=env, capture_output=True, text=True, check=False,
                )
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertEqual(
                    str(dependencies) + os.pathsep + str(existing),
                    (root / "build/cpp/pkg-config-path.txt").read_text(),
                )

    def test_maven_attaches_only_linux_sdks_and_skips_them_locally(self):
        ns = {"m": "http://maven.apache.org/POM/4.0.0"}
        project = ET.parse(ROOT / "parquet-sdk/pom.xml").getroot()
        self.assertEqual("arrow-parquet", project.findtext("m:artifactId", namespaces=ns))
        self.assertEqual("pom", project.findtext("m:packaging", namespaces=ns))
        self.assertEqual("true", project.findtext("m:properties/m:arrow.parquet.sdk.skip", namespaces=ns))
        artifacts = project.findall(".//m:artifacts/m:artifact", ns)
        self.assertEqual(
            {platform: f"${{project.build.directory}}/arrow-parquet-${{project.version}}-{platform}.jar" for platform in PLATFORMS},
            {artifact.findtext("m:classifier", namespaces=ns): artifact.findtext("m:file", namespaces=ns) for artifact in artifacts},
        )
        self.assertEqual("${arrow.parquet.sdk.skip}", project.findtext(".//m:skipAttach", namespaces=ns))
        root = ET.parse(ROOT / "pom.xml").getroot()
        profile = next(profile for profile in root.findall("m:profiles/m:profile", ns) if profile.findtext("m:id", namespaces=ns) == "arrow-jni")
        self.assertIn("parquet-sdk", [module.text for module in profile.findall("m:modules/m:module", ns)])
        self.assertIn("-Darrow.parquet.sdk.skip=false", (ROOT / ".pipeline/extensions/preBuild/action.yml").read_text())


if __name__ == "__main__":
    unittest.main()
