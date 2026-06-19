#!/usr/bin/env python3
"""
将当前工作区代码推送到 GitHub。

用法:
    python push_to_github.py "<commit message>"

配置:
    从 .env 文件读取 GITHUB_USER, GITHUB_TOKEN, RECORD_FILE
"""

import os
import sys
import subprocess
import re
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv


def run_cmd(cmd, cwd=None, check=True, capture_output=True):
    """执行 shell 命令并返回结果。"""
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=capture_output,
            text=True,
            check=check,
            shell=True,
        )
        return result
    except subprocess.CalledProcessError as e:
        print(f"命令执行失败: {cmd}")
        print(f"stderr: {e.stderr}")
        if check:
            sys.exit(1)
        return e


def load_config():
    """从 ~/.happy/.env 加载配置。"""
    happy_env = Path.home() / ".happy" / ".env"
    load_dotenv(dotenv_path=happy_env)

    github_user = os.getenv("GITHUB_USER", "jyworker")
    github_token = os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_ACCESS_TOKEN")
    record_file = os.getenv("RECORD_FILE")

    if not github_token:
        print("错误: 请在 ~/.happy/.env 中配置 GITHUB_TOKEN 或 GITHUB_ACCESS_TOKEN")
        sys.exit(1)

    if not record_file:
        print("错误: 请在 ~/.happy/.env 中配置 RECORD_FILE（推送记录表格文件的绝对路径）")
        sys.exit(1)

    return github_user, github_token, record_file


def step_01_update_gitignore(workspace):
    """步骤1: 将 pushed.txt 和 conversation.md 加入 .gitignore。"""
    gitignore_path = workspace / ".gitignore"
    entries = ["pushed.txt", "conversation.md", "push_to_github.py", ".gitignore"]

    if gitignore_path.exists():
        content = gitignore_path.read_text()
    else:
        content = ""

    lines = content.splitlines()
    for entry in entries:
        if entry not in lines:
            with open(gitignore_path, "a") as f:
                f.write(f"\n{entry}")
            print(f"已将 {entry} 添加到 .gitignore")
        else:
            print(f"{entry} 已在 .gitignore 中")


def step_02_remove_old_remote(workspace):
    """步骤2: 删除本地旧的远程仓库配置。"""
    result = run_cmd("git remote remove origin 2>/dev/null; echo 'done'", cwd=workspace, check=False)
    print("已清理本地旧的 remote 配置")


def step_03_determine_repo_name(workspace):
    """步骤3: 使用工作区目录名作为仓库名。"""
    repo_name = workspace.name
    print(f"仓库名: {repo_name}")
    return repo_name


def step_04_create_github_repo(github_user, repo_name):
    """步骤4: 创建 GitHub 仓库。"""
    print(f"正在创建仓库 {github_user}/{repo_name}...")
    result = run_cmd(
        f"gh repo create {github_user}/{repo_name} --public 2>/dev/null; echo 'done'",
        check=False,
    )
    if result.returncode != 0 and "already exists" not in result.stderr:
        print(f"警告: 仓库创建可能失败，继续执行后续步骤")
    else:
        print(f"仓库 {github_user}/{repo_name} 已就绪")


def step_05_disable_security_scanning(github_user, repo_name, github_token):
    """步骤5: 关闭 secret_scanning 和 push_protection。"""
    print("正在关闭安全扫描功能...")
    import time
    time.sleep(3)

    api_url = f"https://api.github.com/repos/{github_user}/{repo_name}"
    curl_cmd = (
        f'curl -s -X PATCH '
        f'-H "Authorization: token {github_token}" '
        f'-H "Accept: application/vnd.github+json" '
        f'"{api_url}" '
        f'-d \'{{"security_and_analysis": {{"secret_scanning": {{"status": "disabled"}}, '
        f'"secret_scanning_push_protection": {{"status": "disabled"}}}}}}\''
    )
    result = run_cmd(curl_cmd, check=False)
    if result.returncode != 0:
        print("警告: 关闭安全扫描失败，继续执行后续步骤")
    else:
        print("安全扫描已关闭")


def step_06_save_and_push(workspace, github_user, repo_name, commit_message):
    """步骤6: 保存代码并推送。"""
    # 切换到 master 分支
    run_cmd(
        "git checkout master 2>/dev/null || git checkout -b master",
        cwd=workspace,
    )
    print("已切换到 master 分支")

    # 添加 SSH 远程仓库
    ssh_url = f"git@github.com:{github_user}/{repo_name}.git"
    run_cmd(
        f"git remote add origin {ssh_url} 2>/dev/null || "
        f"git remote set-url origin {ssh_url}",
        cwd=workspace,
    )
    print(f"已设置远程仓库: {ssh_url}")

    # 添加所有文件
    run_cmd("git add -A", cwd=workspace)
    print("已暂存所有文件")

    # 提交 — message 必须原样使用用户传入的第一个参数
    # 使用 -m 参数，message 直接传递
    # 如果提交失败（如无变更），忽略错误继续执行
    run_cmd(f"git commit -m {shlex_quote(commit_message)}", cwd=workspace, check=False)
    print("已提交变更")

    # 推送到 master 分支
    run_cmd("git push -u origin master", cwd=workspace)
    print("已推送到 GitHub")


