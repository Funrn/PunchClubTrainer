# Punch Club 修改器（Trainer）

适用于 Steam 版 **Punch Club v1.1.32（32 位 Unity Mono）** 的 Windows 内存修改器，图形界面、开箱即用。  
只读写游戏进程内存：**不注入 DLL、不修改任何游戏文件**，关闭窗口即停止全部操作。纯本地、不联网、不收集任何数据。

> 免责声明：仅供单人离线游戏使用 / 学习交流，请勿用于联机或商业用途。游戏及商标归其原作者 Lazy Bear Games 所有，本项目与之无关。修改数值会影响游戏平衡，建议先自行备份存档。

---

## 功能

| 功能 | 说明 |
| --- | --- |
| 金币自定义 | 修改 `_money` 数值，面板金币即时生效（刷新见下方提示） |
| 三属性自定义 | 修改 **力量** `_str` / **耐力** `_stm` / **敏捷** `_agl` 的原始数值 |
| 三属性锁定 | 抵消每日结束时的属性衰减；训练带来的属性增长会自动跟随目标，不会压制正常成长 |

**关于属性锁定：** 游戏在每天结算时会按 `9 × 属性等级` 扣除力量 / 耐力 / 敏捷（属性越高，不练掉得越快）。勾选锁定后，修改器每 ~180ms 检查一次，发现属性低于目标值就立刻写回；发现因训练升高则自动提高目标值。

---

## 使用方法

### 方式一：直接用打包好的 exe（推荐，无需安装 Python）

1. 从本仓库 `release/PunchClubTrainer.exe` 下载（或在 GitHub Releases 页面下载附件）。
2. 正常启动游戏（Steam 或游戏目录），**进入你的存档**。
3. 双击 `PunchClubTrainer.exe`。修改器会自动检测游戏并连接，首次连接需要扫描游戏内存，约 **5~10 秒**。
4. 连接成功后，各界面上方会实时显示当前数值：
   - 金币 / 力量 / 耐力 / 敏捷：在“新数值”框里填数字，点 **写入**（或直接按回车）。
   - 勾选 **“锁定力量 / 耐力 / 敏捷，抵消每日结束时的属性衰减”** 开启锁定；取消勾选即关闭。
   - 锁定开启时直接写入新数值，会同时把锁定目标改成新数值。
5. 顶部还有 **启动游戏**（自动寻找游戏路径，找不到会让你手动选 `Punch Club.exe`）、**连接游戏**、**断开** 按钮。

### 方式二：从源码运行

需要 Windows + Python 3.9 及以上（已在 Python 3.14 下测试），界面只用标准库 `tkinter`。

```bat
pip install -r requirements.txt
python punch_club_trainer.py
```

也可以直接双击 `run_trainer.bat`（会优先启动 `release\PunchClubTrainer.exe`，没有则尝试 `py -3w` / `pythonw` / `python`）。

> `numpy` 是可选的：不装也能用，但首次连接时扫描内存会慢很多（需数分钟）。装在虚拟环境里也可以，只要运行脚本的 Python 能 `import numpy`。

---

## 注意事项 / 常见问题

- **写入后游戏画面上的数字没有立刻变？** 正常现象。游戏 HUD 只在自身事件发生时刷新，在游戏里做任意操作（切换界面、打开/关闭地图、坐公交、战斗结束、过一天等）后就会显示新数值。
- **界面上的数值和人物面板上的红/蓝/绿小数字不一样？** 界面显示的是游戏内部原始 `float` 数值，面板上的数字是由它换算出来的等级。修改原始值后等级也会跟着变。
- **推荐范围：** 属性 `1 ~ 999999`，金币 `0 ~ 99999999`。改得过于离谱可能导致游戏面板显示异常。金币不能为负（游戏自身也会把负数资源夹回 0）。
- **读档 / 回主菜单 / 退出游戏后连接失效？** 正常。状态栏会提示“连接已断开，请重新连接”，点 **连接游戏** 重新扫描即可（约 5~10 秒）。
- **提示“未找到游戏进程”？** 先启动游戏并进入存档（主菜单没有角色数据）。进程名是 `Punch Club.exe`。
- **提示“未找到玩家属性表”？** 确认游戏版本为 Steam v1.1.32（32 位 Unity Mono），并且已经进入存档而不是停在主菜单。其它版本（例如 64 位重制版、其它平台版本、更新后的版本）内存结构可能不同，不保证可用。
- **杀毒软件报毒 / Windows Defender 拦截？** 打包用的 PyInstaller 单文件程序 + 修改内存行为，容易被启发式误报。可把文件加入信任，或用方式二直接从源码运行（或自行用 `build_exe.bat` 重新打包）。
- **exe 运行时会解压到系统临时目录？** PyInstaller 单文件程序的正常行为（每次启动解压到 `%TEMP%`，退出自动清理），不写注册表、不装服务。
- **杀毒或安全软件提示访问其它进程？** 修改器只调用 `OpenProcess` / `ReadProcessMemory` / `WriteProcessMemory` 操作 `Punch Club.exe` 一个进程。
- **这游戏数值会存进存档吗？** 修改器不改存档文件；游戏在自己存档（过天 / 手动保存）时会把当前内存数值存进去。这也是建议先备份存档的原因。
- **修改会被游戏检测到吗？** 单人离线游戏，不涉及反作弊；正常使用即可。

