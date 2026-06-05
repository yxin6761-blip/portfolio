"""Claude AI 简历评分模块"""

import os
import re
import anthropic


class ResumeScorer:
    def __init__(self, config: dict):
        self.config = config
        scoring_cfg = config.get("scoring", {})

        api_key = scoring_cfg.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError(
                "未找到 Anthropic API Key。\n"
                "请在 config.yaml 的 scoring.anthropic_api_key 中填写，\n"
                "或设置环境变量 ANTHROPIC_API_KEY=sk-ant-xxx"
            )

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = scoring_cfg.get("model", "claude-opus-4-8")
        self.threshold = scoring_cfg.get("score_threshold", 60)

    def score(self, resume: dict) -> dict:
        prompt = self._build_prompt(resume)
        msg = self.client.messages.create(
            model=self.model,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        return self._parse(msg.content[0].text, resume)

    # ---------- internal ----------

    def _build_prompt(self, resume: dict) -> str:
        cfg = self.config
        reqs = cfg.get("requirements", {})
        tech = cfg.get("technical_requirements", {})

        must = "、".join(tech.get("must_have", [])) or "无特殊要求"
        nice = "、".join(tech.get("nice_to_have", [])) or "无"

        return f"""你是一位经验丰富的技术招聘专家，请根据以下职位要求客观评估这份候选人简历。

## 职位：{cfg.get("job_title", "未指定")}

### 硬性要求
- 最低工作年限：{reqs.get("min_experience_years", 0)} 年
- 最低学历：{reqs.get("min_education", "不限")}
- 必须具备技术：{must}

### 加分项
{nice}

### 评分重点
{cfg.get("custom_notes", "综合评估候选人与职位的匹配度。")}

---

## 候选人信息
{self._format_resume(resume)}

---

## 输出要求
请严格按如下格式输出，每行一项，不要添加其他内容：

评分：[0-100整数]
推荐：[是/否]
理由：[不超过40字的核心理由]
优势：[用逗号分隔的2-4个优势点]
不足：[用逗号分隔的1-3个不足点，无则填"无"]
"""

    @staticmethod
    def _format_resume(r: dict) -> str:
        fields = [
            ("姓名", r.get("name")),
            ("当前职位", r.get("current_position")),
            ("当前公司", r.get("current_company")),
            ("工作年限", r.get("experience_years")),
            ("最高学历", r.get("education")),
            ("所在城市", r.get("location")),
            ("期望薪资", r.get("expected_salary")),
            ("技能标签", r.get("tags")),
            ("工作经历", r.get("work_history")),
            ("教育经历", r.get("education_details")),
            ("自我描述", r.get("self_description")),
            ("原始文本", r.get("raw_text")),
        ]
        return "\n".join(f"{k}：{v}" for k, v in fields if v and v.strip())

    def _parse(self, text: str, resume: dict) -> dict:
        result = dict(resume)
        result.setdefault("score", 0)
        result.setdefault("recommended", False)
        result.setdefault("recommendation", "解析失败")
        result.setdefault("strengths", "")
        result.setdefault("weaknesses", "")

        for line in text.strip().splitlines():
            line = line.strip()
            if not line:
                continue
            # 兼容全角/半角冒号
            m = re.match(r"^(评分|推荐|理由|优势|不足)[：:](.+)$", line)
            if not m:
                continue
            key, val = m.group(1), m.group(2).strip()
            if key == "评分":
                nums = re.findall(r"\d+", val)
                result["score"] = int(nums[0]) if nums else 0
            elif key == "推荐":
                result["recommended"] = "是" in val
            elif key == "理由":
                result["recommendation"] = val
            elif key == "优势":
                result["strengths"] = val
            elif key == "不足":
                result["weaknesses"] = val

        result["above_threshold"] = result["score"] >= self.threshold
        return result
