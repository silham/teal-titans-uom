// The client against the API's committed OpenAPI document (docs/openapi.json).
// If this fails, the server changed: update lib/src/models.dart and lib/src/client.dart to match.
import 'dart:convert';
import 'dart:io';

import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:test/test.dart';

void main() {
  final doc = jsonDecode(File('../../../docs/openapi.json').readAsStringSync()) as Map<String, dynamic>;
  final schemas = (doc['components'] as Map)['schemas'] as Map<String, dynamic>;
  final paths = doc['paths'] as Map<String, dynamic>;

  bool nullable(Map<String, dynamic> property) {
    final anyOf = property['anyOf'] as List?;
    if (anyOf != null && anyOf.any((o) => (o as Map)['type'] == 'null')) return true;
    final type = property['type'];
    return type is List && type.contains('null');
  }

  test('every endpoint the client calls exists', () {
    for (final (method, path) in endpoints) {
      expect(paths[path], isNotNull, reason: 'missing path $path');
      expect((paths[path] as Map)[method], isNotNull, reason: 'missing ${method.toUpperCase()} $path');
    }
  });

  contract.forEach((schemaName, fields) {
    test('$schemaName matches the API', () {
      final schema = schemas[schemaName] as Map<String, dynamic>?;
      expect(schema, isNotNull, reason: 'no schema $schemaName');
      final properties = schema!['properties'] as Map<String, dynamic>;
      final required = ((schema['required'] as List?) ?? []).cast<String>();
      fields.forEach((field, clientNullable) {
        final property = properties[field] as Map<String, dynamic>?;
        expect(property, isNotNull, reason: '$schemaName.$field is gone from the API');
        final apiMayOmit = nullable(property!) || !required.contains(field);
        // The client may accept more than the API sends, never less.
        if (!clientNullable) {
          expect(apiMayOmit, isFalse, reason: '$schemaName.$field can be null or missing, but the client needs it');
        }
      });
    });
  });

  test('"not known" stays distinct from "none" in the API document', () {
    final patient = (schemas['PatientContext'] as Map)['properties'] as Map<String, dynamic>;
    for (final field in ['allergies', 'active_medications']) {
      expect(nullable(patient[field] as Map<String, dynamic>), isTrue, reason: field);
    }
  });
}
