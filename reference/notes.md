# 飞牛音乐 trim.music 逆向笔记

飞牛 NAS 应用中心的官方音乐应用，当前同步版本 `1.1.19`（native_app，x86_64，Go 1.25）。

`src/` 从 `/usr/local/apps/@appcenter/trim.music` 原样同步（主程序 36 MB、ELF 已 strip，`static/` 是 Vite SPA，`*.sql` 是 schema 和 v2–v5 升级脚本）；`runtime/` 是系统服务桩、entrypoint、nginx 配置和 manifest；`reference/` 是本目录。

架构一句话：官方二进制只监听 `unix:/var/run/trim_music.socket`，nginx 在 `/music` 反代；它启动时强依赖一组飞牛 trimrpc 服务，`runtime/` 用 Python 桩补齐。

## 易错点

改代码前先看这几条，每一条都踩过：

1. 配置只认环境变量，`config.prod.yaml` 放哪都不读；键名下划线转点，带连字符的键（`infra.trim-rpc.disabled`）设不进去。
2. `trimrpc.defaultInit()` 在 `corestarter.initAfterConfigReady` 里无条件执行，缺 `/run/trim_app_cgi/rpcbroker` 直接 panic。
3. 桩 socket 没 bind 完就启动二进制会 `TRPC read timeout` panic；`entrypoint.sh` 等全部 socket 出现后再启动，最多 10 秒。
4. schema 路径硬编码为 `/var/apps/trim.music/target/sqlite.sql`，靠 Dockerfile 的软链兜住：`target -> /app`、`meta -> /data/meta`、`var -> /data`。
5. 扫描要 broker / opengateway / usersrv+filestor / mediasrv 四层全通，`accessStatus` 从 3 变 0 才落库；`code:0` 但索引不出曲目通常是某个桩没通。
6. 前端文件选择器只认 `/volN/...`（N≥1，深度 ≥4），`/music` 会被归到 Other 不显示，所以音乐库挂到 `/vol1/1000/music`。
7. 缩略图档位由前端固定为 `120 / 160 / 200 / 400 / 600 / 800 / 1024 / 1600 / 2000`；app 对 `size=0` 和 `size=2000` 直接返回原图，桩不校验尺寸，来什么缩什么。
8. FLAC-in-MP4 在 FFmpeg 5 仍是 experimental，必须加 `-strict -2`。

## 运行架构

原版没有 systemd unit，应用中心（`trim_sac`）调 `cmd/main start`，链路是 `cmd/main -> cmd/config -> cmd/service`，真正生效的只有 `cd ${SVC_CWD}` 和 `env ${BIN} 2>&1 &` 两行。原版 `cmd/` 已从仓库删除，Docker 版用 `runtime/entrypoint.sh` 代替。

进程以 root 运行、自行 daemonize（PPID=1），不监听 TCP，只监听 `unix:/var/run/trim_music.socket`，由 nginx 在 `/music` 反代（见 `reference/trim_music.conf`），同时注册 mDNS `_trim_music._tcp` 端口 5666。安装 / 升级钩子全是 `exit 0`；只有卸载钩子在 `wizard_delete_data=true` 时删 `$TRIM_PKGVAR` 和 `meta/project-logo`，Docker 版不需要。

| 飞牛服务 | 通道 | 本项目 | 关键请求 |
| --- | --- | --- | --- |
| rpcbroker | `/run/trim_app_cgi/rpcbroker` | `rpcbroker.py` | `com.trim.rpcbroker.apply` |
| usersrv / filestor / sysinfo / imagesrv / network / extdev | `/run/trim_app_cgi/{...}`、`/run/trim_srv.socket` | `trimsrv.py` | `getUserId`、`getAppAuthorizedDir`、`trimAccessStat`、`image.resize` |
| open gateway | `/var/run/trim_open_gateway_apiscope.socket` | `opengateway.py` | `trim.file.getSharedAccessibleFolders` |
| mediasrv | `/var/run/mediasrv.socket` | `mediasrv.py` | `media.version`、`audioInfo`、`getMusicPlayLink`、`record`、`quit`、`add/query/cancelTranscodingMusic` |
| accountsrv / connectsrv | `/var/run/trim.accountsrv.sock`、`/var/run/trim-connect.sock` | `accountsrv.py` | `/rpc/get-account-status`、`/api/v1/fn/status` |
| mDNS | D-Bus | 不可用 | 日志周期性报 `invalid gateway HTTP port: 0` |
| appcenter PostgreSQL | unix socket / `127.0.0.1:11542` | 无桩 | 运行中未观察到调用 |

