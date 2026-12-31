import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:onjeon_mobile/features/compare/comparison.dart';

void main() {
  testWidgets(
    'first-view-priority • amount, exclusion, second product, difference and question',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      var opened = false;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            appBar: AppBar(title: const Text('같은 상황으로 비교')),
            body: ListView(
              padding: const EdgeInsets.all(20),
              children: [
                const Text('사고가 발생했고 제외 사유가 없다면'),
                ComparisonDetails(
                  condition: '사고가 발생하고 제외 사유가 없는 경우',
                  amount: 5000000,
                  onOpen: () => opened = true,
                ),
              ],
            ),
          ),
        ),
      );
      for (final text in [
        '사고가 발생했고 제외 사유가 없다면',
        '예시 A · 사고 정액 보장',
        '사고가 발생하고 제외 사유가 없는 경우',
        '5,000,000원 · 근거 보기',
        '예시 B · 확인 필요',
        '두 담보의 차이',
        '확인할 질문',
        'B에 적용되는 약관과 제외 사유는 무엇인가요?',
      ]) {
        final found = find.text(text);
        expect(found, findsOneWidget);
        expect(tester.getBottomLeft(found).dy, lessThan(844));
        expect(tester.getTopLeft(found).dy, greaterThan(0));
      }
      expect(find.textContaining(RegExp('추천|최선|종합 점수|순위')), findsNothing);
      await tester.tap(find.byKey(const Key('compare-amount')));
      expect(opened, isTrue);
    },
  );
}
