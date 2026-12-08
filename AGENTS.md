# fnos-music

把飞牛 OS 官方音乐应用（`trim.music`）跑在普通 Docker 里。`src/` 是官方原样同步的程序和前端，不要改；业务改动主要落在 `runtime/`，Dockerfile、justfile 等按需调整。

## 先读

- `README.md`：项目定位、运行方式、已知问题
- `reference/notes.md`：逆向结论和必要参数，动手前先查，不要重复逆向；新结论追加到对应章节；只记结论，不写测试过程和抓包原文
- `reference/api-routes.txt`、`reference/trim_music.conf`：接口清单和原版反代配置

## 边界

- `src/` 只读：不修改、不反编译业务逻辑、不替换二进制或前端资源；确实需要动时先说明理由
- 构建和运行走 `just`，不要手搓 `docker` 命令
- 文档和代码注释用中文

## SSH

- 连接参数在 `.env`（已 gitignore），不要把主机、账号、密码写进本文件或任何提交内容
- 不要把 `.env` 里的 SSH 参数打印到输出、日志或对话里，用 shell 变量读取即可
- 用密码登录，不要创建或上传密钥
- 复用 SSH 长连接（`ControlMaster` + 固定 `ControlPath`），避免每条命令重新登录

## NAS

- `.env` 里的 SSH 参数指向的是正在服役的 NAS，不是实验机
- 只做读取，不创建、修改、删除任何文件或配置，不改 nginx 和应用中心配置，不重启或停止服务
- 确实需要写操作时先做询问
