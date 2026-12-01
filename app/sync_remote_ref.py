# -*- coding: utf-8 -*-
"""把远端 HEAD 提交对象拉入本地 git 对象库，使本地历史与远端一致。

背景：push_via_api.py 走 GitHub git data interface 重建提交，
      得到的 SHA 与本地不同。本地若无该对象，git fetch 又可能因代理受阻。
      本脚本用 API 逐层取回 commit → tree → blob，写入本地对象库，
      然后把分支指针指向远端 SHA，实现历史归一。

用法：
    python app/sync_remote_ref.py            # 拉取并对齐
    python app/sync_remote_ref.py --check    # 只检查差异
"""
import argparse
import base64
import json
import os
import subprocess
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.github.com"


def get_credential():
    p = subprocess.run(["git", "credential", "fill"],
                       input="protocol=https\nhost=github.com\n\n",
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    user = tok = None
    for line in (p.stdout or "").splitlines():
        if line.startswith("username="):
            user = line.split("=", 1)[1]
        elif line.startswith("password="):
            tok = line.split("=", 1)[1]
    return user, tok


class GitHub:
    def __init__(self, owner, repo, token):
        self.owner, self.repo, self.token = owner, repo, token

    def _req(self, method, path):
        url = path if path.startswith("http") else API + path
        req = urllib.request.Request(url, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read().decode("utf-8")
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            raise SystemExit(f"API {method} {path} 失败：{e.code}\n{detail[:600]}")

    def ref(self, branch):
        st, d = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/ref/heads/{branch}")
        return d["object"]["sha"]

    def commit(self, sha):
        st, d = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/commits/{sha}")
        return d

    def tree(self, sha, recursive=True):
        st, d = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/trees/{sha}"
                                + ("?recursive=1" if recursive else ""))
        return d

    def blob(self, sha):
        st, d = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/blobs/{sha}")
        return base64.b64decode(d["content"])


def git(*args, check=True):
    p = subprocess.run(["git", *args], cwd=BASE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} 失败：{(p.stderr or '').strip()[:500]}")
    return p.stdout.strip()


def has_object(sha):
    return subprocess.run(["git", "cat-file", "-e", sha], cwd=BASE,
                          capture_output=True).returncode == 0


def write_blob(sha, data):
    """把 blob 写入本地对象库（git hash-object -w）。"""
    p = subprocess.run(["git", "hash-object", "-w", "-t", "blob", "--stdin"], cwd=BASE,
                       input=data, capture_output=True)
    got = p.stdout.decode().strip()
    if got != sha:
        raise SystemExit(f"blob SHA 不符：期望 {sha}，实际 {got}")
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--owner", default=os.environ.get("GITHUB_OWNER"))
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPO", "penalty-monitor"))
    args = ap.parse_args()

    user, tok = get_credential()
    owner = args.owner or user
    gh = GitHub(owner, args.repo, tok)

    remote_sha = gh.ref(args.branch)
    local_sha = git("rev-parse", args.branch)
    print(f"远端 HEAD：{remote_sha}")
    print(f"本地 HEAD：{local_sha}")

    if remote_sha == local_sha:
        print("已一致，无需同步。")
        return

    if args.check:
        print("存在差异。")
        return

    # 1. 拉取提交对象
    if not has_object(remote_sha):
        c = gh.commit(remote_sha)
        tree_sha = c["tree"]["sha"]
        parents = c.get("parents") or []
        msg = c.get("message") or ""
        author = c.get("author") or {}
        committer = c.get("committer") or author
        # 递归拉取 tree 与 blob
        t = gh.tree(tree_sha, recursive=True)
        n = 0
        for e in t.get("tree", []):
            if e.get("type") == "blob" and e.get("sha"):
                if not has_object(e["sha"]):
                    write_blob(e["sha"], gh.blob(e["sha"]))
                    n += 1
        print(f"已拉取 {n} 个 blob")
        # 构造本地 commit 对象
        # Git 的提交时间带时区偏移（如 "1796106490 +0800"）。
        # GitHub 会原样保留作者提交的时区，因此这里必须保留原始偏移量，
        # 不能统一转成 +0000，否则算出的 SHA 与远端不一致。
        def git_date(iso):
            if not iso:
                return ""
            s = iso.strip()
            # ISO 8601：2026-12-01T14:28:10+08:00 → epoch +0800
            if "T" in s and ("+" in s[10:] or "-" in s[10:]):
                import datetime
                try:
                    d = datetime.datetime.fromisoformat(s)
                    off = d.utcoffset() or datetime.timedelta(0)
                    total = int(off.total_seconds())
                    sign = "+" if total >= 0 else "-"
                    total = abs(total)
                    return f"{int(d.timestamp())} {sign}{total//3600:02d}{int(total%3600//60):02d}"
                except Exception:
                    pass
            # 已是 epoch + offset 形式
            if " " in s:
                return s
            return s.replace("Z", "+0000")

        env = {
            "GIT_AUTHOR_NAME": author.get("name", "unknown"),
            "GIT_AUTHOR_EMAIL": author.get("email", "unknown@example.com"),
            "GIT_AUTHOR_DATE": git_date(author.get("date", "")),
            "GIT_COMMITTER_NAME": committer.get("name", author.get("name", "unknown")),
            "GIT_COMMITTER_EMAIL": committer.get("email", author.get("email", "u@e.com")),
            "GIT_COMMITTER_DATE": git_date(committer.get("date", author.get("date", ""))),
        }
        e2 = dict(os.environ); e2.update(env)
        args_list = ["git", "commit-tree", tree_sha]
        for p in parents:
            args_list += ["-p", p["sha"]]
        r = subprocess.run(args_list, cwd=BASE, input=msg.encode("utf-8"),
                           capture_output=True, env=e2)
        if r.returncode != 0:
            raise SystemExit("commit-tree 失败：" + r.stderr.decode("utf-8", "replace")[:500])
        made = r.stdout.decode().strip()
        print(f"已在本地构造提交对象：{made}")
        if made != remote_sha:
            raise SystemExit(f"提交 SHA 不符：期望 {remote_sha}，实际 {made}")

    # 2. 对齐分支指针
    git("update-ref", f"refs/heads/{args.branch}", remote_sha)
    git("reset", "--soft", remote_sha)
    print(f"本地已对齐到 {remote_sha[:12]}")
    print("状态:", git("status", "--short") or "(clean)")


if __name__ == "__main__":
    main()