`infra.trim-rpc.disabled` 在当前版本无效。图片服务里只有 `image.resize` 被用到，`scale` / `cropping` / `apply.watermark` / `filesystem.thumbnail` 都没有。

`libzmq` 的问题在 `pebbe/zmq4` 的 init：运行时 `zmq_version()` 必须和编译期头文件版本 4.3.6 三个数字完全一致，否则 `NewSocket` 直接返回错误，Subscriber socket 建不起来（`[Subscriber]Not initialized!` 后跟 `Add directory (...) watching failed, result:-2`）。二进制导入的 zmq 符号在 4.3.4 中都存在，版本不匹配只是绑定层的断言；`4.3.6` 没有正式 release，是 master 分支的版本号，上游也没有发布计划。因此本项目不编译 4.3.6，直接用 Debian bookworm 的 4.3.4，只给 `trim-music` 进程预加载一个极小的 `zmq_version()` shim，让它向官方客户端报告 4.3.6；Python 桩不加载这个 shim。

缺少 `/run/trim_message` 或 file-monitor 服务时，日志是 `Add directory (...) watching failed, result:4`（`4` 是 `RecvCommandReply` 收不到回复的返回码，说明命令发出去了但没有服务端响应）。扫描、播放等主流程不受影响；目录监听由下节的 `filemonitor.py` 桩补齐。

桩对没实现的请求是**静默放过**：`trimsrv.py` 统一回 `{}`（`trimAccessStat` 就属于这种），`mediasrv.py` 对未知 `req` 回 `succ` 空包并打印 `UNKNOWN_REQ`。新依赖不会报错，只会功能不生效，加桩时要自己补 `PAYLOADS` 或 handler。

`mediasrv.py` 实现 `media.version`、`media.getMusicPlayLink`、`media.audioInfo`、`media.quit`、`media.record`，以及下载转码的 `media.addTranscodingMusic`、`media.queryTranscodingMusic`、`media.cancelTranscodingMusic`。下载转码请求只带 `file`、`startTimestamp`、`endTimestamp`、`output`，输出格式由 app 按音质算好扩展名（high→`.flac`、standard→`.mp3`，其它默认 `.flac`）；桩后台跑 ffmpeg，query 用 `percent` 返回进度，100 时 app 认为 ready。

`/sys/info` 的 `100001` 是通用兜底错误码，不是“接口不可用”：`SysInfoController.Get` → `sysInfoService.Get` 先调 `accountsrv.GetStatus`（`/rpc/get-account-status`），再调 `connectsrv.GetStatus`（`/api/v1/fn/status`）；任一失败会把原始 error 直接上抛，`controller.fail` 只识别少数业务错误类型，其余落到 `constant.Unknown`（code `100001` / `unknown error`，前端显示“操作失败，请稍后重试”）。`accountsrv.py` 按真实飞牛 OS 未登录状态复刻了两个响应：

```json
// /rpc/get-account-status
{"code":0,"msg":"success","data":{"account":"","status":2,"connectEntitlement":null}}

// /api/v1/fn/status
{"result":"succ","data":{"status":"closed"}}
```

补桩后 `/sys/info` 回到“未登录飞牛账号”的正常响应；OAuth 登录仍不可用（只实现了 GetStatus）。原版 Web 前端只请求 `/sys/config`，不请求 `/sys/info`，所以曲库、扫描和播放都不受影响；这个接口主要给需要系统信息/权益的客户端（官方手机 App）用。

### HTTP 接口

前缀是 `/music/api/v1/`（`InitRoute` 先注册了 `/music` 组），完整路由见 `reference/api-routes.txt`。支持 mp3 / flac / wav / aac / ogg / ape / dsf / dff / dts / tta / musepack。`enable-dev-apis=false` 的构建不注册 `fn/status`、`rejudge/album`、`search/artists`、`track/detail`、`track/lyrics`、`track/search` 等开发路由。

### broker 协议

```
43 50 52 54 "CPRT" | 01 00 | 98 55 ad 47 03 62 06 00 | appidLen(2) uuidLen(2) bodyLen(2) | 10B 保留 | appid | uuid | body
body = {"data":{"req":"com.trim.rpcbroker.apply","reqid":"...","pid":9,"services":[...]}}
```

