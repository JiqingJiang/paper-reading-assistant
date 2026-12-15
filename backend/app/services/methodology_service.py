"""Built-in and user-defined research methodology playbooks."""

from __future__ import annotations

from typing import cast

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.db.base import new_uuid7
from app.db.models import MethodologyORM, MethodologySeedStateORM
from app.domain.common import AppError
from app.domain.methodology import (
    MethodologyCreateRequest,
    MethodologyPublic,
    MethodologyStep,
    MethodologyUpdateRequest,
)

BUILTIN_METHODOLOGIES: list[MethodologyPublic] = [
    MethodologyPublic(
        id="builtin:paper_deep_read",
        name="精读拆解 7 步法",
        scope="paper",
        description="拒绝空洞摘要复述，按问题瓶颈、人话直觉、主链路、隐含假设、实验审计与局限逐项扒开这篇论文。",
        default_prompt="请按「精读拆解 7 步法」深度拆解这篇论文的核心问题、方法主链路、隐含假设、实验说服力与局限。",
        recommended_mode="auto",
        steps=[
            MethodologyStep(
                title="1. 真问题与旧痛点",
                question="这篇论文到底要解决什么具体技术瓶颈？前人方法具体卡死在哪里（不要写宏观背景）？",
            ),
            MethodologyStep(
                title="2. 一句人话核心直觉",
                question="剥离所有学术包装和陌生术语，用一句大白话说清它的核心 Idea 是什么？",
            ),
            MethodologyStep(
                title="3. 方法主链路",
                question="按「输入 → 核心机制/关键公式 → 输出」拆成 3~5 步，并标出对应的图、表或公式位置。",
            ),
            MethodologyStep(
                title="4. 隐含假设与边界条件",
                question="该方法成立偷偷依赖哪些前提条件？在什么数据规模、问题结构或场景下会失效？",
            ),
            MethodologyStep(
                title="5. 实验说服力审计",
                question="对比了哪些 Baseline？指标提升主要来自哪个模块（消融实验）？是否存在回避未测的维度？",
            ),
            MethodologyStep(
                title="6. 局限与未解 Trade-off",
                question="作者承认了哪些局限？该方法在精度、速度、内存、泛化或复杂度之间牺牲了什么？",
            ),
            MethodologyStep(
                title="7. 复现与迁移成本",
                question="落地或复现需要哪些数据集、算力、工具链或开源代码？论文是否给出了代码/数据链接？",
            ),
        ],
        system_hint="请用中文逐条按 Markdown 三级标题（###）输出；每个事实陈述后必须紧跟原文引用角标 [n]；如果论文原文确实未提及某项，请明确写「论文未提及」，严禁脑补。",
        is_builtin=True,
    ),
    MethodologyPublic(
        id="builtin:paper_reviewer",
        name="潜在缺陷与遗漏审计",
        scope="paper",
        description="不止提取原文，而是以顶会审稿人视角反向审计论文「没写什么、漏了什么、哪里站不住脚」。",
        default_prompt="请对这篇论文进行深度缺陷与遗漏审计，找出隐含假设、实验盲区、未报告开销及潜在逻辑漏洞。",
        recommended_mode="auto",
        steps=[
            MethodologyStep(
                title="1. 隐含前提与未声明假设",
                question="方法成立偷偷依赖了哪些论文未明说或轻描淡写的前提条件？一旦打破这些前提会怎样？",
            ),
            MethodologyStep(
                title="2. 实验对比盲区与消融遗漏",
                question="Baseline 是否偏弱/过时？哪些关键模块缺少消融实验，或者指标提升无法排除调参/工程红利？",
            ),
            MethodologyStep(
                title="3. 未报告的关键指标与隐性开销",
                question="论文是否回避了时间复杂度、显存/内存开销、失败率、极端规模或方差稳定性等关键维度？",
            ),
            MethodologyStep(
                title="4. 边界失效与泛化风险",
                question="在哪些输入规模、分布偏移或极端边界 Case 下，该方法最容易性能崩塌或无法收敛？",
            ),
            MethodologyStep(
                title="5. 可立项的改进切入点",
                question="针对上述遗漏和缺陷，如果在此基础上做下一篇工作，最值得攻克哪 1~2 个具体问题？",
            ),
        ],
        system_hint="重要：请严格区分两类内容——引用论文已有做法/数据时必须紧跟 [n] 角标；指出论文「未报告的遗漏项或潜在缺陷」时，请用「【遗漏/缺陷分析】」明确标注，做到有理有据而不编造原文不存在的实验数据。",
        is_builtin=True,
    ),
    MethodologyPublic(
        id="builtin:group_meeting_prep",
        name="组会汇报 + 导师拷问",
        scope="both",
        description="一键生成 8 页组会 PPT 讲稿大纲，并附带导师/评委高频追问 5 题与带原文依据的参考回答。",
        default_prompt="请为这篇/这组论文生成一份「8 页组会汇报 PPT 大纲」，并模拟「导师高频拷问 5 题与参考回答」。",
        recommended_mode="auto",
        steps=[
            MethodologyStep(
                title="1. 8 页组会 PPT 讲稿大纲",
                question="按 8 页结构输出每页标题 + 3 条核心要点 + 口头讲解词：P1 一句话结论 / P2 背景与旧痛点 / P3 核心 Idea 直觉 / P4 方法主链路与关键公式 / P5 核心实验结果与对比 / P6 消融与局限反思 / P7 对本课题的启发与可借用点 / P8 复现或后续行动建议。",
            ),
            MethodologyStep(
                title="2. 导师高频拷问 5 题 + 标准回答",
                question="站在严厉导师视角提出 5 个组会上最容易把学生问住的尖锐问题（涵盖动机合理性、对比公平性、边界条件、复现难度、与本课题关系），并为每题给出简洁、有原文依据 [n] 的参考回答。",
            ),
        ],
        system_hint="PPT 大纲要简洁直观、适合直接贴进幻灯片和笔记；每条关键实验数据与方法结论均需标注原文角标 [n]。",
        is_builtin=True,
    ),
    MethodologyPublic(
        id="builtin:concept_plain",
        name="概念/公式 5 步讲人话",
        scope="both",
        description="禁止拿陌生名词套娃：用人话定义 → 旧痛点 → 主链路 → 与已知概念的关系 → 适用与不适用边界。",
        default_prompt="请用「5 步讲人话」拆解这篇论文中最核心的新概念或关键公式。",
        recommended_mode="fast",
        steps=[
            MethodologyStep(
                title="1. 它是什么？（一句人话）",
                question="用一句通俗人话定义它，禁止拿另一个陌生专业名词来解释它。",
            ),
            MethodologyStep(
                title="2. 为什么会出现？",
                question="以前怎么做的？旧方案具体痛在哪里，才逼出了这个概念/方法？",
            ),
            MethodologyStep(
                title="3. 它怎么工作的？（主链路）",
                question="只画核心主链路：输入是什么 → 核心机制怎么处理 → 输出是什么（先不陷入细枝末节）。",
            ),
            MethodologyStep(
                title="4. 和已知概念是什么关系？",
                question="它替代谁、补充谁、依赖谁？和最像的已有方法本质区别在哪里？",
            ),
            MethodologyStep(
                title="5. 什么时候用、什么时候不用？",
                question="结合论文给出一个最适合的场景，再给出一个不适合或会失效的场景。",
            ),
        ],
        system_hint="语言务必直白清晰、贴近直觉，但关键事实和数据必须忠实于论文原文并附带 [n] 角标；结合通用类比解释时可简要标注。",
        is_builtin=True,
    ),
    MethodologyPublic(
        id="builtin:multi_innovation_gap",
        name="找论文创新点（Research Gap）",
        scope="multi",
        description="跨多篇论文聚合高频局限、未解 Trade-off 与方法迁移机会，产出带原文证据的候选研究 Idea。",
        default_prompt="请跨所选论文挖掘高频局限、未解 Trade-off 和方法组合迁移机会，并给出 2~3 个可验证的创新点 Idea。",
        recommended_mode="agentic",
        steps=[
            MethodologyStep(
                title="1. 高频局限交集",
                question="哪几个痛点或短板在多篇论文的 Limitations / 实验结果中反复出现？逐一列出对应论文证据。",
            ),
            MethodologyStep(
                title="2. 跨论文未解的 Trade-off",
                question="A 论文为了指标 X 牺牲了 Y，B 论文为了 Y 牺牲了 X——当前文献中尚未打通的核心矛盾是什么？",
            ),
            MethodologyStep(
                title="3. 方法迁移与组合机会",
                question="把某篇论文的核心机制迁移到另一篇论文的问题或约束场景下，是否可行？核心技术障碍是什么？",
            ),
            MethodologyStep(
                title="4. 候选创新点卡片（2~3 个）",
                question="输出 2~3 个结构化候选 Idea，每个包含：Idea 标题、针对的 Gap、核心思路、最小验证实验设计、主要风险点。",
            ),
        ],
        system_hint="严格基于所选论文的真实证据推演 Gap，每个引用的论文短板与指标必须标注 [n]；候选 Idea 需清晰区分「来自原文的 Gap 证据」与「提出的改进假设」。",
        is_builtin=True,
    ),
    MethodologyPublic(
        id="builtin:multi_domain_map",
        name="速通科研子领域全景",
        scope="multi",
        description="跨多篇文献快速建立领域地图：评价指标、技术路线流派、演进主线与当前核心瓶颈。",
        default_prompt="请综合所选论文，按「问题与指标 → 技术流派 → 演进主线 → 当前核心矛盾」梳理该研究方向全景。",
        recommended_mode="agentic",
        steps=[
            MethodologyStep(
                title="1. 核心问题与评价指标",
                question="这些论文共同在解决什么问题？公认的核心评价指标和常用 Benchmark/数据集是什么？",
            ),
            MethodologyStep(
                title="2. 技术路线流派",
                question="按核心思路可以把所选论文分成哪几派？每一派的代表作、优势和致命短板分别是什么？",
            ),
            MethodologyStep(
                title="3. 演进主线",
                question="按时间或技术迭代脉络，后来的工作分别针对早期工作的什么缺陷做了改进？",
            ),
            MethodologyStep(
                title="4. 当前核心矛盾与开放问题",
                question="整个方向目前最痛的瓶颈是什么？未来最可能产生突破的变化方向在哪里？",
            ),
        ],
        system_hint="如涉及多篇论文对比，可使用简洁 Markdown 表格辅助呈现；每条具体结论与数据必须标注 [n] 角标。",
        is_builtin=True,
    ),
    MethodologyPublic(
        id="builtin:multi_related_work",
        name="结构化 Related Work 写作",
        scope="multi",
        description="拒绝「A 做了 X，B 做了 Y」流水账，按分类维度（Taxonomy）归类评述并自然引出研究动机。",
        default_prompt="请基于所选论文，按学术分类维度（Taxonomy）撰写一段可直接用于论文的相关工作（Related Work）草稿。",
        recommended_mode="agentic",
        steps=[
            MethodologyStep(
                title="1. 分类维度（Taxonomy）",
                question="先用 2~3 句话定义清晰的分类标准，将所选文献划分为 2~3 个逻辑互斥的类别。",
            ),
            MethodologyStep(
                title="2. 分派综述与对比评述",
                question="按类别凝练各派代表工作的核心机制与实证表现，避免逐篇报流水账，突出类间差异。",
            ),
            MethodologyStep(
                title="3. 共性短板与研究动机引出",
                question="在结尾段总结现有各派工作的共性局限，自然过渡到下一步研究需要解决的核心 Gap。",
            ),
        ],
        system_hint="使用规范的中文学术写作风格，行文连贯，每个关于某篇论文的方法或结果陈述必须附带对应引用角标 [n]。",
        is_builtin=True,
    ),
]

