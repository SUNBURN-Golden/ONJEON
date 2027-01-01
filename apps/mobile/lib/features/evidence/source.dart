import 'package:flutter/material.dart';
import 'package:onjeon_api/public_client.dart';
import 'package:onjeon_contracts/onjeon_contracts.dart';

import '../../design/tokens.g.dart';
import '../../screens/screen_page.dart';
import '../../session/app_session.dart';
import '../../states/screen_state.dart';
import 'read_frame.dart';

const brokenSource = ReadIssue(ScreenState.partial);

bool factual(String text) =>
    text.trim().isNotEmpty && !RegExp('불리|나쁜|위험(?!률)|추천|좋은').hasMatch(text);

/// Verified against the response that supplied the fact. Opening the source
/// does not issue a second request against a potentially newer release.
class Source {
  Source._(this.view, this.clause);

  final EvidenceView view;
  final ChainStep clause;

  static Future<Source> load(
    PublicReader client,
    String ref, {
    String? release,
    String? coverage,
  }) async {
    if (ref.trim().isEmpty) throw brokenSource;
    final view = await client.evidence(ref);
    if (release != null && view.releaseId != release) {
      throw const ReadIssue(ScreenState.changed);
    }
    requireCurrent(view.resultState);
    final steps = view.chain;
    if (view.ref != ref ||
        !view.quoteShown ||
        steps.isEmpty ||
        steps.first.ref != ref ||
        steps.any((s) => !factual(s.display) || s.ref.isEmpty)) {
      throw brokenSource;
    }
    final tail = steps.skipWhile((s) => s.level != 'clause').toList();
    if (tail.map((s) => s.level).join('/') !=
        'clause/segment/edition/raw/source') {
      throw brokenSource;
    }
    final [clause, segment, edition, raw, source] = tail;
    final hash = RegExp(
      r'^raw:sha256:([0-9a-f]{64})$',
    ).firstMatch(raw.ref)?.group(1);
    final identity = RegExp(
      r'^seg:([0-9a-f]{12,64}):',
    ).firstMatch(segment.ref)?.group(1);
    if (hash == null ||
        identity == null ||
        !hash.startsWith(identity) ||
        !clause.ref.startsWith('clause:${segment.ref}/') ||
        !edition.ref.startsWith('ted:') ||
        (coverage != null && !coverage.startsWith('cov:${edition.ref}/')) ||
        !source.ref.startsWith('obs:') ||
        !source.ref.endsWith('/${hash.substring(0, 16)}')) {
      throw brokenSource;
    }
    return Source._(view, clause);
  }

  void open(BuildContext context) {
    Navigator.of(context, rootNavigator: true).push(
      MaterialPageRoute<void>(
        builder: (context) => Scaffold(
          appBar: AppBar(backgroundColor: OnjeonColors.bg),
          body: SafeArea(
            child: ScreenPage(
              title: '증거 보기',
              body: SessionScope.of(context).synthetic
                  ? SourceBody(source: this)
                  : const Text('예시 모드가 끝났어요.'),
            ),
          ),
        ),
      ),
    );
  }
}

class SourceBody extends StatelessWidget {
  const SourceBody({super.key, required this.source});
  final Source source;

  static const _labels = {
    'segment': '약관 구획',
    'edition': '약관 판',
    'raw': '보존 원본',
    'source': '공시 출처',
    'rule': '계산 규칙',
    'assertion': '근거 항목',
    'evaluation': '상황 판단',
    'viewmodel': '표시 근거',
  };

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Text('약관 원문과 위치', style: OnjeonText.rowTitle),
      const SizedBox(height: OnjeonSpace.md),
      Container(
        key: const Key('evidence-clause'),
        width: double.infinity,
        padding: const EdgeInsets.all(OnjeonSpace.lg),
        decoration: BoxDecoration(
          color: OnjeonColors.segBg,
          borderRadius: BorderRadius.circular(OnjeonSpace.md),
        ),
        child: Text(source.clause.display, style: OnjeonText.subhead),
      ),
      const SizedBox(height: OnjeonSpace.xl),
      const Text('근거가 연결된 과정', style: OnjeonText.rowTitle),
      for (final step in source.view.chain.where(
        (s) => s.level != 'clause',
      )) ...[
        const Divider(height: OnjeonSpace.xl),
        Text(_labels[step.level] ?? '근거', style: OnjeonText.caption),
        const SizedBox(height: OnjeonSpace.xs),
        Text(step.display, style: OnjeonText.rowSubtitle),
        if (step.sourceUrl != null)
          Text(step.sourceUrl!, style: OnjeonText.caption),
      ],
    ],
  );
}

class SourceReader extends StatefulWidget {
  const SourceReader({
    super.key,
    required this.client,
    required this.reference,
  });
  final PublicReader client;
  final String reference;
  @override
  State<SourceReader> createState() => _SourceReaderState();
}

class _SourceReaderState extends State<SourceReader> {
  late ReadRequest<Source> _result = ReadRequest(_load);
  Future<Source> _load() => Source.load(widget.client, widget.reference);
  @override
  void didUpdateWidget(SourceReader oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.reference != widget.reference ||
        oldWidget.client != widget.client) {
      _result = ReadRequest(_load);
    }
  }

  @override
  Widget build(BuildContext context) => ReadFrame<Source>(
    request: _result,
    retry: () => setState(() => _result = ReadRequest(_load)),
    builder: (source) => SourceBody(source: source),
  );
}
