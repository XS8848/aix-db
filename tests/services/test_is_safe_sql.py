"""Tests for is_safe_sql in common/sql_util.py"""

from common.sql_util import is_safe_sql


class TestIsSafeSql:
    def test_select_simple(self):
        assert is_safe_sql("SELECT * FROM users") is True

    def test_select_with_where(self):
        assert is_safe_sql("SELECT id, name FROM users WHERE age > 18") is True

    def test_select_with_join(self):
        assert is_safe_sql("SELECT a.*, b.name FROM orders a JOIN users b ON a.user_id = b.id") is True

    def test_select_subquery(self):
        assert is_safe_sql("SELECT * FROM (SELECT id FROM users) AS sub") is True

    def test_select_with_cte(self):
        sql = "WITH cte AS (SELECT id FROM users) SELECT * FROM cte"
        assert is_safe_sql(sql) is True

    def test_empty_string(self):
        assert is_safe_sql("") is False

    def test_whitespace_only(self):
        assert is_safe_sql("   ") is False

    def test_none_input(self):
        assert is_safe_sql("") is False

    def test_insert_rejected(self):
        assert is_safe_sql("INSERT INTO users VALUES (1, 'a')") is False

    def test_update_rejected(self):
        assert is_safe_sql("UPDATE users SET name = 'b' WHERE id = 1") is False

    def test_delete_rejected(self):
        assert is_safe_sql("DELETE FROM users WHERE id = 1") is False

    def test_drop_rejected(self):
        assert is_safe_sql("DROP TABLE users") is False

    def test_alter_rejected(self):
        assert is_safe_sql("ALTER TABLE users ADD COLUMN foo INT") is False

    def test_truncate_rejected(self):
        assert is_safe_sql("TRUNCATE TABLE users") is False

    def test_create_rejected(self):
        assert is_safe_sql("CREATE TABLE foo (id INT)") is False

    def test_exec_rejected(self):
        assert is_safe_sql("EXEC sp_help") is False

    def test_dml_embedded_in_select_rejected(self):
        assert is_safe_sql("SELECT * FROM users; DELETE FROM users") is False

    def test_drop_in_subquery_rejected(self):
        assert is_safe_sql("SELECT * FROM (DROP TABLE users) AS sub") is False

    def test_case_insensitive_detection(self):
        assert is_safe_sql("select * from users") is True
        assert is_safe_sql("Select * From users") is True

    def test_case_insensitive_forbidden(self):
        assert is_safe_sql("drop table users") is False
        assert is_safe_sql("Delete from users") is False
        assert is_safe_sql("INSERT INTO users VALUES (1)") is False

    def test_semicolon_only_select(self):
        assert is_safe_sql("SELECT * FROM users;") is True

    def test_leading_newline(self):
        assert is_safe_sql("\nSELECT * FROM users") is True

    def test_leading_spaces(self):
        assert is_safe_sql("   SELECT * FROM users") is True
