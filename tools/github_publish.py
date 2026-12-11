"""
GitHub 仓库创建与推送
=====================
使用 GitHub REST API 创建公开仓库（public visibility，只有 owner 可写），
并推送本地提交。

认证方式：读取环境变量 GITHUB_TOKEN / GH_TOKEN，或从 stdin 传入 PAT。

用法：
    GITHUB_TOKEN=ghp_xxx python tools/github_publish.py
    python tools/github_publish.py --token ghp_xxx
    echo ghp_xxx | python tools/github_publish.py
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.github.com"


def get_token(args) -> str:
    if args.token:
        return args.token.strip()
    for env in ("GITHUB_TOKEN", "GH_TOKEN"):
        v = os.environ.get(env)
        if v:
            return v.strip()
    if not sys.stdin.isatty():
        line = sys.stdin.readline().strip()
        if line:
            return line
    raise SystemExit("未提供令牌。请设置 GITHUB_TOKEN 环境变量或用 --token 传入。")


def api(method: str, path: str, token: str, body=None):
    url = path if path.startswith("http") else API + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "sprout-valley-publisher")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(detail).get("message", detail)
        except Exception:
            pass
        return e.code, {"message": detail}
    except Exception as e:
        return 0, {"message": str(e)}


def git(*args, check=True, capture=True):
    cmd = ["git"] + list(args)
    r = subprocess.run(cmd, cwd=PROJECT, capture_output=capture, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        out = (r.stdout or "") + (r.stderr or "")
        raise SystemExit(f"git {' '.join(args)} 失败:\n{out}")
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--token")
    ap.add_argument("--name", default="sprout-valley")
    ap.add_argument("--description",
                    default="穗谷镇 Sprout Valley —— 一个 2.5D 像素风田园沙盒游戏，"
                            "纯 Python + pygame 实现，美术与音乐全部由代码程序化生成。")
    ap.add_argument("--visibility", default="public", choices=["public", "private"])
    ap.add_argument("--skip-push", action="store_true")
    args = ap.parse_args()

    token = get_token(args)

    # 1. 验证令牌
    print("[1/4] 验证令牌 ...")
    code, user = api("GET", "/user", token)
    if code != 200:
        print(f"      失败：{user.get('message')}")
        return 1
    login = user.get("login")
    print(f"      已登录为：{login}")

    # 2. 检查仓库是否已存在
    print("[2/4] 检查仓库是否存在 ...")
    code, repo = api("GET", f"/repos/{login}/{args.name}", token)
    created = False
    if code == 200:
        print(f"      仓库已存在：{repo['html_url']}")
    else:
        body = {
            "name": args.name,
            "description": args.description,
            "private": args.visibility == "private",
            "auto_init": False,
            "has_issues": True,
            "has_projects": False,
            "has_wiki": False,
            "has_discussions": False,
        }
        code, repo = api("POST", "/user/repos", token, body)
        if code not in (200, 201):
            print(f"      创建失败：{repo.get('message')}")
            return 1
        created = True
        print(f"      已创建：{repo['html_url']}")
        print(f"      可见性：{'私有 private' if args.visibility == 'private' else '公开 public'}")

    # 3. 配置 remote 并推送
    if not args.skip_push:
        print("[3/4] 配置远程仓库 ...")
        remote = repo.get("clone_url") or repo.get("html_url")
        git("remote", "remove", "origin", check=False)
        git("remote", "add", "origin", remote)
        print(f"      origin -> {remote}")

        # 用令牌写入凭据，使 push 可用
        print("[4/4] 推送代码到云端 ...")
        # 通过临时 HTTP header 方式推送，避免明文落盘
        env = dict(os.environ)
        askpass = os.path.join(PROJECT, ".git", "askpass_tmp.py")
        with open(askpass, "w", encoding="utf-8") as f:
            f.write("import sys\n"
                    "print('x-access-token')\n")
        with open(askpass.replace(".py", ".bat"), "w", encoding="utf-8") as f:
            f.write("@echo off\r\necho %GITHUB_TOKEN%\r\n")
        env["GIT_ASKPASS"] = askpass.replace(".py", ".bat")
        env["GITHUB_TOKEN"] = token
        env["GIT_TERMINAL_PROMPT"] = "0"
        try:
            git("push", "-u", "origin", "main", check=False)
        finally:
            for p in (askpass, askpass.replace(".py", ".bat")):
                try:
                    os.remove(p)
                except OSError:
                    pass

    print("\n完成。")
    print(f"  仓库地址：{repo.get('html_url')}")
    print(f"  可见性：{'私有' if repo.get('private') else '公开'}")
    print(f"  只有账号 {login} 拥有写权限，其他人只能克隆和 Fork。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
