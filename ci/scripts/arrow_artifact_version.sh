#!/usr/bin/env bash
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

### Usage: arrow_artifact_version.sh JAVA_CHECKOUT CPP_REVISION_FILE CPP_REVISION_FILE
### Print a version using the two native producers, without modifying source files.
set -euo pipefail
if [ "$#" -ne 3 ]; then
  echo "Usage: $0 JAVA_CHECKOUT CPP_REVISION_FILE CPP_REVISION_FILE" >&2
  exit 2
fi
java_revision=$(git -C "$1" rev-parse HEAD)
[[ "$java_revision" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid Java revision" >&2; exit 1; }
cpp_revision=""
for file in "$2" "$3"; do
  [ -s "$file" ] || { echo "Missing native source revision: $file" >&2; exit 1; }
  selected=$(tr -d '\r\n' <"$file")
  [[ "$selected" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid native source revision: $file" >&2; exit 1; }
  if [ -n "$cpp_revision" ] && [ "$selected" != "$cpp_revision" ]; then
    echo "Native source revisions differ" >&2
    exit 1
  fi
  cpp_revision="$selected"
done
base=$(python3 - "$1/pom.xml" <<'PY'
import re
import sys
import xml.etree.ElementTree as ET

value = ET.parse(sys.argv[1]).getroot().findtext("{http://maven.apache.org/POM/4.0.0}version", "")
match = re.match(r"^(\d+\.\d+\.\d+)(?:-|$)", value)
if match is None:
    sys.exit("Invalid Arrow base version")
print(match.group(1))
PY
)
timestamp=$(date -u +%Y%m%d%H%M%S)
echo "Arrow Java revision: $java_revision; Arrow C++ revision: $cpp_revision" >&2
printf '%s-%s-%s-%s-dremio\n' "$base" "$timestamp" "${java_revision:0:7}" "${cpp_revision:0:7}"
