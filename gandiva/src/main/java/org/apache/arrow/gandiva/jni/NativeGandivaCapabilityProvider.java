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

import org.apache.arrow.gandiva.evaluator.GandivaCapabilityProvider;
import org.apache.arrow.gandiva.exceptions.GandivaException;

/** Capability provider backed by the native Gandiva library. */
public class NativeGandivaCapabilityProvider implements GandivaCapabilityProvider {

  @Override
  public byte[] getSupportedDataTypes() throws GandivaException {
    JniLoader.getInstance();
    return new ExpressionRegistryJniHelper().getGandivaSupportedDataTypes();
  }

  @Override
  public byte[] getSupportedFunctions() throws GandivaException {
    JniLoader.getInstance();
    return new ExpressionRegistryJniHelper().getGandivaSupportedFunctions();
  }
}