响应必须是 `result:"succ"` 并带服务清单（每项 `id/name/ip/uds/type/token`），帧头原样回显，只改 body 长度：

```json
{"data":{"data":[{"id":"com.trim.main","name":"TRIM Service","ip":"","uds":"/run/trim_srv.socket","type":1,"token":"reserved"}, ...],"reqid":"...","result":"succ","rev":"0.1","req":"com.trim.rpcbroker.apply"}}
```

其余响应格式：

```json
// getUserId
{"data":{"data":{"uid":986},"reqid":"...","result":"succ","rev":"0.1","req":"com.trim.usersrv.getUserId"}}

// getAppAuthorizedDir
{"data":{"data":[{"path":"/volXX/<volume-id>","storageType":2,"address":"<storage-host>","comment":"/","proto":"http","type":1,"username":"...","uname":"...","port":6060,"cloudStorageType":0}],"reqid":"...","result":"succ","rev":"0.1","req":"com.trim.filestor.getAppAuthorizedDir"}}

// media.audioInfo（HTTP，顶层 info，不是 data.info）
{"info":[{"index":0,"codecName":"pcm_s16le","sampleRate":44100,"bitsPerSample":16,"channels":1,"bitrate":705600,"duration":3,"durationUS":3005000}],"result":"succ","reqid":"N/A"}
```

## 数据与路径

| 内容 | 路径 |
| --- | --- |
| 主库 | `$CWD/db/music.db`（SQLite，WAL） |
| 搜索索引 | `$TRIM_PKGMETA/search-index/{track,album,artist,playlist}`（bleve） |
| 歌词 | `$TRIM_PKGMETA/lyric-sqlite/lyric-XX.db`，16 个分片 |
| 封面 | `/data/meta/cover/<track\|album\|artist>/<guid前2位>/<coverGUID>`，缩略图为同目录 `<coverGUID>_w<size>.jpg` |
| 转码缓存 | `/data/cache/transcode/media/<sha1>` |
| manifest | `/var/apps/trim.music/manifest`（Docker 用 `runtime/manifest`） |

Docker 里 `$TRIM_PKGMETA` 是 `/data/meta`。

关键表：`user` / `user_token` / `shared_library` / `audio_file` / `track` / `album` / `artist` / `playlist` / `playlist_track` / `favorite_track` / `play_history` / `lyric`。`shared_library.path` 是音乐库根目录，带 `UNIQUE`，改音乐库位置就是改这里。

`track/metadata` 保存（`musicService.UpdateTrackMetadata`）只更新 SQLite 和 bleve 索引，不写回音频文件的 ID3/Vorbis 标签。

## 配置

配置键来自二进制里的 viper 定义，但**配置文件完全不生效**，只能走环境变量；映射规则是下划线转点，所以带连字符的键设不进去。

```
infra.db.sources.*
infra.logger.{level,path,caller,console,info.*,error.*}
infra.pprof.{enabled,address}
infra.trim-rpc.{appid,appkey,service-ids,disabled}
infra.web.{mode,sign-check-mode,sign-validate-enabled,allow-ignore-sign-validate,backend-api-key,frontend-api-key,limit-timeout-minute}
app.{appdata-path,enable-dev-apis}
```

环境变量确认可用：`INFRA_LOGGER_PATH`、`TRIM_API_TOKEN`（后者只要求非空，桩不校验）。Dockerfile 固化 `INFRA_LOGGER_PATH` / `TRIM_API_TOKEN`，并用 `MUSIC_PATH` 指定容器内音乐目录为 `/vol1/1000/music`。启动时只检查该目录是否存在，不存在则 entrypoint 和桩都会报错退出；用户只需配置宿主机挂载。

## 认证

