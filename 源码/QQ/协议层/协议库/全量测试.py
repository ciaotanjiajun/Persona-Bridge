#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""222 动作全量真机测试。破坏性动作用无害参数验通道，真发消息到 78物业/私聊主人。"""
import socket, json, time, sys, os, re, glob

服务 = ('127.0.0.1', 3000)
群 = 764364674
我 = 1508472365
主人 = 2135498758
# 真实群成员(从群成员列表拿的南宸)
成员 = 212764485

def 调(动作, 参数, 等=6):
    try:
        s = socket.create_connection(服务, timeout=12)
        s.sendall((json.dumps({'action':动作,'params':参数}, ensure_ascii=False)+'\n').encode())
        time.sleep(等); s.settimeout(3)
        r = s.recv(65536).decode()
        j = json.loads(r)
        st = j.get('status')
        return ('OK' if st=='ok' else ('FAIL:'+(j.get('message') or '')[:60])) if isinstance(j,dict) else r[:60]
    except Exception as e:
        return 'ERR:%s' % str(e)[:50]

# 收集全部动作
动作们 = []
for f in sorted(glob.glob('动作库/*.py')):
    src = open(f, encoding='utf-8').read()
    m = re.search(r'动作表\s*=\s*\{(.*?)\n\}', src, re.S)
    if not m: continue
    模块 = os.path.basename(f)[:-3]
    for k in re.findall(r'[\"\']([a-z_]+)[\"\']\s*:', m.group(1)):
        动作们.append((模块, k))

# 每个动作的测试参数(破坏性用无害值，要真实数据用真实值)
def 参数(a):
    G = {'group_id': 群}
    U = {'user_id': 成员}
    GU = {'group_id': 群, 'user_id': 成员}
    M = {'message_id': 1}
    if a in ('send_group_msg','send_group_sign','send_group_notice','send_group_sign'):
        return {'group_id': 群, 'message': '全量测试-勿理'} if a in ('send_group_msg','send_group_notice') else {'group_id': 群}
    if a in ('send_private_msg','send_msg','send_like','friend_poke'):
        return {'user_id': 主人, 'message': '全量测试-勿理'} if a in ('send_private_msg','send_msg') else {'user_id': 主人}
    if a in ('group_poke',):
        return {'group_id': 群, 'user_id': 成员}
    if a.startswith('set_group') or a in ('set_essence_msg','delete_essence_msg'):
        return dict(GU, enable=False, duration=0, **{'card':'','name':'','title':'','remark':''})
    if a.startswith('get_group') or a.startswith('oidb_fetch_group') or a.startswith('q_') and 'group' in a:
        return G
    if a in ('get_msg','get_msg_cache','mark_msg_as_read','get_forward_msg','set_msg_emoji_like','fetch_emoji_like','get_emoji_likes','get_msg_emoji_likes'):
        return M
    if 'friend' in a or 'stranger' in a or 'profile' in a:
        return {'user_id': 主人}
    if 'sticker' in a or 'face' in a or 'emoji' in a:
        return {}
    return {}

结果 = []
print('开始全量测试 %d 个动作…' % len(动作们), flush=True)
_f = open('/tmp/全量测试结果.txt','w',encoding='utf-8')
for 模块, a in 动作们:
    p = 参数(a)
    r = 调(a, p)
    结果.append((模块, a, r))
    _f.write('%s\t%s\t%s\n' % (模块,a,r)); _f.flush()
    标 = 'OK' if r=='OK' else ('通道' if r.startswith('FAIL') else 'ERR')
    print('%-14s %-36s %s' % (模块, a, r), flush=True)
_f.close()

ok = sum(1 for _,_,r in 结果 if r=='OK')
通 = sum(1 for _,_,r in 结果 if r.startswith('FAIL'))
err = sum(1 for _,_,r in 结果 if r.startswith('ERR'))
print('\n==== 汇总: OK=%d  FAIL(通道/QQ拒)=%d  ERR(报错)=%d  共%d ====' % (ok, 通, err, len(结果)), flush=True)

# 落盘
with open('/tmp/全量测试结果.txt','w',encoding='utf-8') as f:
    for 模块,a,r in 结果:
        f.write('%s\t%s\t%s\n' % (模块,a,r))
print('结果已存 /tmp/全量测试结果.txt', flush=True)
