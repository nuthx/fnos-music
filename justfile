set dotenv-load := true

_default:
    @just --list --unsorted

# 构建镜像并启动
dev: build start

# 构建镜像
build:
    docker build -t fnos-music:latest .

# 启动
start:
    -docker rm -f fnos-music
    docker run -d --name fnos-music \
        --platform linux/amd64 \
        -p "8080:8080" \
        -v "${HOST_MUSIC_PATH:?请先填写 HOST_MUSIC_PATH}:/vol1/1000/music:ro" \
        -v fnos-music-data:/data \
        --restart unless-stopped \
        fnos-music:latest
