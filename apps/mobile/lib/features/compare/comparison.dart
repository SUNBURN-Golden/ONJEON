import 'package:flutter/material.dart';
import 'package:onjeon_api/onjeon_api.dart'
    show ComparisonRequest, ScenarioInput;
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';

import '../../design/tokens.g.dart';
import '../coverage_detail/reading.dart';
import '../evidence/read_frame.dart';
import '../evidence/source.dart';

/// A pinned, synthetic example with one known and one unresolved coverage.
class Comparison extends StatefulWidget {
  const Comparison({super.key, required this.client, required this.reading});
  final ComparisonReader client;
  final Reading reading;
  @override
  State<Comparison> createState() => _ComparisonState();
}

class _ComparisonState extends State<Comparison> {
  late ReadRequest<CompareView> request = ReadRequest(load);

  Future<CompareView> load() async {
    final view = await widget.client.compare(
      const ComparisonRequest(
        conceptId: 'fixed-accident',
        scenario: ScenarioInput(facts: {'accident': true, 'excluded': false}),
      ),
    );
    requireCurrent(view.resultState);
    final reading = widget.reading;
    if (view.releaseId != reading.detail.releaseId ||
        view.columns.length != 2 ||
        view.columns.first.covId != reading.detail.covId ||
        view.columns.last.displayStatus != DisplayStatus.dataMissing ||
        view.axes.length != 2 ||
        view.axes.first.conceptAxis != 'eligibility' ||
        view.axes.last.conceptAxis != 'scenario') {
      throw brokenSource;
    }
    for (final axis in view.axes) {
      final cells = axis.perColumn;
      if (cells.length != 2 ||
          cells.first.scId != view.columns.first.scId ||
          cells.last.scId != view.columns.last.scId ||
          cells.first.displayStatus != DisplayStatus.confirmed ||
          cells.first.evidenceKind != EvidenceKind.terms ||
          cells.first.applicability != Applicability.applies ||
          !factual(cells.first.value) ||
          !(cells.first.refs?.any(reading.sources.containsKey) ?? false) ||
          cells.last.displayStatus != DisplayStatus.dataMissing ||
          cells.last.applicability != Applicability.unverified ||
          (cells.last.amounts?.isNotEmpty ?? false)) {
        throw brokenSource;
      }
    }
    final amounts = view.axes.last.perColumn.first.amounts;
    if (amounts == null ||
        amounts.length != 1 ||
        amounts.single.krw == null ||
        amounts.single.evidenceKind != EvidenceKind.terms ||
        amounts.single.applicability != Applicability.applies ||
        amounts.single.displayStatus != DisplayStatus.confirmed ||
        !(amounts.single.source?.startsWith('scenario:') ?? false)) {
      throw brokenSource;
    }
    return view;
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('같은 상황으로 비교')),
    body: SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Text('모의 비교 · 실제 견적 아님', style: OnjeonText.label),
          const SizedBox(height: 16),
          const Text('사고가 발생했고 제외 사유가 없다면', style: OnjeonText.rowTitle),
          const SizedBox(height: 16),
          ReadFrame<CompareView>(
            request: request,
            retry: () => setState(() => request = ReadRequest(load)),
            builder: (view) {
              final cell = view.axes.last.perColumn.first;
              final source =
                  widget.reading.sources[cell.refs!.firstWhere(
                    widget.reading.sources.containsKey,
                  )]!;
              final amount = cell.amounts!.single.krw!;
              return ComparisonDetails(
                condition: view.axes.first.perColumn.first.value,
                amount: amount,
                onOpen: () => source.open(context),
              );
            },
          ),
        ],
      ),
    ),
  );
}

class ComparisonDetails extends StatelessWidget {
  const ComparisonDetails({
    super.key,
    required this.condition,
    required this.amount,
    required this.onOpen,
  });
  final String condition;
  final int amount;
  final VoidCallback onOpen;
  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Text('예시 A · 사고 정액 보장', style: OnjeonText.rowTitle),
      Text(condition),
      TextButton(
        key: const Key('compare-amount'),
        onPressed: onOpen,
        child: Text(
          '${amount.toString().replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+$)'), (m) => '${m[1]},')}원 · 근거 보기',
        ),
      ),
      const Divider(height: 32),
      const Text('예시 B · 확인 필요', style: OnjeonText.rowTitle),
      const Text('약관을 확보하지 못해 지급 조건과 금액을 확인할 수 없어요.'),
      const SizedBox(height: 20),
      const Text('두 담보의 차이', style: OnjeonText.rowTitle),
      const Text('A의 제외 조건은 확인했어요. B의 보장 범위는 아직 비교할 수 없어요.'),
      const SizedBox(height: 20),
      const Text('확인할 질문', style: OnjeonText.rowTitle),
      const Text('B에 적용되는 약관과 제외 사유는 무엇인가요?'),
    ],
  );
}
