"""小节与方法规则注册表；方法注册顺序保持原文件不变。"""
from __future__ import annotations

from app.services.rules.ch1 import _section_1_1, _section_1_2, _section_1_3, _section_1_4, _section_1_5, _traversal_space_instance
from app.services.rules.ch2 import _doubly_generator, _section_2_1, _section_2_2, _section_2_3, _section_2_4, _section_2_5, _section_2_6, _section_2_7, _section_2_8
from app.services.rules.ch3 import _bracket_match_instance, _expression_eval_instance, _number_base_in_instance, _number_base_out_instance, _section_3_1, _section_3_2, _section_3_4, _section_3_5
from app.services.rules.ch4 import _section_4_1, _section_4_2, _section_4_3, _sparse_cross_instance, _sparse_triple_instance
from app.services.rules.ch5 import _binary_number_instance, _huffman_code_instance, _huffman_decode_instance, _huffman_optimality_instance, _inorder_iterative_instance, _postorder_iterative_instance, _preorder_iterative_instance, _section_5_1, _section_5_2, _section_5_3, _section_5_4, _section_5_5, _section_5_7, _threaded_inorder_instance, _traversal_generator
from app.services.rules.ch6 import _critical_path_instance, _floyd_each_instance, _floyd_matrix_instance, _prim_instance, _section_6_1, _section_6_2, _section_6_3, _section_6_4, _section_6_5, _section_6_6
from app.services.rules.ch7 import _avl_rotate_instance, _bplus_order_instance, _btree_order_instance, _hash_chain_instance, _hash_double_instance, _hash_quadratic_instance, _hash_rehash_instance, _section_7_1, _section_7_3, _section_7_4, _section_7_5
from app.services.rules.ch8 import _binary_insert_instance, _heap_sort_instance, _loser_tree_instance, _merge_sort_full_instance, _multiway_merge_instance, _quick_partition_instance, _radix_sort_full_instance, _replacement_selection_instance, _section_8_1, _section_8_2, _section_8_3, _section_8_4, _section_8_5, _section_8_6, _section_8_7, _section_8_8, _shell_sort_instance


METHOD_RULES = {
    "floyd": ("section.6.5.floyd.v1", _floyd_matrix_instance),
    "floyd_each": ("section.6.5.floyd_each.v1", _floyd_each_instance),
    "preorder": ("section.5.3.preorder.v1", _traversal_generator("preorder")),
    "inorder": ("section.5.3.inorder.v1", _traversal_generator("inorder")),
    "postorder": ("section.5.3.postorder.v1", _traversal_generator("postorder")),
    "levelorder": ("section.5.3.levelorder.v1", _traversal_generator("levelorder")),
    "bracket_match": ("section.3.2.bracket_match.v1", _bracket_match_instance),
    "binary_number": ("section.5.2.binary_number.v1", _binary_number_instance),
    "quick_partition": ("section.8.3.quick_partition.v1", _quick_partition_instance),
    "prim": ("section.6.4.prim.v1", _prim_instance),
    "shell_sort": ("section.8.2.shell_sort.v1", _shell_sort_instance),
    "binary_insert": ("section.8.2.binary_insert.v1", _binary_insert_instance),
    "heap_sort": ("section.8.4.heap_sort.v1", _heap_sort_instance),
    "expression_eval": ("section.3.2.expression_eval.v1", _expression_eval_instance),
    "number_base_out": ("section.3.2.number_base_out.v1", _number_base_out_instance),
    "number_base_in": ("section.3.2.number_base_in.v1", _number_base_in_instance),
    "hash_chain": ("section.7.4.hash_chain.v1", _hash_chain_instance),
    "hash_quadratic": ("section.7.4.hash_quadratic.v1", _hash_quadratic_instance),
    "hash_double": ("section.7.4.hash_double.v1", _hash_double_instance),
    "hash_rehash": ("section.7.4.hash_rehash.v1", _hash_rehash_instance),
    "inorder_iterative": ("section.5.3.inorder_iterative.v1", _inorder_iterative_instance),
    "preorder_iterative": ("section.5.3.preorder_iterative.v1", _preorder_iterative_instance),
    "huffman_decode": ("tree.huffman_wpl.huffman_decode.v1", _huffman_decode_instance),
    "merge_sort_full": ("section.8.5.merge_sort.v1", _merge_sort_full_instance),
    "radix_sort_full": ("section.8.6.radix_sort.v1", _radix_sort_full_instance),
    "traversal_space": ("section.1.5.traversal_space.v1", _traversal_space_instance),
    "sparse_triple": ("section.4.2.sparse_triple.v1", _sparse_triple_instance),
    "sparse_cross": ("section.4.2.sparse_cross.v1", _sparse_cross_instance),
    "threaded_inorder": ("section.5.3.threaded_inorder.v1", _threaded_inorder_instance),
    "postorder_iterative": ("section.5.3.postorder_iterative.v1", _postorder_iterative_instance),
    "huffman_optimality": ("tree.huffman_wpl.optimality.v1", _huffman_optimality_instance),
    "critical_path": ("section.6.6.critical_path.v1", _critical_path_instance),
    "avl_rotate": ("section.7.3.avl_rotate.v1", _avl_rotate_instance),
    "btree_order": ("section.7.3.btree_order.v1", _btree_order_instance),
    "bplus_order": ("section.7.3.bplus_order.v1", _bplus_order_instance),
    "multiway_merge": ("section.8.5.multiway_merge.v1", _multiway_merge_instance),
    "replacement_selection": ("section.8.7.replacement_selection.v1", _replacement_selection_instance),
    "loser_tree": ("section.8.7.loser_tree.v1", _loser_tree_instance),
    "huffman_code": ("tree.huffman_wpl.huffman_code.v2", _huffman_code_instance),
    **{method: (f"section.2.4.{method}.v1", _doubly_generator(method))
       for method in ("doubly_insert", "doubly_delete", "doubly_links")},
}


