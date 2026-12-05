# BiliSort · 哔哩哔哩智能收藏夹整理助手 ✨

<div align="center">

<img src="app_icon.png" width="128" height="128" alt="BiliSort Icon"/>

### 让杂乱无章的 B 站收藏夹一键重获新生 🚀

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![License: CC BY-NC 4.0](https://img.shields.io/badge/License-CC_BY--NC_4.0-red.svg)](LICENSE)
[![GUI](https://img.shields.io/badge/GUI-CustomTkinter-pink.svg)](https://github.com/TomSchimansky/CustomTkinter)
[![Model](https://img.shields.io/badge/AI-DeepSeek-green.svg)](https://www.deepseek.com/)

</div>

---

## 🌟 核心特性

- 📱 **安全免密扫码登录**：基于 B 站官方 Passport 二维码协议，手机 APP 扫码即可授权，绝不索要账号密码。
- 🤖 **双引擎智能归类**：
  - **DeepSeek 大模型全局意图理解**：结合用户挑选的文件夹主题、自定义需求说明及视频的标题、UP主与官方标签，大模型全局统筹自主归档。
  - **本地多维加权打分（免 API Key）**：无大模型 Key 也能离线极速运行！结合官方标签（权重5）、标题（权重3）与简介多维加权自动匹配。
- 💡 **精选主题灵感超市**：告别刻板“身份预设”，内置数十种涵盖编程、AI、考公考研、数码搞机、理财投资、影音娱乐的精简主题，点击直接添加，亦可随时手打自定义主题。
- 🏷️ **标签云与胶囊交互**：选中的文件夹支持一键移除（`✕`）与实时增删，所见即所得。
- 🚀 **官方云端事务批量归纳**：自动在 B 站创建分类文件夹，并将视频批量安全分片复制归档。
- 🧹 **一键撤销与安全还原**：随时可一键撤销！系统自动将分类文件夹中的所有视频完整合并搬回【默认收藏夹】（确保收藏永不丢失），并从 B 站清理分类文件夹。
- 🎨 **现代视觉暗色设计**：采用哔哩哔哩经典粉蓝元气主题（`#FB7299` / `#00AEEC`），搭配 CustomTkinter 流畅动效与 3D 精致图标。

---

## 🛠️ 系统架构与工作原理

```mermaid
flowchart TD
    A["📱 手机端 B站 APP"] -->|"1. 扫码授权"| B["🔐 安全鉴权中心<br/>(Passport QR 握手)"]
    B -->|"获取 SESSDATA & CSRF"| C["📡 B站数据网关"]
    
    C -->|"拉取收藏视频列表"| D["📦 视频元数据采集与增强<br/>(标题 + 简介 + UP主精准Tags)"]
    
    D --> E{"🤖 智能归类引擎"}
    E -->|"配置了 DeepSeek Key"| F["☁️ DeepSeek 大模型统筹<br/>(综合用户指令+全上下文语义聚类)"]
    E -->|"未配置 Key (本地离线)"| G["⚡ 多维特征加权打分<br/>(Tags权重5 + 标题权重3 + 简介权重1)"]
    
    F --> H["📋 生成分类决策看板 (供用户预览确认)"]
    G --> H
    
    H -->|"点击一键归类"| I["🚀 云端事务同步"]
    I -->|"1. 自动新建分类收藏夹"| J["B站云端账号"]
    I -->|"2. 批量将视频迁移归档"| J
    
    K["🧹 撤销还原机制"] -->|"全量回捞视频 ➔ 合并回默认收藏夹 ➔ 删除分类文件夹"| J
```

---

## 🚀 快速开始

### 方式一：直接运行打包好的桌面程序（推荐）
在 Windows 电脑上直接运行 release 中的 `BiliSort.exe`：
- 免安装 Python，双击即开即用！
- *(如遇到 Windows SmartScreen 提示，点击「更多信息」->「仍要运行」即可)*

### 方式二：从源码运行

1. **克隆项目到本地**：
   ```bash
   git clone https://github.com/changbai002222-alt/BilibiliSort.git
   cd BilibiliSort
   ```

2. **安装依赖**：
   ```bash
   pip install -r requirements.txt
   ```

3. **启动图形界面**：
   ```bash
   python app_gui.py
   ```

4. **独立构建打包成单个 .exe**：
   ```bash
   pyinstaller --noconsole --onefile --name "BiliSort" --icon "app_icon.ico" --add-data "app_icon.png;." --add-data "app_icon.ico;." --collect-all customtkinter --collect-all PIL app_gui.py
   ```

---

## 复制或移动收藏

在桌面版选择源收藏夹，点击「智能分析（预览）」，再选择「复制」或「移动」，确认后点击「一键归类到 B 站」。
复制是默认选项，保留原夹内的收藏。移动只允许写入自己名下可确认的私密收藏夹，会先复制并核对目标条目，再从原夹移出对应视频，不会删除收藏夹。目标夹和原夹相同则不移动。遇到部分失败时，请先刷新 B 站确认进度，再重新分析。

## AI 工具版（不需要额外的大模型 API Key）

桌面版继续用 `app_gui.py`；AI 版用 `bilisort_agent.py` 和 [Skill](.agents/skills/bilisort/SKILL.md)。两者共用 B 站收藏操作，AI 版不运行内置分类器：调用它的助手读取结果并按你的需求判断。

在仓库根目录运行以下命令。凭证保存在运行工具的电脑上，可复用同一仓库目录下的桌面版登录；没登录时由账号主人扫码。在非 Windows 的电脑上，请在扫码等待期间打开项目目录里的 `bili_login_qr.png`。

```bash
python -m pip install -r requirements-agent.txt
python bilisort_agent.py login
python bilisort_agent.py folders
python bilisort_agent.py videos 123 --limit 40
python bilisort_agent.py details 456
python bilisort_agent.py details 456 --subtitles
python bilisort_agent.py preview plan.json
python bilisort_agent.py apply plan.json --confirm PREVIEW_ID
```

把示例 ID 换成 `folders` 和 `videos` 返回的值。读取和预览不会改 B 站收藏；字幕查询仅尝试获取已有首分 P 字幕的节选，不下载音视频，不保证每个视频都有字幕。计划是 JSON 数组，例如：

```json
[
  {"source_id": 123, "aid": 456, "new_folder": "嵌入式与硬件实作"},
  {"source_id": 123, "aid": 789, "target_id": 321}
]
```

确认计划后才使用预览编号执行。每次只向确认的自有私密收藏夹移动，先核对目标再移出源夹，不删除收藏夹。如果输出 `incomplete`（退出码 3），表示可能有部分写入，先核对再重新规划。不要提交包含私人收藏的计划文件或扫码凭证。

## 🔒 隐私与安全声明

- **本地存储**：您的登录凭证（Cookies）和 API Key 仅保存在您本地设备上（`bilibili_cookie.json` 和 `app_config.json`），绝不上传到任何第三方服务器。
- **开源透明**：本项目代码完全开源透明，接受社区监督。
- **免责声明**：本项目仅供个人学习、研究与整理收藏夹使用，严禁用于任何商业目的或恶意爬虫。

---

## 📄 开源许可证与协议

本项目采用 **[Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)](LICENSE)** 协议开源：

- ✅ **自由使用与学习**：允许个人、学生、开发者免费使用、阅读源码、分享或按需修改。
- ❌ **严禁商业化牟利**：**严禁任何个人或组织将本项目（包括源码及打包生成的二进制可执行程序）用于任何形式的商业盈利、有偿代部署、二次包装转卖（包括但不限于闲鱼、淘宝、微信社群等渠道）**。
- 🏷️ **署名要求**：修改或转载使用时，请保留原作者（ChangBai）的版权署名与项目源地址。
