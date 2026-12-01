# -*- coding: utf-8 -*-
"""定位 git 可执行文件。

Windows 计划任务环境里 PATH 可能不含 git（WorkBuddy 用的是内嵌 PortableGit），
且 shell=False 启动时找不到 "git" 会直接报 FileNotFoundError。
这里按优先级给出可用路径。
"""
import glob
import os
import shutil

# WorkBuddy 内嵌 PortableGit 的可能位置
_GIT_GLOBS = [
    r"C:\Users\Administrator\.workbuddy\binaries\PortableGit\versions\*\cmd\git.exe",
    r"C:\Users\Administrator\.workbuddy\binaries\PortableGit\versions\*\usr\bin\git.exe",
    r"C:\Users\Administrator\AppData\Local\Programs\WorkBuddy\resources\vendor\PortableGit\mingw64\bin\git.exe",
    r"C:\Users\Administrator\AppData\Local\Programs\WorkBuddy\resources\vendor\PortableGit\cmd\git.exe",
    r"C:\Program Files\Git\cmd\git.exe",
    r"C:\Program Files\Git\bin\git.exe",
    r"C:\Program Files (x86)\Git\cmd\git.exe",
]

# 补充到 PATH 的目录（Windows 原生 git 需要这些 DLL 同目录）
_PATH_HINTS = [
    r"C:\Users\Administrator\.workbuddy\binaries\PortableGit\versions\*\cmd",
    r"C:\Program Files\Git\cmd",
]


def find_git():
    """返回 git 可执行文件路径；找不到返回 'git'（依赖 PATH）。"""
    # 1) PATH 里找
    p = shutil.which("git")
    if p:
        return p
    # 2) 常见安装路径
    for pat in _GIT_GLOBS:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1]
    return "git"


def path_dirs():
    """返回应加入 PATH 的目录列表。"""
    dirs = []
    for pat in _PATH_HINTS:
        for d in sorted(glob.glob(pat)):
            if os.path.isdir(d) and d not in dirs:
                dirs.append(d)
    return dirs


if __name__ == "__main__":
    print(find_git())
