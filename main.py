#!/usr/bin/env python3
"""BOSS直聘简历智能筛选工具 — 入口"""

import asyncio
import csv
import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.table import Table
from rich import box

load_dotenv()

console = Console()


def load_config(path: str = "config.yaml") -> dict:
    if not Path(path).exists():
        console.print(f"[red]找不到配置文件 {path}，请先复制并填写 config.yaml[/red]")
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_csv(results: list[dict], path: str = "results.csv") -> None:
    columns = [
        "rank", "name", "current_position", "current_company",
        "experience_years", "education", "expected_salary", "location",
        "score", "recommended", "recommendation", "strengths", "weaknesses",
    ]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for i, r in enumerate(results, 1):
            row = {k: r.get(k, "") for k in columns}
            row["rank"] = i
            row["recommended"] = "✓ 推荐" if r.get("recommended") else "✗ 不推荐"
            writer.writerow(row)


def print_table(results: list[dict], threshold: int) -> None:
    table = Table(
        title="📋 简历筛选结果（按 AI 评分排序）",
        box=box.ROUNDED,
        show_lines=True,
        header_style="bold cyan",
    )
    table.add_column("#", style="dim", width=3)
    table.add_column("姓名", min_width=8)
    table.add_column("职位 / 公司", min_width=18)
    table.add_column("年限", width=5)
    table.add_column("学历", width=6)
    table.add_column("期望薪资", width=8)
    table.add_column("AI评分", width=7)
    table.add_column("推荐", width=6)
    table.add_column("核心理由", min_width=20)

    for i, r in enumerate(results, 1):
        score = r.get("score", 0)
        color = "green" if score >= threshold else ("yellow" if score >= threshold - 15 else "red")
        rec_icon = "[green]✓ 是[/green]" if r.get("recommended") else "[red]✗ 否[/red]"

        position_company = r.get("current_position", "-")
        if r.get("current_company"):
            position_company += f"\n[dim]{r['current_company']}[/dim]"

        table.add_row(
            str(i),
            r.get("name", "-"),
            position_company,
            r.get("experience_years", "-"),
            r.get("education", "-"),
            r.get("expected_salary", "-"),
            f"[{color}]{score}[/{color}]",
            rec_icon,
            r.get("recommendation", "-"),
        )

    console.print(table)


async def main() -> None:
    console.rule("[bold cyan]BOSS直聘简历智能筛选工具[/bold cyan]")

    config = load_config()
    console.print(f"职位：[bold]{config['job_title']}[/bold]")
    console.print(f"最多处理：[bold]{config.get('max_resumes', 30)}[/bold] 份简历\n")

    # ── Step 1: 爬取简历 ──
    from scraper import get_resumes  # 延迟导入，避免 Playwright 未安装时报错

    console.print("[yellow]正在启动浏览器……[/yellow]")
    resumes = await get_resumes(
        job_url=config.get("job_url", ""),
        max_count=config.get("max_resumes", 30),
    )

    if not resumes:
        console.print("[red]未获取到任何简历，退出。[/red]")
        return

    console.print(f"\n共获取 [bold]{len(resumes)}[/bold] 份简历，开始 AI 评分……\n")

    # ── Step 2: AI 评分 ──
    from scorer import ResumeScorer

    scorer = ResumeScorer(config)
    results: list[dict] = []
    threshold = config.get("scoring", {}).get("score_threshold", 60)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        console=console,
    ) as progress:
        task = progress.add_task("AI 评分中", total=len(resumes))
        for resume in resumes:
            try:
                result = scorer.score(resume)
            except Exception as e:
                result = dict(resume)
                result.update(score=0, recommended=False, recommendation=f"评分失败: {e}")
            results.append(result)
            progress.advance(task)

    # ── Step 3: 排序 & 输出 ──
    results.sort(key=lambda x: x.get("score", 0), reverse=True)

    console.print()
    print_table(results, threshold)

    output_path = "results.csv"
    save_csv(results, output_path)

    recommended = sum(1 for r in results if r.get("recommended"))
    console.print(
        f"\n[green]推荐候选人：{recommended} 人 / 共 {len(results)} 人[/green]  |  "
        f"结果已保存至 [bold]{output_path}[/bold]"
    )


if __name__ == "__main__":
    asyncio.run(main())
