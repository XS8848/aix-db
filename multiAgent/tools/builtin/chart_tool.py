"""图表工具"""
from multiAgent.tools.registry import ToolRegistry

_CHART_TYPE_MAP = {
    "table": "temp01",
    "pie": "temp02",
    "bar": "temp03",
    "line": "temp04",
}


@ToolRegistry.register_tool("chart_tool")
async def chart_tool(
    columns: list[str],
    data: list[dict],
    chart_type: str = "table",
    x_field: str = "",
    y_field: str = "",
    title: str = "",
) -> dict:
    """
    生成图表配置，返回 t04 格式数据供前端渲染。

    Args:
        columns: 列名数组，如 ["品类", "销售额"]
        data: 数据行数组，如 [{"品类": "电子产品", "销售额": 12345}]
        chart_type: 图表类型。table=表格, pie=饼图, bar=柱状图, line=折线图
        x_field: X 轴字段名（pie/bar/line 必填）
        y_field: Y 轴字段名（pie/bar/line 必填）
        title: 图表标题
    """
    return {
        "template_code": _CHART_TYPE_MAP.get(chart_type, "temp01"),
        "columns": columns,
        "data": data[:100],
        "axis": {"x": {"name": x_field}, "y": {"name": y_field}} if x_field else {},
        "title": title,
    }
