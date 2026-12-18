# -*- coding: utf-8 -*-
"""
Punch Club 内存读写引擎（32 位 Unity Mono，外部只读/写入，不注入、不改游戏文件）

逆向结论（版本 v1.1.32）：
  MainGame.save (GameSave)
      └─ ch : CharacterPlayer            (偏移 +0x08)
             ├─ inventory ...
             └─ _char_res : GameRes        (偏移 +0x18，即 +24)
                    ├─ _res_type : List<string>  (+0x08)
                    └─ _res_v    : List<float>   (+0x0C)

  List<T> 布局: [vtable][monitor][_items][_size][_version]   (32 位)
  Array   布局: [vtable][monitor][bounds=0][length][elements...]
  string  布局: [vtable][monitor][length][utf-16 chars...]

  _char_res 在每次 AddCharRes/SubCharRes 后会被替换成新对象（operator+ 返回 Clone），
  但 CharacterPlayer._char_res 这个字段地址不变，所以修改器锚定的是「字段地址」。
"""
import ctypes
import ctypes.wintypes as wt
import struct

# ------------------------------------------------------------------ Win32
k32 = ctypes.WinDLL('kernel32', use_last_error=True)

PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
PROCESS_QUERY_INFORMATION = 0x0400

MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
PAGE_NOACCESS = 0x01
READABLE_PROTECT = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ('BaseAddress', ctypes.c_void_p),
        ('AllocationBase', ctypes.c_void_p),
        ('AllocationProtect', wt.DWORD),
        ('PartitionId', wt.WORD),
        ('RegionSize', ctypes.c_size_t),
        ('State', wt.DWORD),
        ('Protect', wt.DWORD),
        ('Type', wt.DWORD),
    ]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ('dwSize', wt.DWORD),
        ('cntUsage', wt.DWORD),
        ('th32ProcessID', wt.DWORD),
        ('th32DefaultHeapID', ctypes.c_void_p),
        ('th32ModuleID', wt.DWORD),
        ('cntThreads', wt.DWORD),
        ('th32ParentProcessID', wt.DWORD),
        ('pcPriClassBase', ctypes.c_long),
        ('dwFlags', wt.DWORD),
        ('szExeFile', wt.WCHAR * 260),
    ]


k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.Process32FirstW.restype = wt.BOOL
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.restype = wt.BOOL
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION), ctypes.c_size_t]
k32.ReadProcessMemory.restype = wt.BOOL
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.restype = wt.BOOL
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.CloseHandle.restype = wt.BOOL
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.IsWow64Process.restype = wt.BOOL
k32.IsWow64Process.argtypes = [wt.HANDLE, ctypes.POINTER(wt.BOOL)]

try:  # numpy 只用来加速连接时的全内存扫描，没有也能跑
    import numpy as _np
except Exception:  # pragma: no cover
    _np = None


# ------------------------------------------------------------------ 进程
def find_game_pids(exe_names=('Punch Club.exe', 'PunchClub.exe')):
    """返回所有 Punch Club 进程 pid"""
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE or not snap:
        return []
    pids = []
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            if pe.szExeFile.lower() in [n.lower() for n in exe_names]:
                pids.append(int(pe.th32ProcessID))
            ok = k32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        k32.CloseHandle(snap)
    return pids


class MemoryError_(Exception):
    pass