### 已知限制

- 仅支持 **Windows**，仅支持 **Steam v1.1.32 32 位版本**（英文/中文界面均可，内存结构与语言无关）。
- 当前版本只提供“原始数值”修改，不做“等级 → 数值”换算表展示。
- 需要管理员权限的情况很少，但若游戏以管理员身份运行，修改器也可能需要以管理员身份运行才能读写其内存；如果连接失败，可右键“以管理员身份运行”。

---

## 原理简述（给想了解的人）

游戏用 Unity 5.5（Mono 后端，32 位）。角色资源保存在 `CharacterPlayer._char_res`（`GameRes` 对象）里：

- `GameRes._res_type : List<string>` — 资源键名列表（`_money`、`_str`、`_stm`、`_agl`、`_hp`、`_time` …）
- `GameRes._res_v : List<float>` — 与键名一一对应的数值列表

修改器做的事：

1. 给游戏进程拍一份可读内存快照，搜索内容为 `"_money"` 的 Mono UTF-16 字符串对象；
2. 沿指针反向查找键名数组 → `List<string>` → `GameRes` → 所属 `CharacterPlayer`；
3. 定位 `CharacterPlayer._char_res` 这个**字段地址**作为锚点——因为游戏每次加/减资源都会 `Clone` 出一个新的 `GameRes` 对象，只有字段地址不变，每次读取时顺着锚点取当前对象就不会失效；
4. 根据 `_res_v` 的 `float[]` 读写对应下标的值。整个过程只依赖系统 API（`ctypes` 调用 kernel32），不注入、不 Hook。

主要文件：

| 文件 | 作用 |
| --- | --- |
| `punch_club_trainer.py` | tkinter 图形界面 + 轮询与锁定逻辑 + 自动查找游戏路径 |
| `pcmem.py` | 内存定位与读写引擎（纯 ctypes，Win32 API） |
| `run_trainer.bat` | 双击启动脚本（优先 exe，其次源码） |
| `build_exe.bat` | 用 PyInstaller 重新打包 exe 的脚本 |
| `release/PunchClubTrainer.exe` | 打包好的单文件程序（内嵌 numpy） |
| `requirements.txt` | 依赖（只有可选的 numpy） |

### 重新打包

```bat
pip install pyinstaller numpy
build_exe.bat
```

或者手动执行：

```bat
python -m PyInstaller --noconfirm --onefile --noconsole --clean --name PunchClubTrainer --distpath release --workpath build --specpath build punch_club_trainer.py
```

---

## License

[MIT](LICENSE)

---

## English summary

A Windows GUI memory trainer for **Steam Punch Club v1.1.32 (32-bit Unity Mono)**. It only reads/writes the game process memory via Win32 APIs — no DLL injection, no game files touched, no network access.

**Features:** set money (`_money`); set Strength (`_str`), Stamina (`_stm`), Agility (`_agl`); optional lock that reverts the daily attribute decay while still following training gains.

**Usage:** download `release/PunchClubTrainer.exe`, start the game and load your save, then run the exe. It auto-detects the running game and connects in about 5–10 seconds. Or run from source with Python 3.9+ (`pip install -r requirements.txt && python punch_club_trainer.py`).

**Notes:** The HUD refreshes only after an in-game action (open/close map, travel, fight ends, etc.). Values shown are the raw internal floats, not the level numbers on the character panel. Reconnect after loading a save / returning to the menu. Tested on v1.1.32 only. For single-player offline use only.