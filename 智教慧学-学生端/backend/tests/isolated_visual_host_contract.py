"""用本地隔离镜像复核与 Chrome 相同的宿主协议夹具。"""
import pytest

from test_visual_w14_host_contract import check_host_contract


@pytest.mark.parametrize("fault", ["正常", "非有限数", "消息洪峰", "断点丢值"])
def test_isolated_host_contract(fault):
    check_host_contract(fault)


def test_isolated_batch_long_input():
    from test_visual_w14_open_pair import check_batch_long_input
    check_batch_long_input()


def test_isolated_batch_overflow():
    from test_visual_w14_open_pair import check_batch_long_input
    check_batch_long_input(overflow=True)
