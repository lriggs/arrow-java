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

find_package(Gandiva REQUIRED)

include_directories(${CMAKE_CURRENT_BINARY_DIR} ${CMAKE_CURRENT_SOURCE_DIR}
                    ${JNI_INCLUDE_DIRS} ${JNI_HEADERS_DIR})

add_jar(arrow_java_jni_gandiva_jar
        src/main/java/org/apache/arrow/gandiva/jni/ConfigurationBuilder.java
        src/main/java/org/apache/arrow/gandiva/jni/JniWrapper.java
        src/main/java/org/apache/arrow/gandiva/jni/ExpressionRegistryJniHelper.java
        ../gandiva-api/src/main/java/org/apache/arrow/gandiva/exceptions/GandivaException.java
        GENERATE_NATIVE_HEADERS
        arrow_java_jni_gandiva_headers)

set(GANDIVA_PROTO_OUTPUT_DIR ${CMAKE_CURRENT_BINARY_DIR})
set(GANDIVA_PROTO_OUTPUT_FILES "${GANDIVA_PROTO_OUTPUT_DIR}/gandiva/types.pb.cc"
                               "${GANDIVA_PROTO_OUTPUT_DIR}/gandiva/types.pb.h")

set_source_files_properties(${GANDIVA_PROTO_OUTPUT_FILES} PROPERTIES GENERATED TRUE)

get_filename_component(GANDIVA_PROTO_DIR ${CMAKE_CURRENT_SOURCE_DIR}/../gandiva-api/proto ABSOLUTE)
get_filename_component(GANDIVA_PROTO_FILE_ABSOLUTE
                       ${GANDIVA_PROTO_DIR}/gandiva/types.proto ABSOLUTE)

find_package(Protobuf REQUIRED)
add_custom_command(OUTPUT ${GANDIVA_PROTO_OUTPUT_FILES}
                   COMMAND protobuf::protoc --proto_path ${GANDIVA_PROTO_DIR} --cpp_out
                           ${GANDIVA_PROTO_OUTPUT_DIR} ${GANDIVA_PROTO_FILE_ABSOLUTE}
                   DEPENDS ${GANDIVA_PROTO_FILE_ABSOLUTE}
                   COMMENT "Running Protobuf compiler on gandiva/types.proto"
                   VERBATIM)

add_custom_target(garrow_java_jni_gandiva_proto ALL DEPENDS ${GANDIVA_PROTO_OUTPUT_FILES})
add_library(arrow_java_jni_gandiva SHARED
            src/main/cpp/config_builder.cc
            src/main/cpp/config_holder.cc
            src/main/cpp/expression_registry_helper.cc
            src/main/cpp/jni_common.cc
            ${GANDIVA_PROTO_OUTPUT_FILES})
set_property(TARGET arrow_java_jni_gandiva PROPERTY OUTPUT_NAME "gandiva_jni")
if(ARROW_JAVA_JNI_ABSL_INCLUDE_DIR)
  target_include_directories(arrow_java_jni_gandiva SYSTEM
                             PRIVATE "${ARROW_JAVA_JNI_ABSL_INCLUDE_DIR}")
endif()
if(ARROW_JAVA_JNI_UTF8_RANGE_INCLUDE_DIR)
  target_include_directories(arrow_java_jni_gandiva SYSTEM
                             PRIVATE "${ARROW_JAVA_JNI_UTF8_RANGE_INCLUDE_DIR}")
endif()
target_link_libraries(arrow_java_jni_gandiva
                      arrow_java_jni_gandiva_headers
                      jni
                      protobuf::libprotobuf
                      Gandiva::gandiva_static)

# Fork-only: generate the Gandiva capability manifest consumed by
# arrow-gandiva-api's ManifestGandivaCapabilityProvider, so the pure API module
# can enumerate Gandiva's functions/types without loading the native library.
# Always runs as part of the native build.
add_executable(gandiva_manifest_generator
               src/main/cpp/gandiva_manifest_generator.cc
               ${GANDIVA_PROTO_OUTPUT_FILES})
