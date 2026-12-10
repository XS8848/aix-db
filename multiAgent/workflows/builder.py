"""WorkflowBuilder（链式调用构建 LangGraph 工作流）"""

from collections.abc import Callable

from langgraph.graph import END, StateGraph
from langgraph.types import Send

from multiAgent.state.team_state import TeamState


class WorkflowBuilder:
    """
    链式 API 构建 LangGraph 工作流。

    用法：
        workflow = (
            WorkflowBuilder()
            .then("sql_fetcher", sql_fetcher_fn)
            .parallel(
                ("analyst", analyst_fn),
                ("sql_fetcher", sql_fetcher_fn),
            )
            .then("reporter", reporter_fn)
            .build()
        )
    """

    def __init__(self, state_schema=None):
        self.graph = StateGraph(state_schema or TeamState)
        self._sequence: list[tuple] = []

    def then(self, node_name: str, node_func: Callable) -> "WorkflowBuilder":
        """串行添加单个节点"""
        self.graph.add_node(node_name, node_func)
        self._sequence.append((node_name, [(node_name, node_func)]))
        return self

    def parallel(self, *nodes: tuple[str, Callable]) -> "WorkflowBuilder":
        """
        并行添加多个节点（同时执行，全部完成后进入下一步）。
        使用 LangGraph Send API 实现 fan-out + fan-in。
        """
        for name, func in nodes:
            self.graph.add_node(name, func)

        # 插入一个 fan-in 聚合节点
        group_index = len(self._sequence)
        fanin_name = f"__fanin_{group_index}__"
        self.graph.add_node(fanin_name, lambda state: state)  # 透传，仅用于聚合

        self._sequence.append((fanin_name, list(nodes)))
        return self

    def build(self):
        """构建并编译图"""
        node_names = []  # 展平后的节点顺序（串行维度）

        for item in self._sequence:
            if isinstance(item[1], tuple) and len(item) == 2:
                # 并行组：(fanin_name, [(name, func), ...])
                node_names.append(item[0])
            else:
                node_names.append(item[0])

        # 连接串行边
        for i in range(len(node_names) - 1):
            self.graph.add_edge(node_names[i], node_names[i + 1])

        # 处理并行组的 fan-out 和 fan-in
        for idx, item in enumerate(self._sequence):
            if len(item) == 2 and isinstance(item[1], list):
                # 并行组
                fanin_name = item[0]
                parallel_nodes = item[1]
                parallel_node_names = [n for n, _ in parallel_nodes]

                # 前一个串行节点 → fan-out（Send 并行）
                if idx > 0:
                    prev_node = node_names[idx - 1]
                    self.graph.add_conditional_edges(
                        prev_node,
                        lambda state, _nodes=parallel_node_names: [
                            Send(n, state) for n in _nodes
                        ],
                    )

                # 并行节点 → fan-in
                for pname in parallel_node_names:
                    self.graph.add_edge(pname, fanin_name)

                # fan-in → 下一个串行节点
                if idx < len(node_names) - 1:
                    self.graph.add_edge(fanin_name, node_names[idx + 1])

        # 设置入口和终点
        if node_names:
            self.graph.set_entry_point(node_names[0])
            self.graph.add_edge(node_names[-1], END)

        return self.graph.compile()
