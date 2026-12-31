import 'package:flutter/material.dart';

import '../../design/tokens.g.dart';

/// A local, synthetic walk-through of the statement-only incident flow.
/// No uploads, free text, diagnosis-code entry, or data transfer.
class ActualEventScreen extends StatefulWidget {
  const ActualEventScreen({super.key});

  @override
  State<ActualEventScreen> createState() => _ActualEventScreenState();
}

enum _Step { statement, conditions, outcome }

const _examples = {'진단 부위': '손목', '결과 보고일': '2024-08-19', '들은 진단명': '손목 골절'};

const _checks = [
  '면책 기간 · 보험사가 보장 시작일을 확인해요.',
  '제외 사유 · 보험사가 약관상 제외 조건을 확인해요.',
  '감액 · 보험사가 가입 시점과 감액 기간을 대조해요.',
  '한도 · 보험사가 한도와 이전 지급 이력을 확인해요.',
  '미확인 입력 · 본인이 진단 부위와 결과 보고일, 들은 진단명을 확인해요.',
  '질병 코드 미확인 · 본인이 의료기관에 확인해요.',
];

class _ActualEventScreenState extends State<ActualEventScreen> {
  _Step _step = _Step.statement;
  final _selected = <String>{};
  bool _acknowledged = false;

  void _change(_Step next) => setState(() {
    _step = next;
    _acknowledged = false;
  });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('사건 확인 예시')),
      body: SafeArea(
        child: SingleChildScrollView(
          key: ValueKey(_step),
          padding: const EdgeInsets.all(OnjeonDimension.gutter),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                '가상 계약으로 연습해요. 선택한 내용은 저장하거나 전송하지 않아요.',
                style: OnjeonText.label,
              ),
              const SizedBox(height: OnjeonSpace.lg),
              if (_step == _Step.statement) ...[
                const Text('어떤 설명을 들었나요?', style: OnjeonText.headline),
                const SizedBox(height: OnjeonSpace.sm),
                const Text('확인한 예시만 선택하세요. 나머지는 미확인으로 남아요.'),
                for (final entry in _examples.entries)
                  CheckboxListTile(
                    title: Text(entry.key),
                    subtitle: Text(entry.value),
                    value: _selected.contains(entry.key),
                    onChanged: (selected) => setState(() {
                      if (selected == true) {
                        _selected.add(entry.key);
                      } else {
                        _selected.remove(entry.key);
                      }
                    }),
                  ),
                FilledButton(
                  onPressed: () => _change(_Step.conditions),
                  child: const Text('지급 조건 확인하기'),
                ),
              ] else ...[
                Text(
                  _step == _Step.outcome ? '아직 판단할 수 없어요' : '결과를 바꾸는 조건',
                  style: OnjeonText.headline,
                ),
                const SizedBox(height: OnjeonSpace.md),
                Text(
                  _examples.entries
                      .map(
                        (e) =>
                            '${e.key} · ${_selected.contains(e.key) ? e.value : "미확인"}',
                      )
                      .join('\n'),
                ),
                const SizedBox(height: OnjeonSpace.md),
                const EventConditions(),
                if (_step == _Step.conditions) ...[
                  CheckboxListTile(
                    title: const Text('확인할 조건과 담당자를 읽었어요'),
                    value: _acknowledged,
                    onChanged: (v) => setState(() => _acknowledged = v == true),
                  ),
                  FilledButton(
                    onPressed: _acknowledged
                        ? () => _change(_Step.outcome)
                        : null,
                    child: const Text('결과 보기'),
                  ),
                ] else ...[
                  const SizedBox(height: OnjeonSpace.md),
                  const Text('다음 단계', style: OnjeonText.rowTitle),
                  const Text('의료기관에서 질병 코드를 확인한 뒤 가입 당시 약관의 지급 조건과 대조하세요.'),
                ],
                TextButton(
                  onPressed: () => _change(_Step.statement),
                  child: const Text('진술 다시 보기'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class EventConditions extends StatelessWidget {
  const EventConditions({super.key});

  @override
  Widget build(BuildContext context) => Column(
    key: const Key('event-conditions'),
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final item in _checks)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: OnjeonSpace.sm),
          child: Text(item, style: OnjeonText.rowSubtitle),
        ),
    ],
  );
}
