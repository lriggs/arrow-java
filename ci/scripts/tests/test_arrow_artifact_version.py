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

import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]


class TestArrowArtifactVersion(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.java = self.root / "Java checkout with spaces"
        self.java.mkdir()
        self.pom = self.java / "pom.xml"
        self.pom.write_text('<project xmlns="http://maven.apache.org/POM/4.0.0">'
                            '<version>19.1.0-1111111-2222222-dremio</version></project>')
        self.git("init")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.com",
                 "commit", "-m", "fixture")
        self.java_revision = self.git("rev-parse", "HEAD")
        self.cpp_revision = "a" * 40
        self.revisions = []
        for platform in ("x86_64", "aarch_64"):
            folder = self.root / f"native outputs {platform}"
            folder.mkdir()
            file = folder / "ARROW_CPP_REVISION"
            file.write_text(self.cpp_revision + "\n")
            self.revisions.append(file)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.java), *args], text=True,
                                       stderr=subprocess.DEVNULL).strip()

    def version(self):
        return subprocess.run(["bash", str(SCRIPTS / "arrow_artifact_version.sh"),
                               str(self.java), *(str(p) for p in self.revisions)],
                              capture_output=True, text=True, check=False)

    def test_uses_actual_revisions_without_sdk_files_or_source_mutation(self):
        before = self.pom.read_bytes()
        result = self.version()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertRegex(result.stdout.strip(),
                         rf"^19\.1\.0-[0-9]{{14}}-{self.java_revision[:7]}-{self.cpp_revision[:7]}-dremio$")
        self.assertIn(self.java_revision, result.stderr)
        self.assertIn(self.cpp_revision, result.stderr)
        self.assertEqual(before, self.pom.read_bytes())
        self.assertEqual("", self.git("status", "--porcelain"))
        self.assertFalse((self.root / "arrow_parquet").exists())

    def test_mismatched_architecture_revisions_are_rejected(self):
        self.revisions[1].write_text("b" * 40)
        result = self.version()
        self.assertNotEqual(0, result.returncode)
        self.assertIn("Native source revisions differ", result.stderr)
        self.assertEqual("", result.stdout)

    def test_invalid_revision_is_rejected(self):
        self.revisions[1].write_text("abc123")
        result = self.version()
        self.assertNotEqual(0, result.returncode)
        self.assertIn("Invalid native source revision", result.stderr)
        self.assertEqual("", result.stdout)

    def test_missing_revision_is_rejected(self):
        self.revisions[1].unlink()
        result = self.version()
        self.assertNotEqual(0, result.returncode)
        self.assertIn("Missing native source revision", result.stderr)
        self.assertEqual("", result.stdout)

    def test_invalid_base_version_is_rejected(self):
        self.pom.write_text('<project xmlns="http://maven.apache.org/POM/4.0.0">'
                            '<version>not-a-release</version></project>')
        result = self.version()
        self.assertNotEqual(0, result.returncode)
        self.assertIn("Invalid Arrow base version", result.stderr)
        self.assertEqual("", result.stdout)


if __name__ == "__main__":
    unittest.main()
