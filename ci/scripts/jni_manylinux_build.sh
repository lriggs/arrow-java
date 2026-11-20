#!/usr/bin/env bash
#
# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

### This script is like java_jni_build.sh, but is meant for release artifacts
### and hardcodes assumptions about the environment it is being run in.

set -euo pipefail

# shellcheck source=ci/scripts/util_log.sh
. "$(dirname "${0}")/util_log.sh"

github_actions_group_begin "Update llvm"
vcpkg install \
  --debug \
  --clean-after-build \
  --x-install-root="${VCPKG_ROOT}/installed" \
  --x-manifest-root=/arrow/ci/vcpkg \
  --overlay-ports=/arrow/ci/vcpkg/overlay/llvm/ \
  --x-feature=dev \
  --x-feature=flight \
  --x-feature=gcs \
  --x-feature=json \
  --x-feature=parquet \
  --x-feature=gandiva \
  --x-feature=s3
github_actions_group_end

github_actions_group_begin "Prepare arguments"
source_dir="$(cd "${1}" && pwd)"
arrow_dir="$(cd "${2}" && pwd)"
build_dir="${3}"
### The directory where the final binaries will be stored when scripts finish
dist_dir="${4}"
github_actions_group_end

github_actions_group_begin "Install Archery"
pip install -e "${arrow_dir}/dev/archery"
github_actions_group_end

github_actions_group_begin "Clear output directories and leftovers"
rm -rf "${build_dir}"
rm -rf "${dist_dir}"

mkdir -p "${build_dir}"
build_dir="$(cd "${build_dir}" && pwd)"
github_actions_group_end

: "${ARROW_USE_CCACHE:=ON}"
if [ "${ARROW_USE_CCACHE}" == "ON" ]; then
  github_actions_group_begin "ccache statistics before build"
  ccache -sv 2>/dev/null || ccache -s
  github_actions_group_end
fi

github_actions_group_begin "Building Arrow C++ libraries"

: "${VCPKG_ROOT:=/opt/vcpkg}"
: "${VCPKG_FEATURE_FLAGS:=-manifests}"
: "${VCPKG_TARGET_TRIPLET:=${VCPKG_DEFAULT_TRIPLET:-x64-linux-static-release}}"
export VCPKG_TARGET_TRIPLET
### Arrow records static dependencies in its .pc files during configuration.
export PKG_CONFIG_PATH="${VCPKG_ROOT}/installed/${VCPKG_TARGET_TRIPLET}/lib/pkgconfig:${PKG_CONFIG_PATH:-}"

export ARROW_BUILD_TESTS=OFF

export ARROW_DATASET=ON
export ARROW_GANDIVA=ON
export ARROW_ORC=ON
export ARROW_PARQUET=ON

export AWS_EC2_METADATA_DISABLED=TRUE

install_dir="${build_dir}/cpp-install"

# Gandiva compiles its precompiled bitcode with LLVM's clang, which does not find
# the gcc-toolset libstdc++ and falls back to the system one (too old for C++20).
# Pass the host compiler's include directories, as Arrow's cpp_build.sh does.
gandiva_pc_cxx_flags=$(echo | "${CXX:-c++}" -E -Wp,-v -xc++ - 2>&1 |
  grep '^ ' | awk '{print "-isystem;" $1}' | tr '\n' ';')

cmake \
  -S "${arrow_dir}/cpp" \
  -B "${build_dir}/cpp" \
  --preset=ninja-release-jni-linux \
  -DORC_SOURCE=BUNDLED \
  -DARROW_GANDIVA_PC_CXX_FLAGS="${gandiva_pc_cxx_flags}" \
  -Dlz4_SOURCE=BUNDLED \
  -Dsimdjson_SOURCE=BUNDLED \
  -Duriparser_SOURCE=BUNDLED \
  -Dxsimd_SOURCE=BUNDLED \
  -Dutf8proc_SOURCE=BUNDLED \
  -DCMAKE_INSTALL_PREFIX="${install_dir}" \
  -DProtobuf_PROTOC_EXECUTABLE="${VCPKG_ROOT}/installed/${VCPKG_TARGET_TRIPLET}/tools/protobuf/protoc" \
  -DPROTOBUF_PROTOC_EXECUTABLE="${VCPKG_ROOT}/installed/${VCPKG_TARGET_TRIPLET}/tools/protobuf/protoc"
cmake --build "${build_dir}/cpp"
cmake --install "${build_dir}/cpp"
github_actions_group_end

JAVA_JNI_CMAKE_ARGS="-DCMAKE_TOOLCHAIN_FILE=${VCPKG_ROOT}/scripts/buildsystems/vcpkg.cmake"
JAVA_JNI_CMAKE_ARGS="${JAVA_JNI_CMAKE_ARGS} -DVCPKG_TARGET_TRIPLET=${VCPKG_TARGET_TRIPLET}"
JAVA_JNI_CMAKE_ARGS="${JAVA_JNI_CMAKE_ARGS} -DProtobuf_PROTOC_EXECUTABLE=${VCPKG_ROOT}/installed/${VCPKG_TARGET_TRIPLET}/tools/protobuf/protoc"
JAVA_JNI_CMAKE_ARGS="${JAVA_JNI_CMAKE_ARGS} -DPROTOBUF_PROTOC_EXECUTABLE=${VCPKG_ROOT}/installed/${VCPKG_TARGET_TRIPLET}/tools/protobuf/protoc"
export JAVA_JNI_CMAKE_ARGS
"${source_dir}/ci/scripts/jni_build.sh" \
  "${source_dir}" \
  "${install_dir}" \
  "${build_dir}" \
  "${dist_dir}"
"${source_dir}/ci/scripts/arrow_parquet_package.sh" \
  "${arrow_dir}" \
  "${install_dir}" \
  "${dist_dir}" \
  "${VCPKG_ROOT}/installed/${VCPKG_TARGET_TRIPLET}/lib/pkgconfig"

if [ "${ARROW_USE_CCACHE}" == "ON" ]; then
  github_actions_group_begin "ccache statistics after build"
  ccache -sv 2>/dev/null || ccache -s
  github_actions_group_end
fi

github_actions_group_begin "Checking shared dependencies for libraries"
normalized_arch="$(arch)"
case "${normalized_arch}" in
aarch64)
  normalized_arch=aarch_64
  ;;
esac
pushd "${dist_dir}"
archery linking check-dependencies \
  --allow ld-linux-aarch64 \
  --allow ld-linux-x86-64 \
  --allow libc \
  --allow libdl \
  --allow libgcc_s \
  --allow libm \
  --allow libpthread \
  --allow librt \
  --allow libstdc++ \
  --allow libz \
  --allow linux-vdso \
  arrow_cdata_jni/"${normalized_arch}"/libarrow_cdata_jni.so \
  arrow_dataset_jni/"${normalized_arch}"/libarrow_dataset_jni.so \
  arrow_orc_jni/"${normalized_arch}"/libarrow_orc_jni.so \
  gandiva_jni/"${normalized_arch}"/libgandiva_jni.so
popd
github_actions_group_end
