# Kindle Chef Menu

一个为 Kindle 电子墨水屏（默认适配 Kindle Paperwhite 3 / 7th Gen，`1072×1448` 竖屏）生成「本周菜谱」灰度图片的轻量级 Python 工具，支持 **GitHub Actions 云端定时出图** 与 **本地 HTTP 服务** 两种模式。

## 效果预览

![本周菜谱预览](https://raw.githubusercontent.com/dragon-catcher/kindle-chef-menu/menu-image/latest_menu.png)

## 功能特性

- **Google Sheets 数据源**：直接拉取已发布为 CSV 的 Google Sheets 表格（星期 / 午餐 / 晚餐）。
- **当日高亮**：自动识别当天所在行，显示浅灰背景、左侧黑色竖条与加粗文字。
- **自适应排版**：支持多行智能平衡换行与字号自动缩放，兼顾长短菜名。
- **双模式运行**：
  - **GitHub Actions 定时出图**：免开本地电脑，自动下载霞鹜文楷字体并每 30 分钟生成一次最新图片。
  - **本地 HTTP 服务**：支持通过 `?bat=<0-100>` 在右上角实时显示 Kindle 电量图标与百分比（≤ 20% 加深加粗提醒）。

---

## 方式一：GitHub Actions 定时出图（无需本地电脑）

工作流文件位于 `.github/workflows/render-menu.yml`：

- **自动更新**：每 30 分钟自动运行一次（`America/Los_Angeles` 太平洋时间 **01:00–07:00 夜间休眠不运行**，自动适配冬/夏令时），并按太平洋时区渲染日期与当日高亮。
- **Kindle 端脚本**（`kindle/menu_auto.sh`）：每小时唤醒拉图并在右上角通过 `fbink` 实时叠加矢量电池图标与电量百分比；太平洋时间 **01:00–07:00 夜间深度休眠**，直接一觉睡到 **07:10** 再唤醒拉取早间新图。
- **手动立即更新**：改完 Google Sheets 后，可在 GitHub 仓库的 **Actions → Render Kindle Menu → Run workflow** 一键立即刷新。
- **图片固定下载地址**（仅保留最新单次提交，不膨胀 `main` 分支历史）：

  ```text
  https://raw.githubusercontent.com/dragon-catcher/kindle-chef-menu/menu-image/latest_menu.png
  ```

### Kindle 端拉取示例

将原来指向本地电脑 `http://<局域网IP>:8088/menu.png...` 的地址替换为上面的 GitHub Raw 链接即可（建议加上时间戳防缓存，旧固件可加 `-k` / `--no-check-certificate`）：

```sh
# 使用 curl
curl -fsSL -k -o /tmp/menu.png "https://raw.githubusercontent.com/dragon-catcher/kindle-chef-menu/menu-image/latest_menu.png?t=$(date +%s)"

# 或使用 wget
wget --no-check-certificate -q -O /tmp/menu.png "https://raw.githubusercontent.com/dragon-catcher/kindle-chef-menu/menu-image/latest_menu.png?t=$(date +%s)"
```

---

## 方式二：本地运行（支持 Kindle 实时电量显示）

1. 安装 Python 依赖：

   ```bash
   pip install -r requirements.txt
   ```

2. 启动 HTTP 服务（或单次渲染）：

   ```bash
   # 启动常驻 HTTP 服务
   python menu_server.py

   # 仅本地生成一次图片并退出
   python menu_server.py --once
   ```

   如需在 Windows 后台无窗口运行，可使用 `pythonw menu_server.py`。

3. 访问地址：
   - 本地预览：`http://localhost:8088/menu.png?force=1&bat=85`
   - 局域网访问：`http://<电脑局域网IP>:8088/menu.png?bat=<电量>`（需在 Windows 防火墙放行 TCP `8088` 端口）

## 自定义字体（本地运行可选）

仓库未提交大体积字体文件（GitHub Actions 会自动下载并缓存 `LXGWWenKai-Medium.ttf`）。本地如需自定义中文字体：

1. 在项目根目录创建 `fonts/` 文件夹。
2. 将 `.ttf` 或 `.otf` 字体文件放入 `fonts/` 目录。
3. 重启服务即可自动优先加载；若 `fonts/` 目录为空，将自动回退到系统字体（Windows 默认楷体 / 微软雅黑）。
