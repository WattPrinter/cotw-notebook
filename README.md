# 荒野手账 COTW Notebook

Windows x64 的 Steam 游戏伴侣。解压整个 ZIP 后运行文件夹内的 COTW-Notebook.exe。若自动定位存档失败，可从主界面选择存档文件夹。

- 地图上拖动右键可画黄色虚线。
- 手账呼出和收起默认使用 C。
- 望远镜长按切换默认使用鼠标前进侧键。
- 设置可以修改快捷键。用户配置和记录保存在 %LOCALAPPDATA%/COTWNotebook。

## 玩家数据

击杀日志与计数、死亡点、主湖标记、饮水点历史及设置在使用时写入当前用户的本地数据目录。首次运行会创建自己的记录，也可读取当前玩家的游戏存档。地图上的临时草稿属于当前手账会话。

## 从源码构建

在 Windows 上使用 Python 3.12，安装 Pillow 和 PyInstaller 后运行 python build_cotw_notebook.py。ZIP 生成在 dist 下。若拥有可使用的毛色图片，可设置 COTW_NOTEBOOK_FUR_GALLERY 指向图片文件夹后构建。

游戏相关图片的出处见 notebook/data/species_reference/CREDITS.md。
