#!/usr/bin/env python3
"""Generate the static GitHub Pages portal for ZWRT-builder.

Outputs inside <site_dir>:
  - index.html             Interactive dashboard:
                             1. Build & remote commit SHA comparison (fxfall/ZWRT + ZWRT-builder)
                             2. Latest firmware downloads across all ZWRT devices (incl. mt76/ath12k)
                             3. Online APK repository quick-setup instructions & feed list
                             4. Searchable collapsible package directory tree with direct single-file downloads
  - releases.json          Structured latest-firmware-per-device & recent releases metadata
  - packages-tree.json     Structured directory tree of all .apk & packages.adb files
  - zwrt-builder.list      APK repositories list (pre-configured in firmware at /etc/apk/repositories.d/zwrt-builder.list)
  - <feed_dir>/index.html  Static directory listing for every feed folder (prevents 404 on direct browse)
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024.0 or unit == "GiB":
            return f"{int(size)} B" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"


def github_get_json(url: str, token: str | None = None, timeout: int = 15) -> Any | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ZWRT-builder-pages-generator",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[WARN] GitHub API request failed ({url}): {exc}", file=sys.stderr)
        return None


def extract_upstream_sha(rel: dict[str, Any]) -> str:
    body = rel.get("body") or ""
    m = re.search(r"fxfall/ZWRT/commit/([0-9a-fA-F]{7,40})", body)
    if m:
        return m.group(1)
    tag = rel.get("tag_name") or ""
    m = re.search(r"-([0-9a-fA-F]{7,12})$", tag)
    if m:
        return m.group(1)
    return ""


def collect_latest_firmware(
    devices: list[dict[str, Any]],
    releases: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Match GitHub Release assets to each device (+ Wi-Fi driver variant)."""
    # Filter out draft and toolchain-cache prerelease
    fw_releases = [
        r
        for r in releases
        if not r.get("draft")
        and (r.get("tag_name") or "") != "toolchain-cache"
        and not (r.get("tag_name") or "").startswith("toolchain-")
    ]
    # Ensure newest first by published_at / created_at
    fw_releases.sort(
        key=lambda r: r.get("published_at") or r.get("created_at") or "",
        reverse=True,
    )

    # Precompile exact boundary regexes per device slug:
    # 1. Repackaged single-bundle archive: zwrt-<slug>[-mt76|-mtwifi][-<sha>].zip
    # 2. Legacy raw firmware images: ...-<slug>-(mt76-|mtwifi-)?(squashfs-sysupgrade.bin|initramfs.itb)
    slug_patterns: list[tuple[dict[str, Any], re.Pattern[str], re.Pattern[str]]] = [
        (
            d,
            re.compile(
                rf"^zwrt-{re.escape(d['slug'])}(?:-(mt76|mtwifi))?(?:-[0-9a-fA-F]{{7,12}})?\.zip$"
            ),
            re.compile(
                rf"-{re.escape(d['slug'])}-(?:(mt76|mtwifi)-)?(squashfs-sysupgrade\.bin|initramfs\.itb)$"
            ),
        )
        for d in devices
    ]

    # Key: (slug, wifi_variant) -> dict with bundle / sysupgrade / initramfs / release meta
    latest_map: dict[tuple[str, str], dict[str, Any]] = {}

    recent_summary: list[dict[str, Any]] = []
    for rel in fw_releases:
        tag = rel.get("tag_name") or ""
        rel_url = rel.get("html_url") or ""
        pub = rel.get("published_at") or rel.get("created_at") or ""
        up_sha = extract_upstream_sha(rel)
        assets = rel.get("assets") or []

        fw_asset_count = 0
        sha256_url = ""
        for a in assets:
            aname = a.get("name") or ""
            aurl = a.get("browser_download_url") or ""
            if aname == "sha256sums.txt":
                sha256_url = aurl
            if (aname.startswith("zwrt-") and aname.endswith(".zip")) or aname.endswith((".bin", ".itb")):
                fw_asset_count += 1

        if len(recent_summary) < 12 and fw_asset_count > 0:
            recent_summary.append(
                {
                    "tag": tag,
                    "title": rel.get("name") or tag,
                    "url": rel_url,
                    "published_at": pub,
                    "upstream_sha": up_sha,
                    "firmware_count": fw_asset_count,
                    "sha256_url": sha256_url,
                }
            )

        for a in assets:
            aname = a.get("name") or ""
            is_zip = aname.startswith("zwrt-") and aname.endswith(".zip")
            is_raw = aname.endswith((".bin", ".itb"))
            if not (is_zip or is_raw):
                continue
            aurl = a.get("browser_download_url") or ""
            asize = int(a.get("size") or 0)

            for dev, zip_pat, raw_pat in slug_patterns:
                if is_zip:
                    m = zip_pat.match(aname)
                    if not m:
                        continue
                    wifi_var = m.group(1) or "none"
                    kind = "bundle"
                else:
                    m = raw_pat.search(aname)
                    if not m:
                        continue
                    wifi_var = m.group(1) or "none"
                    kind = "sysupgrade" if m.group(2).endswith(".bin") else "initramfs"

                key = (dev["slug"], wifi_var)
                entry = latest_map.get(key)
                if entry is None:
                    entry = {
                        "tag": tag,
                        "release_url": rel_url,
                        "published_at": pub,
                        "upstream_sha": up_sha,
                        "sha256_url": sha256_url,
                        "bundle": None,
                        "sysupgrade": None,
                        "initramfs": None,
                    }
                    latest_map[key] = entry
                # Only attach files from the newest release for this (slug, wifi_var)
                if entry["tag"] == tag and entry[kind] is None:
                    entry[kind] = {
                        "name": aname,
                        "size": asize,
                        "size_human": human_size(asize),
                        "url": aurl,
                    }
                break

    # Build ordered inventory rows for all devices (mt76 rows for MT7916 Wi-Fi boards)
    inventory: list[dict[str, Any]] = []
    for dev in devices:
        variants = ["mt76"] if dev["wifi"] else ["none"]
        wifi_builtin = dev.get("wifi_builtin") or ""
        for v in variants:
            rec = latest_map.get((dev["slug"], v))
            inventory.append(
                {
                    "slug": dev["slug"],
                    "name": dev["name"],
                    "category": dev["category"],
                    "wifi_capable": bool(dev["wifi"] or wifi_builtin),
                    "wifi_variant": wifi_builtin if (v == "none" and wifi_builtin) else v,
                    "has_sysupgrade": dev["has_sysupgrade"],
                    "tested_by_maintainer": dev["tested_by_maintainer"],
                    "note": dev["note"],
                    "latest": rec,
                }
            )
    return inventory, recent_summary


