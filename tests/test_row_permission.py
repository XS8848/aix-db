"""行级权限注入逻辑单元测试（纯 sqlglot 层，不依赖 DB）"""

from sqlglot import parse_one

from common.row_permission import _inject_select, _tree_to_condition


def _make_perms(tree, field_names=None):
    """构造 _inject_select 需要的 perms 结构"""
    return {
        "orders": {
            "tree": tree,
            "field_names": field_names
            or {1: "region_id", 2: "status", 3: "total_amount"},
        }
    }


def _inject(sql, tree, field_names=None):
    ast = parse_one(sql, read="mysql")
    _inject_select(ast, _make_perms(tree, field_names), user_id=42, dialect="mysql")
    return ast.sql(dialect="mysql")


def _item(field_id, term, value=None):
    return {
        "type": "item",
        "field_id": field_id,
        "filter_type": "logic",
        "term": term,
        "value": value,
        "enum_value": [],
        "sub_tree": None,
    }


def _tree(logic, items):
    return {"logic": logic, "items": items}


class TestTreeToCondition:
    def test_eq_single(self):
        cond = _tree_to_condition(
            _tree("or", [_item(1, "eq", "east")]), 42, {1: "region_id"}
        )
        assert cond.sql() == "region_id = 'east'"

    def test_eq_number_value(self):
        cond = _tree_to_condition(
            _tree("or", [_item(3, "gt", "100")]), 42, {3: "total_amount"}
        )
        assert cond.sql() == "total_amount > 100"

    def test_null_not_null(self):
        c1 = _tree_to_condition(_tree("or", [_item(2, "null")]), 42, {2: "status"})
        assert c1.sql() == "status IS NULL"
        c2 = _tree_to_condition(_tree("or", [_item(2, "not_null")]), 42, {2: "status"})
        assert c2.sql() == "NOT status IS NULL"

    def test_empty_not_empty(self):
        c1 = _tree_to_condition(_tree("or", [_item(2, "empty")]), 42, {2: "status"})
        assert "= ''" in c1.sql() and "IS NULL" in c1.sql()
        c2 = _tree_to_condition(_tree("or", [_item(2, "not_empty")]), 42, {2: "status"})
        assert "NOT" in c2.sql()

    def test_in_list(self):
        cond = _tree_to_condition(
            _tree("or", [_item(2, "in", "a,b,c")]), 42, {2: "status"}
        )
        assert cond.sql() == "status IN ('a', 'b', 'c')"

    def test_not_in(self):
        cond = _tree_to_condition(
            _tree("or", [_item(2, "not in", ["x", "y"])]), 42, {2: "status"}
        )
        assert "NOT" in cond.sql() and "IN" in cond.sql()

    def test_like_wrapped(self):
        cond = _tree_to_condition(
            _tree("or", [_item(2, "like", "完成")]), 42, {2: "status"}
        )
        assert cond.sql() == "status LIKE '%完成%'"

    def test_and_logic(self):
        tree = _tree("and", [_item(1, "eq", "east"), _item(2, "eq", "active")])
        cond = _tree_to_condition(tree, 42, {1: "region_id", 2: "status"})
        assert "AND" in cond.sql()

    def test_nested_tree(self):
        tree = _tree(
            "or",
            [
                _item(1, "eq", "east"),
                {
                    "type": "tree",
                    "sub_tree": _tree(
                        "and", [_item(2, "eq", "a"), _item(2, "eq", "b")]
                    ),
                },
            ],
        )
        cond = _tree_to_condition(tree, 42, {1: "region_id", 2: "status"})
        assert "OR" in cond.sql() and "AND" in cond.sql()

    def test_sys_param_user_id(self):
        tree = _tree("or", [_item(1, "eq", "${sysParams.userId}")])
        cond = _tree_to_condition(tree, 42, {1: "region_id"})
        assert cond.sql() == "region_id = 42"

    def test_unresolved_param_fail_closed(self):
        tree = _tree("or", [_item(1, "eq", "${sysParams.unknown}")])
        cond = _tree_to_condition(tree, 42, {1: "region_id"})
        assert cond.sql() == "1 = 0"  # 永假条件

    def test_unknown_term_skipped(self):
        tree = _tree("or", [_item(1, "bogus_op", "x")])
        cond = _tree_to_condition(tree, 42, {1: "region_id"})
        assert cond is None

    def test_missing_field_mapping_skipped(self):
        tree = _tree("or", [_item(999, "eq", "x")])
        cond = _tree_to_condition(tree, 42, {1: "region_id"})
        assert cond is None


