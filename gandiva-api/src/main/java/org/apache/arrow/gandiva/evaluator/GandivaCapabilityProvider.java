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

import org.apache.arrow.gandiva.exceptions.GandivaException;

/**
 * Supplies the raw Gandiva capability descriptors (the serialized {@code GandivaDataTypes} and
 * {@code GandivaFunctions} protobufs). Implementations decide where the bytes come from — the
 * native library, a bundled manifest, etc. — which lets {@link ExpressionRegistry} enumerate
 * Gandiva's capabilities without a hard dependency on the native module.
 *
 * <p>Discovered via {@link java.util.ServiceLoader}; the native implementation ships in the {@code
 * arrow-gandiva} (jni) module.
 */
public interface GandivaCapabilityProvider {

  /** Returns the serialized {@code GandivaDataTypes} protobuf of supported data types. */
  byte[] getSupportedDataTypes() throws GandivaException;

  /** Returns the serialized {@code GandivaFunctions} protobuf of supported function signatures. */
  byte[] getSupportedFunctions() throws GandivaException;
}