def build_package_tree(site_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Scan targets/ and packages/ under site_dir and return a nested tree + flat feed stats."""
    feeds: list[dict[str, Any]] = []

    def scan_dir(path: Path, rel: str) -> dict[str, Any] | None:
        children_dirs: list[dict[str, Any]] = []
        files: list[dict[str, Any]] = []
        total_files = 0
        total_bytes = 0

        for item in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if item.name == "index.html":
                continue
            item_rel = f"{rel}/{item.name}" if rel else item.name
            if item.is_dir():
                sub = scan_dir(item, item_rel)
                if sub is not None:
                    children_dirs.append(sub)
                    total_files += sub["file_count"]
                    total_bytes += sub["total_bytes"]
            elif item.is_file() and (item.name.endswith(".apk") or item.name == "packages.adb"):
                st = item.stat()
                files.append(
                    {
                        "name": item.name,
                        "path": item_rel,
                        "size": st.st_size,
                        "size_human": human_size(st.st_size),
                        "is_apk": item.name.endswith(".apk"),
                    }
                )
                total_files += 1
                total_bytes += st.st_size

        if total_files == 0:
            return None

        if any(f["name"] == "packages.adb" for f in files):
            apk_cnt = sum(1 for f in files if f["is_apk"])
            feeds.append(
                {
                    "dir": rel,
                    "index_path": f"{rel}/packages.adb",
                    "browse_path": f"{rel}/index.html",
                    "apk_count": apk_cnt,
                    "total_bytes": total_bytes,
                    "total_human": human_size(total_bytes),
                }
            )

        return {
            "name": path.name,
            "path": rel,
            "file_count": total_files,
            "total_bytes": total_bytes,
            "total_human": human_size(total_bytes),
            "dirs": children_dirs,
            "files": files,
        }

    root_dirs: list[dict[str, Any]] = []
    grand_files = 0
    grand_bytes = 0
    for top in ("targets", "packages"):
        p = site_dir / top
        if p.is_dir():
            node = scan_dir(p, top)
            if node is not None:
                root_dirs.append(node)
                grand_files += node["file_count"]
                grand_bytes += node["total_bytes"]

    tree = {
        "name": "/",
        "path": "",
        "file_count": grand_files,
        "total_bytes": grand_bytes,
        "total_human": human_size(grand_bytes),
        "dirs": root_dirs,
        "files": [],
    }
    feeds.sort(key=lambda x: x["dir"])
    return tree, feeds


def write_directory_indexes(site_dir: Path, node: dict[str, Any], base_url: str) -> None:
    """Write lightweight static index.html pages inside each feed directory so direct URLs never 404."""
    for sub in node.get("dirs", []):
        write_directory_indexes(site_dir, sub, base_url)

    files = node.get("files", [])
    rel = node.get("path", "")
    if not rel or not files:
        return

    out_path = site_dir / rel / "index.html"
    depth = len(rel.split("/"))
    home_rel = "../" * depth + "index.html"

    rows = []
    for f in files:
        fname = html.escape(f["name"])
        badge = '<span class="b-apk">APK</span>' if f["is_apk"] else '<span class="b-idx">INDEX</span>'
        rows.append(
            f'<tr><td>{badge} <a href="{fname}" download>{fname}</a></td>'
            f'<td class="sz">{html.escape(f["size_human"])}</td>'
            f'<td><a class="dl" href="{fname}" download>下载</a></td></tr>'
        )

    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Index of /{html.escape(rel)} — ZWRT-builder</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 980px; margin: 2rem auto; padding: 0 1rem; color: #1f2328; line-height: 1.5; }}
    h1 {{ font-size: 1.35rem; border-bottom: 1px solid #d0d7de; padding-bottom: .4rem; }}
    a {{ color: #0969da; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 1rem; font-size: .92rem; }}
    th, td {{ border-bottom: 1px solid #eaeef2; padding: .45rem .6rem; text-align: left; }}
    th {{ background: #f6f8fa; }}
    .sz {{ color: #57606a; white-space: nowrap; font-variant-numeric: tabular-nums; }}
    .b-apk, .b-idx {{ display: inline-block; font-size: .7rem; padding: .05rem .35rem; border-radius: 4px; margin-right: .35rem; font-weight: 600; }}
    .b-apk {{ background: #ddf4ff; color: #0969da; }}
    .b-idx {{ background: #fff8c5; color: #9a6700; }}
    .dl {{ font-size: .85rem; }}
    .bar {{ display: flex; justify-content: space-between; align-items: center; gap: 1rem; flex-wrap: wrap; }}
    input {{ padding: .4rem .65rem; border: 1px solid #d0d7de; border-radius: 6px; width: 260px; max-width: 100%; }}
  </style>
</head>
<body>
  <div class="bar">
    <h1><code>/{html.escape(rel)}/</code> ({len(files)} 个文件 · {html.escape(node["total_human"])})</h1>
    <div><a href="{home_rel}">← 返回首页</a></div>
  </div>
  <input id="q" type="search" placeholder="筛选当前目录文件名..." autocomplete="off">
  <table>
    <thead><tr><th>文件名</th><th>大小</th><th>操作</th></tr></thead>
    <tbody id="tb">{''.join(rows)}</tbody>
  </table>
  <script>
    const q = document.getElementById('q');
    const trs = Array.from(document.querySelectorAll('#tb tr'));
    q.addEventListener('input', () => {{
      const v = q.value.trim().toLowerCase();
      for (const tr of trs) tr.style.display = !v || tr.textContent.toLowerCase().includes(v) ? '' : 'none';
    }});
  </script>
</body>
</html>
"""
    out_path.write_text(page, encoding="utf-8")


def render_index_html(meta: dict[str, Any], feeds: list[dict[str, Any]], base_url: str) -> str:
    esc = html.escape
    total_apks = sum(f["apk_count"] for f in feeds)
    feed_rows = []
    for f in feeds:
        feed_rows.append(
            f'<tr>'
            f'<td><a href="{esc(f["browse_path"])}"><code>{esc(f["dir"])}/</code></a></td>'
            f'<td><a href="{esc(f["index_path"])}" download><code>packages.adb</code></a></td>'
            f'<td>{f["apk_count"]}</td>'
            f'<td class="mono">{esc(f["total_human"])}</td>'
            f'</tr>'
        )

    builder_repo = meta["builder_repo"]
    upstream_repo = meta["upstream_repo"]
    upstream_branch = meta.get("upstream_branch") or "next"
    zwrt_sha = meta["zwrt_sha"]
    zwrt_short = zwrt_sha[:8]
    remote_sha = meta.get("remote_zwrt_sha") or ""
    remote_short = remote_sha[:8] if remote_sha else "N/A"
    builder_sha = meta["builder_sha"]
    builder_short = builder_sha[:8] if builder_sha else "local"
    builder_ref = meta["builder_ref"]
    run_url = meta.get("run_url") or f"https://github.com/{builder_repo}/actions"
    run_id = meta.get("run_id") or "-"

    device_count = meta.get("device_count", 17)
    untested_count = meta.get("untested_device_count", max(device_count - 1, 0))
    mt76_count = meta.get("mt76_device_count", 7)
    initial_meta_json = json.dumps(meta, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ZWRT-builder — 最新固件与 APK 软件源</title>
  <style>
    :root {{
      --bg: #ffffff; --bg-alt: #f6f8fa; --border: #d0d7de; --text: #1f2328; --muted: #57606a;
      --accent: #0969da; --ok-bg: #dafbe1; --ok-fg: #1a7f37;
      --warn-bg: #fff8c5; --warn-fg: #9a6700; --warn-bd: #d4a72c;
      --mt76-bg: #ddf4ff; --mt76-fg: #0969da;
      --tag-bg: #eff1f3; --tag-fg: #424a53;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      max-width: 1140px; margin: 0 auto; padding: 1.5rem 1rem 3.5rem;
      color: var(--text); background: var(--bg); line-height: 1.55;
    }}
    header {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: .75rem; border-bottom: 1px solid var(--border); padding-bottom: .75rem; }}
    h1 {{ margin: 0; font-size: 1.65rem; }}
    h2 {{ margin: 2rem 0 .75rem; font-size: 1.25rem; border-bottom: 1px solid var(--border); padding-bottom: .35rem; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .5rem; }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    code, pre, .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    code {{ background: var(--bg-alt); padding: .12rem .35rem; border-radius: 5px; font-size: .88em; }}
    pre {{ background: var(--bg-alt); border: 1px solid var(--border); border-radius: 8px; padding: .85rem 1rem; overflow-x: auto; font-size: .88rem; position: relative; }}
    .muted {{ color: var(--muted); font-size: .9rem; }}
    .notice {{ background: var(--warn-bg); border: 1px solid var(--warn-bd); border-radius: 8px; padding: .85rem 1rem; margin: 1rem 0; font-size: .94rem; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: .85rem; margin: 1rem 0; }}
    .card {{ background: var(--bg-alt); border: 1px solid var(--border); border-radius: 8px; padding: .85rem 1rem; }}
    .card-title {{ font-size: .78rem; text-transform: uppercase; letter-spacing: .04em; color: var(--muted); margin-bottom: .35rem; font-weight: 600; }}
    .card-val {{ font-size: 1rem; font-weight: 600; display: flex; align-items: center; gap: .45rem; flex-wrap: wrap; }}
    .card-sub {{ font-size: .82rem; color: var(--muted); margin-top: .3rem; word-break: break-word; }}
    .badge {{ display: inline-block; padding: .1rem .45rem; border-radius: 999px; font-size: .75rem; font-weight: 600; vertical-align: middle; white-space: nowrap; }}
    .b-ok {{ background: var(--ok-bg); color: var(--ok-fg); }}
    .b-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
    .b-mt76 {{ background: var(--mt76-bg); color: var(--mt76-fg); }}
    .b-tag {{ background: var(--tag-bg); color: var(--tag-fg); }}
    .toolbar {{ display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; margin: .75rem 0; }}
    .btn {{
      display: inline-flex; align-items: center; gap: .3rem;
      padding: .35rem .7rem; border: 1px solid var(--border); border-radius: 6px;
      background: #fff; color: var(--text); font-size: .84rem; cursor: pointer; font-weight: 500;
    }}
    .btn:hover {{ background: var(--bg-alt); text-decoration: none; }}
    .btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
    .btn-sm {{ padding: .18rem .5rem; font-size: .78rem; }}
    .btn-dl {{ background: #f0f7ff; border-color: #b6d7ff; color: #0550ae; }}
    .btn-dl:hover {{ background: #ddf0ff; }}
    input[type="search"] {{
      padding: .42rem .75rem; border: 1px solid var(--border); border-radius: 6px;
      font-size: .9rem; min-width: 240px; flex: 1 1 260px; max-width: 420px;
    }}
    .table-wrap {{ overflow-x: auto; border: 1px solid var(--border); border-radius: 8px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: .9rem; }}
    th, td {{ padding: .55rem .7rem; border-bottom: 1px solid #eaeef2; text-align: left; vertical-align: top; }}
    th {{ background: var(--bg-alt); font-weight: 600; white-space: nowrap; }}
    tr:last-child td {{ border-bottom: none; }}
    tr.row-primary {{ background: #f6fffa; }}
    .dl-group {{ display: flex; flex-wrap: wrap; gap: .35rem; }}
    .tree-box {{ border: 1px solid var(--border); border-radius: 8px; padding: .6rem .85rem; background: #fff; }}
    details.tree-dir {{ margin: .25rem 0; }}
    details.tree-dir > summary {{
      cursor: pointer; padding: .3rem .4rem; border-radius: 6px; list-style: none;
      display: flex; align-items: center; gap: .45rem; font-weight: 600; user-select: none;
    }}
    details.tree-dir > summary::-webkit-details-marker {{ display: none; }}
    details.tree-dir > summary:hover {{ background: var(--bg-alt); }}
    details.tree-dir > summary::before {{ content: "▸"; display: inline-block; width: 1rem; color: var(--muted); transition: transform .12s; }}
    details.tree-dir[open] > summary::before {{ transform: rotate(90deg); }}
    .tree-children {{ margin-left: 1.25rem; border-left: 1px dashed #d8dee4; padding-left: .75rem; }}
    .tree-file {{
      display: flex; align-items: center; justify-content: space-between; gap: .6rem;
      padding: .26rem .45rem; border-radius: 5px; font-size: .86rem;
    }}
    .tree-file:hover {{ background: var(--bg-alt); }}
    .tree-file-left {{ display: flex; align-items: center; gap: .45rem; min-width: 0; overflow: hidden; }}
    .tree-file-name {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    .tree-file-right {{ display: flex; align-items: center; gap: .45rem; flex-shrink: 0; }}
    .tree-empty {{ padding: 1.2rem; text-align: center; color: var(--muted); }}
    mark {{ background: #fff0a8; padding: 0 2px; border-radius: 2px; }}
    details.recent-box {{ margin-top: .85rem; border: 1px solid var(--border); border-radius: 8px; padding: .5rem .85rem; }}
    details.recent-box > summary {{ cursor: pointer; font-weight: 600; padding: .2rem 0; }}
    .copy-toast {{ position: fixed; bottom: 1.25rem; right: 1.25rem; background: #1f2328; color: #fff; padding: .5rem .9rem; border-radius: 6px; font-size: .85rem; opacity: 0; pointer-events: none; transition: opacity .2s; z-index: 99; }}
    .copy-toast.show {{ opacity: 1; }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>ZWRT-builder 固件中心与在线 APK 软件源</h1>
      <div class="muted">基于 <a href="https://github.com/{esc(upstream_repo)}/tree/{esc(upstream_branch)}">{esc(upstream_repo)}@{esc(upstream_branch)}</a> · ImmortalWrt 25.12 · Linux <code>{esc(meta["kernel_version"])}</code> · <code>aarch64_cortex-a53</code></div>
    </div>
    <div class="toolbar" style="margin:0">
      <a class="btn" href="https://github.com/{esc(builder_repo)}">GitHub 仓库</a>
      <a class="btn" href="https://github.com/{esc(builder_repo)}/releases">全部 Releases</a>
      <a class="btn" href="https://github.com/{esc(builder_repo)}/actions">Actions 构建记录</a>
    </div>
  </header>

  <div class="notice">
    <strong>维护者实机持有声明：</strong>维护者本人<strong>仅持有并实机测试过 <code>ZTE ZXHN F7005MV3</code> (<code>zte_f7005mv3</code>)</strong> 一款设备。
    本仓库同时提供其余 {untested_count} 款 ZWRT 机型（含 SR1010 路由、其他无 Wi-Fi 光猫、{mt76_count} 款 MT7916 Wi-Fi 6 光猫的开源 <code>mt76</code> 驱动固件，以及 G7715V5 Wi-Fi 7 光猫的内置 <code>ath12k</code> 驱动固件），均为基于上游配置的自动云编译构建，<strong>维护者无对应真机且未经实机验证</strong>。刷机前请务必备份原厂闪存/校准分区并确认 TTL 救砖方案。
  </div>

  <!-- 1. Build & Remote Commit SHA Cards -->
  <section class="cards" aria-label="构建与远程版本状态">
    <div class="card">
      <div class="card-title">当前编译上游 Commit ({esc(upstream_repo)}@{esc(upstream_branch)})</div>
      <div class="card-val">
        <a href="https://github.com/{esc(upstream_repo)}/commit/{esc(zwrt_sha)}" title="{esc(zwrt_sha)}"><code>{esc(zwrt_short)}</code></a>
        <span class="badge b-mt76">{esc(upstream_branch)}</span>
        <span class="badge b-tag">Linux {esc(meta["kernel_version"])}</span>
      </div>
      <div class="card-sub">完整 SHA：<code>{esc(zwrt_sha)}</code><br>页面生成时间：<span id="build-time" data-iso="{esc(meta["built_at"])}">{esc(meta["built_at_display"])}</span></div>
    </div>

    <div class="card">
      <div class="card-title">远程上游最新 Commit ({esc(upstream_repo)}@{esc(upstream_branch)})</div>
      <div class="card-val">
        <a id="remote-sha-link" href="https://github.com/{esc(upstream_repo)}/commit/{esc(remote_sha or zwrt_sha)}"><code id="remote-sha-short">{esc(remote_short)}</code></a>
        <span id="remote-sync-badge" class="badge b-tag">检查中...</span>
        <button id="refresh-remote" class="btn btn-sm" type="button" title="从 GitHub API 实时刷新">刷新</button>
      </div>
      <div class="card-sub" id="remote-sha-detail">部署快照 SHA：<code>{esc(remote_sha or "未采集")}</code></div>
    </div>

    <div class="card">
      <div class="card-title">当前编译工作流 Commit ({esc(builder_repo)})</div>
      <div class="card-val">
        <a href="https://github.com/{esc(builder_repo)}/commit/{esc(builder_sha)}" title="{esc(builder_sha)}"><code>{esc(builder_short)}</code></a>
        <span class="badge b-tag">{esc(builder_ref)}</span>
        <a class="badge b-mt76" href="{esc(run_url)}">Run #{esc(str(run_id))}</a>
      </div>
      <div class="card-sub">完整 SHA：<code>{esc(builder_sha or "N/A")}</code><br>APK 来源 Job：<code>{esc(meta["profile"])}</code></div>
    </div>
  </section>

  <!-- 2. Latest Firmware Matrix -->
  <h2>
    <span>最新固件下载（全系 {device_count} 款 ZWRT 设备）</span>
    <span class="muted" id="fw-summary-count">加载中...</span>
  </h2>

  <div class="toolbar">
    <button class="btn active" data-fw-filter="all" type="button">全部</button>
    <button class="btn" data-fw-filter="tested" type="button">仅自持实测 (F7005MV3)</button>
    <button class="btn" data-fw-filter="pon-nowifi" type="button">无 Wi-Fi 光猫</button>
    <button class="btn" data-fw-filter="routers" type="button">DSA 路由器</button>
    <button class="btn" data-fw-filter="mt76" type="button">Wi-Fi 6 开源 mt76</button>
    <button class="btn" data-fw-filter="ath12k" type="button">Wi-Fi 7 开源 ath12k</button>
    <input id="fw-search" type="search" placeholder="搜索机型名称或 profile..." autocomplete="off">
  </div>

  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>设备 / Profile</th>
          <th>驱动与实测状态</th>
          <th>最新固件直链下载</th>
          <th>来源 Release / 上游 Commit</th>
        </tr>
      </thead>
      <tbody id="fw-tbody">
        <tr><td colspan="4" class="tree-empty">正在加载最新固件列表...</td></tr>
      </tbody>
    </table>
  </div>

  <details class="recent-box">
    <summary>查看最近发布的固件 Release 历史</summary>
    <div class="table-wrap" style="margin-top:.6rem">
      <table>
        <thead><tr><th>Release Tag</th><th>上游 Commit</th><th>固件文件数</th><th>发布时间</th><th>校验文件</th></tr></thead>
        <tbody id="recent-releases-tbody">
          <tr><td colspan="5" class="tree-empty">加载中...</td></tr>
        </tbody>
      </table>
    </div>
  </details>

  <!-- 3. Online APK Software Repository -->
  <h2>
    <span>在线 APK 软件源（编译时已预置到固件）</span>
    <span class="muted">共 {total_apks} 个 <code>.apk</code></span>
  </h2>
  <p class="muted" style="margin:.25rem 0 .6rem">
    本流水线固件编译时已预置软件源配置 <code>/etc/apk/repositories.d/zwrt-builder.list</code> 与对应签名公钥 <code>/etc/apk/keys/public-key.pem</code>，刷入后直接运行 <code>apk update</code> 即可按需安装。
  </p>
  <div class="toolbar" style="margin-bottom:.4rem">
    <button class="btn btn-sm" type="button" data-copy="apk update">复制更新命令</button>
    <button class="btn btn-sm" type="button" data-copy="wget -qO /etc/apk/repositories.d/zwrt-builder.list {esc(base_url)}/zwrt-builder.list &amp;&amp; apk update">复制重置软件源命令</button>
    <a class="btn btn-sm" href="zwrt-builder.list" download>下载 zwrt-builder.list</a>
    <a class="btn btn-sm" href="public-key.pem" download>下载 public-key.pem</a>
    <a class="btn btn-sm" href="releases.json">releases.json</a>
    <a class="btn btn-sm" href="packages-tree.json">packages-tree.json</a>
  </div>
  <pre># 固件已内置软件源与公钥，刷机后直接更新并按需安装：
apk update

# 如需手动覆盖/更新软件源列表：
wget -qO /etc/apk/repositories.d/zwrt-builder.list {esc(base_url)}/zwrt-builder.list &amp;&amp; apk update</pre>

  <div class="table-wrap">
    <table>
      <thead><tr><th>软件源目录（点击直接浏览）</th><th>索引文件</th><th>APK 数量</th><th>总大小</th></tr></thead>
      <tbody>{''.join(feed_rows)}</tbody>
    </table>
  </div>

  <!-- 4. Interactive Package Directory Tree -->
  <h2>
    <span>包目录树（单个包直接下载）</span>
    <span class="muted" id="tree-stats">加载中...</span>
  </h2>

  <div class="toolbar">
    <input id="pkg-search" type="search" placeholder="搜索包名或路径（按 / 聚焦，如 prism、lumen、kmod-fs、ddns）..." autocomplete="off">
    <button class="btn btn-sm" id="btn-expand-all" type="button">展开全部</button>
    <button class="btn btn-sm" id="btn-collapse-all" type="button">折叠全部</button>
    <label class="muted" style="display:inline-flex;align-items:center;gap:.3rem;cursor:pointer">
      <input type="checkbox" id="chk-apk-only" checked> 仅显示 <code>.apk</code>
    </label>
  </div>

  <div class="tree-box" id="pkg-tree">
    <div class="tree-empty">正在加载包目录树...</div>
  </div>

  <div class="copy-toast" id="toast">已复制到剪贴板</div>

  <script>
    const SITE_META = {initial_meta_json};
    const BASE_URL = {json.dumps(base_url)};

    function escHtml(s) {{
      return String(s ?? '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
    }}

    function fmtLocalTime(iso) {{
      if (!iso) return '-';
      const d = new Date(iso);
      if (isNaN(d.getTime())) return iso;
      return d.toLocaleString(undefined, {{ hour12: false }});
    }}

    function showToast(msg) {{
      const el = document.getElementById('toast');
      el.textContent = msg;
      el.classList.add('show');
      clearTimeout(el._t);
      el._t = setTimeout(() => el.classList.remove('show'), 1800);
    }}

    async function copyText(txt, label) {{
      try {{
        await navigator.clipboard.writeText(txt);
        showToast(label || '已复制到剪贴板');
      }} catch {{
        prompt('请手动复制:', txt);
      }}
    }}

    document.querySelectorAll('[data-copy]').forEach(btn => {{
      btn.addEventListener('click', () => copyText(btn.getAttribute('data-copy'), '已复制命令'));
    }});

    const bt = document.getElementById('build-time');
    if (bt && bt.dataset.iso) bt.textContent = fmtLocalTime(bt.dataset.iso);

    // --- 1. Live Remote Commit SHA Check ---
    function updateRemoteCard(remoteSha, msg, dateIso, isLive) {{
      const link = document.getElementById('remote-sha-link');
      const shortEl = document.getElementById('remote-sha-short');
      const badge = document.getElementById('remote-sync-badge');
      const detail = document.getElementById('remote-sha-detail');

      if (!remoteSha) {{
        shortEl.textContent = '未知';
        badge.className = 'badge b-tag';
        badge.textContent = '无法获取';
        return;
      }}
      const shortSha = remoteSha.slice(0, 8);
      link.href = `https://github.com/${{SITE_META.upstream_repo}}/commit/${{remoteSha}}`;
      shortEl.textContent = shortSha;

      const cur = SITE_META.zwrt_sha || '';
      if (cur && (remoteSha === cur || remoteSha.startsWith(cur) || cur.startsWith(remoteSha))) {{
        badge.className = 'badge b-ok';
        badge.textContent = isLive ? '与远程最新一致' : '部署时一致';
      }} else {{
        badge.className = 'badge b-warn';
        badge.textContent = '上游有新提交';
      }}

      let lines = [];
      lines.push(`完整 SHA：<code>${{escHtml(remoteSha)}}</code>`);
      if (msg) lines.push(`最新提交：${{escHtml(msg.split('\\n')[0].slice(0, 80))}}`);
      if (dateIso) lines.push(`提交时间：${{escHtml(fmtLocalTime(dateIso))}}`);
      if (cur && remoteSha !== cur) {{
        lines.push(`<a href="https://github.com/${{SITE_META.upstream_repo}}/compare/${{cur.slice(0,8)}}...${{shortSha}}">查看差异 Compare →</a>`);
      }}
      detail.innerHTML = lines.join('<br>');
    }}

    async function fetchRemoteHead() {{
      const badge = document.getElementById('remote-sync-badge');
      badge.className = 'badge b-tag';
      badge.textContent = '实时查询中...';
      try {{
        const branch = SITE_META.upstream_branch || 'next';
        const resp = await fetch(`https://api.github.com/repos/${{SITE_META.upstream_repo}}/commits/${{encodeURIComponent(branch)}}`, {{
          headers: {{ 'Accept': 'application/vnd.github+json' }}
        }});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        const data = await resp.json();
        updateRemoteCard(data.sha, data.commit?.message || '', data.commit?.committer?.date || '', true);
      }} catch {{
        updateRemoteCard(SITE_META.remote_zwrt_sha || '', SITE_META.remote_zwrt_msg || '', SITE_META.remote_zwrt_date || '', false);
      }}
    }}

    document.getElementById('refresh-remote').addEventListener('click', fetchRemoteHead);
    updateRemoteCard(SITE_META.remote_zwrt_sha || '', SITE_META.remote_zwrt_msg || '', SITE_META.remote_zwrt_date || '', false);
    fetchRemoteHead();

    // --- 2. Latest Firmware Table ---
    let FW_DATA = [];
    let FW_FILTER = 'all';

    function renderFirmwareTable() {{
      const tbody = document.getElementById('fw-tbody');
      const q = document.getElementById('fw-search').value.trim().toLowerCase();
      const filtered = FW_DATA.filter(row => {{
        if (FW_FILTER === 'tested' && !row.tested_by_maintainer) return false;
        if (FW_FILTER === 'pon-nowifi' && row.category !== 'pon-nowifi') return false;
        if (FW_FILTER === 'routers' && row.category !== 'routers') return false;
        if (FW_FILTER === 'mt76' && row.wifi_variant !== 'mt76') return false;
        if (FW_FILTER === 'ath12k' && row.wifi_variant !== 'ath12k') return false;
        if (q) {{
          const hay = `${{row.name}} ${{row.slug}} ${{row.wifi_variant}} ${{row.note}}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});

      const readyCount = filtered.filter(r => r.latest && (r.latest.bundle || r.latest.sysupgrade || r.latest.initramfs)).length;
      document.getElementById('fw-summary-count').textContent = `显示 ${{filtered.length}} 项（已发布 ${{readyCount}} 项）`;

      if (!filtered.length) {{
        tbody.innerHTML = '<tr><td colspan="4" class="tree-empty">没有匹配的机型。</td></tr>';
        return;
      }}

      tbody.innerHTML = filtered.map(row => {{
        const cls = row.tested_by_maintainer ? ' class="row-primary"' : '';
        const badges = [];
        if (row.tested_by_maintainer) {{
          badges.push('<span class="badge b-ok">维护者自持实测</span>');
        }} else {{
          badges.push('<span class="badge b-warn">无真机 / 未实测</span>');
        }}
        if (row.wifi_variant === 'mt76') {{
          badges.push('<span class="badge b-mt76">开源 mt76</span>');
        }} else if (row.wifi_variant === 'ath12k') {{
          badges.push('<span class="badge b-mt76">开源 ath12k (Wi-Fi 7)</span>');
        }} else {{
          badges.push('<span class="badge b-tag">无 Wi-Fi</span>');
        }}

        let dlHtml = '<span class="muted">暂未发布（可在 Actions 手动触发）</span>';
        let relHtml = '<span class="muted">—</span>';

        if (row.latest && (row.latest.bundle || row.latest.sysupgrade || row.latest.initramfs)) {{
          const btns = [];
          if (row.latest.bundle) {{
            const b = row.latest.bundle;
            const contentsHint = row.has_sysupgrade ? '含 sysupgrade + initramfs' : '仅含 initramfs';
            btns.push(`<a class="btn btn-sm btn-dl" href="${{escHtml(b.url)}}" title="${{escHtml(b.name)}}">⬇ ${{escHtml(b.name)}} (${{escHtml(b.size_human)}})</a>`);
            btns.push(`<span class="badge b-tag">${{contentsHint}}</span>`);
          }} else {{
            if (row.latest.sysupgrade) {{
              const s = row.latest.sysupgrade;
              btns.push(`<a class="btn btn-sm btn-dl" href="${{escHtml(s.url)}}" title="${{escHtml(s.name)}}">⬇ sysupgrade.bin (${{escHtml(s.size_human)}})</a>`);
            }} else if (!row.has_sysupgrade) {{
              btns.push('<span class="badge b-tag">仅 initramfs</span>');
            }}
            if (row.latest.initramfs) {{
              const i = row.latest.initramfs;
              btns.push(`<a class="btn btn-sm" href="${{escHtml(i.url)}}" title="${{escHtml(i.name)}}">⬇ initramfs.itb (${{escHtml(i.size_human)}})</a>`);
            }}
          }}
          dlHtml = `<div class="dl-group">${{btns.join('')}}</div>`;

          const shaBadge = row.latest.upstream_sha
            ? `<a href="https://github.com/${{SITE_META.upstream_repo}}/commit/${{escHtml(row.latest.upstream_sha)}}"><code>${{escHtml(row.latest.upstream_sha.slice(0,8))}}</code></a>`
            : '';
          relHtml = `<div><a href="${{escHtml(row.latest.release_url)}}"><code>${{escHtml(row.latest.tag)}}</code></a> ${{shaBadge}}</div>`
            + `<div class="muted">${{escHtml(fmtLocalTime(row.latest.published_at))}}</div>`;
        }}

        return `<tr${{cls}}>`
          + `<td><div><strong>${{escHtml(row.name)}}</strong></div><div class="muted"><code>${{escHtml(row.slug)}}</code> · ${{escHtml(row.note)}}</div></td>`
          + `<td><div class="dl-group">${{badges.join('')}}</div></td>`
          + `<td>${{dlHtml}}</td>`
          + `<td>${{relHtml}}</td>`
          + `</tr>`;
      }}).join('');
    }}

    document.querySelectorAll('[data-fw-filter]').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('[data-fw-filter]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        FW_FILTER = btn.dataset.fwFilter;
        renderFirmwareTable();
      }});
    }});
    document.getElementById('fw-search').addEventListener('input', renderFirmwareTable);

    fetch('releases.json')
      .then(r => r.json())
      .then(data => {{
        FW_DATA = data.inventory || [];
        renderFirmwareTable();
        const rec = data.recent_releases || [];
        const rtb = document.getElementById('recent-releases-tbody');
        if (!rec.length) {{
          rtb.innerHTML = '<tr><td colspan="5" class="tree-empty">暂无历史固件 Release。</td></tr>';
        }} else {{
          rtb.innerHTML = rec.map(r => `<tr>`
            + `<td><a href="${{escHtml(r.url)}}"><code>${{escHtml(r.tag)}}</code></a></td>`
            + `<td>${{r.upstream_sha ? `<a href="https://github.com/${{SITE_META.upstream_repo}}/commit/${{escHtml(r.upstream_sha)}}"><code>${{escHtml(r.upstream_sha.slice(0,8))}}</code></a>` : '-'}}</td>`
            + `<td>${{r.firmware_count}}</td>`
            + `<td class="muted">${{escHtml(fmtLocalTime(r.published_at))}}</td>`
            + `<td>${{r.sha256_url ? `<a href="${{escHtml(r.sha256_url)}}">sha256sums.txt</a>` : '-'}}</td>`
            + `</tr>`).join('');
        }}
      }})
      .catch(() => {{
        document.getElementById('fw-tbody').innerHTML = '<tr><td colspan="4" class="tree-empty">无法加载 releases.json</td></tr>';
      }});

    // --- 3. Interactive Package Directory Tree ---
    let PKG_TREE = null;

    function highlight(text, q) {{
      const safe = escHtml(text);
      if (!q) return safe;
      const idx = text.toLowerCase().indexOf(q);
      if (idx < 0) return safe;
      return escHtml(text.slice(0, idx)) + '<mark>' + escHtml(text.slice(idx, idx + q.length)) + '</mark>' + escHtml(text.slice(idx + q.length));
    }}

    function filterNode(node, q, apkOnly) {{
      const matchedDirs = [];
      for (const d of (node.dirs || [])) {{
        const sub = filterNode(d, q, apkOnly);
        if (sub) matchedDirs.push(sub);
      }}
      const matchedFiles = (node.files || []).filter(f => {{
        if (apkOnly && !f.is_apk) return false;
        if (!q) return true;
        return f.name.toLowerCase().includes(q) || f.path.toLowerCase().includes(q);
      }});
      const count = matchedFiles.length + matchedDirs.reduce((a, b) => a + b._count, 0);
      if (count === 0) return null;
      return {{ ...node, dirs: matchedDirs, files: matchedFiles, _count: count }};
    }}

    function renderDirHtml(node, q, defaultOpen) {{
      const openAttr = (q || defaultOpen) ? ' open' : '';
      const dirsHtml = (node.dirs || []).map(d => renderDirHtml(d, q, defaultOpen && !d.files?.length)).join('');
      const filesHtml = (node.files || []).map(f => {{
        const absUrl = `${{BASE_URL}}/${{f.path}}`;
        const icon = f.is_apk ? '📦' : '📄';
        return `<div class="tree-file">`
          + `<div class="tree-file-left">`
          + `<span>${{icon}}</span>`
          + `<a class="tree-file-name mono" href="${{escHtml(f.path)}}" download title="${{escHtml(f.path)}}">${{highlight(f.name, q)}}</a>`
          + `</div>`
          + `<div class="tree-file-right">`
          + `<span class="muted mono">${{escHtml(f.size_human)}}</span>`
          + `<a class="btn btn-sm btn-dl" href="${{escHtml(f.path)}}" download>下载</a>`
          + `<button class="btn btn-sm" type="button" data-copy-url="${{escHtml(absUrl)}}">复制直链</button>`
          + `</div>`
          + `</div>`;
      }}).join('');

      const browseLink = (node.files && node.files.length)
        ? ` <a class="muted" style="font-weight:400;font-size:.8rem" href="${{escHtml(node.path)}}/index.html" onclick="event.stopPropagation()">[目录页]</a>`
        : '';

      return `<details class="tree-dir"${{openAttr}}>`
        + `<summary><span>📁 <code>${{escHtml(node.name)}}/</code></span>`
        + `<span class="muted" style="font-weight:400;font-size:.82rem">(${{node._count}} 项 · ${{escHtml(node.total_human)}})</span>${{browseLink}}</summary>`
        + `<div class="tree-children">${{dirsHtml}}${{filesHtml}}</div>`
        + `</details>`;
    }}

    function renderPackageTree() {{
      if (!PKG_TREE) return;
      const box = document.getElementById('pkg-tree');
      const q = document.getElementById('pkg-search').value.trim().toLowerCase();
      const apkOnly = document.getElementById('chk-apk-only').checked;

      const filtered = filterNode(PKG_TREE, q, apkOnly);
      if (!filtered || !filtered.dirs.length) {{
        document.getElementById('tree-stats').textContent = '0 项匹配';
        box.innerHTML = '<div class="tree-empty">没有找到匹配的软件包。</div>';
        return;
      }}

      document.getElementById('tree-stats').textContent = q
        ? `命中 ${{filtered._count}} 个文件（共 ${{PKG_TREE.file_count}} 个）`
        : `共 ${{filtered._count}} 个文件 · ${{PKG_TREE.total_human}}`;

      box.innerHTML = filtered.dirs.map(d => renderDirHtml(d, q, !q)).join('');
      box.querySelectorAll('[data-copy-url]').forEach(btn => {{
        btn.addEventListener('click', () => copyText(btn.getAttribute('data-copy-url'), '已复制单包下载直链'));
      }});
    }}

    let searchTimer = null;
    document.getElementById('pkg-search').addEventListener('input', () => {{
      clearTimeout(searchTimer);
      searchTimer = setTimeout(renderPackageTree, 80);
    }});
    document.getElementById('chk-apk-only').addEventListener('change', renderPackageTree);
    document.getElementById('btn-expand-all').addEventListener('click', () => {{
      document.querySelectorAll('#pkg-tree details.tree-dir').forEach(d => d.open = true);
    }});
    document.getElementById('btn-collapse-all').addEventListener('click', () => {{
      document.querySelectorAll('#pkg-tree details.tree-dir').forEach(d => d.open = false);
    }});
    document.addEventListener('keydown', e => {{
      if (e.key === '/' && document.activeElement.tagName !== 'INPUT') {{
        e.preventDefault();
        document.getElementById('pkg-search').focus();
      }}
    }});

    fetch('packages-tree.json')
      .then(r => r.json())
      .then(data => {{
        PKG_TREE = data;
        renderPackageTree();
      }})
      .catch(() => {{
        document.getElementById('pkg-tree').innerHTML = '<div class="tree-empty">无法加载 packages-tree.json</div>';
      }});
  </script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-dir", required=True)
    ap.add_argument("--devices", required=True, help="Path to configs/devices.json")
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--builder-repo", required=True, help="e.g. Nattsu39/ZWRT-builder")
    ap.add_argument("--upstream-repo", default="fxfall/ZWRT")
    ap.add_argument("--upstream-branch", default="next")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--zwrt-sha", required=True)
    ap.add_argument("--kernel-ver", required=True)
    ap.add_argument("--builder-sha", default="")
    ap.add_argument("--builder-ref", default="main")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--run-url", default="")
    ap.add_argument("--releases-json", default="", help="Optional local releases JSON file for offline testing")
    ap.add_argument("--skip-remote-api", action="store_true")
    args = ap.parse_args()

    site_dir = Path(args.site_dir)
    base_url = args.base_url.rstrip("/")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""

    reg = json.loads(Path(args.devices).read_text(encoding="utf-8"))
    devices = reg["devices"]

    # 1. Fetch releases (from local override or GitHub API)
    releases: list[dict[str, Any]] = []
    if args.releases_json and Path(args.releases_json).is_file():
        releases = json.loads(Path(args.releases_json).read_text(encoding="utf-8"))
    elif not args.skip_remote_api:
        data = github_get_json(f"https://api.github.com/repos/{args.builder_repo}/releases?per_page=30", token)
        if isinstance(data, list):
            releases = data

    inventory, recent_releases = collect_latest_firmware(devices, releases)

    # 2. Fetch remote upstream branch HEAD commit snapshot
    upstream_branch = args.upstream_branch.strip() or "next"
    remote_sha = ""
    remote_msg = ""
    remote_date = ""
    if not args.skip_remote_api:
        branch_q = urllib.parse.quote(upstream_branch, safe="")
        cdata = github_get_json(f"https://api.github.com/repos/{args.upstream_repo}/commits/{branch_q}", token)
        if isinstance(cdata, dict):
            remote_sha = cdata.get("sha") or ""
            remote_msg = (cdata.get("commit") or {}).get("message") or ""
            remote_date = ((cdata.get("commit") or {}).get("committer") or {}).get("date") or ""

    # 3. Scan staged APK files & build directory tree + per-folder index.html
    tree, feeds = build_package_tree(site_dir)
    if not feeds:
        print(f"ERROR: No packages.adb index files found under {site_dir}", file=sys.stderr)
        return 1

    write_directory_indexes(site_dir, tree, base_url)

    # 4. Write zwrt-builder.list (backwards-compatible APK feed list)
    repo_list = site_dir / "zwrt-builder.list"
    repo_list.write_text("\n".join(f"{base_url}/{f['index_path']}" for f in feeds) + "\n", encoding="utf-8")

    # 5. Write JSON datasets & main index.html
    now = dt.datetime.now(dt.timezone.utc)
    meta = {
        "builder_repo": args.builder_repo,
        "upstream_repo": args.upstream_repo,
        "upstream_branch": upstream_branch,
        "profile": args.profile,
        "zwrt_sha": args.zwrt_sha,
        "remote_zwrt_sha": remote_sha,
        "remote_zwrt_msg": remote_msg.splitlines()[0] if remote_msg else "",
        "remote_zwrt_date": remote_date,
        "builder_sha": args.builder_sha,
        "builder_ref": args.builder_ref,
        "run_id": args.run_id,
        "run_url": args.run_url,
        "kernel_version": args.kernel_ver,
        "device_count": len(devices),
        "untested_device_count": sum(1 for d in devices if not d.get("tested_by_maintainer")),
        "mt76_device_count": sum(1 for d in devices if d.get("wifi")),
        "built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "built_at_display": now.strftime("%Y-%m-%d %H:%M UTC"),
    }

    (site_dir / "releases.json").write_text(
        json.dumps({"meta": meta, "inventory": inventory, "recent_releases": recent_releases}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (site_dir / "packages-tree.json").write_text(
        json.dumps(tree, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (site_dir / "index.html").write_text(render_index_html(meta, feeds, base_url), encoding="utf-8")

    total_apks = sum(f["apk_count"] for f in feeds)
    published_rows = sum(1 for r in inventory if r["latest"])
    print(f"=== Built GitHub Pages site in {site_dir} ===")
    print(f"Feeds: {len(feeds)}, Total .apk: {total_apks}, Tree size: {tree['total_human']}")
    print(f"Firmware variants matched in Releases: {published_rows}/{len(inventory)}")
    print(f"Compiled ZWRT SHA: {args.zwrt_sha[:8]} | Remote {upstream_branch} SHA: {(remote_sha[:8] if remote_sha else 'N/A')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
