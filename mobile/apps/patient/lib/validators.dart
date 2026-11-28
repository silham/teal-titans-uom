/// Client-side checks that mirror the API's, so mistakes show next to the field. The API still decides.
library;

final _email = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$');
final _nic = RegExp(r'^(\d{12}|\d{9}[VX])$');

bool isEmail(String value) => _email.hasMatch(value.trim());

/// 12 digits, or 9 digits and V or X; spaces and dashes are ignored (project/pharmalens/security.py).
bool isNic(String value) => _nic.hasMatch(value.replaceAll(RegExp(r'[\s-]'), '').toUpperCase());

double? _number(String value) => double.tryParse(value.trim().replaceAll(',', '.'));

/// Ranges as in project/pharmalens/access.py.
double? weightKg(String value) {
  final n = _number(value);
  return n != null && n > 0 && n < 500 ? n : null;
}

double? heightCm(String value) {
  final n = _number(value);
  return n != null && n > 20 && n < 260 ? n : null;
}
