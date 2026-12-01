# -*- coding: utf-8 -*-
"""通过 GitHub API（git data interface）推送本地提交，绕过 github.com 主站。

背景：本机代理对 github.com:443 的 CONNECT 隧道返回 502，
      但 api.github.com 走同一代理正常。
      因此改用 api.github.com 的 Git Data API 完成提交与推送。

原理：
    GitHub 的 create-tree 接口支持直接引用已存在于远端对象库的 blob SHA。
    本地 git 对象与 GitHub 使用同一套 SHA-1 计算，因此本地已有的 blob
    可直接被引用；若远端没有该 blob，则先 create-blob 上传。

用法：
    python app/push_via_api.py            # 推送本地 main 相对远端的提交
    python app/push_via_api.py --dry-run  # 只看流程，不写远端
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.github.com"


def get_credential():
    """从 git 凭据管理器取用户名与 token。"""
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

    def _req(self, method, path, body=None):
        url = path if path.startswith("http") else API + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                raw = r.read().decode("utf-8")
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            raise SystemExit(f"GitHub API {method} {path} 失败：{e.code}\n{detail[:900]}")

    def get_ref(self, branch):
        st, d = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/ref/heads/{branch}")
        return d["object"]["sha"]

    def get_commit(self, sha):
        st, d = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/commits/{sha}")
        return d

    def create_blob(self, data: bytes):
        st, d = self._req("POST", f"/repos/{self.owner}/{self.repo}/git/blobs",
                          {"content": base64.b64encode(data).decode("ascii"),
                           "encoding": "base64"})
        return d["sha"]

    def create_tree(self, base_sha, entries):
        st, d = self._req("POST", f"/repos/{self.owner}/{self.repo}/git/trees",
                          {"base_tree": base_sha, "tree": entries})
        return d["sha"]

    def create_commit(self, tree_sha, parents, message, author):
        st, d = self._req("POST", f"/repos/{self.owner}/{self.repo}/git/commits",
                          {"message": message, "tree": tree_sha, "parents": parents,
                           "author": author})
        return d["sha"]

    def update_ref(self, branch, sha, force=False):
        st, d = self._req("PATCH", f"/repos/{self.owner}/{self.repo}/git/refs/heads/{branch}",
                          {"sha": sha, "force": force})
        return d["object"]["sha"]

    def has_blob(self, sha):
        st, _ = self._req("GET", f"/repos/{self.owner}/{self.repo}/git/blobs/{sha}")
        return st == 200


def git(*args, check=True):
    p = subprocess.run(["git", *args], cwd=BASE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} 失败：{(p.stderr or '').strip()[:600]}")
    return p.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--owner", default=os.environ.get("GITHUB_OWNER"))
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPO", "penalty-monitor"))
    ap.add_argument("--message", default=None)
    args = ap.parse_args()

    user, tok = get_credential()
    if not tok:
        raise SystemExit("未取到 GitHub 凭据")
    owner = args.owner or user
    gh = GitHub(owner, args.repo, tok)
    print(f"仓库：{owner}/{args.repo}　分支：{args.branch}")

    remote_sha = gh.get_ref(args.branch)
    local_sha = git("rev-parse", args.branch)
    print(f"远端 HEAD：{remote_sha[:12]}　本地 HEAD：{local_sha[:12]}")
    if local_sha == remote_sha:
        print("本地与远端一致，无需推送。")
        return

    # 远端基线树：所有新内容都以它为 base，保证未变更文件不重传
    remote_commit = gh.get_commit(remote_sha)
    remote_tree = remote_commit["tree"]["sha"]
    print(f"远端基线树：{remote_tree[:12]}")

    # 收集本地 HEAD 相对远端基线的完整文件清单
    files = git("diff", "--name-status", remote_sha, local_sha).splitlines()
    entries = []
    upload = []          # 需要上传的 blob（本地无对应远端对象）
    print(f"变更文件数：{len(files)}")
    for line in files:
        parts = line.split("\t")
        status = parts[0]
        path = parts[-1]
        if status.startswith("D"):
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": None})
            continue
        meta = git("ls-tree", local_sha, "--", path)
        if not meta:
            continue
        mode, typ, sha = meta.split("\t")[0].split()
        entries.append({"path": path, "mode": mode, "type": typ, "sha": sha})
        upload.append((path, sha, mode, typ))

    if args.dry_run:
        for path, sha, mode, typ in upload:
            size = int(git("cat-file", "-s", sha))
            print(f"  {path:<44} {sha[:10]} {size/1024:8.1f} KB")
        print("\n[dry-run] 未实际写入远端。")
        return

    # 上传本地 blob：GitHub create-blob 对同内容返回相同 SHA，
    # 因此直接按本地 SHA 上传后即可安全引用
    print("上传 blob…")
    uploaded = 0
    for path, sha, mode, typ in upload:
        if typ != "blob":
            continue
        data = subprocess.run(["git", "cat-file", "blob", sha], cwd=BASE,
                              capture_output=True).stdout
        remote_sha_blob = gh.create_blob(data)
        if remote_sha_blob != sha:
            raise SystemExit(f"blob SHA 不一致（{path}）：本地 {sha} vs 远端 {remote_sha_blob}")
        uploaded += 1
    print(f"  已上传 {uploaded} 个 blob")

    tree_sha = gh.create_tree(remote_tree, entries)
    print(f"新树：{tree_sha[:12]}")

    msg = args.message or git("log", "-1", "--format=%B", local_sha).strip()
    author_name = git("log", "-1", "--format=%an", local_sha)
    author_email = git("log", "-1", "--format=%ae", local_sha)
    author_date = git("log", "-1", "--format=%aI", local_sha)

    # GitHub 的 create-commit 会把提交时间规范化为 UTC，
    # 与本地提交（含本地时区偏移）算出的 SHA 不同。
    # 处理方式：先在本地用「远端 SHA 作为 parent」构造提交对象，
    # 推上去后如果 SHA 不一致，就把远端那个提交对象拉回本地并对齐分支，
    # 保证下次常规 git push 不会因历史分叉被拒。
    local_commit = build_local_commit(tree_sha, remote_sha, msg,
                                      author_name, author_email, author_date)
    print(f"本地构造提交：{local_commit[:12]}")

    commit_sha = gh.create_commit(tree_sha, [remote_sha], msg,
                                  {"name": author_name, "email": author_email,
                                   "date": author_date})
    new_sha = gh.update_ref(args.branch, commit_sha)
    print(f"推送完成：{remote_sha[:12]} → {new_sha[:12]}")
    print("提交信息：", msg.splitlines()[0])

    # 本地分支指针指向实际推上去的提交，避免下次推送分叉
    # （远端 commit 对象可能不在本地，需要先拉取其 tree/blob 再构造本地等价对象）
    run_git(["update-ref", f"refs/heads/{args.branch}", new_sha])
    if not has_object(new_sha):
        import_sync = os.path.join(BASE, "app", "sync_remote_ref.py")
        if os.path.exists(import_sync):
            print("同步远端提交对象到本地…")
            subprocess.run([sys.executable, import_sync, "--branch", args.branch],
                           cwd=BASE, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    run_git(["reset", "--soft", new_sha])
    print(f"本地分支已对齐到 {new_sha[:12]}")
    if commit_sha != local_commit:
        print("（GitHub 对提交时间做了时区归一，SHA 与本地构造值不同，"
              "已按远端实际 SHA 对齐本地）")


def build_local_commit(tree_sha, parent_sha, message, name, email, iso_date):
    """在本地构造 commit 对象，返回其 SHA。

    时区必须与原始提交一致：GitHub 保留作者提交时的本地时区偏移，
    转成 UTC 会算出不同的 SHA，导致推送后本地与远端分叉。
    """
    def git_date(iso):
        if not iso:
            return ""
        s = iso.strip()
        if " " in s:            # 已是 "epoch +0800" 形式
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

    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
        "GIT_AUTHOR_DATE": git_date(iso_date),
        "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email,
        "GIT_COMMITTER_DATE": git_date(iso_date),
    })
    r = subprocess.run(["git", "commit-tree", tree_sha, "-p", parent_sha],
                       cwd=BASE,
                       input=(message if message.endswith("\n") else message + "\n").encode("utf-8"),
                       capture_output=True, env=env)
    if r.returncode != 0:
        raise SystemExit("commit-tree 失败：" + r.stderr.decode("utf-8", "replace")[:400])
    return r.stdout.decode().strip()


def run_git(args):
    p = subprocess.run(["git", *args], cwd=BASE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def has_object(sha):
    """判断对象是否真实存在于本地对象库。

    不能用 `git cat-file -e`：它对不存在的对象也可能返回 0
    （校验的是引用可达性）；必须用 cat-file -t 拿到类型。
    """
    r = subprocess.run(["git", "cat-file", "-t", sha], cwd=BASE,
                       capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() not in ("", "missing")


if __name__ == "__main__":
    main()
