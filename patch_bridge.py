#!/usr/bin/env python3
"""Narrow, reversible local patches for wechat2dot v2.0.0a4."""
import argparse
import importlib.metadata
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile

VERSION = "2.0.0a4"
MODULES = {
    "short-filenames": "wechat2dot.sync.incoming",
    "media-dns-google": "wechat_dot_bridge.media",
    "ilink-ipv4-first": "wechat_dot_bridge.transport",
}
SHORT_MARKER = "# wxbridge: stable short upload names"
SHORT_HELPER = r'''
# wxbridge: stable short upload names
def _wx_upload_filename(name, index):
    import hashlib
    import re
    from urllib.parse import quote, unquote
    match = re.search(r"\.[A-Za-z0-9]{1,12}$", name)
    if not match or len(quote(name, safe="-_.~")) <= 96:
        return name, None
    tag = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    label = "".join(c if c.isprintable() else " " for c in unquote(name))
    label = " ".join(label.split())[:160]
    return f"wechat-{index:02d}-{tag}{match.group(0)}", label

'''
DNS_OLD = "        addresses = resolve_addresses(CDN_HOST, dns=NETWORK_DNS, proxy=NETWORK_PROXY)"
DNS_NEW = "        addresses = resolve_addresses(CDN_HOST, dns='google', proxy=NETWORK_PROXY)"
DNS_SORT = "        addresses = sorted(addresses, key=lambda a: a[0] != socket.AF_INET)"
IP_OLD = "        return addresses[0][3][0], ttl"
IP_NEW = "        return next((a[3][0] for a in addresses if a[0] == socket.AF_INET), addresses[0][3][0]), ttl"


def change_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("原版代码位置不匹配，请不要强制覆盖。")
    return source.replace(old, new, 1)


def transform(which, s):
    if which == "short-filenames":
        if SHORT_MARKER in s:
            return s
        hook = "\ndef with_quote_hint(text, hint):\n"
        slot = "                file_ids.append(\n"
        call = 'b.room_id, item["name"], mime, attachment["data"], b.account_id'
        s = change_once(s, hook, "\n" + SHORT_HELPER + hook)
        s = change_once(s, slot, '''                upload_name, original = _wx_upload_filename(item["name"], len(file_ids) + 1)
                if original:
                    text = with_quote_hint(text, f"微信原文件名：{original}")
''' + slot)
        return change_once(s, call, call.replace('item["name"]', "upload_name"))
    if which == "media-dns-google":
        if DNS_NEW in s and DNS_SORT in s:
            return s
        if "socket.AF_INET" in s:
            raise ValueError("发现其他媒体网络修改，未覆盖。")
        s = change_once(s, DNS_OLD, DNS_NEW + "\n" + DNS_SORT)
        return change_once(s, "\nimport secrets\n", "\nimport secrets\nimport socket\n")
    if which == "ilink-ipv4-first":
        if IP_NEW in s:
            return s
        return change_once(s, IP_OLD, IP_NEW)
    raise ValueError("未知补丁。")


def atomic_write(path, data, mode):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(name, stat.S_IMODE(mode))
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def modify(path, which, operation):
    if path.is_symlink() or not path.is_file():
        raise ValueError("目标不是普通源文件。")
    mode = path.stat().st_mode
    current = path.read_bytes()
    current_text = current.decode("utf-8")
    backup = path.with_name(path.name + ".before-" + which)
    if operation == "rollback":
        if backup.is_symlink() or not backup.is_file():
            raise ValueError("没有此工具创建的备份，不自动回退。")
        original = backup.read_bytes()
        expected = transform(which, original.decode("utf-8")).encode("utf-8")
        if current == original:
            backup.unlink()
            return "已经是备份版本；移除了过期备份。"
        if expected == original or current != expected:
            raise ValueError("补丁之后有其他改动，未覆盖。")
        compile(original, str(path), "exec")
        atomic_write(path, original, mode)
        backup.unlink()
        return "已回退。重启桥接服务后生效。"
    updated = transform(which, current_text).encode("utf-8")
    compile(updated, str(path), "exec")
    if updated == current:
        return "已存在，不重复修改。"
    if operation == "check":
        return "可应用；未写入任何文件。"
    with backup.open("xb") as f:
        f.write(current)
    try:
        atomic_write(path, updated, mode)
    except OSError:
        backup.unlink(missing_ok=True)
        raise
    return "已应用并生成备份。重启桥接服务后生效。"


def probe_cdn():
    import socket
    from wechat_dot_bridge import media
    from wechat_dot_bridge.net_transport import NetworkFailure
    for mode in ("system", "google"):
        try:
            addrs = media.resolve_addresses(media.CDN_HOST, dns=mode, timeout=8)
            addrs = sorted(addrs, key=lambda a: a[0] != socket.AF_INET)
            r = media.request(media.CDN_HOST, addrs, "GET", "/c2c/download", None, {},
                              timeout=10, max_response=4096, body_statuses=set())
            print(f"{mode}: HTTPS 可达，HTTP {r.status}")
        except NetworkFailure as exc:
            print(f"{mode}: {exc.category} / {exc.phase or '无阶段'}")
    print("无文件凭据的探测不能代替真实附件验收。")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=["check", "apply", "rollback", "probe-cdn"])
    p.add_argument("patch", choices=MODULES, nargs="?")
    args = p.parse_args()
    if os.geteuid() == 0:
        p.exit(2, "请用桥接专用的非 root 用户运行。\n")
    try:
        if importlib.metadata.version("wechat2dot") != VERSION:
            raise ValueError("仅支持 wechat2dot v" + VERSION)
        if args.operation == "probe-cdn":
            if args.patch is not None:
                p.error("probe-cdn 不带补丁参数")
            probe_cdn()
            return
        if not args.patch:
            p.error("请选择补丁")
        spec = importlib.util.find_spec(MODULES[args.patch])
        if spec is None or not spec.origin:
            raise ValueError("找不到已安装的桥接模块。")
        print(modify(Path(spec.origin), args.patch, args.operation))
    except (ValueError, OSError, importlib.metadata.PackageNotFoundError) as exc:
        p.exit(1, f"未完成：{exc}\n")


if __name__ == "__main__":
    main()
