import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:onjeon_mobile/features/actual_event/actual_event_screen.dart';

const _decisive = ['면책 기간', '제외 사유', '감액', '한도', '미확인 입력', '질병 코드 미확인'];

bool visibleBeforeResult(WidgetTester tester) {
  final button = find.widgetWithText(FilledButton, '결과 보기');
  if (button.evaluate().length != 1) return false;
  for (final title in _decisive) {
    final text = find.textContaining('$title · ');
    if (text.evaluate().length != 1) return false;
    if (tester.getRect(text).bottom > tester.getRect(button).top) return false;
    final content = tester.widget<Text>(text).data!;
    if (!content.contains('보험사') && !content.contains('본인')) return false;
  }
  return find.byType(ExpansionTile).evaluate().isEmpty;
}

Future<void> tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> review(WidgetTester tester) async {
  await tester.pumpWidget(const MaterialApp(home: ActualEventScreen()));
  expect(find.byType(TextField), findsNothing);
  expect(find.byType(CheckboxListTile), findsNWidgets(3));
  expect(find.text('결과 보기'), findsNothing);
  await tap(tester, find.text('진단 부위'));
  await tap(tester, find.text('지급 조건 확인하기'));
  expect(find.textContaining('진단 부위 · 손목'), findsOneWidget);
  expect(find.textContaining('들은 진단명 · 미확인'), findsOneWidget);
}

void main() {
  testWidgets(
    'actual_event decisive conditions precede a gated undetermined result',
    (tester) async {
      tester.view.physicalSize = const Size(360, 780);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 1.4;
      addTearDown(() {
        tester.view.reset();
        tester.platformDispatcher.clearTextScaleFactorTestValue();
      });
      await review(tester);
      expect(visibleBeforeResult(tester), isTrue);
      final button = find.widgetWithText(FilledButton, '결과 보기');
      expect(tester.widget<FilledButton>(button).onPressed, isNull);
      await tap(tester, find.text('확인할 조건과 담당자를 읽었어요'));
      expect(tester.widget<FilledButton>(button).onPressed, isNotNull);
      await tap(tester, button);
      expect(find.text('아직 판단할 수 없어요'), findsOneWidget);
      expect(find.textContaining('의료기관에서 질병 코드'), findsOneWidget);
      expect(find.textContaining('원 지급'), findsNothing);
      await tap(tester, find.text('진술 다시 보기'));
      await tap(tester, find.text('지급 조건 확인하기'));
      expect(tester.widget<FilledButton>(button).onPressed, isNull);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'actual_event mutation hides each decisive condition and fails review',
    (tester) async {
      await review(tester);
      expect(visibleBeforeResult(tester), isTrue);
      final rows = tester
          .widget<Column>(find.byKey(const Key('event-conditions')))
          .children;
      expect(rows.length, _decisive.length);
      for (var hidden = 0; hidden < rows.length; hidden++) {
        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: Column(
                  children: [
                    for (var i = 0; i < rows.length; i++)
                      Offstage(offstage: i == hidden, child: rows[i]),
                    const FilledButton(onPressed: null, child: Text('결과 보기')),
                  ],
                ),
              ),
            ),
          ),
        );
        expect(visibleBeforeResult(tester), isFalse, reason: _decisive[hidden]);
      }
    },
  );
}