- 接口：`user/password-login`、`user/auth-login`（飞牛 OAuth）、`user/temp-token`
- token 存 `user_token(token, device_id, expired_at)`，按设备维度唯一；cookie 名是 `music-token`
- 首次安装走 `initialization/state -> prepare -> confirm` 建管理员，密码 bcrypt cost 12；`prepare` 要飞牛 OAuth code，离线调不通
- `bootstrap.py` 因此绕过接口直接写库：`app_state` 置 `initialized`，`user` 表插入管理员（密码先 sha256 再 bcrypt cost 12）
- 管理员固定创建为 `admin` / `password`，只在库里没有 active 管理员时创建；用户名和密码都能在页面里改，环境变量不参与
- 登录页始终显示「使用 NAS 登录」，前端按 `sys/config` 的 `nasOAuth.clientId`（二进制默认 `EDDLUH2WLY`）拼 `${nasOAuth.url || location.origin}/signin?client_id=...`；独立部署没有账号服务，会落到 nginx。`runtime/html/signin.html` 挂在 `/signin` 上做说明页，引导改用账号密码登录。
- `TRIM_API_TOKEN` 是 app 访问 open gateway 的出站 Bearer，只在容器内 Unix socket 使用，不是入口鉴权。
- HTTP 入口鉴权取 cookie `music-token`，也接受 `Authorization` 里的原始 token。`account.Init` 在服务启动时一次性把 `user_token` 表加载进内存缓存；运行期通过登录接口新建的 token 会同步进缓存。
- token 有效期 30 天，存在 `user_token.expired_at`，服务端每次请求都会校验过期时间。

## 扫描与授权目录

扫描要过 broker、opengateway、usersrv/filestor、mediasrv 四层，全部打通后 `accessStatus` 从 3 变 0，`shared-library/scan` 才会真正落库。

前端文件选择器按**路径前缀**给授权目录分类，只有 `/volN…` 形式（N≥1，深度 ≥4）才算“存储空间”。选择器展开目录走 `app-center/authed-dir/sub/list`，后端直接读文件系统，不需要额外桩。`runtime/html/folder.html` 是“授权文件夹”弹窗的兜底页，正常流程用不到。目录固定由 `MUSIC_PATH` 挂载，页面只列出已授权目录，点“知道了”按 cancel 回传并关窗。

`shared-library/scan` 返回 `code:0` 但索引不出曲目时，通常是某个桩的 `accessStatus` 没归零，不是扫描本身的问题。

全库扫描走 `scanner.scanSharedLibrary`，会对比库内记录并调用 `MarkPhysicalFileDeletedByID`，所以删除和改名也能靠扫描落库。

### 目录监听

官方 App 不自己遍历目录，也不在 App 内递归注册子目录；它只对每个音乐库根目录调用 `file-monitor-client-go.WatchDirectory(root, 0x400007c8)`，由飞牛系统的 file-monitor 服务负责递归监听和事件上报。`OnDirCreated` 只打日志，不会在 App 侧补 watch，所以服务端必须自己处理新目录。

file-monitor 走 ZMQ IPC：

- `/run/trim_message/trim.service.file.monitor.cmd`：客户端 REQ，服务端 bind REP。
- `/run/trim_message/trim.service.file.monitor.msg`：客户端 SUB，服务端 bind PUB；订阅空 topic，收发超时 2000ms。
- 命令帧：`uint32 type | uint32 level | data`，`type=101`、`level=0`，`data` 是 FlatBuffers `Command`。
- `Command`：field 0 int16 操作（`2` 添加监听、`5` 移除监听）、field 1 int16 0、field 2 uint32 inotify mask、field 3/4 uint32 0、field 5 string 目录路径。
- App 注册的 mask 是 `0x400007c8`：`IN_ISDIR | IN_DELETE_SELF | IN_DELETE | IN_CREATE | IN_MOVED_TO | IN_MOVED_FROM | IN_CLOSE_WRITE`。
- 事件是 FlatBuffers `Event`：field 4 `folders:[string]`、field 6 `files:[string]`、field 8 `records:[MaskRecord]`；`MaskRecord` 为 12 字节 struct：`folderIdx:uint16 | fileIdx:uint16 | mask:uint32 | pid:uint32`，App 用 `folders[folderIdx] + "/" + files[fileIdx]` 拼路径。
- 客户端有 200ms 的 `MoveEventMerger`，桩先发原始 inotify 事件即可。

`0x400007c8` 里的 `IN_ISDIR` 是事件标志，不是合法的 `inotify_add_watch` mask，注册 watch 前要剥掉；不剥会导致 `EINVAL`。inotify 本身不提供触发进程 pid，`MaskRecord.pid` 填 0 即可。

本项目用 `runtime/filemonitor.py` 补齐 file-monitor：bind 上述 REP/PUB socket，用 inotify 递归监听目录，子目录创建或移入时补 watch，目录移出或删除时清理 watch，并发布原始 inotify mask。运行时链接 Debian bookworm 的 libzmq 4.3.4；`entrypoint.sh` 只给 `/app/trim-music` 设置 `LD_PRELOAD=/usr/local/lib/libzmq_version_shim.so`，用 `runtime/zmq_version_shim.c` 覆盖 `zmq_version()` 返回值的断言，实际 socket 和收发仍走 4.3.4。

