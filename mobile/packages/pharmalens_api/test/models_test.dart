import 'package:pharmalens_api/pharmalens_api.dart';
import 'package:test/test.dart';

Json context(Object? allergies, Object? medications) => {
      'patient_id': 'pt_1', 'name': 'A', 'allergies': allergies, 'active_medications': medications,
    };

void main() {
  test('a null list means "not known" and an empty list means "none recorded"', () {
    final unknown = PatientContext.fromJson(context(null, null));
    expect(unknown.allergies, isNull);
    expect(unknown.activeMedications, isNull);
    final none = PatientContext.fromJson(context(<Object>[], <Object>[]));
    expect(none.allergies, isEmpty);
    expect(none.activeMedications, isEmpty);
    final some = PatientContext.fromJson(context([{'substance': 'Penicillin', 'reaction': 'rash'}], <Object>[]));
    expect(some.allergies!.single.substance, 'Penicillin');
  });

  test('entries keep who added them and whether they still count', () {
    final entry = OwnEntry.fromJson({
      'entry_id': 'pe_1', 'kind': 'no_known_allergies', 'body': <String, dynamic>{}, 'source': 'pharmacy',
      'origin': 'counter_report', 'status': 'active', 'current': true, 'own': false,
      'created_at': '2026-11-27T01:00:00Z', 'organisation_name': 'Demo Pharmacy', 'disputed_at': '2026-11-27T02:00:00Z',
    });
    expect(entry.kind, EntryKind.noKnownAllergies);
    expect(entry.kind.wire, 'no_known_allergies');
    expect(entry.disputed, isTrue);
    expect(entry.organisationName, 'Demo Pharmacy');
  });
}
