# 慧研部署手册

| 你的情况 | 使用方式 |
|---|---|
| 在自己的电脑使用 | 在该电脑执行 `python deploy/launch.py`，访问本地 8790 端口 |
| 有服务器，暂时不公开访问 | 在服务器 SSH 会话执行同一命令，通过 SSH 转发访问 |
| 有服务器和已有域名或现成网站 | 复用现有域名、DNS 和 HTTPS，在反向代理增加 `/huiyan` 路由 |
| 在家用电脑运行，需要公网入口 | 已有 Cloudflare 域名时，给数字隧道增加一个入口；如用已有代理，继续复用该代理 |

## 1. 选定运行主机

安装 Docker 和 Compose 后，在将来持续运行网站的机器上执行 `docker info`、`docker compose version`、`python --version`。如果目标是 Linux 服务器，先 SSH 登录，再克隆代码并运行部署脚本，站点的进程、数据和向量模型都会在服务器上。Docker 安装见 [Compose 安装文档](https://docs.docker.com/compose/install/)。

首次构建需下载 Docker 镜像、Python 和 Node 依赖、中文 OCR 与 LibreOffice。默认本地嵌入模型还需下载模型文件。可从 2 核、8 GB 内存的机器试跑，实际时长受 CPU、扫描件页数和并发量影响。已有 Ollama 时，可在 `.env` 的 `HUIYAN_EMBED_URL` 指定容器可达的 `http://主机名:11434/api/embed`，并先在该 Ollama 上拉取 `qwen3-embedding:0.6b`。Linux 上若 Ollama 位于宿主机，应允许容器网络访问该服务；向量服务保持在可信网络内。

## 2. 一条命令部署

在仓库根目录执行 `python deploy/launch.py`。脚本首次生成 `.env` 和随机登录码。可在运行前复制 `.env.example` 为 `.env` 并填好运行参数。需要远程模型时，设置 `HUIYAN_MODEL_API_KEY`、`HUIYAN_MODEL_BASE_URL`、`HUIYAN_MODEL`。需要识图时，可选 `HUIYAN_VISION_MODEL`，其端点也必须支持该模型。已有运行配置可放入本机 `runtime-config/`，文件名使用 `model.json`、`memory.json`、`rerank.json` 等，重新部署时会复制到持久化目录。同名文件会以 `runtime-config/` 版本为准。模型密钥同时存在时以环境变量配置为准。

`HUIYAN_STUDENT_IDS` 是逗号分隔的登录码。此版本以登录码验证身份；用于公网时每个用户使用不可猜测的独立码。数据库、导入资料、后台密码和向量存在 Compose 命名卷 `huiyan-data`。例如通过部署机上的 `docker compose exec -T api cat /data/admin-password.txt` 查看管理员密码，勿将它写入聊天、Git 或共享日志。

服务器暂不公开时，从自己电脑执行 `ssh -L 8790:127.0.0.1:8790 SSH主机别名`，保持终端连接，在浏览器访问 `http://127.0.0.1:8790/huiyan`。更改端口时把命令和访问地址中的端口替换为实际值。

## 3. 接入域名，可选

### 已有域名和网站

在已有 HTTPS 域名的反向代理配置中新增 `/huiyan` 与 `/huiyan/*` 路由，转发到同机 `127.0.0.1:8790`。保留 `/huiyan` 前缀、原始查询参数和流式响应，上传大小限制至少覆盖预期文件；应用单文件上限 128 MiB。将 `.env` 的 `HUIYAN_ALLOWED_ORIGINS` 设为 `https://你的域名` 后重跑部署命令。原站点的域名、证书和其他路径可以继续使用。以 Caddy 为例，把以下片段放入已存在的站点块，并先用 `caddy validate` 校验。

```caddyfile
@huiyan_admin path /huiyan/admin /huiyan/admin/* /huiyan/api/admin /huiyan/api/admin/*
@huiyan path /huiyan /huiyan/*
route {
    respond @huiyan_admin 404
    reverse_proxy @huiyan 127.0.0.1:8790
}
```

现成代理在其他容器内时，使用该代理能到达的站点地址，或将它和 Web 服务连接到同一个 Docker 网络。使用 SSH 隧道打开后台 `/huiyan/admin`。已有域名无需重新注册。采用 Caddy 的新站点可用主机名作为站点块，按实际 DNS 与证书配置部署。 [Caddy 反向代理文档](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

### 没有公网服务器，使用自己的电脑

在实际运行慧研的主机运行 Cloudflare Tunnel 的 `cloudflared`。将发布入口转发到 `http://127.0.0.1:8790`，并填允许的 HTTPS 来源。如果已有站点只希望复用某个子路径，应修改现有入口的路径路由，避免重复占用同一个主机名。若需要限制后台，在隧道入口做路径拦截，或先经本机反向代理再接入隧道。保留具体 Cloudflare 账号的登录和域名授权给域名管理者。 [Cloudflare Tunnel 路由文档](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/routing-to-tunnel/)

## 4. 导入与验收

1. 用 `.env` 中的登录码进入网页，检查首页、资料阅读、习题训练能打开。
2. 在「导入资料」选择自己的 PDF、PPTX、DOCX，等待处理。绪论课程、教材或按章匹配的专业课资料进入相应科目。没有识别成专业课的资料保留阅读和文字检索入口。扫描件需要中文和英文 OCR，首次处理可能较久。
3. 在阅读页打开原页，在习题训练核对目录。如果已配置模型，问一个只能由该材料回答的问题，检查是否引用指定来源。未配置模型时仍可验收站点、账号、预览和资料入库。
4. 私有资料版可运行 `python deploy/import_materials.py --directory materials/course` 批量导入当前主机和登录码下的课程资料。首次克隆私有分支后先执行 `git lfs pull` 取回大文件。只导入你有权使用的文档。私有种子中的真题和题库在启动时装载，经整理的课程内容通过上传进入个人空间。

## 5. 运维与可选能力

- 看状态用 `docker compose ps`，看日志用 `docker compose logs --tail 100 api web`。更新代码后重跑部署脚本。停止时用 `docker compose stop`，保留数据卷。
- 知识库、管理员和每位用户的内容都在部署机的数据卷中。备份卷时先停止写入或使用 SQLite 在线备份；同时保存加密的本机 `.env`、运行配置和有权保留的资料。
- Hindsight、外部重排、视频和消息订阅需要各自服务或来源配置。Hindsight 可在 `runtime-config/memory.json` 写入 `{"enabled":true,"url":"http://服务名:端口"}`，需要凭据时加 `api_key`；服务地址须从 API 容器可达。视频转写、社媒采集与评测历史依赖额外组件和数据，本方案的基础启动不预置这些个人配置。公共版不附历年原卷、真实评测语料与参考案例。
