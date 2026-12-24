# PineSight CAM 集成

CAM 上安装的是 `pinesight` 0.4.0 Hub。Hub 只管理应用入口、不打开摄像头；`caremotion` 0.8.0（板端 LSTM + 姿态规则）独立安装，通过设备目录启动。详细信息、模型边界、手机配对、验证命令见 [README.md](README.md)。

更新前请按 README 准备已授权的 LSTM 权重。更新命令：`./install-board-v3.ps1 -Device 10.205.7.1`。脚本遇设备繁忙即停止，安装前备份已装应用和应用索引。
