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

### Usage: build_local.sh ARROW_CPP_CHECKOUT BUILD_DIR DIST_DIR
### Requires a configured vcpkg checkout (VCPKG_ROOT_LOCAL) and Maven 3.9 (MAVEN).
set -euo pipefail
if [ "$#" -ne 3 ]; then
  echo "Usage: $0 ARROW_CPP_CHECKOUT BUILD_DIR DIST_DIR" >&2
  exit 2
fi
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; then
  echo "Local build currently supports Apple Silicon only" >&2
  exit 1
fi
if [ "${CI:-false}" != false ] || [ "${GITHUB_ACTIONS:-false}" != false ]; then
  echo "This local installer must not run in CI" >&2
  exit 1
fi
: "${VCPKG_ROOT_LOCAL:?Set VCPKG_ROOT_LOCAL to the vcpkg checkout selected by .env}"
: "${MAVEN:=mvn}"
root="$(cd "$(dirname "$0")/../.." && pwd -P)"
cpp="$(cd "$1" && pwd -P)"
mkdir -p "$2" "$3"
build="$(cd "$2" && pwd -P)"
dist="$(cd "$3" && pwd -P)"
for source in "${root}" "${cpp}"; do
  case "${build}/" in "${source}/"*) echo "Build directory overlaps sources" >&2; exit 1 ;; esac
  case "${dist}/" in "${source}/"*) echo "Dist directory overlaps sources" >&2; exit 1 ;; esac
  case "${source}/" in "${build}/"*|"${dist}/"*) echo "Output directory contains sources" >&2; exit 1 ;; esac
done
owner="$(printf '%s\n%s' "${root}" "${cpp}")"
if [ -e "${build}/.local-build-owner" ]; then
  [ "$(cat "${build}/.local-build-owner")" = "${owner}" ] || { echo "Build directory belongs to another checkout" >&2; exit 1; }
elif [ -n "$(ls -A "${build}")" ]; then
  echo "Refusing to modify an unowned build directory" >&2
  exit 1
fi
if [ -e "${dist}/.local-build-owner" ]; then
  [ "$(cat "${dist}/.local-build-owner")" = "${owner}" ] || { echo "Dist directory belongs to another checkout" >&2; exit 1; }
elif [ -n "$(ls -A "${dist}")" ]; then
  echo "Refusing to modify an unowned dist directory" >&2
  exit 1
fi
printf '%s\n' "${owner}" >"${build}/.local-build-owner"
printf '%s\n' "${owner}" >"${dist}/.local-build-owner"
version="$(xmllint --xpath 'string(/*[local-name()="project"]/*[local-name()="version"])' "${root}/pom.xml")"
case "${version}" in *-SNAPSHOT) ;; *) echo "Configure a distinct SNAPSHOT reactor version with Maven versions:set first" >&2; exit 1 ;; esac
declared="$(sed -n 's/^VCPKG="\([0-9a-f]*\)".*/\1/p' "${root}/.env")"
[ "$(git -C "${VCPKG_ROOT_LOCAL}" rev-parse HEAD)" = "${declared}" ] || { echo "vcpkg must match .env" >&2; exit 1; }
fingerprint() {
  (
    cd "$1"
    git ls-files --cached --others --exclude-standard -z | while IFS= read -r -d '' name; do
      case "${name}" in target/*|*/target/*|arrow-git.properties|*/.flattened-pom.xml) continue ;; esac
      if [ -f "${name}" ]; then shasum -a 256 "${name}"; else printf 'deleted %s\n' "${name}"; fi
    done
  ) | shasum -a 256 | awk '{print $1}'
}
cpp_hash="$(fingerprint "${cpp}")"
java_hash="$(fingerprint "${root}")"
copy="${build}/source/arrow"
mkdir -p "${build}/source"
if [ ! -e "${copy}/.git" ]; then
  git -C "${cpp}" worktree add --detach "${copy}" HEAD