target_include_directories(gandiva_manifest_generator PRIVATE ${CMAKE_CURRENT_BINARY_DIR})
if(ARROW_JAVA_JNI_ABSL_INCLUDE_DIR)
  target_include_directories(gandiva_manifest_generator SYSTEM
                             PRIVATE "${ARROW_JAVA_JNI_ABSL_INCLUDE_DIR}")
endif()
if(ARROW_JAVA_JNI_UTF8_RANGE_INCLUDE_DIR)
  target_include_directories(gandiva_manifest_generator SYSTEM
                             PRIVATE "${ARROW_JAVA_JNI_UTF8_RANGE_INCLUDE_DIR}")
endif()
target_link_libraries(gandiva_manifest_generator protobuf::libprotobuf
                      Gandiva::gandiva_static)

get_filename_component(GANDIVA_MANIFEST_DIR
                       ${CMAKE_CURRENT_SOURCE_DIR}/../gandiva-api/src/main/resources/gandiva/capability
                       ABSOLUTE)
set(GANDIVA_MANIFEST_FILES ${GANDIVA_MANIFEST_DIR}/supported-functions.pbbin
                           ${GANDIVA_MANIFEST_DIR}/supported-datatypes.pbbin)
add_custom_command(OUTPUT ${GANDIVA_MANIFEST_FILES}
                   COMMAND ${CMAKE_COMMAND} -E make_directory ${GANDIVA_MANIFEST_DIR}
                   COMMAND gandiva_manifest_generator ${GANDIVA_MANIFEST_FILES}
                   DEPENDS gandiva_manifest_generator
                   COMMENT "Generating Gandiva capability manifest for arrow-gandiva-api"
                   VERBATIM)
add_custom_target(gandiva_capability_manifest ALL DEPENDS ${GANDIVA_MANIFEST_FILES})

# Localize thirdparty symbols using a linker version script. This hides them
# from the client application. The OS X linker does not support the
# version-script option.
if(CMAKE_VERSION VERSION_LESS 3.18)
  if(APPLE OR WIN32)
    set(CXX_LINKER_SUPPORTS_VERSION_SCRIPT FALSE)
  else()
    set(CXX_LINKER_SUPPORTS_VERSION_SCRIPT TRUE)
  endif()
else()
  include(CheckLinkerFlag)
  check_linker_flag(CXX
                    "-Wl,--version-script=${CMAKE_CURRENT_SOURCE_DIR}/src/main/cpp/symbols.map"
                    CXX_LINKER_SUPPORTS_VERSION_SCRIPT)
endif()
# filter out everything that is not needed for the jni bridge
# statically linked stdc++ has conflicts with stdc++ loaded by other libraries.
if(CXX_LINKER_SUPPORTS_VERSION_SCRIPT)
  set_target_properties(arrow_java_jni_gandiva
                        PROPERTIES LINK_FLAGS
                                   "-Wl,--version-script=${CMAKE_CURRENT_SOURCE_DIR}/src/main/cpp/symbols.map"
  )
endif()

set(ARROW_JAVA_JNI_GANDIVA_LIBDIR
    "${CMAKE_INSTALL_PREFIX}/lib/gandiva_jni/${ARROW_JAVA_JNI_ARCH_DIR}")
set(ARROW_JAVA_JNI_GANDIVA_BINDIR
    "${CMAKE_INSTALL_PREFIX}/bin/gandiva_jni/${ARROW_JAVA_JNI_ARCH_DIR}")

install(TARGETS arrow_java_jni_gandiva
        LIBRARY DESTINATION ${ARROW_JAVA_JNI_GANDIVA_LIBDIR}
        RUNTIME DESTINATION ${ARROW_JAVA_JNI_GANDIVA_BINDIR})
