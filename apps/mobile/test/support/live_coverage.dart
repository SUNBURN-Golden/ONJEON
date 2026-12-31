import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:onjeon_api/onjeon_api.dart'
    show ScenarioRequest, ComparisonRequest, NeedAssessmentRequest;
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';
import 'package:onjeon_mobile/app/app.dart';
import 'package:onjeon_mobile/app/routes.dart';
import 'package:onjeon_mobile/session/app_session.dart';

const previewId = 'cov:ted:01BX5ZZKBKACTAV9WEVGEMMVRY/art7';
final previewUrl =
    Platform.environment['ONJEON_API_URL'] ??
    const String.fromEnvironment('ONJEON_API_URL');

// A headless widget binding disables all HTTP by default. Only this test
// adapter uses real sockets. All requests still use the generated client.
class _LocalNetwork extends HttpOverrides {}

class _NativeReader implements NeedReader, ComparisonReader {
  _NativeReader(this.client);
  final PublicClient client;
  final List<String> references = [];
  final List<ScenarioRequest> requests = [];
  Future<T> _network<T>(Future<T> Function() action) => Zone.root.run(
    () => HttpOverrides.runWithHttpOverrides(action, _LocalNetwork()),
  );

  @override
  Future<PublicNeedResult> assess(NeedAssessmentRequest request) =>
      _network(() => client.assess(request));
  @override
  Future<CompareView> compare(ComparisonRequest request) =>
      _network(() => client.compare(request));

  @override
  Future<CoverageDetail> coverage(String covId) =>
      _network(() => client.coverage(covId));
  @override
  Future<EvidenceView> evidence(String ref) {
    references.add(ref);
    return _network(() => client.evidence(ref));
  }

  @override
  Future<PublicScenarioResult> scenario(ScenarioRequest request) {
    requests.add(request);
    return _network(() => client.scenario(request));
  }
}

Future<void> _waitFor(WidgetTester tester, String key) async {
  final wanted = find.byKey(Key(key));
  for (var i = 0; i < 200; i++) {
    await tester.pump(const Duration(milliseconds: 40));
    if (wanted.evaluate().isNotEmpty) {
      await tester.pumpAndSettle();
      return;
    }
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 20)),
    );
  }
  final visible = tester
      .widgetList<Text>(find.byType(Text))
      .map((e) => e.data)
      .join(' / ');
  fail('Missing $key. Rendered $visible');
}

Future<void> _capture(WidgetTester tester, String name) async {
  final folder = Platform.environment['ONJEON_CAPTURE_DIR'];
  if (folder == null || folder.isEmpty) return;
  final boundary = tester.renderObject<RenderRepaintBoundary>(
    find.byKey(const Key('capture')),
  );
  await tester.runAsync(() async {
    final image = await boundary.toImage(pixelRatio: 2);
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    if (data == null) throw StateError('No captured pixels');
    final file = File('$folder/$name.png');
    await file.parent.create(recursive: true);
    await file.writeAsBytes(data.buffer.asUint8List());
    image.dispose();
  });
}

