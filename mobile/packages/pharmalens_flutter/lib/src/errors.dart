import 'dart:async';
import 'dart:io' show IOException;

import 'package:http/http.dart' as http;
import 'package:pharmalens_api/pharmalens_api.dart';

/// True when [error] means the API could not be reached at all.
bool isOffline(Object error) => error is IOException || error is TimeoutException || error is http.ClientException;

/// What to tell a person about [error]. The API's own messages are written for people; anything else
/// is replaced, so exception text never reaches the screen. Pass [offline] and [generic] to translate.
String friendlyError(
  Object error, {
  String offline = 'Could not reach PharmaLens. Check your connection and try again.',
  String generic = 'Something went wrong. Try again.',
}) {
  if (error is ApiException) return error.message;
  return isOffline(error) ? offline : generic;
}
