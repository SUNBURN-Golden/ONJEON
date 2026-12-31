import 'package:flutter/material.dart';

import '../app/routes.dart';
import '../features/coverage_detail/coverage_panel.dart';
import '../session/app_session.dart';
import '../states/frames.dart';
import '../states/screen_state.dart';
import 'screen_page.dart';

class WhatIfScreen extends StatelessWidget {
  const WhatIfScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final session = SessionScope.of(context);
    final client = session.preview;
    if (client != null) {
      return ScreenPage(
        title: appTabs[1].label,
        body: CoveragePanel(
          client: client,
          coverage: session.coverageId,
          scenario: true,
        ),
      );
    }
    return ScreenPage(
      title: appTabs[1].label,
      subtitle: '내가 가정한 상황에서 받을 수 있는 것을 봐요.',
      body: ScreenStateFrame(
        state: ScreenState.undecidable,
        args: FrameArgs(question: appTabs[1].question),
      ),
    );
  }
}