Future<void> _tap(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void liveCoverage({required bool device}) {
  testWidgets('screen-evidence-chain • API → 화면 금액 → 원문 좌표', (tester) async {
    final uri = Uri.parse(previewUrl);
    expect(
      ['127.0.0.1', '::1', 'localhost'],
      contains(uri.host),
      reason: 'S1 requires a loopback test API',
    );
    if (!device) {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(390, 844);
      addTearDown(tester.view.reset);
      final font = Platform.environment['ONJEON_TEST_FONT'];
      if (font != null && font.isNotEmpty) {
        await tester.runAsync(() async {
          final loader = FontLoader('Roboto')
            ..addFont(
              File(
                font,
              ).readAsBytes().then((bytes) => ByteData.sublistView(bytes)),
            );
          await loader.load();
          final icons = FontLoader('MaterialIcons')
            ..addFont(rootBundle.load('fonts/MaterialIcons-Regular.otf'));
          await icons.load();
        });
      }
    }
    final reader = _NativeReader(PublicClient(uri));
    final session = AppSession(preview: reader, coverageId: previewId)
      ..enter(EntryPoint.example);
    await tester.pumpWidget(
      RepaintBoundary(
        key: const Key('capture'),
        child: OnjeonApp(initialLocation: AppPaths.home, session: session),
      ),
    );
    await _waitFor(tester, 'coverage-amount');
    expect(find.byKey(const Key('synthetic-banner')), findsOneWidget);
    expect(find.text('5,000,000원'), findsOneWidget);
    expect(
      tester.getBottomLeft(find.byKey(const Key('decisive-conditions'))).dy,
      lessThan(tester.getTopLeft(find.byKey(const Key('coverage-amount'))).dy),
    );
    await _capture(tester, 'conditions');
    await tester.ensureVisible(find.byKey(const Key('coverage-amount')));
    await tester.pumpAndSettle();
    await _capture(tester, 'coverage');
    await _tap(tester, 'coverage-amount');
    await _waitFor(tester, 'evidence-clause');
    for (final term in ['제7조', '12쪽', '12.5,24,405.5,35']) {
      expect(find.textContaining(term), findsWidgets);
    }
    await _capture(tester, 'evidence');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await _tap(tester, 'compare-coverages');
    await _waitFor(tester, 'compare-amount');
    expect(find.text('예시 B · 확인 필요'), findsOneWidget);
    expect(find.text('5,000,000원 · 근거 보기'), findsOneWidget);
    expect(tester.getBottomLeft(find.text('확인할 질문')).dy, lessThan(844));
    await _capture(tester, 'comparison');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await _tap(tester, 'start-scenario');
    await _waitFor(tester, 'evaluate');
    await _tap(tester, 'evaluate');
    await _waitFor(tester, 'scenario-amount');
    expect(reader.requests.single.facts, {'accident': true, 'excluded': false});
    expect(find.text('5,000,000원'), findsOneWidget);
    final target = find.byKey(const Key('scenario-amount'));
    await tester.ensureVisible(target);
    await tester.pumpAndSettle();
    expect(
      tester.getBottomLeft(find.byKey(const Key('decisive-conditions'))).dy,
      lessThan(tester.getTopLeft(target).dy),
    );
    await _capture(tester, 'scenario');
    await _tap(tester, 'scenario-amount');
    await _waitFor(tester, 'evidence-clause');
    expect(find.textContaining('12.5,24,405.5,35'), findsWidgets);
    expect(
      reader.references,
      contains(
        'clause:seg:ddc33e4e3517:p12-14:terms:seg-1.0/art7#p12:docproc-text@1.0',
      ),
    );
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.text('내 설계').last);
    await tester.pumpAndSettle();
    for (final state in {
      'covered': '유지',
      'funded': '추가 가입 없음',
      'uncertain': '판단 보류',
      'shortfall': '추가 검토',
    }.entries) {
      await tester.tap(find.byKey(Key('need-${state.key}')));
      await tester.pump();
      await _waitFor(tester, 'need-verdict');
      expect(find.text(state.value), findsOneWidget);
      expect(
        tester.getBottomLeft(find.byKey(const Key('need-verdict'))).dy,
        lessThan(844),
      );
      expect(
        tester.getTopLeft(find.textContaining('제외 사유가 있으면')).dy,
        greaterThan(0),
      );
      if (state.key == 'funded') await _capture(tester, 'need');
    }
    debugPrint('need-verdict PASS · keep no_add hold review_add');
    debugPrint(
      'screen-evidence-chain PASS · coverage and scenario · 5,000,000원 · 제7조 12쪽 · 12.5,24,405.5,35 · one tap',
    );
  }, skip: !device && previewUrl.isEmpty);
}