fi
git -C "${copy}" update-ref --no-deref HEAD "$(git -C "${cpp}" rev-parse HEAD)"
git -C "${copy}" read-tree HEAD
rsync -a --delete --exclude=.git --exclude=target/ --exclude=/build/ --exclude=/dist/ "${cpp}/" "${copy}/"
### Apply #116's workarounds to the owned copy, never the developer checkout.
perl -0pi -e 's/\Qcctools-([0-9.]+)\E/cctools(_ld)?-([0-9.]+)/g' "${copy}/cpp/cmake_modules/BuildUtils.cmake"
perl -0pi -e 'if (/return NAN;/) { my $n = () = /return NAN;/g; die "Audit Gandiva NAN workaround" if $n != 1; s/#include <cmath>/#include <cmath>\n#include <limits>/; s/return NAN;/return std::numeric_limits<gdv_float64>::quiet_NaN();/; }' "${copy}/cpp/src/gandiva/precompiled/arithmetic_ops.cc"
export ARROW_CLEAN_BUILD=OFF ARROW_ACERO=OFF ARROW_DATASET=OFF ARROW_ORC=OFF ARROW_S3=OFF
export ARROW_GANDIVA=ON ARROW_PARQUET=ON ARROW_USE_CCACHE=ON
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-12.0}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-4}"
export CCACHE_BASEDIR="${CCACHE_BASEDIR:-${build}}"
export CCACHE_COMPILERCHECK="${CCACHE_COMPILERCHECK:-content}"
export JAVA_JNI_CMAKE_ARGS="${JAVA_JNI_CMAKE_ARGS:-} -DCMAKE_CXX_STANDARD=20 -DCMAKE_POLICY_VERSION_MINIMUM=3.10 -DCMAKE_FIND_PACKAGE_PREFER_CONFIG=ON -DCMAKE_OSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET}"
bash "${root}/ci/scripts/jni_macos_build.sh" "${root}" "${copy}" "${build}/native" "${dist}" \
  -DCMAKE_CXX_STANDARD=20 -DCMAKE_POLICY_VERSION_MINIMUM=3.10 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET}" \
  -DARROW_COMPUTE=ON -DARROW_WITH_SNAPPY=ON -DARROW_WITH_ZLIB=ON -DARROW_WITH_ZSTD=ON -DARROW_WITH_LZ4=ON
[ "${cpp_hash}" = "$(fingerprint "${cpp}")" ] && [ "${java_hash}" = "$(fingerprint "${root}")" ] || { echo "Sources changed during build; rerun" >&2; exit 1; }
package="${dist}/arrow_parquet/osx-aarch_64"
cpp_version="$(PKG_CONFIG_LIBDIR="${package}/lib/pkgconfig" PKG_CONFIG_PATH='' pkg-config --modversion arrow-parquet)"
metadata="${dist}/gandiva_jni/aarch_64/gandiva_jni.metadata.json"
jq -n --arg version "${version}" --arg cpp_version "${cpp_version}" \
  --arg cpp_revision "$(git -C "${cpp}" rev-parse HEAD)" --arg cpp_hash "${cpp_hash}" \
  --arg java_revision "$(git -C "${root}" rev-parse HEAD)" --arg java_hash "${java_hash}" \
  --arg target "${MACOSX_DEPLOYMENT_TARGET}" \
  --arg native_hash "$(shasum -a 256 "${dist}/gandiva_jni/aarch_64/libgandiva_jni.dylib" | awk '{print $1}')" \
  '{schema:1,arrow_version:$version,arrow_cpp_version:$cpp_version,arrow_cpp:{revision:$cpp_revision,sha256:$cpp_hash},arrow_java:{revision:$java_revision,sha256:$java_hash},deployment_target:$target,gandiva_library_sha256:$native_hash}' >"${metadata}"
mkdir -p "${package}/META-INF/arrow"
cp "${metadata}" "${package}/META-INF/arrow/native-build.json"
cd "${root}"
"${MAVEN}" -B -ntp -Parrow-jni,arrow-c-data -Darrow.cpp.build.dir="${dist}" -Darrow.c.jni.dist.dir="${dist}" -DskipTests clean install
sdk_jar="${dist}/arrow-parquet-${version}-osx-aarch_64.jar"
jar cf "${sdk_jar}" -C "${package}" .
"${MAVEN}" -B -ntp -N org.apache.maven.plugins:maven-install-plugin:3.1.2:install-file \
  -Dfile="${sdk_jar}" -DgroupId=org.apache.arrow -DartifactId=arrow-parquet \
  -Dversion="${version}" -Dclassifier=osx-aarch_64 -Dpackaging=jar -DgeneratePom=true
printf 'Installed Arrow Java and osx-aarch_64 SDK: %s\n' "${version}"
