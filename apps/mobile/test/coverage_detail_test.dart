import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:onjeon_api/onjeon_api.dart' show ScenarioRequest;
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';
import 'package:onjeon_mobile/app/routes.dart';
import 'package:onjeon_mobile/features/evidence/read_frame.dart';
import 'package:onjeon_mobile/session/app_session.dart';
import 'package:onjeon_mobile/states/screen_state.dart';

import 'support/pump_app.dart';

Map<String, dynamic> _fixture(String name) =>
    jsonDecode(
          File(
            '../../packages/schemas/codegen/tests/fixtures/$name.fixture.json',
          ).readAsStringSync(),
        )
        as Map<String, dynamic>;

const _conditions = [
  '면책 기간을 확인해야 해요.',
  '제외 사유가 적용되면 지급하지 않아요.',
  '감액 기간에는 지급액이 달라져요.',
  '지급 한도가 있어요.',
  '사고 발생 여부는 사용자가 확인해요.',
];

class _Reader implements PublicReader {
  final detail = _fixture('CoverageDetail');
  final proof = _fixture('EvidenceView');
  final result = _fixture('PublicScenarioResult.evaluated');
  String get id => detail['cov_id'] as String;
  String get ref => proof['ref'] as String;
  ScreenState? failure;
  bool scenarioOnly = false;

  _Reader() {
    proof['quote_shown'] = true;
    proof['chain'][0]['display'] = '제7조 12쪽 12.5,24,50.5,35 사고 발생 시 지급';
    proof['chain'].insert(2, {
      'level': 'edition',
      'ref': id.substring(4).split('/').first,
      'display': '약관 본문 판',
    });
    detail['display_status'] = 'confirmed';
    detail['layers'][0]['lines'][0]['amounts'] = [
      {
        'display_status': 'confirmed',
        'krw': 5000000,
        'source': ref,
        'evidence_kind': 'terms',
        'applicability': 'applies',
      },
    ];
    detail['layers'][1]['lines'] = [
      for (final (index, label) in _conditions.indexed)
        {
          'kind': const [
            'waiting',
            'exclusion',
            'reduction',
            'limit',
            'missing_inputs',
          ][index],
          'line': label,
          'display_status': 'confirmed',
          'refs': [ref],
        },
    ];
    result['evaluation']['release_id'] = detail['release_id'];
    result['evaluation']['evidence_refs'].add(ref);
    result['display_status'] = 'confirmed';
    result['remaining_gaps'] = [];
    result['explain']['amounts'][0].addAll({
      'evidence_kind': 'terms',
      'applicability': 'applies',
    });
  }

  Future<T> _reply<T>(T response, {bool scenario = false}) {
    if (failure == null || (scenarioOnly && !scenario)) {
      return Future.value(response);
    }
    if (failure == ScreenState.loading) return Completer<T>().future;
    return Future.error(ReadIssue(failure!));
  }

  @override
  Future<CoverageDetail> coverage(String covId) =>
      _reply(CoverageDetail.fromJson(detail));

  @override
  Future<EvidenceView> evidence(String ref) =>
      _reply(EvidenceView.fromJson(proof));

  @override
  Future<PublicScenarioResult> scenario(ScenarioRequest request) =>
      _reply(PublicScenarioResult.fromJson(result), scenario: true);

  Future<AppSession> open(
    WidgetTester tester, {
    String location = AppPaths.home,
  }) => pumpApp(
    tester,
    location: location,
    session: AppSession(preview: this, coverageId: id)
      ..enter(EntryPoint.example),
  );
}

bool _conditionsFirst(WidgetTester tester) {
  final amount = find.byKey(const Key('coverage-amount'));
  if (amount.evaluate().length != 1) return false;
  for (final label in _conditions) {
    final match = find.text(label);
    if (match.evaluate().length != 1 ||
        tester.widget<Text>(match).maxLines != null ||
        tester.getBottomLeft(match).dy >= tester.getTopLeft(amount).dy) {
      return false;
    }
  }
  return find.byType(ExpansionTile).evaluate().isEmpty;
}