class TestInjectSelect:
    def test_no_where_injected(self):
        sql = _inject("SELECT * FROM orders", _tree("or", [_item(1, "eq", "east")]))
        assert "WHERE" in sql and "region_id" in sql

    def test_existing_where_merged(self):
        sql = _inject(
            "SELECT * FROM orders WHERE status = 'active'",
            _tree("or", [_item(1, "eq", "east")]),
        )
        assert sql.count("WHERE") == 1
        assert "status = 'active'" in sql
        assert "region_id = 'east'" in sql
        assert "AND" in sql

    def test_join_uses_alias(self):
        sql = _inject(
            "SELECT o.id FROM orders o JOIN users u ON o.user_id = u.id",
            _tree("or", [_item(1, "eq", "east")]),
        )
        assert "o.region_id = 'east'" in sql

    def test_join_second_table(self):
        tree = _tree("or", [_item(1, "eq", "east")])
        perms = {
            "users": {"tree": tree, "field_names": {1: "region_id"}},
        }
        ast = parse_one(
            "SELECT o.id FROM orders o JOIN users u ON o.user_id = u.id", read="mysql"
        )
        _inject_select(ast, perms, user_id=42, dialect="mysql")
        sql = ast.sql(dialect="mysql")
        assert "u.region_id = 'east'" in sql

    def test_subquery_injected(self):
        sql = _inject(
            "SELECT * FROM (SELECT id FROM orders) t",
            _tree("or", [_item(1, "eq", "east")]),
        )
        assert sql.count("region_id = 'east'") == 1

    def test_union_both_branches(self):
        tree = _tree("or", [_item(1, "eq", "east")])
        ast = parse_one(
            "SELECT * FROM orders WHERE a = 1 UNION SELECT * FROM orders WHERE b = 2",
            read="mysql",
        )
        _inject_select(ast, _make_perms(tree), user_id=42, dialect="mysql")
        sql = ast.sql(dialect="mysql")
        assert sql.count("region_id = 'east'") == 2

    def test_no_perm_table_untouched(self):
        sql = _inject("SELECT * FROM customers", _tree("or", [_item(1, "eq", "east")]))
        assert sql == "SELECT * FROM customers"

    def test_schema_qualified_table(self):
        sql = _inject(
            "SELECT * FROM housekeeping_db.orders",
            _tree("or", [_item(1, "eq", "east")]),
        )
        assert "orders.region_id = 'east'" in sql or "region_id = 'east'" in sql


class TestEnforceRowLimit:
    """无 LIMIT 查询的行数兜底（对应 multiAgent/tools/builtin/sql_tool.py 的 _enforce_row_limit）"""

    @staticmethod
    def _enforce(sql, limit=5000):
        from sqlglot import exp, parse_one

        ast = parse_one(sql, read="mysql")
        if ast is None:
            return sql
        if isinstance(ast, exp.Select) and not ast.args.get("limit"):
            ast.set("limit", exp.Limit(expression=exp.Literal.number(limit)))
            return ast.sql(dialect="mysql")
        return sql

    def test_no_limit_added(self):
        assert "LIMIT 5000" in self._enforce("SELECT * FROM orders")

    def test_existing_limit_kept(self):
        assert "LIMIT 10" in self._enforce("SELECT * FROM orders LIMIT 10")

    def test_with_where(self):
        sql = self._enforce("SELECT * FROM orders WHERE a = 1")
        assert "LIMIT 5000" in sql

    def test_cte(self):
        sql = self._enforce("WITH t AS (SELECT 1) SELECT * FROM t")
        assert "LIMIT 5000" in sql
