/*
 * Licensed to the Apache Software Foundation (ASF) under one or more
 * contributor license agreements.  See the NOTICE file distributed with
 * this work for additional information regarding copyright ownership.
 * The ASF licenses this file to You under the Apache License, Version 2.0
 * (the "License"); you may not use this file except in compliance with
 * the License.  You may obtain a copy of the License at
 *
 *    http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package org.apache.arrow.gandiva.jni;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;

/**
 * Regenerates the bundled Gandiva capability manifest (consumed by {@code
 * ManifestGandivaCapabilityProvider} in arrow-gandiva-api) from the native library. Run explicitly
 * on a native-enabled build with {@code -Dgandiva.manifest.generate=true}; writes the raw protobuf
 * bytes into the api module's resources (override the target with {@code
 * -Dgandiva.manifest.outputDir=...}).
 */
class GandivaCapabilityManifestGenerator {

  @Test
  @EnabledIfSystemProperty(named = "gandiva.manifest.generate", matches = "true")
  void regenerateManifest() throws Exception {
    NativeGandivaCapabilityProvider provider = new NativeGandivaCapabilityProvider();
    byte[] functions = provider.getSupportedFunctions();
    byte[] dataTypes = provider.getSupportedDataTypes();

    String outputDir =
        System.getProperty(
            "gandiva.manifest.outputDir",
            "../gandiva-api/src/main/resources/gandiva/capability");
    Path dir = Paths.get(outputDir);
    Files.createDirectories(dir);
    Files.write(dir.resolve("supported-functions.pbbin"), functions);
    Files.write(dir.resolve("supported-datatypes.pbbin"), dataTypes);
  }
}
