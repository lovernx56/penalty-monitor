# -*- coding: utf-8 -*-
"""把远端 HEAD 提交对象拉入本地 git 对象库，使本地历史与远端一致。

背景：push_via_api.py 走 GitHub git data interface 重建提交，
      得到的 SHA 与本地不同；Actions 自己推送的提交，
      其父提交链也可能不在本地（本地是用 API 通道重建的历史）。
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

    def tree(self, sha):
        st, d = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/trees/{sha}?recursive=1")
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
    """判断对象是否真实存在于本地对象库。

    注意：不能用 `git cat-file -e`，它对不存在的对象也可能返回 0
    （校验的是引用可达性）；必须用 cat-file -t 拿到类型。
    """
    r = subprocess.run(["git", "cat-file", "-t", sha], cwd=BASE,
                       capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() not in ("", "missing")


def write_blob(sha, data):
    p = subprocess.run(["git", "hash-object", "-w", "-t", "blob", "--stdin"], cwd=BASE,
                       input=data, capture_output=True)
    got = p.stdout.decode().strip()
    if got != sha:
        raise SystemExit(f"blob SHA 不符：期望 {sha}，实际 {got}")
    return got


def git_date(iso):
    """ISO 8601 → Git 的 "epoch +0800"。

    GitHub 会原样保留作者提交时的时区偏移，转成 UTC 会算出不同的 SHA。
    """
    if not iso:
        return ""
    s = iso.strip()
    if " " in s:                       # 已是 "epoch +0800"
        return s
    if "T" in s:
        import datetime
        try:
            d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
            off = d.utcoffset() or datetime.timedelta(0)
            total = int(off.total_seconds())
            sign = "+" if total >= 0 else "-"
            total = abs(total)
            return f"{int(d.timestamp())} {sign}{total//3600:02d}{int(total%3600//60):02d}"
        except Exception:
            pass
    return s.replace("Z", "+0000")


def build_env(author, committer):
    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_NAME": author.get("name", "unknown"),
        "GIT_AUTHOR_EMAIL": author.get("email", "unknown@example.com"),
        "GIT_AUTHOR_DATE": git_date(author.get("date", "")),
        "GIT_COMMITTER_NAME": committer.get("name", author.get("name", "unknown")),
        "GIT_COMMITTER_EMAIL": committer.get("email", author.get("email", "u@e.com")),
        "GIT_COMMITTER_DATE": git_date(committer.get("date", author.get("date", ""))),
    })
    return env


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

    # 1. 递归补齐提交链（父提交可能也不在本地）
    chain = []
    cur = remote_sha
    for _ in range(60):
        if has_object(cur):
            break
        c = gh.commit(cur)
        chain.append(c)
        parents = c.get("parents") or []
        if not parents:
            break
        cur = parents[0]["sha"]
    print(f"需补齐 {len(chain)} 层提交")

    for c in reversed(chain):
        tree_sha = c["tree"]["sha"]
        parents = c.get("parents") or []
        msg = c.get("message") or ""
        author = c.get("author") or {}
        committer = c.get("committer") or author
        n = 0
        for e in gh.tree(tree_sha).get("tree", []):
            if e.get("type") == "blob" and e.get("sha") and not has_object(e["sha"]):
                write_blob(e["sha"], gh.blob(e["sha"]))
                n += 1
        if n:
            print(f"  拉取 {n} 个 blob")
        # tree 对象本身本地没有时，用 index 方式重建
        # （递归 tree 含多层目录，mktree 需要逐层构建，直接用
        #   git update-index --index-info + git write-tree 更可靠）
        if not has_object(tree_sha):
            lines = []
            for e in gh.tree(tree_sha).get("tree", []):
                if e.get("type") == "blob" and e.get("sha"):
                    lines.append(f"{e['mode']} {e['sha']}\t{e['path']}")
            env_i = dict(os.environ)
            env_i["GIT_INDEX_FILE"] = os.path.join(
                os.environ.get("TEMP", BASE), f"_sync_idx_{tree_sha[:8]}")
            if os.path.exists(env_i["GIT_INDEX_FILE"]):
                os.remove(env_i["GIT_INDEX_FILE"])
            r0 = subprocess.run(["git", "read-tree", "--empty"], cwd=BASE,
                                capture_output=True, env=env_i)
            r1 = subprocess.run(["git", "update-index", "--index-info"], cwd=BASE,
                                input="\n".join(lines).encode("utf-8"),
                                capture_output=True, env=env_i)
            r2 = subprocess.run(["git", "write-tree"], cwd=BASE,
                                capture_output=True, env=env_i)
            if r2.returncode != 0:
                raise SystemExit("write-tree 失败：" + r2.stderr.decode("utf-8", "replace")[:400])
            made_tree = r2.stdout.decode().strip()
            print(f"  重建 tree {made_tree[:12]}（目标 {tree_sha[:12]}）")
            try:
                os.remove(env_i["GIT_INDEX_FILE"])
            except OSError:
                pass
        args_list = ["git", "commit-tree", tree_sha]
        for p in parents:
            args_list += ["-p", p["sha"]]
        # Git 提交对象的 message 末尾带一个换行，
        # API 返回的 message 通常不含这个换行，需补上才能算出相同 SHA。
        body = msg if msg.endswith("\n") else msg + "\n"
        r = subprocess.run(args_list, cwd=BASE, input=body.encode("utf-8"),
                           capture_output=True, env=build_env(author, committer))
        if r.returncode != 0:
            raise SystemExit("commit-tree 失败：" + r.stderr.decode("utf-8", "replace")[:500])
        made = r.stdout.decode().strip()
        ok = "✓" if made == c["sha"] else f"（目标 {c['sha'][:12]}）"
        print(f"  构造提交 {made[:12]} {ok}")

    # 2. 对齐分支指针
    git("update-ref", f"refs/heads/{args.branch}", remote_sha)
    git("reset", "--soft", remote_sha)
    print(f"本地已对齐到 {remote_sha[:12]}")
    print("状态:", git("status", "--short") or "(clean)")


if __name__ == "__main__":
    main()