## 封面缩略图

飞牛 `imagesrv` 是 1 MB 的 C++ 程序，依赖 `/usr/trim/lib/imagesrv`（36 MB，ImageMagick/libheif/libraw/libexiv2）和 mediasrv 的 FFmpeg 库，还通过 rpcbroker 的注册协议通信；整棵 `/usr/trim/lib` 有 478 MB，搬过来性价比很低，而且会把专有二进制带进项目。

因此在 `trimsrv.py` 里用 Pillow 实现了 `com.trim.imagesrv.image.resize`：按 `shorterLength` / `longerLength` 等比缩放，透明图铺白底，JPEG 按 `jpgQuality` 存。桩不校验尺寸、不判断原图大小、也不缓存；`output` 是 app 用 `os.CreateTemp` 在同目录建的临时文件，桩写完由 app 校验后 `os.rename` 成 `<coverGUID>_w<size>.jpg`。

缓存全在 app 侧（`filestore.CoverIDToThumbFSPath`）：

- `size` 为 0 或 2000 时直接返回原图，不生成缩略图；其它尺寸用 `<原图>_w<size>.jpg`。
- 只对固定档位 `120 / 160 / 200 / 400 / 600 / 800 / 1024 / 1600 / 2000` 生成缩略图；其它值（如 512）直接返回原图，不生成也不缓存。
- 不放大：请求尺寸大于原图短边时直接返回原图，不写 `_w<size>.jpg`。例如 640×564 的封面请求 600 返回原图，请求 400 才生成缩略图。
- 先 `PathExists`，命中直接返回；未命中走 `singleflight`，同一张图并发只生成一次。
- 生成链路 `generateCoverThumb` → `imagesrv.GenJpegThumbnail`（`CreateTemp` → RPC → `inspectImage` → `rename`），失败回退原图。
- 桩只在缓存未命中时被调用。

响应头带 `Cache-Control: public, max-age=2592000, immutable` 和 `ETag: "<path>-<size>"`，浏览器也会缓存 30 天；封面 GUID 变了 URL 就变，不会读到旧图。

## 转码与版本信息

`/sys/config` 的 `serverVersion` 来自 manifest 的 `version`（Docker 里是 `runtime/manifest`，当前 `1.1.19`）；`mediasrvVersion` 来自 `media.version`，固定返回 `0.8.43`。

没有搬 NAS 的 mediasrv（290 MB、只监听 TCP 9528、无 GPU 时探测约 2 分钟、还需要 unix→TCP 桥），而是在 `runtime/mediasrv.py` 里用镜像自带的 ffmpeg 生成同样的 FLAC-in-fMP4 HLS：

```
POST /api/v1/media
  {"req":"media.getMusicPlayLink","file":...,"audioIndex":0,
   "audioEncoder":"flac","channels":2,"bitrate":320000,
   "startTimestamp":0,"endTimestamp":-1}
  -> {"result":"succ","playLink":"/media/<sha1>/preset.m3u8","hlsTime":2}

GET /media/<sha1>/init.mp4      -> video/mp4
GET /media/<sha1>/00000.m4s     -> video/iso.segment（支持 Range）
POST /api/v1/media
  {"req":"media.record"}        -> {"result":"succ"}   # 心跳
POST /api/v1/media
  {"req":"media.quit"}          -> {"result":"succ"}   # 退出
```

ffmpeg 关键参数：`-map 0:<audioIndex> -c:a flac -strict -2 -f hls -hls_time 2 -hls_playlist_type vod -hls_segment_type fmp4`。`media.quit` 后 30 秒删除缓存，后台 janitor 每 10 分钟清一次闲置超过 2 小时的缓存（HLS 请求会刷新目录 mtime）。

下载转码复用同一套 ffmpeg：`addTranscodingMusic` 按 `output` 扩展名选择编码器（`.flac`→FLAC、`.mp3`→320k MP3、`.m4a/.aac`→AAC、`.wav`→PCM、`.ogg`→Vorbis、`.opus`→Opus），`startTimestamp` / `endTimestamp` 单位是秒；`queryTranscodingMusic` 返回 `percent`，100 即完成；`cancelTranscodingMusic` 终止进程并删除输出。实测 high 下载 30 MB FLAC、standard 下载 8.8 MB MP3，ffprobe 时长 221 秒，delete 后文件和会话都被清理。

