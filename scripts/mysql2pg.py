#!/usr/bin/env python3
"""
MySQL 到 PostgreSQL SQL 脚本转换工具
将 MySQL 导出的 SQL 文件转换为 PostgreSQL 兼容格式
"""

import re
import sys
from datetime import datetime
from pathlib import Path


class MySQLToPostgreSQLConverter:
    """MySQL 到 PostgreSQL SQL 转换器"""

    def __init__(self, input_file: str, output_file: str = None):
        self.input_file = Path(input_file)
        self.output_file = Path(output_file) if output_file else self.input_file.with_suffix('_pg.sql')
        self.content = ""
        self.tables = {}  # 存储表结构信息
        self.table_order = []  # 表创建顺序（考虑外键依赖）

    def read_file(self):
        """读取输入文件"""
        try:
            with open(self.input_file, encoding='utf-8') as f:
                self.content = f.read()
            print(f"✓ 已读取文件：{self.input_file}")
            return True
        except Exception as e:
            print(f"✗ 读取文件失败：{e}")
            return False

    def remove_mysql_specific(self):
        """移除 MySQL 特有语法"""
        # 移除 SET FOREIGN_KEY_CHECKS
        self.content = re.sub(r'SET\s+FOREIGN_KEY_CHECKS\s*=\s*\d+;', '', self.content, flags=re.IGNORECASE)

        # 移除 SET NAMES
        self.content = re.sub(r'SET\s+NAMES\s+\w+;', '', self.content, flags=re.IGNORECASE)

        # 移除 ENGINE=InnoDB
        self.content = re.sub(r'\)\s*ENGINE\s*=\s*InnoDB', ')', self.content, flags=re.IGNORECASE)

        # 移除 DEFAULT CHARSET
        self.content = re.sub(r'\s*DEFAULT\s+CHARSET\s*=\s*\w+', '', self.content, flags=re.IGNORECASE)

        # 移除 COLLATE
        self.content = re.sub(r'\s*COLLATE\s*=\s*\w+', '', self.content, flags=re.IGNORECASE)

        # 移除 AUTO_INCREMENT=xxx
        self.content = re.sub(r'\s*AUTO_INCREMENT\s*=\s*\d+', '', self.content, flags=re.IGNORECASE)

        print("✓ 已移除 MySQL 特有语法")

    def remove_backticks(self):
        """移除反引号"""
        self.content = self.content.replace('`', '')
        print("✓ 已移除反引号")

    def convert_data_types(self):
        """转换数据类型"""
        # DATETIME → TIMESTAMP
        self.content = re.sub(r'\bDATETIME\b', 'TIMESTAMP', self.content, flags=re.IGNORECASE)

        # FLOAT → DOUBLE PRECISION
        self.content = re.sub(r'\bFLOAT\b', 'DOUBLE PRECISION', self.content, flags=re.IGNORECASE)

        # 确保 TEXT 类型正确
        self.content = re.sub(r'\bTEXT\b', 'TEXT', self.content, flags=re.IGNORECASE)

        print("✓ 已转换数据类型")

    def convert_auto_increment(self):
        """转换自增主键"""
        # 移除 AUTO_INCREMENT 关键字（保留 INT NOT NULL）
        self.content = re.sub(r'\bAUTO_INCREMENT\b', '', self.content, flags=re.IGNORECASE)

        print("✓ 已处理自增主键")

    def extract_table_info(self):
        """提取表结构信息，用于确定创建顺序"""
        # 查找所有 CREATE TABLE 语句
        table_pattern = r'CREATE\s+TABLE\s+(\w+)\s*\((.*?)\)\s*;'
        matches = re.findall(table_pattern, self.content, re.IGNORECASE | re.DOTALL)

        for table_name, table_body in matches:
            self.tables[table_name.lower()] = {
                'name': table_name,
                'body': table_body,
                'dependencies': []
            }

            # 查找外键依赖
            fk_pattern = r'FOREIGN\s+KEY\s*\([^)]+\)\s*REFERENCES\s+(\w+)'
            fk_matches = re.findall(fk_pattern, table_body, re.IGNORECASE)
            self.tables[table_name.lower()]['dependencies'] = [fk.lower() for fk in fk_matches]

        print(f"✓ 已提取 {len(self.tables)} 个表结构信息")

    def determine_table_order(self):
        """确定表创建顺序（拓扑排序）"""
        # 简单的拓扑排序
        visited = set()
        order = []

        def visit(table_name):
            if table_name in visited:
                return
            visited.add(table_name)

            if table_name in self.tables:
                for dep in self.tables[table_name]['dependencies']:
                    visit(dep)

            order.append(table_name)

        for table_name in self.tables:
            visit(table_name)

        self.table_order = order
        print(f"✓ 已确定表创建顺序：{', '.join(order)}")

    def convert_unique_keys(self):
        """转换 UNIQUE KEY 约束"""
        # UNIQUE KEY `name` (`column`) → CONSTRAINT name_unique UNIQUE (column)
        self.content = re.sub(
            r'UNIQUE\s+KEY\s+(\w+)\s*\(([^)]+)\)',
            r'CONSTRAINT \1_unique UNIQUE (\2)',
            self.content,
            flags=re.IGNORECASE
        )
        print("✓ 已转换 UNIQUE KEY 约束")

    def convert_foreign_keys(self):
        """转换外键约束"""
        # 移除 CONSTRAINT `name` FOREIGN KEY 中的反引号（已移除）
        # 确保外键语法正确
        self.content = re.sub(
            r'CONSTRAINT\s+(\w+)\s+FOREIGN\s+KEY',
            r'CONSTRAINT \1 FOREIGN KEY',
            self.content,
            flags=re.IGNORECASE
        )
        print("✓ 已转换外键约束")

    def extract_indexes(self):
        """提取索引定义并转换为 CREATE INDEX 语句"""
        index_statements = []

        # 查找 KEY `name` (`column`)
        key_pattern = r'KEY\s+(\w+)\s*\(([^)]+)\)'

        for table_name, table_info in self.tables.items():
            matches = re.findall(key_pattern, table_info['body'], re.IGNORECASE)
            for index_name, columns in matches:
                # 跳过主键和唯一键
                if 'PRIMARY' in table_info['body'].upper():
                    if index_name.lower() == 'primary':
                        continue

                index_statements.append(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_{index_name} ON {table_name} ({columns});"
                )

        return index_statements

    def remove_inline_indexes(self):
        """移除表定义中的内联索引"""
        # 移除 KEY `name` (`column`)
        self.content = re.sub(
            r',\s*KEY\s+\w+\s*\([^)]+\)',
            '',
            self.content,
            flags=re.IGNORECASE
        )

        # 移除开头的 KEY
        self.content = re.sub(
            r'^\s*KEY\s+\w+\s*\([^)]+\),?\s*',
            '',
            self.content,
            flags=re.IGNORECASE | re.MULTILINE
        )

        print("✓ 已移除内联索引定义")

    def add_drop_statements(self):
        """添加 DROP TABLE IF EXISTS 语句（按正确顺序）"""
        drop_statements = []

        # 反向顺序删除（先子表后父表）
        for table_name in reversed(self.table_order):
            drop_statements.append(f"DROP TABLE IF EXISTS {table_name} CASCADE;")

        # 在内容开头添加 DROP 语句
        drop_block = "\n".join(drop_statements) + "\n\n"

        # 找到第一个 CREATE TABLE 的位置
        create_match = re.search(r'CREATE\s+TABLE', self.content, re.IGNORECASE)
        if create_match:
            self.content = self.content[:create_match.start()] + drop_block + self.content[create_match.start():]

        print("✓ 已添加 DROP TABLE 语句")

    def add_sequence_statements(self):
        """在文件末尾添加序列创建语句"""
        sequence_statements = ["\n-- 5. 创建序列以恢复自增功能"]

        for table_name in self.table_order:
            if table_name in self.tables:
                sequence_statements.extend([
                    f"\n-- {table_name}",
                    f"CREATE SEQUENCE IF NOT EXISTS {table_name}_id_seq;",
                    f"SELECT setval('{table_name}_id_seq', COALESCE((SELECT MAX(id) FROM {table_name}), 1), false);",
                    f"ALTER TABLE {table_name} ALTER COLUMN id SET DEFAULT nextval('{table_name}_id_seq');"
                ])

        self.content += "\n".join(sequence_statements) + "\n"
        print("✓ 已添加序列创建语句")

    def add_header(self):
        """添加文件头注释"""
        header = f"""-- PostgreSQL 版本转换
-- 原 MySQL 脚本：{self.input_file.name}
-- 转换时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
-- 目标数据库：PostgreSQL 9.4+

"""
        self.content = header + self.content
        print("✓ 已添加文件头")

    def clean_up(self):
        """清理多余的空行和格式"""
        # 移除连续的空行
        self.content = re.sub(r'\n\s*\n\s*\n', '\n\n', self.content)

        # 移除行首尾空格
        lines = self.content.split('\n')
        lines = [line.rstrip() for line in lines]
        self.content = '\n'.join(lines)

        print("✓ 已清理格式")

    def write_file(self):
        """写入输出文件"""
        try:
            with open(self.output_file, 'w', encoding='utf-8') as f:
                f.write(self.content)
            print(f"✓ 已写入文件：{self.output_file}")
            return True
        except Exception as e:
            print(f"✗ 写入文件失败：{e}")
            return False

    def convert(self):
        """执行完整转换流程"""
        print("=" * 60)
        print("MySQL 到 PostgreSQL SQL 脚本转换工具")
        print("=" * 60)

        # 1. 读取文件
        if not self.read_file():
            return False

        # 2. 基础转换
        self.remove_mysql_specific()
        self.remove_backticks()
        self.convert_data_types()
        self.convert_auto_increment()

        # 3. 提取表信息
        self.extract_table_info()
        self.determine_table_order()

        # 4. 转换约束和索引
        self.convert_unique_keys()
        self.convert_foreign_keys()
        self.remove_inline_indexes()

        # 5. 添加辅助语句
        self.add_drop_statements()

        # 6. 清理和格式化
        self.clean_up()

        # 7. 添加头部和序列
        self.add_header()
        self.add_sequence_statements()

        # 8. 写入文件
        if not self.write_file():
            return False

        print("=" * 60)
        print("✓ 转换完成！")
        print(f"  输入文件：{self.input_file}")
        print(f"  输出文件：{self.output_file}")
        print(f"  表数量：{len(self.tables)}")
        print("=" * 60)

        return True


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("用法：python mysql_to_pg.py <input.sql> [output.sql]")
        print("示例：python mysql_to_pg.py housekeeping_db.sql housekeeping_db_pg.sql")
        sys.exit(1)

    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None

    converter = MySQLToPostgreSQLConverter(input_file, output_file)
    success = converter.convert()

    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
