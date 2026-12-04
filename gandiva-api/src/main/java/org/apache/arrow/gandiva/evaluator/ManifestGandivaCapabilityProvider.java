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
package org.apache.arrow.gandiva.evaluator;

import java.io.IOException;
import java.io.InputStream;
import org.apache.arrow.gandiva.exceptions.GandivaException;

/**
 * Capability provider backed by a bundled manifest: the serialized {@code GandivaDataTypes} and
 * {@code GandivaFunctions} protobufs captured from the native build and shipped as classpath
 * resources. Lets {@link ExpressionRegistry#getInstance()} enumerate Gandiva's capabilities without
 * loading the native library.
 *
 * <p>The resources are generated at build time (see the manifest generator in the jni module) and
 * are version-locked to the native payload they were captured from.
 */
public class ManifestGandivaCapabilityProvider implements GandivaCapabilityProvider {

  static final String RESOURCE_DIR = "gandiva/capability";
  static final String FUNCTIONS_RESOURCE_NAME = "supported-functions.pbbin";
  static final String DATATYPES_RESOURCE_NAME = "supported-datatypes.pbbin";
  static final String FUNCTIONS_RESOURCE = RESOURCE_DIR + "/" + FUNCTIONS_RESOURCE_NAME;
  static final String DATATYPES_RESOURCE = RESOURCE_DIR + "/" + DATATYPES_RESOURCE_NAME;

  @Override
  public byte[] getSupportedDataTypes() throws GandivaException {
    return read(DATATYPES_RESOURCE);
  }

  @Override
  public byte[] getSupportedFunctions() throws GandivaException {
    return read(FUNCTIONS_RESOURCE);
  }

  private static byte[] read(String resource) throws GandivaException {
    try (InputStream is =
        ManifestGandivaCapabilityProvider.class.getClassLoader().getResourceAsStream(resource)) {
      if (is == null) {
        throw new GandivaException("Gandiva capability manifest resource not found: " + resource);
      }
      return is.readAllBytes();
    } catch (IOException e) {
      throw new GandivaException("Could not read Gandiva capability manifest: " + resource, e);
    }
  }
}
