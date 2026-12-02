# PaperLab: OSCP 纸上推演靶场

> "纸上得来亦不浅，赛博沙盘定乾坤。"

![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)
![Python](https://img.shields.io/badge/Python-3.8%2B-green.svg)

### 项目简介

PaperLab 是一个基于大语言模型的网络安全**纸上推演**靶场。

它把真实的 OSCP / HTB 通关笔记改写成新的虚拟靶机：换端口、换入口点、换提权手法、掺入假线索，但保留一条能走通的攻击链。你拿到的是**模拟真实命令输出** —— `nmap` 的端口表、`gobuster` 的目录扫描、`smbclient` 的共享列表、配置文件里的明文凭据，都以终端回显的样子呈现。

不连接任何真实主机，也不用在本地起靶场。读完情报写下推演思路，由模型以考官视角批阅，指出你漏掉了哪条证据、哪一步因果不成立。

### 界面预览

首页：

![首页](./images/README/24ec0e561f93d039da8570f96012cadb.png)

靶机选择：左侧按 OS / Domain / 难度筛选。

![靶机选择](./images/README/image-20260403132912604.png)

推演台：左侧情报，右侧逐题作答。

![推演台](./images/README/f5d0a8e2b06a109e2f7877e5aba1fe9a.png)

![情报小节](./images/README/intel-commands.png)

限时推演：

![限时推演](./images/README/image-20260403134058485.png)

上传笔记，实时裂变：

![上传裂变](./images/README/image-20260405233622581.png)

模型批阅：

![批阅 1](./images/README/cf44a045e57ddf3b3ad02937f756f195.png)

![批阅 2](./images/README/dbc080adfa67de33da2f9bb4bfcc987e.png)

数据看板：

![数据看板](./images/README/dashboard-stats.png)

错题本：

![错题本](./images/README/dashboard-bookmarks.png)

复盘：

![复盘](./images/README/dashboard-review.png)

排行榜：

![排行榜](./images/README/dashboard-leaderboard.png)

### 功能

**生成靶机**

* **多维度变异**：端口替换、入口点变更、提权手法替换、假情报注入（Rabbit Hole）、OS 类型反转。同一份母体笔记可以生成多条完全不同的攻击路径。
* **攻击链校验**：生成时检查证据是否真的出现在日志里、阶段顺序是否倒置。不合格的稿子直接丢弃，不会入库。

**训练**

* **AI 批阅**：以资深考官视角，结合终端日志与预期攻击链评分，指出遗漏的核心知识点。
* **逐题提示**：卡住时可以单独要一条提示，不影响其余题目。
* **限时推演**：每题独立倒计时，到点自动提交。
* **数据看板**：战报、数据、错题、复盘、排行五个页签；技能雷达图最多七个维度，另有 Domain 表现条与 Tag 薄弱点。
* **SM-2 间隔重复**：卡片式作答 + 三档自评，按答题质量调度复习间隔。
* **错题本**：一键收藏答错或薄弱的题目，随时回看考官评语，支持导出 Markdown。
* **学习路径**：按信息收集 / Web 利用 / Linux 提权 / Windows 与 AD 四条路线给出掌握度，告诉你下一步练什么。
* **草稿保护**：作答内容按题暂存在浏览器本地，误关页面或切走靶机后回来，草稿还在；刷新页面会回到刚才那台。

**部署**

* **批量生成**：命令行与网页上传都支持多线程并发，可控制编译目标、变种数与线程数。
* **代号隔离（可选口令）**：默认输入任意代号即可使用，代号之间数据隔离；需要更强隔离时给代号设一个口令。
* **可离线运行**：Vue 与字体全部本地化，断网也能完整使用。
* **生成成本可见**：每次生成记录真实 token、耗时与成功率。

### 快速开始

项目自带一个示例题库 `paperlab.db`：首次启动时复制成 `data/paperlab.db`，之后的作答、错题本、编译结果都写在那里，不会污染仓库里的示例库。示例库含 53 台变种靶机（来自 16 台母体笔记），不含任何用户战报、错题本或复习进度。

**第一步：安装依赖**

```cmd
python -m pip install -r requirements.txt
```

**第二步：初始化配置**

运行向导，填入 API Key、选择服务端点；向导会列出该端点当前可用的模型供选择（内置 DeepSeek / OpenAI / 智谱 GLM / xAI Grok / Anthropic Claude，也可自定义端点，列不到时可手动输入模型名）：

```cmd
python setup.py
```

完成后生成 `config.json`。

**第三步：启动服务**

```cmd
python main.py
```

浏览器打开 `http://127.0.0.1:8000`，输入任意代号即可接入。

> 需要开发热重载或局域网共享时，改用 uvicorn 自行传参：
> `uvicorn main:app --reload`、`uvicorn main:app --host 0.0.0.0`
> （局域网共享还需设置 `PAPERLAB_ORIGINS`，见下方「环境变量」。）

---

### 生成自定义靶机

有两种方式扩充题库。

**方式一：命令行批量编译**

1. 将渗透测试笔记（`.md`）放入 `md/` 目录。
2. 确认已完成 `python setup.py` 配置。
3. 运行编译器：

```
python build.py --derive 3                      # 全量编译，每台母体出 3 个变种
python build.py --target HTB-Lame --derive 5    # 只编译指定母体
python build.py --quality --workers 5           # 加质量评分，5 线程并发
python build.py --force --target HTB-Lame       # 忽略已有记录，强制重编
```

参数：`--target` 指定母体、`--derive` 每台变种数（默认 3）、`--workers` 并发线程（默认 3）、`--max-sources` 最多处理几台母体（默认 50）、`--quality` 额外做一次质量评分（多消耗一次调用）、`--force` 强制重编。完整说明见 `python build.py --help`。

**方式二：页面上传**

在指挥中心右侧面板点击右上角的「↑」，上传 `.md` 文件，通过 SSE 实时查看每台靶机的生成进度，不用登录服务器。

---

### 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `PAPERLAB_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000` | 允许跨域的来源。局域网共享时需显式声明，例如 `http://192.168.1.10:8000` |
| `PAPERLAB_ENABLE_DOCS` | `0` | 设为 `1` 打开 `/docs` 与 `/openapi.json` 接口文档 |
| `PAPERLAB_DB` | `data/paperlab.db` | 自定义数据库路径 |
| `PAPERLAB_API_KEY` | 无 | 模型 API Key。设置了就**不再读 `config.json`**，容器部署走这条 |
| `PAPERLAB_BASE_URL` | `https://api.deepseek.com/v1` | 仅配合 `PAPERLAB_API_KEY` 使用 |
| `PAPERLAB_MODEL` | `deepseek-chat` | 仅配合 `PAPERLAB_API_KEY` 使用 |

> 优先读环境变量、其次读 `config.json`。容器里没有配置文件，必须用环境变量。

---

### Docker 部署

镜像里**不含**任何密钥，也不含作答数据：

```bash
cp .env.example .env      # 填 PAPERLAB_API_KEY / PAPERLAB_ORIGINS
docker compose up -d --build
docker compose logs -f    # 看到 "Uvicorn running on http://0.0.0.0:8000"
```

* 宿主机 `./data` 挂到容器 `/app/data` —— 作答、错题本、SM-2 都在这里，重建镜像不丢。
* 演示题库 `paperlab.db` 打进镜像，首次启动自动播种成运行库。
* 换机器：把整个目录（含 `data/`）拷走，`docker compose up -d` 即可。
* 只跑 Web。批量编译 `build.py` 建议在宿主机做，编完把 `data/paperlab.db` 挂进去。

---

### 代号与口令

默认输入任意代号即可接入，代号之间按名字隔离，适合个人使用或小团队共享。

如果某个代号需要更强隔离，**在登录时给它填一个口令即可开启保护**（首次填入即生效）；之后再用这个代号接入就必须提供正确口令。口令只在服务端存哈希，无法找回。

> 口令仅保存在浏览器会话中（`sessionStorage`），关闭浏览器后需要重新输入。

---

### 文件结构

```
PaperLab-1.0/
├── main.py                  # 服务入口（FastAPI）
├── build.py                 # 命令行批量编译器
├── setup.py                 # 首次运行的配置向导
├── lab_generator.py         # 生成流程：Prompt、变异、三阶段审核
├── grading_benchmark.py     # 判卷基准集，用来衡量考官是否可靠
├── index.html               # 前端单页应用（Vue 3）
├── static/                  # 本地化的 Vue 与字体
├── images/                  # README 截图
├── md/                      # 母体笔记（编译原料）
├── tests/                   # pytest 用例
├── paperlab/
│   ├── routers/             # 接口：labs / grading / stats / upload / review / bookmarks …
│   ├── attack_graph.py      # 攻击链结构化校验
│   ├── intel_commands.py    # 情报小节的命令行归一
│   ├── grading.py           # 判卷
│   ├── learning_path.py     # 学习路径
│   ├── stats_service.py     # 统计与排行榜
│   ├── auth.py              # 代号与口令
│   ├── deps.py              # 路由共享依赖
│   └── llm.py               # 模型客户端
├── paperlab.db              # 示例题库（只读种子，53 台）
├── data/paperlab.db         # 运行库（首次启动生成）
├── config.json              # API Key 与端点
└── requirements.txt
```

---

### 开源协议

本项目基于 **[Apache License 2.0](./LICENSE)** 开源，由 `tw1t` 独立开发并维护。

### 鸣谢

本项目 `md/` 目录中的推演母体样本源自优秀安全研究员的开源分享：**[cyb0rg-se/OSCP-notes](https://github.com/cyb0rg-se/OSCP-notes)**。

特此致敬原作者在网安社区的无私开源。PaperLab 仅将其作为大模型变异算法的输入样本，原始笔记的知识产权完全归原作者所有。

**We respect the code, and we respect the community.**
