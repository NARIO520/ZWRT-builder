#!/usr/bin/env python3
"""Generate the ZWRT-builder GitHub Pages portal (index.html + per-device customfeeds.list).

The online apk repository is published per device (no cross-device merging):

  <pkgs-dir>/<device>/packages.adb      signed index for that device
  <pkgs-dir>/<device>/*.apk             packages built for that device
  <pkgs-dir>/<device>/customfeeds.list  one-line index URL (written by this script)

Inputs:
  --releases   JSON array from GitHub API /repos/<owner>/<repo>/releases
  --pkgs-dir   directory containing per-device subdirectories (<device>/packages.adb + *.apk);
               packages.adb 缺失的机型在门户标注「在线软件源暂不可用」且不写该机型的 customfeeds.list
  --meta       optional build-meta.json (upstream commit / kernel version / workflow commit / devices)
               written by deploy-pages; missing fields render as placeholders
  --out-dir    output directory for the Pages site (index.html, pkgs/<device>/customfeeds.list)
  --repo       owner/repo
  --pages-url  public base URL of the Pages site (no trailing slash)
  --devices    comma separated default devices (in display order)
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
from pathlib import Path

DEVICE_META = {
    "star_sg350h": ("STAR SG350H", "无 Wi-Fi 光猫 · 兼容 SG351 / SG350 v1.1 · 32M FIT + 211M UBI"),
    "zte_f7005mv3": ("ZTE ZXHN F7005MV3", "无 Wi-Fi 光猫 · 16M kernel + 233M UBI"),
    "zte_g7615": ("ZTE ZXHN G7615", "Wi-Fi 6 (MT7916)"),
    "zte_g7615av5": ("ZTE ZXHN G7615AV5", "FTTR 主网关 · Wi-Fi 6 (mt76) · Combo PON"),
}

CSS = r"""
:root {
  --bg: #ffffff; --bg-soft: #f6f8fa; --card: #ffffff; --border: #d0d7de;
  --text: #1f2328; --muted: #57606a; --accent: #0969da; --accent-soft: #ddf4ff;
  --ok-bg: #dafbe1; --ok-fg: #1a7f37; --code-bg: #f6f8fa;
  --warn-bg: #fff8c5; --warn-fg: #9a6700;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0d1117; --bg-soft: #161b22; --card: #161b22; --border: #30363d;
    --text: #e6edf3; --muted: #8b949e; --accent: #58a6ff; --accent-soft: #1f3a5f;
    --ok-bg: #12261e; --ok-fg: #3fb950; --code-bg: #161b22;
    --warn-bg: #3b2e00; --warn-fg: #d29922;
  }
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0; background: var(--bg); color: var(--text); line-height: 1.6;
  font-family: system-ui, -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
}
.wrap { max-width: 1080px; margin: 0 auto; padding: 0 1rem 3rem; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
code { background: var(--code-bg); border: 1px solid var(--border); border-radius: 5px; padding: .1em .35em; font-size: .9em; }
pre { background: var(--code-bg); border: 1px solid var(--border); border-radius: 8px; padding: .75rem .9rem; overflow-x: auto; margin: .5rem 0; }
pre code { border: none; background: none; padding: 0; font-size: .86em; }
header { padding: 2.2rem 0 1.2rem; border-bottom: 1px solid var(--border); margin-bottom: 1.5rem; }
header h1 { margin: 0 0 .35rem; font-size: 1.7rem; letter-spacing: -.01em; }
header p { margin: 0; color: var(--muted); }
.head-links { margin-top: .8rem; display: flex; flex-wrap: wrap; gap: .5rem; }
.btn {
  display: inline-flex; align-items: center; gap: .3rem; padding: .32rem .72rem;
  border: 1px solid var(--border); border-radius: 7px; font-size: .86rem; font-weight: 500;
  color: var(--text); background: var(--card); cursor: pointer;
}
.btn:hover { background: var(--bg-soft); text-decoration: none; }
.btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
.btn-primary:hover { background: var(--accent); opacity: .9; }
h2 { font-size: 1.25rem; margin: 2.2rem 0 .8rem; padding-bottom: .4rem; border-bottom: 1px solid var(--border); }
h3 { font-size: 1rem; margin: 0 0 .5rem; }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.1rem; margin: .8rem 0; }
.feed-card { margin: .7rem 0; }
.device-pane[hidden] { display: none !important; }
.device-bar { position: sticky; top: 0; z-index: 10; background: var(--bg); padding: .55rem 0; margin: .9rem 0 0; border-bottom: 1px solid var(--border); }
.picker-bar { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem .7rem; margin: 0; }
.picker-bar label { font-weight: 600; font-size: .95rem; }
.device-select {
  min-width: 260px; max-width: 100%; padding: .5rem .75rem; font-size: .95rem; font-weight: 600;
  color: var(--text); background: var(--card); border: 1px solid var(--border); border-radius: 8px; cursor: pointer;
}
.device-select:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
.picker-hint { color: var(--muted); font-size: .84rem; }
.tab-bar { display: flex; flex-wrap: wrap; gap: .45rem; margin: 0; }
.tab-btn {
  display: inline-flex; align-items: center; gap: .35rem; padding: .45rem .85rem;
  border: 1px solid var(--border); border-radius: 8px; background: var(--card); color: var(--text);
  font-size: .9rem; font-weight: 600; cursor: pointer; line-height: 1.3;
}
.tab-btn:hover { background: var(--bg-soft); }
.tab-btn:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.tab-btn[aria-selected="true"] { background: var(--accent); border-color: var(--accent); color: #fff; }
.tab-sub { font-weight: 400; font-size: .78rem; opacity: .8; }
.url-row { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; }
.url-row code { flex: 1 1 320px; word-break: break-all; padding: .45rem .6rem; }
.badges { display: flex; flex-wrap: wrap; gap: .4rem; margin: .6rem 0 0; }
.badge { display: inline-block; padding: .08rem .5rem; border-radius: 999px; font-size: .78rem; background: var(--bg-soft); border: 1px solid var(--border); color: var(--muted); }
.badge.ok { background: var(--ok-bg); color: var(--ok-fg); border-color: transparent; }
.badge.warn { background: var(--warn-bg); color: var(--warn-fg); border-color: transparent; font-weight: 600; }
.dev-grid { display: grid; grid-template-columns: 1fr; gap: .9rem; }
.dev-card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.1rem; display: flex; flex-direction: column; }
.dev-card .desc { color: var(--muted); font-size: .85rem; margin: -.3rem 0 .6rem; }
.asset-list { display: flex; flex-direction: column; gap: .3rem; margin: .35rem 0; }
.asset { display: flex; justify-content: space-between; align-items: center; gap: .6rem; padding: .32rem .55rem; border: 1px solid var(--border); border-radius: 6px; font-size: .84rem; background: var(--bg-soft); }
.asset .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.asset .meta { color: var(--muted); font-size: .78rem; white-space: nowrap; }
.dev-card .foot { margin-top: auto; padding-top: .6rem; display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; font-size: .82rem; color: var(--muted); }
.ota-line { font-size: .84rem; margin: .35rem 0 0; }
.muted { color: var(--muted); font-size: .86rem; }
.pkg-box { border: 1px solid var(--border); border-radius: 10px; background: var(--card); margin-top: .8rem; overflow: hidden; }
.pkg-head { padding: .7rem 1rem; font-weight: 600; border-bottom: 1px solid var(--border); background: var(--bg-soft); }
.pkg-tools { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; padding: .7rem 1rem 0; }
input[type="search"] { flex: 1 1 240px; max-width: 380px; padding: .42rem .7rem; border: 1px solid var(--border); border-radius: 7px; font-size: .9rem; background: var(--bg); color: var(--text); }
.pkg-table-wrap { max-height: 460px; overflow: auto; margin: .6rem 1rem 1rem; border: 1px solid var(--border); border-radius: 8px; }
table { width: 100%; border-collapse: collapse; font-size: .86rem; }
th, td { padding: .42rem .65rem; border-bottom: 1px solid var(--border); text-align: left; white-space: nowrap; }
th { position: sticky; top: 0; background: var(--bg-soft); z-index: 1; }
tr:last-child td { border-bottom: none; }
tbody tr:hover { background: var(--bg-soft); }
td.size { text-align: right; color: var(--muted); }
footer { margin-top: 2.5rem; padding-top: 1rem; border-top: 1px solid var(--border); color: var(--muted); font-size: .82rem; display: flex; flex-wrap: wrap; gap: .5rem 1.2rem; justify-content: space-between; }
.copy-ok { color: var(--ok-fg); }
.flash-notice { background: var(--warn-bg); border: 1px solid var(--warn-fg); border-radius: 12px; padding: .95rem 1.15rem; margin: 1.1rem 0 0; line-height: 1.8; }
.flash-notice strong { font-weight: 700; }
.commit-grid { display: grid; gap: .8rem; margin: 1rem 0 0; }
.commit-card { background: var(--bg-soft); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.15rem; }
.commit-title { font-weight: 700; color: var(--muted); font-size: .92rem; margin: 0 0 .55rem; letter-spacing: .01em; }
.commit-row { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; margin: .1rem 0 .55rem; }
.commit-sha { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 1.08rem; font-weight: 600; }
.kv { color: var(--muted); font-size: .88rem; margin: .3rem 0 0; }
.kv-val { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: .9rem; word-break: break-all; color: var(--text); margin: .15rem 0 0; }
.badge.info { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.btn[disabled] { opacity: .6; cursor: default; }
@media (max-width: 640px) { header h1 { font-size: 1.4rem; } pre { font-size: .8rem; } }
"""

JS = r"""
(function () {
  function fallback(text, cb) {
    var ta = document.createElement('textarea');
    ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); cb(); } catch (e) {}
    document.body.removeChild(ta);
  }
  Array.prototype.forEach.call(document.querySelectorAll('.copy-url'), function (btn) {
    btn.addEventListener('click', function () {
      var text = btn.getAttribute('data-url') || '';
      var done = function () {
        var old = btn.textContent;
        btn.textContent = '已复制 ✓';
        btn.classList.add('copy-ok');
        setTimeout(function () { btn.textContent = old; btn.classList.remove('copy-ok'); }, 1500);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () { fallback(text, done); });
      } else { fallback(text, done); }
    });
  });

  // 机型切换（下拉菜单或标签页）：在线软件源与软件包列表只显示所选机型，两处控件保持同步
  var selects = Array.prototype.slice.call(document.querySelectorAll('.device-select'));
  var tabBtns = Array.prototype.slice.call(document.querySelectorAll('.tab-btn'));
  var panes = Array.prototype.slice.call(document.querySelectorAll('.device-pane'));
  if ((selects.length || tabBtns.length) && panes.length) {
    var currentDev = selects.length ? selects[0].value : (tabBtns[0].getAttribute('data-device') || '');
    var applyDevice = function (dev) {
      selects.forEach(function (s) { if (s.value !== dev) s.value = dev; });
      tabBtns.forEach(function (b) {
        var on = b.getAttribute('data-device') === dev;
        b.setAttribute('aria-selected', on ? 'true' : 'false');
        b.tabIndex = on ? 0 : -1;
      });
      panes.forEach(function (p) {
        if (p.getAttribute('data-device') === dev) { p.removeAttribute('hidden'); }
        else { p.setAttribute('hidden', ''); }
      });
    };
    selects.forEach(function (s) {
      s.addEventListener('change', function () { applyDevice(s.value); });
    });
    tabBtns.forEach(function (b, idx) {
      b.addEventListener('click', function () { applyDevice(b.getAttribute('data-device') || ''); });
      b.addEventListener('keydown', function (ev) {
        if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') return;
        ev.preventDefault();
        var n = (idx + (ev.key === 'ArrowRight' ? 1 : -1) + tabBtns.length) % tabBtns.length;
        tabBtns[n].focus();
        applyDevice(tabBtns[n].getAttribute('data-device') || '');
      });
    });
    applyDevice(currentDev);
  }

  Array.prototype.forEach.call(document.querySelectorAll('.pkg-box'), function (box) {
    var input = box.querySelector('.pkg-search');
    var rows = Array.prototype.slice.call(box.querySelectorAll('.pkg-tbody tr'));
    var info = box.querySelector('.pkg-count-info');
    if (!input || !rows.length) return;
    input.addEventListener('input', function () {
      var q = input.value.trim().toLowerCase();
      var shown = 0;
      rows.forEach(function (r) {
        var hit = !q || (r.getAttribute('data-name') || '').indexOf(q) !== -1;
        r.style.display = hit ? '' : 'none';
        if (hit) shown++;
      });
      if (info) info.textContent = shown === rows.length ? (rows.length + ' 个包') : ('匹配 ' + shown + ' / ' + rows.length + ' 个包');
    });
  });

  // 远程上游最新 COMMIT：页面加载时查询 GitHub API，与当前编译上游 commit 比较
  var card = document.getElementById('remote-upstream');
  if (card && window.fetch) {
    var upRepo = card.getAttribute('data-repo') || 'fxfall/ZWRT';
    var upRef = card.getAttribute('data-ref') || 'master';
    var compiled = (card.getAttribute('data-compiled') || '').toLowerCase();
    var shaEl = document.getElementById('remote-sha');
    var badgeEl = document.getElementById('remote-badge');
    var fullEl = document.getElementById('remote-full-sha');
    var msgEl = document.getElementById('remote-msg');
    var dateEl = document.getElementById('remote-date');
    var cmpEl = document.getElementById('remote-compare');
    var btn = document.getElementById('remote-refresh');
    var commitsUrl = 'https://github.com/' + upRepo + '/commits/' + encodeURIComponent(upRef);
    var apiUrl = 'https://api.github.com/repos/' + upRepo + '/commits/' + encodeURIComponent(upRef);

    var pad = function (n) { return (n < 10 ? '0' : '') + n; };
    var fmtDate = function (iso) {
      var d = new Date(iso);
      if (!iso || isNaN(d.getTime())) return iso || '—';
      // 与页面其余时间一致，按北京时间展示
      var b = new Date(d.getTime() + 8 * 3600 * 1000);
      return b.getUTCFullYear() + '/' + pad(b.getUTCMonth() + 1) + '/' + pad(b.getUTCDate()) + ' ' +
        pad(b.getUTCHours()) + ':' + pad(b.getUTCMinutes()) + ':' + pad(b.getUTCSeconds());
    };
    var setBadge = function (cls, text) {
      badgeEl.className = 'badge' + (cls ? ' ' + cls : '');
      badgeEl.textContent = text;
    };
    var load = function () {
      if (btn) { btn.disabled = true; btn.textContent = '刷新中…'; }
      if (!fullEl.textContent || fullEl.textContent === '—') setBadge('', '查询中…');
      fetch(apiUrl + '?t=' + Date.now(), { cache: 'no-store', headers: { 'Accept': 'application/vnd.github+json' } })
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(function (d) {
          var sha = (d.sha || '').toLowerCase();
          if (!sha) throw new Error('empty');
          shaEl.textContent = sha.slice(0, 8);
          shaEl.href = 'https://github.com/' + upRepo + '/commit/' + sha;
          fullEl.textContent = sha;
          var c = d.commit || {};
          msgEl.textContent = ((c.message || '').split('\n')[0] || '').trim() || '—';
          dateEl.textContent = fmtDate((c.committer && c.committer.date) || (c.author && c.author.date));
          if (compiled && compiled !== sha) {
            setBadge('warn', '上游有新提交');
            cmpEl.href = 'https://github.com/' + upRepo + '/compare/' + compiled + '...' + sha;
          } else if (compiled) {
            setBadge('ok', '已是最新');
            cmpEl.href = commitsUrl;
          } else {
            setBadge('', '最新提交');
            cmpEl.href = commitsUrl;
          }
        })
        .catch(function () {
          setBadge('', '获取失败，点击刷新重试');
          if (cmpEl) cmpEl.href = commitsUrl;
        })
        .then(function () { if (btn) { btn.disabled = false; btn.textContent = '刷新'; } });
    };
    if (btn) btn.addEventListener('click', load);
    load();
  }
})();
"""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def human_size(num: int) -> str:
    if num < 1024:
        return f"{num} B"
    if num < 1024 ** 2:
        return f"{num / 1024:.1f} KiB"
    return f"{num / 1024 ** 2:.2f} MiB"


def parse_time(value: str | None) -> dt.datetime:
    if not value:
        return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def fmt_local(value: str | None) -> str:
    """Format release time as Beijing time."""
    t = parse_time(value).astimezone(dt.timezone(dt.timedelta(hours=8)))
    return t.strftime("%Y-%m-%d %H:%M")


def pick_firmware(releases: list[dict], device: str) -> dict | None:
    """Latest firmware release for a device.

    New layout: a single combined release per build (tag ``zwrt-<stamp>``)
    carrying ``zwrt-<device>-<stamp>.zip`` for every built device.
    Legacy layout: one release per device (tag ``<device>-<stamp>``).
    """
    combined = re.compile(r"^zwrt-\d{6}-\d{4}$")
    legacy = re.compile(rf"^{re.escape(device)}-\d{{6}}-\d{{4}}$")
    cands: list[dict] = []
    for r in releases:
        if r.get("draft"):
            continue
        tag = r.get("tag_name", "")
        if combined.match(tag):
            if any(
                a.get("name", "").startswith(f"zwrt-{device}-") and a.get("name", "").endswith(".zip")
                for a in r.get("assets", [])
            ):
                cands.append(r)
        elif legacy.match(tag):
            cands.append(r)
    cands.sort(key=lambda r: parse_time(r.get("published_at") or r.get("created_at")), reverse=True)
    return cands[0] if cands else None


def pick_update_release(releases: list[dict], device: str) -> tuple[dict | None, dict | None]:
    """Latest per-device update release (tag ``<device>-<yymmdd-HHMM>``) for luci-app-zwrt-update."""
    pattern = re.compile(rf"^{re.escape(device)}-\d{{6}}-\d{{4}}$")
    cands = [r for r in releases if not r.get("draft") and pattern.match(r.get("tag_name", ""))]
    cands.sort(key=lambda r: parse_time(r.get("published_at") or r.get("created_at")), reverse=True)
    for r in cands:
        assets = [a for a in r.get("assets", []) if a.get("name", "").endswith("squashfs-sysupgrade.bin")]
        if assets:
            return r, assets[0]
    return (cands[0], None) if cands else (None, None)


def asset_label(device: str, name: str) -> tuple[str, str] | None:
    """Return (friendly label, css class hint) for a shown release asset, or None to hide it."""
    if name.endswith(".zip"):
        return "固件整合包 .zip", ""
    if name.endswith("squashfs-sysupgrade.bin"):
        return "sysupgrade.bin（系统内升级）", ""
    if name.endswith("initramfs.itb"):
        return "initramfs.itb（救砖 / 首次刷入）", ""
    if name == "sha256sums.txt":
        return "sha256sums.txt（校验）", ""
    if name.startswith("packages-") and name.endswith(".txt"):
        return "包清单 packages.txt", ""
    return None


def render_device_card(device: str, releases: list[dict], repo: str, base: str, pkg_info: dict | None) -> str:
    title, desc = DEVICE_META.get(device, (device, ""))
    fw = pick_firmware(releases, device)
    update_rel, update_asset = pick_update_release(releases, device)

    parts: list[str] = []
    parts.append('<div class="dev-card">')
    parts.append(f"<h3>{esc(title)} <span class=\"muted\" style=\"font-weight:400\">· {esc(device)}</span></h3>")
    if desc:
        parts.append(f'<div class="desc">{esc(desc)}</div>')

    if fw:
        tag = fw.get("tag_name", "")
        date = fmt_local(fw.get("published_at") or fw.get("created_at"))
        parts.append(f'<div class="muted">最新构建：<strong>{esc(tag)}</strong> · {esc(date)}</div>')
        assets = []
        for a in fw.get("assets", []):
            name = a.get("name", "")
            if not asset_label(device, name):
                continue
            # 合并 Release 里挂着所有机型的 zip，卡片只展示当前机型的
            if name.startswith("zwrt-") and not name.startswith(f"zwrt-{device}-"):
                continue
            assets.append(a)
        if assets:
            parts.append('<div class="asset-list">')
            for a in assets:
                name = a.get("name", "")
                label, _ = asset_label(device, name) or (name, "")
                url = a.get("browser_download_url", "")
                size = human_size(int(a.get("size") or 0))
                parts.append(
                    f'<div class="asset"><a class="name" href="{esc(url)}" title="{esc(name)}">{esc(label)}</a>'
                    f'<span class="meta">{esc(size)}</span></div>'
                )
            parts.append("</div>")
        parts.append(f'<div class="ota-line"><a href="{esc(fw.get("html_url", ""))}">查看 Release 页面</a></div>')
    else:
        parts.append('<div class="muted">暂无该机型的发布记录，可在仓库 Actions 中手动触发构建。</div>')

    if update_rel:
        upd_tag = update_rel.get("tag_name", "")
        if update_asset:
            url = update_asset.get("browser_download_url", "")
            name = update_asset["name"]
            parts.append(
                f'<div class="ota-line">在线更新：<a href="{esc(url)}">{esc(name)}</a>'
                f' <span class="muted">（{esc(upd_tag)} · luci-app-zwrt-update）</span></div>'
            )
        else:
            parts.append(f'<div class="ota-line muted">在线更新 Release：{esc(upd_tag)}（无 sysupgrade.bin）</div>')
    else:
        parts.append('<div class="ota-line muted">在线更新 Release：暂无</div>')

    # 该机型的在线软件源状态（按机型独立发布）
    if pkg_info and pkg_info["feed_ok"]:
        parts.append(
            f'<div class="ota-line">在线软件源：<a href="{esc(base)}/pkgs/{esc(device)}/packages.adb">packages.adb</a>'
            f' <span class="muted">（已签名 · {len(pkg_info["apks"])} 个包）</span></div>'
        )
    elif pkg_info and pkg_info["apks"]:
        parts.append('<div class="ota-line muted">在线软件源：暂不可用（本次未生成签名索引）</div>')
    else:
        parts.append('<div class="ota-line muted">在线软件源：本次未发布</div>')

    parts.append('<div class="foot">')
    parts.append(f'<a class="btn" href="https://github.com/{esc(repo)}/releases">全部 Releases</a>')
    if fw:
        parts.append(f'<a class="btn" href="https://github.com/{esc(repo)}/actions">构建记录</a>')
    parts.append("</div>")
    parts.append("</div>")
    return "\n".join(p for p in parts if p)


def render_feed_card(device: str, info: dict | None, base: str) -> str:
    """Online apk repository card for one device."""
    title, _ = DEVICE_META.get(device, (device, ""))
    name = f"{title} · {device}" if title != device else device
    feed_url = f"{base}/pkgs/{device}/packages.adb"
    feed_file_url = f"{base}/pkgs/{device}/customfeeds.list"
    parts: list[str] = [f'<div class="card feed-card" data-device="{esc(device)}">', f"<h3>{esc(name)}</h3>"]
    if info is None or not info["apks"]:
        parts.append('<div class="badges" style="margin-top:0"><span class="badge warn">本次未发布该机型软件源</span></div>')
        parts.append(
            f'<div class="muted" style="margin-top:.6rem">本次构建没有收到该机型的软件包（可能该机型编译失败或未生成 <code>.apk</code>），'
            f'索引 <code>{esc(feed_url)}</code> 当前不可用，下一次构建成功后自动恢复；该机型的固件下载与在线更新不受影响。</div>'
        )
    elif info["feed_ok"]:
        apks = info["apks"]
        size = sum(s for _, s in apks)
        parts.append('<div class="url-row">')
        parts.append(f'<code id="feed-url-{esc(device)}">{esc(feed_url)}</code>')
        parts.append(f'<button class="btn copy-url" data-url="{esc(feed_url)}" type="button">复制地址</button>')
        parts.append("</div>")
        parts.append('<div class="badges">')
        parts.append('<span class="badge ok">已签名（packages.adb）</span>')
        parts.append(f'<span class="badge">{len(apks)} 个软件包</span>')
        parts.append(f'<span class="badge">{esc(human_size(size))}</span>')
        parts.append("</div>")
        parts.append('<div class="muted" style="margin-top:.8rem">旧固件或手动接入：</div>')
        parts.append(
            f'<pre><code>wget -qO /etc/apk/repositories.d/customfeeds.list {esc(feed_file_url)}\n'
            f'apk update\n'
            f'apk add luci-app-ttyd          # 例：安装/重装软件包</code></pre>'
        )
    else:
        apks = info["apks"]
        size = sum(s for _, s in apks)
        parts.append('<div class="badges" style="margin-top:0">')
        parts.append('<span class="badge warn">在线软件源暂不可用</span>')
        parts.append(f'<span class="badge">{len(apks)} 个 apk 文件（未生成索引）</span>')
        parts.append(f'<span class="badge">{esc(human_size(size))}</span>')
        parts.append("</div>")
        parts.append(
            f'<div class="muted" style="margin-top:.6rem">本次构建未能生成签名索引 <code>packages.adb</code>，因此<strong>没有发布</strong>该机型的在线软件源：'
            f'<code>{esc(feed_url)}</code> 当前不可用，设备上 <code>apk update</code> 会失败，<code>customfeeds.list</code> 也未生成。'
            f'下方列出的 .apk 文件已随站点上传，但暂不能通过 apk 安装。下一次构建成功生成索引后会自动恢复；固件下载与在线更新不受影响。</div>'
        )
    parts.append("</div>")
    return "\n".join(parts)


def render_flash_notice(devices: list[str], meta: dict) -> str:
    """Yellow flashing-tip box shown above the online apk repository section."""
    up_repo = str(meta.get("upstream_repo") or "fxfall/ZWRT")
    up_ref = str(meta.get("upstream_ref") or "master")
    n = len(devices)
    return (
        '<div class="flash-notice">'
        f'<strong>刷机提示：</strong>本仓库固件均由 GitHub Actions 自动云编译产出（上游 <code>{esc(up_repo)}@{esc(up_ref)}</code>），'
        f'共 {n} 款 ZWRT 机型，其中 {n} 款均已有实机验证记录。'
        '刷机前请务必核对机型、备份原厂固件与配置，并确认可自行救砖。'
        '</div>'
    )


def render_commit_cards(meta: dict, repo: str, generated_full: str, fallback_devices: list[str]) -> str:
    """Three commit cards: compiled upstream / remote upstream (live via JS) / workflow commit."""
    up_repo = str(meta.get("upstream_repo") or "fxfall/ZWRT")
    up_ref = str(meta.get("upstream_ref") or "master")
    up_sha = str(meta.get("upstream_sha") or "")
    kernel = str(meta.get("kernel") or "")
    wf_sha = str(meta.get("workflow_sha") or "")
    wf_ref = str(meta.get("workflow_ref") or "")
    run_no = str(meta.get("run_number") or "")
    devices = [str(d) for d in (meta.get("devices") or []) if str(d)] or fallback_devices

    def short(sha: str) -> str:
        return sha[:8] if sha else "—"

    up_label = f"{up_repo}@{up_ref}".upper()
    wf_label = repo.upper()
    parts: list[str] = ['<div class="commit-grid">']

    # 1) 当前编译上游 COMMIT
    parts.append('<div class="commit-card">')
    parts.append(f'<div class="commit-title">当前编译上游 COMMIT ({esc(up_label)})</div>')
    parts.append('<div class="commit-row">')
    if up_sha:
        parts.append(
            f'<a class="commit-sha" href="https://github.com/{esc(up_repo)}/commit/{esc(up_sha)}" target="_blank" rel="noopener">{esc(short(up_sha))}</a>'
        )
    else:
        parts.append('<span class="commit-sha">—</span>')
    parts.append(f'<span class="badge info">{esc(up_ref)}</span>')
    if kernel:
        parts.append(f'<span class="badge">Linux {esc(kernel)}</span>')
    parts.append('</div>')
    parts.append('<div class="kv">完整 SHA:</div>')
    parts.append(f'<div class="kv-val">{esc(up_sha or "—")}</div>')
    parts.append(f'<div class="kv">页面生成时间：{esc(generated_full)}</div>')
    parts.append('</div>')

    # 2) 远程上游最新 COMMIT（浏览器实时查询 GitHub API，与当前编译上游 commit 比较）
    parts.append(
        f'<div class="commit-card" id="remote-upstream" data-repo="{esc(up_repo)}" data-ref="{esc(up_ref)}" data-compiled="{esc(up_sha)}">'
    )
    parts.append(f'<div class="commit-title">远程上游最新 COMMIT ({esc(up_label)})</div>')
    parts.append('<div class="commit-row">')
    parts.append(
        f'<a class="commit-sha" id="remote-sha" href="https://github.com/{esc(up_repo)}/commits/{esc(up_ref)}" target="_blank" rel="noopener">—</a>'
    )
    parts.append('<span class="badge" id="remote-badge">查询中…</span>')
    parts.append('<button class="btn" id="remote-refresh" type="button">刷新</button>')
    parts.append('</div>')
    parts.append('<div class="kv">完整 SHA:</div>')
    parts.append('<div class="kv-val" id="remote-full-sha">—</div>')
    parts.append('<div class="kv">最新提交：<span id="remote-msg">—</span></div>')
    parts.append('<div class="kv">提交时间：<span id="remote-date">—</span></div>')
    parts.append(
        f'<div class="kv"><a id="remote-compare" href="https://github.com/{esc(up_repo)}/commits/{esc(up_ref)}" target="_blank" rel="noopener">查看差异 Compare →</a></div>'
    )
    parts.append('</div>')

    # 3) 当前编译工作流 COMMIT
    parts.append('<div class="commit-card">')
    parts.append(f'<div class="commit-title">当前编译工作流 COMMIT ({esc(wf_label)})</div>')
    parts.append('<div class="commit-row">')
    if wf_sha:
        parts.append(
            f'<a class="commit-sha" href="https://github.com/{esc(repo)}/commit/{esc(wf_sha)}" target="_blank" rel="noopener">{esc(short(wf_sha))}</a>'
        )
    else:
        parts.append('<span class="commit-sha">—</span>')
    if wf_ref:
        parts.append(f'<span class="badge">{esc(wf_ref)}</span>')
    if run_no:
        parts.append(f'<span class="badge info">Run #{esc(run_no)}</span>')
    parts.append('</div>')
    parts.append('<div class="kv">完整 SHA:</div>')
    parts.append(f'<div class="kv-val">{esc(wf_sha or "—")}</div>')
    parts.append('<div class="kv">APK 来源机型：</div>')
    parts.append(f'<div class="kv-val">{esc("+".join(devices) if devices else "—")}</div>')
    parts.append('</div>')

    parts.append('</div>')
    return "\n".join(parts)


def device_label(device: str, info: dict | None) -> str:
    """Option label for the device picker, with feed status suffix."""
    title, _ = DEVICE_META.get(device, (device, ""))
    name = f"{title} · {device}" if title != device else device
    if not info or not info["apks"]:
        suffix = "（本次未发布）"
    elif info["feed_ok"]:
        suffix = f"（{len(info['apks'])} 个包）"
    else:
        suffix = "（索引不可用）"
    return name + suffix


def render_device_select(select_id: str, devices: list[str], pkg_sets: dict[str, dict], default_dev: str) -> str:
    """Dropdown menu that switches the visible device pane."""
    opts: list[str] = []
    for dev in devices:
        sel = " selected" if dev == default_dev else ""
        opts.append(f'<option value="{esc(dev)}"{sel}>{esc(device_label(dev, pkg_sets.get(dev)))}</option>')
    return (
        '<div class="picker-bar">\n'
        f'  <label for="{esc(select_id)}">选择机型：</label>\n'
        f'  <select id="{esc(select_id)}" class="device-select" aria-label="选择机型">\n'
        + "\n".join("    " + o for o in opts) + "\n"
        '  </select>\n'
        '  <span class="picker-hint">只显示所选机型的软件源、软件包与固件，切换后立即更新</span>\n'
        '</div>'
    )


def device_tab_parts(device: str, info: dict | None) -> tuple[str, str]:
    """Short tab title and status hint for the device tab bar."""
    title, _ = DEVICE_META.get(device, (device, ""))
    name = title if title != device else device
    if not info or not info["apks"]:
        sub = "本次未发布"
    elif info["feed_ok"]:
        sub = f"{len(info['apks'])} 个包"
    else:
        sub = "索引不可用"
    return name, sub


def render_device_tabs(tabs_id: str, devices: list[str], pkg_sets: dict[str, dict], default_dev: str) -> str:
    """Tab bar that switches the visible device pane (alternative to the dropdown)."""
    btns: list[str] = []
    for dev in devices:
        name, sub = device_tab_parts(dev, pkg_sets.get(dev))
        on = dev == default_dev
        btns.append(
            f'  <button type="button" class="tab-btn" role="tab" data-device="{esc(dev)}" '
            f'aria-selected="{"true" if on else "false"}" tabindex="{"0" if on else "-1"}">'
            f'{esc(name)}<span class="tab-sub">{esc(sub)}</span></button>'
        )
    return (
        f'<div class="tab-bar" id="{esc(tabs_id)}" role="tablist" aria-label="选择机型">\n'
        + "\n".join(btns) + "\n"
        '</div>'
    )


def build_html(args: argparse.Namespace, releases: list[dict], pkg_sets: dict[str, dict], devices: list[str], meta: dict) -> str:
    repo = args.repo
    base = args.pages_url.rstrip("/")
    extra = [d for d in pkg_sets if d not in devices]
    feed_devices = devices + extra
    default_dev = next(
        (d for d in feed_devices if pkg_sets.get(d) and pkg_sets[d]["feed_ok"]),
        feed_devices[0] if feed_devices else "",
    )

    cards = "\n".join(
        f'<div class="device-pane dev-pane" data-device="{esc(d)}"{" hidden" if d != default_dev else ""}>\n'
        + render_device_card(d, releases, repo, base, pkg_sets.get(d))
        + "\n</div>"
        for d in devices
    )
    feed_cards = "\n".join(
        f'<div class="device-pane feed-pane" data-device="{esc(d)}"{" hidden" if d != default_dev else ""}>\n'
        + render_feed_card(d, pkg_sets.get(d), base)
        + "\n</div>"
        for d in feed_devices
    )
    if getattr(args, "device_ui", "tabs") == "tabs":
        device_nav = render_device_tabs("device-tabs", feed_devices, pkg_sets, default_dev)
    else:
        device_nav = render_device_select("device-select", feed_devices, pkg_sets, default_dev)
    total_pkgs = sum(len(v["apks"]) for v in pkg_sets.values())
    total_size = sum(s for v in pkg_sets.values() for _, s in v["apks"])

    pkg_boxes: list[str] = []
    for dev in feed_devices:
        info = pkg_sets.get(dev)
        if not info or not info["apks"]:
            continue
        title, _ = DEVICE_META.get(dev, (dev, ""))
        rows: list[str] = []
        for name, size in info["apks"]:
            url = f"{base}/pkgs/{dev}/{name}"
            rows.append(
                f'<tr data-name="{esc(name.lower())}"><td><a href="{esc(url)}">{esc(name)}</a></td>'
                f'<td class="size">{esc(human_size(size))}</td></tr>'
            )
        hidden_attr = "" if dev == default_dev else " hidden"
        pkg_boxes.append(
            f'<div class="pkg-box device-pane" data-device="{esc(dev)}" id="pkgs-{esc(dev)}"{hidden_attr}>\n'
            f'  <div class="pkg-head">{esc(title)}（{esc(dev)}）· 共 {len(info["apks"])} 个软件包</div>\n'
            f'  <div class="pkg-tools">\n'
            f'    <input type="search" class="pkg-search" placeholder="搜索包名，例如 luci-app / kmod- …" autocomplete="off">\n'
            f'    <span class="muted pkg-count-info">{len(info["apks"])} 个包</span>\n'
            f'  </div>\n'
            f'  <div class="pkg-table-wrap">\n'
            f'    <table>\n'
            f'      <thead><tr><th>包名（点击下载 .apk）</th><th style="text-align:right">大小</th></tr></thead>\n'
            f'      <tbody class="pkg-tbody">\n'
            + "\n".join(rows) + "\n"
            f'      </tbody>\n'
            f'    </table>\n'
            f'  </div>\n'
            f'</div>'
        )
    pkg_boxes_html = "\n".join(pkg_boxes) if pkg_boxes else '<div class="card muted">本次尚未发布软件包</div>'

    now_bj = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    generated = now_bj.strftime("%Y-%m-%d %H:%M")
    generated_full = now_bj.strftime("%Y/%m/%d %H:%M:%S")
    src_devices = [str(d) for d in (meta.get("devices") or []) if str(d)] or [d for d in feed_devices if d in pkg_sets]
    flash_notice = render_flash_notice(src_devices, meta)
    commit_cards = render_commit_cards(meta, repo, generated_full, src_devices)

    body = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ZWRT-builder · 固件下载与在线软件源</title>
<meta name="description" content="ZWRT-builder 固件下载、在线更新与按机型独立的签名 APK 在线软件源">
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>ZWRT-builder 固件下载与在线软件源</h1>
  <p>基于 <a href="https://github.com/fxfall/ZWRT">fxfall/ZWRT</a>（master）自动云编译 · 固件、在线更新与按机型独立的 apk 软件源均在每次构建后自动更新</p>
  <div class="head-links">
    <a class="btn" href="https://github.com/{esc(repo)}">GitHub 仓库</a>
    <a class="btn" href="https://github.com/{esc(repo)}/releases">全部 Releases</a>
    <a class="btn" href="https://github.com/{esc(repo)}#readme">使用说明</a>
    <a class="btn" href="#pkgs">软件包列表</a>
  </div>
</header>

{flash_notice}
{commit_cards}

<div class="device-bar">
{device_nav}
</div>

<h2 id="apk">在线软件源（apk）</h2>
<div class="card">
  <div class="muted">每个机型一份独立软件源，互不混用：固件内 <code>/etc/apk/repositories.d/customfeeds.list</code> 已默认指向本机型的索引，<code>apk update</code> 只会看到与本机型内核 / 设备严格匹配的包；公钥内置于固件 <code>/etc/apk/keys/public-key.pem</code>。</div>
</div>
{feed_cards}

<h2 id="pkgs">软件包列表</h2>
<p class="muted">共 {total_pkgs} 个 apk（约 {esc(human_size(total_size))}），按机型独立收录：包来自每次构建实际编译的产物（plugins.conf 选中的插件 + 依赖 + 机型默认包），各机型只包含自己编译出的包。用页面上方的机型菜单切换，仅显示所选机型的软件包。</p>
{pkg_boxes_html}

<h2 id="firmware">最新固件</h2>
<div class="dev-grid">
{cards}
</div>
<p class="muted">四台默认机型共用页面上方的机型菜单切换，每次只显示所选机型的固件。每次构建把全部成功机型的整合包发布在同一个 Release（tag 形如 <code>zwrt-&lt;yymmdd-HHMM&gt;</code>，设为 Latest），每个机型对应一个 <code>zwrt-&lt;机型&gt;-&lt;时间&gt;.zip</code> 整合包（解压含 sysupgrade / initramfs / sha256sums.txt / 包清单 / 编译配置）；合并 Release 只保留最近 3 次构建。同时每个机型还会发布 <code>&lt;机型&gt;-&lt;yymmdd-HHMM&gt;</code> 更新 Release 供在线升级使用，各保留最近 3 份。</p>

<h2 id="ota">在线更新</h2>
<div class="card">
  <p style="margin:.1rem 0 .5rem">固件内置 <a href="https://github.com/cheneylaw/luci-app-zwrt-update">luci-app-zwrt-update</a>，入口在 LuCI「系统 → ZWRT 固件更新」。</p>
  <ul style="margin:.3rem 0 .1rem; padding-left:1.3rem">
    <li><strong>按机型匹配</strong>：插件按当前设备的 <code>board_name</code> 匹配 <code>&lt;机型&gt;-&lt;yymmdd-HHMM&gt;</code> Release，只选 <code>*-squashfs-sysupgrade.bin</code>。</li>
    <li><strong>双重校验</strong>：优先用 GitHub API 的 SHA-256 digest，取不到则下载同一 Release 的 <code>sha256sums.txt</code>，刷入前再跑 <code>sysupgrade -T</code>。</li>
    <li><strong>提示</strong>：升级前建议先 <code>sysupgrade -b</code> 备份配置；刷机前核对机型。</li>
  </ul>
</div>

<footer>
  <span>由 GitHub Actions 自动生成 · 数据快照：{esc(generated)}（北京时间）</span>
  <span><a href="https://github.com/{esc(repo)}">github.com/{esc(repo)}</a></span>
</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""
    return body


def collect_pkg_sets(pkgs_dir: Path) -> dict[str, dict]:
    """Scan <pkgs_dir>/<device>/ subdirectories.

    Returns {device: {"apks": [(name, size), ...], "feed_ok": bool}}. Devices without any
    .apk are dropped (nothing to serve); feed_ok is True only when packages.adb exists.
    """
    result: dict[str, dict] = {}
    if not pkgs_dir.is_dir():
        return result
    for sub in sorted(pkgs_dir.iterdir()):
        if not sub.is_dir():
            continue
        apks = [
            (f.name, f.stat().st_size)
            for f in sorted(sub.iterdir())
            if f.is_file() and f.name.endswith(".apk")
        ]
        feed_ok = (sub / "packages.adb").is_file()
        if not apks and not feed_ok:
            continue
        result[sub.name] = {"apks": apks, "feed_ok": feed_ok}
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--releases", required=True)
    ap.add_argument("--pkgs-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--pages-url", required=True)
    ap.add_argument("--meta", default="")
    ap.add_argument("--devices", default="star_sg350h,zte_f7005mv3,zte_g7615,zte_g7615av5")
    ap.add_argument("--device-ui", choices=["select", "tabs"], default="tabs",
                    help="device switcher style: tab bar (default) or dropdown select")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    releases: list[dict] = []
    rel_path = Path(args.releases)
    if rel_path.exists():
        try:
            data = json.loads(rel_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                releases = data
        except json.JSONDecodeError as exc:
            print(f"[warn] 解析 releases.json 失败：{exc}")

    devices = [d.strip() for d in args.devices.split(",") if d.strip()]
    pkgs_dir = Path(args.pkgs_dir)
    pkg_sets = collect_pkg_sets(pkgs_dir)
    base = args.pages_url.rstrip("/")

    meta: dict = {}
    if args.meta:
        meta_path = Path(args.meta)
        if meta_path.exists():
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    meta = data
            except json.JSONDecodeError as exc:
                print(f"[warn] 解析构建元数据 {meta_path} 失败：{exc}")
        else:
            print(f"[warn] 构建元数据 {meta_path} 不存在，上游/工作流 commit 卡片将显示占位符")

    html_doc = build_html(args, releases, pkg_sets, devices, meta)
    (out_dir / "index.html").write_text(html_doc, encoding="utf-8")

    # 每个机型各写一行 customfeeds.list（方便 wget 写入固件）；索引缺失时不写，避免 wget 拿到 404 地址
    for dev, info in pkg_sets.items():
        target = out_dir / "pkgs" / dev / "customfeeds.list"
        if info["feed_ok"]:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"{base}/pkgs/{dev}/packages.adb\n", encoding="utf-8")
        elif target.exists():
            target.unlink()
    if any(not v["feed_ok"] for v in pkg_sets.values()) or not pkg_sets:
        print("[warn] 存在未生成 packages.adb 的机型：对应机型的在线软件源暂不可用，跳过其 customfeeds.list")
    # 旧的单源共用文件（站点根 customfeeds.list）不再生成，存在则移除
    legacy = out_dir / "customfeeds.list"
    if legacy.exists():
        legacy.unlink()
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    feed_summary = ", ".join(
        f"{d}={'true' if v['feed_ok'] else 'false'}({len(v['apks'])})" for d, v in pkg_sets.items()
    ) or "none"
    print(
        f"[OK] Pages 站点已生成：{out_dir}（{sum(len(v['apks']) for v in pkg_sets.values())} 个 apk，"
        f"{len(releases)} 条 release，按机型软件源：{feed_summary}）"
    )


if __name__ == "__main__":
    main()
