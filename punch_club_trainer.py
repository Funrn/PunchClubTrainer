# -*- coding: utf-8 -*-
"""
Punch Club 修改器（v1.1.32，32 位 Unity Mono，外部内存读写）
功能：
  1. 金币（_money）数值自定义
  2. 力量（_str）/ 耐力（_stm）/ 敏捷（_agl）数值自定义
  3. 三项属性锁定：防止每日结束时的属性衰减；正常训练带来的增长会自动跟随，不会压制
不注入 DLL、不修改任何游戏文件；关闭本窗口即停止全部操作。
"""
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import pcmem

GAME_FOLDER = 'Punch Club'          # Steam 库下 steamapps\common\Punch Club
GAME_EXE_NAME = 'Punch Club.exe'

TITLE = 'Punch Club 修改器  (v1.1.32 · 32 位)'


def _steam_libraries():
    """从注册表与 libraryfolders.vdf 收集 Steam 库目录（找不到就返回已知的默认目录）"""
    roots = []
    try:
        import winreg
        for hive, sub in (
                (winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam'),
                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam'),
                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Valve\Steam')):
            try:
                with winreg.OpenKey(hive, sub) as k:
                    for name in ('SteamPath', 'InstallPath'):
                        try:
                            p, _t = winreg.QueryValueEx(k, name)
                            if p:
                                roots.append(os.path.normpath(str(p)))
                        except OSError:
                            pass
            except OSError:
                pass
    except Exception:
        pass
    libs = set(roots)
    for root in roots:
        vdf = os.path.join(root, 'steamapps', 'libraryfolders.vdf')
        try:
            with open(vdf, 'r', encoding='utf-8', errors='ignore') as f:
                txt = f.read()
        except OSError:
            continue
        # 新版: "path"  "D:\\SteamLibrary"   旧版: "1"  "D:\\SteamLibrary"
        for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
            libs.add(m.group(1).replace('\\\\', '\\'))
        for m in re.finditer(r'^\s*"\d+"\s+"([A-Za-z]:[^"]+)"', txt, re.M):
            libs.add(m.group(1).replace('\\\\', '\\'))
    return libs


def find_game_exe():
    """自动寻找 Punch Club.exe：先查 Steam 库，再查各个盘的常见 Steam 目录；找不到返回 None"""
    cands = []
    for lib in sorted(_steam_libraries()):
        cands.append(os.path.join(lib, 'steamapps', 'common', GAME_FOLDER, GAME_EXE_NAME))
    for drive in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
        for sub in (r'SteamLibrary\steamapps\common', r'Steam\steamapps\common',
                    r'Games\Steam\steamapps\common', r'Games\SteamLibrary\steamapps\common',
                    r'Program Files (x86)\Steam\steamapps\common', r'Program Files\Steam\steamapps\common',
                    r'Games', r''):
            cands.append(os.path.join(drive + ':\\', sub, GAME_FOLDER, GAME_EXE_NAME))
    seen = set()
    for c in cands:
        c = os.path.normpath(c)
        if c in seen:
            continue
        seen.add(c)
        try:
            if os.path.isfile(c):
                return c
        except OSError:
            pass
    return None
POLL_MS = 180
ATTRS = (('_str', '力量'), ('_stm', '耐力'), ('_agl', '敏捷'))


def _fmt(v):
    """浮点显示：接近整数则显示整数"""
    try:
        if abs(v - round(v)) < 0.01:
            return str(int(round(v)))
        return ('%.2f' % v)
    except Exception:
        return str(v)


def _parse(text):
    t = text.strip().replace(',', '').replace('，', '')
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    if v != v or v in (float('inf'), float('-inf')):
        return None
    return v


class TrainerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.resizable(False, False)
        try:
            self.tk.call('tk', 'scaling', 1.25)
        except Exception:
            pass

        self.mem = None            # PunchClubMemory
        self.connected = False
        self.connecting = False
        self.lock_on = False
        self.lock_targets = {}     # '_str' -> float
        self.lock_fix_count = 0
        self.lock_follow_count = 0
        self.fail_streak = 0
        self._last_vals = {}
        self._ui_dirty = False
        self._alive = True

        self.q = queue.Queue()
        self._vars = {}
        self._cur_labels = {}

        self._build_ui()
        self.protocol('WM_DELETE_WINDOW', self._on_close)
        self.after(100, self._poll_queue)
        self.after(POLL_MS, self._tick)
        # 启动时静默检查一次游戏是否在运行（不抢焦点）
        threading.Thread(target=self._auto_connect, daemon=True).start()

    # ------------------------------------------------------------ UI
    def _build_ui(self):
        ui = tkfont.nametofont('TkDefaultFont')
        try:
            fam = 'Microsoft YaHei UI'
            if fam in tkfont.families():
                ui.configure(family=fam, size=10)
        except Exception:
            pass

        pad = dict(padx=12, pady=6)
        root = ttk.Frame(self, padding=12)
        root.pack(fill='both', expand=True)

        # 顶部状态栏
        top = ttk.Frame(root)
        top.pack(fill='x')
        self.lbl_status = ttk.Label(top, text='未连接', foreground='#b00', font=('', 11, 'bold'))
        self.lbl_status.pack(side='left')
        self.btn_disconnect = ttk.Button(top, text='断开', width=8, command=self._on_disconnect, state='disabled')
        self.btn_disconnect.pack(side='right', padx=(6, 0))
        self.btn_connect = ttk.Button(top, text='连接游戏', width=10, command=self._on_connect)
        self.btn_connect.pack(side='right')
        self.btn_start = ttk.Button(top, text='启动游戏', width=10, command=self._on_start_game)
        self.btn_start.pack(side='right', padx=(0, 6))

        ttk.Separator(root).pack(fill='x', pady=(8, 4))

        # ---------------- 金币
        g1 = ttk.LabelFrame(root, text='金币', padding=8)
        g1.pack(fill='x', pady=4)
        self._cur_labels['_money'] = ttk.Label(g1, text='当前：—', width=16)
        self._cur_labels['_money'].grid(row=0, column=0, sticky='w')
        ttk.Label(g1, text='新数值').grid(row=0, column=1, padx=(10, 4))
        v = tk.StringVar()
        self._vars['_money'] = v
        e = ttk.Entry(g1, textvariable=v, width=14, justify='right')
        e.grid(row=0, column=2)
        e.bind('<Return>', lambda ev: self._on_write('_money', '金币'))
        b = ttk.Button(g1, text='写入', width=8, command=lambda: self._on_write('_money', '金币'))
        b.grid(row=0, column=3, padx=(8, 0))
        self._write_widgets = getattr(self, '_write_widgets', [])
        self._write_widgets += [e, b]

        # ---------------- 三项属性
        g2 = ttk.LabelFrame(root, text='属性（原始数值，游戏面板上的等级由它换算而来）', padding=8)
        g2.pack(fill='x', pady=4)
        for i, (key, name) in enumerate(ATTRS):
            lab = ttk.Label(g2, text='%s（%s）' % (name, key), width=14)
            lab.grid(row=i, column=0, sticky='w', pady=3)
            self._cur_labels[key] = ttk.Label(g2, text='—', width=10, justify='right')
            self._cur_labels[key].grid(row=i, column=1, sticky='w')
            ttk.Label(g2, text='新数值').grid(row=i, column=2, padx=(10, 4))
            v = tk.StringVar()
            self._vars[key] = v
            e = ttk.Entry(g2, textvariable=v, width=14, justify='right')
            e.grid(row=i, column=3)
            e.bind('<Return>', lambda ev, k=key, n=name: self._on_write(k, n))
            b = ttk.Button(g2, text='写入', width=8, command=lambda k=key, n=name: self._on_write(k, n))
            b.grid(row=i, column=4, padx=(8, 0))
            self._write_widgets += [e, b]
        ttk.Label(g2, text='数值范围建议 1 ~ 999999；改得过大时游戏面板显示可能异常。',
                  foreground='#666').grid(row=len(ATTRS), column=0, columnspan=5, sticky='w', pady=(6, 0))

        # ---------------- 锁定
        g3 = ttk.LabelFrame(root, text='属性锁定', padding=8)
        g3.pack(fill='x', pady=4)
        self.var_lock = tk.BooleanVar(value=False)
        self.chk_lock = ttk.Checkbutton(g3, text='锁定力量 / 耐力 / 敏捷，抵消每日结束时的属性衰减',
                                        variable=self.var_lock, command=self._on_toggle_lock)
        self.chk_lock.pack(anchor='w')
        self.lbl_lock = ttk.Label(g3, text='锁定目标：未开启', foreground='#0066aa')
        self.lbl_lock.pack(anchor='w', pady=(4, 0))
        ttk.Label(g3, text='说明：开启时把当时的三项数值记为“锁定目标”。每日结算导致数值下降时会被立刻写回目标值；\n'
                           '训练让数值上升时目标会跟着提高，不会压制正常成长。', foreground='#666',
                  justify='left').pack(anchor='w', pady=(4, 0))

        # ---------------- 日志
        g4 = ttk.LabelFrame(root, text='日志', padding=6)
        g4.pack(fill='both', expand=True, pady=4)
        self.txt = tk.Text(g4, width=74, height=9, state='disabled', wrap='word',
                           background='#fafafa', relief='flat')
        sb = ttk.Scrollbar(g4, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')

        self.lbl_tip = ttk.Label(root, text='提示：写入后游戏内 HUD 不会立刻刷新，在游戏里做任意操作（切换界面 / 坐车 / 战斗结束等）后显示才会更新。',
                                 foreground='#a05a00', wraplength=560, justify='left')
        self.lbl_tip.pack(fill='x', pady=(2, 0))

        self._set_enabled(False)

    def _log(self, msg, ts=True):
        t = time.strftime('%H:%M:%S ') if ts else ''
        self.txt.configure(state='normal')
        self.txt.insert('end', t + msg + '\n')
        self.txt.see('end')
        self.txt.configure(state='disabled')

    def _set_enabled(self, on):
        state = 'normal' if on else 'disabled'
        for w in self._write_widgets:
            try:
                w.configure(state=state)
            except Exception:
                pass
        try:
            self.chk_lock.configure(state=state)
        except Exception:
            pass
        if not on:
            self.var_lock.set(False)
            self.lock_on = False

    def _set_status(self, text, color):
        self.lbl_status.configure(text=text, foreground=color)

    # ------------------------------------------------------------ 连接
    def _auto_connect(self):
        # 只检测，不弹窗打扰
        try:
            pids = pcmem.find_game_pids()
        except Exception:
            pids = []
        if pids:
            self.q.put(('auto', None))
        else:
            self.q.put(('nopid', None))

    def _on_connect(self):
        if self.connecting or self.connected:
            return
        self._start_connect(auto=False)

    def _start_connect(self, auto=False):
        pids = pcmem.find_game_pids()
        if not pids:
            self._log('未检测到 Punch Club 进程。请先启动游戏并进入存档（主菜单没有角色数据）。')
            self._set_status('未找到游戏', '#b00')
            return
        if self.connecting:
            return
        self.connecting = True
        self.btn_connect.configure(state='disabled')
        self._set_status('正在扫描内存…', '#a05a00')
        if not auto:
            self._log('开始连接（PID %d），首次扫描约需 5~10 秒…' % pids[0])

        def work():
            mem = None
            try:
                mem = pcmem.PunchClubMemory(pids[0])
                mem.connect(log=lambda s: self.q.put(('log', s)))
                self.q.put(('connected', mem))
            except Exception as ex:
                if mem is not None:
                    try:
                        mem.close()
                    except Exception:
                        pass
                self.q.put(('connect_failed', str(ex)))
        threading.Thread(target=work, daemon=True).start()

    def _on_start_game(self):
        if pcmem.find_game_pids():
            self._log('游戏已经在运行了。')
            return
        exe = find_game_exe()
        if not exe:
            self._log('没有自动找到 Punch Club.exe，请手动选择游戏程序（Punch Club.exe）。')
            try:
                picked = filedialog.askopenfilename(
                    parent=self, title='请选择 Punch Club.exe',
                    filetypes=[('Punch Club', 'Punch Club.exe'), ('可执行文件', '*.exe')])
            except Exception:
                picked = ''
            if picked and os.path.isfile(picked):
                exe = picked
        if not exe:
            self._log('已取消启动（没有选择有效的游戏程序）。也可以直接从 Steam 启动游戏。')
            return
        try:
            subprocess.Popen([exe], cwd=os.path.dirname(exe))
            self._log('已启动游戏：%s' % exe)
            self._log('请等游戏进入存档后点“连接游戏”。')
            self._set_status('游戏启动中…进入存档后点“连接游戏”', '#a05a00')
        except Exception as ex:
            self._log('启动游戏失败：%s' % ex)

    def _on_disconnect(self):
        if self.mem is not None:
            try:
                self.mem.close()
            except Exception:
                pass
        self.mem = None
        self.connected = False
        self.fail_streak = 0
        self._set_enabled(False)
        self.btn_disconnect.configure(state='disabled')
        self.btn_connect.configure(state='normal')
        self._set_status('已断开', '#b00')
        self.lbl_lock.configure(text='锁定目标：未开启')
        self._log('已断开连接。')

    def _on_connected(self, mem):
        self.connecting = False
        self.mem = mem
        self.connected = True
        self.fail_streak = 0
        self._set_enabled(True)
        self.btn_disconnect.configure(state='normal')
        self.btn_connect.configure(state='normal')
        self._set_status('已连接  (PID %d)' % mem.pm.pid, '#080')
        self._log('连接成功。可在上方输入新数值后点“写入”。')
        self.lock_targets = {}
        vals = mem.refresh()
        if vals:
            self._last_vals = vals
            self._apply_vals(vals)
        # 自动连接时不弹窗；手动连接也只用日志提示
        # 启动游戏按钮：若进程消失给出提示

    # ------------------------------------------------------------ 轮询
    def _poll_queue(self):
        if not self._alive:
            return
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == 'log':
                    self._log(data, ts=False)
                elif kind == 'auto' or kind == 'nopid':
                    if kind == 'auto' and not self.connected and not self.connecting:
                        self._log('检测到 Punch Club 已在运行，自动连接中…')
                        self._start_connect(auto=True)
                    elif kind == 'nopid':
                        self._set_status('未连接（游戏未运行）', '#b00')
                elif kind == 'connected':
                    self._on_connected(data)
                elif kind == 'connect_failed':
                    self.connecting = False
                    self.btn_connect.configure(state='normal')
                    self._set_status('连接失败', '#b00')
                    self._log('连接失败：' + str(data))
        except queue.Empty:
            pass
        self.after(120, self._poll_queue)

    def _tick(self):
        if not self._alive:
            return
        if self.connected and self.mem is not None:
            vals = None
            try:
                vals = self.mem.refresh()
            except Exception as ex:
                self.mem.last_error = str(ex)
            if vals is None:
                self.fail_streak += 1
                if self.fail_streak >= 8:
                    self._log('与游戏的连接已失效（可能在游戏里读档、回到主菜单或退出了游戏）。请点“连接游戏”重新扫描。')
                    self._set_enabled(False)
                    self.connected = False
                    self.fail_streak = 0
                    self.btn_disconnect.configure(state='disabled')
                    self.btn_connect.configure(state='normal')
                    self._set_status('连接已断开，请重新连接', '#b00')
                    self.lbl_lock.configure(text='锁定目标：未开启（连接断开）')
            else:
                self.fail_streak = 0
                self._last_vals = vals
                if self.lock_on:
                    self._apply_lock(vals)
                self._apply_vals(vals)
        self.after(POLL_MS, self._tick)

    def _apply_vals(self, vals):
        m = vals.get('_money')
        if m is not None:
            self._cur_labels['_money'].configure(text='当前：%s' % _fmt(m))
        for key, _name in ATTRS:
            v = vals.get(key)
            if v is not None:
                self._cur_labels[key].configure(text=_fmt(v))

    def _apply_lock(self, vals):
        if not self.lock_targets:
            return
        for key, _name in ATTRS:
            cur = vals.get(key)
            if cur is None:
                continue
            tgt = self.lock_targets.get(key)
            if tgt is None:
                continue
            if cur < tgt - 0.25:
                # 数值下降（每日衰减）→ 写回目标
                if self.mem.write(key, tgt):
                    self.lock_fix_count += 1
            elif cur > tgt + 0.25:
                # 数值上升（训练增长）→ 目标跟随
                self.lock_targets[key] = float(cur)
                self.lock_follow_count += 1
        self.lbl_lock.configure(
            text='锁定目标：力量 %s   耐力 %s   敏捷 %s    （已抵消衰减 %d 次，跟随成长 %d 次）'
                 % (_fmt(self.lock_targets.get('_str', 0)), _fmt(self.lock_targets.get('_stm', 0)),
                    _fmt(self.lock_targets.get('_agl', 0)), self.lock_fix_count, self.lock_follow_count))

    # ------------------------------------------------------------ 操作
    def _on_toggle_lock(self):
        if self.var_lock.get():
            if not self.connected or not self._last_vals:
                self.var_lock.set(False)
                return
            self.lock_targets = {k: float(self._last_vals[k]) for k, _n in ATTRS if k in self._last_vals}
            self.lock_on = True
            self.lock_fix_count = 0
            self.lock_follow_count = 0
            self.lbl_lock.configure(
                text='锁定目标：力量 %s   耐力 %s   敏捷 %s    （已抵消衰减 0 次，跟随成长 0 次）'
                     % (_fmt(self.lock_targets.get('_str', 0)), _fmt(self.lock_targets.get('_stm', 0)),
                        _fmt(self.lock_targets.get('_agl', 0))))
            self._log('已开启属性锁定。')
        else:
            self.lock_on = False
            self.lbl_lock.configure(text='锁定目标：未开启')
            self._log('已关闭属性锁定。')

    def _on_write(self, key, name):
        if not self.connected or self.mem is None:
            return
        raw = self._vars[key].get()
        val = _parse(raw)
        if val is None:
            messagebox.showwarning('输入有误', '请输入数字。', parent=self)
            return
        if key == '_money':
            if val < 0:
                messagebox.showwarning('输入有误', '金币不能为负数。', parent=self)
                return
            if val > 99999999:
                messagebox.showwarning('输入有误', '金币过大（上限 99999999）。', parent=self)
                return
        else:
            if val < 0:
                messagebox.showwarning('输入有误', '属性不能为负数。', parent=self)
                return
            if val > 9999999:
                messagebox.showwarning('输入有误', '属性过大（上限 9999999）。', parent=self)
                return
        ok = self.mem.write(key, val)
        if ok:
            self._log('已写入 %s ← %s' % (name, _fmt(val)))
            if self.lock_on and key in self.lock_targets:
                self.lock_targets[key] = float(val)
                self._log('   %s 的锁定目标已同步为 %s' % (name, _fmt(val)))
            self._vars[key].set('')
        else:
            self._log('写入 %s 失败：%s' % (name, getattr(self.mem, 'last_error', '') or '未知错误'))

    def _on_close(self):
        self._alive = False
        try:
            if self.mem is not None:
                self.mem.close()
        except Exception:
            pass
        self.destroy()


def main():
    app = TrainerApp()
    app.mainloop()


if __name__ == '__main__':
    main()