_BUILTIN_MAP: dict[str, MethodologyPublic] = {m.id: m for m in BUILTIN_METHODOLOGIES}


class MethodologyService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self._ensure_table()

    def _ensure_table(self) -> None:
        bind = self.db.get_bind()
        if bind is not None:
            cast(Table, MethodologyORM.__table__).create(bind=bind, checkfirst=True)
            cast(Table, MethodologySeedStateORM.__table__).create(bind=bind, checkfirst=True)

    def _ensure_seeded(self, user_id: str) -> None:
        """Materialize default methodologies as editable/deletable rows once per user."""
        if self.db.get(MethodologySeedStateORM, user_id) is not None:
            return
        existing_names = set(
            self.db.scalars(
                select(MethodologyORM.name).where(MethodologyORM.user_id == user_id)
            ).all()
        )
        for tpl in BUILTIN_METHODOLOGIES:
            if tpl.name in existing_names:
                continue
            self.db.add(
                MethodologyORM(
                    id=new_uuid7(),
                    user_id=user_id,
                    name=tpl.name,
                    scope=tpl.scope,
                    description=tpl.description,
                    default_prompt=tpl.default_prompt,
                    recommended_mode=tpl.recommended_mode,
                    steps=[s.model_dump() for s in tpl.steps],
                    system_hint=tpl.system_hint,
                )
            )
        self.db.add(MethodologySeedStateORM(user_id=user_id))
        self.db.commit()

    def _orm_to_public(self, row: MethodologyORM) -> MethodologyPublic:
        steps = [MethodologyStep.model_validate(s) for s in (row.steps or [])]
        return MethodologyPublic(
            id=row.id,
            name=row.name,
            scope=row.scope,
            description=row.description,
            default_prompt=row.default_prompt,
            recommended_mode=row.recommended_mode,
            steps=steps,
            system_hint=row.system_hint,
            is_builtin=False,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def list_methodologies(self, user_id: str, scope: str = "all") -> list[MethodologyPublic]:
        self._ensure_seeded(user_id)
        rows = self.db.scalars(
            select(MethodologyORM)
            .where(MethodologyORM.user_id == user_id)
            .order_by(MethodologyORM.created_at.asc(), MethodologyORM.id.asc())
        ).all()
        items = [self._orm_to_public(r) for r in rows]
        if scope in ("paper", "multi"):
            items = [m for m in items if m.scope in (scope, "both")]
        return items

    def get_methodology(self, user_id: str, methodology_id: str) -> MethodologyPublic | None:
        self._ensure_seeded(user_id)
        row = self.db.scalar(
            select(MethodologyORM).where(
                MethodologyORM.id == methodology_id,
                MethodologyORM.user_id == user_id,
            )
        )
        if row is not None:
            return self._orm_to_public(row)
        # Backward compatibility: allow resolving legacy builtin:* IDs by template name
        if methodology_id in _BUILTIN_MAP:
            legacy = _BUILTIN_MAP[methodology_id]
            by_name = self.db.scalar(
                select(MethodologyORM).where(
                    MethodologyORM.user_id == user_id,
                    MethodologyORM.name == legacy.name,
                )
            )
            return self._orm_to_public(by_name) if by_name is not None else legacy
        return None

    def create_methodology(self, user_id: str, req: MethodologyCreateRequest) -> MethodologyPublic:
        self._ensure_seeded(user_id)
        default_prompt = (
            req.default_prompt.strip() or f"请严格按照「{req.name.strip()}」方法论分析当前文献。"
        )
        row = MethodologyORM(
            id=new_uuid7(),
            user_id=user_id,
            name=req.name.strip(),
            scope=req.scope,
            description=req.description.strip(),
            default_prompt=default_prompt,
            recommended_mode=req.recommended_mode,
            steps=[s.model_dump() for s in req.steps],
            system_hint=req.system_hint.strip(),
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return self._orm_to_public(row)

    def update_methodology(
        self, user_id: str, methodology_id: str, req: MethodologyUpdateRequest
    ) -> MethodologyPublic:
        self._ensure_seeded(user_id)
        row = self.db.scalar(
            select(MethodologyORM).where(
                MethodologyORM.id == methodology_id,
                MethodologyORM.user_id == user_id,
            )
        )
        if row is None:
            raise AppError("METHODOLOGY_NOT_FOUND", "未找到该方法论模板。", 404)
        if req.name is not None:
            row.name = req.name.strip()
        if req.scope is not None:
            row.scope = req.scope
        if req.description is not None:
            row.description = req.description.strip()
        if req.default_prompt is not None:
            row.default_prompt = req.default_prompt.strip()
        if req.recommended_mode is not None:
            row.recommended_mode = req.recommended_mode
        if req.steps is not None:
            row.steps = [s.model_dump() for s in req.steps]
        if req.system_hint is not None:
            row.system_hint = req.system_hint.strip()
        self.db.commit()
        self.db.refresh(row)
        return self._orm_to_public(row)

    def delete_methodology(self, user_id: str, methodology_id: str) -> None:
        self._ensure_seeded(user_id)
        row = self.db.scalar(
            select(MethodologyORM).where(
                MethodologyORM.id == methodology_id,
                MethodologyORM.user_id == user_id,
            )
        )
        if row is None:
            raise AppError("METHODOLOGY_NOT_FOUND", "未找到该方法论模板。", 404)
        self.db.delete(row)
        self.db.commit()

    def restore_defaults(self, user_id: str) -> list[MethodologyPublic]:
        """Restore any deleted default methodology templates without overwriting customized ones."""
        self._ensure_seeded(user_id)
        existing_names = set(
            self.db.scalars(
                select(MethodologyORM.name).where(MethodologyORM.user_id == user_id)
            ).all()
        )
        added = False
        for tpl in BUILTIN_METHODOLOGIES:
            if tpl.name in existing_names:
                continue
            self.db.add(
                MethodologyORM(
                    id=new_uuid7(),
                    user_id=user_id,
                    name=tpl.name,
                    scope=tpl.scope,
                    description=tpl.description,
                    default_prompt=tpl.default_prompt,
                    recommended_mode=tpl.recommended_mode,
                    steps=[s.model_dump() for s in tpl.steps],
                    system_hint=tpl.system_hint,
                )
            )
            added = True
        if added:
            self.db.commit()
        return self.list_methodologies(user_id, scope="all")

    def resolve_methodology_for_query(
        self,
        user_id: str,
        query: str,
        *,
        scope: str = "all",
        explicit_id: str | None = None,
    ) -> tuple[MethodologyPublic | None, str]:
        """Resolve methodology via explicit selection, @mention, or automatic skill retrieval."""
        if explicit_id:
            found = self.get_methodology(user_id, explicit_id)
            if found is not None:
                return found, "manual"

        q = query.strip()
        if not q:
            return None, "none"

        candidates = self.list_methodologies(user_id, scope=scope)
        ordered = sorted(candidates, key=lambda m: -len(m.name))

        # 1. Explicit @mention in prompt text
        if "@" in q:
            q_lower = q.lower()
            for m in ordered:
                if f"@{m.name.lower()}" in q_lower:
                    return m, "mention"
            import re

            tokens = [
                t.strip().lower() for t in re.findall(r"@([^\s@，。！？,.:：；;]+)", q) if t.strip()
            ]
            for tok in tokens:
                if len(tok) < 2:
                    continue
                for m in ordered:
                    if tok in m.name.lower():
                        return m, "mention"

        # 2. Automatic skill-like retrieval based on intent signals
        best_m: MethodologyPublic | None = None
        best_score = 0
        q_lower = q.lower()
        for m in ordered:
            score = _score_methodology_match(m, q_lower)
            if score > best_score:
                best_score = score
                best_m = m

        if best_m is not None and best_score >= 2:
            return best_m, "auto"
        return None, "none"


_BUILTIN_AUTO_SIGNALS: dict[str, tuple[str, ...]] = {
    "builtin:group_meeting_prep": (
        "组会",
        "汇报",
        "ppt",
        "幻灯片",
        "导师拷问",
        "导师会问",
        "导师提问",
        "答辩",
    ),
    "builtin:paper_reviewer": (
        "漏洞",
        "缺陷",
        "遗漏",
        "审稿",
        "消融遗漏",
        "盲区",
        "批判",
        "哪里站不住脚",
        "找茬",
        "不足之处",
    ),
    "builtin:concept_plain": (
        "讲人话",
        "人话",
        "大白话",
        "通俗解释",
        "5步",
        "五步",
        "通俗讲",
    ),
    "builtin:multi_innovation_gap": (
        "创新点",
        "research gap",
        "研究空白",
        "可做的方向",
        "下一篇工作",
        "切入点",
        "选题",
    ),
    "builtin:multi_domain_map": (
        "领域全景",
        "技术流派",
        "演进主线",
        "子领域",
        "速通",
        "领域地图",
    ),
    "builtin:multi_related_work": (
        "related work",
        "相关工作",
        "taxonomy",
        "综述草稿",
    ),
    "builtin:paper_deep_read": (
        "精读",
        "7步",
        "七步",
        "深度拆解",
        "全面拆解",
    ),
}

_BUILTIN_SIGNALS_BY_NAME: dict[str, tuple[str, ...]] = {
    m.name: _BUILTIN_AUTO_SIGNALS[m.id]
    for m in BUILTIN_METHODOLOGIES
    if m.id in _BUILTIN_AUTO_SIGNALS
}


def _score_methodology_match(m: MethodologyPublic, q_lower: str) -> int:
    """Compute intent match score for automatic skill retrieval (threshold >= 2)."""
    score = 0
    if m.name.lower() in q_lower:
        score += 4

    signals = _BUILTIN_AUTO_SIGNALS.get(m.id) or _BUILTIN_SIGNALS_BY_NAME.get(m.name, ())
    if signals:
        hits = sum(1 for kw in signals if kw in q_lower)
        if hits >= 2:
            score += 3
        elif hits == 1:
            score += 2
        return score

    # Custom user methodology: match by step titles
    step_hits = 0
    for st in m.steps:
        clean_title = st.title.lstrip("0123456789.、 ").strip().lower()
        if len(clean_title) >= 3 and clean_title in q_lower:
            step_hits += 1
    if step_hits >= 1:
        score += 2
    return score


def build_methodology_instruction(methodology: MethodologyPublic) -> str:
    """Compile a methodology playbook into strict system instructions for grounded QA."""
    lines = [
        f"\n【启用科研方法论：{methodology.name}】",
        "你必须严格按照以下结构化步骤逐条回答，使用 Markdown 三级标题（###）对应每一条：",
    ]
    for idx, step in enumerate(methodology.steps, start=1):
        title = step.title if step.title.startswith(f"{idx}.") else f"{idx}. {step.title}"
        lines.append(f"- {title}：{step.question}")
    lines.append(
        "证据规范：每个来自论文的事实、数值或局限陈述后必须紧跟对应证据角标 [n]；"
        "若某一项在提供的原文证据中未提及，请直接写出「论文未提及」，不要编造。"
    )
    if methodology.system_hint:
        lines.append(f"补充要求：{methodology.system_hint}")
    return "\n".join(lines)