Future<void> _tap(WidgetTester tester, String key) async {
  final finder = find.byKey(Key(key));
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'decisive-conditions-not-hidden • all conditions precede coverage amounts',
    (tester) async {
      final reader = _Reader();
      await reader.open(tester);
      expect(_conditionsFirst(tester), isTrue);
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                Offstage(child: Text('면책 기간을 확인해야 해요.')),
                Text('5,000,000원', key: Key('coverage-amount')),
              ],
            ),
          ),
        ),
      );
      expect(
        _conditionsFirst(tester),
        isFalse,
        reason: 'hidden condition mutation',
      );
    },
  );

  testWidgets(
    'condition-labels-factual • generated facts and article links, no editorial terms',
    (tester) async {
      final reader = _Reader();
      await reader.open(tester);
      expect(find.text('확인할 조건'), findsOneWidget);
      expect(find.text('제7조'), findsWidgets);
      await _tap(tester, 'coverage-amount');
      expect(find.textContaining('12.5,24,50.5,35'), findsOneWidget);
      expect(find.textContaining(RegExp('불리|나쁜|위험|추천|좋은')), findsNothing);
      for (final bad in ['불리', '나쁜', '위험', '추천', '좋은']) {
        final altered = _Reader();
        altered.detail['layers'][1]['lines'][0]['line'] = '$bad 조건';
        await tester.pumpWidget(const SizedBox.shrink());
        await altered.open(tester);
        expect(find.textContaining(bad), findsNothing);
        expect(find.byKey(const Key('coverage-amount')), findsNothing);
      }
    },
  );

  testWidgets('source displays 위험률 but still rejects a separate 위험 judgment', (
    tester,
  ) async {
    const quote = '제7조 위험률에 따라 보험료를 산출합니다.';
    final reader = _Reader();
    reader.proof['chain'][0]['display'] = quote;
    await reader.open(tester);
    await _tap(tester, 'coverage-amount');
    expect(find.text(quote), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
    reader.proof['chain'][0]['display'] = '$quote 위험 조건';
    await reader.open(tester);
    expect(find.byKey(const Key('state-partial')), findsOneWidget);
    expect(find.byKey(const Key('coverage-amount')), findsNothing);
  });

  testWidgets(
    'screen-evidence-chain • missing, stale and mismatched evidence hides facts',
    (tester) async {
      for (final mutate in <void Function(_Reader)>[
        (r) => r.proof['chain'].removeLast(),
        (r) => r.proof['chain'][1]['ref'] = 'seg:unrelated',
        (r) => r.proof['chain'][0]['display'] = '추천',
        (r) => r.proof['quote_shown'] = false,
        (r) => r.proof['ref'] = 'clause:unrelated',
        (r) => r.proof['release_id'] = 'rel:different',
        (r) =>
            r.detail['layers'][0]['lines'][0]['amounts'][0]['evidence_kind'] =
                'summary',
        (r) => r.detail['result_state']['usage_restriction'] = 'hold',
      ]) {
        await tester.pumpWidget(const SizedBox.shrink());
        final reader = _Reader();
        mutate(reader);
        await reader.open(tester);
        expect(find.byKey(const Key('coverage-amount')), findsNothing);
        expect(find.text(_conditions.first), findsNothing);
      }
    },
  );

  testWidgets(
    'only not_applicable can present a nonpayable scenario as a denial',
    (tester) async {
      for (final status in DisplayStatus.values) {
        await tester.pumpWidget(const SizedBox.shrink());
        final reader = _Reader();
        reader.result['display_status'] = status.code;
        reader.result['evaluation']['eligibility'] = 'false';
        reader.result['evaluation']['payout'] = {'kind': 'not_payable'};
        reader.result['explain']['amounts'] = [];
        await reader.open(tester, location: AppPaths.whatIf);
        await _tap(tester, 'evaluate');
        final denial = find.text(Payout.notPayable.screenKo!);
        if (status == DisplayStatus.notApplicable) {
          expect(denial, findsOneWidget);
        } else {
          expect(denial, findsNothing, reason: status.code);
          expect(find.byKey(const Key('state-undecidable')), findsOneWidget);
          if (status == DisplayStatus.hold) {
            expect(find.text(status.screenKo!), findsOneWidget);
          }
        }
      }
    },
  );

  testWidgets(
    'scenario never shows an unsupported or misattributed large amount',
    (tester) async {
      for (final mutate in <void Function(_Reader)>[
        (r) => r.result['explain']['amounts'][0]['evidence_kind'] = 'summary',
        (r) =>
            r.result['explain']['amounts'][0]['applicability'] = 'unverified',
        (r) => r.result['explain']['amounts'][0]['source'] = r.ref,
        (r) => r.result['explain']['amounts'][0]['krw'] = 7,
        (r) => r.result['evaluation']['evidence_refs'] = [
          'assertion:01ARZ3NDEKTSV4RRFFQ69G5FAV',
        ],
        (r) => r.result['evaluation']['missing_inputs'] = ['accident'],
        (r) => r.result['release_id'] = 'rel:different',
      ]) {
        await tester.pumpWidget(const SizedBox.shrink());
        final reader = _Reader();
        mutate(reader);
        await reader.open(tester, location: AppPaths.whatIf);
        await _tap(tester, 'evaluate');
        expect(find.byKey(const Key('scenario-amount')), findsNothing);
      }
    },
  );

  testWidgets(
    'a changed assumption clears the calculation and ending preview hides it',
    (tester) async {
      final session = await _Reader().open(tester, location: AppPaths.whatIf);
      await _tap(tester, 'evaluate');
      expect(find.byKey(const Key('scenario-amount')), findsOneWidget);
      await _tap(tester, 'excluded');
      expect(find.byKey(const Key('scenario-amount')), findsNothing);
      session.endExample();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('decisive-conditions')), findsNothing);
    },
  );

  for (final state in ScreenState.values) {
    testWidgets(
      'coverage, scenario and evidence expose ${state.name} without stale values',
      (tester) async {
        final r = _Reader()..failure = state;
        for (final path in [
          AppPaths.home,
          AppPaths.evidence(r.ref),
          AppPaths.whatIf,
        ]) {
          await tester.pumpWidget(const SizedBox.shrink());
          r.scenarioOnly = path == AppPaths.whatIf;
          await r.open(tester, location: path);
          if (r.scenarioOnly) await _tap(tester, 'evaluate');
          expect(
            find.byKey(Key('state-${state.name}')),
            findsOneWidget,
            reason: path,
          );
          expect(find.text('5,000,000원'), findsNothing);
        }
      },
    );
  }
}
