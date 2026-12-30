// 主题与官方组件冒烟：不拉网络、不起面板，只验 MD3 配方与官方组件替换。
//
// 完整控件测试等接上服务端再补（PanelApp 要 SharedPreferences + 网络）。

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:persona_panel/main.dart';
import 'package:persona_panel/theme.dart';
import 'package:persona_panel/widgets.dart';

void main() {
  test('MD3 主题能建出来', () {
    final theme = buildTheme(brightness: Brightness.light);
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

  testWidgets('官方组件替换：Card / ChoiceChip / Pill / ListTile / Divider',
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
    expect(find.byType(ChoiceChip), findsNWidgets(2));
    expect(find.byType(SegmentedButton<String>), findsNothing);
    expect(find.byType(Pill), findsWidgets);
    expect(find.byType(ListTile), findsWidgets);
    expect(find.byType(Divider), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Seg 使用官方 ChoiceChip 胶囊并保持单选回调', (tester) async {
    final calls = <Set<String>>[];
    Widget build(String sel) => MaterialApp(
          theme: buildTheme(brightness: Brightness.light),
          home: Scaffold(
            body: Seg<String>(
              segments: const [
                ButtonSegment(value: '全部', label: Text('全部')),
                ButtonSegment(value: 'QQ', label: Text('QQ')),
              ],
              selected: {sel},
              onSelectionChanged: calls.add,
            ),
          ),
        );

    await tester.pumpWidget(build('全部'));
    expect(find.byType(SegmentedButton<String>), findsNothing);
    expect(find.byType(ChoiceChip), findsNWidgets(2));
    final chip = tester.widget<ChoiceChip>(
      find.ancestor(of: find.text('QQ'), matching: find.byType(ChoiceChip)).first,
    );
    expect(chip.shape, isA<StadiumBorder>());
    expect(chip.showCheckmark, isFalse);

    final w0 = tester.getSize(find.byType(Wrap)).width;
    await tester.pumpWidget(build('QQ'));
    expect(tester.getSize(find.byType(Wrap)).width, w0);
    await tester.tap(find.text('全部'));
    expect(calls, [
      {'全部'}
    ]);
    await tester.tap(find.text('QQ'));
    expect(calls, [
      {'全部'},
      {'QQ'}
    ]);
  });

  testWidgets('InstantSelectField 弹层直接打开并回传选择', (tester) async {
    final picked = <String?>[];
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(brightness: Brightness.light),
      home: Scaffold(
        body: Center(
          child: SizedBox(
            width: 300,
            child: InstantSelectField<String>(
              value: 'a',
              labelText: '模型',
              options: const [
                SelectOption(value: 'a', label: 'A'),
                SelectOption(value: 'b', label: 'B'),
              ],
              onChanged: picked.add,
            ),
          ),
        ),
      ),
    ));

    final button = tester.widget<PopupMenuButton<String>>(
      find.byType(PopupMenuButton<String>),
    );
    expect(button.popUpAnimationStyle?.duration, Duration.zero);
    expect(button.popUpAnimationStyle?.reverseDuration, Duration.zero);
    expect(button.position, PopupMenuPosition.under);

    await tester.tap(find.text('A'));
    await tester.pumpAndSettle();
    expect(find.text('B'), findsOneWidget);
    await tester.tap(find.text('B'));
    await tester.pumpAndSettle();
    expect(picked, ['b']);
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
                    PageHeader(title: '运行日志', actions: [
                      Seg<bool>(
                        segments: const [
                          ButtonSegment(value: false, label: Text('手动')),
                          ButtonSegment(value: true, label: Text('自动')),
                        ],
                        selected: const {false},
                        onSelectionChanged: (_) {},
                      ),
                      const SizedBox(width: 8),
                      FilledButton.tonal(onPressed: () {}, child: const Text('刷新')),
                      const SizedBox(width: 4),
                      TextButton(onPressed: () {}, child: const Text('清屏')),
                    ]),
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

  testWidgets('侧栏左上角只保留文字标题，不出现品牌图形', (tester) async {
    for (final brightness in Brightness.values) {
      await tester.pumpWidget(MaterialApp(
        theme: buildTheme(brightness: brightness),
        home: Scaffold(body: SideNavHeader(title: '连接控制台')),
      ));
      expect(find.text('连接控制台'), findsOneWidget);
      expect(find.byType(Image), findsNothing);
      expect(find.byType(ClipRRect), findsNothing);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('分组侧栏显示组标题与左下角系统设置，可切换选中', (tester) async {
    final groups = [
      NavGroup('总览', Icons.dashboard_outlined, [
        NavItem('运行概览', Icons.dashboard_outlined, () => const Text('概览页')),
        NavItem('平台账号', Icons.hub_outlined, () => const Text('账号页')),
      ]),
      NavGroup('配置', Icons.tune_outlined, [
        NavItem('模型配置', Icons.psychology_outlined, () => const Text('模型页')),
      ]),
    ];
    String selected = '0.0';
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(brightness: Brightness.light),
      home: Scaffold(
        body: StatefulBuilder(builder: (context, setState) => GroupedSideNav(
          title: '机器人控制台',
          groups: groups,
          selected: selected,
          onSelect: (k) => setState(() => selected = k),
          onLook: () {},
          systemItems: [
            NavItem('面板设置', Icons.settings_outlined, () => const Text('设置页')),
          ],
        )),
      ),
    ));
    expect(find.text('总览'), findsOneWidget);
    expect(find.text('配置'), findsOneWidget);
    expect(find.text('系统设置'), findsOneWidget);
    expect(find.text('面板设置'), findsOneWidget);
    // 点「模型配置」应回调 '1.0'
    await tester.tap(find.text('模型配置'));
    await tester.pumpAndSettle();
    expect(selected, '1.0');
    // 点组标题「配置」应折叠，组内项消失
    await tester.tap(find.text('配置'));
    await tester.pumpAndSettle();
    expect(find.text('模型配置'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('TabbedPage 顶部标签能切换且保活子页', (tester) async {
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(brightness: Brightness.light),
      home: Scaffold(
        body: TabbedPage(tabs: [
          NavItem('对话记录', Icons.forum_outlined, () => const Text('对话内容')),
          NavItem('运行日志', Icons.description_outlined, () => const Text('日志内容')),
        ]),
      ),
    ));
    expect(find.text('对话内容'), findsOneWidget);
    await tester.tap(find.text('运行日志'));
    await tester.pumpAndSettle();
    expect(find.text('日志内容'), findsOneWidget);
    await tester.tap(find.text('对话记录'));
    await tester.pumpAndSettle();
    expect(find.text('对话内容'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
