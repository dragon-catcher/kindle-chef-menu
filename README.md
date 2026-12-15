# Kindle Chef Menu

一个为 Kindle 电子墨水屏（默认适配 Kindle Paperwhite 3 / 7th Gen，`1072×1448` 竖屏）生成「本周菜谱」灰度图片的轻量级 Python HTTP 服务。

## 效果预览

![本周菜谱预览](./latest_menu.png)

## 功能特性

- **Google Sheets 数据源**：直接拉取已发布为 CSV 的 Google Sheets 表格（星期 / 午餐 / 晚餐）。
- **当日高亮**：自动识别当天所在行，显示浅灰背景、左侧黑色竖条与加粗文字。
- **自适应排版**：支持多行智能平衡换行与字号自动缩放，兼顾长短菜名。
- **Kindle 电量显示**：支持通过查询参数 `?bat=<0-100>` 在右上角绘制矢量电池图标与电量百分比（≤ 20% 自动加深加粗提醒）。
- **内置缓存**：默认缓存 60 秒（支持 `?force=1` 强制刷新），同时将最新生成的图片保存为 `latest_menu.png`。

## 快速开始

1. 安装 Python 依赖：

   ```bash
   pip install -r requirements.txt
   ```

2. 启动服务：

   ```bash
   python menu_server.py
   ```

   如需在 Windows 后台无窗口运行，可使用 `pythonw menu_server.py`。

3. 浏览器或 Kindle 访问：

   - 本地预览：`http://localhost:8088/menu.png?force=1&bat=85`
   - 局域网访问：`http://<电脑局域网IP>:8088/menu.png?bat=<电量>`（需在 Windows 防火墙放行 TCP `8088` 端口）

## 自定义字体（可选）

仓库未包含体积较大的字体文件。如需使用自定义中文字体（例如霞鹜文楷 `LXGWWenKai-Medium.ttf`）：

1. 在项目根目录创建 `fonts/` 文件夹。
2. 将 `.ttf` 或 `.otf` 字体文件放入 `fonts/` 目录。
3. 重启服务即可自动优先加载；若 `fonts/` 目录为空，将自动回退到系统字体（Windows 默认楷体 / 微软雅黑）。
