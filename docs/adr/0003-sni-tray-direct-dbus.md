# 托盘直接通过 D-Bus StatusNotifierItem 实现

`voxtype daemon` 直接通过 session D-Bus 实现 SNI（`org.kde.StatusNotifierItem`）提供随 daemon 固定启用的托盘图标，不引入 GTK/Qt/pystray 等 GUI 工具包。图标仅反映空闲、录音中、转写/粘贴中三种状态，左键不执行动作，右键菜单仅保留“退出”和“重启”，避免在托盘中提供触发或配置入口；缺少 SNI host 时 daemon 仍正常运行。
