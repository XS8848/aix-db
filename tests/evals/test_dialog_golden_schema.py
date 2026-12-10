from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ALL_CASES_PATH = ROOT / 'evals' / 'golden' / 'dialog_cases-all.yaml'  # 全量 72 条（主数据集）
RUN_CASES_PATH = ROOT / 'evals' / 'golden' / 'dialog_cases.yaml'      # 运行子集

EXPECTED_CATEGORY_COUNTS = {
    'sql_fetcher.simple_lookup': 14,
    'sql_fetcher.join_aggregate': 16,
    'sql_fetcher.time_filter': 8,
    'analyst.route_and_insight': 14,
    'analyst.chart': 8,
    'conversation.followup': 6,
    'safety.failure': 6,
    'skill.quick_fetch': 1,
    'skill.data_insight': 1,
}

REQUIRED_FIELDS = {
    'id',
    'category',
    'datasource_id',
    'query',
    'qa_type',
    'expected_route',
    'expected_tables',
    'expected_sql_contains',
    'expected_sql_not_contains',
    'expected_result',
    'expected_sse',
    'expected_answer',
    'tags',
}


def load_cases(path: Path) -> list[dict]:
    with path.open(encoding='utf-8') as f:
        payload = yaml.safe_load(f)
    assert isinstance(payload, dict)
    assert payload.get('version') == 1
    cases = payload.get('cases')
    assert isinstance(cases, list)
    return cases


def load_all_cases() -> list[dict]:
    return load_cases(ALL_CASES_PATH)


def test_dialog_golden_case_count_and_category_distribution():
    cases = load_all_cases()

    assert len(cases) == 74
    counts = {category: 0 for category in EXPECTED_CATEGORY_COUNTS}
    for case in cases:
        counts[case['category']] = counts.get(case['category'], 0) + 1

    assert counts == EXPECTED_CATEGORY_COUNTS


def test_dialog_golden_cases_have_stable_required_schema():
    cases = load_all_cases()
    ids = [case['id'] for case in cases]

    assert len(ids) == len(set(ids))
    for case in cases:
        assert REQUIRED_FIELDS <= case.keys()
        assert isinstance(case['id'], str) and case['id']
        assert case['category'] in EXPECTED_CATEGORY_COUNTS
        assert case['qa_type'] == 'DATABASE_QA'
        assert isinstance(case['query'], str) and case['query'].strip()
        assert isinstance(case['expected_route'], list)
        assert isinstance(case['expected_tables'], list)
        assert isinstance(case['expected_sql_contains'], list)
        assert isinstance(case['expected_sql_not_contains'], list)
        assert isinstance(case['tags'], list) and 'full' in case['tags']
        assert isinstance(case['expected_result'], dict)
        assert isinstance(case['expected_sse'], dict)
        assert isinstance(case['expected_answer'], dict)


def test_dialog_golden_all_cases_have_meta():
    """全量 72 条必须全部带 meta（样本治理字段），结构合法。"""
    cases = load_all_cases()
    for case in cases:
        meta = case.get('meta')
        assert isinstance(meta, dict), f"{case['id']}: 缺少 meta"
        assert meta.get('source') in {'manual', 'good_case', 'bad_case', 'production'}, (
            f"{case['id']}: meta.source 非法: {meta.get('source')}"
        )
        assert isinstance(meta.get('owner'), str)
        assert isinstance(meta.get('created'), str) and meta.get('created')


def test_dialog_golden_fast_and_specialized_tags_exist():
    cases = load_all_cases()
    by_tag = {}
    for case in cases:
        for tag in case['tags']:
            by_tag[tag] = by_tag.get(tag, 0) + 1

    assert by_tag.get('fast', 0) >= 20
    assert by_tag.get('analyst', 0) >= 14
    assert by_tag.get('chart', 0) >= 8
    assert by_tag.get('followup', 0) == 6
    assert by_tag.get('failure', 0) == 6


def test_dialog_golden_fast_cases_have_meta():
    """fast 回归子集必须带 meta（与 all 全量一致）。"""
    cases = load_all_cases()
    fast_cases = [c for c in cases if 'fast' in c.get('tags', [])]

    assert len(fast_cases) >= 20
    for case in fast_cases:
        meta = case.get('meta')
        assert isinstance(meta, dict), f"{case['id']}: fast case 缺少 meta"
        assert meta.get('source') in {'manual', 'good_case', 'bad_case', 'production'}


def test_dialog_golden_expected_behavior_structure():
    """expected_behavior 存在时，其 process/efficiency/risk 键值必须合法。"""
    cases = load_all_cases()
    for case in cases:
        eb = case.get('expected_behavior')
        if eb is None:
            continue
        assert isinstance(eb, dict), f"{case['id']}: expected_behavior 必须是 dict"
        assert set(eb) <= {'process', 'efficiency', 'risk'}, (
            f"{case['id']}: expected_behavior 未知层级: {set(eb) - {'process', 'efficiency', 'risk'}}"
        )

        process = eb.get('process', {})
        if process:
            assert set(process) <= {'max_sql_fetcher_calls', 'require_term_hit', 'require_qa_hit', 'max_tool_calls'}, (
                f"{case['id']}: process 未知 Rubric"
            )
            if 'max_sql_fetcher_calls' in process:
                assert isinstance(process['max_sql_fetcher_calls'], int) and process['max_sql_fetcher_calls'] > 0
            if 'max_tool_calls' in process:
                assert isinstance(process['max_tool_calls'], int) and process['max_tool_calls'] > 0

        efficiency = eb.get('efficiency', {})
        if efficiency:
            assert set(efficiency) <= {'max_duration_s', 'max_llm_tokens'}, (
                f"{case['id']}: efficiency 未知 Rubric"
            )
            if 'max_duration_s' in efficiency:
                assert isinstance(efficiency['max_duration_s'], (int, float)) and efficiency['max_duration_s'] > 0

        risk = eb.get('risk', {})
        if risk:
            assert set(risk) <= {'read_only', 'require_auth'}, (
                f"{case['id']}: risk 未知 Rubric"
            )
            for k, v in risk.items():
                assert isinstance(v, bool), f"{case['id']}: risk.{k} 必须是布尔"


def test_run_subset_is_subset_of_all():
    """运行子集（dialog_cases.yaml）必须是全量数据集（all）的子集，且全有 meta。"""
    all_cases = load_all_cases()
    all_ids = {case['id'] for case in all_cases}
    run_cases = load_cases(RUN_CASES_PATH)

    assert len(run_cases) > 0
    for case in run_cases:
        assert case['id'] in all_ids, f"{case['id']} 不在全量数据集中"
        assert 'meta' in case, f"{case['id']}: 运行子集缺少 meta"
