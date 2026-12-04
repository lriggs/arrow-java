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

import com.google.common.collect.Lists;
import com.google.common.collect.Sets;
import com.google.protobuf.InvalidProtocolBufferException;
import java.util.Iterator;
import java.util.List;
import java.util.ServiceLoader;
import java.util.Set;
import org.apache.arrow.gandiva.exceptions.GandivaException;
import org.apache.arrow.gandiva.ipc.GandivaTypes;
import org.apache.arrow.gandiva.ipc.GandivaTypes.ExtGandivaType;
import org.apache.arrow.gandiva.ipc.GandivaTypes.GandivaDataTypes;
import org.apache.arrow.gandiva.ipc.GandivaTypes.GandivaFunctions;
import org.apache.arrow.gandiva.ipc.GandivaTypes.GandivaType;
import org.apache.arrow.vector.types.DateUnit;
import org.apache.arrow.vector.types.FloatingPointPrecision;
import org.apache.arrow.vector.types.IntervalUnit;
import org.apache.arrow.vector.types.TimeUnit;
import org.apache.arrow.vector.types.pojo.ArrowType;

/**
 * Used to get the functions and data types supported by Gandiva. All types are in Arrow namespace.
 *
 * <p>The capability descriptors are supplied by a {@link GandivaCapabilityProvider} discovered via
 * {@link ServiceLoader}, so this class decodes them without depending on the native library
 * directly. The native provider ships in the {@code arrow-gandiva} (jni) module.
 */
public class ExpressionRegistry {

  private static final int BIT_WIDTH8 = 8;
  private static final int BIT_WIDTH_16 = 16;
  private static final int BIT_WIDTH_32 = 32;
  private static final int BIT_WIDTH_64 = 64;
  private static final boolean IS_SIGNED_FALSE = false;
  private static final boolean IS_SIGNED_TRUE = true;

  private final Set<ArrowType> supportedTypes;
  private final Set<FunctionSignature> functionSignatures;

  private static volatile ExpressionRegistry INSTANCE;

  private ExpressionRegistry(
      Set<ArrowType> supportedTypes, Set<FunctionSignature> functionSignatures) {
    this.supportedTypes = supportedTypes;
    this.functionSignatures = functionSignatures;
  }

  /**
   * Returns a singleton instance of the class, populated from the discovered {@link
   * GandivaCapabilityProvider}.
   *
   * @return singleton instance
   * @throws GandivaException if no provider is available or its descriptors cannot be parsed.
   */
  public static ExpressionRegistry getInstance() throws GandivaException {
    if (INSTANCE == null) {
      synchronized (ExpressionRegistry.class) {
        if (INSTANCE == null) {
          GandivaCapabilityProvider provider = loadProvider();
          try {
            Set<ArrowType> typesFromGandiva =
                decodeSupportedTypes(provider.getSupportedDataTypes());
            Set<FunctionSignature> functionsFromGandiva =
                decodeSupportedFunctions(provider.getSupportedFunctions());
            INSTANCE = new ExpressionRegistry(typesFromGandiva, functionsFromGandiva);
          } catch (InvalidProtocolBufferException e) {
            throw new GandivaException("Could not parse Gandiva capability descriptors.", e);
          }
        }
      }
    }
    return INSTANCE;
  }

  private static GandivaCapabilityProvider loadProvider() throws GandivaException {
    Iterator<GandivaCapabilityProvider> providers =
        ServiceLoader.load(
                GandivaCapabilityProvider.class, ExpressionRegistry.class.getClassLoader())
            .iterator();
    if (!providers.hasNext()) {
      throw new GandivaException(
          "No GandivaCapabilityProvider found on the classpath. Add the arrow-gandiva (native) "
              + "module, or another provider, to enumerate Gandiva capabilities.");
    }
    return providers.next();
  }

  public Set<FunctionSignature> getSupportedFunctions() {
    return functionSignatures;
  }

  public Set<ArrowType> getSupportedTypes() {
    return supportedTypes;
  }

  static Set<ArrowType> decodeSupportedTypes(byte[] gandivaSupportedDataTypes)
      throws InvalidProtocolBufferException {
    Set<ArrowType> supportedTypes = Sets.newHashSet();
    GandivaDataTypes gandivaDataTypes = GandivaDataTypes.parseFrom(gandivaSupportedDataTypes);
    for (ExtGandivaType type : gandivaDataTypes.getDataTypeList()) {
      supportedTypes.add(getArrowType(type));
    }
    return supportedTypes;
  }

