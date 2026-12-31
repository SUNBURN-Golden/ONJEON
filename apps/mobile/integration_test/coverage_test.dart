import 'package:integration_test/integration_test.dart';
import '../test/support/live_coverage.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  liveCoverage(device: true);
}
