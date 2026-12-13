#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""222 动作全量真机测试（安全版）。
    高危/破坏性动作：只用「测试群 323652497」或「拼多多互助」，绝不碰 78物业等真实群。
    退群/解散/踢人/删好友/登出：默认只测到「能到发包前」，不发真包。
"""
import socket, json, time, sys, os, re, glob

服务 = ('127.0.0.1', 3000)
测试群 = 323652497          # 专门的测试群，高危动作只碰它
牺牲群 = 1108659330         # AAA拼多多互助（可牺牲，退群类可测）
我 = 1508472365
主人 = 2135498758
成员 = 212764485

# 高危动作黑名单：绝不真执行（只验到参数校验，缺参数就返回，不发真包）
高危黑名单 = {
    'set_group_leave',      # 退群/解散 —— 绝不真执行
    'set_group_kick',       # 踢人
    'delete_friend',        # 删好友
    'logout',               # 登出
    'set_group_whole_ban',  # 全员禁言
    'delete_group_file', 'delete_group_file_folder', 'delete_flash_file',
    'delete_group_notice', 'set_group_leave',
}

def 调(动作, 参数, 等=6):
    try:
        s = socket.create_connection(服务, timeout=12)
        s.sendall((json.dumps({'action':动作,'params':参数}, ensure_ascii=False)+'\n').encode())
        time.sleep(等); s.settimeout(3)
        r = s.recv(1048576).decode()
        j = json.loads(r)
        st = j.get('status')
        return ('OK' if st=='ok' else ('FAIL:'+(j.get('message') or '')[:60])) if isinstance(j,dict) else r[:60]
    except Exception as e:
        return 'ERR:%s' % str(e)[:50]

动作们 = []
for f in sorted(glob.glob('动作库/*.py')):
    src = open(f, encoding='utf-8').read()
    m = re.search(r'动作表\s*=\s*\{(.*?)\n\}', src, re.S)
    if not m: continue
    模块 = os.path.basename(f)[:-3]
    for k in re.findall(r'[\"\']([a-z_]+)[\"\']\s*:', m.group(1)):
        动作们.append((模块, k))

def 参数(a):
    G = {'group_id': 测试群}          # 群类一律用测试群
    GU = {'group_id': 测试群, 'user_id': 成员}
    M = {'message_id': 1}
    if a in ('send_group_msg','send_group_notice'):
        return {'group_id': 测试群, 'message': '全量测试-勿理'}
    if a == 'send_group_sign':
        return {'group_id': 测试群}
    if a in ('send_private_msg','send_msg'):
        return {'user_id': 主人, 'message': '全量测试-勿理'}
    if a in ('send_like','friend_poke'):
        return {'user_id': 主人}
    if a == 'group_poke':
        return {'group_id': 测试群, 'user_id': 成员}
    if a.startswith('set_group') or a in ('set_essence_msg','delete_essence_msg'):
        return dict(GU, enable=False, duration=0, **{'card':'','name':'','title':'','remark':''})
    if a.startswith('get_group') or a.startswith('oidb_fetch_group') or (a.startswith('q_') and 'group' in a):
        return G
    if a in ('get_msg','get_msg_cache','mark_msg_as_read','get_forward_msg','set_msg_emoji_like','fetch_emoji_like','get_emoji_likes','get_msg_emoji_likes'):
        return M
    if 'friend' in a or 'stranger' in a or 'profile' in a:
        return {'user_id': 主人}
    return {}

结果 = []
print('开始全量测试 %d 个动作（安全版，高危动作跳过真执行）…' % len(动作们), flush=True)
_f = open('/tmp/全量测试结果.txt','w',encoding='utf-8')
for 模块, a in 动作们:
    if a in 高危黑名单:
        r = 'SKIP(高危-不真执行)'
    else:
        p = 参数(a)
        r = 调(a, p)
    结果.append((模块, a, r))
    _f.write('%s\t%s\t%s\n' % (模块,a,r)); _f.flush()
    print('%-14s %-36s %s' % (模块, a, r), flush=True)
_f.close()

ok = sum(1 for _,_,r in 结果 if r=='OK')
skip = sum(1 for _,_,r in 结果 if r.startswith('SKIP'))
fail = sum(1 for _,_,r in 结果 if r.startswith('FAIL'))
err = sum(1 for _,_,r in 结果 if r.startswith('ERR'))
print('\n==== 汇总: OK=%d SKIP高危=%d FAIL=%d ERR=%d 共%d ====' % (ok, skip, fail, err, len(结果)), flush=True)
print('结果已存 /tmp/全量测试结果.txt', flush=True)
