"""细目标的原创讲解与公开教材出处。"""
from app.services.learning_focus_rules import FOREST_CAPABILITY, SHORTEST_CAPABILITY


FOCUS_GUIDES = {
    FOREST_CAPABILITY: dict(
        title="森林遍历怎样对应到二叉树",
        body="设森林的两棵树以 A、E 为根，A 有从左到右的两个孩子 B、C，B 的孩子为 D。"
             "原森林先根是 A → B → D → C → E，后根是 D → B → C → A → E。"
             "转换后，A 的左指针指 B，右指针指 E，B 的右指针指 C。"
             "沿二叉树做先序，可以复核原森林的先根顺序。沿二叉树做中序，可以复核原森林的后根顺序。",
        source_title="OpenDSA · General Tree Implementations",
        url="https://opendsa-server.cs.vt.edu/ODSA/StandaloneModules/help/20221201151914/html/GenTreeImplement.html",
    ),
    SHORTEST_CAPABILITY: dict(
        title="用前驱链还原最短路",
        body="设无向边为 A–B、A–C、B–D、C–D。从 A 出发，按字母顺序枚举邻点。"
             "B 和 C 属于第 1 层。B 先发现 D，所以 D 的距离是 2，前驱记为 B，C 再遇到 D 时保留这个前驱。"
             "从 D 沿前驱倒推得到 D → B → A，反过来就是 A → B → D。"
             "最短距离按边数计算。访问序列 A → B → C → D 本身不是路径。",
        source_title="MIT OpenCourseWare · 6.006 Recitation 9",
        url="https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/6afd7e9a85d7d36e204533569f9fccf6_MIT6_006S20_r09.pdf",
    ),
}
