/// 连接控制台（Persona-Bridge 控制台）| Flutter 客户端入口
///
/// 老控制台（前端/index.html）的接班人。职责一样：协议端还没起来的时候也要能用 ——
/// 自己占一个本地端口，管 QQ/B站/抖音 的号、注入、日志、参数。
/// 服务端（服务端/服务.py）一个字没改，还是那一套 /api/*。
///
/// 外观：MD3（Material You）谷歌风格（见 主题.dart）。莫奈取色的种子走 /api/monet（壁纸），
/// 手动种子优先 —— 跟老控制台一个优先级。
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'widgets.dart';
import 'theme.dart';
import 'nav.dart';
export 'nav.dart';  // SideNavHeader / NavGroup 等对外仍从 main.dart 可见
import 'pages/event_stream.dart';
import 'pages/output.dart';
import 'pages/api_debug.dart';
import 'pages/overview.dart';
import 'pages/params.dart';
import 'pages/account.dart';
import 'pages/runtime_log.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  PanelApi.loadToken();
  final prefs = await SharedPreferences.getInstance();
  runApp(PanelApp(prefs: prefs));
}

/// 正文与顶栏共用的居中限宽，与机器控制台(:8100)一致；
/// 顶栏同宽居中，让标识与页头标题钉在同一条竖线上。
const kContentMaxWidth = 1440.0;

/// 外观状态：莫奈取色 + 动效档。各页都拿它换主题。
class Look extends ChangeNotifier {
  Look(this._prefs) {
    monetOn = _prefs.getBool('莫奈开') ?? true;
    manualSeed = _prefs.getString('莫奈种子') ?? '';
    motion = MotionTier.values[_prefs.getInt('动效档') ?? 0];
  }

  final SharedPreferences _prefs;

  bool monetOn = true;
  String manualSeed = '';
  String wallSeed = '';
  String wallSeedLight = '';
  String wallSeedDark = '';
  MotionTier motion = MotionTier.standard;

  /// 有效种子：手动优先，其次壁纸（深色走深色种子）。
  Color? effectiveSeed(bool dark) {
    if (!monetOn) return null;
    if (manualSeed.isNotEmpty) {
      final v = int.tryParse(manualSeed.replaceFirst('#', ''), radix: 16);
      if (v != null) return Color(0xFF000000 | v);
    }
    final raw = dark
        ? (wallSeedDark.isNotEmpty ? wallSeedDark : wallSeed)
        : (wallSeedLight.isNotEmpty ? wallSeedLight : wallSeed);
    if (raw.isEmpty) return null;
    final v = int.tryParse(raw.replaceFirst('#', ''), radix: 16);
    return v == null ? null : Color(0xFF000000 | v);
  }

  String get stateText {
    if (!monetOn) return '关闭 · 默认紫';
    if (manualSeed.isNotEmpty) return '自定义 · ${manualSeed.toUpperCase()}';
    if (wallSeed.isNotEmpty) return '跟随壁纸';
    return '跟随壁纸 · 未取到';
  }

  Future<void> setMonet(bool v) async {
    monetOn = v;
    await _prefs.setBool('莫奈开', v);
    notifyListeners();
  }

  Future<void> setSeed(String hex) async {
    final raw = hex.trim().replaceFirst('#', '');
    manualSeed = raw.isEmpty ? '' : raw.toUpperCase();
    if (manualSeed.isNotEmpty) monetOn = true;
    await _prefs.setString('莫奈种子', manualSeed);
    await _prefs.setBool('莫奈开', monetOn);
    notifyListeners();
  }

  Future<void> resetSeed() async {
    manualSeed = '';
    monetOn = true;
    await _prefs.setString('莫奈种子', '');
    await _prefs.setBool('莫奈开', true);
    notifyListeners();
  }

  Future<void> setMotion(MotionTier v) async {
    motion = v;
    await _prefs.setInt('动效档', v.index);
    notifyListeners();
  }

