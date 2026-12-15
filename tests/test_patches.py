import ast
import os
from pathlib import Path
import tempfile
import unittest
from urllib.parse import quote

from patch_bridge import DNS_OLD, IP_OLD, SHORT_HELPER, modify, transform

SAMPLES = {
    "short-filenames": '''
def with_quote_hint(text, hint):
    return text or hint
async def transfer():
    for item in files:
        if item:
            if item:
                file_ids.append(
                    await self.client.upload_file(
                        b.room_id, item["name"], mime, attachment["data"], b.account_id
                    )
                )
''',
    "media-dns-google": 'import os\nimport secrets\ndef sample():\n    if True:\n' + DNS_OLD + '\n',
    "ilink-ipv4-first": 'def sample():\n    if True:\n' + IP_OLD + '\n',
}
SOURCE = os.environ.get("UPSTREAM_WECHAT2DOT_SRC")
UPSTREAM = {
    "short-filenames": "wechat2dot/sync/incoming.py",
    "media-dns-google": "wechat_dot_bridge/media.py",
    "ilink-ipv4-first": "wechat_dot_bridge/transport.py",
}


class PatchTests(unittest.TestCase):
    def test_names(self):
        scope = {}
        exec(SHORT_HELPER, scope)
        f = scope["_wx_upload_filename"]
        self.assertEqual(f("短中文.pdf", 1), ("短中文.pdf", None))
        self.assertEqual(f("short.pdf", 1), ("short.pdf", None))
        name = "一个很长的中文文件名用于测试中英文文件名兼容性.PDF"
        for case in (name, quote(name), "a" * 120 + ".PDF"):
            short, label = f(case, 2)
            self.assertRegex(short, r"^wechat-02-[a-f0-9]{8}\.PDF$")
            self.assertTrue(label)
        self.assertEqual(f(quote(name), 2)[1], name)

    def test_idempotent(self):
        for k, sample in SAMPLES.items():
            with self.subTest(k=k):
                updated = transform(k, sample)
                ast.parse(updated)
                compile(updated, "patched.py", "exec")
                self.assertEqual(updated, transform(k, updated))

    def test_atomic_apply_and_rollback(self):
        for k, sample in SAMPLES.items():
            with self.subTest(k=k), tempfile.TemporaryDirectory() as d:
                p = Path(d) / "entry.py"
                p.write_text(sample)
                modify(p, k, "check")
                self.assertEqual(p.read_text(), sample)
                modify(p, k, "apply")
                self.assertNotEqual(p.read_text(), sample)
                modify(p, k, "rollback")
                self.assertEqual(p.read_text(), sample)

    def test_refuses_unknown_source(self):
        for k in SAMPLES:
            with self.subTest(k=k), self.assertRaises(ValueError):
                transform(k, "# Different implementation\n")

    def test_rollback_preserves_later_edits(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "entry.py"
            k = "media-dns-google"
            p.write_text(SAMPLES[k])
            modify(p, k, "apply")
            later = p.read_text() + "# operator edit\n"
            p.write_text(later)
            with self.assertRaises(ValueError):
                modify(p, k, "rollback")
            self.assertEqual(p.read_text(), later)

    @unittest.skipUnless(SOURCE, "set UPSTREAM_WECHAT2DOT_SRC to test against original tag")
    def test_vetted_upstream_source(self):
        for k, f in UPSTREAM.items():
            with self.subTest(k=k):
                raw = (Path(SOURCE) / f).read_text()
                updated = transform(k, raw)
                self.assertNotEqual(raw, updated)
                compile(updated, f, "exec")
                self.assertEqual(updated, transform(k, updated))