SECTION_RULES: dict[str, tuple[str, str, callable]] = {
    "section.1.1": ("section.1.1.v1", "v1", _section_1_1),
    "section.1.2": ("section.1.2.v1", "v1", _section_1_2),
    "section.1.3": ("section.1.3.v1", "v1", _section_1_3),
    "section.1.4": ("section.1.4.v1", "v1", _section_1_4),
    "section.1.5": ("section.1.5.v1", "v1", _section_1_5),
    "section.2.1": ("section.2.1.v1", "v1", _section_2_1),
    "section.2.2": ("section.2.2.v1", "v1", _section_2_2),
    "section.2.3": ("section.2.3.v1", "v1", _section_2_3),
    "section.2.4": ("section.2.4.v1", "v1", _section_2_4),
    "section.2.5": ("section.2.5.v1", "v1", _section_2_5),
    "section.2.6": ("section.2.6.v1", "v1", _section_2_6),
    "section.2.7": ("section.2.7.v1", "v1", _section_2_7),
    "section.2.8": ("section.2.8.v1", "v1", _section_2_8),
    "section.3.1": ("section.3.1.v1", "v1", _section_3_1),
    "section.3.2": ("section.3.2.v1", "v1", _section_3_2),
    "section.3.4": ("section.3.4.v1", "v1", _section_3_4),
    "section.3.5": ("section.3.5.v1", "v1", _section_3_5),
    "section.4.1": ("section.4.1.v1", "v1", _section_4_1),
    "section.4.2": ("section.4.2.v1", "v1", _section_4_2),
    "section.4.3": ("section.4.3.v1", "v1", _section_4_3),
    "section.5.1": ("section.5.1.v1", "v1", _section_5_1),
    "section.5.2": ("section.5.2.v1", "v1", _section_5_2),
    "section.5.3": ("section.5.3.v1", "v1", _section_5_3),
    "section.5.4": ("section.5.4.v1", "v1", _section_5_4),
    "section.5.5": ("section.5.5.v1", "v1", _section_5_5),
    "section.5.7": ("section.5.7.v1", "v1", _section_5_7),
    "section.6.1": ("section.6.1.v1", "v1", _section_6_1),
    "section.6.2": ("section.6.2.v1", "v1", _section_6_2),
    "section.6.3": ("section.6.3.v1", "v1", _section_6_3),
    "section.6.4": ("section.6.4.v1", "v1", _section_6_4),
    "section.6.5": ("section.6.5.v1", "v1", _section_6_5),
    "section.6.6": ("section.6.6.v1", "v1", _section_6_6),
    "section.7.1": ("section.7.1.v1", "v1", _section_7_1),
    "section.7.3": ("section.7.3.v1", "v1", _section_7_3),
    "section.7.4": ("section.7.4.v1", "v1", _section_7_4),
    "section.7.5": ("section.7.5.v1", "v1", _section_7_5),
    "section.8.1": ("section.8.1.v1", "v1", _section_8_1),
    "section.8.2": ("section.8.2.v1", "v1", _section_8_2),
    "section.8.3": ("section.8.3.v1", "v1", _section_8_3),
    "section.8.4": ("section.8.4.v1", "v1", _section_8_4),
    "section.8.5": ("section.8.5.v1", "v1", _section_8_5),
    "section.8.6": ("section.8.6.v1", "v1", _section_8_6),
    "section.8.7": ("section.8.7.v1", "v1", _section_8_7),
    "section.8.8": ("section.8.8.v1", "v1", _section_8_8),
}
