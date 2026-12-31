import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:onjeon_api/onjeon_api.dart' show ScenarioRequest;
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';
import 'package:onjeon_mobile/app/routes.dart';
import 'package:onjeon_mobile/features/coverage_detail/reading.dart';
import 'package:onjeon_mobile/features/evidence/source.dart';
import 'package:onjeon_mobile/session/app_session.dart';

import 'support/pump_app.dart';

/// Replay exactly the responses recorded by the mock gate. Do not repair
/// missing source links or conditions in the test double.
final class _Replay implements PublicReader {
  final Map<String, dynamic> data =
      jsonDecode(File('../../docs/gates/s1/mock/api.json').readAsStringSync())
          as Map<String, dynamic>;
  String get id => data['coverage']['cov_id'] as String;

  @override
  Future<CoverageDetail> coverage(String covId) async {
    expect(covId, id);
    return CoverageDetail.fromJson(data['coverage']);
  }

  @override
  Future<EvidenceView> evidence(String ref) async {
    expect(ref, data['evidence']['ref']);
    return EvidenceView.fromJson(data['evidence']);
  }

  @override
  Future<PublicScenarioResult> scenario(ScenarioRequest request) async {
    expect(request.toJson()['cov_id'], id);
    expect(request.toJson()['facts'], {'accident': true, 'excluded': false});
    return PublicScenarioResult.fromJson(data['scenario']);
  }
}

/// One condition refers to another article. Its citation must stay in
/// the row even when all of the surrounding conditions still share art. 7.
final class _SecondClause extends _Replay {
  String get ref =>
      (data['evidence']['ref'] as String).replaceFirst('/art7#', '/art8#');

  _SecondClause() {
    data['coverage']['layers'][1]['lines'][0]['refs'] = [ref];
  }

  @override
  Future<EvidenceView> evidence(String requested) async {
    if (requested != ref) return super.evidence(requested);
    final proof =
        jsonDecode(jsonEncode(data['evidence'])) as Map<String, dynamic>;
    proof['ref'] = ref;
    proof['chain'][0]['ref'] = ref;
    proof['chain'][0]['display'] = '제8조 · 12쪽 · 별도 면책 기간';
    return EvidenceView.fromJson(proof);
  }
}

Future<_Replay> _open(
  WidgetTester tester,
  String route, {
  double scale = 1,
}) async {
  final reader = _Replay();
  await pumpApp(
    tester,
    location: route,
    textScale: scale,
    session: AppSession(preview: reader, coverageId: reader.id)
      ..enter(EntryPoint.example),
  );
  expect(tester.takeException(), isNull);
  expect(find.text('모의 사고 정액 담보'), findsOneWidget);
  return reader;
}

Future<void> _activate(WidgetTester tester, String key) async {
  final target = find.byKey(Key(key));
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
  expect(tester.takeException(), isNull);
}

void _checkConditions(WidgetTester tester, _Replay replay, String amount) {
  final labels = <String, String>{
    for (final row in replay.data['coverage']['layers'][1]['lines'])
      row['kind'] as String: row['line'] as String,
  };
  expect(
    labels.keys,
    unorderedEquals([
      'waiting',
      'exclusion',
      'reduction',
      'limit',
      'missing_inputs',
    ]),
  );
  expect(labels['missing_inputs'], contains('사용자가 확인'));
  final result = find.byKey(Key(amount));
  expect(result, findsOneWidget);
  final top = tester.getTopLeft(result).dy;
  for (final label in labels.values) {
    final found = find.text(label);
    expect(found, findsOneWidget);
    expect(
      find.ancestor(of: found, matching: find.byType(ExpansionTile)),
      findsNothing,
    );
    expect(tester.widget<Text>(found).maxLines, isNull);
    expect(tester.getSize(found).height, greaterThan(0));
    expect(tester.getBottomLeft(found).dy, lessThan(top));
  }
}

bool _hasScore(WidgetTester tester) => tester
    .widgetList<Text>(find.byType(Text))
    .any(
      (t) => RegExp(
        r'순위|추천|최선|종합\s*점수|총점',
      ).hasMatch(t.data ?? t.textSpan?.toPlainText() ?? ''),
    );