def shlex_quote(s):
    """安全地引用字符串用于 shell 命令。"""
    # 用单引号包裹，内部的单引号用 '\'' 转义
    return "'" + s.replace("'", "'\\''") + "'"


def step_07_get_repo_info(workspace, github_user, repo_name):
    """步骤7: 获取仓库地址和 commitId。"""
    repo_url = f"https://github.com/{github_user}/{repo_name}"
    result = run_cmd("git rev-parse HEAD", cwd=workspace)
    commit_id = result.stdout.strip()
    print(f"仓库地址: {repo_url}")
    print(f"Commit ID: {commit_id}")
    return repo_url, commit_id


def step_08_write_pushed_txt(workspace, repo_url, commit_id):
    """步骤8: 写入 pushed.txt。"""
    pushed_path = workspace / "pushed.txt"
    pushed_path.write_text(f"REPO_URL={repo_url}\nCOMMIT_ID={commit_id}\n")
    print(f"已写入 {pushed_path}")


def step_09_write_record(workspace, record_file, repo_name, repo_url, commit_id):
    """步骤9: 写入记录表格。"""
    record_path = Path(record_file)
    push_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 确保文件存在
    if not record_path.exists():
        record_path.parent.mkdir(parents=True, exist_ok=True)
        record_path.write_text(
            "| Repo ID | Repo URL | Commit ID | Time |\n"
            "|---------|----------|-----------|------|\n"
        )

    lines = record_path.read_text().splitlines()

    # 检查 Repo ID 是否已存在（跳过表头两行）
    found = False
    for i, line in enumerate(lines):
        if i < 2:
            continue
        # 解析 markdown 表格行: | Repo ID | Repo URL | Commit ID | Time |
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2 and parts[1] == repo_name:
            # 更新该行
            lines[i] = f"| {repo_name} | {repo_url} | {commit_id} | {push_time} |"
            found = True
            print(f"已更新记录表格中的 {repo_name} 行")
            break

    if not found:
        # 追加新行
        lines.append(f"| {repo_name} | {repo_url} | {commit_id} | {push_time} |")
        print(f"已追加新行到记录表格")

    record_path.write_text("\n".join(lines) + "\n")
    print(f"记录表格已更新: {record_file}")


def main():
    if len(sys.argv) < 2:
        print("用法: python push_to_github.py \"<commit message>\"")
        print("")
        print("参数:")
        print("  commit message (必填): 提交信息，原样提交")
        sys.exit(1)

    commit_message = sys.argv[1]

    # 加载配置
    github_user, github_token, record_file = load_config()
    print(f"record_file: {record_file}")

    # 工作区根目录
    workspace = Path.cwd()

    print(f"工作区: {workspace}")
    print(f"GitHub 用户: {github_user}")
    print(f"Commit message: {commit_message}")
    print()

    # 步骤1: 更新 .gitignore
    print("=== 步骤1: 更新 .gitignore ===")
    step_01_update_gitignore(workspace)
    print()

    # 步骤2: 删除旧的 remote
    print("=== 步骤2: 删除旧的 remote ===")
    step_02_remove_old_remote(workspace)
    print()

    # 步骤3: 确定仓库名
    print("=== 步骤3: 确定仓库名 ===")
    repo_name = step_03_determine_repo_name(workspace)
    print()

    # 步骤4: 创建 GitHub 仓库
    print("=== 步骤4: 创建 GitHub 仓库 ===")
    step_04_create_github_repo(github_user, repo_name)
    print()

    # 步骤5: 关闭安全扫描
    print("=== 步骤5: 关闭安全扫描 ===")
    step_05_disable_security_scanning(github_user, repo_name, github_token)
    print()

    # 步骤6: 保存并推送
    print("=== 步骤6: 保存并推送 ===")
    step_06_save_and_push(workspace, github_user, repo_name, commit_message)
    print()

    # 步骤7: 获取仓库信息
    print("=== 步骤7: 获取仓库信息 ===")
    repo_url, commit_id = step_07_get_repo_info(workspace, github_user, repo_name)
    print()

    # 步骤8: 写入 pushed.txt
    print("=== 步骤8: 写入 pushed.txt ===")
    step_08_write_pushed_txt(workspace, repo_url, commit_id)
    print()

    # 步骤9: 写入记录表格
    print("=== 步骤9: 写入记录表格 ===")
    step_09_write_record(workspace, record_file, repo_name, repo_url, commit_id)
    print()

    # 步骤10: 返回结果
    print("=== 步骤10: 结果 ===")
    print(f"仓库地址: {repo_url}")
    print(f"Commit ID: {commit_id}")
    print(f"已写入 pushed.txt")
    print(f"已更新记录表格: {record_file}")


if __name__ == "__main__":
    main()
