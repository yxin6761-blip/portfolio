"""BOSS直聘简历爬取模块（Playwright）"""

import asyncio
import json
import re
from pathlib import Path
from playwright.async_api import async_playwright, Page, BrowserContext

COOKIES_FILE = Path("cookies.json")
BASE_URL = "https://www.zhipin.com"

# 候选人列表卡片——按优先级尝试
CARD_SELECTORS = [
    ".rec-user-card",
    ".geek-card",
    ".boss-job-item",
    "[class*='geek-item']",
    "[class*='candidate']",
    ".job-list-item",
]

# 各字段提取规则（(css_selector, 属性或 None=innerText)）
FIELD_RULES: dict[str, list[tuple[str, str | None]]] = {
    "name": [
        (".user-name", None),
        (".geek-name", None),
        ("h3", None),
        ("[class*='name']", None),
    ],
    "current_position": [
        (".job-title", None),
        (".expectation-job", None),
        ("[class*='job-title']", None),
        ("[class*='expectation']", None),
    ],
    "current_company": [
        (".company-name", None),
        ("[class*='company']", None),
    ],
    "experience_years": [
        (".work-year", None),
        ("[class*='experience']", None),
        ("[class*='work-year']", None),
    ],
    "education": [
        (".education", None),
        ("[class*='education']", None),
        ("[class*='degree']", None),
    ],
    "location": [
        (".city", None),
        ("[class*='city']", None),
        ("[class*='location']", None),
    ],
    "expected_salary": [
        (".salary", None),
        ("[class*='salary']", None),
        ("[class*='expect-salary']", None),
    ],
    "tags": [
        (".tags", None),
        ("[class*='tag']", None),
    ],
}


async def _extract_field(card, rules: list[tuple[str, str | None]]) -> str:
    for selector, attr in rules:
        try:
            el = await card.query_selector(selector)
            if el:
                if attr:
                    val = await el.get_attribute(attr)
                else:
                    val = await el.inner_text()
                val = val.strip() if val else ""
                if val:
                    return val
        except Exception:
            continue
    return ""


async def _extract_card(card) -> dict | None:
    data: dict[str, str] = {}
    for field, rules in FIELD_RULES.items():
        data[field] = await _extract_field(card, rules)

    # 如果连姓名都没提取到，跳过这张卡片
    if not data.get("name"):
        # 最后尝试：获取整张卡片的文本，给 AI 做参考
        try:
            text = await card.inner_text()
            text = re.sub(r"\s+", " ", text).strip()
            if len(text) > 10:
                data["raw_text"] = text[:500]
                data["name"] = f"候选人_{abs(hash(text)) % 10000:04d}"
            else:
                return None
        except Exception:
            return None

    return data


async def _is_logged_in(page: Page) -> bool:
    try:
        await page.wait_for_selector(
            ".user-name, .boss-name, [class*='user-avatar'], [class*='login-name']",
            timeout=4000,
        )
        return True
    except Exception:
        return False


async def _save_cookies(context: BrowserContext) -> None:
    cookies = await context.cookies()
    COOKIES_FILE.write_text(json.dumps(cookies, ensure_ascii=False, indent=2))


async def _load_cookies(context: BrowserContext) -> None:
    if COOKIES_FILE.exists():
        cookies = json.loads(COOKIES_FILE.read_text())
        await context.add_cookies(cookies)


async def _paginate_and_collect(page: Page, max_count: int) -> list[dict]:
    """翻页收集所有候选人卡片数据"""
    results: list[dict] = []
    page_num = 1

    while len(results) < max_count:
        await page.wait_for_timeout(1500)

        # 尝试各种卡片 selector
        cards = []
        for sel in CARD_SELECTORS:
            try:
                cards = await page.query_selector_all(sel)
                if cards:
                    break
            except Exception:
                continue

        if not cards:
            print(f"  第 {page_num} 页未找到候选人卡片，请检查你是否在正确页面。")
            print("  按 Enter 键继续（或 q+Enter 退出）…")
            user_input = input().strip().lower()
            if user_input == "q":
                break
            continue

        print(f"  第 {page_num} 页找到 {len(cards)} 张候选人卡片")

        for card in cards:
            if len(results) >= max_count:
                break
            data = await _extract_card(card)
            if data:
                results.append(data)

        # 尝试点击"下一页"
        next_btn = None
        for next_sel in ["[class*='next']:not([disabled])", ".btn-next:not(.disabled)", "a.next"]:
            try:
                btn = await page.query_selector(next_sel)
                if btn:
                    disabled = await btn.get_attribute("disabled")
                    cls = await btn.get_attribute("class") or ""
                    if disabled is None and "disabled" not in cls:
                        next_btn = btn
                        break
            except Exception:
                continue

        if next_btn:
            await next_btn.click()
            page_num += 1
        else:
            break  # 已到最后一页

    return results


async def get_resumes(job_url: str = "", max_count: int = 30) -> list[dict]:
    """主入口：返回候选人数据列表"""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 900},
        )

        await _load_cookies(context)
        page = await context.new_page()

        # 打开 BOSS直聘
        target = job_url or f"{BASE_URL}/boss/"
        await page.goto(target, wait_until="domcontentloaded")

        # 检查登录状态
        if not await _is_logged_in(page):
            print("\n请在已打开的浏览器窗口中登录 BOSS直聘……")
            print("登录完成后按 Enter 键继续。")
            input()
            await _save_cookies(context)
            print("登录 Cookie 已保存，下次无需重新登录。")

        # 如果没有指定 URL，让用户手动导航到候选人列表
        if not job_url:
            print("\n请在浏览器中导航到【投递记录】或【候选人列表】页面，")
            print("完成后按 Enter 键开始提取数据。")
            input()

        print("\n开始提取候选人数据……")
        resumes = await _paginate_and_collect(page, max_count)

        await browser.close()
        return resumes
