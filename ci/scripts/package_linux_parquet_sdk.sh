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

set -euo pipefail
if [ "$#" -ne 3 ]; then
  echo "Usage: $0 SDK_DIR OUTPUT_DIR MAVEN_VERSION" >&2
  exit 2
fi
sdk_dir="$1"
output_dir="$2"
version="$3"
if [[ ! "${version}" =~ ^[A-Za-z0-9][A-Za-z0-9._+-]*$ ]]; then
  echo "Invalid Maven version: ${version}" >&2
  exit 1
fi

revision=""
cpp_version=""
for platform in linux-x86_64 linux-aarch_64; do
  sdk="${sdk_dir}/${platform}"
  for required in ARROW_CPP_REVISION META-INF/LICENSE META-INF/NOTICE \
    include/arrow/api.h include/arrow/c/bridge.h include/parquet/arrow/writer.h \
    lib/libarrow.a lib/libparquet.a lib/pkgconfig/arrow-parquet.pc; do
    [ -s "${sdk}/${required}" ] || { echo "Incomplete ${platform} SDK: ${required}" >&2; exit 1; }
  done
  selected_revision="$(tr -d '\r\n' <"${sdk}/ARROW_CPP_REVISION")"
  [[ "${selected_revision}" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid ${platform} C++ revision" >&2; exit 1; }
  metadata="${sdk}/lib/pkgconfig/arrow-parquet.pc"
  [ "$(sed -n 's/^prefix=//p' "${metadata}")" = '${pcfiledir}/../..' ] || { echo "Non-relocatable ${platform} SDK" >&2; exit 1; }
  selected_version="$(sed -n 's/^Version:[[:space:]]*//p' "${metadata}")"
  [[ "${selected_version}" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9._+-]+)?$ ]] || { echo "Invalid ${platform} C++ version" >&2; exit 1; }
  if [ -n "${revision}" ] && { [ "${revision}" != "${selected_revision}" ] || [ "${cpp_version}" != "${selected_version}" ]; }; then
    echo "Linux SDKs have different C++ revisions or versions" >&2
    exit 1
  fi
  revision="${selected_revision}"
  cpp_version="${selected_version}"
  library_flags="$(sed -n 's/^Libs:[[:space:]]*//p' "${metadata}")"
  [ -n "${library_flags}" ] || { echo "Missing ${platform} linker flags" >&2; exit 1; }
  read -ra flags <<<"${library_flags}"
  for flag in "${flags[@]}"; do
    case "${flag}" in
      -lc|-lm|-ldl|-lpthread|-lrt|-lstdc++|-lresolv) ;;
      -l*) [ -s "${sdk}/lib/lib${flag#-l}.a" ] || { echo "Missing ${platform} static dependency: ${flag}" >&2; exit 1; } ;;
    esac
  done
done

if [[ "${version}" =~ -([0-9a-f]{7,40})-dremio$ ]] && [[ "${revision}" != "${BASH_REMATCH[1]}"* ]]; then
  echo "SDK C++ revision does not match the Maven version" >&2
  exit 1
fi

mkdir -p "${output_dir}"
for platform in linux-x86_64 linux-aarch_64; do
  jar cf "${output_dir}/arrow-parquet-${version}-${platform}.jar" -C "${sdk_dir}/${platform}" .
done
printf 'Packaged Linux Parquet SDKs at %s (C++ %s, %s)\n' "${version}" "${cpp_version}" "${revision}"
