// Licensed to the Apache Software Foundation (ASF) under one
// or more contributor license agreements.  See the NOTICE file
// distributed with this work for additional information
// regarding copyright ownership.  The ASF licenses this file
// to you under the Apache License, Version 2.0 (the
// "License"); you may not use this file except in compliance
// with the License.  You may obtain a copy of the License at
//
//   http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing,
// software distributed under the License is distributed on an
// "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
// KIND, either express or implied.  See the License for the
// specific language governing permissions and limitations
// under the License.

// Fork-only tool. Serializes Gandiva's supported data types and function
// signatures to the GandivaDataTypes / GandivaFunctions protobufs and writes
// them as the capability manifest consumed by arrow-gandiva-api's
// ManifestGandivaCapabilityProvider. This is the same data the JNI helper
// (expression_registry_helper.cc) returns to the native ExpressionRegistry
// path, captured at build time so the pure API module can enumerate Gandiva's
// capabilities without loading the native library.

#include <fstream>
#include <iostream>
#include <string>

#include <gandiva/arrow.h>
#include <gandiva/expression_registry.h>
#include <gandiva/types.pb.h>

using gandiva::DataTypePtr;
using gandiva::ExpressionRegistry;

namespace {

gandiva::types::TimeUnit MapTimeUnit(arrow::TimeUnit::type& unit) {
  switch (unit) {
    case arrow::TimeUnit::MILLI:
      return gandiva::types::TimeUnit::MILLISEC;
    case arrow::TimeUnit::SECOND:
      return gandiva::types::TimeUnit::SEC;
    case arrow::TimeUnit::MICRO:
      return gandiva::types::TimeUnit::MICROSEC;
    case arrow::TimeUnit::NANO:
      return gandiva::types::TimeUnit::NANOSEC;
  }
  // satisfy gcc. should be unreachable.
  return gandiva::types::TimeUnit::SEC;
}

void ArrowToProtobuf(DataTypePtr type, gandiva::types::ExtGandivaType* gandiva_data_type) {
  switch (type->id()) {
    case arrow::Type::BOOL:
      gandiva_data_type->set_type(gandiva::types::GandivaType::BOOL);
      break;
    case arrow::Type::UINT8:
      gandiva_data_type->set_type(gandiva::types::GandivaType::UINT8);
      break;
    case arrow::Type::INT8:
      gandiva_data_type->set_type(gandiva::types::GandivaType::INT8);
      break;
    case arrow::Type::UINT16:
      gandiva_data_type->set_type(gandiva::types::GandivaType::UINT16);
      break;
    case arrow::Type::INT16:
      gandiva_data_type->set_type(gandiva::types::GandivaType::INT16);
      break;
    case arrow::Type::UINT32:
      gandiva_data_type->set_type(gandiva::types::GandivaType::UINT32);
      break;
    case arrow::Type::INT32:
      gandiva_data_type->set_type(gandiva::types::GandivaType::INT32);
      break;
    case arrow::Type::UINT64:
      gandiva_data_type->set_type(gandiva::types::GandivaType::UINT64);
      break;
    case arrow::Type::INT64:
      gandiva_data_type->set_type(gandiva::types::GandivaType::INT64);
      break;
    case arrow::Type::HALF_FLOAT:
      gandiva_data_type->set_type(gandiva::types::GandivaType::HALF_FLOAT);
      break;
    case arrow::Type::FLOAT:
      gandiva_data_type->set_type(gandiva::types::GandivaType::FLOAT);
      break;
    case arrow::Type::DOUBLE:
      gandiva_data_type->set_type(gandiva::types::GandivaType::DOUBLE);
      break;
    case arrow::Type::STRING:
      gandiva_data_type->set_type(gandiva::types::GandivaType::UTF8);
      break;
    case arrow::Type::BINARY:
      gandiva_data_type->set_type(gandiva::types::GandivaType::BINARY);
      break;
    case arrow::Type::DATE32:
      gandiva_data_type->set_type(gandiva::types::GandivaType::DATE32);
      break;
    case arrow::Type::DATE64:
      gandiva_data_type->set_type(gandiva::types::GandivaType::DATE64);
      break;
    case arrow::Type::TIMESTAMP: {
      gandiva_data_type->set_type(gandiva::types::GandivaType::TIMESTAMP);
      std::shared_ptr<arrow::TimestampType> cast_time_stamp_type =
          std::dynamic_pointer_cast<arrow::TimestampType>(type);
      arrow::TimeUnit::type unit = cast_time_stamp_type->unit();
      gandiva::types::TimeUnit time_unit = MapTimeUnit(unit);
      gandiva_data_type->set_timeunit(time_unit);
      break;
    }
    case arrow::Type::TIME32: {
      gandiva_data_type->set_type(gandiva::types::GandivaType::TIME32);
      std::shared_ptr<arrow::Time32Type> cast_time_32_type =
          std::dynamic_pointer_cast<arrow::Time32Type>(type);
      arrow::TimeUnit::type unit = cast_time_32_type->unit();
      gandiva::types::TimeUnit time_unit = MapTimeUnit(unit);
      gandiva_data_type->set_timeunit(time_unit);
      break;
    }
    case arrow::Type::TIME64: {
      gandiva_data_type->set_type(gandiva::types::GandivaType::TIME64);
      std::shared_ptr<arrow::Time64Type> cast_time_64_type =
          std::dynamic_pointer_cast<arrow::Time64Type>(type);
      arrow::TimeUnit::type unit = cast_time_64_type->unit();
      gandiva::types::TimeUnit time_unit = MapTimeUnit(unit);
      gandiva_data_type->set_timeunit(time_unit);
      break;
    }
    case arrow::Type::NA:
      gandiva_data_type->set_type(gandiva::types::GandivaType::NONE);
      break;
    case arrow::Type::DECIMAL: {
      gandiva_data_type->set_type(gandiva::types::GandivaType::DECIMAL);
      gandiva_data_type->set_precision(0);
      gandiva_data_type->set_scale(0);
      break;
    }
    case arrow::Type::INTERVAL_MONTHS:
      gandiva_data_type->set_type(gandiva::types::GandivaType::INTERVAL);
      gandiva_data_type->set_intervaltype(gandiva::types::IntervalType::YEAR_MONTH);
      break;
    case arrow::Type::INTERVAL_DAY_TIME:
      gandiva_data_type->set_type(gandiva::types::GandivaType::INTERVAL);
      gandiva_data_type->set_intervaltype(gandiva::types::IntervalType::DAY_TIME);
      break;
    default:
      // un-supported type for the manifest; keep in sync with the JNI helper.
      std::cerr << "gandiva_manifest_generator: unsupported type id " << type->id()
                << std::endl;
      std::exit(1);
  }
}

bool WriteManifestFile(const std::string& path,
                       const google::protobuf::MessageLite& message) {
  std::ofstream out(path, std::ios::out | std::ios::binary | std::ios::trunc);
  if (!out) {
    std::cerr << "gandiva_manifest_generator: cannot open " << path << std::endl;
    return false;
  }
  if (!message.SerializeToOstream(&out)) {
    std::cerr << "gandiva_manifest_generator: failed to serialize " << path << std::endl;
    return false;
  }
  return true;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3) {
    std::cerr << "usage: gandiva_manifest_generator <supported-functions.pbbin> "
                 "<supported-datatypes.pbbin>"
              << std::endl;
    return 1;
  }

  gandiva::types::GandivaDataTypes data_types;
  for (auto const& type : ExpressionRegistry::supported_types()) {
    ArrowToProtobuf(type, data_types.add_datatype());
  }

  ExpressionRegistry registry;
  gandiva::types::GandivaFunctions functions;
  for (auto function = registry.function_signature_begin();
       function != registry.function_signature_end(); function++) {
    gandiva::types::FunctionSignature* function_signature = functions.add_function();
    function_signature->set_name((*function).base_name());
    ArrowToProtobuf((*function).ret_type(), function_signature->mutable_returntype());
    for (auto& param_type : (*function).param_types()) {
      ArrowToProtobuf(param_type, function_signature->add_paramtypes());
    }
  }

  if (!WriteManifestFile(argv[1], functions) || !WriteManifestFile(argv[2], data_types)) {
    return 1;
  }
  return 0;
}
