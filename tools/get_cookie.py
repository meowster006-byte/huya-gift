#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
虎牙 Cookie 快速获取助手
本地运行此脚本将弹出浏览器，登录后自动提取并保存完整的 Cookie。
获取的 Cookie 可直接配置到 GitHub Secrets 中用于每日自动运行。
"""

import os
import sys
import time
import json
import argparse
import re
import subprocess
from playwright.sync_api import sync_playwright

DEFAULT_ACCOUNT = os.getenv("HUYA_ACCOUNT", "").strip()
DEFAULT_PASSWORD = os.getenv("HUYA_PASSWORD", "").strip()


def sync_github_secret(cookie_string: str, repository: str) -> None:
    """通过 gh 的标准输入更新 Secret，不在命令行或日志中暴露 Cookie。"""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("仓库必须写成 OWNER/REPO")
    result = subprocess.run(
        ["gh", "secret", "set", "HUYA_COOKIE", "--repo", repository],
        input=cookie_string,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("更新 GitHub Secret 失败；请检查 gh auth status 和仓库权限")


def get_cookie(repository: str | None = None):
    print("=" * 60)
    print("            虎牙 Cookie 获取助手            ")
    print("=" * 60)
    print("即将启动浏览器，您可以：")
    print("1. 使用虎牙 APP 扫码登录")
    print("2. 或直接输入账号密码/短信验证码登录")
    print("登录成功后，脚本会自动检测并提取 Cookie！\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox"
            ]
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        print("[1/3] 正在打开虎牙个人中心...")
        page.goto("https://i.huya.com/")

        # 云端同步模式保留扫码页，避免切到密码登录后看不到二维码。
        if not repository:
            try:
                iframe_elem = page.wait_for_selector("#UDBSdkLgn_iframe", timeout=8000)
                if iframe_elem:
                    frame = iframe_elem.content_frame()
                    pwd_tab = frame.locator("text=密码登录")
                    if pwd_tab.is_visible():
                        pwd_tab.click()
                        time.sleep(0.5)
                        if DEFAULT_ACCOUNT:
                            frame.locator("#username").fill(DEFAULT_ACCOUNT)
                        if DEFAULT_PASSWORD:
                            frame.locator("#password").fill(DEFAULT_PASSWORD)
                        print(f"[提示] 已预填账号 [{DEFAULT_ACCOUNT}]，请在弹出窗口中点击登录（如有滑块请拖动）。")
            except Exception:
                pass

        print("[2/3] 等待登录完成（最长等待 300 秒）...")
        logged_in = False
        start_time = time.time()

        while time.time() - start_time < 300:
            time.sleep(2)
            cookies = context.cookies()
            huya_cookies = [c for c in cookies if "huya.com" in c.get("domain", "")]
            cookie_names = [c["name"] for c in huya_cookies]

            # 检测关键登录态 Cookie
            if any(k in cookie_names for k in ["yyuid", "udb_uid", "udb_biztoken", "udb_passdata"]):
                # 再次确认页面已进入个人中心或头部已登录
                try:
                    body_text = page.inner_text("body")
                    if any(kw in body_text for kw in ["虎牙号", "个人中心", "我的财产", "退出"]):
                        logged_in = True
                        break
                except Exception:
                    pass

        if not logged_in:
            print("[错误] 登录超时或未完成登录！")
            browser.close()
            return False

        print("\n[3/3] 检测到登录成功！正在提取并保存 Cookie...")
        cookies = context.cookies()
        huya_cookies = [c for c in cookies if "huya.com" in c.get("domain", "")]
        cookie_pairs = [f"{c['name']}={c['value']}" for c in huya_cookies]
        cookie_string = "; ".join(cookie_pairs)

        # 保存为文本文件
        with open("huya_cookie.txt", "w", encoding="utf-8") as f:
            f.write(cookie_string)

        # 保存为 JSON 文件
        with open("huya_cookies.json", "w", encoding="utf-8") as f:
            json.dump(huya_cookies, f, ensure_ascii=False, indent=2)

        print("\n" + "=" * 70)
        print("🎉 恭喜！虎牙 Cookie 提取成功！")
        print("本地保存位置: huya_cookie.txt & huya_cookies.json")
        print("=" * 70)
        if repository:
            try:
                sync_github_secret(cookie_string, repository)
            except (OSError, ValueError, RuntimeError) as exc:
                print(f"[错误] {exc}")
                browser.close()
                return False
            print(f"已更新 {repository} 的 HUYA_COOKIE Secret。")
            browser.close()
            return True
        print("\n【GitHub Actions 配置指南】：")
        print("1. 进入您的 GitHub 项目仓库")
        print("2. 点击 Settings -> Secrets and variables -> Actions")
        print("3. 点击 'New repository secret'")
        print("4. Name 填写: HUYA_COOKIE")
        print("5. 从本地 huya_cookie.txt 读取内容并保存为 Secret（不要提交该文件）")
        print("配置完成后，GitHub Actions 即可每天免密全自动运行！\n")

        browser.close()
        return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="扫码登录并获取虎牙 Cookie")
    parser.add_argument("--sync-github", metavar="OWNER/REPO", help="登录后更新指定仓库的 HUYA_COOKIE Secret（需先运行 gh auth login）")
    args = parser.parse_args()
    success = get_cookie(args.sync_github)
    sys.exit(0 if success else 1)
