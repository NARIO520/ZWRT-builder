#!/usr/bin/env bash
# 清理 dl/ 下的下载残片：0 字节文件，或小体积（<64 KiB）的 HTML / 404 错误页。
# 不按「小于 1024 字节」删，避免误伤合法小文件（.sha256、小补丁等）。
#
# 由 build-firmware.yml 的「下载源码包」与「编译仅软件源包」两步 source 复用，
# 保证两处判断逻辑只有一份：
#   source "$GITHUB_WORKSPACE/cfg/scripts/clean_dl_junk.sh"
# 调用前需已 cd 到源码树根目录（存在 dl/ 子目录）。

clean_dl_junk() {
  local f n=0
  while IFS= read -r -d '' f; do
    # 三条特征都要求行首（允许前导空白）：HTML 文档开头 / 404 Not Found / HTTP/x.y 404，
    # 避免二进制小文件正文里恰好出现这串字符时被误删
    if [ ! -s "$f" ] || grep -aqiE '^[[:space:]]*(<(!doctype[[:space:]]+html|html)|404[[:space:]]+not[[:space:]]+found|http/[0-9.]+[[:space:]]+404)' "$f"; then
      rm -f -- "$f"
      n=$((n + 1))
    fi
  done < <(find dl -type f -size -64k -print0 2>/dev/null)
  [ "$n" -eq 0 ] || echo "[i] 已清理 $n 个下载残片（空文件或错误页）"
}
