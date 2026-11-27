// Host side of the on-device test: saves the screenshots the test takes to build/e2e_screenshots/.
import 'dart:io';

import 'package:integration_test/integration_test_driver_extended.dart';

Future<void> main() => integrationDriver(onScreenshot: (name, bytes, [args]) async {
      File('build/e2e_screenshots/$name.png')
        ..createSync(recursive: true)
        ..writeAsBytesSync(bytes);
      return true;
    });
