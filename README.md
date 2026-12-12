# 荒野手账 COTW Notebook

Windows x64 的 Steam 游戏伴侣。[下载最新免安装版](https://github.com/WattPrinter/cotw-notebook/releases/latest)，在 Assets 中选择文件名以 Windows-x64.zip 结尾的附件。解压整个 ZIP 后运行文件夹内的 COTW-Notebook.exe。若自动定位存档失败，可从主界面选择存档文件夹。

- 地图上拖动右键可画黄色虚线。
- 手账呼出和收起默认使用 C。
- 望远镜长按切换默认使用鼠标前进侧键。
- 设置可以修改快捷键。用户配置和记录保存在 %LOCALAPPDATA%/COTWNotebook。

## 种群统计与地图

- 在种群统计中切换公母，按日、月、年查看采样均值和预估等级分布。悬浮出钻率查看初始概率、浮动范围和养猎倍率。点击「评分机制」查看图解和交互示例。
- 出钻率按原版普通种群模型估算，不包含 G1 转换与收获降级。养猎等级为经验分级，等级分布由体重估算。未记录的历史不能回溯。
- 游戏内个人标记和玩家位置需要适配的游戏版本。当前个人标记支持 Steam 27286122，仅读取位置，在对应保护区显示。游戏更新可能影响实时功能。
- 升级时关闭旧版，解压到新目录并保留整个 _internal 文件夹。无需安装 Python。

## 玩家数据

击杀日志与计数、死亡点、主湖标记、饮水点历史及设置在使用时写入当前用户的本地数据目录。首次运行会创建自己的记录，也可读取当前玩家的游戏存档。地图上的临时草稿属于当前手账会话。

## 从源码构建

在 Windows 上使用 Python 3.12，安装 Pillow、NumPy 和 PyInstaller 后运行 python build_cotw_notebook.py。ZIP 生成在 dist 下。若拥有可使用的毛色图片，可设置 COTW_NOTEBOOK_FUR_GALLERY 指向图片文件夹后构建。

游戏相关图片的出处见 notebook/data/species_reference/CREDITS.md。

## 游戏画面对比

### 瞄准镜视角

![游戏原生 28 与手账 38、48 的画面对比](docs/screenshots/scope-view.png)

### 世界视角

![游戏原生 90 与手账 100、110 的画面对比](docs/screenshots/world-view.png)

### 机瞄视角

![游戏原生 20 与手账 30、40 的画面对比](docs/screenshots/iron-sight-view.png)

### 持枪视角

![游戏原生 33 与手账 45、55 的画面对比](docs/screenshots/held-view.png)

### 夜视滤镜

![游戏原生绿色滤镜与手账青色滤镜对比](docs/screenshots/night-filter.png)
