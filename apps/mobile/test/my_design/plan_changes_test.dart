import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';
import 'package:onjeon_mobile/features/my_design/need_panel.dart';
import 'package:onjeon_mobile/features/my_design/plan_changes.dart';

void main() {
  testWidgets('latest budget input cancels both pending and late responses', (
    tester,
  ) async {
    final queue = LatestRequest<int>();
    final old = Completer<int>();
    final results = <int>[];
    void unexpected() => fail('unexpected error');
    queue.submit(() => old.future, results.add, unexpected);
    await tester.pump(const Duration(milliseconds: 300));
    queue.submit(() async => 2, results.add, unexpected);
    queue.submit(() async => 3, results.add, unexpected);
    await tester.pump(const Duration(milliseconds: 300));
    old.complete(1);
    await tester.pump();
    expect(results, [3]);
    queue.cancel();
  });
  PlanDiff plan(List<DiffType> types) => PlanDiff(
    groups: [
      for (final kind in types)
        PlanDiffGroup(
          group: kind.group,
          items: [
            DiffItem(
              diffType: kind,
              amounts: const [],
              coverageRefs: const ['cov:ted:01BX5ZZKBKACTAV9WEVGEMMVRY/art7'],
              refs: const [
                'clause:seg:ddc33e4e3517:p12-14:terms:seg-1.0/art7#p12:docproc-text@1.0',
              ],
            ),
          ],
        ),
    ],
  );
  Future<void> display(WidgetTester tester, List<DiffType> types) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: PlanChanges(diff: plan(types), openSource: (_) {}),
          ),
        ),
      ),
    );
  }

  testWidgets(
    'plan-diff-displays-losses • every reduction is explicit before any gain',
    (tester) async {
      final loss = DiffType.values
          .where((v) => v.group == DiffGroup.reduced)
          .toList();
      expect(loss.length, greaterThanOrEqualTo(7));
      await display(tester, [DiffType.gainCoverage, ...loss]);
      for (final item in loss) {
        final text = find.text(PlanChanges.labels[item]!);
        expect(text, findsOneWidget);
        expect(
          tester.getTopLeft(text).dy,
          lessThan(tester.getTopLeft(find.text('추가되는 보장')).dy),
        );
      }
    },
  );
  testWidgets('no-composite-score • all diff labels are factual', (
    tester,
  ) async {
    await display(tester, DiffType.values);
    expect(PlanChanges.labels.keys, unorderedEquals(DiffType.values));
    expect(find.textContaining(RegExp('총점|추천|종합 점수|최선|순위')), findsNothing);
  });
}
