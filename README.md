# 慧研助手

慧研是面向备考学生的学习工作台，包含资料阅读、课程问答、习题训练和学习记录。此仓库只包含可部署的程序与说明。部署后从网页导入自己的课程资料，系统会生成预览、识别已支持的科目，并为匹配的资料建立向量索引。

## 第一次运行

准备 Git、Python 3.10+ 和可运行的 Docker Compose。Windows、macOS 可用 Docker Desktop，Linux 服务器可用 Docker Engine 与 Compose 插件。

```bash
git clone https://github.com/zhuchengji1/huiyan-assistant.git
cd huiyan-assistant
python deploy/launch.py
```

Linux 若只有 `python3`，用 `python3 deploy/launch.py`。脚本首次生成 `.env` 和随机登录码，构建网页、API 及本地向量服务，下载 Qwen3 嵌入模型并确认网站响应。默认访问 `http://127.0.0.1:8790/huiyan`。在本地文件 `.env` 中查看 `HUIYAN_STUDENT_IDS`。页面把输入字段称为学号，首次安装时使用这个随机代码。

需要 AI 问答和出题时，在 `.env` 中填写已有的模型 API 密钥和对应模型名称，然后重跑同一命令。密钥保存在本机或服务器文件中。现有模型服务兼容 `/chat/completions` 时可修改 `HUIYAN_MODEL_BASE_URL`。

- 本机、服务器、已有域名或 Cloudflare Tunnel 的部署分支见 [部署手册](docs/DEPLOYMENT.md)。
- 可直接给 Codex、WorkBuddy 的部署任务说明见 [AGENTS.md](AGENTS.md)。
- 前端位于 `web/`，后端位于 `api/app/`，部署脚本位于 `deploy/`。
