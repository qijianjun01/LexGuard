import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lexguard/glass.dart';

void main() {
  Widget host(Widget child) => MaterialApp(
    home: Scaffold(
      body: Padding(padding: const EdgeInsets.all(20), child: child),
    ),
  );

  testWidgets('renders a full-width labelled button and invokes callback', (
    tester,
  ) async {
    var taps = 0;
    await tester.pumpWidget(
      host(
        GlassButton(
          label: '导入合同',
          icon: Icons.upload_file,
          onPressed: () => taps++,
        ),
      ),
    );

    expect(find.text('导入合同'), findsOneWidget);
    expect(find.byIcon(Icons.upload_file), findsOneWidget);
    expect(tester.getSize(find.byType(GlassButton)).height, 52);
    await tester.tap(find.byType(GlassButton));
    expect(taps, 1);
  });

  testWidgets('busy and disabled states do not invoke callback', (
    tester,
  ) async {
    var taps = 0;
    await tester.pumpWidget(
      host(GlassButton(label: '上传', busy: true, onPressed: () => taps++)),
    );
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    expect(find.text('上传'), findsNothing);
    await tester.tap(find.byType(GlassButton));
    expect(taps, 0);

    await tester.pumpWidget(
      host(const GlassButton(label: '禁用', onPressed: null)),
    );
    final semantics = tester.getSemantics(find.byType(GlassButton));
    expect(semantics.flagsCollection.isButton, isTrue);
    expect(semantics.flagsCollection.isEnabled.name, 'isFalse');
  });

  testWidgets(
    'secondary glass lets the surface show through and grows for large text',
    (tester) async {
      await tester.pumpWidget(
        host(
          Center(
            child: SizedBox(
              width: 180,
              child: MediaQuery(
                data: const MediaQueryData(textScaler: TextScaler.linear(1.8)),
                child: GlassButton(
                  label: '导出 DOCX 对照稿',
                  icon: Icons.download,
                  primary: false,
                  onPressed: () {},
                ),
              ),
            ),
          ),
        ),
      );
      expect(tester.takeException(), isNull);
      expect(tester.getSize(find.byType(GlassButton)).height, greaterThan(52));
      final gradients = tester
          .widgetList<DecoratedBox>(
            find.descendant(
              of: find.byType(BackdropFilter),
              matching: find.byType(DecoratedBox),
            ),
          )
          .map((box) => (box.decoration as BoxDecoration).gradient)
          .whereType<LinearGradient>();
      expect(gradients.first.colors.every((color) => color.a < 1), isTrue);
    },
  );
}
