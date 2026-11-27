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

  test('an e-prescription reads its lines and state, and a missing as_needed means no', () {
    final erx = PatientEPrescription.fromJson({
      'e_prescription_id': 'erx_1', 'doctor_name': 'Dr. Demo', 'clinic_name': 'Demo Clinic',
      'issued_at': '2026-11-27T08:00:00Z', 'expires_at': '2026-12-27T08:00:00Z', 'state': 'issued', 'note': null,
      'filled_at': null, 'filled_by_name': null, 'cancel_reason': null,
      'items': [
        {'line_no': 1, 'drug_name': 'Amoxil', 'strength': '500 mg', 'form': 'capsule', 'dose': '1',
         'frequency': 'TDS', 'duration': '5 days'},
        {'line_no': 2, 'drug_name': 'Panadol', 'dose': '2', 'frequency': 'QDS', 'as_needed': true},
      ],
    });
    expect(erx.state, EPrescriptionState.issued);
    expect(erx.state.label, 'Ready to fill');
    expect(erx.items.first.title, 'Amoxil 500 mg capsule');
    expect(erx.items.first.directions, '1, TDS, for 5 days');
    expect(erx.items.first.asNeeded, isFalse);
    expect(erx.items.last.directions, '2, QDS, when needed');
    final code = EPrescriptionCode.fromJson(
        {'code': 'ABCDEFGHJK', 'display': 'ABCDE-FGHJK', 'qr': 'pharmalens:erx:ABCDEFGHJK', 'expires_at': '2026-11-27T08:05:00Z'});
    expect(code.qr, startsWith('pharmalens:erx:'));
  });
}
