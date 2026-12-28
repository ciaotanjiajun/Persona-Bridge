// 主题与官方组件冒烟：不拉网络、不起面板，只验 MD3 配方与官方组件替换。
//
// 完整控件测试等接上服务端再补（PanelApp 要 SharedPreferences + 网络）。

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:persona_panel/theme.dart';
import 'package:persona_panel/widgets.dart';

void main() {
  test('MD3 主题能建出来', () {
    final theme = buildTheme(brightness: Brightness.light);
    // 卡片 20 / 对话框 28 / 字重只 400+500，见 主题.dart
    expect(theme.cardTheme.shape, isNotNull);
    expect(theme.dialogTheme.shape, isNotNull);
  });

  test('kBrandSeed 是品牌紫 #8B5CF6', () {
    expect(kBrandSeed, const Color(0xFF8B5CF6));
  });

  test('默认浅/深色 colorScheme 等于官方 fromSeed(#8B5CF6, tonalSpot)', () {
    for (final brightness in Brightness.values) {
      final expected = ColorScheme.fromSeed(
        seedColor: kBrandSeed,
        brightness: brightness,
        dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot,
      );
      expect(buildTheme(brightness: brightness).colorScheme, expected);
      final schemes = seedSchemes(kBrandSeed);
      expect(brightness == Brightness.dark ? schemes.dark : schemes.light, expected);
    }
  });

  test('自定义 seed 同样走官方 fromSeed(tonalSpot)', () {
    const custom = Color(0xFF3B82F6);
    for (final brightness in Brightness.values) {
      final expected = ColorScheme.fromSeed(
        seedColor: custom,
        brightness: brightness,
        dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot,
      );
      expect(buildTheme(brightness: brightness, seed: custom).colorScheme, expected);
      final schemes = seedSchemes(custom);
      expect(brightness == Brightness.dark ? schemes.dark : schemes.light, expected);
    }
  });

  testWidgets('官方组件替换：Card / Chip / ChoiceChip / ListTile / Divider',
      (tester) async {
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(brightness: Brightness.light),
      home: Scaffold(
        body: SingleChildScrollView(
          child: Column(
            children: [
              BigNumberCard(label: '在线', value: '3'),
              CardBox(
                title: '概况',
                children: [ListRow(label: '版本', value: '1.0')],
              ),
              StatusPill('正常', level: 'ok'),
              FilterRow(label: '筛选', children: [
                Choice('全部', selected: true, onTap: () {}),
                Choice('QQ', selected: false, onTap: () {}),
              ]),
              EventRow('12:00', 'info', '启动完成'),
            ],
          ),
        ),
      ),
    ));

    expect(find.byType(Card), findsNWidgets(2));
    expect(find.byType(Chip), findsWidgets);
    expect(find.byType(ChoiceChip), findsNWidgets(2));
    expect(find.byType(ListTile), findsWidgets);
    expect(find.byType(Divider), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Seg 走官方 SegmentedButton，且拦掉空集合回调', (tester) async {
    var called = 0;
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(brightness: Brightness.light),
      home: Scaffold(
        body: Seg<String>(
          segments: const [
            ButtonSegment(value: 'A', label: Text('A')),
            ButtonSegment(value: 'B', label: Text('B')),
          ],
          selected: const {'A'},
          onSelectionChanged: (_) => called++,
        ),
      ),
    ));

    expect(find.byType(SegmentedButton<String>), findsOneWidget);
    await tester.tap(find.text('A'));
    expect(called, 0);
    await tester.tap(find.text('B'));
    expect(called, 1);
  });

  testWidgets('窄屏 320dp 浅/深色 + 1.3 倍字体无 overflow', (tester) async {
    for (final brightness in Brightness.values) {
      for (final scale in [1.0, 1.3]) {
        await tester.pumpWidget(MediaQuery(
          data: MediaQueryData(
            size: const Size(320, 640),
            textScaler: TextScaler.linear(scale),
          ),
          child: MaterialApp(
            theme: buildTheme(brightness: brightness),
            home: Scaffold(
              body: SingleChildScrollView(
                child: Column(
                  children: [
                    BigNumberCard(label: '在线端点', value: '3'),
                    CardBox(
                      title: '概况',
                      children: [ListRow(label: '版本', value: '1.0.0')],
                    ),
                    StatusPill('正常', level: 'ok'),
                    FilterRow(label: '筛选', children: [
                      Choice('全部', selected: true, onTap: () {}),
                      Choice('QQ', selected: false, onTap: () {}),
                      Choice('哔哩哔哩', selected: false, onTap: () {}),
                      Choice('抖音', selected: false, onTap: () {}),
                    ]),
                    Seg<String>(
                      segments: const [
                        ButtonSegment(value: '实时', label: Text('实时')),
                        ButtonSegment(value: '暂停', label: Text('暂停')),
                      ],
                      selected: const {'实时'},
                      onSelectionChanged: (_) {},
                    ),
                    EventRow('12:00', 'info', '启动完成'),
                  ],
                ),
              ),
            ),
          ),
        ));
        expect(tester.takeException(), isNull,
            reason: '$brightness / $scale 倍字体下不应有 overflow');
      }
    }
  });
}