  /// 服务端给的壁纸种子（手动色优先，不会被它盖掉）。
  void receiveWall(Map<String, dynamic> d) {
    wallSeed = (d['种子'] ?? '').toString();
    wallSeedLight = (d['种子浅'] ?? wallSeed).toString();
    wallSeedDark = (d['种子深'] ?? wallSeed).toString();
    notifyListeners();
  }
}

class PanelApp extends StatefulWidget {
  const PanelApp({super.key, required this.prefs});

  final SharedPreferences prefs;

  @override
  State<PanelApp> createState() => _PanelAppState();
}

class _PanelAppState extends State<PanelApp> {
  late final Look look = Look(widget.prefs);

  @override
  void initState() {
    super.initState();
    look.addListener(_refresh);
    _pullWall();
  }

  Future<void> _pullWall() async {
    final d = await PanelApi.monet();
    if (mounted && d['ok'] == true) look.receiveWall(d);
  }

  void _refresh() => setState(() {});

  @override
  void dispose() {
    look.removeListener(_refresh);
    look.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final dark =
        WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark;
    return MaterialApp(
      title: '连接控制台',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(
        brightness: Brightness.light,
        seed: look.effectiveSeed(false),
        motion: look.motion,
      ),
      darkTheme: buildTheme(
        brightness: Brightness.dark,
        seed: look.effectiveSeed(true),
        motion: look.motion,
      ),
      themeMode: dark ? ThemeMode.dark : ThemeMode.system,
      scrollBehavior: const _ConsoleScrollBehavior(),
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(
          textScaler: const TextScaler.linear(1.12),
        ),
        child: child!,
      ),
      home: Shell(look: look),
    );
  }
}

class _ConsoleScrollBehavior extends ScrollBehavior {
  const _ConsoleScrollBehavior();
  @override
  Widget buildScrollbar(BuildContext context, Widget child, ScrollableDetails details) =>
      Scrollbar(controller: details.controller, child: child);
  @override
  Widget buildOverscrollIndicator(BuildContext context, Widget child, ScrollableDetails details) =>
      child;
}

/// 分组导航（与机器控制台同一套 AstrBot 风格）：「日志/流水/输出」收进顶部标签，
/// 连接参数与外观放左下角「系统设置」区，不再 7 个一级菜单平铺。
List<NavGroup> _groups(Look look) => [
      NavGroup('总览', Icons.dashboard_outlined, [
        NavItem('运行概览', Icons.dashboard_outlined, () => OverviewPage(look: look)),
        NavItem('平台账号', Icons.people_outline, () => AccountsPage(look: look)),
      ]),
      NavGroup('工具', Icons.construction_outlined, [
        NavItem('接口调试', Icons.bug_report_outlined, () => DebugPage()),
      ]),
      NavGroup('数据与日志', Icons.description_outlined, [
        NavItem('数据与日志', Icons.description_outlined, () => TabbedPage(tabs: [
              NavItem('运行日志', Icons.description_outlined, () => LogsPage()),
              NavItem('事件流水', Icons.bolt_outlined, () => EventsPage()),
              NavItem('操作输出', Icons.terminal_outlined, () => OutputPage()),
            ])),
      ]),
    ];

List<NavItem> _systemItems(Look look) => [
      NavItem('连接参数', Icons.settings_outlined, () => SettingsPage()),
    ];

Map<String, NavItem> _flat(Look look) {
  final m = <String, NavItem>{};
  final gs = _groups(look);
  for (var g = 0; g < gs.length; g++) {
    for (var i = 0; i < gs[g].items.length; i++) {
      m['$g.$i'] = gs[g].items[i];
    }
  }
  final sys = _systemItems(look);
  for (var i = 0; i < sys.length; i++) {
    m['sys.$i'] = sys[i];
  }
  return m;
}

/// 「数据与日志」标签页的全局键，供 SnackBar「看全部」直接切到「操作输出」。
final _dataTabKey = GlobalKey<TabbedPageState>();

class Shell extends StatefulWidget {
  const Shell({super.key, required this.look});

  final Look look;

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  static const _dataKey = '2.0';
  String _key = '0.0';

  /// 页面 widget 缓存：按组键建实例（IndexedStack 保活），没点开的页不 initState、不发请求。
  late final Map<String, Widget> _alive;
  late final Map<String, NavItem> _flatItems;