## 云刮削

走飞牛官方接口 `https://musicsvc.fnnas.com`，Docker 环境下可直接使用，不依赖 NAS 系统服务，服务端也不会识别出 Docker / 非官方部署。

```
POST /api/v1/search/tracks/best
  {"path":"/vol1/1000/music/xxx.m4a","sourceType":2,"hash":"<audio_file.hash>",
   "metadata":{"trackName":"...","artistNames":["..."],"durationMs":0,"albumName":"..."}}
  -> {"code":0,"data":{...}}      # 无候选时 data:null
```

- `path` 必填，其余字段可省略；`trackName` + `artistNames` 决定匹配准确度，`hash` 用于辅助匹配。
- 命中后 app 会继续 `GET /detail/artist/<id>`、`GET /detail/album/<id>`、`GET /detail/lyrics/<id>`、`POST /search/lyrics/best`。
- `path` 是数据库里的容器内绝对路径，官方 NAS 上是 `/vol1/1000/music/...`（`1000` 是用户 ID）；本项目把宿主目录挂到同一位置，所以请求里的 path 与官方一致。服务端不校验路径前缀，只用于匹配。

### 请求签名

所有请求都要带 `authx` 头：

```
nonce=<6位随机>&timestamp=<Unix毫秒>&sign=<md5>

sign    = md5_hex(f"{signKey}_{URL.Path}_{nonce}_{timestamp}_{content}_{apiKey}")
content = md5_hex(请求体)   # GET 时为排序后 query 的 md5，无参数是 md5("")
```

非前端（app 后端）固定凭据：

```
signKey = Pn2u9sYpBC77RZtLcRxYoCm8DBQpuj
apiKey  = B667D8DA-AEFD-4D28-8767-C69228300557
```

两个值都在官方二进制里；换成随机 apiKey 会返回 `invalid sign`。前端那对凭据（`NDzZ...` + 运行时 apiKey）搜索接口不接受。

### 文件 hash

`audio_file.hash` 不是整文件 SHA256。`core/helper.CalculateFileHash` 按文件大小分两条路：

- **≥ 64 KB**：取前 64 KB + 后 64 KB（固定 128 KB 样本，64–128 KB 的文件中间会重叠，不去重），按小端 uint64 逐字累加，加上文件字节数并对 2^64 取模，转小写十六进制字符串。
- **< 64 KB**：对整个文件做 SHA256，取小写十六进制字符串。`getFileBlockHashByFile` 对 <64 KB 直接返回 `File is too small`，所以走这条。

两条路最后都把这个十六进制字符串再做一次 SHA256，输出小写十六进制。边界是 `size >= 65536` 走抽样。

```python
import hashlib
import os

def calculate_file_hash(path):
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        if size < 65536:
            inner = hashlib.sha256(f.read()).hexdigest()  # 整文件
        else:
            sample = f.read(65536)
            f.seek(-65536, os.SEEK_END)
            sample += f.read(65536)
            s = sum(int.from_bytes(sample[i:i+8], "little")
                    for i in range(0, len(sample), 8))
            s = (s + size) & 0xFFFFFFFFFFFFFFFF
            inner = format(s, "x")
    return hashlib.sha256(inner.encode()).hexdigest()
```

小文件的结果等价于 `sha256(hex(sha256(file)))`。

## 版本同步

官方发版后把 `/usr/local/apps/@appcenter/trim.music` 重新同步到 `src/` 即可（排除 macOS 的 `._*` AppleDouble 文件）。`1.0.10 -> 1.1.19` 的差异是：新二进制、前端 chunk 更新、新增 `sqlite_v5.sql`（`lyric.path` 列）；`runtime/` 不需要改，数据库由二进制启动时自动迁移（旧库 `v4 -> v5`，新库 `v -> v2 -> v3 -> v4 -> v5`）。

## 不要重复尝试

- **NOP 掉 `defaultInit`**：可以省掉 broker 桩，但要改二进制，和“不动官方文件”的原则冲突，而且桩已经够用。
- **保留飞牛宿主**：只把数据层搬进容器，nginx 反代到宿主机上的 socket；依赖 NAS 常开，失去“脱离飞牛系统”的意义。
- **搬宿主二进制**：imagesrv / mediasrv 能在 Debian 里跑，但要带上百 MB 的 `/usr/trim/lib` 和一批编解码依赖，还会把专有二进制带进项目。