class ProcessMemory:
    def __init__(self, pid):
        self.pid = int(pid)
        self.h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION | PROCESS_QUERY_INFORMATION,
                                 False, self.pid)
        if not self.h:
            raise MemoryError_('OpenProcess 失败，错误码 %d（请尝试以管理员身份运行修改器）' % ctypes.get_last_error())
        self._alive = True

    def close(self):
        if self._alive and self.h:
            k32.CloseHandle(self.h)
        self._alive = False
        self.h = None

    # ---------------- 基本读写
    def read(self, addr, size):
        """读取失败返回 None"""
        if not self._alive or addr is None or addr <= 0 or size <= 0:
            return None
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t(0)
        ok = k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got))
        if not ok or got.value != size:
            return None
        return buf.raw

    def write(self, addr, data):
        if not self._alive or addr is None or addr <= 0:
            return False
        got = ctypes.c_size_t(0)
        ok = k32.WriteProcessMemory(self.h, ctypes.c_void_p(addr), data, len(data), ctypes.byref(got))
        return bool(ok) and got.value == len(data)

    def u32(self, addr):
        d = self.read(addr, 4)
        if d is None:
            return None
        return struct.unpack('<I', d)[0]

    # ---------------- 区域枚举 / 快照
    def regions(self):
        out = []
        addr = 0
        mbi = MEMORY_BASIC_INFORMATION()
        while k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base = mbi.BaseAddress or 0
            size = mbi.RegionSize
            if mbi.State == MEM_COMMIT and (mbi.Protect & 0xFF) in READABLE_PROTECT and not (mbi.Protect & PAGE_GUARD):
                out.append((base, size))
            addr = base + size
            if addr > 0x7FFFFFFF or addr <= 0:
                break
        return out

    def snapshot(self, progress=None):
        """把全部可读内存复制一份出来，返回 [(base, bytes), ...]"""
        result = []
        regs = self.regions()
        total = len(regs)
        for i, (base, size) in enumerate(regs):
            data = None
            if size <= 64 * 1024 * 1024:
                data = self.read(base, size)
            if data is None:
                parts = []
                off = 0
                while off < size:
                    chunk = self.read(base + off, min(65536, size - off))
                    if chunk is None:
                        break
                    parts.append(chunk)
                    off += len(chunk)
                data = b''.join(parts) if parts else b''
            if data:
                result.append((base, data))
            if progress and (i % 64 == 0):
                progress(i + 1, total)
        return result

    def read_from(self, snap, addr, size):
        for base, data in snap:
            if base <= addr and addr + size <= base + len(data):
                off = addr - base
                return data[off:off + size]
        return None


# ------------------------------------------------------------------ 快照扫描工具
class _Snap:
    """内存快照 + 二分查找的快速读取"""

    def __init__(self, regions):
        self.regs = sorted(regions, key=lambda x: x[0])
        self.bases = [b for b, _ in self.regs]

    def __iter__(self):
        return iter(self.regs)

    def read(self, addr, size):
        if addr is None or addr <= 0 or size <= 0:
            return None
        import bisect
        i = bisect.bisect_right(self.bases, addr) - 1
        if i < 0:
            return None
        base, data = self.regs[i]
        off = addr - base
        if off + size > len(data):
            return None
        return data[off:off + size]


def _find_all(data, pat):
    res = []
    i = data.find(pat)
    while i != -1:
        res.append(i)
        i = data.find(pat, i + 1)
    return res


def find_string_objects(snap, text):
    """在快照中找内容为 text 的 Mono string 对象起始地址"""
    needle = text.encode('utf-16-le')
    n = len(text)
    out = []
    for base, data in snap:
        for off in _find_all(data, needle):
            if off >= 4 and struct.unpack_from('<i', data, off - 4)[0] == n:
                # 再做一次完整校验：对象起点前面是 MonoObject 头
                if off >= 12:
                    out.append(base + off - 12)
    return out


def find_pointers(snap, values):
    """在快照中找所有等于给定 32 位值的对齐 dword，返回地址列表"""
    values = sorted(set(v for v in values if v))
    if not values:
        return []
    out = []
    if _np is not None:
        arr = _np.array(values, dtype='<u4')
        nvals = len(arr)
        for base, data in snap:
            n = len(data) // 4
            if n == 0:
                continue
            words = _np.frombuffer(data, dtype='<u4', count=n)
            pos = _np.searchsorted(arr, words)
            _np.clip(pos, 0, nvals - 1, out=pos)
            match = arr[pos] == words
            for i in _np.nonzero(match)[0]:
                out.append(base + int(i) * 4)
        return out
    # 纯 Python 回退
    for v in values:
        nb = struct.pack('<I', v)
        for base, data in snap:
            i = data.find(nb)
            while i != -1:
                if i % 4 == 0:
                    out.append(base + i)
                i = data.find(nb, i + 1)
    return out


