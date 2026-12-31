import 'package:flutter/material.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';
import '../../design/tokens.g.dart';

/// Present every returned line, including losses and missing evidence.
/// The caller provides the private plan response and a release-pinned source reader.
class PlanChanges extends StatelessWidget {
  const PlanChanges({super.key, required this.diff, required this.openSource});
  final PlanDiff diff;
  final ValueChanged<String> openSource;
  static const labels = {
    DiffType.loseCoverage: '사라지는 보장',
    DiffType.loseAmount: '줄어드는 금액',
    DiffType.newWaiting: '면책 기간 시작 또는 재시작',
    DiffType.newReduction: '새로 적용되는 감액',
    DiffType.newExclusion: '새 제외 조건',
    DiffType.termChange: '보장 기간 변경',
    DiffType.limitChange: '한도 변경',
    DiffType.surrenderLoss: '해지 손실',
    DiffType.gainCoverage: '추가되는 보장',
    DiffType.gainAmount: '늘어나는 금액',
    DiffType.unchanged: '그대로 유지되는 보장',
    DiffType.renewalChange: '갱신 조건 변경',
    DiffType.priceBasisDiff: '가격 비교 기준이 달라요',
    DiffType.underwritingUnknown: '가입 가능 여부 확인 필요',
    DiffType.unknown: '추가 확인 필요',
  };
  @override
  Widget build(BuildContext context) {
    final items = diff.groups.expand((group) => group.items).toList();
    if (items.isEmpty ||
        items.any((i) => i.refs.isEmpty || i.coverageRefs.isEmpty)) {
      return const Text('변경 전후의 근거를 확인할 수 없어요.');
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text('두 안에서 달라지는 점', style: OnjeonText.rowTitle),
        for (final loss in [true, false])
          for (final item in items.where(
            (v) => (v.diffType.group == DiffGroup.reduced) == loss,
          ))
            TextButton(
              onPressed: () => openSource(item.refs.first),
              child: Text(labels[item.diffType]!),
            ),
      ],
    );
  }
}