  static Set<FunctionSignature> decodeSupportedFunctions(byte[] gandivaSupportedFunctions)
      throws InvalidProtocolBufferException {
    Set<FunctionSignature> supportedFunctions = Sets.newHashSet();
    GandivaFunctions gandivaFunctions = GandivaFunctions.parseFrom(gandivaSupportedFunctions);
    for (GandivaTypes.FunctionSignature protoFunctionSignature :
        gandivaFunctions.getFunctionList()) {
      String functionName = protoFunctionSignature.getName();
      ArrowType returnType = getArrowType(protoFunctionSignature.getReturnType());
      List<ArrowType> paramTypes = Lists.newArrayList();
      for (ExtGandivaType type : protoFunctionSignature.getParamTypesList()) {
        paramTypes.add(getArrowType(type));
      }
      supportedFunctions.add(new FunctionSignature(functionName, returnType, paramTypes));
    }
    return supportedFunctions;
  }

  private static ArrowType getArrowType(ExtGandivaType type) {
    switch (type.getType().getNumber()) {
      case GandivaType.BOOL_VALUE:
        return ArrowType.Bool.INSTANCE;
      case GandivaType.UINT8_VALUE:
        return new ArrowType.Int(BIT_WIDTH8, IS_SIGNED_FALSE);
      case GandivaType.INT8_VALUE:
        return new ArrowType.Int(BIT_WIDTH8, IS_SIGNED_TRUE);
      case GandivaType.UINT16_VALUE:
        return new ArrowType.Int(BIT_WIDTH_16, IS_SIGNED_FALSE);
      case GandivaType.INT16_VALUE:
        return new ArrowType.Int(BIT_WIDTH_16, IS_SIGNED_TRUE);
      case GandivaType.UINT32_VALUE:
        return new ArrowType.Int(BIT_WIDTH_32, IS_SIGNED_FALSE);
      case GandivaType.INT32_VALUE:
        return new ArrowType.Int(BIT_WIDTH_32, IS_SIGNED_TRUE);
      case GandivaType.UINT64_VALUE:
        return new ArrowType.Int(BIT_WIDTH_64, IS_SIGNED_FALSE);
      case GandivaType.INT64_VALUE:
        return new ArrowType.Int(BIT_WIDTH_64, IS_SIGNED_TRUE);
      case GandivaType.HALF_FLOAT_VALUE:
        return new ArrowType.FloatingPoint(FloatingPointPrecision.HALF);
      case GandivaType.FLOAT_VALUE:
        return new ArrowType.FloatingPoint(FloatingPointPrecision.SINGLE);
      case GandivaType.DOUBLE_VALUE:
        return new ArrowType.FloatingPoint(FloatingPointPrecision.DOUBLE);
      case GandivaType.UTF8_VALUE:
        return new ArrowType.Utf8();
      case GandivaType.BINARY_VALUE:
        return new ArrowType.Binary();
      case GandivaType.DATE32_VALUE:
        return new ArrowType.Date(DateUnit.DAY);
      case GandivaType.DATE64_VALUE:
        return new ArrowType.Date(DateUnit.MILLISECOND);
      case GandivaType.TIMESTAMP_VALUE:
        return new ArrowType.Timestamp(mapArrowTimeUnit(type.getTimeUnit()), null);
      case GandivaType.TIME32_VALUE:
        return new ArrowType.Time(mapArrowTimeUnit(type.getTimeUnit()), BIT_WIDTH_32);
      case GandivaType.TIME64_VALUE:
        return new ArrowType.Time(mapArrowTimeUnit(type.getTimeUnit()), BIT_WIDTH_64);
      case GandivaType.NONE_VALUE:
        return new ArrowType.Null();
      case GandivaType.DECIMAL_VALUE:
        return new ArrowType.Decimal(0, 0, 128);
      case GandivaType.INTERVAL_VALUE:
        return new ArrowType.Interval(mapArrowIntervalUnit(type.getIntervalType()));
      case GandivaType.FIXED_SIZE_BINARY_VALUE:
      case GandivaType.MAP_VALUE:
      case GandivaType.DICTIONARY_VALUE:
      case GandivaType.LIST_VALUE:
      case GandivaType.STRUCT_VALUE:
      case GandivaType.UNION_VALUE:
      default:
        assert false;
    }
    return null;
  }

  private static TimeUnit mapArrowTimeUnit(GandivaTypes.TimeUnit timeUnit) {
    switch (timeUnit.getNumber()) {
      case GandivaTypes.TimeUnit.MICROSEC_VALUE:
        return TimeUnit.MICROSECOND;
      case GandivaTypes.TimeUnit.MILLISEC_VALUE:
        return TimeUnit.MILLISECOND;
      case GandivaTypes.TimeUnit.NANOSEC_VALUE:
        return TimeUnit.NANOSECOND;
      case GandivaTypes.TimeUnit.SEC_VALUE:
        return TimeUnit.SECOND;
      default:
        return null;
    }
  }

  private static IntervalUnit mapArrowIntervalUnit(GandivaTypes.IntervalType intervalType) {
    switch (intervalType.getNumber()) {
      case GandivaTypes.IntervalType.YEAR_MONTH_VALUE:
        return IntervalUnit.YEAR_MONTH;
      case GandivaTypes.IntervalType.DAY_TIME_VALUE:
        return IntervalUnit.DAY_TIME;
      default:
        return null;
    }
  }
}