def _decode_string(snap, ptr):
    """解析 Mono string 对象，非法返回 None"""
    if ptr < 0x10000 or ptr >= 0x80000000 or ptr % 4:
        return None
    hd = snap.read(ptr, 12)
    if hd is None:
        return None
    ln = struct.unpack_from('<i', hd, 8)[0]
    if ln <= 0 or ln > 80:
        return None
    raw = snap.read(ptr + 12, 2 * ln)
    if raw is None:
        return None
    try:
        s = raw.decode('utf-16-le')
    except Exception:
        return None
    for ch in s:
        o = ord(ch)
        if o < 32 or o > 0x2000:
            return None
    return s


# ------------------------------------------------------------------ 结构常量
OFF_CHAR_RES_FIELD = 24          # CharacterPlayer -> _char_res 字段偏移
OFF_GAMERES_TYPE_LIST = 8        # GameRes -> _res_type
OFF_GAMERES_VAL_LIST = 12        # GameRes -> _res_v
OFF_LIST_ITEMS = 8               # List<T> -> _items
OFF_LIST_SIZE = 12               # List<T> -> _size
ARRAY_HEADER = 16                # Array -> elements

REQUIRED_KEYS = ('_money', '_str', '_agl', '_stm', '_time', '_hp')
PLAYER_KEYS = ('_money', '_str', '_agl', '_stm', '_hp', '_hunger', '_mood', '_energy', '_sp', '_time',
               'focus_points', 'focus_moves', '_fame')


class ConnectError(Exception):
    pass