  @override
  void initState() {
    super.initState();
    _flatItems = _flat(widget.look);
    _alive = {_key: _buildItem(_key)};
    // 操作回执不只写进「操作输出」页：同时弹一条 SnackBar，点按钮立刻看得到成功/错误
    out.addListener(_onOut);
  }

  Widget _buildItem(String key) {
    if (key == _dataKey) {
      return TabbedPage(
        key: _dataTabKey,
        tabs: [
          NavItem('运行日志', Icons.description_outlined, () => LogsPage()),
          NavItem('事件流水', Icons.bolt_outlined, () => EventsPage()),
          NavItem('操作输出', Icons.terminal_outlined, () => OutputPage()),
        ],
      );
    }
    return _flatItems[key]!.build();
  }

  void _go(String key) {
    final item = _flatItems[key];
    if (item == null) return;
    _alive.putIfAbsent(key, () => _buildItem(key));
    if (key != _key) setState(() => _key = key);
  }

  @override
  void dispose() {
    out.removeListener(_onOut);
    super.dispose();
  }

  void _onOut() {
    final msg = out.value.trim();
    if (msg.isEmpty || !mounted) return;
    final brief = msg.length > 320 ? '${msg.substring(0, 320)}…' : msg;
    final m = ScaffoldMessenger.maybeOf(context);
    if (m == null) return;
    m.hideCurrentSnackBar();
    m.showSnackBar(SnackBar(
      content: Text(brief, maxLines: 4, overflow: TextOverflow.ellipsis),
      duration: const Duration(seconds: 7),
      action: SnackBarAction(
        label: '看全部',
        onPressed: () {
          _go(_dataKey);
          WidgetsBinding.instance.addPostFrameCallback((_) {
            _dataTabKey.currentState?.select(2);
          });
        },
      ),
    ));
  }

  static const _barKeys = ['0.0', '0.1', '1.0', '2.0', 'sys.0'];