void main() {
  test('held limits in another layer prevent a benefit reading', () async {
    final reader = _Replay();
    final layers = reader.data['coverage']['layers'] as List;
    final limit =
        (layers[1]['lines'] as List).firstWhere(
              (line) => line['kind'] == 'limit',
            )
            as Map<String, dynamic>;
    layers.add({
      'layer': 'limits_renewal',
      'lines': [
        {
          ...limit,
          'dependency': {
            'dependency_state': 'held',
            'unknown_overlap': [
              {'ref': 'limit', 'state': 'hold'},
            ],
          },
        },
      ],
    });
    await expectLater(
      Reading.load(reader, reader.id),
      throwsA(same(brokenSource)),
    );
  });

  test('missing decisive condition prevents a benefit reading', () async {
    for (final kind in [
      'waiting',
      'exclusion',
      'reduction',
      'limit',
      'missing_inputs',
    ]) {
      final reader = _Replay();
      (reader.data['coverage']['layers'][1]['lines'] as List).removeWhere(
        (line) => line['kind'] == kind,
      );
      await expectLater(
        Reading.load(reader, reader.id),
        throwsA(same(brokenSource)),
      );
    }
  });

  testWidgets(
    'MB03 first-view-priority on routed S1 home shows situation and conditions',
    (tester) async {
      await _open(tester, AppPaths.home);
      for (final text in ['모의 사고 정액 담보', '확인할 조건', '면책 기간 · 추가 확인 필요']) {
        final target = find.text(text);
        expect(target.hitTestable(), findsOneWidget);
        expect(tester.getTopLeft(target).dy, greaterThanOrEqualTo(0));
        expect(tester.getBottomRight(target).dy, lessThanOrEqualTo(844));
      }
      final amount = find.byKey(const Key('coverage-amount'));
      expect(amount.hitTestable(), findsOneWidget);
      final viewport = tester.getRect(
        find.ancestor(of: amount, matching: find.byType(SingleChildScrollView)),
      );
      expect(viewport.contains(tester.getBottomRight(amount)), isTrue);
      debugPrint('MB03 observed first-view-priority home');
      expect(find.text('위 조건의 출처 조항 보기'), findsOneWidget);
      await tester.tap(find.text('위 조건의 출처 조항 보기'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('evidence-clause')), findsOneWidget);
      expect(find.textContaining('제7조'), findsWidgets);
    },
  );

  testWidgets('MB03 distinct source keeps its own one-tap link', (
    tester,
  ) async {
    final reader = _SecondClause();
    await pumpApp(
      tester,
      location: AppPaths.home,
      session: AppSession(preview: reader, coverageId: reader.id)
        ..enter(EntryPoint.example),
    );
    expect(find.text('위 조건의 출처 조항 보기'), findsNothing);
    expect(find.text('제8조'), findsOneWidget);
    await tester.tap(find.text('제8조'));
    await tester.pumpAndSettle();
    expect(find.textContaining('별도 면책 기간'), findsWidgets);
  });

  testWidgets('MB03 decisive-conditions-not-hidden precede both S1 outputs', (
    tester,
  ) async {
    final replay = await _open(tester, AppPaths.home);
    _checkConditions(tester, replay, 'coverage-amount');
    debugPrint('MB03 observed decisive-conditions-not-hidden home');
    await _activate(tester, 'start-scenario');
    expect(find.byKey(const Key('scenario-amount')), findsNothing);
    await _activate(tester, 'evaluate');
    _checkConditions(tester, replay, 'scenario-amount');
    debugPrint('MB03 observed decisive-conditions-not-hidden what_if');
  });

  testWidgets('MB03 no-composite-score on S1 results and source', (
    tester,
  ) async {
    await _open(tester, AppPaths.home);
    expect(find.text('사고 발생 시 정액 지급'), findsOneWidget);
    expect(_hasScore(tester), isFalse);
    await _activate(tester, 'coverage-amount');
    expect(find.byKey(const Key('evidence-clause')), findsOneWidget);
    expect(find.textContaining('제7조'), findsWidgets);
    debugPrint('MB03 observed no-composite-score home');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await _activate(tester, 'start-scenario');
    await _activate(tester, 'evaluate');
    expect(find.text('사고가 발생했어요'), findsOneWidget);
    expect(find.text('제외 조건에 해당해요'), findsOneWidget);
    expect(find.text('5,000,000원'), findsOneWidget);
    expect(_hasScore(tester), isFalse);
    await _activate(tester, 'scenario-amount');
    expect(find.byKey(const Key('evidence-clause')), findsOneWidget);
    expect(find.textContaining('제7조'), findsWidgets);
    expect(_hasScore(tester), isFalse);
    debugPrint('MB03 observed no-composite-score what_if');
    await tester.pumpWidget(const MaterialApp(home: Text('최선의 선택 · 종합 점수 90')));
    expect(_hasScore(tester), isTrue);
  });

  testWidgets(
    'MB03 mobile-screen-accessibility scaled S1 heading, contrast and source activation',
    (tester) async {
      await _open(tester, AppPaths.home, scale: 2);
      final heading = find.text('확인할 조건');
      await tester.ensureVisible(heading);
      await tester.pumpAndSettle();
      final paragraph = tester.renderObject<RenderParagraph>(heading);
      expect(paragraph.textScaler.scale(16), 32);
      expect(
        tester.semantics.simulatedAccessibilityTraversal(),
        contains(isSemantics(label: '확인할 조건', isHeader: true)),
      );
      final box = tester.widget<Container>(
        find.byKey(const Key('decisive-conditions')),
      );
      final base = (box.decoration! as BoxDecoration).color!.computeLuminance();
      double contrast(Color foreground) {
        final fg = foreground.computeLuminance();
        return (math.max(base, fg) + .05) / (math.min(base, fg) + .05);
      }

      expect(contrast(paragraph.text.style!.color!), greaterThanOrEqualTo(4.5));
      final icon = tester.widget<Icon>(find.byIcon(Icons.fact_check_outlined));
      expect(contrast(icon.color!), greaterThanOrEqualTo(3));
      final amount = find.byKey(const Key('coverage-amount'));
      await tester.ensureVisible(amount);
      await tester.pumpAndSettle();
      final button = find.semantics.byPredicate(
        (node) =>
            node.label.contains('5,000,000원') &&
            node.getSemanticsData().flagsCollection.isButton,
      );
      tester.semantics.tap(button);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('evidence-clause')), findsOneWidget);
      expect(tester.takeException(), isNull);
      debugPrint('MB03 observed mobile-screen-accessibility home');
    },
  );
}