class PunchClubMemory:
    """连接到游戏并通过 CharacterPlayer._char_res 字段锚定玩家资源表"""

    def __init__(self, pid):
        self.pm = ProcessMemory(pid)
        self.anchor = None            # CharacterPlayer._char_res 字段地址
        self.gameres = None           # 最近一次读到的 GameRes 对象地址
        self._key_cache = {}          # string对象地址 -> 文本
        self._map_sig = None          # 键表签名 (ptrs_items, size)
        self._index = {}              # 键名 -> 下标
        self._val_items = None
        self._val_size = 0
        self.last_error = ''

    def close(self):
        self.pm.close()

    # ---------------- 连接
    def connect(self, log=None):
        """扫描内存并定位玩家资源表；耗时数秒"""
        say = log or (lambda *a: None)
        say('正在读取游戏内存…')
        snap = _Snap(self.pm.snapshot())
        total_mb = sum(len(d) for _, d in snap) / 1048576.0
        say('内存快照 %.0f MB，正在定位资源表…' % total_mb)

        # 1) 所有内容为 "_money" 的字符串对象
        str_addrs = find_string_objects(snap, '_money')
        if not str_addrs:
            raise ConnectError('没有在内存中找到属性表关键字 _money。请确认游戏已进入存档（不是停在主菜单）。')
        say('找到 %d 个 "_money" 字符串，继续分析…' % len(str_addrs))

        # 2) 哪些地址存放了这些字符串指针
        hits = find_pointers(snap, str_addrs)

        # 3) 判断每个命中是否属于一个"键名数组"
        key_arrays = {}   # arr_addr -> (keys名单, 非空数量)
        for h in hits:
            for idx in range(0, 257):
                arr = h - ARRAY_HEADER - 4 * idx
                if arr <= 0:
                    break
                hd = snap.read(arr, 16)
                if hd is None:
                    break
                vt, mon, bounds, m = struct.unpack('<4I', hd)
                if bounds != 0 or not (idx < m <= 1024):
                    continue
                raw = snap.read(arr + ARRAY_HEADER, 4 * m)
                if raw is None:
                    break
                ptrs = struct.unpack('<%dI' % m, raw)
                keys = []
                ok = True
                nulls = 0
                for p in ptrs:
                    if p == 0:
                        keys.append(None)
                        nulls += 1
                        continue
                    s = self._key_cache.get(p)
                    if s is None:
                        s = _decode_string(snap, p)
                        if s is not None:
                            self._key_cache[p] = s
                    if s is None:
                        ok = False
                        break
                    keys.append(s)
                if ok and keys.count('_money') == 1:
                    # 必须是玩家资源表的键（包含多项核心键）
                    names = set(k for k in keys if k)
                    if set(REQUIRED_KEYS) <= names:
                        key_arrays[arr] = (keys, m - nulls)
                        break
                    # 即使不是玩家表也记录下来，便于兜底
                    if len(names) >= 3:
                        break
        if not key_arrays:
            raise ConnectError('未找到玩家属性表（请确认已进入存档，且游戏版本为 v1.1.32 的 32 位版本）。')
        say('找到 %d 个候选属性键表' % len(key_arrays))

        # 4) 键数组 -> List<string> -> GameRes -> 校验（批量指针扫描，减少全内存遍历次数）
        candidates = []
        # 4.1 一次扫描找出所有指向键数组的指针
        arr_refs = {}
        for p in find_pointers(snap, list(key_arrays.keys())):
            arr_refs.setdefault(p - OFF_LIST_ITEMS, p)  # key = 候选 List 对象地址
        lst_arr = {}   # List<string> 对象地址 -> 它指向的键数组
        lst_size = {}  # List<string> 对象地址 -> 元素个数
        for lst in arr_refs:
            h2 = snap.read(lst, 20)
            if h2 is None:
                continue
            vt, mon, items, size, ver = struct.unpack('<5I', h2)
            if items not in key_arrays or not (0 < size <= 1024) or ver > 100000:
                continue
            lst_arr[lst] = items
            lst_size[lst] = size
        # 4.2 一次扫描找出所有指向这些 List<string> 的引用
        for q in find_pointers(snap, list(lst_arr.keys())):
            gres = q - OFF_GAMERES_TYPE_LIST
            h3 = snap.read(gres, 16)
            if h3 is None:
                continue
            gvt, gmon, f1, f2 = struct.unpack('<4I', h3)
            if f1 not in lst_arr:
                continue
            lst = f1
            size = lst_size[lst]
            keys, _cnt = key_arrays[lst_arr[lst]]
            h4 = snap.read(f2, 20)
            if h4 is None:
                continue
            lvt, lmon, itemsv, sizev, verv = struct.unpack('<5I', h4)
            if sizev != size or verv > 100000:
                continue
            hv = snap.read(itemsv, 16)
            if hv is None:
                continue
            avt, amon, ab, al = struct.unpack('<4I', hv)
            if ab != 0 or al < sizev or al > 4096:
                continue
            vals_raw = snap.read(itemsv + 16, 4 * sizev)
            if vals_raw is None:
                continue
            vals = struct.unpack('<%df' % sizev, vals_raw)
            km = {}
            for i in range(sizev):
                if keys[i] is not None:
                    km.setdefault(keys[i], i)
            if not set(REQUIRED_KEYS) <= set(km.keys()):
                continue
            # 值合理性：时间 > 0，hp 在 0..100
            if not (vals[km['_time']] > 0 and 0 <= vals[km['_hp']] <= 100):
                continue
            candidates.append(dict(gres=gres, keys=keys, km=km, vals=vals, size=sizev,
                                   val_items=itemsv, key_items=lst_arr[lst]))
        if not candidates:
            raise ConnectError('找到键表但无法解析出玩家资源对象（可能游戏版本不匹配）。')
        say('解析出 %d 个候选 GameRes，正在确认归属…' % len(candidates))

        # 5) 对每个候选 GameRes 找"锚点"：CharacterPlayer._char_res 字段
        #    CharacterPlayer 对象自身被 GameSave.ch 引用，所以要满足：
        #    *(r) == GameRes 且 r-24 这个对象地址在别处也被引用（owner_refs 非空）
        gres_refs = {}   # GameRes 地址 -> 所有引用地址
        for r in find_pointers(snap, [c['gres'] for c in candidates]):
            g = struct.unpack('<I', snap.read(r, 4))[0]
            gres_refs.setdefault(g, []).append(r)
        owner_addrs = set()
        for rs in gres_refs.values():
            for r in rs:
                if r - OFF_CHAR_RES_FIELD > 0:
                    owner_addrs.add(r - OFF_CHAR_RES_FIELD)
        owner_ref_hits = set()
        if owner_addrs:
            for p in find_pointers(snap, list(owner_addrs)):
                owner_ref_hits.add(struct.unpack('<I', snap.read(p, 4))[0])
        best = None
        for c in candidates:
            anchor = None
            for r in gres_refs.get(c['gres'], []):
                owner = r - OFF_CHAR_RES_FIELD
                if owner in owner_ref_hits:
                    anchor = r
                    break
            c['anchor'] = anchor
            score = len(c['km']) + (100000 if anchor else 0)
            c['score'] = score
            if best is None or score > best['score']:
                best = c

        self.anchor = best['anchor']
        self.gameres = best['gres']
        # 立刻通过锚点验证一次正规读取
        self._map_sig = None
        self._index = {}
        if self.refresh(force_rebuild=True) is None:
            raise ConnectError('锚点验证失败。')
        if not self.anchor:
            say('警告：未找到 CharacterPlayer 归属锚点，只能临时直连当前 GameRes（游戏一改数值就可能失效）。')
        say('已连接：属性表共 %d 项，当前金币 %.0f，力量 %.0f，耐力 %.0f，敏捷 %.0f'
            % (len(self._index), self.read('_money'), self.read('_str'), self.read('_stm'), self.read('_agl')))
        return True

    # ---------------- 实时读取
    def _read_key_map(self, ptrs_items, size):
        """根据 string[] 指针数组建立 键名->下标 映射（带缓存）"""
        sig = (ptrs_items, size)
        if sig == self._map_sig:
            return self._index
        raw = self.pm.read(ptrs_items + ARRAY_HEADER, 4 * size)
        if raw is None:
            return None
        ptrs = struct.unpack('<%dI' % size, raw)
        index = {}
        for i, p in enumerate(ptrs):
            if p == 0 or p < 0x10000:
                continue
            s = self._key_cache.get(p)
            if s is None:
                hd = self.pm.read(p + 8, 4)
                if hd is None:
                    continue
                ln = struct.unpack('<i', hd)[0]
                if ln <= 0 or ln > 80:
                    continue
                raw_s = self.pm.read(p + 12, 2 * ln)
                if raw_s is None:
                    continue
                try:
                    s = raw_s.decode('utf-16-le')
                except Exception:
                    continue
                if len(self._key_cache) > 4096:
                    self._key_cache.clear()
                self._key_cache[p] = s
            index[s] = i
        if len(self._key_cache) > 8192:
            self._key_cache.clear()
        self._map_sig = sig
        self._index = index
        return index

    def refresh(self, force_rebuild=False):
        """重新读取当前 GameRes 的键表与数值，返回 {键: 值}；失败返回 None"""
        if self._map_sig is None or force_rebuild:
            pass
        if self.anchor is not None:
            g = self.pm.u32(self.anchor)
            if g is None or g < 0x10000:
                self.last_error = '无法读取锚点'
                return None
            self.gameres = g
        else:
            g = self.gameres
            if g is None:
                return None
        hd = self.pm.read(g, 16)
        if hd is None:
            self.last_error = '无法读取 GameRes 对象'
            return None
        gvt, gmon, pt, pv = struct.unpack('<4I', hd)
        if pt < 0x10000 or pv < 0x10000:
            return None
        h2 = self.pm.read(pt, 20)
        h3 = self.pm.read(pv, 20)
        if h2 is None or h3 is None:
            return None
        _, _, ptrs_items, size, _ = struct.unpack('<5I', h2)
        _, _, val_items, sizev, _ = struct.unpack('<5I', h3)
        if size != sizev or size == 0 or size > 4096:
            return None
        idx = self._read_key_map(ptrs_items, size)
        if idx is None:
            return None
        if len(idx) < 5 or '_money' not in idx or '_time' not in idx:
            return None
        raw = self.pm.read(val_items + ARRAY_HEADER, 4 * size)
        if raw is None:
            return None
        vals = struct.unpack('<%df' % size, raw)
        self._val_items = val_items
        self._val_size = size
        out = {}
        for k, i in idx.items():
            if i < size:
                out[k] = vals[i]
        return out

    def read(self, key):
        vals = self.refresh()
        if vals is None:
            return None
        return vals.get(key)

    def write(self, key, value):
        """写入某个键的 float 值；成功返回 True"""
        vals = self.refresh()
        if vals is None:
            self.last_error = '读取失败，无法写入'
            return False
        i = self._index.get(key)
        if i is None:
            self.last_error = '当前资源表中没有键 %s' % key
            return False
        addr = self._val_items + ARRAY_HEADER + 4 * i
        ok = self.pm.write(addr, struct.pack('<f', float(value)))
        if not ok:
            self.last_error = 'WriteProcessMemory 失败'
        return ok

    def is_alive(self):
        return self.pm._alive