  @override
  Widget build(BuildContext context) {
    final w = MediaQuery.sizeOf(context).width;
    final bool compact = w < 600;
    final bool medium = w < 1100;
    final groups = _groups(widget.look);
    final sys = _systemItems(widget.look);
    return Scaffold(
      bottomNavigationBar: compact
          ? NavigationBar(
              selectedIndex: _barKeys.indexOf(_key),
              onDestinationSelected: (v) async {
                if (v >= _barKeys.length) {
                  final pick = await moreGroups(context, groups);
                  if (pick != null) _go(pick);
                } else {
                  _go(_barKeys[v]);
                }
              },
              destinations: [
                for (final k in _barKeys)
                  NavigationDestination(
                      icon: Icon(_flatItems[k]!.icon), label: _flatItems[k]!.label),
                NavigationDestination(
                  icon: const Icon(Icons.more_horiz_outlined),
                  label: '更多',
                  selectedIcon: Icon(Icons.more_horiz),
                ),
              ],
            )
          : null,
      body: Row(
        children: [
          if (!medium)
            GroupedSideNav(
              title: '连接控制台',
              groups: groups,
              systemItems: sys,
              selected: _key,
              onSelect: _go,
              onLook: () => _openLook(context),
            )
          else if (medium)
            GroupedNavRail(
              groups: groups,
              systemItems: sys,
              selected: _key,
              onSelect: _go,
              onLook: () => _openLook(context),
            ),
          Expanded(
            child: Column(
              children: [
                TopBar(look: widget.look, title: _flatItems[_key]?.label ?? ''),
                Expanded(
                  child: Align(
                    alignment: Alignment.topCenter,
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: kContentMaxWidth),
                      child: SizedBox.expand(
                        child: IndexedStack(
                          index: _alive.keys.toList().indexOf(_key),
                          children: [for (final w in _alive.values) w],
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _openLook(BuildContext context) async {
    await showDialog<void>(
      context: context,
      builder: (context) => LookDialog(look: widget.look),
    );
    setState(() {});
  }
}

/// 顶栏：谁在连 + 当前页面包屑 + 在听的端点。
class TopBar extends StatefulWidget {
  const TopBar({super.key, required this.look, this.title = ''});
  final Look look;
  final String title;

  @override
  State<TopBar> createState() => _TopBarState();
}

class _TopBarState extends State<TopBar> {
  List<Map<String, dynamic>> _endpoints = [];
  String _visit = '';
  String _build = '';
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _pull();
    _timer = Timer.periodic(const Duration(seconds: 5), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _pull() async {
    final a = await PanelApi.accounts();
    if (!mounted) return;
    final list = <Map<String, dynamic>>[];
    final ports = a['ports'];
    for (final x in (a['accounts'] as List? ?? const [])) {
      if (x is! Map) continue;
      final uin = (x['账号'] ?? '').toString();
      list.add({
        '平台': x['平台'] ?? '',
        '号': uin,
        '端口': (ports is Map ? ports[uin] : null) ?? '',
      });
    }
    final v = await PanelApi.visit();
    final b = await PanelApi.build();
    if (!mounted) return;
    setState(() {
      _endpoints = list;
      _visit = (v['谁在连'] ?? v['来源'] ?? '本机').toString();
      _build = '${b['id'] ?? ''}';
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final narrow = MediaQuery.sizeOf(context).width < 900;
    return Material(
      color: s.surface.withValues(alpha: 0.88),
      child: Container(
        decoration: BoxDecoration(
          border: Border(
              bottom:
                  BorderSide(color: s.outlineVariant.withValues(alpha: 0.45))),
        ),
        // 顶栏内容跟正文共用同一条 1440 居中基准线，左右边距严丝合缝。
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: kContentMaxWidth),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
              child: Row(
                children: [
                  Pill(
                    background: s.surfaceContainerHigh,
                    child: Tooltip(
                      message: _build.isEmpty ? '构建号读不到' : '构建 $_build',
                      child: Text(_visit.isEmpty ? '本机' : _visit,
                          style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
                    ),
                  ),
                  if (widget.title.isNotEmpty) ...[
                    const SizedBox(width: 10),
                    Icon(Icons.chevron_right, size: 16, color: s.outline),
                    const SizedBox(width: 6),
                    Text(widget.title,
                        style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: s.onSurface)),
                  ],
                  const SizedBox(width: 12),
                  Expanded(
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final e in _endpoints)
                          _chip(e['平台'].toString(), e['号'].toString(), e['端口'].toString()),
                      ],
                    ),
                  ),
                  if (narrow)
                    IconButton(
                      onPressed: () => showDialog<void>(
                          context: context, builder: (c) => LookDialog(look: widget.look)),
                      icon: const Icon(Icons.palette_outlined),
                      tooltip: '外观',
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _chip(String platform, String uin, String port) {
    final s = Theme.of(context).colorScheme;
    return Pill(
      background: s.primaryContainer.withValues(alpha: 0.55),
      padding: const EdgeInsets.fromLTRB(6, 3, 8, 3),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: s.primary, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          Text('$platform · $uin${port.isNotEmpty ? ' | $port' : ''}',
              style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w500,
                  color: s.onPrimaryContainer,
                  fontFeatures: const [FontFeature.tabularFigures()])),
        ],
      ),
    );
  }
}

/// 外观弹层：动效两档 / 莫奈取色 / 预设种子 / 自定义换色。
class LookDialog extends StatefulWidget {
  const LookDialog({super.key, required this.look});
  final Look look;

  @override
  State<LookDialog> createState() => _LookDialogState();
}

class _LookDialogState extends State<LookDialog> {
  final _hex = TextEditingController();

  static const presets = [
    ('莫奈紫', '6750A4'),
    ('海蓝', '0B57D0'),
    ('青碧', '00696D'),
    ('松绿', '386A20'),
    ('沙金', '7A5900'),
    ('暖橙', 'A8580A'),
    ('朱红', 'B3261E'),
    ('藕荷', '7D5260'),
  ];

  @override
  void dispose() {
    _hex.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final look = widget.look;
    // 键盘弹出防遮挡：内容可滚 + 底部让出 viewInsets（手机浏览器软键盘会盖输入框）
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: AlertDialog(
      title: const Text('外观'),
      content: SizedBox(
        width: 460,
        child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // 老面板 .lookrow 那一套：一行一个「标签 + 控件 + 尾注」，标签列固定 84 ——
            // 中文标签长短不一也不会把右边控件推得左右乱跳（规格 §6）。
            _lookRow(
              '动效档位',
              Seg<MotionTier>(
                segments: [
                  for (final v in MotionTier.values)
                    ButtonSegment(value: v, label: Text(v.label)),
                ],
                selected: {look.motion},
                onSelectionChanged: (s) {
                  look.setMotion(s.first);
                  setState(() {});
                },
              ),
              end: '系统减弱动效时自动降为无动画',
            ),
            _lookRow(
              '莫奈取色',
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Switch(
                    value: look.monetOn,
                    onChanged: (v) {
                      look.setMonet(v);
                      setState(() {});
                    },
                  ),
                  const SizedBox(width: 8),
                  Text(look.monetOn ? '开' : '关',
                      style: const TextStyle(fontSize: 13)),
                ],
              ),
              end: look.stateText,
            ),
            _lookRow(
              '预设种子',
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final (name, hex) in presets)
                    Pill(
                      padding: const EdgeInsets.fromLTRB(6, 5, 12, 5),
                      onTap: () {
                        look.setSeed(hex);
                        setState(() {});
                      },
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          CircleAvatar(
                              backgroundColor:
                                  Color(0xFF000000 | int.parse(hex, radix: 16)),
                              radius: 7),
                          const SizedBox(width: 8),
                          Text(name, style: const TextStyle(fontSize: 13)),
                        ],
                      ),
                    ),
                ],
              ),
            ),
            _lookRow(
              '自定义色',
              SizedBox(
                width: 148,
                child: TextField(
                  controller: _hex,
                  decoration: const InputDecoration(
                    labelText: '十六进制',
                    hintText: '6750A4',
                  ),
                ),
              ),
              end: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  OutlinedButton(
                    onPressed: () {
                      final v = _hex.text.trim();
                      if (!RegExp(r'^#?[0-9a-fA-F]{6}\$').hasMatch(v)) {
                        ScaffoldMessenger.of(context).showSnackBar(
                            const SnackBar(content: Text('写 6 位十六进制，比如 6750A4')));
                        return;
                      }
                      look.setSeed(v);
                      setState(() {});
                    },
                    child: const Text('用这个色'),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton(
                    onPressed: () {
                      look.resetSeed();
                      setState(() {});
                    },
                    child: const Text('恢复默认'),
                  ),
                ],
              ),
            ),

          ],
        ),
        ),
      ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('完成'),
        ),
      ],
      ),
    );
  }

  /// 一行「标签 + 控件 + 尾注」：标签列固定 84，控件跟着走，尾注靠右不换行。
  ///
  /// 跟老面板 .lookrow 同一排法。以前用 Row+Expanded，控件一挤就把标签
  /// 压成两行、整行高矮不齐，看着就是错位。
  Widget _lookRow(String label, Widget child, {Object? end}) {
    // end 收字符串最省事：三段里只有右尾注用到，写成一行提示时直接传文本
    final Widget? tail = end == null
        ? null
        : (end is Widget ? end : Text(end.toString()));
    final s = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          SizedBox(
            width: 84,
            child: Text(label,
                style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w500,
                    height: 1.4,
                    color: s.onSurfaceVariant)),
          ),
          const SizedBox(width: 14),
          // 控件列一律顶左对齐：不管控件多宽（胶囊栏自适应 / 开关 / 输入框），
          // 左边缘都钉在同一竖线上，不因控件宽度不同而参差错位。
          Expanded(
            child: Align(alignment: Alignment.centerLeft, child: child),
          ),
          if (tail != null) ...[
            const SizedBox(width: 14),
            DefaultTextStyle(
              style: TextStyle(fontSize: 13, height: 1.4, color: s.onSurfaceVariant),
              child: tail,
            ),
          ],
        ],
      ),
    );
  }
}
