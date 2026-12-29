#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发行包布局自检 —— 对照 source/runtime/target.py 的目标矩阵，查每个目标的原生产物是否齐。

用法：python3 check_release_layout.py [--json]
对齐 NotRainMeow 的 tools/check-release-layout.mjs：
    目标矩阵有一份事实源，产物按 <目标>/ 分目录随包带齐，缺哪个直接报出来，
    不假装「跨平台可用」。退出码 0=全齐，1=有缺口（但本机当前目标必须齐）。
"""

import json
import os
import sys

import target as 目标契约


def 检查():
    报告 = {"当前目标": 目标契约.当前目标(), "目标矩阵": list(目标契约.目标矩阵), "目标": {}}
    for 标 in 目标契约.目标矩阵:
        载荷 = 目标契约.载荷路径(标)
        注入器 = 目标契约.注入器路径(标)
        报告["目标"][标] = {
            "载荷": os.path.basename(载荷),
            "载荷齐": os.path.isfile(载荷),
            "注入器": os.path.basename(注入器),
            "注入器齐": os.path.isfile(注入器),
            "targets.json": os.path.isfile(os.path.join(目标契约.产物目录(标), "targets.json")),
        }
    return 报告


def main():
    报告 = 检查()
    if "--json" in sys.argv:
        print(json.dumps(报告, ensure_ascii=False, indent=2))
    else:
        print("当前目标：%s" % 报告["当前目标"])
        for 标, 项 in 报告["目标"].items():
            状 = ("齐" if 项["载荷齐"] and 项["注入器齐"] else "缺成品")
            print("  %-14s %s | 载荷 %s(%s) | 注入器 %s(%s) | targets.json %s"
                  % (标, 状, 项["载荷"], "有" if 项["载荷齐"] else "无",
                     项["注入器"], "有" if 项["注入器齐"] else "无",
                     "有" if 项["targets.json"] else "无"))
    当前 = 报告["目标"].get(报告["当前目标"], {})
    if not (当前.get("载荷齐") and 当前.get("注入器齐")):
        print("当前目标成品不齐，无法运行！", file=sys.stderr)
        return 1
    缺 = [标 for 标, 项 in 报告["目标"].items()
          if not (项["载荷齐"] and 项["注入器齐"])]
    if 缺:
        print("其余目标待在对应平台现场编译/放入：%s" % "、".join(缺), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
