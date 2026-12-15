from app.answering.postprocess import parse_answer_sentences
from app.domain.citation import ChatMessageCreateRequest, Citation


def test_exploratory_reasoning_tags_exempt_from_factual_verification():
    answer = (
        "该方法在公开基准上实现了 92.3% 的收敛率 [1]。\n"
        "- 〔批判推演〕论文仅在中小规模电路验证，当节点数扩大 10 倍时矩阵求逆可能成为瓶颈。\n"
        "- 〔延伸假设〕如果引入自适应阻尼策略，有望在不增加步数的前提下改善病态非线性电路收敛。\n"
        "- 〔研究启发〕后续可以构造极端温漂与强非线性子电路基准，补充系统性消融实验。"
    )
    cleaned, sentences, invalid = parse_answer_sentences(answer, {1})
    assert invalid == 0
    assert "[1]" in cleaned
    assert len(sentences) == 4
    assert sentences[0].is_factual is True
    assert sentences[0].citation_ids == [1]
    assert sentences[1].is_factual is False
    assert sentences[2].is_factual is False
    assert sentences[3].is_factual is False


def test_citation_and_request_multimodal_exploratory_fields():
    req = ChatMessageCreateRequest(content="分析潜在漏洞", reasoning_mode="exploratory")
    assert req.reasoning_mode == "exploratory"

    cit = Citation(
        id=2,
        chunk_id="p1:c3",
        paper_id="p1",
        paper_short="Sun et al. 2024",
        kind="figure",
        asset_block_id="b_fig_1",
        page_start=3,
        snippet="Figure 2: Convergence comparison",
    )
    assert cit.kind == "figure"
    assert cit.asset_block_id == "b_fig_1"


def test_methodology_mention_and_auto_skill_retrieval():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.base import Base
    from app.services.methodology_service import MethodologyService

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        svc = MethodologyService(db)

        # 1. Explicit @mention resolves immediately
        m_mention, src = svc.resolve_methodology_for_query(
            "u1", "请用 @潜在缺陷 帮我看看第三节", scope="paper"
        )
        assert m_mention is not None
        assert m_mention.id == "builtin:paper_reviewer"
        assert src == "mention"

        # 2. Automatic skill retrieval matches group meeting prep
        m_auto, src2 = svc.resolve_methodology_for_query(
            "u1", "帮我准备明天的组会汇报和导师可能问的问题", scope="paper"
        )
        assert m_auto is not None
        assert m_auto.id == "builtin:group_meeting_prep"
        assert src2 == "auto"

        # 3. Simple factual query does NOT falsely trigger any methodology
        m_none, src3 = svc.resolve_methodology_for_query(
            "u1", "表 2 的准确率是多少？", scope="paper"
        )
        assert m_none is None
        assert src3 == "none"
    finally:
        db.close()
